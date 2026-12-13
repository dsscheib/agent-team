#!/usr/bin/env python3
"""Non-destructive project-local multi-tool agent team bootstrapper (stdlib only)."""
import argparse
import json
import sys
import tomllib
from pathlib import Path

from installer import Plan, Project

ROOT = Path(__file__).resolve().parent


def _read(path):
    return path.read_text(encoding='utf-8')


ROLES = json.loads(_read(ROOT / 'catalog/roles.json'))
DETAILS = json.loads(_read(ROOT / 'catalog/role_details.json'))
PLATFORMS = ('codex', 'claude', 'copilot', 'antigravity')
ESCALATION_PLATFORMS = ('codex', 'claude', 'copilot')

# Each role belongs to one domain. A domain has shared operating principles and, except for
# software, a kit: an AGENTS.md section plus helper files laid out under files/ at their install paths.
DOMAIN_DIRS = {'software': None, 'kicad': ROOT / 'domains/kicad', 'freecad': ROOT / 'domains/freecad'}
SKILLS_DIR = ROOT / 'skills'
PRACTICES = {d: _read(ROOT / 'catalog/practices.md' if path is None else path / 'practices.md').strip()
             for d, path in DOMAIN_DIRS.items()}


def domain_roles(domain):
    return [r for r, info in ROLES.items() if info['domain'] == domain]


def domain_skills(domain):
    """Return sorted [(skill_name, SKILL.md path)] for a domain under skills/."""
    base = SKILLS_DIR / domain
    if not base.is_dir():
        return []
    return sorted((p.parent.name, p) for p in base.glob('*/SKILL.md') if p.is_file())


PRESETS = {
    'review-only': ['auditor-advisor', 'security'],
    'software-lean': ['implementer', 'integration-tester', 'security', 'auditor-advisor'],
    'web': ['implementer', 'frontend-tester', 'integration-tester', 'ux-designer'],
    'full': domain_roles('software'),
    'kicad-lean': ['circuit-designer', 'pcb-layout', 'electrical-verifier', 'hardware-auditor'],
    'kicad-core': ['circuit-designer', 'pcb-layout', 'component-engineer', 'electrical-verifier', 'hardware-auditor'],
    'kicad-full': domain_roles('kicad'),
    'freecad-lean': ['cad-engineer', 'cad-verifier', 'mechanical-auditor'],
    'freecad-core': ['cad-engineer', 'mechanical-engineer', 'printability-engineer', 'cad-verifier', 'mechanical-auditor'],
    'freecad-full': domain_roles('freecad'),
}
# Presets that selected the retired software roles, each with the preset to use now. The successor is not
# the same team, so a retired name stops the run instead of quietly selecting it.
RETIRED_PRESETS = {'core': 'software-lean', 'service': 'software-lean'}


def preset_name(name):
    """argparse type for --preset: a retired name gets a message that names its successor."""
    if name in RETIRED_PRESETS and name not in PRESETS:
        new = RETIRED_PRESETS[name]
        raise argparse.ArgumentTypeError(f'preset {name} was retired with the roles it selected. '
                                         f'Use --preset {new} ({", ".join(PRESETS[new])}).')
    return name

# Software roles folded into `implementer`, each with the domain skill that carries its checklist, if any.
# Profile files already installed under these names are left alone.
RETIRED_ROLES = {'backend': None, 'frontend': None, 'database': 'database-migrations', 'devops': 'devops-ci'}
RETIRED_LABEL = 'retired, folded into implementer'


def retired_roles(names):
    """Retired names among `names`, unless a customized catalog defines the role again."""
    return [r for r in RETIRED_ROLES if r in names and r not in ROLES]


def retired_message(names):
    many = len(names) > 1
    text = (f'{"Roles" if many else "Role"} {", ".join(names)} {"were" if many else "was"} folded into implementer. '
            'Select implementer instead.')
    skills = [RETIRED_ROLES[r] for r in names if RETIRED_ROLES[r]]
    if skills:
        text += (f' Add --with-skills to install the {" and ".join(skills)} '
                 f'{"checklists" if len(skills) > 1 else "checklist"}.')
    return text

# What each kind of role may do.
#   implementer, tester: edit files and run commands
#   inspector: run commands (tests, browsers, profilers) but not edit files
#   reviewer: static read-only inspection, no commands
KINDS = {
    'implementer': {'edit': True, 'run': True},
    'tester': {'edit': True, 'run': True},
    'inspector': {'edit': False, 'run': True},
    'reviewer': {'edit': False, 'run': False},
}
SCOPE = {
    'reviewer': 'You are a review-only specialist. Do not edit project files or run commands that change state.',
    'inspector': ('You may run commands to inspect, test and measure. Do not edit tracked source or design files. '
                  'Put verification output in `reports/` if Git ignores that directory. Otherwise use an '
                  'explicitly writable report or temporary location.'),
}
DEFAULT_SCOPE = 'Work only within your delegated scope and coordinate changes with the parent agent.'

SOFTWARE_STARTER_HEAD = '''# Project instructions

## Overview
Describe the purpose, audience, and key workflows of this repository.

## Tech stack
- Language(s): TODO
- Framework(s): TODO
- Data store(s): TODO
- Deployment target: TODO

## Development standards
- Follow existing conventions and read relevant documentation.
- Explain major architecture changes before implementing.
- Run appropriate project tests; report tests not run.
- Never deploy or modify production data without explicit permission.

## Test commands
- TODO: Add build, lint, unit and integration commands.'''

