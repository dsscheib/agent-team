# Project Agent Team Bootstrap

A **stack-neutral, opt-in** installer for project-local subagents in **Codex CLI, Claude Code, GitHub Copilot CLI, and Google Antigravity**. Besides software roles it has electronics roles for **KiCad 10** and mechanical/FDM roles for **FreeCAD 1.1**, each with optional helper scripts. No third-party Python dependencies. Requires Python 3.11+ and a POSIX filesystem interface (Linux, macOS, or WSL).

## Quick start

Clone and run from this repository:

```bash
git clone https://github.com/dsscheib/agent-team.git && cd agent-team
python3 bootstrap.py --list
python3 bootstrap.py --project ~/Projects/my-project --platforms codex --preset software-lean
python3 bootstrap.py --project ~/Projects/my-project --platforms codex --preset software-lean --with-agents-md --apply
```

**Default is dry-run.** `--apply` makes changes. Target project directory must exist.

## Presets

For standard software on existing code, start with no team or `review-only`: in the author's tests ([the December 2026 study](https://github.com/dsscheib/agent-guidance/blob/main/maintainer/V5_STUDY.md), Codex, tasks sized in minutes) one session passed as often on changes to existing software as a supervisor with a specialist, and over the whole task mix (new builds included) it cost about half as much per passing change. That is one setup. Add implementer roles for a new build or for work that splits into parallel ownership, such as a board, its firmware and its enclosure. The hardware presets were not part of those tests.

- `review-only`: auditor-advisor, security
- `software-lean`: implementer, integration-tester, security, auditor-advisor
- `web`: implementer, frontend-tester, integration-tester, ux-designer
- `full`: all 8 software roles (adds performance, documentation)
- `kicad-lean`: circuit-designer, pcb-layout, electrical-verifier, hardware-auditor
- `kicad-core`: circuit-designer, pcb-layout, component-engineer, electrical-verifier, hardware-auditor
- `kicad-full`: all 10 KiCad roles (adds pcb-manufacturing, firmware, hardware-bringup, power-electronics, signal-integrity)
- `freecad-lean`: cad-engineer, cad-verifier, mechanical-auditor
- `freecad-core`: cad-engineer, mechanical-engineer, printability-engineer, cad-verifier, mechanical-auditor
- `freecad-full`: all 8 FreeCAD roles (adds assembly-engineer, electronics-enclosure, slicer-specialist)

`--preset` takes several presets, for example a board and its enclosure:

```bash
python3 bootstrap.py --project ~/Projects/my-board --platforms codex claude copilot antigravity \
  --preset kicad-core freecad-core --roles electronics-enclosure --with-tools --with-agents-md --apply
```

You can also pick roles without a preset:

```bash
python3 bootstrap.py --project ~/Projects/parts --platforms codex claude copilot antigravity \
  --roles implementer documentation security auditor-advisor
```

Or combine them:

```bash
python3 bootstrap.py --project ~/Projects/parts --platforms codex \
  --preset software-lean --roles documentation performance --with-skills --apply
```

Use `--with-agents-md` to install a short delegation policy and the selected kit sections. Existing project instructions stay in place. Keep your project facts outside the managed comment markers if you want the generated section to refresh automatically. Each selected platform gets `docs/agent-team/escalation-<tool>.md` for its installed roles. Claude Code also gets an `@AGENTS.md` import in `CLAUDE.md`.

### Coming from the earlier role set

The software roles `backend`, `frontend`, `database` and `devops` were folded into `implementer`. This was a choice to cut upkeep (every role carries model settings for four clients), not the result of a test.

- Pass `--roles implementer` where you passed any of the four. Naming a retired role stops the run with exit `2` and a message that says so. For database or CI and deployment work, add `--with-skills`: it installs the `database-migrations` and `devops-ci` checklists that the `implementer` can load.
- The presets `core` and `service` are retired with the roles they selected. Naming one stops the run with exit `2` and points to `software-lean`, which is not the same team: against `core` it adds `security`, and against `service` it adds `auditor-advisor`. `web` no longer has separate backend and frontend roles.
- Existing profile files such as `.codex/agents/backend.toml` are left alone, together with their entries in `docs/agent-team/escalation-<tool>.md` and `.agent-team.json`. A rerun adds the new profiles next to them and lists the old ones as `RETIRED`, and `--audit-team` marks them as retired. Your client still loads them until you delete them yourself.
- In Codex the `implementer` now starts on Terra Medium, where `frontend` already ran; server-side, database and CI work that started on Sol High starts there too, with Sol Medium as the first step up. Database or CI work that inherited the Copilot session model now prefers `mai-code-2`. Edit the installed profile if you want something else.

## KiCad and FreeCAD kits

`--with-tools` also installs the helper files of each hardware domain you selected. The agent instructions refer to these paths, so install them unless the project already has its own.

