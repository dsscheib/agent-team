import contextlib
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import bootstrap as b
import installer as i


class InstallerTests(unittest.TestCase):
    def setUp(self):
        workspace = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(workspace).resolve()
        self.root = self.base / 'project'
        self.root.mkdir()
        self.profile = Path('.codex/agents/documentation.toml')
        self.notes = Path(b.ESCALATION_DOC.format('codex'))

    def run_cli(self, *args, project=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = b.main(['--project', str(project or self.root), *args])
            except SystemExit as ex:
                code = ex.code
        return code, out.getvalue(), err.getvalue()

    def seed(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def snapshot(self):
        return {str(path.relative_to(self.root)): (path.read_bytes(), path.stat().st_mode, path.stat().st_ino)
                for path in self.root.rglob('*') if path.is_file()}

    def test_linked_root_and_linked_ancestors_are_refused(self):
        real = self.base / 'real'
        real.mkdir()
        linked = self.base / 'alias'
        linked.symlink_to(real, target_is_directory=True)
        (real / 'nested').mkdir()
        for root in (linked, linked / 'nested'):
            with self.subTest(root=root):
                rc, _, err = self.run_cli('--roles', 'documentation', '--apply', project=root)
                self.assertEqual(rc, 2)
                self.assertIn('Unsafe', err)
        self.assertEqual(list((real / 'nested').iterdir()), [])
        self.assertFalse((real / '.codex').exists())

    def test_rejects_all_linked_or_nonregular_destinations_before_any_write(self):
        outside = self.base / 'outside'
        outside.mkdir()
        sentinel = outside / 'sentinel'
        sentinel.write_text('outside')
        for rel, kind in (
                (Path('.codex'), 'dir-link'),
                (Path('.codex/agents'), 'dir-link'),
                (self.profile, 'file-link'),
                (Path('AGENTS.md'), 'dangling'),
                (Path('docs/agent-team'), 'dir-link'),
                (i.MANIFEST, 'file-link'),
                (Path('.agents/skills'), 'dir-link'),
                (Path('AGENTS.md'), 'directory'),
                (Path('AGENTS.md'), 'fifo')):
            with self.subTest(rel=rel, kind=kind):
                root = self.base / f'case-{len(list(self.base.iterdir()))}'
                root.mkdir()
                path = root / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                if kind == 'directory':
                    path.mkdir()
                elif kind == 'fifo':
                    os.mkfifo(path)
                else:
                    dest = {'dir-link': outside, 'file-link': sentinel, 'dangling': outside / 'missing'}[kind]
                    path.symlink_to(dest, target_is_directory=kind == 'dir-link')
                args = ['--roles', 'implementer', 'documentation', '--with-agents-md', '--with-skills']
                for mode in (['--check'], ['--apply', '--skip-existing'], ['--refresh-managed', '--apply']):
                    rc, _, err = self.run_cli(*args, *mode, project=root)
                    self.assertEqual(rc, 2, err)
                    self.assertIn('nothing changed', err)
                    self.assertFalse((root / '.codex/agents/implementer.toml').exists())
                self.assertEqual(sentinel.read_text(), 'outside')
                self.assertEqual(set(outside.iterdir()), {sentinel})

    def test_mount_redirect_in_a_selected_destination_is_rejected(self):
        self.seed(self.profile, 'some profile')
        def fake_mount(fd):
            return '2' if os.readlink(f'/proc/self/fd/{fd}').endswith('/agents') else '1'

        if not Path('/proc/self/fd').is_dir():
            self.skipTest('requires Linux proc descriptors')
        with patch('installer.mount_id', side_effect=fake_mount):
            rc, _, err = self.run_cli('--roles', 'documentation', 'implementer', '--apply')
        self.assertEqual(rc, 2)
        self.assertIn('Unsafe mount redirect', err)
        self.assertFalse((self.root / '.codex/agents/implementer.toml').exists())

    def test_rechecks_redirect_and_unexpected_new_file_when_applying(self):
        reference = i.Project(self.root)
        rel = self.profile
        self.assertIsNone(reference.read(rel))
        outside = self.base / 'outside'
        outside.mkdir()
        (self.root / '.codex').symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Unsafe'):
            reference.write(rel, None, 'test')
        self.assertEqual(list(outside.iterdir()), [])
        (self.root / '.codex').unlink()
        target = self.seed(rel, 'new file from somebody else')
        reference = i.Project(self.root)
        same_parent_missing = target.with_name('implementer.toml').relative_to(self.root)
        self.assertIsNone(reference.read(same_parent_missing))
        self.seed(same_parent_missing, 'do not replace me')
        with self.assertRaisesRegex(ValueError, 'changed since planning'):
            reference.write(same_parent_missing, None, 'test')
        self.assertEqual((self.root / same_parent_missing).read_text(), 'do not replace me')

    def test_rechecks_directory_identity_even_without_links(self):
        target = self.seed(self.profile, 'original')
        project = i.Project(self.root)
        snapshot = project.read(self.profile)
        target.parent.rename(target.parent.with_name('moved-away'))
        self.seed(self.profile, 'different directory')
        with self.assertRaisesRegex(ValueError, 'directory changed'):
            project.write(self.profile, snapshot, 'replacement')
        self.assertEqual(target.read_text(), 'different directory')
        self.assertEqual((target.parent.with_name('moved-away') / target.name).read_text(), 'original')

    def test_atomic_append_preserves_mode_and_does_not_mutate_hardlink_peer(self):
        outside = self.base / 'original'
        outside.write_bytes(b'# Local rules\r\n\r\nKeep these exactly.\r\n')
        outside.chmod(0o640)
        path = self.root / 'AGENTS.md'
        os.link(outside, path)
        rc, _, err = self.run_cli('--roles', 'documentation', '--with-agents-md', '--apply')
        self.assertEqual(rc, 0, err)
        self.assertNotEqual(path.stat().st_ino, outside.stat().st_ino)
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o640)
        self.assertEqual(outside.read_bytes(), b'# Local rules\r\n\r\nKeep these exactly.\r\n')
        self.assertTrue(path.read_bytes().startswith(outside.read_bytes()))
        self.assertIn(b'agent-team:begin delegation', path.read_bytes())

    def test_existing_write_rechecks_original_after_staging(self):
        path = self.seed(self.profile, 'original')
        project = i.Project(self.root)
        old = project.read(self.profile)
        sync = i.os.fsync

        def edit_during_stage(fd):
            sync(fd)
            path.write_text('concurrent edit')

        with patch('installer.os.fsync', side_effect=edit_during_stage):
            with self.assertRaisesRegex(ValueError, 'changed since planning'):
                project.write(self.profile, old, 'replacement')
        self.assertEqual(path.read_text(), 'concurrent edit')
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_mid_install_failure_lists_written_and_not_completed_paths(self):
        agents = self.seed('AGENTS.md', '# Keep me\n')
        write = i.Project.write

        def fail(project, rel, old, new):
            if rel == Path('AGENTS.md'):
                raise OSError('synthetic I/O error')
            write(project, rel, old, new)

        with patch.object(i.Project, 'write', fail):
            rc, _, err = self.run_cli('--roles', 'documentation', '--with-agents-md', '--apply')
        self.assertEqual(rc, 2)
        self.assertIn('Install stopped at AGENTS.md: synthetic I/O error', err)
        self.assertIn(f'Changed by this run: {self.profile}', err)
        self.assertIn(f'Writes not completed: AGENTS.md, {self.notes}, {i.MANIFEST}', err)
        self.assertTrue((self.root / self.profile).is_file())
        self.assertEqual(agents.read_text(), '# Keep me\n')
        self.assertFalse((self.root / i.MANIFEST).exists())
        self.assertFalse((self.root / self.notes).exists())

    def test_check_is_read_only_and_classifies_drift_without_custom_penalty(self):
        selection = ('--roles', 'documentation', 'implementer', '--with-agents-md')
        self.seed('.codex/agents/private.toml',
                  b.codex_agent('integration-tester').replace('name = "integration-tester"', 'name = "private"'))
        before = self.snapshot()
        rc, out, _ = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 1)
        self.assertIn('MISSING', out)
        self.assertIn('CUSTOM', out)
        self.assertIn(f'+++ {self.profile} (generated)', out)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.run_cli(*selection, '--apply')[0], 0)
        current = self.snapshot()
        rc, out, err = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 0, err)
        self.assertIn('CUSTOM', out)
        self.assertIn('CURRENT', out)
        self.assertEqual(current, self.snapshot())
        expected = (self.root / self.profile).read_text()
        self.seed(self.profile, expected + '# customization\n')
        before = self.snapshot()
        with patch.dict(b.DETAILS, implementer='New default implementer instructions'):
            rc, out, _ = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 1)
        self.assertIn(f'LOCALLY MODIFIED MANAGED {self.profile}', out)
        self.assertIn('STALE MANAGED', out)
        self.assertIn('-# customization', out)
        self.assertEqual(self.snapshot(), before)

    def test_refresh_updates_unchanged_content_and_keeps_customizations(self):
        selection = ('--preset', 'core', '--roles', 'documentation', '--with-agents-md')
        self.assertEqual(self.run_cli(*selection, '--apply')[0], 0)
        notes = self.root / self.notes
        agents = self.root / 'AGENTS.md'
        self.seed(self.notes, notes.read_text() + '\n## Custom rationale\n\nKeep indefinitely.\n')
        profile = self.root / self.profile
        profile.chmod(0o600)
        self.seed(self.profile, profile.read_text() + '# local profile\n')
        self.seed('AGENTS.md', agents.read_text() + '\n## Custom policies\n\nKeep this exact.\n')
        before = self.snapshot()
        with (patch.dict(b.DETAILS, implementer='New implementer body', documentation='Changed documentation body'),
              patch.object(b, 'DELEGATION_SECTION', b.DELEGATION_SECTION + '\n- New generator rule.')):
            rc, out, _ = self.run_cli(*selection, '--refresh-managed')
            self.assertEqual(rc, 0)
            self.assertIn('WOULD WRITE', out)
            self.assertIn('New generator rule', out)
            self.assertIn('Preserved', out)
            self.assertEqual(self.snapshot(), before)
            self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
            self.assertIn('New implementer body', (profile.parent / 'implementer.toml').read_text())
            self.assertEqual(stat.S_IMODE(profile.stat().st_mode), 0o600)
            self.assertEqual(profile.read_bytes(), before[str(self.profile)][0])
            self.assertEqual(notes.read_bytes(), before[str(self.notes)][0])
            self.assertIn('New generator rule', agents.read_text())
            self.assertTrue(agents.read_text().endswith('Keep this exact.\n'))
            after = self.snapshot()
            self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
            self.assertEqual(self.snapshot(), after)

    def test_legacy_refresh_only_adopts_exact_files_sections_and_patterns(self):
        selection = ('--preset', 'kicad-lean', '--roles', 'documentation', 'implementer',
                     '--with-agents-md', '--with-tools')
        exact = b.codex_agent('documentation')
        self.seed(self.profile, exact)
        custom = self.seed('.codex/agents/implementer.toml', '# custom legacy\n')
        ignore = self.seed('.gitignore', '/reports/\n*.kicad_prl\n')  # one alias and one exact legacy pattern
        self.seed('AGENTS.md', '# Team\n\n' + b.DELEGATION_SECTION + '\n\n'
                  '## Electronics (KiCad)\n\nLocally written instructions.\n\n'
                  '## Model escalation: KiCad roles\n\nOld unmarked escalation.\n')
        self.seed(self.notes, '# Model escalation: Codex\n\n| Role | Codex |\n|---|---|\n| old | setting |\n')
        before = self.snapshot()
        rc, out, _ = self.run_cli(*selection, '--refresh-managed')
        self.assertEqual(rc, 0)
        self.assertIn('Exact match. Use --refresh-managed to adopt.', out)
        self.assertIn('manual migration', out)
        self.assertIn('Locally written instructions.', out)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
        records = json.loads((self.root / i.MANIFEST).read_text())
        self.assertEqual(records['format'], i.FORMAT)
        self.assertEqual(records['files'][str(self.profile)], i.digest(exact))
        self.assertNotIn('.codex/agents/implementer.toml', records['files'])
        self.assertEqual(custom.read_text(), '# custom legacy\n')
        self.assertEqual((self.root / self.notes).read_bytes(), before[str(self.notes)][0])
        self.assertEqual(set(records['sections']['AGENTS.md']), {'delegation'})
        self.assertEqual((self.root / 'AGENTS.md').read_text().count('## Agent delegation'), 1)
        self.assertIn('Old unmarked escalation.', (self.root / 'AGENTS.md').read_text())
        self.assertNotIn('reports', records['sections']['.gitignore'])
        self.assertEqual(records['sections']['.gitignore']['kicad-user'], i.digest('*.kicad_prl\n'))
        self.assertEqual(ignore.read_text(), '/reports/\n' + b.GITIGNORE_BLOCK.removeprefix('reports/\n'))

    def test_edited_or_removed_marked_section_is_kept(self):
        selection = ('--roles', 'documentation', '--with-agents-md')
        self.assertEqual(self.run_cli(*selection, '--apply')[0], 0)
        path = self.root / 'AGENTS.md'
        installed = path.read_text()
        for edit in ('added inside', 'unmarked', 'missing'):
            if edit == 'added inside':
                edited = installed.replace('Work directly', 'Act only with the owner. Work directly')
            elif edit == 'unmarked':
                edited = installed.replace('<!-- agent-team:begin delegation -->\n', '')
            else:
                edited = installed[:installed.index('<!-- agent-team:begin delegation -->')]
            self.seed('AGENTS.md', edited)
            with self.subTest(edit=edit):
                rc, out, _ = self.run_cli(*selection, '--check')
                self.assertEqual(rc, 1)
                self.assertIn('LOCALLY MODIFIED MANAGED', out)
                self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
                self.assertEqual(path.read_text(), edited)

    def test_incremental_platform_notes_do_not_recreate_uninstalled_profile_rows(self):
        args = ('--with-agents-md', '--apply')
        self.assertEqual(self.run_cli(*args, '--platforms', 'codex', '--roles', 'documentation')[0], 0)
        self.assertEqual(self.run_cli(*args, '--platforms', 'claude', '--roles', 'integration-tester')[0], 0)
        self.assertEqual(self.run_cli(*args, '--platforms', 'codex', '--roles', 'implementer')[0], 0)
        codex = (self.root / self.notes).read_text()
        claude = (self.root / b.ESCALATION_DOC.format('claude')).read_text()
        self.assertIn('## `documentation`', codex)
        self.assertIn('## `implementer`', codex)
        self.assertNotIn('## `integration-tester`', codex)
        self.assertIn('## `integration-tester`', claude)
        self.assertNotIn('## `documentation`', claude)
        self.assertTrue((self.root / self.profile).exists())
        before = self.snapshot()
        self.assertEqual(self.run_cli(*args, '--platforms', 'codex', '--roles', 'implementer')[0], 0)
        self.assertEqual(self.snapshot(), before)

    def test_skip_conflicting_profile_does_not_claim_it_is_installed(self):
        self.seed(self.profile, b.codex_agent('implementer').replace('name = "implementer"', 'name = "custom"'))
        rc, _, _ = self.run_cli('--roles', 'documentation', 'implementer', '--with-agents-md',
                                '--apply', '--skip-existing')
        self.assertEqual(rc, 0)
        text = (self.root / self.notes).read_text()
        self.assertIn('## `implementer`', text)
        self.assertNotIn('## `documentation`', text)

    def test_codex_alias_does_not_create_or_bless_duplicate_declared_names(self):
        alias = Path('.codex/agents/my-docs.toml')
        original = b.codex_agent('documentation') + '# user note\n'
        self.seed(alias, original)
        selection = ('--roles', 'documentation', 'implementer', '--with-agents-md')
        before = self.snapshot()
        rc, out, _ = self.run_cli(*selection, '--apply')
        self.assertEqual(rc, 2)
        self.assertIn('ROLE NAME CONFLICT', out)
        self.assertIn(str(alias), out)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.run_cli(*selection, '--apply', '--skip-existing')[0], 0)
        self.assertFalse((self.root / self.profile).exists())
        self.assertTrue((self.root / '.codex/agents/implementer.toml').exists())
        self.assertIn('## `documentation`', (self.root / self.notes).read_text())
        self.assertEqual(self.run_cli(*selection, '--apply', '--refresh-managed')[0], 0)
        self.assertFalse((self.root / self.profile).exists())
        self.seed(self.profile, b.codex_agent('documentation'))
        rc, out, _ = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 1)
        self.assertIn('ROLE NAME CONFLICT', out)
        self.assertEqual((self.root / alias).read_text(), original)

    def test_gitignore_leading_space_is_a_distinct_pattern(self):
        subprocess.run(['git', 'init', '-q', self.root], check=True)
        ignore = self.seed('.gitignore', ' reports/\n')
        check = ['git', '-C', str(self.root), 'check-ignore', 'reports/example.txt']
        self.assertEqual(subprocess.run(check, capture_output=True).returncode, 1)
        self.assertEqual(self.run_cli('--roles', 'cad-verifier', '--with-tools', '--apply')[0], 0)
        self.assertEqual(ignore.read_text(), ' reports/\nreports/\n')
        self.assertEqual(subprocess.run(check, capture_output=True).returncode, 0)

    def test_non_codex_profile_conflicts_and_audit_use_declared_name(self):
        for platform in ('claude', 'copilot', 'antigravity'):
            with self.subTest(platform=platform):
                path_for, generator = b.GENERATORS[platform]
                canonical = path_for('documentation')
                alias = canonical.with_name('local' + b.PROFILE_SUFFIX[platform])
                original = generator('documentation')
                self.seed(alias, original)
                selection = ('--platforms', platform, '--roles', 'documentation')
                self.assertEqual(self.run_cli(*selection, '--apply')[0], 2)
                self.assertFalse((self.root / canonical).exists())
                self.seed(canonical, original)
                rc, out, _ = self.run_cli(*selection, '--check')
                self.assertEqual(rc, 1)
                self.assertIn('ROLE NAME CONFLICT', out)
                rc, out, _ = self.run_cli('--audit-team')
                self.assertEqual(rc, 0)
                self.assertIn(f'FILENAME MISMATCH {alias}', out)
                self.assertIn(f"DUPLICATE NAME 'documentation': {canonical}, {alias}", out)

    def test_audit_reports_incomplete_profile_and_bad_skill_metadata(self):
        malformed = '.agents/agents/unclosed.md'
        self.seed(malformed, '---\nname: unclosed\ndescription: Not closed\n')
        desc_missing = '.agents/agents/known-name.md'
        self.seed(desc_missing, '---\nname: known-name\n---\n')
        builtin = '.agents/agents/research.md'
        self.seed(builtin, '---\nname: research\ndescription: Custom research profile.\n---\n')
        wrong = '.agents/skills/wrong-folder/SKILL.md'
        self.seed(wrong, '---\nname: other\n---\nDescription was never authored.\n')
        native = '.claude/skills/native/SKILL.md'
        self.seed(native, '---\nname: native\ndescription: Native skill.\n---\n')
        rc, out, _ = self.run_cli('--audit-team')
        self.assertEqual(rc, 0)
        self.assertIn(f'INVALID {malformed}', out)
        self.assertIn(f'INVALID {desc_missing}: missing or invalid description', out)
        self.assertIn(f'POSSIBLE BUILTIN NAME COLLISION {builtin}', out)
        self.assertIn(f'INVALID {wrong}: skill name must match folder', out)
        self.assertIn(f'INVALID {wrong}: missing or invalid description', out)
        self.assertNotIn(f'INVALID {native}', out)

    def test_check_recognizes_crlf_section_boundaries_but_preserves_byte_changes(self):
        selection = ('--roles', 'documentation', '--with-agents-md')
        self.assertEqual(self.run_cli(*selection, '--apply')[0], 0)
        path = self.root / 'AGENTS.md'
        edited = path.read_bytes().replace(b'\n', b'\r\n')
        path.write_bytes(edited)
        rc, out, _ = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 1)
        self.assertIn('LOCALLY MODIFIED MANAGED AGENTS.md [delegation]', out)
        self.assertNotIn('broken boundaries', out)
        self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
        self.assertEqual(path.read_bytes(), edited)

    def test_invalid_input_and_metadata_return_2(self):
        self.assertEqual(self.run_cli('--check', '--roles', 'missing-role')[0], 2)
        self.assertEqual(self.run_cli('--check', '--roles', 'implementer', '--apply')[0], 2)
        self.seed(i.MANIFEST, '{"format": 999, "files": {}, "sections": {}}')
        before = self.snapshot()
        rc, _, err = self.run_cli('--check', '--roles', 'implementer')
        self.assertEqual(rc, 2)
        self.assertIn('invalid managed-content format', err)
        self.assertEqual(self.snapshot(), before)

    def test_retired_role_names_fail_like_unknown_roles_and_point_to_implementer(self):
        self.assertEqual(set(b.RETIRED_ROLES), {'backend', 'frontend', 'database', 'devops'})
        self.assertFalse(set(b.RETIRED_ROLES) & set(b.ROLES))
        self.assertLessEqual({skill for skill in b.RETIRED_ROLES.values() if skill},
                             {name for name, _ in b.domain_skills('software')})
        unknown_rc, _, unknown_err = self.run_cli('--roles', 'missing-role', '--apply')
        self.assertEqual(unknown_rc, 2)
        self.assertEqual(unknown_err, 'Inspection failed; nothing changed: Unknown roles: missing-role\n')
        for role, skill in b.RETIRED_ROLES.items():
            for mode in ((), ('--apply',), ('--check',), ('--refresh-managed', '--apply')):
                with self.subTest(role=role, mode=mode):
                    rc, _, err = self.run_cli('--roles', 'documentation', role, *mode)
                    self.assertEqual(rc, unknown_rc)
                    expected = f'Role {role} was folded into implementer. Select implementer instead.'
                    if skill:
                        expected += f' Add --with-skills to install the {skill} checklist.'
                    self.assertEqual(err, f'Inspection failed; nothing changed: {expected}\n')
                    self.assertEqual(self.snapshot(), {})
        rc, _, err = self.run_cli('--preset', 'software-lean', '--roles', 'devops', 'nope', 'database', 'backend',
                                  '--with-skills', '--apply')
        self.assertEqual(rc, 2)
        self.assertEqual(err, 'Inspection failed; nothing changed: Unknown roles: nope. Roles backend, database, devops '
                              'were folded into implementer. Select implementer instead. Add --with-skills to install '
                              'the database-migrations and devops-ci checklists.\n')
        self.assertEqual(self.snapshot(), {})
        # A customized catalog that defines one of the names again is an ordinary role, not a retired one.
        with (patch.dict(b.ROLES, backend=dict(b.ROLES['implementer'])),
              patch.dict(b.DETAILS, backend='Project-specific backend role')):
            self.assertEqual(self.run_cli('--roles', 'backend', '--apply')[0], 0)
            rc, out, _ = self.run_cli('--audit-team')
        self.assertEqual(rc, 0)
        self.assertNotIn('retired', out)
        self.assertIn('Project-specific backend role', (self.root / '.codex/agents/backend.toml').read_text())

    def test_core_and_service_are_older_names_for_software_lean(self):
        lean = ['implementer', 'integration-tester', 'security', 'auditor-advisor']
        self.assertEqual(b.PRESETS['software-lean'], lean)
        self.assertEqual(b.PRESET_ALIASES, {'core': 'software-lean', 'service': 'software-lean'})
        selection = ('--platforms', *b.PLATFORMS, '--with-agents-md', '--with-skills')
        rc, lean_preview, _ = self.run_cli(*selection, '--preset', 'software-lean')
        self.assertEqual(rc, 0)
        self.assertIn(f'Roles: {", ".join(lean)}\n', lean_preview)
        self.assertIn('WOULD WRITE .codex/agents/implementer.toml', lean_preview)
        for name in ('core', 'service'):
            with self.subTest(preset=name):
                self.assertEqual(b.PRESETS[name], lean)
                rc, preview, _ = self.run_cli(*selection, '--preset', name)
                self.assertEqual((rc, preview), (0, lean_preview))
        # An install under one name is current under the other two.
        self.assertEqual(self.run_cli(*selection, '--preset', 'core', '--apply')[0], 0)
        installed = self.snapshot()
        for name in ('software-lean', 'service'):
            self.assertEqual(self.run_cli(*selection, '--preset', name, '--check')[0], 0)
            self.assertEqual(self.run_cli(*selection, '--preset', name, '--apply')[0], 0)
        self.assertEqual(self.snapshot(), installed)
        self.assertEqual(sorted(path.name for path in (self.root / '.codex/agents').iterdir()),
                         sorted(f'{role}.toml' for role in lean))
        rc, listing, _ = self.run_cli('--list')
        self.assertEqual(rc, 0)
        for name in ('core', 'service'):
            self.assertIn(f'  {name:15} older name for software-lean; selects the same roles\n', listing)
        self.assertIn(f'  {"software-lean":15} {", ".join(lean)}\n', listing)
        self.assertEqual(b.PRESETS['web'], ['implementer', 'frontend-tester', 'integration-tester', 'ux-designer'])
        self.assertEqual(b.PRESETS['full'], ['implementer', 'frontend-tester', 'integration-tester', 'security',
                                             'performance', 'ux-designer', 'documentation', 'auditor-advisor'])

    def test_profiles_of_retired_roles_are_reported_as_retired_and_left_alone(self):
        selection = ('--platforms', 'codex', 'antigravity', '--preset', 'core', '--with-agents-md')
        # An install made by the earlier catalog, where backend and frontend were managed roles of `core`.
        earlier = {name: dict(b.ROLES['implementer'], title=f'Earlier {name}') for name in ('backend', 'frontend')}
        with (patch.dict(b.ROLES, earlier),
              patch.dict(b.DETAILS, backend='Earlier backend duties.', frontend='Earlier frontend duties.'),
              patch.dict(b.PRESETS, core=['backend', 'frontend', 'integration-tester', 'auditor-advisor'])):
            self.assertEqual(self.run_cli(*selection, '--apply')[0], 0)
            self.assertEqual(self.run_cli(*selection, '--check')[0], 0)
        self.seed('.codex/agents/mine.toml',
                  b.codex_agent('documentation').replace('name = "documentation"', 'name = "mine"'))
        earlier_install = self.snapshot()
        retired = ['.codex/agents/backend.toml', '.codex/agents/frontend.toml',
                   '.agents/agents/backend.md', '.agents/agents/frontend.md']
        self.assertLessEqual(set(retired), set(earlier_install))

        rc, out, err = self.run_cli('--audit-team')
        self.assertEqual(rc, 0, err)
        self.assertIn('  antigravity ( 4): auditor-advisor, backend, frontend, integration-tester '
                      '(retired, folded into implementer: backend, frontend)\n', out)
        self.assertIn('  codex       ( 5): auditor-advisor, backend, frontend, integration-tester, mine '
                      '(custom: mine; retired, folded into implementer: backend, frontend)\n', out)
        self.assertIn('OVERLAP [retired] (2 roles): backend, frontend', out)
        self.assertNotIn('OVERLAP [custom]', out)
        self.assertEqual(self.snapshot(), earlier_install)

        # The same command with the current catalog adds the software-lean roles next to the retired profiles.
        rc, out, _ = self.run_cli(*selection, '--check')
        self.assertEqual(rc, 1)
        for path in retired:
            name = Path(path).name.split('.')[0]
            self.assertIn(f'RETIRED                  {path} ({name}; retired, folded into implementer; preserved)\n', out)
        self.assertIn('CUSTOM                   .codex/agents/mine.toml (outside selection; preserved)\n', out)
        self.assertIn('MISSING                  .codex/agents/implementer.toml', out)
        self.assertEqual(self.snapshot(), earlier_install)
        rewritten = {str(i.MANIFEST), *(b.ESCALATION_DOC.format(platform) for platform in ('codex', 'antigravity'))}
        for mode in (('--apply',), ('--refresh-managed', '--apply')):
            with self.subTest(mode=mode):
                rc, _, err = self.run_cli(*selection, *mode)
                self.assertEqual(rc, 0, err)
                after = self.snapshot()
                self.assertEqual({path: state for path, state in after.items() if path in earlier_install
                                  and path not in rewritten},
                                 {path: state for path, state in earlier_install.items() if path not in rewritten})
                self.assertEqual(set(after) - set(earlier_install),
                                 {'.codex/agents/implementer.toml', '.codex/agents/security.toml',
                                  '.agents/agents/implementer.md', '.agents/agents/security.md'})
                notes = (self.root / self.notes).read_text()
                for role in ('backend', 'frontend', 'implementer', 'security'):
                    self.assertEqual(notes.count(f'## `{role}`'), 1, role)
                self.assertIn('Earlier backend', (self.root / retired[0]).read_text())
                records = json.loads((self.root / i.MANIFEST).read_text())
                self.assertLessEqual(set(retired), set(records['files']))
                self.assertEqual(self.run_cli(*selection, '--check')[0], 0)

    def test_audit_uses_declared_names_and_reports_invalid_duplicate_drift_and_skills(self):
        body = b.codex_agent('documentation')
        self.seed(self.profile, body)
        self.seed('.codex/agents/duplicate.toml', body.replace('model_reasoning_effort = "medium"',
                                                              'model_reasoning_effort = "high"'))
        self.seed('.codex/agents/invalid.toml', 'name = [\n')
        self.seed('.codex/agents/incomplete.toml', 'name = "no-instructions"\n')
        self.seed('.codex/agents/mismatch.toml', body.replace('name = "documentation"', 'name = "custom-role"'))
        self.seed('.agents/skills/portable/SKILL.md', 'portable')
        self.seed('.claude/skills/native/SKILL.md', 'native')
        before = self.snapshot()
        rc, out, err = self.run_cli('--audit-team')
        self.assertEqual(rc, 0, err)
        for value in ('INVALID .codex/agents/invalid.toml', 'INVALID .codex/agents/incomplete.toml',
                      'FILENAME MISMATCH .codex/agents/mismatch.toml', "DUPLICATE NAME 'documentation'",
                      'KNOWN DRIFT .codex/agents/duplicate.toml: model_reasoning_effort', '(custom: custom-role)',
                      '.agents/skills ( 1): portable', '.claude/skills ( 1): native', 'trusted live session'):
            self.assertIn(value, out)
        self.assertEqual(self.snapshot(), before)