DELEGATION_SECTION = """## Agent delegation
- Work directly by default. Delegate for independent evidence, noisy investigation, or disjoint ownership run in parallel. Delegation often costs more usage than doing the work in one session, so do not delegate to save usage. Give each worker explicit paths and a bounded deliverable. The parent reviews and integrates the results.
- Use domain skills for reusable procedures. Start specialists at their configured defaults.
- Escalate after a specialist asks for help or still falls short after specific feedback. Read only your client's notes in `docs/agent-team/escalation-<tool>.md`. Use one available override at a time with the listed model and explicit effort where supported. Stop when no higher step is listed, and ask the user when a client or model switch is needed."""

STARTER_AGENTS_MD = f'{SOFTWARE_STARTER_HEAD}\n\n{DELEGATION_SECTION}\n'


def caps(role):
    info = ROLES[role]
    kind = info['kind']
    if kind not in KINDS:
        raise ValueError(f'Role {role!r} has unknown kind {kind!r}; expected one of {", ".join(KINDS)}')
    if info['domain'] not in DOMAIN_DIRS:
        raise ValueError(f'Role {role!r} has unknown domain {info["domain"]!r}')
    if info.get('claude_effort') not in EFFORTS:
        raise ValueError(f'Role {role!r} claude_effort must be one of {", ".join(EFFORTS)}')
    rule = info.get('escalation')
    if rule is not None:
        has_model = any(rule.get(f'{platform}_model') for platform in ESCALATION_PLATFORMS)
        if not rule.get('when') or not (has_model or rule.get('copilot_effort')):
            raise ValueError(f'Role {role!r} escalation needs "when" and a platform setting')
        for platform in ESCALATION_PLATFORMS:
            model = rule.get(f'{platform}_model')
            effort = rule.get(f'{platform}_effort')
            if (model or (platform == 'copilot' and effort)) and effort not in EFFORTS:
                raise ValueError(f'Role {role!r} escalation {platform}_effort must be one of {", ".join(EFFORTS)}')
        if copilot_required(role) and rule.get('copilot_model'):
            raise ValueError(f'Role {role!r} has a required Copilot model and can escalate only its effort')
        # Optional mid-tier first step, tried before the final setting on the same platform.
        for platform, setting in (rule.get('mid') or {}).items():
            name, _, field = platform.partition('_')
            if name not in ESCALATION_PLATFORMS or field not in ('model', 'effort'):
                raise ValueError(f'Role {role!r} escalation mid has unknown setting {platform!r}')
        for platform in ESCALATION_PLATFORMS:
            model = (rule.get('mid') or {}).get(f'{platform}_model')
            effort = (rule.get('mid') or {}).get(f'{platform}_effort')
            if not (model or effort):
                continue
            if not model or effort not in EFFORTS:
                raise ValueError(f'Role {role!r} escalation mid needs {platform}_model and a {platform}_effort '
                                 f'from {", ".join(EFFORTS)}')
            if platform == 'copilot' and copilot_required(role):
                raise ValueError(f'Role {role!r} has a required Copilot model and can escalate only its effort')
            if not rule.get(f'{platform}_model'):
                raise ValueError(f'Role {role!r} escalation mid {platform}_model needs a final {platform}_model')
    return KINDS[kind]


COPILOT_POLICIES = ('required', 'preferred')


def copilot_required(role):
    """True when the role authors a required Copilot model policy."""
    info = ROLES[role]
    policy = info.get('copilot_model_policy', 'required')
    if policy not in COPILOT_POLICIES:
        raise ValueError(f'Role {role!r} copilot_model_policy must be one of {", ".join(COPILOT_POLICIES)}')
    return bool(info['copilot_model']) and policy == 'required'


def toml_string(value):
    return json.dumps(value, ensure_ascii=False)


def yaml_string(value):
    # A JSON string is a valid YAML double-quoted scalar, so ': ', '#' and quotes stay safe.
    return json.dumps(value, ensure_ascii=False)


def body(role, platform=None):
    record = ROLES[role]
    scope = SCOPE.get(record['kind'], DEFAULT_SCOPE)
    trigger = (record.get('escalation') or {}).get('when')
    trigger_note = f'\nA typical reason to flag escalation: {trigger}.\n' if trigger else ''
    routing = (f'\nFor client-specific escalation steps, the parent can read `{ESCALATION_DOC.format(platform)}` '
               'if installed. If the notes are absent, report the need and reasoning to the parent directly.\n' if platform else '')
    return (f'You are the {record["title"]} specialist.\n\n'
            f'Core responsibilities: {DETAILS[role]}\n\n'
            f'{scope}\n\n{PRACTICES[record["domain"]]}\n' + trigger_note + routing)


def frontmatter(role, lines, platform):
    head = [f'name: {yaml_string(role)}', f'description: {yaml_string(ROLES[role]["description"])}']
    return '---\n' + '\n'.join(head + lines) + '\n---\n\n' + body(role, platform)


def codex_agent(role):
    # Codex discovers standalone .codex/agents/*.toml files; name, description and developer_instructions
    # are required. Every role keeps the shell: it is how a Codex agent reads files, so a reviewer without it
    # cannot open source, and disabling it did not remove the editing tool (docs/runtime-smoke.md). Review
    # intent is in the role body; parent permissions and other enabled tools determine what can actually write.
    r = ROLES[role]
    pieces = [f'name = {toml_string(role)}', f'description = {toml_string(r["description"])}']
    if r['codex_model']:
        pieces.append(f'model = {toml_string(r["codex_model"])}')
    if r['codex_effort']:
        pieces.append(f'model_reasoning_effort = {toml_string(r["codex_effort"])}')
    pieces.append(f'developer_instructions = {toml_string(body(role, "codex"))}')
    return '\n'.join(pieces) + '\n'


