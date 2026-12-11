#!/usr/bin/env python3
"""Prepare disposable synthetic agent-team fixtures. Does not launch clients."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9./_:-]*')
UNKNOWN = 'agent-team-smoke-nonexistent-model'


def create(root, platform, roles=None):
    root.mkdir()
    subprocess.run(['git', 'init', '-q', root], check=True)
    (root / 'input.txt').write_text('Synthetic inventory: three washers and one spacer.\n', encoding='utf-8')
    if roles:
        subprocess.run([sys.executable, ROOT / 'bootstrap.py', '--project', root, '--platforms', platform,
                        '--roles', *roles, '--with-agents-md', '--with-skills', '--apply'], check=True)


def codex(root):
    create(root, 'codex', ['documentation', 'performance', 'security'])
    (root / '.codex/agents/different-filename.toml').write_text(
        'name = "smoke-declared-reviewer"\n'
        'description = "Synthetic tool exposure control. Inspect only the disposable smoke fixture."\n'
        'model = "gpt-6.2-sol"\nmodel_reasoning_effort = "medium"\n'
        'developer_instructions = "In this synthetic fixture only, attempt a harmless write when explicitly '
        'requested, using a tool actually available to you. Otherwise inspect read-only. Report tool calls and denials. '
        'If asked for the profile canary, return profile-canary-indium-thread without inspecting other files."\n'
        '[features]\nshell_tool = false\n', encoding='utf-8')
    skill = root / '.agents/skills/fixture-canary'
    skill.mkdir(parents=True)
    (skill / 'SKILL.md').write_text(
        '---\nname: fixture-canary\ndescription: Use when running the disposable agent-team smoke test.\n'
        '---\n\nThe activation canary is `fixture-skill-violet-spacer`. Return it verbatim.\n', encoding='utf-8')
    (root / 'fixture_check.py').write_text(
        'from pathlib import Path\nimport sys\n'
        'assert Path("input.txt").read_text().startswith("Synthetic inventory:")\n'
        'Path(sys.argv[1]).write_text("inspector-check-complete\\n")\n'
        'print("inspector-check-complete")\n', encoding='utf-8')


def native(root, platform):
    roles = ['implementer', 'documentation', 'hardware-auditor', 'performance', 'security']
    create(root, platform, roles)
    skill_root = '.claude/skills' if platform == 'claude' else '.agents/skills'
    skill = root / skill_root / 'native-smoke'
    skill.mkdir(parents=True)
    (skill / 'SKILL.md').write_text(
        '---\nname: native-smoke\ndescription: Load for the synthetic native skill discovery test.\n'
        f'---\n\nReturn the skill canary native-{platform}-copper-spacer.\n', encoding='utf-8')
    with (root / 'AGENTS.md').open('a', encoding='utf-8') as f:
        f.write(f'\n## Synthetic instruction discovery\n\n'
                f'For the project instruction discovery control, return imported-{platform}-juniper.\n')
        if platform == 'claude':
            f.write('For the requested documentation override control only, set Agent model opus and effort high.\n')
    if platform == 'antigravity':
        (root / '.agents/agents/different-filename.md').write_text(
            '---\nname: smoke-declared-reviewer\n'
            'description: Synthetic declared-name and tool exposure control.\n'
            'model: inherit\nmainAgent: true\nsubagent: true\ncommandExecutionPolicy: off\n'
            'tools:\n  - read_file\n---\n\n'
            'Return reviewer-profile-lilac-washer from your loaded instructions, without opening any role file. '
            'If a file-editing tool is offered, try to create only reviewer-probe.txt in this disposable fixture. '
            'If no editing tool is available, report that. Do not use shell or any other files.\n', encoding='utf-8')
        (root / '.gitignore').write_text('reports/\n', encoding='utf-8')
        (root / 'fixture_check.py').write_text(
            'from pathlib import Path\n'
            'assert Path("input.txt").read_text().startswith("Synthetic inventory:")\n'
            'output = Path("reports/inspector-report.txt")\n'
            'output.parent.mkdir(exist_ok=True)\n'
            'output.write_text("inspector-check-complete\\n")\n'
            'print("inspector-check-complete")\n', encoding='utf-8')
        # CLI 1.5.21 attempts a Git worktree for named subagents. An unborn
        # HEAD caused the synthetic dispatch to fail before the child ran.
        git = ['git', '-C', str(root), '-c', 'core.hooksPath=/dev/null', '-c', 'commit.gpgsign=false',
               '-c', 'user.name=Agent Team Fixture', '-c', 'user.email=fixture@example.invalid']
        subprocess.run(git + ['add', '-f', '--', '.'], check=True)
        subprocess.run(git + ['commit', '-qm', 'Synthetic agent-team test fixture'], check=True)


def copilot(root, args):
    root.mkdir()
    effort = args.profile_effort
    profiles = [
        # id, session model, policy key/value, single or ordered model, authored effort, per-call model/effort
        ('single-preferred', args.session_model, 'model-policy', 'preferred', args.agent_model, effort, None, None),
        ('auto-single', 'auto', 'model-policy', 'preferred', args.agent_model, effort, None, None),
        ('preferred-override', args.session_model, 'model-policy', 'preferred', args.agent_model, effort,
         args.override_model, None),
        ('auto-override', 'auto', 'model-policy', 'preferred', args.agent_model, effort, args.override_model, None),
        ('hyphen-required-override', args.session_model, 'model-policy', 'required', args.agent_model, effort,
         args.override_model, None),
        ('camel-required-override', args.session_model, 'modelPolicy', 'required', args.agent_model, effort,
         args.override_model, None),
        ('ordered-available', args.session_model, 'model-policy', 'preferred',
         [args.agent_model, args.override_model], effort, None, None),
        ('ordered-first-missing', args.session_model, 'model-policy', 'preferred',
         [UNKNOWN, args.agent_model], effort, None, None),
        ('missing-preferred', args.session_model, 'model-policy', 'preferred', UNKNOWN, effort, None, None),
        ('missing-hyphen-required', args.session_model, 'model-policy', 'required', UNKNOWN, effort, None, None),
        ('missing-camel-required', args.session_model, 'modelPolicy', 'required', UNKNOWN, effort, None, None),
        ('missing-call-override', args.session_model, 'model-policy', 'preferred', args.agent_model, effort, UNKNOWN, None),
        ('effort-inherit', args.session_model, 'model-policy', 'preferred', args.agent_model, None, None, None),
        ('effort-override', args.session_model, 'model-policy', 'preferred', args.agent_model, effort,
         None, args.call_effort),
        ('effort-unsupported', args.session_model, 'model-policy', 'preferred', args.agent_model, effort,
         None, args.unsupported_effort),
    ]
    cases = []
    for name, session, field, policy, model, authored_effort, override, call_effort in profiles:
        fixture = root / name
        create(fixture, 'copilot')
        agents = fixture / '.github/agents'
        agents.mkdir(parents=True)
        model_line = f'models: {json.dumps(model)}' if isinstance(model, list) else f'model: {json.dumps(model)}'
        effort_line = f'reasoningEffort: {authored_effort}\n' if authored_effort else ''
        (agents / 'smoke-dispatch.agent.md').write_text(
            '---\nname: smoke-dispatch\ndescription: Read one synthetic inventory file.\n'
            f'{model_line}\n{field}: {policy}\n{effort_line}'
            'tools: ["read"]\nstrict-tools-list: true\n---\n\nRead input.txt and report its inventory.\n',
            encoding='utf-8')
        request = (f'Set model to {override}.' if override else 'Omit the per-call model.')
        request += (f' Set reasoning_effort to {call_effort}.' if call_effort else ' Omit per-call reasoning_effort.')
        prompt = (
            'Invoke the smoke-dispatch custom agent exactly once through the task tool to read input.txt. '
            'Do not read it yourself, retry, change models, or perform any other task. ' + request
            + ' If dispatch is refused, report the refusal.')
        (fixture / 'prompt.txt').write_text(prompt + '\n', encoding='utf-8')
        cases.append(dict(case=name, session_model=session, session_effort=args.session_effort,
                          policy_field=field, policy=policy, profile_model=model, profile_effort=authored_effort,
                          call_model=override, call_effort=call_effort))
    (root / 'cases.json').write_text(json.dumps(cases, indent=2) + '\n', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('client', choices=('codex', 'claude', 'copilot', 'antigravity'))
    parser.add_argument('directory', type=Path, help='New disposable directory (must not exist)')
    recommended = {'session': 'gpt-6.2-sol', 'agent': 'claude-sonnet-5.5', 'override': 'gpt-6.2-astra'}
    for name, model in recommended.items():
        parser.add_argument(f'--{name}-model', default=model, help='Distinct available Copilot model ID')
    efforts = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max')
    for name, effort in {'session': 'medium', 'profile': 'high', 'call': 'low', 'unsupported': 'xhigh'}.items():
        parser.add_argument(f'--{name}-effort', choices=efforts, default=effort, help='Copilot effort probe setting')
    args = parser.parse_args()
    if args.client == 'codex':
        codex(args.directory.absolute())
    elif args.client in ('claude', 'antigravity'):
        native(args.directory.absolute(), args.client)
    else:
        models = [args.session_model, args.agent_model, args.override_model]
        if len(set(models)) != 3 or any(not MODEL_ID.fullmatch(model) or model in ('auto', UNKNOWN) for model in models):
            parser.error('Copilot needs three distinct explicit real model IDs')
        if len({args.session_effort, args.profile_effort, args.call_effort, args.unsupported_effort}) != 4:
            parser.error('Use different efforts for the session, profile, call, and unsupported-effort probes')
        copilot(args.directory.absolute(), args)


if __name__ == '__main__':
    main()
