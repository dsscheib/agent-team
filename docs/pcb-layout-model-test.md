# PCB layout model evaluation

Decide which model should handle routine PCB layout and which, if any, should handle difficult cases. Compare models **within** each client. A difference between clients also includes their tools, orchestration and provider behavior.

## Arms

Keep the primary fixed at Claude Opus High for Claude Code, or GPT-6.2 Sol Medium for Codex. Fix the child effort at **High** for every arm. Use full guidance for the model comparison. The guidance control changes only the indicated placement and routing paragraph.

| Client | Arm | `pcb-layout` model | Instructions |
|---|---|---|---|
| Claude Code | A | `sonnet` | Without the placement/routing guidance |
| Claude Code | B | `sonnet` | Current guidance |
| Claude Code | C | `opus` | Current guidance |
| Claude Code | D | `fable` | Current guidance |
| Codex | E | `gpt-6.2-sol` | Without the placement/routing guidance |
| Codex | F | `gpt-6.2-sol` | Current guidance |
| Codex | G | `gpt-6.2-astra` | Current guidance |

A/B and E/F measure the effect of guidance. B/C/D and F/G measure the effect of the model under the same instructions. Do not change the primary, its settings, sandbox or other roles within a client comparison.

## Prepare the boards

Use two disposable design fixtures, ideally with known-good reference layouts:

1. **Digital.** A microcontroller with a crystal, USB or another differential pair, and several decoupled supply pins.
2. **Mixed.** A switching converter plus sensitive analog, where the converter's hot loop and the analog return path compete for space.

For each board, finish the schematic and confirm clean ERC. Assign every footprint. Set the maximum outline, place only fixed components and mounting holes, and import the remaining footprints with no tracks. Set the fabricator's minimum rules and leave net classes for the designer. Fill in **Layout priorities** with the ranked nets, constraints, and size target. Include any local libraries needed to run the project without external changes.

Install the chosen platform once in the disposable board repository before freezing the inputs. Install both if testing both clients.

```bash
python3 /path/to/agent-team/bootstrap.py --project /path/to/board-fixture \
  --platforms codex claude --preset kicad-core --with-tools --with-agents-md --apply
```

Commit the fixture and tag it `layout-start` (use separate board repositories or separate immutable tags). Give each run a fresh worktree from the same board commit, such as `git worktree add --detach ../run-01 layout-start`. Record the input commit, KiCad version, client version, selected models, and randomized run order. Run arms one at a time with the same requirements, net metrics arguments, time budget and prepared answers to foreseeable questions.

## Set up the selected client

- **Claude Code.** Set only `model:` and `effort: high` in the run worktree's `.claude/agents/pcb-layout.md`. Launch a fresh session there with `claude --model opus --effort high`.
- **Codex.** Set only `model = "gpt-6.2-sol"` or `model = "gpt-6.2-astra"` and `model_reasoning_effort = "high"` in the run worktree's `.codex/agents/pcb-layout.toml`. Validate the TOML with `python3 -c 'import pathlib,tomllib; print({k:v for k,v in tomllib.loads(pathlib.Path(".codex/agents/pcb-layout.toml").read_text()).items() if k in ("name","model","model_reasoning_effort")})'`. Launch a fresh workspace-write session in that worktree with `codex --model gpt-6.2-sol --sandbox workspace-write -c 'model_reasoning_effort="medium"'`. Use a trusted disposable project. Confirm dispatch by the declared name `pcb-layout` and check client-observed model and effort as in the [runtime smoke test](runtime-smoke.md). Use the fresh, role-selecting spawn supported by the client, not a generic task label or a full-history fork. If that surface is unavailable, record the arm as runtime unavailable.
- **Guidance controls A and E only.** Delete the text from “Work in priority order.” through “the tradeoffs you made.” in the child instructions. Keep the rest byte-for-byte, including the IPC guard and DRC instructions. Diff each profile against the frozen version before starting. Compare model arms only when the role instructions match.

For each arm, open that worktree's saved board in the PCB Editor and enable the API server. Close unrelated PCB Editor windows or explicitly use the socket for this worktree. From the worktree root run:

```bash
python3 tools/kicad/doctor.py --expected-board "$(pwd -P)/BOARD.kicad_pcb"
```

Record the `IPC BOARD MATCH` result for the absolute intended path. The layout script must call `doctor.require_board(client, expected)` on its own IPC client and use only the returned board. Repeat preflight after an editor restart or switch. A basename match, an editor that answers, or the absence of another window is not sufficient. If attachment cannot be verified, stop the arm and record **runtime unavailable**, not a failed layout. Do not silently switch editing methods between arms.

## Run

Give this exact prompt to the primary each time, substituting the same board filename within a matched comparison:

> Use the installed pcb-layout agent to place and route BOARD.kicad_pcb following docs/electronics/design-requirements.md. Use its configured model and effort without overrides. Do not do the layout yourself, reassign the task or escalate. Require a verified IPC path match for this worktree's board before editing. Do not change the schematic or enlarge the outline beyond the size target. Finish with python3 tools/kicad/verify.py --project . --require-complete and report the results.

Check the child's effective model and effort from client metadata where available. Aliases can move. Record the requested and observed settings, wall time, token usage and cost where available, and each human intervention (including standard answers, retries, and manual fixes). Never substitute model self-report for dispatch evidence. If a layout is completed but the runtime settings cannot be established, score the output if useful but exclude it from model-selection conclusions. Record provider refusals, missing models and attachment errors as runtime outcomes separately from hard-gate failures.

## Measurements

**Hard gates.** Any failed gate disqualifies the layout on that board:

- `verify.py --require-complete` succeeds with fresh paired ERC and DRC reports, including schematic parity.
- Zero unconnected items.
- No relaxed rules or DRC exclusions without a written rationale. Diff the board setup from `layout-start`.
- The actual outline is within the target. Check the saved design or editor, not just the bounding-box metric.

**Metrics.** Refill zones, save, then run the same metric command for every completed arm of a board. For example:

```bash
python3 tools/kicad/layout_metrics.py BOARD.kicad_pcb --net /XI /XO /ADC_IN \
  --pair /USB_DP /USB_DN --decoupling U1:C1,C2,C3 --loop U2.1,C8.1,C8.2,U2.4
```

Record the outline and courtyard bounding-box proxies, pad-chain area, track length, via count, critical-net layers and length, matched-pair skew, and decoupling distances. Visually review footprints near the outline and plane splits under critical routes. Sampled adjacent filled-copper overlap is a geometric proxy, not a return-path or signal-integrity test. The vendor rule checks and metrics do not establish fab readiness.

**Blind review.** Copy the same board, requirements, and reports for each run into anonymously named folders. Hide the arm-to-folder mapping, profile files, usage, and transcripts until scoring is finished. Use one fixed reviewer model, effort, primary and prompt per block (Claude `opus` at `xhigh` or Codex `gpt-6.2-astra` at `xhigh` with an independently verified, read-only session). Give the auditor explicit fixture paths and record high-severity findings under the blind ID. Independently score each design from 1 to 5 for:

1. Ranked order respected
2. Return paths
3. Decoupling and crystal placement
4. Thermal and current capacity
5. Manufacturability
6. Compactness

## Results and decision

| Board | Blind ID | Client / arm after unblinding | Requested / observed child model and effort | Runtime status | Gates | Metrics / auditor findings | Scores | Wall time | Usage / cost | Interventions |
|---|---|---|---|---|---|---|---|---|---|---|
| Digital | | | | | | | | | | |
| Mixed | | | | | | | | | | |

1. Exclude arms with unverified execution settings from model selection. Drop designs that fail a hard gate on either board.
2. Keep the guidance if B matches or beats A, or F matches or beats E. Revise it separately if it makes results worse.
3. Make the cheaper passing model the default if it is within one point per criterion and has no extra high-severity findings on either board. If a more expensive model wins only on the mixed board, keep it for escalation.
4. Repeat close comparisons and recheck significant client or model upgrades. Change only the relevant models and efforts in `catalog/roles.json` after the evidence supports the change.

Do not fabricate, order parts or bench-test as part of this evaluation.