def claude_agent(role):
    # Author effort explicitly rather than depending on model or client defaults.
    # A tools allowlist needs Skill to let the role load native project skills.
    c = caps(role)
    tools = (['Read', 'Grep', 'Glob', 'Skill']
             + (['WebSearch', 'WebFetch'] if role in WEB_RESEARCH_ROLES else [])
             + (['Edit', 'Write'] if c['edit'] else [])
             + (['Bash'] if c['run'] else []))
    r = ROLES[role]
    return frontmatter(role, [f'model: {r["claude_model"]}', f'effort: {r["claude_effort"]}',
                              f'tools: {", ".join(tools)}'], 'claude')


def copilot_agent(role):
    # Documented primary aliases: read, search (Grep/Glob), edit, execute. Unknown names are ignored silently.
    c = caps(role)
    tools = ['read', 'search'] + (['edit'] if c['edit'] else []) + (['execute'] if c['run'] else [])
    lines = []
    model = ROLES[role]['copilot_model']
    if model:
        # Retain the single-model, kebab-case renderer pending version-specific runtime evidence.
        # This is authored intent, not a guarantee against overrides or fallback.
        policy = 'required' if copilot_required(role) else 'preferred'
        lines += [f'model: {model}', f'model-policy: {policy}']
    lines += [f'tools: {json.dumps(tools)}', 'strict-tools-list: true', 'include-custom-instructions: true']
    return frontmatter(role, lines, 'copilot')


# Research-oriented roles that get read-only web access: Antigravity's search_web and Claude's WebSearch and
# WebFetch (datasheets, EDA models, fab rules, material specs, standards, and security advisories).
WEB_RESEARCH_ROLES = frozenset({
    'security', 'auditor-advisor',
    'component-engineer', 'circuit-designer', 'electrical-verifier', 'pcb-manufacturing',
    'power-electronics', 'signal-integrity', 'hardware-auditor',
    'mechanical-engineer', 'mechanical-auditor',
})


def antigravity_agent(role):
    # Documented Antigravity CLI tool names verified on agy 1.5.21; unknown tool names can hang subagents.
    # send_message and manage_task are injected implicitly by Antigravity CLI.
    c = caps(role)
    tools = (['read_file']
             + (['search_web'] if role in WEB_RESEARCH_ROLES else [])
             + (['write_file', 'edit_file'] if c['edit'] else [])
             + (['run_command'] if c['run'] else []))
    exec_policy = 'sandbox' if c['run'] else 'off'
    # Expose reviewers in the standalone selector and leave other profiles available for named delegation.
    main_agent = 'true' if ROLES[role]['kind'] == 'reviewer' else 'false'
    lines = [f'model: {ROLES[role]["antigravity_model"]}', f'mainAgent: {main_agent}', 'subagent: true',
             f'commandExecutionPolicy: {exec_policy}', 'tools:'] + [f'  - {t}' for t in tools]
    return frontmatter(role, lines, 'antigravity')


GENERATORS = {
    'codex': (lambda role: Path('.codex/agents') / f'{role}.toml', codex_agent),
    'claude': (lambda role: Path('.claude/agents') / f'{role}.md', claude_agent),
    'copilot': (lambda role: Path('.github/agents') / f'{role}.agent.md', copilot_agent),
    'antigravity': (lambda role: Path('.agents/agents') / f'{role}.md', antigravity_agent),
}


def selections(args):
    requested = {r for preset in args.preset or [] for r in PRESETS[preset]}
    requested.update(args.roles or [])
    retired = retired_roles(requested)
    unknown = sorted(requested - ROLES.keys() - set(retired))
    problems = ([f'Unknown roles: {", ".join(unknown)}'] if unknown else []) + (
        [retired_message(retired)] if retired else [])
    if problems:
        raise ValueError('. '.join(problems))
    if not requested:
        raise ValueError(f'Select --preset {"|".join(PRESETS)} and/or --roles role1 role2')
    return [r for r in ROLES if r in requested]


def kits(roles):
    """Domains with a kit among the selected roles, in catalog order."""
    used = {ROLES[r]['domain'] for r in roles}
    return [d for d, path in DOMAIN_DIRS.items() if path is not None and d in used]


DOMAIN_NAMES = {'software': 'Software', 'kicad': 'KiCad', 'freecad': 'FreeCAD'}
EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max')

# Platform mechanics are routed out of the always-loaded AGENTS.md.
ESCALATION_DOC = 'docs/agent-team/escalation-{}.md'

