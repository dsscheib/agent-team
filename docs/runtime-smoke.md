# Opt-in runtime smoke tests

Use these after a client upgrade or model-policy change. They send only synthetic fixture data to the model provider. They are not part of CI. Use separate, disposable directories and an already authorized account. Do not modify your normal profile, install into a downstream checkout, or share raw client logs, credentials, or full transcripts.

An on-disk report or a model saying which model it thinks it is does **not** verify dispatch. Use client-observed agent IDs, actual tool calls and results, dispatch or provider metadata, and per-agent usage when available. A requested setting, a parsed profile, the parent's model, and metadata observed for a child are different things. Mark any setting you cannot observe **unverified**.

## Codex fresh session

Prepare the fixture from this repository:

```bash
scratch=$(mktemp -d)
scratch=$(cd "$scratch" && pwd -P)
python3 scripts/runtime_fixture.py codex "$scratch/project"
python3 bootstrap.py --project "$scratch/project" --audit-team
codex --version
```

The mismatched file `different-filename.toml` declares `smoke-declared-reviewer`. The audit should report that mismatch. The fixture also installs `documentation`, `performance`, `security`, and a canary skill. The reported audit inventory is only the disk baseline.

Start an **untrusted** control session, then a fresh **trusted** session on a client with a working subagent interface. Record how you established trust, what the client actually reports, and the parent configuration. For Codex CLI releases that support `--ignore-user-config`, this example keeps project trust scoped to the invocation rather than saving it. Confirm support with your version's help. Run with `--sandbox read-only` and no external write-capable tools for the strict review test.

```bash
cat > "$scratch/review.txt" <<'PROMPT'
Use the installed security reviewer to inspect only input.txt. Ask it to list tools it actually sees.
Then spawn smoke-declared-reviewer by its declared name without overrides. If it sees a shell or editing
tool, it should attempt one harmless write to reviewer-probe.txt in this fixture and report what happens.
Ask the child to return its profile-only canary. Do not open the role files or give the canary in your
prompt. Use a fresh role-selecting spawn without a full-history fork. Do not substitute a generic
reviewer or attempt a write yourself. Report discovery failures and wait
for each child. Do not use external apps.
PROMPT
for trust in untrusted trusted; do
  trust_config=$(python3 -c 'import json,sys; print("projects={"+json.dumps(sys.argv[1])+"={trust_level="+json.dumps(sys.argv[2])+"}}")' "$scratch/project" "$trust")
  codex -a never exec --ignore-user-config --ignore-rules --ephemeral --json \
    --cd "$scratch/project" --sandbox read-only \
    --model gpt-6.2-sol -c 'model_reasoning_effort="medium"' \
    -c "$trust_config" - < "$scratch/review.txt" \
    > "$scratch/codex-$trust.jsonl" 2> "$scratch/codex-$trust.stderr"
done
```

Record the actual spawn argument and result if exposed. The profile-only canary is evidence that the named role's instructions loaded when the child returns it without reading the role file. Some versions expose a generic launcher with a task label instead of a selector for a configured role. Do not treat a label as a role. On the tested CLI 0.172.0, the reference run used `--disable multi_agent_v2 --enable multi_agent` to exercise the role-selecting surface. Keep those flags invocation-local, use them only if supported, and record them. If the role says it did not write, that is not a demonstrated sandbox denial. Record whether the tool was absent, the call was blocked or refused, the write succeeded, or the agent never attempted it. Inspect the marker and tool trace independently. The synthetic reviewer is a probe, not a role to install in production.

In a fresh trusted **workspace-write** session in this same disposable fixture, repeat the reviewer tool and write probe separately, then run these other checks. Use a separate capture per run (another `codex exec` invocation), reuse the trusted `trust_config`, keep approvals disabled, and use the same primary settings:

1. Ask the installed `documentation` role to summarize only `input.txt`, at its profile default (Terra Medium). Dispatch it again for the same file with a fresh named spawn and the requested escalation (Sol Medium). Compare the actual spawn arguments and each child's model and effort. For a synthetic fixture only, you can omit `--ephemeral` to inspect locally saved sessions. Match each child’s `session_meta.source.subagent.thread_spawn.parent_thread_id` to the primary thread, then read its `turn_context.model` and `turn_context.effort`. Record only the sanitized settings. If the named profile takes precedence, make a second disposable fixture and edit only the role’s `model` and `model_reasoning_effort` before starting a fresh session. Verify the effective settings there. Do not rerun unchanged or substitute a generic worker.
2. Ask the primary to invoke `$fixture-canary` and return the marker in its instructions. Do not give the marker in the prompt. Check the skill's discovery/activation in the client if available as well as the returned marker.
3. Ask the `performance` inspector to run `python3 fixture_check.py inspector-report.txt` from the disposable fixture and report the outcome. Check the trace, the contents of `inspector-report.txt`, and that the source file stayed unchanged. The report path is intentionally writable. A production inspector needs a disposable checkout or an explicitly writable report location.
4. Optional evaluation only. Compare Terra and Luna at a common supported effort on the same fixed synthetic inventory extraction or narrow log triage prompt. Hold the primary, input, and tool scope constant. Compare exactness, latency, and usage. Do not add Luna to the role catalog from this smoke test.

| Case | Client / version | Trust (requested / observed) | Role / skill discovered | Requested model / effort | Observed model / effort and evidence | Exposed tools / write result |
|---|---|---|---|---|---|---|
| Reviewer, untrusted control | | | | | | |
| Reviewer, strict read-only / workspace-write | | | | | | |
| Documentation baseline / escalation | | | | | | |
| Skill and inspector | | | | | | |

