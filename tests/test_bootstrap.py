import contextlib
import importlib.util
import io
import json
import math
import os
import tempfile
import tomllib
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


b = load(ROOT / 'bootstrap.py')

class BootstrapTests(unittest.TestCase):
    def test_codex_agents_are_standalone_files(self):
        for role in b.ROLES:
            parsed = tomllib.loads(b.codex_agent(role))
            self.assertEqual(parsed['name'], role)
            self.assertEqual(parsed['description'], b.ROLES[role]['description'])
            self.assertEqual(parsed.get('model'), b.ROLES[role]['codex_model'] or None)
            self.assertEqual(parsed.get('model_reasoning_effort'), b.ROLES[role]['codex_effort'] or None)
            self.assertIn('developer_instructions', parsed)
            self.assertNotIn('sandbox_mode', parsed)
            self.assertNotIn('features', parsed)

    def test_codex_reviewers_keep_the_shell_they_read_source_with(self):
        # Regression: with shell_tool = false a Codex reviewer could not open source and audited from excerpts.
        reviewers = [role for role in b.ROLES if not b.caps(role)['run']]
        self.assertIn('auditor-advisor', reviewers)
        for role in reviewers:
            self.assertNotIn('shell_tool', b.codex_agent(role))
            instructions = tomllib.loads(b.codex_agent(role))['developer_instructions']
            self.assertIn('Do not edit project files or run commands that change state.', instructions)
            self.assertNotIn('Bash', b.claude_agent(role).split('---')[1])

    def test_leaves_codex_config_and_existing_agents_alone(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'.codex/agents').mkdir(parents=True)
            config = 'model = "custom-parent"\n[agents]\nmax_threads = 2\n'
            (p/'.codex/config.toml').write_text(config)
            (p/'.codex/agents/existing.toml').write_text('name = "existing"\n')
            args = ['--project',td,'--platforms','codex','claude','copilot','antigravity','--roles','implementer','auditor-advisor','--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args),0)
            self.assertEqual((p/'.codex/config.toml').read_text(), config)
            self.assertEqual((p/'.codex/agents/existing.toml').read_text(),'name = "existing"\n')
            for path in ('.codex/agents/implementer.toml', '.github/agents/auditor-advisor.agent.md',
                         '.agents/agents/auditor-advisor.md', '.claude/agents/auditor-advisor.md'):
                self.assertTrue((p/path).exists(), path)
            self.assertFalse(any(p.glob('.codex/*.bak')))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args),0)

    def test_second_install_adds_roles(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project',td,'--roles','implementer','--apply']),0)
                self.assertEqual(b.main(['--project',td,'--roles','implementer','documentation','--apply']),0)
            self.assertEqual(sorted(f.name for f in (p/'.codex/agents').iterdir()),
                             ['documentation.toml','implementer.toml'])

    def test_dry_run_does_not_write(self):
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project',td,'--preset','software-lean']),0)
            self.assertEqual(list(Path(td).iterdir()),[])

    def test_conflicts_do_not_change_project(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)
            (p/'.claude/agents').mkdir(parents=True)
            conflict=p/'.claude/agents/implementer.md'
            conflict.write_text('custom')
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(b.main(['--project',td,'--platforms','claude','--roles','implementer','documentation','--apply']),2)
            self.assertFalse((p/'.claude/agents/documentation.md').exists())
            self.assertEqual(conflict.read_text(),'custom')

    def test_inspectors_run_commands_but_do_not_edit(self):
        claude = b.claude_agent('frontend-tester')
        self.assertIn('Bash', claude)
        self.assertNotIn('Edit', claude.split('---')[1])
        self.assertIn('"execute"', b.copilot_agent('performance'))
        self.assertNotIn('"edit"', b.copilot_agent('performance'))
        agy_perf_fm = b.antigravity_agent('performance').split('---')[1]
        self.assertIn('run_command', agy_perf_fm)
        self.assertNotIn('edit_file', agy_perf_fm)
        self.assertNotIn('write_file', agy_perf_fm)
        self.assertNotIn('shell_tool', b.codex_agent('performance'))
        self.assertNotIn('shell_tool', b.codex_agent('security'))
        self.assertNotIn('Bash', b.claude_agent('security').split('---')[1])

    def test_claude_agents_set_effort_skill_and_web_tools(self):
        for role, info in b.ROLES.items():
            with self.subTest(role=role):
                fm = b.claude_agent(role).split('---')[1]
                tools = next(line for line in fm.splitlines() if line.startswith('tools: '))[7:].split(', ')
                self.assertIn(f'effort: {info["claude_effort"]}', fm)
                self.assertIn('Skill', tools)
                web = {'WebSearch', 'WebFetch'} <= set(tools)
                self.assertEqual(web, role in b.WEB_RESEARCH_ROLES)
                self.assertFalse(({'WebSearch', 'WebFetch'} & set(tools)) and not web)
                # Effort follows the model: Opus roles start at High; Haiku, Sonnet and Fable at Medium,
                # so every escalation step (e.g. Sonnet High, Fable High) is a real step up.
                expected = 'high' if info['claude_model'] == 'opus' else 'medium'
                self.assertEqual(info['claude_effort'], expected)
        self.assertEqual((b.ROLES['documentation']['claude_model'],
                          b.ROLES['documentation']['escalation']['claude_model']), ('haiku', 'sonnet'))
        self.assertIn('- Escalation: `sonnet`, medium', b.role_note('documentation', 'claude'))
        saved = b.ROLES['implementer']['claude_effort']
        try:
            b.ROLES['implementer']['claude_effort'] = 'extreme'
            with self.assertRaisesRegex(ValueError, 'claude_effort'):
                b.caps('implementer')
        finally:
            b.ROLES['implementer']['claude_effort'] = saved

    def test_only_documented_tool_names(self):
        disallowed_agy = ('find_by_name', 'view_file', 'grep_search', 'write_to_file', 'replace_file_content')
        for role in b.ROLES:
            agy_fm = b.antigravity_agent(role).split('---')[1]
            for legacy in disallowed_agy:
                self.assertNotIn(legacy, agy_fm, f'{role}: {legacy}')
            fm = b.copilot_agent(role).split('---')[1]
            self.assertNotIn('"grep"', fm)
            self.assertNotIn('"glob"', fm)

    def test_antigravity_policies_tools_and_guidance(self):
        self.assertLessEqual(b.WEB_RESEARCH_ROLES, set(b.ROLES))
        self.assertIn('component-engineer', b.WEB_RESEARCH_ROLES)
        for role in b.ROLES:
            c = b.caps(role)
            fm = b.antigravity_agent(role).split('---')[1]
            self.assertIn('model: inherit', fm, role)
            self.assertIn('subagent: true', fm, role)
            self.assertIn('  - read_file', fm, role)
            expected_main = 'mainAgent: true' if b.ROLES[role]['kind'] == 'reviewer' else 'mainAgent: false'
            self.assertIn(expected_main, fm, role)
            if role in b.WEB_RESEARCH_ROLES:
                self.assertIn('  - search_web', fm, role)
            else:
                self.assertNotIn('search_web', fm, role)
            if c['run']:
                self.assertIn('commandExecutionPolicy: sandbox', fm, role)
                self.assertNotIn('commandExecutionPolicy: off', fm, role)
                self.assertIn('  - run_command', fm, role)
            else:
                self.assertIn('commandExecutionPolicy: off', fm, role)
                self.assertNotIn('commandExecutionPolicy: sandbox', fm, role)
                self.assertNotIn('run_command', fm, role)
            if c['edit']:
                self.assertIn('  - write_file', fm, role)
                self.assertIn('  - edit_file', fm, role)
            else:
                self.assertNotIn('write_file', fm, role)
                self.assertNotIn('edit_file', fm, role)
            self.assertNotIn('argon', b.antigravity_agent(role).lower(), role)
        self.assertNotIn('read_file', b.STARTER_AGENTS_MD)
        notes = b.escalation_doc_header('antigravity')
        for expected in ('Orchestrator', 'Executor', '/swarm', '/run-workflow', '/boost', '/goal',
                         'agy --agent', '~/.config', 'workspace: "share"'):
            self.assertIn(expected, notes)
        self.assertNotIn('Swarm (/teamwork)', notes)
        self.assertNotIn('argon', notes.lower())

    def test_copilot_astra_roles_pin_gpt_6_2_astra(self):
        pinned = b.copilot_agent('security').split('---')[1].splitlines()
        self.assertIn('model: gpt-6.2-astra', pinned)
        # Copilot CLI 1.0.114 warns "unknown field ignored" for modelPolicy and models.
        self.assertFalse(any(line.startswith('models') for line in pinned))
        self.assertIn('model-policy: required', pinned)
        self.assertFalse(any(line.startswith('modelPolicy') for line in pinned))
        inherited = b.copilot_agent('performance').split('---')[1].splitlines()
        self.assertFalse(any(line.startswith('model') for line in inherited))

    def test_copilot_mai_models_are_preferred_not_required(self):
        expected = {'implementer': 'mai-code-2', 'frontend-tester': 'mai-code-2', 'integration-tester': 'mai-code-2',
                    'ux-designer': 'mai-code-2', 'documentation': 'mai-code-2-flash'}
        self.assertEqual({r: i['copilot_model'] for r, i in b.ROLES.items() if i['copilot_model'].startswith('mai-')},
                         expected)
        for role, model in expected.items():
            fm = b.copilot_agent(role).split('---')[1].splitlines()
            self.assertIn(f'model: {model}', fm)
            self.assertIn('model-policy: preferred', fm)
            self.assertFalse(any(line.startswith('models:') for line in fm))
            self.assertFalse(b.copilot_required(role))
        # A preferred default still escalates to a stronger model on the task call.
        self.assertIn('- Escalation: `gpt-6.2-sol`, medium', b.role_note('documentation', 'copilot'))
        saved = dict(b.ROLES['documentation'])
        try:
            b.ROLES['documentation']['copilot_model_policy'] = 'sometimes'
            with self.assertRaisesRegex(ValueError, 'copilot_model_policy'):
                b.copilot_agent('documentation')
            del b.ROLES['documentation']['copilot_model_policy']
            with self.assertRaisesRegex(ValueError, 'required Copilot model'):
                b.caps('documentation')
        finally:
            b.ROLES['documentation'].clear()
            b.ROLES['documentation'].update(saved)

    def test_frontmatter_survives_yaml_special_characters(self):
        saved = b.ROLES['implementer']['description']
        try:
            b.ROLES['implementer']['description'] = 'Owns APIs: auth, "quotes" and # hashes'
            for gen in (b.claude_agent, b.copilot_agent, b.antigravity_agent):
                line = [l for l in gen('implementer').splitlines() if l.startswith('description: ')][0]
                self.assertEqual(json.loads(line[len('description: '):]), b.ROLES['implementer']['description'])
        finally:
            b.ROLES['implementer']['description'] = saved

    def test_list_does_not_need_project(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(b.main(['--list']),0)
        self.assertIn('inspector', out.getvalue())

    def test_missing_project_is_an_error(self):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            b.main(['--preset','software-lean'])

    def test_catalog_domains_and_presets_are_consistent(self):
        self.assertEqual(set(b.ROLES), set(b.DETAILS))
        for role, info in b.ROLES.items():
            self.assertIn(info['domain'], b.DOMAIN_DIRS, role)
            b.caps(role)
        for name, members in b.PRESETS.items():
            self.assertTrue(set(members) <= set(b.ROLES), name)
        self.assertEqual({b.ROLES[r]['domain'] for r in b.PRESETS['full']}, {'software'})

    def test_domain_roles_get_domain_practices(self):
        self.assertIn('KiCad 10 electronics operating principles', b.body('pcb-layout'))
        self.assertIn('FreeCAD mechanical', b.body('cad-verifier'))
        self.assertNotIn('Never assume a language, framework', b.body('pcb-layout'))
        self.assertIn('Never assume a language, framework', b.body('implementer'))
        self.assertIn('review-only', b.body('hardware-auditor'))
        self.assertNotIn('shell_tool', b.codex_agent('mechanical-auditor'))
        self.assertNotIn('Edit', b.claude_agent('cad-verifier').split('---')[1])
        self.assertIn('Bash', b.claude_agent('cad-verifier').split('---')[1])

    def test_hardware_and_mechanical_install_on_all_platforms(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            args = ['--project', td, '--platforms', 'codex', 'claude', 'copilot', 'antigravity',
                    '--preset', 'kicad-core', 'freecad-core', '--with-tools', '--with-agents-md', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
            for role in b.PRESETS['kicad-core'] + b.PRESETS['freecad-core']:
                for path in (f'.codex/agents/{role}.toml', f'.claude/agents/{role}.md',
                             f'.github/agents/{role}.agent.md', f'.agents/agents/{role}.md'):
                    self.assertTrue((p/path).is_file(), path)
            for tool in ('tools/kicad/verify.py', 'tools/kicad/fabrication_export.py', 'tools/kicad/check_availability.py',
                         'tools/kicad/layout_metrics.py',
                         'tools/freecad/inspect_model.py',
                         'tools/freecad/check_build_volume.py', 'docs/electronics/release-checklist.md',
                         'docs/mechanical/slicing.md', 'scripts/create_parametric_plate.py'):
                self.assertTrue((p/tool).is_file(), tool)
            self.assertTrue(os.access(p/'tools/kicad/verify.py', os.X_OK))
            agents = (p/'AGENTS.md').read_text()
            self.assertIn('## Electronics (KiCad)', agents)
            self.assertIn('## Mechanical (FreeCAD)', agents)
            self.assertNotIn('## Tech stack', agents)
            self.assertFalse((p/'.codex/config.toml').exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)

    def test_tools_only_with_flag_and_only_for_selected_domains(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'kicad-core', '--apply']), 0)
            self.assertFalse((p/'tools').exists())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'kicad-core', '--with-tools', '--apply']), 0)
            self.assertTrue((p/'tools/kicad').is_dir())
            self.assertFalse((p/'tools/freecad').exists())

    def test_existing_agents_md_gets_missing_domain_sections_once(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'AGENTS.md').write_text('# Agent instructions\n\nProject rules.')
            args = ['--project', td, '--preset', 'kicad-core', '--with-agents-md', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
            text = (p/'AGENTS.md').read_text()
            self.assertTrue(text.startswith('# Agent instructions\n\nProject rules.\n\n<!-- agent-team:begin delegation -->\n'))
            self.assertIn('\n## Electronics (KiCad)\n', text)
            self.assertNotIn('## Model escalation:', text)
            self.assertNotIn('## Tech stack', text)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
                self.assertEqual(b.main(args[:-1] + ['--roles', 'cad-engineer', '--apply']), 0)
            text = (p/'AGENTS.md').read_text()
            for heading in ('## Agent delegation', '## Electronics (KiCad)', '## Mechanical (FreeCAD)'):
                self.assertEqual(text.count(heading), 1, heading)
        # An older KiCad-only AGENTS.md that already had Electronics + escalation gains ## Agent delegation on rerun.
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            legacy = ('# Project instructions\n\n'
                      + '\n\n'.join(b.context_sections(b.PRESETS['kicad-lean']))
                      + '\n\n## Model escalation: KiCad roles\n\nLegacy table.\n')
            (p/'AGENTS.md').write_text(legacy)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'kicad-lean', '--with-agents-md', '--apply']), 0)
            upgraded = (p/'AGENTS.md').read_text()
            self.assertEqual(upgraded.count('## Agent delegation'), 1)
            self.assertEqual(upgraded.count('## Electronics (KiCad)'), 1)
            self.assertEqual(upgraded.count('## Model escalation: KiCad roles'), 1)

    def test_tools_keep_reports_out_of_git(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'kicad-core', '--with-tools', '--apply']), 0)
            self.assertEqual((p/'.gitignore').read_text(), b.GITIGNORE_BLOCK)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'.gitignore').write_text('node_modules/')
            args = ['--project', td, '--preset', 'freecad-core', '--with-tools', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
                self.assertEqual(b.main(args), 0)
            self.assertEqual((p/'.gitignore').read_text(), 'node_modules/\nreports/\n')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'.gitignore').write_text('/reports\n')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'kicad-core', '--with-tools', '--apply']), 0)
            self.assertEqual((p/'.gitignore').read_text(), '/reports\n' + b.GITIGNORE_BLOCK.removeprefix('reports/\n'))
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'software-lean', '--with-tools', '--apply']), 0)
            self.assertFalse((Path(td)/'.gitignore').exists())

    def test_mixed_agents_md_keeps_software_starter(self):
        text = b.agents_md(['implementer', 'cad-engineer'])
        self.assertIn('## Tech stack', text)
        self.assertIn('## Mechanical (FreeCAD)', text)
        self.assertNotIn('## Model escalation:', text)
        self.assertEqual(b.agents_md(['implementer']), b.STARTER_AGENTS_MD)

    def test_escalation_rules_cover_each_domain_and_point_upward(self):
        rank = {'gpt-6.1-terra': 0, 'gpt-6.2-sol': 1, 'gpt-6.3-astra': 2, 'haiku': -1, 'sonnet': 0, 'opus': 1, 'fable': 2}
        for role, info in b.ROLES.items():
            rule = info.get('escalation')
            if not rule:
                continue
            for platform in ('codex', 'claude'):
                model = rule[f'{platform}_model']
                if not model:
                    continue
                default = (rank[info[f'{platform}_model']], b.EFFORTS.index(info.get(f'{platform}_effort') or 'medium'))
                target = (rank[model], b.EFFORTS.index(rule[f'{platform}_effort']))
                self.assertGreater(target, default, f'{role} {platform}')
                self.assertIn(f'Typical trigger: {rule["when"]}', b.role_note(role, platform))
        for platform, step in (('codex', '`gpt-6.2-sol`, medium'), ('claude', 'No higher step authored'),
                               ('copilot', '`gpt-6.2-sol`, medium')):
            self.assertIn(f'- Escalation: {step}', b.role_note('slicer-specialist', platform))
        broken = dict(b.ROLES['pcb-layout']['escalation'], claude_effort='extreme')
        saved = b.ROLES['pcb-layout']['escalation']
        try:
            b.ROLES['pcb-layout']['escalation'] = broken
            with self.assertRaises(ValueError):
                b.caps('pcb-layout')
        finally:
            b.ROLES['pcb-layout']['escalation'] = saved

    def test_copilot_escalation_respects_required_models(self):
        for role, info in b.ROLES.items():
            if rule := info.get('escalation'):
                with self.subTest(role=role):
                    model = rule.get('copilot_model')
                    effort = rule['copilot_effort']
                    cell = b.escalation_setting(rule, 'copilot')
                    if b.copilot_required(role):
                        self.assertFalse(model)
                        self.assertFalse((rule.get('mid') or {}).get('copilot_model'))
                        self.assertEqual(cell, f'Agent model, {effort}')
                    else:
                        self.assertIn(model, ('gpt-6.2-sol', 'gpt-6.2-astra', 'claude-opus-5.5'))
                        self.assertTrue(cell.endswith(f'`{model}`, {effort}'))
        saved = b.ROLES['security']['escalation']
        try:
            b.ROLES['security']['escalation'] = dict(saved, copilot_model='claude-opus-5.5')
            with self.assertRaisesRegex(ValueError, 'required Copilot model'):
                b.caps('security')
            b.ROLES['security']['escalation'] = dict(saved, copilot_effort='extreme')
            with self.assertRaisesRegex(ValueError, 'copilot_effort'):
                b.caps('security')
        finally:
            b.ROLES['security']['escalation'] = saved

    def test_escalation_reaches_opus_only_through_a_mid_tier_step(self):
        # Start cheap, then a mid-tier step, then the final setting: never a direct jump to Opus.
        rank = {'haiku': -1, 'sonnet': 0, 'opus': 1, 'fable': 2, 'claude-sonnet-5.5': 0, 'claude-opus-5.5': 1,
                'gpt-6.1-terra': 0, 'gpt-6.2-sol': 1, 'gpt-6.2-astra': 2, 'gpt-6.3-astra': 2}
        for role, info in b.ROLES.items():
            rule = info.get('escalation') or {}
            mid = rule.get('mid') or {}
            with self.subTest(role=role):
                if info['claude_model'] == 'sonnet' and rule.get('claude_model') == 'opus':
                    self.assertEqual((mid.get('claude_model'), mid.get('claude_effort')), ('sonnet', 'high'))
                if rule.get('copilot_model') == 'claude-opus-5.5':
                    self.assertEqual((mid.get('copilot_model'), mid.get('copilot_effort')),
                                     ('claude-sonnet-5.5', 'high'))
                for platform in ('codex', 'claude', 'copilot'):
                    if step := mid.get(f'{platform}_model'):
                        final = rule[f'{platform}_model']
                        self.assertLess((rank[step], b.EFFORTS.index(mid[f'{platform}_effort'])),
                                        (rank[final], b.EFFORTS.index(rule[f'{platform}_effort'])))
                        self.assertEqual(f'`{step}`, {mid[f"{platform}_effort"]} → `{final}`, '
                                         f'{rule[f"{platform}_effort"]}', b.escalation_setting(rule, platform))
                        if platform != 'copilot':  # a Copilot default may be the session model, which has no rank
                            default = (rank[info[f'{platform}_model']],
                                       b.EFFORTS.index(info.get(f'{platform}_effort') or 'medium'))
                            self.assertGreater((rank[step], b.EFFORTS.index(mid[f'{platform}_effort'])), default)
        expected = {'codex': ('No higher step authored', '`gpt-6.2-sol`, medium → `gpt-6.3-astra`, high'),
                    'claude': ('`sonnet`, high → `opus`, high', '`sonnet`, high → `opus`, high'),
                    'copilot': ('`claude-sonnet-5.5`, high → `claude-opus-5.5`, high',
                                '`gpt-6.2-sol`, medium → `gpt-6.2-astra`, high')}
        for platform, (tester, implementer) in expected.items():
            self.assertIn(f'- Escalation: {tester}', b.role_note('integration-tester', platform))
            self.assertIn(f'- Escalation: {implementer}', b.role_note('implementer', platform))
        # The software and mechanical auditors reach Fable only after Opus Extra High; the hardware
        # auditor, the last review before fabrication, starts on Fable and escalates its effort.
        for role in ('auditor-advisor', 'mechanical-auditor'):
            self.assertEqual(b.ROLES[role]['claude_model'], 'opus')
            self.assertIn('- Escalation: `opus`, xhigh → `fable`, high', b.role_note(role, 'claude'))
        self.assertEqual(b.ROLES['hardware-auditor']['claude_model'], 'fable')
        self.assertIn('- Escalation: `fable`, high', b.role_note('hardware-auditor', 'claude'))

    def test_implementer_starts_on_terra_medium_in_codex(self):
        profile = tomllib.loads(b.codex_agent('implementer'))
        self.assertEqual((profile['model'], profile['model_reasoning_effort']), ('gpt-6.1-terra', 'medium'))
        note = b.role_note('implementer', 'codex')
        self.assertIn('- Default: `gpt-6.1-terra`, medium', note)
        self.assertIn('- Typical trigger: New builds, substantial implementation,', note)

    def test_escalation_mid_step_is_validated(self):
        saved = b.ROLES['integration-tester']['escalation']
        try:
            for mid, message in (({'claude_model': 'sonnet', 'claude_effort': 'extreme'}, 'claude_effort'),
                                 ({'claude_effort': 'high'}, 'claude_model'),
                                 ({'codex_model': 'gpt-6.1-terra', 'codex_effort': 'high'}, 'final codex_model'),
                                 ({'gemini_model': 'x'}, 'unknown setting')):
                with self.subTest(mid=mid):
                    b.ROLES['integration-tester']['escalation'] = dict(saved, mid=mid)
                    with self.assertRaisesRegex(ValueError, message):
                        b.caps('integration-tester')
        finally:
            b.ROLES['integration-tester']['escalation'] = saved
        saved = b.ROLES['security']['escalation']
        try:
            b.ROLES['security']['escalation'] = dict(saved, mid={'copilot_model': 'claude-sonnet-5.5',
                                                                 'copilot_effort': 'high'})
            with self.assertRaisesRegex(ValueError, 'required Copilot model'):
                b.caps('security')
        finally:
            b.ROLES['security']['escalation'] = saved

    def test_escalation_rules_start_cheap_and_step_up(self):
        intro = b.DELEGATION_SECTION
        for term in ('independent evidence', 'noisy investigation', 'disjoint ownership',
                     'explicit paths', 'configured defaults', 'specific feedback', 'one available override',
                     'no higher step', 'ask the user', 'skills'):
            self.assertIn(term, intro)
        self.assertNotIn('`claude-opus-5.5` at the listed effort', b.escalation_doc_header('copilot'))
        self.assertIn('`claude-sonnet-5.5` at the listed supported effort', b.escalation_doc_header('copilot'))

    def test_agents_md_escalation_is_tool_neutral_and_tools_get_their_own_file(self):
        section = b.agents_md(['documentation'])
        for detail in ('task` call', 'reasoning_effort', 'Orchestrator', 'Swarm', 'gpt-6.2', 'opus', 'sonnet', 'Auto'):
            self.assertNotIn(detail, section)
        self.assertNotIn('## Model escalation', section)
        self.assertIn('`docs/agent-team/escalation-<tool>.md`', section)
        roles = b.PRESETS['web']
        for platform in b.PLATFORMS:
            doc = b.planned_files([platform], roles, True)[Path(b.ESCALATION_DOC.format(platform))]
            self.assertTrue(doc.startswith(f'# Model escalation: {b.TOOL_TITLES[platform]}\n'))
            self.assertIn(b.TOOL_NOTES[platform], doc)
            self.assertIn('## `implementer`', doc)
            self.assertNotIn('## `documentation`', doc)
            for other in set(b.PLATFORMS) - {platform}:
                self.assertNotIn(b.TOOL_NOTES[other], doc)
                self.assertNotIn(Path(b.ESCALATION_DOC.format(other)), b.planned_files([platform], roles, True))
        self.assertNotIn('## Software roles', b.planned_files(['antigravity'], roles, True)[
            Path(b.ESCALATION_DOC.format('antigravity'))])
        self.assertFalse(any('docs/agent-team' in str(p) for p in b.planned_files(['copilot'], roles, False)))

    def test_escalation_files_gain_only_installed_roles_on_rerun(self):
        with tempfile.TemporaryDirectory() as td:
            base = ['--project', td, '--platforms', 'claude', 'copilot', '--with-agents-md', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(base + ['--preset', 'web']), 0)
            doc = Path(td) / b.ESCALATION_DOC.format('copilot')
            first = doc.read_text()
            self.assertIn('## `ux-designer`', first)
            self.assertNotIn('## `pcb-layout`', first)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(base + ['--preset', 'kicad-core']), 0)
                self.assertEqual(b.main(base + ['--preset', 'kicad-core']), 0)
            text = doc.read_text()
            self.assertTrue(text.startswith(first))
            self.assertEqual(text.count('## `pcb-layout`'), 1)
            self.assertNotIn('## `firmware`', text)
            self.assertEqual(text.count('# Model escalation: Copilot CLI'), 1)

    def test_pcb_layout_priorities_come_from_the_requirements_template(self):
        self.assertIn('Layout priorities section of docs/electronics/design-requirements.md', b.body('pcb-layout'))
        template = ROOT / 'domains/kicad/files/docs/electronics/design-requirements.md'
        self.assertIn('\n## Layout priorities\n', template.read_text())

    def test_every_domain_tells_specialists_to_ask_for_escalation(self):
        for role in ('implementer', 'pcb-layout', 'cad-verifier'):
            self.assertIn('needs escalation', b.body(role))

    def test_specialist_escalation_paths_refer_to_their_platform_only(self):
        roles = ['implementer', 'circuit-designer', 'cad-verifier']
        files = b.planned_files(b.PLATFORMS, roles, True)
        for platform, (path_for, _) in b.GENERATORS.items():
            expected = b.ESCALATION_DOC.format(platform)
            self.assertIn(Path(expected), files)
            for role in roles:
                profile = files[path_for(role)]
                self.assertIn(expected, profile)
                self.assertIn('If the notes are absent', profile)
                self.assertNotIn('under Model escalation in', profile)
                for other in set(b.PLATFORMS) - {platform}:
                    self.assertNotIn(b.ESCALATION_DOC.format(other), profile)
        self.assertNotIn('Typical trigger', b.role_note('slicer-specialist', 'claude'))

    def test_claude_md_imports_agents_md_only_for_claude(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--preset', 'software-lean', '--with-agents-md', '--apply']), 0)
            self.assertFalse((p/'CLAUDE.md').exists())
            args = ['--project', td, '--platforms', 'claude', '--preset', 'software-lean', '--with-agents-md', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
            self.assertEqual((p/'CLAUDE.md').read_text().splitlines()[1], '@AGENTS.md')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'CLAUDE.md').write_text('# Rules\n\nBe careful.')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args[:1] + [td] + args[2:]), 0)
                self.assertEqual(b.main(args[:1] + [td] + args[2:]), 0)
            self.assertTrue((p/'CLAUDE.md').read_text().startswith('# Rules\n\nBe careful.\n\n'))
            self.assertEqual((p/'CLAUDE.md').read_text().splitlines().count('@AGENTS.md'), 1)
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/'CLAUDE.md').write_text('@./AGENTS.md\n')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args[:1] + [td] + args[2:]), 0)
            self.assertEqual((p/'CLAUDE.md').read_text(), '@./AGENTS.md\n')

    def test_kicad_verify_checks_only_root_schematics(self):
        verify = load(ROOT/'domains/kicad/files/tools/kicad/verify.py')
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            for name in ('board.kicad_pro', 'board.kicad_sch', 'board.kicad_pcb', 'subsheet.kicad_sch'):
                (p/name).write_text('')
            self.assertEqual([(c, s.name) for _, c, s in verify.checks(p)],
                             [('erc', 'board.kicad_sch'), ('drc', 'board.kicad_pcb')])

    def test_kicad_doctor_prefers_kicad_python_env_then_default_venv(self):
        doctor = load(ROOT/'domains/kicad/files/tools/kicad/doctor.py')
        with tempfile.TemporaryDirectory() as td:
            custom = Path(td)/'python'
            custom.write_text('')
            saved = os.environ.get('KICAD_PYTHON')
            try:
                os.environ['KICAD_PYTHON'] = str(custom)
                found = doctor.kipy_interpreters()
            finally:
                if saved is None:
                    os.environ.pop('KICAD_PYTHON')
                else:
                    os.environ['KICAD_PYTHON'] = saved
            self.assertEqual(found[0], str(custom))
            self.assertEqual(found[-1], doctor.sys.executable)
            self.assertTrue(str(doctor.DEFAULT_VENV_PYTHON).endswith('.local/share/kicad-python/bin/python'))

    def test_build_volume_check(self):
        check = load(ROOT/'domains/freecad/files/tools/freecad/check_build_volume.py')
        with tempfile.TemporaryDirectory() as td:
            report = Path(td)/'r.json'
            report.write_text(json.dumps({'shapes': [{'object': 'Pad', 'envelope_mm': [250, 60, 3]}]}))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check.main([str(report), '--volume', '220', '220', '270']), 0)  # fits when rotated onto Z
                self.assertEqual(check.main([str(report), '--volume', '200', '200', '200']), 2)
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                check.main([str(report)])
            self.assertEqual(cm.exception.code, 2)

    def test_availability_credentials_env_wins_and_files_fill_gaps(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d/'digikey.env').write_text('DIGIKEY_CLIENT_ID=file-id\nexport DIGIKEY_CLIENT_SECRET="file-secret"\n# c\n')
            (d/'mouser.env').write_text('MOUSER_API_KEY=file-key\nUNRELATED=x\n')
            for f in d.iterdir():
                f.chmod(0o600)
            creds, warnings = avail.load_credentials(d, {'DIGIKEY_CLIENT_ID': 'env-id'})
            self.assertEqual(creds, {'DIGIKEY_CLIENT_ID': 'env-id', 'DIGIKEY_CLIENT_SECRET': 'file-secret',
                                     'MOUSER_API_KEY': 'file-key'})
            self.assertEqual(warnings, [])
            (d/'mouser.env').chmod(0o644)
            self.assertEqual(len(avail.load_credentials(d, {})[1]), 1)
            self.assertEqual(avail.load_credentials(d/'missing', {}), ({}, []))

    def test_availability_reads_bom_and_merges_repeated_mpns(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        with tempfile.TemporaryDirectory() as td:
            bom = Path(td)/'bom.csv'
            bom.write_text('Reference,Value,MPN,Qty\nU1,6502,W65C02S6TPG-14,1\nC1,0.1u,~,3\n'
                           'U4,74HC00,SN74HC00N,1\nU9,74HC00,sn74hc00n,2\n')
            self.assertEqual(avail.read_bom(bom), [('W65C02S6TPG-14', 1), ('SN74HC00N', 3)])
            bom.write_text('Reference,Value\nU1,6502\n')
            with self.assertRaises(ValueError):
                avail.read_bom(bom)

    def test_availability_parses_digikey_and_mouser(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        prod = {'ManufacturerProductNumber': 'SN74HC00N', 'Manufacturer': {'Name': 'Texas Instruments'},
                'QuantityAvailable': 10366, 'ProductStatus': {'Status': 'Active'}, 'DatasheetUrl': 'ds',
                'ProductUrl': 'url', 'ProductVariations': [
                    {'DigiKeyProductNumber': 'reel', 'MinimumOrderQuantity': 2000,
                     'QuantityAvailableforPackageType': 9000, 'StandardPricing': [{'BreakQuantity': 2000, 'UnitPrice': 0.2}]},
                    {'DigiKeyProductNumber': '296-1563-5-ND', 'MinimumOrderQuantity': 1, 'PackageType': {'Name': 'Tube'},
                     'QuantityAvailableforPackageType': 1366,
                     'StandardPricing': [{'BreakQuantity': 1, 'UnitPrice': 0.78}, {'BreakQuantity': 10, 'UnitPrice': 0.6}]}]}
        row = avail.parse_digikey({'ExactMatches': [prod], 'Products': [prod]}, 'sn74hc00n', 12)
        self.assertEqual((row['verdict'], row['distributor_pn'], row['unit_price'], row['currency'], row['price_break_qty']),
                         ('OK', '296-1563-5-ND', 0.6, 'USD', 10))
        self.assertNotIn('share', row['note'])
        self.assertEqual(avail.parse_digikey({'Products': [prod]}, 'SN74HC00N', 2000)['verdict'], 'OK')
        self.assertEqual(avail.parse_digikey({'Products': [prod]}, 'SN74HC00N', 20000)['verdict'], 'LOW_STOCK')
        obsolete = dict(prod, ProductStatus={'Status': 'Obsolete'})
        self.assertEqual(avail.parse_digikey({'Products': [obsolete]}, 'SN74HC00N', 1)['verdict'], 'NOT_ACTIVE')
        self.assertEqual(avail.parse_digikey({'Products': []}, 'SN74HC00N', 1)['verdict'], 'NOT_FOUND')

        part = {'ManufacturerPartNumber': 'W65C02S6TPG-14', 'Manufacturer': 'Western Design Center (WDC)',
                'MouserPartNumber': '955-W65C02S6TPG-14', 'Availability': '750 In Stock', 'AvailabilityInStock': '750',
                'LifecycleStatus': None, 'Min': '1',
                'PriceBreaks': [{'Quantity': 1, 'Price': '$11.04'}, {'Quantity': 25, 'Price': '$9.50'}]}
        row = avail.parse_mouser({'Errors': [], 'SearchResults': {'Parts': [part]}}, 'W65C02S6TPG-14', 1)
        self.assertEqual((row['verdict'], row['stock'], row['lifecycle'], row['unit_price'], row['currency']),
                         ('OK', 750, 'Active', 11.04, 'USD'))
        nrnd = dict(part, LifecycleStatus='Not Recommended for New Designs')
        self.assertEqual(avail.parse_mouser({'SearchResults': {'Parts': [nrnd]}}, 'W65C02S6TPG-14', 1)['verdict'], 'NOT_ACTIVE')
        gone = dict(part, AvailabilityInStock=None, Availability='On Order')
        self.assertEqual(avail.parse_mouser({'SearchResults': {'Parts': [gone]}}, 'W65C02S6TPG-14', 1)['verdict'], 'OUT_OF_STOCK')
        with self.assertRaises(LookupError):
            avail.parse_mouser({'Errors': [{'Message': 'Invalid key'}]}, 'X', 1)

    def test_availability_parses_feeder(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        prod = {'PartId': 5, 'ManufacturerProductNumber': 'RC0805FR-0710KL', 'Manufacturer': 'Yageo',
                'QuantityOnHand': 50, 'QuantityReserved': 4, 'QuantityAvailable': 46, 'UnitPrice': 0.05,
                'Location': {'Path': 'Cabinet 1 › Bin A-01', 'Section': 'Front'},
                'ProductUrl': 'https://feeder.example/parts/5'}
        data = {'Results': [{'PartNumber': 'rc0805fr-0710kl', 'Products': [prod]}]}
        row = avail.parse_feeder(data, 'rc0805fr-0710kl', 40)
        self.assertEqual((row['verdict'], row['stock'], row['distributor'], row['distributor_pn'], row['unit_price'],
                          row['currency'], row['lifecycle'], row['product_url']),
                         ('OK', 46, 'Feeder', 'part 5', 0.05, '', 'on hand', 'https://feeder.example/parts/5'))
        self.assertIn('Cabinet 1 › Bin A-01 (Front): 46', row['note'])
        self.assertIn('4 more reserved', row['note'])
        self.assertEqual(avail.parse_feeder(data, 'X', 47)['verdict'], 'LOW_STOCK')
        # Stored in two places: the available quantities add up; a part not put away has no location.
        loose = dict(prod, PartId=9, QuantityReserved=0, QuantityAvailable=10, Location=None)
        two = avail.parse_feeder({'Results': [{'Products': [prod, loose]}]}, 'X', 56)
        self.assertEqual((two['verdict'], two['stock'], two['distributor_pn']), ('OK', 56, 'part 5, part 9'))
        self.assertIn('not put away: 10', two['note'])
        none_left = dict(prod, QuantityReserved=50, QuantityAvailable=0)
        self.assertEqual(avail.parse_feeder({'Results': [{'Products': [none_left]}]}, 'X', 1)['verdict'], 'OUT_OF_STOCK')
        self.assertEqual(avail.parse_feeder({'Results': [{'Products': []}]}, 'X', 1)['verdict'], 'NOT_FOUND')
        self.assertEqual(avail.parse_feeder({}, 'X', 1)['verdict'], 'NOT_FOUND')

    def test_availability_feeder_url_must_be_https_except_on_this_computer(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        self.assertEqual(avail.feeder_base_url('https://feeder.example/'), 'https://feeder.example')
        self.assertEqual(avail.feeder_base_url('http://localhost:8085'), 'http://localhost:8085')
        self.assertEqual(avail.feeder_base_url('http://127.0.0.1:8085/'), 'http://127.0.0.1:8085')
        for bad in ('http://feeder.example', 'feeder.example', 'ftp://feeder.example', 'https://'):
            with self.assertRaises(ValueError):
                avail.feeder_base_url(bad)
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/'feeder.env').write_text('FEEDER_URL=https://feeder.example\nFEEDER_API_KEY=feeder_fake\n')
            (Path(td)/'feeder.env').chmod(0o600)
            creds, _ = avail.load_credentials(Path(td), {})
            self.assertEqual(creds, {'FEEDER_URL': 'https://feeder.example', 'FEEDER_API_KEY': 'feeder_fake'})
            saved = {k: os.environ.pop(k) for k in avail.SECRET_KEYS if k in os.environ}
            try:
                (Path(td)/'feeder.env').write_text('FEEDER_URL=http://feeder.example\nFEEDER_API_KEY=feeder_fake\n')
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(avail.main(['X', '--config-dir', td, '--output', td]), 2)
                self.assertIn('https://', err.getvalue())
                self.assertNotIn('feeder_fake', err.getvalue())
            finally:
                os.environ.update(saved)

    def test_availability_needs_credentials_and_passes_only_with_an_ok_distributor(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        saved = {k: os.environ.pop(k) for k in avail.SECRET_KEYS if k in os.environ}
        try:
            with tempfile.TemporaryDirectory() as td, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(avail.main(['X', '--config-dir', td, '--output', td]), 2)
        finally:
            os.environ.update(saved)

        class Fake:
            def __init__(self, name, verdict):
                self.name, self.verdict = name, verdict
            def lookup(self, mpn, needed):
                return avail.result(mpn, needed, self.name, verdict=self.verdict)
        rows, failures = avail.check([('A', 2)], [Fake('Digi-Key', 'NOT_FOUND'), Fake('Mouser', 'OK')], 3, 't')
        self.assertEqual((failures, [r['needed_qty'] for r in rows]), ([], [6, 6]))
        _, failures = avail.check([('A', 1)], [Fake('Digi-Key', 'LOW_STOCK')], 1, 't')
        self.assertEqual(failures, ['A'])
        _, failures = avail.check([('A', 1)], [Fake('Feeder', 'OK'), Fake('Digi-Key', 'NOT_ACTIVE')], 1, 't')
        self.assertEqual(failures, [])

    def test_availability_search_parses_both_distributors(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        prod = {'ManufacturerProductNumber': 'LDD-700L', 'Manufacturer': {'Name': 'MEAN WELL USA Inc.'},
                'QuantityAvailable': 133, 'ProductStatus': {'Status': 'Active'}, 'DatasheetUrl': 'ds', 'ProductUrl': 'url',
                'Description': {'ProductDescription': 'LED DRIVER CC DC/DC', 'DetailedDescription': 'LED Driver IC 700mA'},
                'Category': {'Name': 'Power Supplies', 'ChildCategories': [{'Name': 'LED Drivers', 'ChildCategories': []}]},
                'Parameters': [{'ParameterText': 'Current - Output', 'ValueText': '700mA'},
                               {'ParameterText': 'Dimming', 'ValueText': 'PWM'}],
                'ProductVariations': [{'DigiKeyProductNumber': '1866-LDD-700L-ND', 'MinimumOrderQuantity': 1,
                                       'QuantityAvailableforPackageType': 133,
                                       'StandardPricing': [{'BreakQuantity': 1, 'UnitPrice': 9.5}]}]}
        rows = avail.parse_digikey_search({'ExactMatches': [prod], 'Products': [prod]})
        self.assertEqual(len(rows), 1)  # ExactMatches repeats Products
        row = rows[0]
        self.assertEqual((row['distributor'], row['mpn'], row['category'], row['stock'], row['active'],
                          row['distributor_pn'], row['unit_price'], row['currency'], row['description']),
                         ('Digi-Key', 'LDD-700L', 'LED Drivers', 133, True, '1866-LDD-700L-ND', 9.5, 'USD',
                          'LED Driver IC 700mA'))
        self.assertEqual(row['parameters'], 'Current - Output: 700mA; Dimming: PWM')
        self.assertEqual(set(row), set(avail.SEARCH_FIELDS))

        part = {'ManufacturerPartNumber': 'IRM-03-3.3', 'Manufacturer': 'MEAN WELL', 'MouserPartNumber': '709-IRM03-3.3',
                'Description': 'Switching Power Supplies 3W 3.3V', 'Category': 'Switching Power Supplies',
                'AvailabilityInStock': '1396', 'LifecycleStatus': None, 'Min': '1',
                'PriceBreaks': [{'Quantity': 1, 'Price': '$7.20'}],
                'ProductAttributes': [{'AttributeName': 'Output Voltage', 'AttributeValue': '3.3 V'}]}
        row = avail.parse_mouser_search({'Errors': [], 'SearchResults': {'Parts': [part]}})[0]
        self.assertEqual((row['distributor'], row['stock'], row['lifecycle'], row['active'], row['unit_price'],
                          row['currency'], row['parameters']),
                         ('Mouser', 1396, 'Active', True, 7.2, 'USD', 'Output Voltage: 3.3 V'))
        self.assertEqual(avail.parse_mouser_search({'SearchResults': {'Parts': []}}), [])
        with self.assertRaises(LookupError):
            avail.parse_mouser_search({'Errors': [{'Message': 'Invalid key'}]})

    def test_availability_search_filters_sorts_and_reports_errors(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')

        def row(mpn, stock, active, parameters=''):
            return avail.search_result('X', mpn, {'stock': stock, 'active': active, 'lifecycle': 'Active'},
                                       description='LED driver', category='LED Drivers', parameters=parameters)

        class Fake:
            def __init__(self, name, rows=None, error=None):
                self.name, self.rows, self.error, self.calls = name, rows or [], error, []
            def search(self, keywords, limit, in_stock):
                self.calls.append((keywords, limit, in_stock))
                if self.error:
                    raise LookupError(self.error)
                return [dict(r) for r in self.rows]

        dk = Fake('Digi-Key', [row('A', 5, True, 'Dimming: 0-10V'), row('B', 0, True, 'Dimming: PWM'),
                               row('C', 900, False, 'Dimming: 0-10V')])
        mouser = Fake('Mouser', error='HTTP 403 Forbidden')
        rows, errors = avail.run_search('led driver', [dk, mouser], 10, 't')
        self.assertEqual(([r['mpn'] for r in rows], errors), (['C', 'A', 'B'], ['Mouser: HTTP 403 Forbidden']))
        self.assertEqual(rows[0]['searched_at_utc'], 't')
        self.assertEqual(dk.calls, [('led driver', 10, False)])
        rows, _ = avail.run_search('led driver', [dk], 10, 't', in_stock=True, active=True)
        self.assertEqual([r['mpn'] for r in rows], ['A'])
        rows, _ = avail.run_search('led driver', [dk], 10, 't', require=['0-10v', 'led'])
        self.assertEqual([r['mpn'] for r in rows], ['C', 'A'])
        rows, _ = avail.run_search('led driver', [dk], 10, 't', require=['dali'])
        self.assertEqual(rows, [])

    def test_availability_search_command_line_rules(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stderr(io.StringIO()):
            for argv in (['X', '--search', 'led driver'], ['--search', '  '], ['--search', 'x', '--limit', '0'],
                         ['--search', 'x', '--limit', '51'], ['X', '--in-stock'], ['X', '--require', 'pwm'], []):
                with self.assertRaises(SystemExit) as cm:
                    avail.main(argv + ['--config-dir', td, '--output', td])
                self.assertEqual(cm.exception.code, 2, argv)
        saved = {k: os.environ.pop(k) for k in avail.CONFIG_KEYS if k in os.environ}
        try:
            with tempfile.TemporaryDirectory() as td:
                (Path(td)/'mouser.env').write_text('MOUSER_API_KEY=\n')
                (Path(td)/'mouser.env').chmod(0o600)
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(avail.main(['X', '--config-dir', td, '--output', td]), 2)
                self.assertNotIn('Feeder:', err.getvalue())
                (Path(td)/'feeder.env').write_text('FEEDER_URL=https://feeder.example\nFEEDER_API_KEY=feeder_fake\n')
                (Path(td)/'feeder.env').chmod(0o600)
                # Feeder alone cannot search, so a search with only Feeder configured is a configuration error.
                with contextlib.redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(avail.main(['--search', 'led driver', '--config-dir', td, '--output', td]), 2)
                self.assertIn('not used for --search', err.getvalue())
                self.assertNotIn('feeder_fake', err.getvalue())
        finally:
            os.environ.update(saved)

    def test_availability_digikey_locale_defaults_and_overrides(self):
        avail = load(ROOT/'domains/kicad/files/tools/kicad/check_availability.py')
        dk_default = avail.DigiKey('id', 'secret')
        dk_default.token, dk_default.expires = 'tok', float('inf')
        h_default = dk_default.headers()
        self.assertEqual((h_default['X-DIGIKEY-Locale-Site'], h_default['X-DIGIKEY-Locale-Language'],
                          h_default['X-DIGIKEY-Locale-Currency']), ('US', 'en', 'USD'))

        dk_de = avail.DigiKey('id', 'secret', site='DE', language='de', currency='EUR')
        dk_de.token, dk_de.expires = 'tok', float('inf')
        h_de = dk_de.headers()
        self.assertEqual((h_de['X-DIGIKEY-Locale-Site'], h_de['X-DIGIKEY-Locale-Language'],
                          h_de['X-DIGIKEY-Locale-Currency']), ('DE', 'de', 'EUR'))

        prod = {'ManufacturerProductNumber': 'R1', 'Manufacturer': {'Name': 'Yageo'},
                'QuantityAvailable': 10, 'ProductStatus': {'Status': 'Active'},
                'ProductVariations': [{'DigiKeyProductNumber': 'DK1', 'MinimumOrderQuantity': 1,
                                       'QuantityAvailableforPackageType': 10,
                                       'StandardPricing': [{'BreakQuantity': 1, 'UnitPrice': 0.12}]}]}
        row = avail.parse_digikey({'Products': [prod]}, 'R1', 1, currency='EUR')
        self.assertEqual((row['unit_price'], row['currency']), (0.12, 'EUR'))

        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d/'digikey.env').write_text('DIGIKEY_LOCALE_SITE=UK\nDIGIKEY_LOCALE_CURRENCY=GBP\n')
            (d/'digikey.env').chmod(0o600)
            creds, warnings = avail.load_credentials(d, {'DIGIKEY_LOCALE_SITE': 'DE', 'DIGIKEY_LOCALE_LANGUAGE': 'de'})
            self.assertEqual(warnings, [])
            self.assertEqual(creds, {'DIGIKEY_LOCALE_SITE': 'DE', 'DIGIKEY_LOCALE_LANGUAGE': 'de',
                                     'DIGIKEY_LOCALE_CURRENCY': 'GBP'})

    @staticmethod
    def layout_board(numbered):
        """A small board; numbered=True uses pre-KiCad 10 numbered nets, False the KiCad 10 named form."""
        ids = {'GND': 1, 'SIG': 2, '+3V3': 3}
        def net(name, pad=False):
            if not numbered:
                return f'(net "{name}")'
            return f'(net {ids[name]} "{name}")' if pad else f'(net {ids[name]})'
        declared = ''.join(f'(net {i} "{n}")' for n, i in ids.items()) if numbered else ''
        def pad(num, x, y, name):
            return f'(pad "{num}" smd rect (at {x} {y} 90) (size 1 1) (layers "F.Cu") {net(name, True)})'
        return f'''(kicad_pcb (version {20250907 if numbered else 20260206}) {declared}
  (layers (0 "F.Cu" signal) (2 "B.Cu" signal) (25 "Edge.Cuts" user))
  (gr_rect (start 0 0) (end 20 10) (layer "Edge.Cuts"))
  (footprint "C" (layer "F.Cu") (at 5 5 90) (property "Reference" "C1")
    {pad(1, 1, 0, '+3V3')} {pad(2, -1, 0, 'GND')} (fp_rect (start -2 -1) (end 2 1) (layer "F.CrtYd")))
  (footprint "U" (layer "F.Cu") (at 10 5) (property "Reference" "U1") {pad(1, 0, 0, '+3V3')} {pad(2, 0, 2, 'GND')})
  (footprint "J" (layer "F.Cu") (at 30 5) (property "Reference" "J1"))
  (segment (start 0 2) (end 10 2) (width 0.2) (layer "F.Cu") {net('SIG')})
  (arc (start 0 0) (mid 0.7071067811865476 0.2928932188134524) (end 1 1) (width 0.2) (layer "B.Cu") {net('SIG')})
  (via (at 10 2) (size 0.6) (drill 0.3) (layers "F.Cu" "B.Cu") {net('SIG')})
  (zone {net('GND')} (layer "B.Cu") (filled_polygon (layer "B.Cu") (pts (xy 0 0) (xy 5 0) (xy 5 10) (xy 0 10)))))
'''

    def test_layout_metrics_measure_both_net_formats(self):
        lm = load(ROOT/'domains/kicad/files/tools/kicad/layout_metrics.py')
        for numbered in (True, False):
            board = lm.Board(self.layout_board(numbered))
            r = lm.measure(board, nets=['SIG'], decoupling=[('U1', ['C1'])], loops=[['C1.1', 'C1.2', 'U1.2', 'U1.1']])
            self.assertEqual(r['outline'], {'width_mm': 20, 'height_mm': 10, 'area_mm2': 200})
            self.assertEqual((r['courtyards']['width_mm'], r['courtyards']['height_mm']), (2, 4))  # rotated 90 degrees
            self.assertEqual(r['footprints_outside_outline'], ['J1'])
            self.assertEqual(r['vias'], 1)
            sig = r['nets']['SIG']
            self.assertAlmostEqual(sig['length_mm'], 10 + math.pi / 2, places=3)
            self.assertEqual((sig['vias'], sig['layers']), (1, ['F.Cu', 'B.Cu']))
            # Half the F.Cu segment lies over the B.Cu ground zone; the B.Cu arc has no zone above it.
            self.assertAlmostEqual(sig['over_reference_plane'], 5 / (10 + math.pi / 2), places=3)
            # C1 pad 1 lands at (5, 4) after rotation; U1 pad 1 is at (10, 5). GND is ignored.
            self.assertEqual(r['decoupling'], [{'ic': 'U1', 'capacitor': 'C1', 'net': '+3V3', 'ic_pin': '1',
                                                'distance_mm': round(math.hypot(5, 1), 3)}])
            self.assertEqual(r['loops'][0]['area_mm2'], 10)
        with self.assertRaisesRegex(ValueError, 'did you mean SIG'):
            lm.measure(lm.Board(self.layout_board(False)), nets=['SIGG'])

    def test_layout_metrics_command_writes_report(self):
        lm = load(ROOT/'domains/kicad/files/tools/kicad/layout_metrics.py')
        with tempfile.TemporaryDirectory() as td:
            board = Path(td)/'b.kicad_pcb'
            board.write_text(self.layout_board(False))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(lm.main([str(board), '--net', 'SIG', '--pair', 'SIG', '+3V3']), 0)
            self.assertIn('Pair SIG / +3V3', out.getvalue())
            report = json.loads((Path(td)/'reports/kicad/b-layout-metrics.json').read_text())
            self.assertEqual(report['pairs'][0]['nets'], ['SIG', '+3V3'])
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(lm.main([str(board), '--loop', 'C1.1,C1.9,U1.1']), 2)
            self.assertIn('C1 has no pad', err.getvalue())

    def test_fabrication_export_rejects_missing_board(self):
        fab = load(ROOT/'domains/kicad/files/tools/kicad/fabrication_export.py')
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(fab.main(['nonexistent.kicad_pcb']), 2)
        self.assertIn('ERROR:', err.getvalue())

    def test_implementer_role_and_lean_presets(self):
        self.assertIn('implementer', b.ROLES)
        self.assertEqual(b.ROLES['implementer']['kind'], 'implementer')
        self.assertEqual(b.ROLES['implementer']['domain'], 'software')
        self.assertEqual(tomllib.loads(b.codex_agent('implementer'))['name'], 'implementer')
        self.assertIn('Edit', b.claude_agent('implementer').split('---')[1])
        self.assertIn('"edit"', b.copilot_agent('implementer').split('---')[1])
        self.assertIn('- Escalation: `gpt-6.2-sol`, medium → `gpt-6.3-astra`, high', b.role_note('implementer', 'codex'))
        self.assertIn('- Escalation: `sonnet`, high → `opus`, high', b.role_note('implementer', 'claude'))
        self.assertIn('- Escalation: `gpt-6.2-sol`, medium → `gpt-6.2-astra`, high', b.role_note('implementer', 'copilot'))
        agy_fm = b.antigravity_agent('implementer').split('---')[1]
        self.assertIn('mainAgent: false', agy_fm)
        self.assertIn('  - write_file', agy_fm)
        for preset in ('review-only', 'software-lean', 'kicad-lean', 'freecad-lean'):
            self.assertIn(preset, b.PRESETS)
            self.assertTrue(set(b.PRESETS[preset]) <= set(b.ROLES), preset)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(b.main(['--list']), 0)
        text = out.getvalue()
        self.assertIn('software-lean', text)
        self.assertIn('Domain skills (--with-skills):', text)
        self.assertIn('kicad-bom-sourcing', text)
        self.assertIn('kicad-dfm-fab', text)
        self.assertNotIn('oshpark', text)

    def test_skill_files_have_valid_frontmatter(self):
        expected = {
            'software': {'database-migrations', 'devops-ci', 'performance-profiling', 'ux-accessibility'},
            'kicad': {'kicad-bom-sourcing', 'kicad-bringup-plan', 'kicad-dfm-fab', 'kicad-power-si-checks'},
            'freecad': {'freecad-enclosure-design', 'freecad-fdm-printability'},
        }
        disallowed = ('garage-door-control', 'extra-parts.csv', 'hardware/lib', 'hardware/README.md',
                      '--project hardware')
        for domain, names in expected.items():
            found = b.domain_skills(domain)
            self.assertEqual({n for n, _ in found}, names)
            for name, path in found:
                raw = path.read_text(encoding='utf-8')
                self.assertTrue(raw.startswith('---\n'), path)
                fm = b.parse_antigravity_frontmatter(raw)
                self.assertEqual(fm.get('name'), name)
                self.assertGreater(len(fm.get('description', '')), 30, path)
                for leak in disallowed:
                    self.assertNotIn(leak, raw, f'{path}: {leak}')

    def test_with_skills_installs_selected_domains_across_platforms(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            # Dry-run previews .agents/skills/ on Codex too and writes nothing.
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(['--project', td, '--platforms', 'codex', '--preset', 'software-lean',
                                         '--with-skills']), 0)
            self.assertIn('WOULD WRITE .agents/skills/database-migrations/SKILL.md', out.getvalue())
            self.assertEqual(list(p.iterdir()), [])

            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--platforms', 'codex', '--preset', 'software-lean',
                                         '--with-skills', '--apply']), 0)
            self.assertEqual({s.parent.name for s in (p / '.agents/skills').glob('*/SKILL.md')},
                             {'database-migrations', 'devops-ci', 'performance-profiling', 'ux-accessibility'})

        # Claude Code reads only .claude/skills/: a Claude-only install writes there and skips .agents/skills/;
        # with another platform both copies are written, and a rerun changes nothing.
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--platforms', 'claude', '--preset', 'review-only',
                                         '--with-skills', '--apply']), 0)
            self.assertTrue((p / '.claude/skills/devops-ci/SKILL.md').is_file())
            self.assertFalse((p / '.agents').exists())
            args = ['--project', td, '--platforms', 'claude', 'codex', '--preset', 'review-only',
                    '--with-skills', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
            self.assertEqual((p / '.claude/skills/devops-ci/SKILL.md').read_text(encoding='utf-8'),
                             (p / '.agents/skills/devops-ci/SKILL.md').read_text(encoding='utf-8'))
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(args), 0)
            self.assertNotIn('WRITE', out.getvalue().replace('WOULD WRITE', ''))

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            args = ['--project', td, '--platforms', 'antigravity', '--preset', 'software-lean', 'kicad-lean',
                    '--with-skills', '--apply']
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args), 0)
                self.assertEqual(b.main(args), 0)
            installed = {s.parent.name for s in (p / '.agents/skills').glob('*/SKILL.md')}
            self.assertEqual(installed, {
                'database-migrations', 'devops-ci', 'performance-profiling', 'ux-accessibility',
                'kicad-bom-sourcing', 'kicad-bringup-plan', 'kicad-dfm-fab', 'kicad-power-si-checks',
            })
            # Conflict protection applies to skills just like agent files.
            conflict = p / '.agents/skills/devops-ci/SKILL.md'
            conflict.write_text('custom skill', encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(b.main(args), 2)
            self.assertEqual(conflict.read_text(encoding='utf-8'), 'custom skill')
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(args + ['--skip-existing']), 0)
            self.assertEqual(conflict.read_text(encoding='utf-8'), 'custom skill')

    def test_parse_antigravity_frontmatter_handles_unindented_lists_comments_and_skills(self):
        doc = (
            '---\n'
            'name: "custom: \\"quoted\\" # not-a-comment" # trailing comment\n'
            'description:\n'
            'model: inherit # default tier\n'
            'mainAgent: false\n'
            'commandExecutionPolicy: sandbox  # safe\n'
            'tools: # unindented YAML list with comments and blank lines\n'
            '# leading comment\n'
            '- read_file # read access\n'
            '\n'
            '- "run_command"\n'
            'skills: [database-migrations, "devops-ci"] # inline list\n'
            '---\n\nBody\n'
        )
        fm = b.parse_antigravity_frontmatter(doc)
        self.assertEqual(fm['name'], 'custom: "quoted" # not-a-comment')
        self.assertEqual(fm['description'], '')
        self.assertEqual(fm['model'], 'inherit')
        self.assertEqual(fm['commandExecutionPolicy'], 'sandbox')
        self.assertEqual(fm['tools'], ['read_file', 'run_command'])
        self.assertEqual(fm['skills'], ['database-migrations', 'devops-ci'])

    def test_audit_team_reports_roles_skills_and_overlaps(self):
        # SKILL_EQUIVALENTS excludes inspector and reviewer roles so independent checks stay intact.
        for role in b.SKILL_EQUIVALENTS:
            self.assertEqual(b.ROLES[role]['kind'], 'implementer', role)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--platforms', 'antigravity', 'codex',
                                         '--preset', 'web', 'kicad-core', '--with-skills', '--apply']), 0)
            # Two custom Antigravity roles with distinct skills lists should not be flagged as overlapping.
            (p / '.agents/agents/custom-hw.md').write_text(
                '---\nname: "custom-hw"\nmodel: inherit\nmainAgent: false\n'
                'commandExecutionPolicy: sandbox\ntools:\n- read_file\n- run_command\n'
                'skills: [kicad-bom-sourcing]\n---\n\nCustom A\n',
                encoding='utf-8',
            )
            (p / '.agents/agents/custom-hw-2.md').write_text(
                '---\nname: "custom-hw-2"\nmodel: inherit\nmainAgent: false\n'
                'commandExecutionPolicy: sandbox\ntools: [read_file, run_command]\n'
                'skills: [kicad-dfm-fab]\n---\n\nCustom B\n',
                encoding='utf-8',
            )
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(['--project', td, '--audit-team']), 0)
            report = out.getvalue()
            self.assertIn('antigravity (11):', report)
            self.assertIn('(custom: custom-hw, custom-hw-2)', report)
            self.assertIn('.agents/skills ( 8):', report)
            self.assertIn('Roles installed alongside their matching skill: component-engineer + kicad-bom-sourcing', report)
            self.assertIn('OVERLAP [software] (2 roles): implementer, integration-tester', report)
            self.assertIn('OVERLAP [kicad] (2 roles): circuit-designer, component-engineer', report)
            self.assertIn('skill equivalents (--with-skills): component-engineer -> kicad-bom-sourcing', report)
            self.assertNotIn('ux-designer ->', report)
            self.assertNotIn('OVERLAP [custom]', report)

            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                b.main(['--project', td, '--preset', 'software-lean', '--audit-team'])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                b.main(['--project', td, '--audit-team', '--apply'])

        # Even without an Antigravity overlap group, audit_team flags a role paired with its own skill.
        with tempfile.TemporaryDirectory() as td:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--platforms', 'antigravity',
                                         '--roles', 'electronics-enclosure', 'mechanical-auditor',
                                         '--with-skills', '--apply']), 0)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(['--project', td, '--audit-team']), 0)
            report = out.getvalue()
            self.assertIn('Roles installed alongside their matching skill: '
                          'electronics-enclosure + freecad-enclosure-design', report)
            self.assertIn('Overlapping Antigravity profiles: none', report)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(b.main(['--project', td, '--platforms', 'antigravity',
                                         '--preset', 'freecad-lean', '--apply']), 0)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(b.main(['--project', td, '--audit-team']), 0)
            self.assertIn('Overlapping Antigravity profiles: none', out.getvalue())

    def test_hardware_agents_md_and_practices_include_delegation_and_context_bounds(self):
        for role in ('circuit-designer', 'cad-engineer'):
            doc = b.agents_md([role])
            self.assertIn('## Agent delegation', doc)
            self.assertIn('explicit paths', doc)
            for tool_detail in ('read_file', '/swarm', '/run-workflow'):
                self.assertNotIn(tool_detail, doc)
            self.assertNotIn('## Tech stack', doc)
        self.assertIn('avoid scanning unrelated historical reports', b.body('pcb-layout'))
        self.assertIn('avoid scanning unrelated historical reports', b.body('cad-verifier'))
        self.assertIn('when running commands, confirm the actual FreeCAD executable', b.body('mechanical-auditor'))

    def test_domain_scripts_compile(self):
        for script in (ROOT/'domains').rglob('*.py'):
            compile(script.read_text(), str(script), 'exec')

if __name__=='__main__': unittest.main()
