import contextlib
import io
import json
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

import bootstrap

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/runtime_fixture.py'


class RuntimeFixtureTests(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()

    def prepare(self, client):
        path = self.scratch / client
        subprocess.run([sys.executable, SCRIPT, client, path], check=True, capture_output=True)
        return path

    def test_codex_fixture_is_disposable_and_auditable(self):
        path = self.prepare('codex')
        self.assertTrue((path / '.git').is_dir())
        agents = path / '.codex/agents'
        profiles = {tomllib.loads(p.read_text())['name'] for p in agents.glob('*.toml')}
        self.assertEqual(profiles, {'documentation', 'performance', 'security', 'smoke-declared-reviewer'})
        control = tomllib.loads((agents / 'different-filename.toml').read_text())
        self.assertFalse(control['features']['shell_tool'])
        self.assertIn('profile-canary-indium-thread', control['developer_instructions'])
        self.assertTrue((path / '.agents/skills/fixture-canary/SKILL.md').is_file())
        with contextlib.redirect_stdout(io.StringIO()) as report:
            self.assertEqual(bootstrap.main(['--audit-team', '--project', str(path)]), 0)
        self.assertIn('FILENAME MISMATCH .codex/agents/different-filename.toml', report.getvalue())
        with self.assertRaises(subprocess.CalledProcessError):
            self.prepare('codex')

    def test_native_claude_and_antigravity_fixtures_use_separate_skill_roots(self):
        for platform, root, other in (
                ('claude', '.claude', '.agents'), ('antigravity', '.agents', '.claude')):
            with self.subTest(platform=platform):
                path = self.prepare(platform)
                self.assertTrue((path / '.git').is_dir())
                self.assertTrue((path / root / 'agents' / 'security.md').is_file())
                self.assertFalse((path / other).exists())
                self.assertEqual((path / 'CLAUDE.md').is_file(), platform == 'claude')
                self.assertIn(f'imported-{platform}-juniper', (path / 'AGENTS.md').read_text())
                skill = path / root / 'skills/native-smoke/SKILL.md'
                self.assertIn(f'native-{platform}-copper-spacer', skill.read_text())
                if platform == 'antigravity':
                    subprocess.run(['git', '-C', path, 'rev-parse', '--verify', 'HEAD'],
                                   check=True, capture_output=True)
                    self.assertTrue((path / 'fixture_check.py').is_file())
                    role = (path / '.agents/agents/different-filename.md').read_text()
                    self.assertIn('commandExecutionPolicy: off', role)
                    self.assertIn('reviewer-profile-lilac-washer', role)

    def test_copilot_fixture_isolates_the_policy_model_and_effort_controls(self):
        path = self.prepare('copilot')
        records = {case['case']: case for case in json.loads((path / 'cases.json').read_text())}
        comparison_keys = {'case', 'policy_field'}
        left = records['hyphen-required-override']
        right = records['camel-required-override']
        self.assertEqual({k: v for k, v in left.items() if k not in comparison_keys},
                         {k: v for k, v in right.items() if k not in comparison_keys})
        self.assertEqual(records['auto-single']['session_model'], 'auto')
        self.assertEqual(len(records['ordered-first-missing']['profile_model']), 2)
        self.assertIsNone(records['effort-inherit']['profile_effort'])
        self.assertNotEqual(records['effort-override']['profile_effort'], records['effort-override']['call_effort'])
        for name, case in records.items():
            with self.subTest(name=name):
                dest = path / name
                self.assertTrue((dest / '.git').is_dir())
                self.assertIn('task tool', (dest / 'prompt.txt').read_text())
                profile = (dest / '.github/agents/smoke-dispatch.agent.md').read_text()
                self.assertIn(f'{case["policy_field"]}: {case["policy"]}', profile)