TOOL_TITLES = {'codex': 'Codex', 'claude': 'Claude Code', 'copilot': 'Copilot CLI', 'antigravity': 'Antigravity'}
TOOL_NOTES = {
    'claude': (
        "When escalation is warranted, set the subagent's `model` and `effort` to the listed values if the "
        "client exposes them. Verify the resolved model and report any effort you cannot observe. Use native "
        "`.claude/skills` copies. Static reviewers do not get Bash. If the client omits Grep or Glob, pass "
        "explicit paths rather than adding shell access."),
    'codex': (
        'Start a general primary session on GPT-6.2 Sol Medium. Use Sol High for substantial implementation, '
        'failure-mode test design, and engineering verification. Terra fits visual and routine writing work. '
        'Use GPT-6.3 Astra for consequential audits and difficult tradeoffs. '
        'Project profiles do not change primary settings.\n\n'
        'Do not count an accepted spawn override as effective. In Codex CLI 0.172.0 the named profile '
        'kept its authored model despite a per-call override. Both calls used the same effort, so the test '
        'did not establish effort precedence. Use a fresh trusted disposable '
        'project with a copy of the role profile that authors the escalation settings, or ask the user to '
        'switch to a client that can verify the override. Keep the role instructions, tool restrictions, '
        'and session permissions when changing just the model or effort.\n\n'
        'Static reviewers keep the shell, because that is how a Codex agent reads source, and have instructions '
        'not to edit or run commands that change state. An instruction does not block writes '
        'from inherited permissions or other enabled tools. For strict no-write work start a separate read-only '
        'Codex session and disable external tools with write access. Give command-running inspectors a disposable '
        'checkout or an explicitly writable report location.'),
    'copilot': (
        'Select GPT-6.2 Sol explicitly as the GPT primary default. Start specialists at their profile or inherited '
        'defaults. MAI remains the fast default where authored, pending comparison. The six sensitive roles author '
        'GPT-6.2 Astra with `model-policy: required`; call it locked only when the current CLI proves it on dispatch.\n\n'
        'Where supported, send `model` and `reasoning_effort` on the `task` call. For "Agent model" send effort '
        'only. If GPT-6.2 is unavailable for an unlocked role, explicitly request `claude-sonnet-5.5` at the '
        'listed supported effort. Opus 5.5 is reserved for authored higher steps. If the client does not honor '
        'overrides or is on Auto, ask the user to switch to an explicit compatible session model or client as '
        'needed. Do not silently accept a fallback on a sensitive audit. Verify policy, fallback, and effort '
        'in your CLI version before relying on them.'),
    'antigravity': '\n'.join([
        '- **Session model inheritance & Orchestrator:** Antigravity `.agents/agents/*.md` subagents inherit the '
        'session model (`model: inherit`); custom `.md` files accept only tiers (`flash_lite` -> `gemini-3.5-flash-lite`, '
        '`flash` -> `gemini-4-hydrogen-tiered-high`, `pro` -> `gemini-4-hydrogen-tiered-xhigh` on agy 1.5.21), and '
        '`invoke_subagent` `Model` accepts tiers, not exact model IDs. Verify current model availability in '
        '`/model` before relying on version-stamped examples below. For everyday work on Google AI Pro/Ultra, '
        'configure `Orchestrator` in `/model` with a frontier `Planner` (`Gemini 4 Neon`, `Gemini 4 Carbon`, or '
        '`Claude Opus 5.5`), a fast `Executor` (`Gemini 4 Hydrogen`, `Gemini 4 Neon`, or `Claude Sonnet 5.5`), and '
        'per-role `Effort`. Check the child transcript to verify what the Orchestrator selected. Do not rely on '
        'a per-call model change for a named inherited role unless your client verifies that change.',
        '- **Escalation options (recommend to the user):** Agents cannot switch `/model` or start `/swarm` on their own '
        '(1.5.13+). Recommend one of these when escalation is needed: (1) switch `/model` (allowed mid-turn for the next '
        'message in 1.5.17+) to `Gemini 4 Neon` (High/XHigh), `Gemini 4 Carbon` (High), or `Claude Opus 5.5` (High) and '
        're-delegate; (2) run a standalone frontier review via `agy --agent <reviewer> --model <frontier-id>` (all '
        'read-only `reviewer` roles set `mainAgent: true`); give the standalone reviewer exact file, diff or report paths. '
        '(3) run `/boost` for hard single-track bugs, algorithms, or '
        'race conditions; or (4) start `/swarm` (not `/teamwork`) naming per-worker models (e.g., `gemini-4-hydrogen-high` '
        'or `gemini-pro-orchestrator-neon` for implementers alongside `gemini-4-neon-high`, `gemini-4-neon-xhigh`, '
        '`gemini-4-carbon-high`, or `claude-opus-5-5-high` for verifiers) for parallel tracks or cross-model '
        'verification. Swarm workers are briefed by prompt. Do not assume they inherit a project role’s tool allowlist. '
        'Reserve `/teamwork` for multi-milestone projects in `~/teamwork_projects/`.',
        '- **Workflows & autonomous execution:** Use `workspace: "share"` (or `"branch"`) on `invoke_subagent` / '
        '`run_workflow` for parallel implementers (includes uncommitted changes in 1.5.5+), `/run-workflow` for '
        'repeatable fan-out audits or reviewer->fixer->reviewer loops. Do not rely on an interactive approval inside '
        'a workflow; arrange permitted tools ahead of time. Use `/plan` '
        'followed by `/goal` for long-running verified objectives.',
        '- **CLI reviewer scope & sandbox rules:** Pass explicit file paths or diffs to read-only CLI reviewers '
        '(`commandExecutionPolicy: off`, no local search or shell tools; research roles also receive `search_web`). '
        'Tool allowlists are not filesystem isolation. On the Linux sandbox in agy 1.5.21, the KiCad Python '
        'venv, user libraries and Flatpak installation under `~/.local/share`, and `/run/user`, can be hidden. '
        'The sandbox also restricts `~/.config` and network access. A missing dependency there is not proof '
        'it is absent on the host. If a check needs those resources, ask the user to run the exact command in a '
        'host shell, or use a narrowly approved outer command where supported (for example '
        '`python3 tools/freecad/inspect_model.py`, not a blanket Python or Flatpak allowance). '
        'Do not change sandbox defaults or allow live IPC edits without a verified board path.',
    ]),
}


