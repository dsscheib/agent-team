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
                args = ['--roles', 'backend', 'documentation', '--with-agents-md', '--with-skills']
                for mode in (['--check'], ['--apply', '--skip-existing'], ['--refresh-managed', '--apply']):
                    rc, _, err = self.run_cli(*args, *mode, project=root)
                    self.assertEqual(rc, 2, err)
                    self.assertIn('nothing changed', err)
                    self.assertFalse((root / '.codex/agents/backend.toml').exists())
                self.assertEqual(sentinel.read_text(), 'outside')
                self.assertEqual(set(outside.iterdir()), {sentinel})

    def test_mount_redirect_in_a_selected_destination_is_rejected(self):
        self.seed(self.profile, 'some profile')
        def fake_mount(fd):
            return '2' if os.readlink(f'/proc/self/fd/{fd}').endswith('/agents') else '1'

        if not Path('/proc/self/fd').is_dir():
            self.skipTest('requires Linux proc descriptors')
        with patch('installer.mount_id', side_effect=fake_mount):
            rc, _, err = self.run_cli('--roles', 'documentation', 'backend', '--apply')
        self.assertEqual(rc, 2)
        self.assertIn('Unsafe mount redirect', err)
        self.assertFalse((self.root / '.codex/agents/backend.toml').exists())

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
        same_parent_missing = target.with_name('backend.toml').relative_to(self.root)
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
        selection = ('--roles', 'documentation', 'backend', '--with-agents-md')
        self.seed('.codex/agents/private.toml', b.codex_agent('frontend').replace('name = "frontend"', 'name = "private"'))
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
        with patch.dict(b.DETAILS, backend='New default backend instructions'):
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
        with (patch.dict(b.DETAILS, backend='New backend body', documentation='Changed documentation body'),
              patch.object(b, 'DELEGATION_SECTION', b.DELEGATION_SECTION + '\n- New generator rule.')):
            rc, out, _ = self.run_cli(*selection, '--refresh-managed')
            self.assertEqual(rc, 0)
            self.assertIn('WOULD WRITE', out)
            self.assertIn('New generator rule', out)
            self.assertIn('Preserved', out)
            self.assertEqual(self.snapshot(), before)
            self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
            self.assertIn('New backend body', (profile.parent / 'backend.toml').read_text())
            self.assertEqual(stat.S_IMODE(profile.stat().st_mode), 0o600)
            self.assertEqual(profile.read_bytes(), before[str(self.profile)][0])
            self.assertEqual(notes.read_bytes(), before[str(self.notes)][0])
            self.assertIn('New generator rule', agents.read_text())
            self.assertTrue(agents.read_text().endswith('Keep this exact.\n'))
            after = self.snapshot()
            self.assertEqual(self.run_cli(*selection, '--refresh-managed', '--apply')[0], 0)
            self.assertEqual(self.snapshot(), after)

    def test_legacy_refresh_only_adopts_exact_files_sections_and_patterns(self):
        selection = ('--preset', 'kicad-lean', '--roles', 'documentation', 'backend',
                     '--with-agents-md', '--with-tools')
        exact = b.codex_agent('documentation')
        self.seed(self.profile, exact)
        custom = self.seed('.codex/agents/backend.toml', '# custom legacy\n')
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
        self.assertNotIn('.codex/agents/backend.toml', records['files'])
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
        self.assertEqual(self.run_cli(*args, '--platforms', 'claude', '--roles', 'frontend')[0], 0)
        self.assertEqual(self.run_cli(*args, '--platforms', 'codex', '--roles', 'backend')[0], 0)
        codex = (self.root / self.notes).read_text()
        claude = (self.root / b.ESCALATION_DOC.format('claude')).read_text()
        self.assertIn('## `documentation`', codex)
        self.assertIn('## `backend`', codex)
        self.assertNotIn('## `frontend`', codex)
        self.assertIn('## `frontend`', claude)
        self.assertNotIn('## `documentation`', claude)
        self.assertTrue((self.root / self.profile).exists())
        before = self.snapshot()
        self.assertEqual(self.run_cli(*args, '--platforms', 'codex', '--roles', 'backend')[0], 0)
        self.assertEqual(self.snapshot(), before)

    def test_skip_conflicting_profile_does_not_claim_it_is_installed(self):
        self.seed(self.profile, b.codex_agent('backend').replace('name = "backend"', 'name = "custom"'))
        rc, _, _ = self.run_cli('--roles', 'documentation', 'backend', '--with-agents-md',
                                '--apply', '--skip-existing')
        self.assertEqual(rc, 0)
        text = (self.root / self.notes).read_text()
        self.assertIn('## `backend`', text)
        self.assertNotIn('## `documentation`', text)

    def test_codex_alias_does_not_create_or_bless_duplicate_declared_names(self):
        alias = Path('.codex/agents/my-docs.toml')
        original = b.codex_agent('documentation') + '# user note\n'
        self.seed(alias, original)
        selection = ('--roles', 'documentation', 'backend', '--with-agents-md')
        before = self.snapshot()
        rc, out, _ = self.run_cli(*selection, '--apply')
        self.assertEqual(rc, 2)
        self.assertIn('ROLE NAME CONFLICT', out)
        self.assertIn(str(alias), out)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.run_cli(*selection, '--apply', '--skip-existing')[0], 0)
        self.assertFalse((self.root / self.profile).exists())
        self.assertTrue((self.root / '.codex/agents/backend.toml').exists())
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
        self.assertEqual(self.run_cli('--check', '--roles', 'backend', '--apply')[0], 2)
        self.seed(i.MANIFEST, '{"format": 999, "files": {}, "sections": {}}')
        before = self.snapshot()
        rc, _, err = self.run_cli('--check', '--roles', 'backend')
        self.assertEqual(rc, 2)
        self.assertIn('invalid managed-content format', err)
        self.assertEqual(self.snapshot(), before)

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