| Domain | Installed files |
|---|---|
| KiCad | `tools/kicad/doctor.py` (environment check), `tools/kicad/verify.py` (reports executed and skipped ERC/DRC with schematic parity; `--require-complete` gates paired files and fresh reports), `tools/kicad/fabrication_export.py` (Gerbers and drills to `reports/fab-staging/`, never orders), `tools/kicad/layout_metrics.py` (reads a saved `.kicad_pcb` without KiCad running: outline and courtyard extent, track length and vias, and for named nets length, layers, adjacent filled-copper overlap proxy, pair skew, decoupling distances and loop areas; report in `reports/kicad/`), `tools/kicad/check_availability.py` (stock and lifecycle by MPN or BOM CSV through the Digi-Key and Mouser APIs, or with `--search KEYWORDS` a keyword search for candidate parts at both, filtered by `--in-stock`, `--active` and `--require TEXT`, report `search-*.csv`; and optionally stock on hand in a [Feeder](https://github.com/dsscheib/feeder) inventory through its read-only parts API (`FEEDER_URL`, `FEEDER_API_KEY`), report in `reports/kicad/`; credentials and optional Digi-Key locale/currency overrides (`DIGIKEY_LOCALE_SITE`, `DIGIKEY_LOCALE_LANGUAGE`, `DIGIKEY_LOCALE_CURRENCY`, defaulting to `US`/`en`/`USD`) come from the environment or `*.env` files in `$DISTRIBUTOR_API_DIR`, default `~/.config/distributor-api`), `docs/electronics/design-requirements.md`, `docs/electronics/release-checklist.md` |
| FreeCAD | `tools/freecad/doctor.py` (finds FreeCAD/OrcaSlicer on PATH or as Flatpaks), `tools/freecad/inspect_model.py` (pass the model path; shape inventory by default, or gate a named `--final-feature`), `tools/freecad/check_build_volume.py` (requires `--volume X Y Z` in mm), `scripts/create_parametric_plate.py` (example sketch + pad with STEP/STL export), `docs/mechanical/design-requirements.md`, `docs/mechanical/slicing.md` |

Kits follow the same managed-content rules as agent files. `--with-tools` adds the `reports/` ignore pattern if absent. The KiCad kit also checks each per-user or cache pattern (`*.kicad_prl`, `*.lck`, `fp-info-cache`, `*-backups/`) independently.

- KiCad schematics have no IPC editing API. For live board edits, run `python3 tools/kicad/doctor.py --expected-board BOARD.kicad_pcb` and require `IPC BOARD MATCH`. Also call `doctor.require_board(client, expected)` inside the edit script and operate only on the returned board. The doctor looks for `kicad-python` at `$KICAD_PYTHON`, in `~/.local/share/kicad-python`, then in the running Python. For releases use `verify.py --require-complete`; layout bounding boxes and adjacent plane overlap are geometric proxies, not electrical or fab validation.
- Run `python3 tools/freecad/inspect_model.py models/PART.FCStd --final-feature Pad` for a final-feature gate. It launches FreeCADCmd or its Flatpak if needed, and reports shape validity, expected solid count and positive volume separately. Omit `--final-feature` for report-only inspection. Build-volume fit does not prove printability or strength.
- No kit sends G-code, controls a printer, flashes firmware or places fabrication orders.

The earlier kit was tested 2026-11-13 with KiCad 10.0.8 (the `complex_hierarchy` demo) and the FreeCAD 1.1.4 Flatpak (example plate, inspection and build-volume check). See [docs/pcb-layout-model-test.md](docs/pcb-layout-model-test.md) for an optional evaluation protocol for benchmarking PCB layout models with `layout_metrics.py`.

## Installation semantics

- `--project` must be a real directory. All selected destinations are inspected before writes and checked again when written. Symlinks, directory redirects, and nonregular file destinations are rejected. Use the project's physical path if your shell entered it through a symlink.
- New files use exclusive creation. Edits are staged next to the destination, preserve the original file mode, and replace it atomically after checking that the original still matches the plan. This is **not a multi-file transaction**. If a write fails, earlier completed writes stay in place and the installer lists them and the incomplete writes. Run `--check` before retrying. Do not run concurrent installs or move the project during an install.
- A normal install adds missing outputs and sections. A conflicting existing whole file stops the install unless you use `--skip-existing`. The installer never prunes roles or changes global CLI settings, primary models, approvals, or `.codex/config.toml`. If a profile on a selected platform already declares the selected role under another filename, the installer reports a name conflict instead of creating a duplicate. Resolve it manually before rerunning `--check`.
- `--check` is read-only. Select the same platforms, roles and kit flags you use to install. It reports current, missing, stale managed, locally modified managed, and legacy or untracked content, with targeted diffs. Unrelated custom files and sections are informational. Exit `0` means the selected managed outputs are current, `1` means drift or missing output, and `2` means invalid input or inspection failure.
- `--refresh-managed` previews updates and exact-match adoptions. Pair it with `--apply` to write. `.agent-team.json` tracks the format version and SHA-256 hashes of last-installed files, marked sections, and generated ignore patterns. Keep it with the project if you want to refresh later. Only recorded and unchanged content is eligible for replacement. Locally modified or unrecognized legacy content is preserved. See [Updating existing installations](#updating-existing-installations).

## Role selection & domain skills

Keep project teams focused (typically **3–6 roles per domain**). Add a separate role only when it buys at least one of:

1. **A distinct operating scope** (static review, command-running inspection, or implementation).
2. **A distinct model or escalation tier** (e.g., frontier audit vs. fast implementation).
3. **Disjoint file ownership** you run in parallel (e.g., `circuit-designer` vs. `pcb-layout` vs. `firmware`). Parallel software work does not need a role per layer: give each `implementer` task its own paths.

Work directly by default. Delegate for independent evidence, noisy investigation, or disjoint ownership run in parallel. Delegation often costs more usage than doing the work in one session, so do not delegate to save usage. Give agents explicit paths and ask for distilled findings. The parent owns review and integration.

When two specializations share identical runtime tools and models (such as database work vs. other server-side work, or `electronics-enclosure` vs. `cad-engineer`), use `--with-skills` to install portable `.agents/skills/<name>/SKILL.md` checklists (discovered natively by Antigravity, Codex CLI, and GitHub Copilot CLI; with `claude` in `--platforms` the same skills also go to `.claude/skills/`, the only skills folder Claude Code reads) so domain guidance loads on demand without spawning another subagent:

| Domain | Skills installed with `--with-skills` (`.agents/skills/`) |
|---|---|
| Software | `database-migrations`, `devops-ci`, `performance-profiling`, `ux-accessibility` |
| KiCad | `kicad-bom-sourcing`, `kicad-bringup-plan`, `kicad-dfm-fab`, `kicad-power-si-checks` |
| FreeCAD | `freecad-enclosure-design`, `freecad-fdm-printability` |

The software `implementer` works this way: it is one role for server-side, UI, database and build or deployment work, and `--with-skills` gives it the `database-migrations` and `devops-ci` checklists for schema changes and for CI and deployment changes.

Use `--audit-team --project PATH` for an on-disk inventory. It reports declared-name collisions, filename mismatches, and malformed profile metadata on all four platforms, and checks known Codex TOML for drift. It lists and checks skill metadata in `.agents/skills` and `.claude/skills` separately and flags overlapping Antigravity profiles and matching domain skills. This does not show what a fresh trusted client can discover.

## Role kinds

Each role in `catalog/roles.json` declares its intended scope. Actual permissions depend on the client and session.

| Kind | Edits files | Runs commands | Roles |
|---|---|---|---|
| `implementer`, `tester` | Yes | Yes | implementer, documentation, integration-tester; circuit-designer, pcb-layout, component-engineer, firmware, hardware-bringup; cad-engineer, mechanical-engineer, assembly-engineer, electronics-enclosure, slicer-specialist |
| `inspector` | No | Yes (tests, browsers, profilers, ERC/DRC, FreeCADCmd, simulations) | frontend-tester, performance; electrical-verifier, pcb-manufacturing, power-electronics, signal-integrity; printability-engineer, cad-verifier |
| `reviewer` | No | No | security, ux-designer, auditor-advisor; hardware-auditor, mechanical-auditor |

Codex static reviewers keep the shell and have instructions not to edit or run commands that change state. A Codex agent reads files through the shell, so a reviewer without it cannot open source and has to be fed excerpts; disabling it also left the editing tool in place ([runtime smoke](docs/runtime-smoke.md)). The instruction is not filesystem isolation. Parent permissions and other enabled tools still matter. For a strict no-write review, use a separate read-only Codex session and disable external write-capable tools. Command-running inspectors need a disposable checkout or an explicitly writable report location. Claude uses scoped tool lists and native skills, and Antigravity uses tool allowlists and an execution policy. Neither should be treated as an operating-system filesystem boundary.

## Where files go

| Platform | Project-local files |
|---|---|
| Codex | `.codex/agents/<role>.toml` (standalone; Codex discovers it without a `config.toml` entry, in a trusted project) |
| Claude Code | `.claude/agents/<role>.md` |
| Copilot CLI | `.github/agents/<role>.agent.md` |
| Antigravity | `.agents/agents/<role>.md` |
| Domain skills (`--with-skills`) | `.agents/skills/<skill>/SKILL.md` (portable Agent Skills layout discovered by Antigravity, Codex CLI, and Copilot CLI) when a platform other than Claude is selected, and `.claude/skills/<skill>/SKILL.md` when Claude is |

## Models and constraints

- Codex defaults use GPT-6.2 Sol for most engineering (including component engineering, where footprint and pin errors force a board respin), GPT-6.1 Terra for software implementation, frontend testing, UX review, documentation and slicer work, and GPT-6.3 Astra for security, auditors, power electronics and signal integrity. Reasoning effort ranges from Medium to Extra High.
- Claude defaults: Haiku for documentation, Sonnet for implementation, Opus for the circuit designer (native schematic edits and design calculations), component engineering and electrical verification (where a pin, footprint or rating error forces a board respin), security, the software and mechanical auditors, power electronics and signal integrity, and Fable for the hardware auditor, the last review before a board is fabricated, where a missed error costs a respin. These use documented family aliases, **not** pinned versions; modify per project if desired. Every Claude agent file also sets `effort` (High for Opus roles, Medium for Haiku, Sonnet and Fable roles), so its authored settings do not depend on a model or client default. Claude agents get the `Skill` tool for project skills, and the same 11 research roles that get Antigravity's `search_web` also get `WebSearch` and `WebFetch`.
- Most Copilot roles inherit the session model. GPT-6.2 Sol is the recommended explicit GPT session default. The five existing fast roles retain MAI pending comparison. Security, the three auditors, power electronics, and signal integrity author `gpt-6.2-astra` with `model-policy: required`. Treat that as intent unless the installed CLI demonstrates a lock. The generated tool aliases remain `read`, `search`, `edit`, and `execute`. See the [runtime compatibility matrix](docs/runtime-smoke.md#copilot-cli-compatibility-matrix).

- Antigravity defaults: `model: inherit` for every role. Custom `.agents/agents/<role>.md` files accept only the tiers `inherit`, `flash_lite`, `flash` and `pro` (not exact model IDs or effort levels). In `agy 1.5.21` (tested 2026-12-01 against `gemini-4-neon-high`), `flash_lite` resolved to `gemini-3.5-flash-lite`, `flash` to `gemini-4-hydrogen-tiered-high`, and `pro` to `gemini-4-hydrogen-tiered-xhigh`. In a later plain-session run, `model: inherit` kept Carbon Medium in the child. The `invoke_subagent` `Model` field rejected an exact model ID and accepts only the listed tiers. Do not assume it overrides an inherited profile. Tools use documented CLI names verified live on `agy 1.5.21`: `read_file` on every role, `search_web` on the 11 research-oriented roles (`security`, `auditor-advisor`, `component-engineer`, `circuit-designer`, `electrical-verifier`, `pcb-manufacturing`, `power-electronics`, `signal-integrity`, `hardware-auditor`, `mechanical-engineer`, `mechanical-auditor`), `write_file` and `edit_file` for edit roles, and `run_command` with `commandExecutionPolicy: sandbox` for run roles (`commandExecutionPolicy: off` without `run_command` for read-only reviewers); `send_message` and `manage_task` are injected implicitly by CLI. Legacy `grep_search` (silently dropped on CLI) and `find_by_name` are excluded because unknown tool names can hang subagents—pass explicit file paths or diffs when delegating to a CLI reviewer. Read-only `reviewer` roles set `mainAgent: true` for direct `agy --agent <role> --model <id>` frontier audits without cluttering `/agents` with all 26 roles; implementers, testers and inspectors set `mainAgent: false` for delegation. The named `documentation` control dispatched successfully on a committed fixture but was rejected by the standalone selector. See [Antigravity CLI (consumer plans): primary agent, escalation, and autonomy](#antigravity-cli-consumer-plans-primary-agent-escalation-and-autonomy) below.
- For every platform, real tool permissions and model availability can vary by version, plan, or environment.

### Codex primary agent

These are task-based starting points, not benchmark results for your project. The installer leaves the primary model and effort unchanged. Select them in your Codex session with `/model` or configure them separately in the target project's `.codex/config.toml`, for example:

```toml
model = "gpt-6.2-sol"
model_reasoning_effort = "medium"
```

In the tables below, Sol means `gpt-6.2-sol`, Terra means `gpt-6.1-terra`, and Astra means `gpt-6.3-astra`.

| Project / preset | Recommended primary | Adjust for the task |
|---|---|---|
| General / `software-lean` | Terra Low for changes to existing code, Sol Medium for new builds | Sol High for substantial implementation, failure-mode test design or engineering verification. Astra High for consequential audits and difficult tradeoffs. |
| Web application / `web` | Sol Medium | Terra Medium for visual and routine writing work, Sol High for complex implementation. |
| Backend, API, database / `software-lean` | Sol High | Astra High for distributed consistency, major migrations or complex security architecture. |
| Broad software / `full` | Sol High | Astra High for major redesigns across subsystems. |
| Ordinary PCB / `kicad-core`, `kicad-lean` | Sol High | Astra High when novel circuit design and unresolved engineering decisions dominate. |
| Complex electronics / `kicad-full` | Astra High | Sol High for implementation after architecture and constraints are settled. |
| Ordinary CAD and FDM / `freecad-core`, `freecad-lean` | Sol High | Medium for simple dimensional edits and familiar parametric parts. |
| Complex assemblies / `freecad-full` | Astra High | Sol High for straightforward modeling and enclosure implementation. |
| Combined PCB, firmware and enclosure | Astra High | Extra High (`xhigh`) for major cross-domain design reviews or especially difficult tradeoffs. |

Installing a `full` preset alone does not require Astra: choose based on the actual work. Astra High is also a reasonable quality-first primary when usage and latency matter less. Reserve Max for exceptional reasoning problems and Ultra for work that benefits from its subagent delegation.

### Codex specialist effort and escalation

The catalog sets integration testing and PCB manufacturing to High because their full responsibilities include failure-mode design and fabrication readiness. CAD verification defaults to Medium for its established inspection scripts. Other defaults retain the existing model split. The three auditors retain Astra Extra High for deep, comprehensive audits; use High for routine reviews or consultations.

Generated agent files author one model and effort. Codex CLI 0.172.0 kept the named role’s authored model despite a per-call request for a different model. Both calls used Medium, so the test did not establish effort precedence. Changing the role profile’s model in a fresh trusted disposable project worked. The upward targets are also written to `docs/agent-team/escalation-codex.md`. Verify any per-call override in your current client before relying on it.

| Specialist | Task-specific override |
|---|---|
| `implementer` | Starts on Terra Medium. Sol Medium is the first step up: use it for a new build or substantial implementation, or when Terra falls short. Astra High after that for complex concurrency, state machines, distributed consistency, major migrations and cross-cutting architecture. |
| `integration-tester` | Sol Medium when running established suites; retain High for test design involving concurrency, recovery, authorization or migrations. |
| `ux-designer` | Terra Medium for straightforward visual feedback. |
| `documentation` | Sol Medium for architecture, API reference or migration guides that require reasoning across complex code or conflicting sources; retain Terra Medium for routine docs. |
| `auditor-advisor`, `hardware-auditor`, `mechanical-auditor` | Astra High for incremental reviews and routine consultations; retain Extra High for comprehensive audits. |
| `circuit-designer` | Astra High for novel analog, mixed-signal or protection design. |
| `pcb-layout` | Astra High for difficult electrical/layout tradeoffs. |
| `pcb-manufacturing` | Sol Medium for export staging and established checklists; retain High for final fabrication/assembly readiness. |
| `hardware-bringup` | Astra High for ambiguous fault diagnosis spanning several subsystems. |
| `power-electronics` | Astra Extra High for difficult stability, transient and interacting protection problems. |
| `signal-integrity` | Astra Extra High for difficult return-path, stackup and coupling tradeoffs. |
| `mechanical-engineer` | Astra High for coupled load, material, thermal and tolerance analysis. |
| `electronics-enclosure` | Astra High when thermal, electrical and mechanical requirements conflict. |
| `printability-engineer` | Sol High for load-bearing parts, anisotropy and tight fits. |
| `slicer-specialist` | Sol Medium for substantial scripting or export automation; retain Terra Medium for visual slicer workflows. |
| `cad-verifier` | Sol High for unexplained geometry or export failures. |

Keep component engineering and electrical verification on Sol High: their responsibilities include pinouts, footprints, ratings and engineering validation beyond automated rule checks. Performance, firmware, CAD and assembly implementation also retain Sol High. Software implementation, frontend testing and documentation run on Terra Medium.

The `implementer`'s default follows [the December 2026 study](https://github.com/dsscheib/agent-guidance/blob/main/maintainer/V5_STUDY.md): on Codex, Terra at Low effort passed every change to existing code, as Sol at Medium did, at 7.0 against 23.9 projected credits per passing change over the whole task mix. On the new builds Terra passed 3 of 12 runs against Sol's 9 of 12, which is why Sol Medium is the first step up. Terra at Medium effort was not tested; it is a cautious starting point.

Higher effort takes more time and tokens. Validate these choices on representative tasks. Luna is an optional evaluation arm only for narrow inventory or log triage, not a catalog default. See the [official model and reasoning-effort guidance](https://learn.chatgpt.com/docs/models). Model availability is client- and account-dependent (explicit Terra selection requires Codex CLI 0.159.0+ and account access). Confirm available models in your target session with `codex debug models` before relying on Terra roles.

### Claude Code primary agent

As with Codex, these are task-based starting points, and the installer leaves the primary model and effort unchanged. Select them when starting a session, for example `claude --model opus --effort high`, or with `/model` inside a session. `--effort` accepts `low`, `medium`, `high`, `xhigh` and `max`.

In the tables below, Opus, Sonnet and Fable are the Claude Code aliases `opus`, `sonnet` and `fable`, which resolve to the latest model in each family (Claude Opus 5.5, Sonnet 5.5 and Fable 5.2 as of 2026-11-16). Fable is the most capable and costs more than Opus. Its gains above High are uneven, so move it to Extra High only where you see a measured improvement.

| Project / preset | Recommended primary | Adjust for the task |
|---|---|---|
| General software / `software-lean` | Opus High | Medium for small, well-defined changes; Fable High for difficult architecture or elusive failures. |
| Web application / `web` | Opus High | Sonnet Medium for sessions dominated by styling, visual iteration and content. |
| Backend, API, database / `software-lean` | Opus High | Fable High for distributed consistency, major migrations or complex security architecture. |
| Broad software / `full` | Opus High | Fable High for major redesigns across subsystems. |
| Ordinary PCB / `kicad-core`, `kicad-lean` | Opus High | Fable High when novel circuit design and unresolved engineering decisions dominate. |
| Complex electronics / `kicad-full` | Fable High | Opus High for implementation after architecture and constraints are settled. |
| Ordinary CAD and FDM / `freecad-core`, `freecad-lean` | Opus High | Medium for simple dimensional edits and familiar parametric parts. |
| Complex assemblies / `freecad-full` | Fable High | Opus High for straightforward modeling and enclosure implementation. |
| Combined PCB, firmware and enclosure | Fable High | Extra High (`xhigh`) for major cross-domain design reviews or especially difficult tradeoffs. |

Installing a `full` preset alone does not require Fable: choose based on the actual work. Reserve Max for exceptional reasoning problems.

### Claude Code specialist overrides

Generated Claude agent files set `model` and `effort` from `claude_model` and `claude_effort` in `catalog/roles.json`: Opus roles start at High; Haiku, Sonnet and Fable roles at Medium, so each escalation step below (Sonnet High, Fable High) is a real step up. To change a specialist's effort permanently, edit the `effort:` line (`low` to `max`) in its `.claude/agents/<role>.md` file. Every override below is an escalation, written to `docs/agent-team/escalation-claude.md` as an [escalation setting](#model-escalation). "Sonnet High, then Opus High" is a two-step escalation: Opus only if Sonnet High also falls short. Likewise "Opus Extra High, then Fable High": Fable, which costs more, only if Opus Extra High also falls short.

| Specialist | Default | Task-specific override |
|---|---|---|
| `implementer` | Sonnet | Sonnet High, then Opus High for complex concurrency, state machines, distributed consistency, major migrations and cross-cutting architecture; retain Sonnet for ordinary implementation, including visual/component work. |
| `integration-tester` | Sonnet | Sonnet High, then Opus High for test design involving concurrency, recovery, authorization or migrations; retain Sonnet for running established suites. |
| `security` | Opus | Fable High for complex security architecture or threat models spanning several services. |
| `auditor-advisor`, `mechanical-auditor` | Opus | Opus Extra High, then Fable High for comprehensive audits; the default for incremental reviews and routine consultations. |
| `hardware-auditor` | Fable | Fable High for comprehensive audits, such as the review before fabrication; the default for incremental reviews and routine consultations. |
| `circuit-designer` | Opus | Fable High for novel analog, mixed-signal or protection design. |
| `pcb-layout` | Sonnet | Sonnet High, then Opus High for difficult electrical/layout tradeoffs. |
| `pcb-manufacturing` | Sonnet | Sonnet High, then Opus High for final fabrication/assembly readiness; retain Sonnet for export staging and established checklists. |
| `hardware-bringup` | Sonnet | Sonnet High, then Opus High for ambiguous fault diagnosis spanning several subsystems. |
| `power-electronics` | Opus | Opus Extra High for difficult stability, transient and interacting protection problems. |
| `signal-integrity` | Opus | Opus Extra High for difficult return-path, stackup and coupling tradeoffs. |
| `mechanical-engineer` | Sonnet | Sonnet High, then Opus High for coupled load, material, thermal and tolerance analysis. |
| `electronics-enclosure` | Sonnet | Sonnet High, then Opus High when thermal, electrical and mechanical requirements conflict. |
| `printability-engineer` | Sonnet | Sonnet High, then Opus High for load-bearing parts, anisotropy and tight fits. |
| `cad-verifier` | Sonnet | Sonnet High, then Opus High for unexplained geometry or export failures. |
| `documentation` | Haiku | Sonnet Medium for architecture, API reference or migration guides that require reasoning across complex code or conflicting sources; retain Haiku for routine docs. |

Component engineering and electrical verification run on Opus by default, like their Codex counterparts on Sol High. Software implementation, performance, firmware, CAD, assembly and slicer work, frontend testing and UX review retain Sonnet. Documentation runs on Haiku, the light tier that matches GPT-6.1 Terra in Codex and `mai-code-2-flash` in Copilot; it is a trial, so check it on real documentation tasks. Validate these choices on representative tasks and adjust based on observed results. See the [Claude Code subagent documentation](https://code.claude.com/docs/en/sub-agents) for supported frontmatter fields.

### Copilot CLI specialist overrides

The generated `docs/agent-team/escalation-copilot.md` gives the model and reasoning effort for each task. These recommendations are based on the roles' responsibilities and the models' published strengths. [GitHub Copilot model comparison](https://docs.github.com/en/copilot/reference/ai-models/model-comparison) · [OpenAI model guide](https://learn.chatgpt.com/docs/models)

- **GPT-6.2 Sol** at High for unexplained CAD failures, and Medium for slicer scripting, export automation and complex documentation (architecture, API reference, migration guides). Medium is also the `implementer`'s first step up, for a new build or substantial implementation.
- **GPT-6.2 Astra** at High for complex software concurrency, state machines, major migrations and cross-cutting architecture (`implementer`, after Sol Medium), PCB layout tradeoffs, board bring-up and conflicting enclosure requirements. These tasks can require several rounds of diagnosis and verification.
- **Claude Sonnet 5.5, then Claude Opus 5.5**, both at High, for failure-mode test design, novel circuit design, final fabrication review, coupled mechanical analysis and difficult printability decisions. Sonnet is the mid-tier first step; Opus runs only if Sonnet also falls short.
- **Agent model** at Extra High (`xhigh`) for complex security reviews, comprehensive audits and difficult power or signal-integrity work. The profile requests Astra with a required policy. Verify the resolved model and effort before relying on it.

MAI Code 2 and MAI Code 2 Flash remain fast defaults for their existing roles, not escalation targets. Compare them on representative work before changing the catalog.

Select **GPT-6.2 Sol explicitly** for a GPT primary session. Where the CLI honors it, set `model` and `reasoning_effort` on the `task` call. For “Agent model,” request the effort only. For an unlocked role when GPT-6.2 is unavailable, explicitly request **Claude Sonnet 5.5** at the listed supported effort. Reserve **Opus 5.5** for authored higher steps. If Auto or the current client will not honor the intended setting, ask the user to choose an explicit compatible session model or client. Do not silently accept fallback on sensitive audits.

The single-model `model-policy` renderer is unchanged. On CLI 1.0.117, the authenticated Auto probes observed that `modelPolicy`, `models`, and profile `reasoningEffort` were ignored. Explicit model selection was unavailable in the test session, so the full compatibility matrix, effective effort resolution, and a working Astra lock remain unverified. See the [versioned smoke record](docs/runtime-smoke.md#implementation-verification-record).

### Antigravity CLI (consumer plans): primary agent, escalation, and autonomy

Because `.agents/agents/*.md` subagents use `model: inherit` and cannot pin exact model IDs, model selection and multi-agent escalation on Antigravity happen at the session level, via `agy --agent`, or through Antigravity's orchestrators:

- **Everyday primary (configurable Orchestrator):** On Google AI Pro / Google AI Ultra, selecting `Orchestrator` in `/model` lets you configure `Planner` (`Gemini 4 Neon`, `Gemini 4 Carbon`, or `Claude Opus 5.5`), `Executor` (`Gemini 4 Hydrogen`, `Gemini 4 Neon`, or `Claude Sonnet 5.5`), and per-role `Effort` (default `high`; picking the same model at distinct efforts runs two-phase plan-and-execute in `agy 1.5.17+`). Check the resolved child model before assuming Orchestrator used the configured Executor instead of the Planner.
- **Deep reviews, audits, and hard single-track tasks:** Switch `/model` (allowed mid-turn for the next message in `1.5.17+`) to **Gemini 4 Neon (High/XHigh)**, **Gemini 4 Carbon (High)**, or **Claude Opus 5.5 (High)** before invoking `auditor-advisor`, `security`, `hardware-auditor`, or `mechanical-auditor`; or launch a read-only reviewer directly on a frontier model via `agy --agent hardware-auditor --model gemini-4-carbon-high` (all `reviewer` roles set `mainAgent: true` and need explicit file, diff, or report paths); or run **`/boost`** for hard single-track bugs, algorithms, and race conditions.
- **Scripted fan-out & verify-fix loops (`/run-workflow`):** Use Dynamic Workflows (`/run-workflow`) to run Python `parallel()`, `pipeline()`, and multi-turn stateful reviewer→fixer→reviewer loops invoking your installed `.agents/agents/<role>.md` roles via `type_name` where supported. For isolated work use `workspace="share"` or `"branch"` (includes uncommitted changes since `1.5.5`). Do not depend on a workflow asking for ungranted permissions. Arrange its tool approvals before starting it, in either the TUI or `agy -p`.
- **Parallel multi-model teams (`/swarm`, not `/teamwork`):** User-invoked `/swarm` coordinates named workers and a `@verifier` on a live `/swarm board` and accepts exact per-worker model IDs (for example, `gemini-4-hydrogen-high` or `gemini-pro-orchestrator-neon` for implementation workers and `gemini-4-neon-high`, `gemini-4-neon-xhigh`, `gemini-4-carbon-high`, or `claude-opus-5-5-high` for auditors/verifiers). Agents cannot start `/swarm` or override worker models on their own (`1.5.13+`), so the user must invoke `/swarm` and request any alternate worker models. Its workers are briefed by prompt and must not be treated as inheriting project reviewer tool allowlists. Reserve `/teamwork` for long-horizon, multi-milestone projects in `~/teamwork_projects/`.
- **Enabling more autonomy safely:**
  - **Permission baseline (`settings.json`):** Use `auto` mode where available, or `"agentMode": "accept-edits"` + `"toolPermission": "proceed-in-sandbox"` + `"enableTerminalSandbox": true` on accounts where `--mode auto` is unavailable. Pair higher autonomy with `"allowNonWorkspaceAccess": false`, `"notifications": true`, a `"deny"` safety floor (`command(rm -rf /)`, `command(sudo)`, `read_file(~/.ssh)`, `write_file(~/.ssh)`, `read_file(~/.aws)`), and `"ask"` rules on `command(git push)` and destructive git commands.
  - **Sandbox and hardware kits:** On the tested agy 1.5.21 Linux sandbox, the KiCad Python venv, user KiCad libraries, and user Flatpak installation under `~/.local/share` were hidden, and `/run/user` was unavailable. Network and most of `~/.config` are also restricted. Compare a missing dependency with a host check before reinstalling anything. If KiCad IPC or FreeCAD Flatpak cannot run from the sandbox, have the user run the exact check in their host shell. If the client supports explicit approval for that command, scope it to the outer command (for example `command(python3 tools/freecad/inspect_model.py)`) rather than granting blanket interpreter access. Live IPC edits still require a verified board path.
  - **Long-running objectives (`/plan` → `/goal`):** Align on requirements and checks with `/plan`, then run `/goal <objective with explicit verification criteria>` so the agent keeps iterating until verified and waits for background subagents/tasks (`1.5.19` auto-resume).
  - **Optional `.agents/hooks.json` guardrails:** Workspace hooks fire on **both** the primary agent and subagents (verified on `agy 1.5.21`), making `PreToolUse` (`decision: "deny"`) effective for team-wide safety guardrails. If you configure a `Stop` verification hook, guard it with `terminationReason == "NO_TOOL_CALL"`, `executionNum == 0`, `fullyIdle == true`, and a state/scope check—do **not** rely solely on `continuationActive` (observed remaining `false` at `executionNum: 1` on `agy 1.5.21`). Scope a Stop hook requiring shell or edits to the primary so it cannot trap a static reviewer.
- **CLI reviewer scope & reloading:** In Antigravity CLI, read-only reviewers (`commandExecutionPolicy: off`, no `run_command`) have `read_file` for repository inspection without a local grep/glob tool (research reviewers also receive `search_web` for external lookup). Have the parent agent supply explicit file paths or diffs in the delegation prompt. Antigravity reloads `.agents/agents/*.md` on the next user turn as well as on restart.

### Model escalation

Start with each profile's defaults. Escalate after the specialist asks or its result still falls short after specific feedback. Read only your platform's `docs/agent-team/escalation-<tool>.md`. Use one available override at a time, stop if no higher step is authored, and ask the user when a client or model switch is required. On Antigravity, do not repeat dispatch unchanged when the user needs to choose a different model. Platform notes include existing recognized roles on incremental installs and do not add entries for uninstalled roles.

## Verification

After applying, run `--check` and `--audit-team` against the target. Then restart the client in a trusted project and verify installed roles and permissions with a bounded inspection task. Codex uses standalone `.codex/agents/*.toml` profiles; do not add global configuration just to load them. The [opt-in runtime runbook](docs/runtime-smoke.md) separates on-disk state from effective discovery, model and effort, skills, and reviewer behavior.

## Customization

Edit `catalog/roles.json` to change descriptions, `domain` (`software`, `kicad` or `freecad`), recommended model defaults or `escalation` rules, and `catalog/role_details.json` to change responsibilities. Each escalation rule defines `when` and can set `codex_model`/`codex_effort`, `claude_model`/`claude_effort` or `copilot_model`/`copilot_effort`. `copilot_model` is required by default; add `"copilot_model_policy": "preferred"` to author an overridable model. Its escalation rule can then set `copilot_model`. For a required Copilot model, set only `copilot_effort` in the escalation rule. An optional `mid` object in a rule (for example `{"claude_model":"sonnet","claude_effort":"high"}`) adds a mid-tier first step for platforms whose rule also sets a final model; it is shown as `A → B` and cannot set a model for a required Copilot model. These are the canonical definitions used to generate all platforms. Shared principles come from `catalog/practices.md` for software roles and `domains/<domain>/practices.md` for the hardware domains. Each domain's `AGENTS.md` section and its `files/` tree (laid out at install paths) make up its kit. Printer, OS, sourcing, and tool facts live in the kit's `AGENTS.md` section and `docs/` templates, not in the agents, so fill those in for your environment. Plain reruns do not overwrite existing profiles. Use the managed upgrade workflow below.

### Updating existing installations

Use the same project, platform, role, and kit selections each time:

```bash
python3 bootstrap.py --project /path/to/project --preset software-lean --with-agents-md --check
python3 bootstrap.py --project /path/to/project --preset software-lean --with-agents-md --refresh-managed
python3 bootstrap.py --project /path/to/project --preset software-lean --with-agents-md --refresh-managed --apply
```

For a legacy installation, exact matches are eligible for adoption. Differing legacy files, locally edited output, and old unmarked escalation tables stay untouched. For each flagged path or section, back up your changes, then read the targeted diff. Keep intentional customizations and accept the reported drift, or merge them into a separate project-owned section or file and replace the generated portion with the current template. Old `## Model escalation: … roles` sections in `AGENTS.md` are obsolete; move any project-specific guidance you want to keep before removing them. To replace an old platform table, back up the old file, move custom notes aside, and let the installer create the new notes in the cleared path.

To re-adopt intentionally restored generated content that was previously tracked, remove only the relevant file or section entry from `.agent-team.json` after backing it up. Then preview `--refresh-managed` again. Only exact generated content can be adopted. Do not transplant the entire manifest from another project. Run `--check` after applying. No roles are removed automatically, including the four from the [earlier role set](#coming-from-the-earlier-role-set). If an older installation linked `.claude/skills` to `.agents/skills`, inspect and remove the link yourself before installing native Claude copies. The installer will not follow it.

Documentation references (agent file fields and tool names for Codex and Copilot CLI checked 2026-11-13; Antigravity checked 2026-12-01):
- https://learn.chatgpt.com/docs/agent-configuration/subagents
- https://code.claude.com/docs/en/sub-agents
- https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli
- https://antigravity.google/docs/subagents
- https://antigravity.google/docs/skills
- https://antigravity.google/docs/models
- https://antigravity.google/docs/swarm
- https://antigravity.google/docs/dynamic-workflows
- https://antigravity.google/docs/commands/goal
- https://antigravity.google/docs/sandbox
- https://antigravity.google/docs/hooks
- https://antigravity.google/docs/cli/reference

## Running tests

```bash
python3 -m unittest discover -s tests -v
```

Requires Python 3.11+ (stdlib only, no third-party dependencies).

## License

MIT — see [LICENSE](LICENSE).