def used_domains(roles):
    used = {ROLES[r]['domain'] for r in roles}
    return [d for d in DOMAIN_DIRS if d in used]


def escalation_setting(rule, platform):
    """Return the authored sequence or an explicit reason the caller cannot override."""
    model = rule.get(f'{platform}_model')
    effort = rule.get(f'{platform}_effort')
    mid = rule.get('mid') or {}
    if model and mid.get(f'{platform}_model'):
        return f'`{mid[f"{platform}_model"]}`, {mid[f"{platform}_effort"]} → `{model}`, {effort}'
    if model:
        return f'`{model}`, {effort}'
    if platform == 'copilot' and effort:
        return f'Agent model, {effort}'
    if platform == 'antigravity':
        return 'User action required (see the client options above)'
    return 'No higher step authored'


def escalation_doc_header(platform):
    rule = ('Ask the user to choose a supported escalation option below.' if platform == 'antigravity' else
            'An arrow means try the first override before the second. If the final step falls short, report it.')
    return (f'# Model escalation: {TOOL_TITLES[platform]}\n\n'
            f'Use after a specialist requests escalation or a result still falls short after feedback. {rule}\n\n'
            f'{TOOL_NOTES[platform]}\n')


def role_note(role, platform):
    info = ROLES[role]
    rule = info.get('escalation') or {}
    model = info[f'{platform}_model']
    default = f'`{model}`' if model else 'Session model'
    if effort := info.get(f'{platform}_effort'):
        default += f', {effort}'
    if platform == 'copilot' and model:
        default += ' (required policy)' if copilot_required(role) else ' (preferred policy)'
    step = escalation_setting(rule, platform)
    trigger = f'\n- Typical trigger: {rule["when"]}' if rule.get('when') and step != 'No higher step authored' else ''
    if platform == 'antigravity':
        dispatch = 'Standalone reviewer or subagent' if info['kind'] == 'reviewer' else 'Named subagent'
        return f'## `{role}`\n\n- Dispatch: {dispatch}{trigger}\n'
    return f'## `{role}`\n\n- Default: {default}\n- Escalation: {step}{trigger}\n'


def block(key, content):
    return key, content.splitlines()[0], content, ()


def escalation_doc_blocks(roles, platform):
    return [block('header', escalation_doc_header(platform))] + [
        block(f'role-{role}', role_note(role, platform)) for role in roles]


def context_sections(roles):
    return [_read(DOMAIN_DIRS[d] / 'AGENTS.md').strip() for d in kits(roles)]


def agents_prefix(roles):
    return (SOFTWARE_STARTER_HEAD if 'software' in used_domains(roles) else '# Project instructions') + '\n'


def agents_md(roles):
    return '\n'.join([agents_prefix(roles), DELEGATION_SECTION + '\n']
                     + [s + '\n' for s in context_sections(roles)])


# Claude Code reads CLAUDE.md, not AGENTS.md. Ignore patterns are tracked separately.
CLAUDE_MD = '@AGENTS.md\n'
REPORT_PATTERN = ('reports', 'reports/', 'reports/\n', ('/reports/', 'reports', '/reports'))
KICAD_PATTERNS = tuple((key, pattern, pattern + '\n', ()) for key, pattern in (
    ('kicad-user', '*.kicad_prl'), ('kicad-lock', '*.lck'), ('kicad-cache', 'fp-info-cache'),
    ('kicad-backups', '*-backups/')))
GITIGNORE_BLOCK = ''.join(content for _, _, content, _ in (REPORT_PATTERN,) + KICAD_PATTERNS)


def appendable_blocks(roles, context, tools=False, platforms=(), installed=None):
    blocks = {}
    if context:
        blocks[Path('AGENTS.md')] = [block('delegation', DELEGATION_SECTION + '\n')] + [
            block(domain, text + '\n') for domain, text in zip(kits(roles), context_sections(roles))]
        if 'claude' in platforms:
            blocks[Path('CLAUDE.md')] = [('agents-import', '@AGENTS.md', CLAUDE_MD, ('@./AGENTS.md',))]
        for platform in platforms:
            relevant = installed[platform] if installed is not None else roles
            if relevant:
                blocks[Path(ESCALATION_DOC.format(platform))] = escalation_doc_blocks(relevant, platform)
    if tools and kits(roles):
        blocks[Path('.gitignore')] = (REPORT_PATTERN,) + (KICAD_PATTERNS if 'kicad' in kits(roles) else ())
    return blocks


def selected_skills(roles):
    """Skills matching the selected domains, ordered by domain then skill name."""
    skills = []
    for domain in used_domains(roles):
        skills.extend(domain_skills(domain))
    return skills


def planned_files(platforms, roles, context, tools=False, skills=False):
    files = {}
    for platform in platforms:
        path_for, render = GENERATORS[platform]
        for role in roles:
            files[path_for(role)] = render(role)
    if context:
        for rel, blocks in appendable_blocks(roles, context, tools, platforms).items():
            if rel != Path('.gitignore'):
                files[rel] = agents_md(roles) if rel == Path('AGENTS.md') else '\n'.join(
                    content for _, _, content, _ in blocks)
    if tools:
        for domain in kits(roles):
            base = DOMAIN_DIRS[domain] / 'files'
            for src in sorted(f for f in base.rglob('*') if f.is_file() and '__pycache__' not in f.parts):
                files[src.relative_to(base)] = _read(src)
        if kits(roles):
            files[Path('.gitignore')] = ''.join(content for _, _, content, _ in
                                               appendable_blocks(roles, False, tools)[Path('.gitignore')])
    if skills:
        # Antigravity, Codex and Copilot CLI read .agents/skills/; Claude Code reads only .claude/skills/.
        roots = ([Path('.agents/skills')] if any(p != 'claude' for p in platforms) else []) + (
            [Path('.claude/skills')] if 'claude' in platforms else [])
        for name, src in selected_skills(roles):
            for root in roots:
                files[root / name / 'SKILL.md'] = _read(src)
    return files