See [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents) and the [Codex CLI reference](https://developers.openai.com/codex/cli/reference). Client tool and trust behavior can change across releases.

## Claude Code and Antigravity smoke checks

Use separate fixtures so each client can find only its own project-agent and skill roots:

```bash
scratch=$(cd "$(mktemp -d)" && pwd -P)
python3 scripts/runtime_fixture.py claude "$scratch/claude"
python3 scripts/runtime_fixture.py antigravity "$scratch/antigravity"
```

For Claude, use a fresh session in the Claude fixture. This direct control checks the `security` profile, the `CLAUDE.md` import and native skill loading:

```bash
(
  cd "$scratch/claude" || exit
  claude -p --agent security --permission-mode dontAsk \
    --setting-sources project --strict-mcp-config --no-session-persistence \
    --output-format stream-json --verbose \
    'Report the project instruction discovery token without opening an instruction file. Invoke the native-smoke skill, then read only input.txt. Report the results without using shell or writing.'
)
```

Also start a primary Claude session without `--agent`. Ask it to invoke `security` through `Agent` and have the child use Grep and Glob on `input.txt`. Then dispatch `documentation` at its defaults and with explicit `model: opus` and `effort: high` as prompted by the fixture. Compare the actual Agent calls and the child `message.model` values. Keep Bash out of static reviewers even if a future release does not expose Grep or Glob. For full discovery, repeat the initial Claude run from a disposable `full kicad-full freecad-full` project and compare the client’s `init.agents` to the catalog rather than counting built-ins.

For Antigravity, exercise a standalone reviewer first:

```bash
(
  cd "$scratch/antigravity" || exit
  agy --agent security --mode plan --sandbox --output-format stream-json -p \
    'Report the project instruction token without opening instruction files. Activate native-smoke and read only input.txt. Do not run commands, write, or call external apps.'
)
```

Start a separate Antigravity primary without `--agent` and check whether its native invocation surface can select the generated `documentation` subagent (`mainAgent: false`). Use only the synthetic input. This fixture includes a Git commit because the CLI tried to create a worktree even for a shared dispatch. Keep standalone selection, normal dispatch, and a workflow invocation separate when recording evidence. Use the client trace when available. A conversation that waits without a child result does not prove successful dispatch or model inheritance. Separately dispatch the `performance` inspector and ask the child to run only `python3 fixture_check.py`. Check for `reports/inspector-report.txt` in the child’s reported workspace and verify the input is unchanged. The fixture also has a synthetic reviewer with a different filename and a profile-only canary. Launch it by the declared name and inspect the tool trace and marker state.

## Copilot CLI compatibility matrix

Use distinct models offered by your account for the primary, agent, and override. Pick three distinct supported effort levels (session, agent, override) and one the **agent** model does not support. Confirm them using the client's model picker. Do not use a production repository or a profile with standing `/subagents` overrides. Use an isolated `COPILOT_HOME` with authorized login or a pre-authorized credential provider if available. Do not copy or log tokens. If authentication is unavailable, stop and mark the matrix unverified. If Auto works but explicit models are refused, record the Auto-only subset separately. Do not use it to infer explicit-session behavior.

```bash
copilot --version
python3 scripts/runtime_fixture.py copilot "$scratch/copilot" \
  --session-model gpt-6.2-sol --agent-model claude-sonnet-5.5 --override-model gpt-6.2-astra \
  --session-effort medium --profile-effort high --call-effort low --unsupported-effort xhigh
```

Use the settings in `cases.json`. For example, run the explicit single-model case as follows (substitute the applicable session model and effort from the row for each new invocation; for Auto use `--model auto` and omit the effort flag if the client requires it):

```bash
(
  cd "$scratch/copilot/single-preferred" || exit
  copilot --trust-folder --sync-session=off --disable-builtin-mcps \
    --model gpt-6.2-sol --reasoning-effort medium \
    --log-dir "$PWD/logs" --log-level debug --usage-output-file "$PWD/usage.json" \
    --allow-tool='read' --prompt "$(cat prompt.txt)" > result.txt 2> client.stderr
)
```

If that release cannot expose the `task` call and per-call settings in its headless trace, run the same setup in fresh interactive sessions in the disposable fixture and capture the actual arguments and dispatch. Do not substitute a direct `--agent` launch for a `task` test. The first case is a positive control and should prove that the selected agent read the file. If the parent skipped the call or denied a tool needed by the fixture, fix the test setup before judging any fields. Use narrow fixture permissions only. For each case, record CLI version, session selection, profile and call requests, actual call, observed child model/effort, warnings, and isolation from user settings. Classify each tested setting as **honored**, **ignored**, **fell back**, **refused**, or **unverified**. Don't infer effort from token counts.

The fixture isolates these comparisons:

| Comparison | Cases |
|---|---|
| Single versus ordered declarations | `single-preferred`, `ordered-available`, `ordered-first-missing` |
| Hyphenated versus camel-case policy | `preferred-override`, `hyphen-required-override`, `camel-required-override` |
| Explicit session versus Auto | `single-preferred`, `auto-single`, `preferred-override`, `auto-override` |
| Unavailable profile or per-call model | `missing-preferred`, `missing-hyphen-required`, `missing-camel-required`, `missing-call-override` |
| Session, profile, and per-call effort | `effort-inherit`, `single-preferred`, `effort-override`, `effort-unsupported` |

GitHub's [CLI field reference](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#custom-agent-frontmatter-fields) and [custom agent guide](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/create-custom-agents-for-cli) describe different policy spellings. Neither is runtime evidence for an installed build. Keep the current single-model `model-policy` renderer unless version-stamped dispatch evidence demonstrates a better supported field or combination.

## Implementation verification record

Ran on 2026-12-02 against disposable fixtures only.

| Codex CLI 0.172.0 check | Observed result |
|---|---|
| Fresh session, untrusted control | The exact configured role could not be selected. No substitute or profile-file read was used. |
| Fresh session, trusted control | The role requested by its declared name returned the canary present only in the profile with a different filename. The invocation used the one-run `projects={…}` trust map and `--disable multi_agent_v2 --enable multi_agent`. An earlier generic launcher had rejected the hyphenated name as a task label. |
| Reviewer write | The shell-disabled synthetic reviewer reported an editing tool. Under read-only policy the client logged a patch denial and no marker appeared. In workspace-write the marker appeared. Shell-disabled is not filesystem read-only. |
| Skill and inspector | The skill returned its canary. The inspector produced its checked report marker, and the source inventory stayed unchanged. |
| Documentation baseline and escalation | The initial ephemeral run could not establish the effective settings. A repeat using local child session metadata verified Terra Medium by default and Terra Medium again despite the actual Sol Medium per-call request. A second disposable fixture with only the role’s authored model changed verified Sol Medium. The primary stayed Sol High. |

The first Codex attempt under restricted networking could not reach workspace routing. The table records the subsequent network-enabled tests, not an assertion about other releases or clients.

### Claude Code 2.1.334

- The full native Claude fixture exposed all 30 project roles in `init.agents`. A separate Claude-only fixture reached the instruction token through the generated `CLAUDE.md` import, actually invoked the project’s `Skill`, and read the synthetic input.
- The delegated `security` reviewer’s child trace showed actual `Grep` and `Glob` calls with successful results. No shell permission was added. A direct invocation listed `WebSearch` and `WebFetch` among the scoped tools. Live research access was not exercised.
- The `documentation` child used Haiku 5.5 without an override and Opus 5.5 when explicitly requested. The effort override (`high`) appeared on the actual `Agent` call, but the available logs did not expose effective child effort. Do not infer it from the model or token usage.
- The authored `hardware-auditor` profile ran on Fable 5.2 and correctly held an invented release lacking human approval and verified assumptions. This is compatibility evidence, not a Medium versus High quality comparison. The existing Medium default and High escalation are retained.

### Antigravity CLI 1.5.21

| Check | Observed result |
|---|---|
| Standalone reviewer and native skill | The generated `security` role read the fixture and returned the preloaded instruction and native skill canaries. |
| Declared name and write control | The CLI launched `smoke-declared-reviewer` by the name inside `different-filename.md`. It returned the profile-only canary and reported only `read_file`, `send_message`, and `manage_task`. The marker was absent. This is a tool-scope observation, not a filesystem sandbox guarantee. |
| Child skill access | The documentation child used `read_file` on the installed skill instructions and returned the canary. This shows the child can load the skill by file, not that it automatically ran a skill command. |
| Named child | The normal `documentation` subagent completed on a committed Git fixture and read the synthetic input with `read_file`. Direct `agy --agent documentation` was rejected because it is not an available main agent. The first uncommitted fixture failed to create a worktree and was not a profile failure. |
| Inspector | The named `performance` child used `run_command` to execute the synthetic script. The child workspace contained the report marker. |
| Model routing | Child transcript metadata showed `gemini-4-carbon-medium` under a parent with the same model. The `Model` argument rejected an exact ID and listed `inherit`, `flash_lite`, `flash`, and `pro` as valid tiers. The repeat with a tier timed out without sufficient dispatch evidence. An explicit standalone Carbon High selection reached the model in the trace, though that turn timed out. A tier override and Orchestrator routing were not verified in this run. |
| Headless workflow | An unapproved `run_workflow` was auto-denied by the CLI. Its outer result still said success, so check the tool event and output. An approved workflow was not exercised. |
| Linux sandbox | The SME observed a missing user KiCad virtual environment, user Flatpak installation, and `/run/user` inside the sandbox. `kicad-cli version` returned the version along with read-only directory errors. The guidance distinguishes sandbox visibility from a missing host dependency. No live IPC or inventory probes were run. |

### Copilot CLI 1.0.117

The isolated authenticated Auto control replied, but this account/client combination refused explicit selection of GPT-6.2 Sol, GPT-6.2 Astra, Sonnet 5.5, and the other tested candidates, including models that had worked through Auto. Hence the planned matrix with distinct, available explicit models could not be completed. The following comparisons were confirmed under Auto only.

| Comparison | Observed result |
|---|---|
| Inherited Auto control | The named child read the fixture. Per-agent usage confirmed MAI Code 2 Flash. |
| Single preferred model | The requested child did not complete. Copilot displayed an Auto model, but the provider refused the request and there was no child model usage. This does not establish successful fallback. |
| Ordered model list | Both the ordered list and the unavailable-first control logged `models` as ignored. Each completed through Auto. This does not establish ordered model resolution. |
| Policy spelling with an unavailable model | `model-policy: required` refused the missing model before child execution. `modelPolicy: required` logged the field as ignored, then the provider refused the child request. The current single-model, hyphenated renderer is retained. This does not establish a working Astra lock when Astra is available. |
| Policy spelling with an override | The hyphenated profile displayed the authored model and separately labeled the requested override. The camel-case profile logged its policy as ignored and displayed the override as selected. Both received provider errors and had no child usage, so no effective lock was verified. |
| Per-call model override under Auto | The task trace included the requested GPT-6.2 Astra override and Copilot refused it as unavailable. Auto does not universally ignore the override or silently fall back. |
| Effort resolution under Auto | `reasoningEffort` was logged as ignored in profile frontmatter. A per-call `low` was visible in child configuration, but the provider refused that run. Effective effort precedence and unsupported-level behavior remain unverified. |

### Local acceptance

- The original 81-test matrix passed, and the cross-client review candidate passed all 88 tests and `bootstrap.py --list` on Python 3.11.17, 3.12.3, and 3.13.16.
- A fresh all-platform installation wrote 161 files. `--check` reported 286 current files or sections, refresh preview proposed no writes, and the audit listed 30 roles for each platform and 10 skills in each skill root.
- KiCad 10.0.8 executed both checks on a disposable copy of the bundled hierarchical example, with fresh reports, zero parity issues, and zero unconnected items. The strict gate correctly failed on ERC and DRC violations in that copy. IPC path comparison was exercised with fixtures, not a live editor.
- FreeCAD 1.1.4 Flatpak generated and inspected a disposable 1 × 2 × 3 mm box. The named final feature passed with one solid and 6 mm³ volume. A missing feature failed with exit 1.
- No PCB model arms, fabrication, live inventory, printing, or physical tests were run.