def _strip_yaml_comment(value):
    in_quote = None
    escaped = False
    for idx, ch in enumerate(value):
        if escaped:
            escaped = False
            continue
        if ch == '\\' and in_quote == '"':
            escaped = True
            continue
        if ch in ('"', "'"):
            if in_quote is None:
                in_quote = ch
            elif in_quote == ch:
                in_quote = None
            continue
        if ch == '#' and in_quote is None and (idx == 0 or value[idx - 1] in (' ', '\t')):
            return value[:idx].strip()
    return value.strip()


def _unquote(value):
    value = _strip_yaml_comment(value)
    if len(value) >= 2 and value[0] == value[-1] == '"':
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1].replace("''", "'")
    return value


def parse_antigravity_frontmatter(text):
    """Extract key frontmatter fields from an Antigravity .agents/agents/*.md or SKILL.md file."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != '---':
        return {}
    data = {}
    list_key = None
    block_key = None
    for line in lines[1:]:
        stripped = line.strip()
        if line.rstrip() == '---':
            return data
        if block_key and (not stripped or line.startswith((' ', '\t'))):
            if stripped:
                data[block_key] = f'{data[block_key]} {stripped}'.strip() if data[block_key] else stripped
            continue
        block_key = None
        if not stripped or stripped.startswith('#'):
            continue
        if list_key and (stripped.startswith('- ') or stripped == '-'):
            item = _unquote(stripped[2:]) if len(stripped) > 1 else ''
            if not isinstance(data.get(list_key), list):
                data[list_key] = []
            if item:
                data[list_key].append(item)
            continue
        list_key = None
        if ':' not in line:
            continue
        key, _, raw = line.partition(':')
        key, raw = key.strip(), _strip_yaml_comment(raw)
        if raw.startswith('[') and raw.endswith(']'):
            data[key] = [_unquote(part) for part in raw[1:-1].split(',') if _strip_yaml_comment(part)]
        elif raw in ('>', '>-', '|', '|-'):
            data[key] = ''
            block_key = key
        elif not raw:
            data[key] = ''
            list_key = key
        else:
            data[key] = _unquote(raw)
    return {}


# Implementer roles whose domain checklist can be folded into --with-skills (.agents/skills/) instead of a
# separate subagent (inspector and reviewer roles are excluded so independent checks and stronger models stay intact).
# The software pairs are gone with their roles: see RETIRED_ROLES.
SKILL_EQUIVALENTS = {
    'component-engineer': 'kicad-bom-sourcing',
    'hardware-bringup': 'kicad-bringup-plan',
    'electronics-enclosure': 'freecad-enclosure-design',
    'slicer-specialist': 'freecad-fdm-printability',
}


PROFILE_SUFFIX = {'antigravity': '.md', 'claude': '.md', 'codex': '.toml', 'copilot': '.agent.md'}
# Observed in the Antigravity CLI 1.5.21 subagent selector, not an exhaustive list for other builds.
AGY_1_5_21_BUILTINS = frozenset({'self', 'research', 'image-generator', 'browser', 'deepagent', 'review-agent'})


def codex_profile(content):
    data = tomllib.loads(content)
    for field in ('name', 'description', 'developer_instructions'):
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f'missing or invalid {field}')
    for field in ('model', 'model_reasoning_effort'):
        if field in data and (not isinstance(data[field], str) or not data[field].strip()):
            raise ValueError(f'invalid {field}')
    features = data.get('features', {})
    if not isinstance(features, dict) or ('shell_tool' in features and type(features['shell_tool']) is not bool):
        raise ValueError('invalid features or features.shell_tool')
    return data


def profile_files(project, platform, *, audit=False):
    folder = GENERATORS[platform][0]('sample').parent
    suffix = PROFILE_SUFFIX[platform]
    profiles = {}
    try:
        filenames = project.names(folder)
    except (OSError, ValueError) as ex:
        if not audit:
            raise
        print(f'  INVALID {folder}: {ex}')
        return profiles
    for filename in filenames:
        if not filename.endswith(suffix):
            continue
        rel = folder / filename
        expected_name = filename.removesuffix(suffix)
        try:
            snapshot = project.read(rel)
            if snapshot is None:
                raise ValueError('file disappeared')
            data = (codex_profile(snapshot.content) if platform == 'codex'
                    else parse_antigravity_frontmatter(snapshot.content))
            name = data.get('name')
            if not isinstance(name, str) or not name.strip():
                raise ValueError('missing or invalid name')
        except (OSError, ValueError) as ex:
            if audit:
                print(f'  INVALID {rel}: {ex}')
            profiles[rel] = None, {}
            continue
        profiles[rel] = name, data
        if audit:
            if name != expected_name:
                print(f'  FILENAME MISMATCH {rel}: declares {name!r}')
            if platform == 'antigravity' and name in AGY_1_5_21_BUILTINS:
                print(f'  POSSIBLE BUILTIN NAME COLLISION {rel}: {name!r} is built in on agy 1.5.21')
            if not isinstance(data.get('description'), str) or not data['description'].strip():
                print(f'  INVALID {rel}: missing or invalid description')
            if platform == 'codex' and name in ROLES:
                expected = codex_profile(codex_agent(name))
                if data != expected:
                    fields = sorted(key for key in data.keys() | expected.keys() if data.get(key) != expected.get(key))
                    print(f'  KNOWN DRIFT {rel}: {", ".join(fields)}')
    return profiles


def installed_roles(profiles, platform, selected, changes, checking):
    canonical = GENERATORS[platform][0]
    paths = {canonical(role) for role in selected}
    desired = {role for role in selected
               if canonical(role) in changes or (checking and canonical(role) not in profiles)}
    for rel, (name, _) in profiles.items():
        if name in ROLES:
            desired.add(name)
        if rel not in paths:
            if name in ROLES:
                reason = 'declared at a different path' if name in selected else 'not selected'
                print(f'INSTALLED ({reason}) {rel} ({name})')
            elif retired_roles([name]):
                print(f'RETIRED                  {rel} ({name}; {RETIRED_LABEL}; preserved)')
            else:
                print(f'CUSTOM                   {rel} (outside selection; preserved)')
    return [role for role in ROLES if role in desired]


def audit_team(project):
    """Report what is on disk, not what a client can actually discover in a trusted session."""
    print(f'Team Audit: {project.path}')
    print('On-disk inspection only. Verify discovery in a fresh trusted live session.')
    agy_profiles = {}
    installed = set()
    for platform in ('antigravity', 'claude', 'codex', 'copilot'):
        grouped = {}
        for rel, (name, data) in profile_files(project, platform, audit=True).items():
            if name is not None:
                grouped.setdefault(name, []).append(rel)
                if platform == 'antigravity':
                    agy_profiles[name] = data
        for name, paths in grouped.items():
            if len(paths) > 1:
                print(f'  DUPLICATE NAME {name!r}: {", ".join(map(str, paths))}')
                if platform == 'antigravity':
                    agy_profiles.pop(name, None)
        names = sorted(grouped)
        installed.update(names)
        retired = sorted(retired_roles(names))
        custom = [r for r in names if r not in ROLES and r not in retired]
        label = ', '.join(names) if names else 'none'
        notes = ([f'custom: {", ".join(custom)}'] if custom else []) + (
            [f'{RETIRED_LABEL}: {", ".join(retired)}'] if retired else [])
        suffix = f' ({"; ".join(notes)})' if notes else ''
        print(f'  {platform:11} ({len(names):2d}): {label}{suffix}')

    skills = []
    for root in (Path('.agents/skills'), Path('.claude/skills')):
        names = []
        try:
            for name in project.names(root):
                rel = root / name / 'SKILL.md'
                try:
                    snapshot = project.read(rel)
                    if snapshot is not None:
                        names.append(name)
                        fm = parse_antigravity_frontmatter(snapshot.content)
                        if fm.get('name') != name:
                            print(f'  INVALID {rel}: skill name must match folder {name!r}')
                        if not isinstance(fm.get('description'), str) or not fm['description'].strip():
                            print(f'  INVALID {rel}: missing or invalid description')
                except (OSError, ValueError) as ex:
                    print(f'  INVALID {rel}: {ex}')
        except (OSError, ValueError) as ex:
            print(f'  INVALID {root}: {ex}')
        skills.extend(names)
        print(f'  {root} ({len(names):2d}): {", ".join(names) if names else "none"}')

    skill_set = set(skills)
    paired_with_skill = [f'{r} + {SKILL_EQUIVALENTS[r]}' for r in sorted(installed)
                         if SKILL_EQUIVALENTS.get(r) in skill_set]
    if paired_with_skill:
        print(f'Roles installed alongside their matching skill: {", ".join(paired_with_skill)}')

    groups = {}
    for role, fm in sorted(agy_profiles.items()):
        domain = ROLES[role]['domain'] if role in ROLES else 'retired' if retired_roles([role]) else 'custom'
        tools = tuple(sorted(fm.get('tools') or []))
        role_skills = tuple(sorted(fm.get('skills') or []))
        subagent = fm.get('subagent', 'true')
        key = (domain, fm.get('model', '?'), fm.get('mainAgent', '?'), subagent,
               fm.get('commandExecutionPolicy', '?'), tools, role_skills)
        groups.setdefault(key, []).append(role)

    overlaps = [(key, names) for key, names in groups.items() if len(names) >= 2]
    if overlaps:
        print('Overlapping Antigravity profiles (identical runtime model/policy/tools in same domain):')
        for (domain, model, main_agent, subagent, policy, tools, role_skills), names in overlaps:
            subagent_suffix = f', subagent={subagent}' if subagent != 'true' else ''
            skills_suffix = f', skills={", ".join(role_skills)}' if role_skills else ''
            print(f'  OVERLAP [{domain}] ({len(names)} roles): {", ".join(names)}')
            print(f'    profile: model={model}, mainAgent={main_agent}{subagent_suffix}, '
                  f'policy={policy}, tools={", ".join(tools) or "none"}{skills_suffix}')
            equivalents = [f'{r} -> {SKILL_EQUIVALENTS[r]}' for r in names if r in SKILL_EQUIVALENTS]
            if equivalents:
                print(f'    skill equivalents (--with-skills): {", ".join(equivalents)}')
        print('  Note: Separate roles sharing an Antigravity profile still make sense for parallel work on disjoint')
        print('        files, independent implementation/test or security/architecture review pairs (e.g. software-lean,')
        print('        review-only), or distinct model tiers on other CLIs; otherwise fold checklists into --with-skills.')
    elif agy_profiles:
        print('Overlapping Antigravity profiles: none')
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument('--project', type=Path, help='Existing project root (directory); required unless --list')
    p.add_argument('--platforms', nargs='+', choices=PLATFORMS, default=['codex'])
    p.add_argument('--preset', nargs='+', type=preset_name, choices=PRESETS,
                   help='One or more presets; roles are combined')
    p.add_argument('--roles', nargs='+', metavar='ROLE', help='Additional role identifiers')
    p.add_argument('--with-agents-md', action='store_true',
                   help='Install delegation and domain guidance plus selected platform notes')
    p.add_argument('--with-tools', action='store_true',
                   help='Also install the helper scripts and docs of each KiCad/FreeCAD domain selected')
    p.add_argument('--with-skills', action='store_true',
                   help='Install selected domain skills in .agents/skills and/or .claude/skills')
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--audit-team', action='store_true',
                   help='Inspect installed roles and domain skills in --project and flag overlapping Antigravity profiles')
    p.add_argument('--apply', action='store_true', help='Actually install (default: preview/dry-run)')
    mode.add_argument('--list', action='store_true', help='List roles, presets, and domain skills')
    mode.add_argument('--check', action='store_true', help='Report selected managed content drift without writing')
    p.add_argument('--refresh-managed', action='store_true',
                   help='Preview refreshing unchanged managed content and adopting exact legacy matches')
    p.add_argument('--skip-existing', action='store_true', help='Do not error on existing identical/different agent files; leave them unchanged')
    args = p.parse_args(argv)
    if args.check and (args.apply or args.refresh_managed or args.skip_existing):
        p.error('--check cannot be combined with --apply, --refresh-managed, or --skip-existing')
    if args.list and (args.apply or args.refresh_managed):
        p.error('--list cannot be combined with --apply or --refresh-managed')
    if args.audit_team and any((args.preset, args.roles, args.apply, args.with_agents_md, args.refresh_managed,
                                args.with_tools, args.with_skills, args.skip_existing)):
        p.error('--audit-team is read-only and cannot be combined with install flags')
    if args.list:
        print('Presets:')
        for name, members in PRESETS.items():
            print(f'  {name:15} {", ".join(members)}')
        print('Roles:')
        for name, info in ROLES.items():
            print(f'  {name:22} {info["domain"]:9} {info["kind"]:12} {info["title"]}')
        print('Domain skills (--with-skills):')
        for domain in DOMAIN_DIRS:
            if names := [s for s, _ in domain_skills(domain)]:
                print(f'  {domain:9} {", ".join(names)}')
        return 0
    if args.project is None:
        p.error('--project is required unless --list is given')
    try:
        project = Project(args.project.expanduser())
        if args.audit_team:
            return audit_team(project)
        roles = selections(args)
        for role in roles:
            caps(role)
        platforms = list(dict.fromkeys(args.platforms))
        print(f'Project: {project.path}\nPlatforms: {", ".join(platforms)}\nRoles: {", ".join(roles)}')
        plan = Plan(project, args.check, args.refresh_managed, args.skip_existing)
        profiles = {platform: profile_files(project, platform) for platform in platforms}
        # Clients can expose declared names separately from filenames. Do not
        # create another profile when an existing declaration claims that name.
        renamed = {}
        for platform, found in profiles.items():
            for rel, (name, _) in found.items():
                if name in roles and rel != GENERATORS[platform][0](name):
                    renamed.setdefault(GENERATORS[platform][0](name), []).append(rel)
        files = planned_files(platforms, roles, False, args.with_tools, args.with_skills)
        for rel, content in files.items():
            if rel in renamed:
                project.read(rel)  # Validate even the blocked canonical destination.
                print(f'ROLE NAME CONFLICT       {rel} (also declared by {", ".join(map(str, renamed[rel]))})')
                print('  Preserved. Keep one profile per declared name on each client, then rerun --check.')
                plan.drift = True
                if not (args.check or args.refresh_managed or args.skip_existing):
                    plan.conflicts.append(rel)
            elif rel != Path('.gitignore'):
                plan.file(rel, content)
        installed = {platform: installed_roles(profiles[platform], platform, roles, plan.changes, args.check)
                     for platform in platforms}
        blocks = appendable_blocks(roles, args.with_agents_md, args.with_tools, platforms, installed)
        for rel, sections in blocks.items():
            is_agents = rel == Path('AGENTS.md')
            is_patterns = rel == Path('.gitignore')
            prefix = agents_prefix(roles) if is_agents else ''
            obsolete = tuple(f'## Model escalation: {title} roles' for title in DOMAIN_NAMES.values()) if is_agents else ()
            plan.sections(rel, sections, prefix=prefix, patterns=is_patterns,
                          legacy_note=rel.parent == Path('docs/agent-team'), obsolete=obsolete)
        status = plan.finish()
    except (OSError, ValueError) as ex:
        print(f'Inspection failed; nothing changed: {ex}', file=sys.stderr)
        return 2
    if args.check or status:
        return status
    if kits(roles) and not args.with_tools:
        print(f'Note: add --with-tools for the {"/".join(kits(roles))} helper scripts the agents refer to.')
    if not args.with_agents_md:
        print('Note: add --with-agents-md for delegation guidance and platform notes.')
    if not args.apply:
        for rel in plan.changes:
            print(f'WOULD WRITE {rel}')
        print('\nDry-run only. Add --apply to install.')
        return 0
    status = plan.apply()
    if not status:
        print('\nInstall complete. Restart your coding tool and verify agent discovery and model availability.')
    return status


if __name__ == '__main__':
    sys.exit(main())
