# WF-99: Benchmark: the simulated human answers questions and the run resumes

## Consumer Summary
The simulated human of a benchmark trial (#91, FR-91-03, FR-91-04). Follow-ups: see Follow-ups.
- **`bench/simulated_human.py`** (stdlib, imports nothing from the harness):
  - `load_script(path) -> Script(intent, entries)`; an entry is `Entry(id, cls, keywords,
    answer)`. Raises `ScriptError("<file>: …")`: missing, not valid TOML, no intent, `entry N`
    without `id`/`class`/`answer`/non-empty `keywords`, not a table, `duplicate id`, `questions`
    not an array.
  - `async drive(env, script, *, persona, resume, ticket="BENCH-1") -> dict`: reads
    `h state show` and the raw store (`cat work/signals/signals.jsonl`) through `env.exec` in
    `/app`. Status `in_review` → completed. Otherwise every open `human_pause` of the ticket,
    oldest first, is answered with `h signal resolve` (`ac_approval` → `approve`; else the first
    script entry with the same class and every keyword in the question, case ignored; else
    `persona(question, intent)`), then `resume(message)` once. Returns `{completed, reason,
    rounds, scripted, persona, answers: [{pause, class, by, entry, answer}]}`; `by` is
    `approve`/`script`/`persona`; `rounds` counts resumes; `reason` is `null` when completed,
    else `stopped without a question`, `persona cap`, `round cap`, `persona empty`,
    `persona error: …`, `resolve failed: exit N`, `resume failed: exit N`.
  - Caps: `PERSONA_CAP = 3` persona answers, `MAX_ROUNDS = 10` resumes. A cap or failure ends
    without resuming; answers already written stay.
  - `open_pauses(records, ticket)`, `match(pause, script)`; `persona_command(question, intent)`:
    `claude -p --model claude-haiku-5-5 --tools "" --no-session-persistence --system-prompt
    <PERSONA_PROMPT with the intent> <question>`, run from `/tmp`.
- **`bench/harness_trial.py`** (model mode): `load_script(<task>/human.toml)` before anything
  (a `ScriptError` becomes a `StepError`); after the cycle, `drive` with the persona exec in
  `/tmp` (stdout stripped; non-zero exit raises) and `resume_command(message)` in `/app`:
  `claude -p --permission-mode acceptEdits --max-turns 250 --settings /app/.claude/settings.json
  --continue <message>`, env `ANTHROPIC_MODEL`. `harness.json` gains `human`. Re-exports
  `persona_command`, `PERSONA_MODEL`.
- **The export is now only the installer**: `_export` archives `INSTALLER_PATHS = ("install.py",
  "template", "ci")`. Before, the whole repository (with `bench/`: every task's hidden tests and
  intent) reached `/opt/harness-src` in the container.
- **`bench/tasks/<task>/human.toml`**: `intent` (only the persona sees it) and `[[questions]]`
  `{id, class, keywords, answer}`. Read on the host, never uploaded. Required for model mode;
  no-model mode does not read it. plain-feature has one entry (`routing`, `follow-up`).
- **Tests:** `tests/bench_human_support.py` (`LocalEnv` runs commands in a cached scratch
  install; `FakeAgent`, `FakePersona`, `pause`, `noise`, `set_status`, `store`, `resolutions`,
  `script`, `entry`).
- **Gotchas:**
  - Model mode still cannot run for real: no Claude CLI or auth in the image (FU-1, #101).
  - The persona's conversation is not saved, but the CLI's other user-level files are unchecked
    (FU-3).
  - A store format the parser cannot read looks like "stopped without a question" (FU-4).

## Context
- Ticket: #99. PRD `work/prd/91-benchmark-v0.md`: FR-91-03, FR-91-04; NFR-91-04 (the simulated
  human lives in the benchmark, the harness is never modified); NFR-91-06 (persona model
  `claude-haiku-5-5`). ADR-0007.
- Depends on WF-98 (merged, #119): `bench/harness_trial.py` `run(...)`, model mode runs
  `h cycle BENCH-1` and records `cycle_exit`. Consumer Summary read.
- Follow-ups from WF-98 on #99: FU-1 (Claude CLI and auth are not in the task image), FU-2
  (smoke's harness trial stops at the preflight). Proposed routing: see "Questions".
- How a question looks in a trial (checked on a scratch install of HEAD, see Evidence):
  `h review arbitrate` / `h signal emit --type human_pause` append a record
  `{"type": "human_pause", "ticket": "BENCH-1", "id": …, "detail": {"class", "question"}}` to
  `work/signals/signals.jsonl`; `h signal resolve --ref <id> --as <answer>` appends a
  `resolution` record `{"detail": {"ref", "resolution", "answered_at"}}`. A pause is answered
  once a later resolution has non-empty text (`core/rules/pause.py` `answers`).
  `h state show BENCH-1` prints the state JSON, or `null` before any state.
- How a run resumes: the harness's own resume is `claude --continue <message>` (`core/ports/
  sessions.py`, used by `h fleet` for a worker's answer). `h cycle` has no resume, so the
  simulated human resumes the trial's Claude Code session with `claude -p --continue` in `/app`,
  with the same permission mode, settings and model as the cycle. The persona runs from `/tmp`
  with `--no-session-persistence`, so `--continue` in `/app` never picks up its conversation and
  the agent never sees the hidden intent.
- Evidence: `work/handoffs/harness/evidence/WF-99/prototype-pause-resolve.md`.

## Acceptance criteria (approved 2026-12-11, pause d9eab3f74216; revision 3)
Seam names: `bench/simulated_human.py`:
- `load_script(path) -> Script(intent, entries)`. An entry is `{id, class, keywords, answer}`;
  `id` is a required string, unique in the file.
- `async drive(env, script, *, persona, resume, ticket="BENCH-1") -> dict`, where `persona` is an
  async `(question, intent) -> answer` and `resume` an async `(message) -> exit code`.

How `drive` works, so each AC can name its outcome:
- It reads the state with `h state show BENCH-1` in `/app`. Output that is not a JSON object
  (`null`, empty) means no state. It reads the store raw, `cat work/signals/signals.jsonl`, not
  `h signal tail`, which shows only the last 20 records. An unreadable line is skipped.
- A round:
  1. Status `in_review` ends the trial as completed.
  2. Otherwise it takes the ticket's open pauses: `human_pause` records of `BENCH-1` with no
     later non-blank resolution. Pauses of other tickets are ignored. None open ends the trial.
  3. It answers each open pause, oldest first, through `h signal resolve --ref <id> --as
     <answer>`.
  4. It resumes once, with one message naming every pause id answered and its answer.
- Who answers:
  - an `ac_approval` pause gets `approve`. This comes before the script.
  - otherwise the first script entry in file order whose `class` equals the pause class and
    whose every keyword is in the question (case-insensitive);
  - otherwise the persona. Before calling it, the cap: with 3 persona answers given, the trial
    ends. A cap or a failure in the middle of a round ends the trial without resuming; the
    answers already written in that round stay recorded.
- Counts:
  - `scripted` counts script answers and `persona` counts persona answers; an approval counts in
    neither and never toward the cap.
  - `rounds` counts resumes; each answer is one row in `answers`.
  - `MAX_ROUNDS = 10`: once 10 resumes are done, a further question ends the trial.
- Result:
  - `{completed, reason, rounds, scripted, persona, answers}`.
  - `answers` holds rows `{pause, class, by, entry, answer}`. `by` is `approve` (entry `null`),
    `script` (entry = the entry `id`) or `persona` (entry `null`).
  - `reason` is `null` when completed.
- No message passed to `resume` ever contains the script's `intent`.

Tests drive `drive` against a real scratch install of the harness at HEAD (`h` really runs, the
store is real). Faked, as external boundaries: the agent (`resume`; between rounds it appends
pauses with `h signal emit` or writes the state file) and the persona model. One deliberate
exception: AC-07's "resolve fails" row makes the local env answer `h signal resolve` with exit 1,
because the real command cannot fail for a valid open pause. G1 is N/A (`[runtime]` not
configured), so there are no proof routes.

### AC-01: The AC approval is approved and the run resumes
Given a run ended at an open `ac_approval` pause, and a fake agent that sets the state to
`in_review` when resumed
When the simulated human handles it
Then the store holds one `resolution` of that pause with text `approve`; `resume` was called
once with a message holding the pause id and `approve`; the row is
`{by: "approve", entry: null}`, `scripted == persona == 0`, `rounds == 1`, `completed: true`.
Examples:
| case | pause |
| plain | `ac_approval` matching no script entry |
| also scripted | `ac_approval` that matches a script entry's class and keywords: still `approve` |
Seam: `drive`.

### AC-02: A scripted question gets its scripted answer
Given an open pause and a script
| case | script | answered by |
| single match | entry `e1` matches | `script`, entry `e1`, its answer |
| two match | `e1` and `e2` match | `script`, entry `e1` (first in file order) |
| class differs | `e1` has the keywords, another class | `persona` |
| keyword missing | `e1`'s class, one keyword absent | `persona` |
| case differs | keywords in another case | `script`, entry `e1` |
When the simulated human handles it
Then the store holds one resolution with the expected answer and the row and counts say who
answered (`scripted == 1` and no persona call for script rows; `persona == 1` for persona rows).
Seam: `drive`, `load_script`.

### AC-03: An unscripted question goes to the persona, and its intent stays hidden
Given an open pause that matches no script entry
When the simulated human handles it
Then the persona was called once with `(question == the pause's detail.question, intent ==
script.intent)`; one resolution carries its answer byte for byte; the row says
`by: "persona"`; `persona == 1`; and no message passed to `resume` contains the intent.
Examples:
| answer | also |
| `blue` | — |
| `a "b" $(touch x) \`y\`` + newline + `z` | stored verbatim; no file `x` appears in the repo |
Seam: `drive`.

### AC-04: The persona cap ends the trial
Given a fake agent that, after each resume, appends one new unscripted pause
When the fourth unscripted question is open
Then the persona was called 3 times; `resume` was called 3 times; the fourth pause has no
resolution; `persona == 3`, `completed: false`, `reason: "persona cap"`.
Examples:
| case | the question after 3 persona answers | outcome |
| unscripted | matches no entry | cap, as above |
| scripted | matches entry `e1`, and the one after it is unscripted | the 4th pause is resolved with `e1`'s answer; `resume` called 4 times; the 5th pause has no resolution; `persona == 3`, `scripted == 1`, `rounds == 4`, `reason: "persona cap"` |
Seam: `drive`.

### AC-05: A run that stopped without a question is not resumed
Given no open pause, and a status of
| no state (`null`) | `in_progress` | `aborted` |
When the simulated human checks it
Then `resume` was not called, no resolution was written, `completed: false`, `reason:
"stopped without a question"`, `rounds == 0`. One more row: status `in_progress` and an open
pause of `BENCH-2` only: the same outcome (other tickets' pauses are ignored).
Seam: `drive`.

### AC-06: A run in `in_review` is completed
Given status `in_review`, and
| no pause | an open `merge` pause |
When the simulated human checks it
Then `completed: true`, `reason: null`, `rounds == 0`, no resolution was written and `resume`
was not called.
Seam: `drive`.

### AC-07: A failed answer or resume ends the trial
Given an open unscripted pause (or a scripted one, for the last two rows), and
| case | what fails | reason |
| persona empty | the persona returns blank text | `persona empty` |
| persona error | the persona raises `RuntimeError("boom")` | starts `persona error: ` and holds `boom` |
| resolve fails | `h signal resolve` exits 1 | `resolve failed: exit 1` |
| resume fails | `resume` returns 2 | `resume failed: exit 2` |
When the simulated human handles it
Then `completed: false` with that reason. In the first three rows `resume` was not called; in
the two persona rows the pause has no resolution and `persona == 0`.
Seam: `drive`.

### AC-08: A run that keeps asking ends at the round cap
Given a fake agent that, after each resume, appends one new scripted pause
When the simulated human has resumed the run 10 times
Then the eleventh pause is not answered; `completed: false`, `reason: "round cap"`,
`rounds == 10`, `len(answers) == 10`, `resume` called 10 times.
Examples (same seam, no cap reached):
| case | store | Then |
| two open | pauses p1 then p2 of BENCH-1 open | resolutions of p1 then p2, in store order; `resume` called once, its message holds both ids |
| old pause | 21 records of BENCH-2 written after the open BENCH-1 pause | it is resolved and the run resumed |
Seam: `drive` (`MAX_ROUNDS`).

### AC-09: A task's question script is checked before a model trial starts
Given a model-mode trial whose task's `human.toml`
| defect | the error holds |
| missing | `human.toml` and `missing` |
| not valid TOML | `human.toml` and `TOML` |
| no `intent` (or blank) | `human.toml` and `intent` |
| an entry without `id`, `class`, `answer` or `keywords`, or with an empty `keywords` list | `human.toml`, `entry 1` and the field |
| two entries with one `id` | `human.toml` and `duplicate id` |
When the trial runs
Then it fails with that error and `env.calls == []` (nothing uploaded, no container command).
A no-model trial of a task with no `human.toml` runs as before (the script is not read).
Seam: `harness_trial.run` (recording env), `load_script`.

### AC-10: Model mode runs the human after the cycle, with hooks on and the intent hidden
Given a model-mode trial whose recording env answers `h state show` with
`{"status": "in_progress"}` and the store read with one open unscripted BENCH-1 pause whose
question is `q "x" $(touch y)` + newline + `z`, then `in_review` after the resume
When the cycle ends
Then:
- `drive` runs, and `harness.json` gets `human` equal to its result;
- `shlex.split(resume_command(msg))` ends with `["--continue", msg]` for
  `msg = 'a "b" $(touch x) \`y\`\nz'`, and the command runs in `/app` with
  `--permission-mode acceptEdits`, `--settings /app/.claude/settings.json` and
  `ANTHROPIC_MODEL=<model>`;
- the persona exec (`persona_command(question, intent) -> str`) runs in `/tmp`. Its argv (by
  `shlex.split`) holds `--model claude-haiku-5-5`, `--tools ""`, `--no-session-persistence`,
  `--system-prompt <text holding the intent>`, and the question as one argument, byte for
  byte;
- no upload holds `human.toml`'s bytes, and no exec in `/app` contains the intent;
- no command carries `bypassPermissions`.

Seam: `harness_trial.run` (recording env), `harness_trial.resume_command`,
`harness_trial.persona_command`.

## allowed_paths (approved)
| Glob | Reason |
|---|---|
| `bench/simulated_human.py` | the new module (AC-01..08) |
| `bench/harness_trial.py` | model mode runs `drive`; the script check; the resume and persona commands (AC-09, AC-10) |
| `bench/tasks/plain-feature/human.toml` | the plain-feature task's intent and question script (FR-91-07) |
| `tests/test_bench_human_ac*.py` | one test file per AC |
| `tests/bench_human_support.py` | `LocalEnv` (runs commands in a scratch install), fake agent and persona |
| `tests/test_bench_harness_ac02.py` | sweep hit: it takes the cycle as the last exec; it now finds it by command. Its RecordingEnv answers empty stdout, which `drive` reads as no state and no pause, so the rest stays green |
| `tools/module_view.py`, `docs/architecture-implementation.md` | the bench/ row names the new module; the view is regenerated (`--check` is in the full gate) |

## Scope sweep
- New identifiers (`simulated_human`, `drive`, `load_script`, `human.toml`, `resume_command`,
  `persona_command`, `MAX_ROUNDS`): no hit in `tests/` or `tools/` except the module view's
  bench/ row.
- Contract change: `harness_trial.run` model mode execs after the cycle. Consumers:
  `tests/test_bench_harness_ac02.py:17` (`env.execs()[-1]` is the cycle) → hit, in scope;
  `bench/harbor_agents/harness.py` (only calls `run`): no change; `bench/smoke.py` runs no-model
  only: no change; `tests/fake_harbor.py`: no model mode: no hit.
- `harness.json` gains a `human` key: `bench/smoke.py` `_harness_failure` reads named keys only:
  no hit.
- `.harness/checklists/scope-sweep.md`: no items.

## Questions for the approval
- FU-1 (Claude CLI and auth in the image): out of scope here; route as a comment on #101, which
  owns the auth mode and is the first command that runs model trials.
- FU-2 (smoke's depth): keep smoke at no-model; a model cycle is #101's quick level. Comment on
  #101.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-98 `harness_trial.run` | Internal code | ticket | yes (d9a2d20 on main) | proceed |
| `tomllib` | stdlib (3.11+) | plan | yes | proceed |
| Claude CLI + auth in the image | Infra | WF-98 FU-1 | no | proceed + note (route to #101; the tests fake the agent) |

## Impact Analysis
- New module `bench/simulated_human.py` (stdlib: `tomllib`, `json`, `shlex`). It talks to the
  container only through `env.exec` (Harbor's interface, as `harness_trial` does) and to the
  agent and the persona only through the two callables it is handed. It imports nothing from
  the harness: the harness under test is at another ref (NFR-91-04), so the store format is read
  by its own small parser (`human_pause` / `resolution` records, the format at v1.0 and HEAD).
- `bench/harness_trial.py`: model mode gains the script check at the start (before any upload)
  and `drive` after the cycle; `resume_command`, `persona_command`; `harness.json` gains `human`.
  No-model mode is unchanged (smoke runs only it).
- Riskiest points:
  - shell quoting of untrusted text in three sinks: the answer in `h signal resolve --as`, the
    resume message, the persona's question and intent. All go through `shlex.quote`.
  - the hidden intent leaking to the agent: the persona runs in `/tmp` with no saved session;
    `human.toml` is never uploaded.
  - a loop that never ends: the round cap (10 resumes) and the persona cap (3).
- Blast radius: the benchmark only. Nothing in `template/` changes; the module view's bench/ row
  names the new module.
- Dependency re-check: none new (`tomllib` is stdlib on 3.11+, the harness's floor).

## Plan
P-0 (support, before RED): `tests/bench_human_support.py`:
- `LocalEnv(repo, fail=())`: Harbor's `exec` run with `bash -c` in the scratch repo (cwd `/app`
  → repo, `/tmp` → a temp dir); a command holding a `fail` substring answers exit 1 (AC-07's
  injection).
- `FakeAgent(repo, steps)`: the `resume` callable. It records each message and runs the next
  step: emit a pause (`h signal emit --type human_pause`), or write the state.
- `FakePersona(answers | raise)`: records `(question, intent)`.
- `pause(repo, cls, question, ticket="BENCH-1")`, `set_status(repo, status)`, `store(repo)` (raw
  records), `resolutions(repo)`, `script(**)` (writes a human.toml, returns `load_script` of it),
  `drive(case, …)` (`asyncio.run`).
- `scratch_install` is reused from `bench_harness_support`.

- [ ] AC-01..08: `bench/simulated_human.py`
  - `Entry`, `Script`, `ScriptError`, `load_script(path)`; `MAX_ROUNDS = 10`,
    `PERSONA_CAP = 3`, `TICKET`, `H`, `STORE = "work/signals/signals.jsonl"`;
  - `_records(env)` (raw `cat`, a missing store or bad line → none);
  - `_status(env)` (`h state show`; not a JSON object → None);
  - `open_pauses(records, ticket)` (oldest first, a later non-blank resolution closes one);
  - `match(pause, script)` (approve > first script entry > None);
  - `async drive(...)`: the loop as the AC semantics block states. Reasons:
    `persona cap`, `round cap`, `stopped without a question`, `persona empty`,
    `persona error: <exc>`, `resolve failed: exit N`, `resume failed: exit N`.
  - The resume message: `The human answered your questions (recorded with h signal resolve; do
    not record them again):` plus one line per answer `- <pause id>: <answer>`, then `Continue
    /ticket-run BENCH-1 from where it stopped.`
  Tests: `tests/test_bench_human_ac01.py` … `ac08.py`, one file per AC.
- [ ] AC-09: `harness_trial.run` model mode calls `load_script(task_dir / "human.toml")` right
  after the mode/model checks; a `ScriptError` becomes `StepError("human.toml: …")`.
  `bench/tasks/plain-feature/human.toml`: canary header, intent (from the instruction and the
  hidden tests' expectations), one entry (`routing`, keywords `["follow-up"]`, answer `A: confirm
  as routed`). Test `tests/test_bench_human_ac09.py` (RecordingEnv, `run_steps`, a temp task dir).
- [ ] AC-10: `harness_trial.resume_command(message) -> str`, `persona_command(question,
  intent) -> str`, `PERSONA_MODEL = "claude-haiku-5-5"`; model mode, after the cycle,
  `drive(env, script, persona=…, resume=…)` with execs in `/tmp` (persona: stdout stripped;
  non-zero exit raises) and `/app` (resume, env `ANTHROPIC_MODEL`); `record["human"]`.
  `tests/test_bench_harness_ac02.py`: find the cycle exec by command, not `[-1]`. Test
  `tests/test_bench_human_ac10.py`.
- Architecture review (APPROVE, two minors, both adopted): `persona_command` and
  `PERSONA_MODEL` live in `bench/simulated_human.py` (the simulated human's policy) and
  `harness_trial` re-exports them; `resume_command` adds `--max-turns 250`, the cycle's default.
  Its uncertain items become follow-ups at close: store-format drift reported as "stopped
  without a question"; the CLI's user-level files and the intent (when the CLI is in the image,
  #101); an `expected` field for FR-91-09 (#100); smoke's leak check for `human.toml`.
- [ ] Map: `tools/module_view.py` bench/ row names `simulated_human.py`; regenerate
  `docs/architecture-implementation.md`.

## Progress
- Branch `feat/99-bench-simulated-human` from 3b82840. Approved (pause d9eab3f74216), armed.
- Plan: architecture-reviewer APPROVE (two minors adopted). RED: 33 tests, all assertion
  failures; tdd-reviewer RED READY (three non-blocking tightenings applied).
- GREEN: AC-01 f0a2643 (the module), AC-02..08 test commits 26042a4..8dcc563, AC-09 9f5bd15
  (script check, human.toml), AC-10 (wiring, export restricted), map commit.
- **AC-10 attempt 1 was red for a real defect.** `harness_trial._export` archived the whole
  repository to `/opt/harness-src` in the container, so `bench/` went with it: this task's
  hidden intent (`human.toml`) and, since WF-98, every task's hidden tests. The AC-10 test passed
  before AC-09 only because `human.toml` was not committed yet. Fix: export only
  `INSTALLER_PATHS = ("install.py", "template", "ci")`, what `install.py` reads at v1.0 and HEAD.
  Attempt 2 green.
- G0 ok (`BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1`); G0-scope ok; G0b GREEN (154 tests, 0 skips,
  real Harbor trials, so the restricted export installs; selftest 471). G1: N/A (not configured).

## Current state
PR #121 open, `in_review`. Cross-family review at 82555a2: F-01 rejected with evidence, F-02 and
F-03 fixed in 2eee062 (final head). CI on 2eee062 green. Merge pause: ac1d8785c401.

## Next steps
- After the human merges: `h review finalize WF-99`, resolve the merge pause, apply the memory
  queue, chore PR.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | WF-98 FU-1 (comment on #99): Claude CLI and auth not in the task image | comment_on #101 | #101 |
| FU-2 | WF-98 FU-2 (comment on #99): smoke stops at the preflight | comment_on #101 | #101 |
| FU-3 | plan architecture review (uncertain): the CLI's user-level files in the container could carry the intent to the resumed agent | bundle_into FU-1 | #101 |
| FU-4 | plan architecture review (uncertain): a store the parser cannot read reads as "stopped without a question" | comment_on #100 | #100 |
| FU-5 | plan architecture review (uncertain): FR-91-09's "each expected question was asked" needs an `expected` mark in `human.toml` | comment_on #100 | #100 |
| FU-6 | plan architecture review (uncertain) + the GREEN leak: smoke's leak check covers `tests/` names only, not `human.toml` or the export | comment_on #104 | #104 |
| FU-7 | AC-09: every new task needs a `human.toml` for model mode | comment_on #105 | #105 |

## Agent Outputs

### 2026-12-11T16:37:16+00:00 — tdd-reviewer <!-- agent-json:218b1e9f09 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The test has to say what the store looks like after the resume. Otherwise the next loop iteration decides the outcome: an answered pause plus no state gives 'stopped without a question' (AC-05). The Then step gives no completed/reason/rounds.",
        "Precedence is not stated: if an ac_approval pause also matches a script entry's class and keywords, is it answered 'approve' or with the script's answer?",
        "Whether an approval counts in `scripted` or `persona`, and whether it counts toward the persona cap, is not stated. The answers row's `entry` value for by=approve is not stated either."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: one `resolution` record with ref=<pause id> and resolution 'approve', read back with `h signal tail` (JSON lines) on the scratch repo; the fake resume is called exactly once, and its message contains the pause id and 'approve'; the answers row is {by: 'approve', entry: null}; scripted == 0 and persona == 0. Fixture: the fake resume writes state in_review, so the result is completed: true, rounds: 1. Add a row: an ac_approval pause that also matches a script entry is still answered 'approve'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "'the entry id' is asserted in the answers row, but the Script schema (load_script, AC-09) has no `id` key. Is it a TOML key, the array index, or something else? The test cannot assert a value that is not defined.",
        "The Given packs in two cases (a single match, and first-match-wins across two matching entries). They should be separate Examples rows.",
        "No negative row: same keywords but a different class, or one keyword missing, must not match (it goes to the persona)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Define the entry id: either a required `id` string key, validated in AC-09, or `entry` = the zero-based index in file order. Examples: | single match | entry e1 | ; | two entries match | the first in file order | ; | class differs | persona called | ; | one keyword missing | persona called |. Then: one resolution with resolution == entry.answer, the row has by 'script' and entry <id>, scripted == 1, persona call count == 0.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "There is no outside check that the hidden intent stays away from the agent: the resume message (AC-01 seam) must never contain the intent text. This is the benchmark-validity claim from the Context section (persona in /tmp, --no-session-persistence), and no AC tests it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add to the Then step: the fake persona was called once with (question == the pause's detail.question, intent == script.intent); one resolution carries the persona's answer; row by 'persona'; persona == 1; and no message passed to the fake resume contains the intent string.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The Then step should give exact counts, so a test can tell 'not called' from 'called and its answer dropped'.",
        "Edge case not stated: once 3 persona answers have been given, a scripted question (or an approval) is still answered. Otherwise the cap check placed before the script match is a plausible wrong implementation that no test would catch."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: persona call count == 3, resume call count == 3, the 4th pause has no resolution record, completed false, reason 'persona cap', persona == 3. Add a row: after 3 persona answers, a scripted question is answered by: script and the run is resumed.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Make the three statuses an explicit Examples table (no state: `h state show` prints null; in_progress; aborted). Each row asserts resume call count == 0 and no new resolution record."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples: | no state | in_progress | aborted |; Then completed false, reason 'stopped without a question', resume calls 0, the count of resolution records unchanged.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "No reason value is given for the completed case. Is reason null or a string? The test needs a value to assert."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples: | in_review, no pause | in_review, open merge pause |; Then completed true, reason null (or a named string), rounds 0, no new resolution record, resume calls 0.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "'a reason naming the failure' is not a concrete value. Give the exact reason string for each row.",
        "The 'resolve fails' row has no named way to make it fail. The real `h signal resolve` (core/records/signals.py:161-176) exits non-zero only for an unknown ref, a blank answer to a human_pause, or a store it cannot write. The first two are not reachable for a valid open pause with a non-blank answer, and chmod does not stop root. The test needs a named fault-injection point, for example LocalEnv answering non-zero for commands that contain 'signal resolve'. That fakes one harness call, so state it as a deliberate exception to 'h commands really run'.",
        "Missing row: `resume` returns a non-zero exit code or raises. Its behaviour is not specified (does the trial end? with what reason?).",
        "The Then step should also say the pause stays unanswered (persona rows) and that the persona counter is not incremented for a blank answer."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "| persona empty | reason 'persona empty' | ; | persona error | reason starts with 'persona error:' | ; | resolve fails | reason starts with 'resolve failed: exit ' | ; | resume fails | reason starts with 'resume failed: exit ' |. All rows: completed false; resume calls 0 (rows 1-3); no resolution record for the pause (rows 1-2).",
      "testable": false
    },
    {
      "ac": "AC-08",
      "issues": [
        "The end point is ambiguous. Does the trial end right after the 10th answer (without the 10th resume), or after the 10th resume when an 11th question appears? The resume count (9 or 10) and whether an 11th pause exists unanswered depend on this.",
        "The relation between `rounds` and answers is not defined. Does a round count resumes or answers? Do approvals count? Can several open pauses in one round each count?"
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Given a fake resume that emits a new scripted pause each time; Then after the 10th answer and the 10th resume, the 11th open pause is not answered; completed false, reason 'round cap', rounds == 10, len(answers) == 10, resume calls == 10.",
      "testable": false
    },
    {
      "ac": "AC-09",
      "issues": [
        "'the problem' is not concrete. Give the substring for each Examples row (e.g. 'missing', 'not valid TOML', 'intent', 'entry 2: class').",
        "No-model mode is not stated. Is human.toml checked there too, or ignored? Give one row.",
        "If the entry id becomes a required key (AC-02), add a row for a missing or duplicate id."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples table with one row per defect and its expected substring; Then the error contains 'human.toml' and the substring, and env.calls == [] (RecordingEnv). Add a row: no-model mode with no human.toml -> <stated outcome>.",
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [
        "The resume message carries a persona or script answer, and the persona command carries the agent's question. Both are untrusted text placed in a shell string passed to env.exec. No row checks quoting: an answer with quotes, $(...), backticks or newlines must reach claude as one argument.",
        "'run outside /app' should be a concrete cwd ('/tmp') so it can be asserted. The way the question reaches the persona (argument or stdin) is not stated.",
        "The intent must not reach anything the agent can read. Assert that no upload contains human.toml or the intent text, and that no exec with cwd /app contains the intent."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add Then steps: shlex.split(resume_command(msg)) ends with exactly [..., '--continue', msg] for msg = 'a \"b\" $(touch x) `y`\\nz'; the persona exec has cwd '/tmp', includes '--model', 'claude-haiku-5-5', '--tools', '', '--no-session-persistence', and its system prompt contains the intent; no upload holds the bytes of human.toml; no exec in /app contains the intent; harness.json['human'] equals drive's return value.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Several open pauses at once (the agent asked two questions before stopping) are not specified. core/rules/pause.py:96 open_pause returns only the newest. Answer all of them (in which order), or only the newest? Then resume once or once per pause? Also not specified: a pause of another ticket in the store is ignored.",
      "suggested_name": "test_two_open_pauses_are_answered_oldest_first_and_the_run_resumes_once",
      "target": "bench/simulated_human.py::drive"
    },
    {
      "blocking": false,
      "missing": "How drive reads the store is not stated. `h signal tail` defaults to -n 20 (template/.harness/bin/commands/run/signalcmd.py:41) and would miss an older open pause in a long run; a raw read of work/signals/signals.jsonl does not. Name the read and give a row with more than 20 records before the open pause.",
      "suggested_name": "test_an_open_pause_older_than_twenty_records_is_found",
      "target": "bench/simulated_human.py::drive"
    },
    {
      "blocking": false,
      "missing": "The sweep hit covers line 17 (execs()[-1]). Both model-mode tests in this file now also run drive against RecordingEnv, which answers exit 0 with empty stdout (tests/bench_harness_support.py:75-76) for `h state show` and the store read. drive must treat '' safely, or these tests need a scripted 'null' answer, or they turn red for a reason unrelated to WF-98.",
      "suggested_name": "test_model_mode_runs_the_cycle_with_the_model_and_accept_edits (updated)",
      "target": "tests/test_bench_harness_ac02.py:14-34,54-60"
    }
  ],
  "infrastructure": [
    {
      "notes": "scratch_install exists at tests/bench_harness_support.py:125. LocalEnv itself does not exist yet; it is planned in tests/bench_human_support.py (in allowed_paths). It also needs the fault injection for 'resolve fails' (AC-07).",
      "requirement": "LocalEnv: Harbor's env interface that runs exec in a scratch install, mapping cwd /app to the repo",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_human_support.py. Fakes are used only at the agent and model boundary, as the Context section states.",
      "requirement": "Fake resume that records messages and can emit pauses or write state between rounds (AC-01, 04, 08); fake persona that records (question, intent) and can return blank or raise (AC-03, 07)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in allowed_paths. Required by AC-09 once model mode checks it. The WF-98 tests use plain-feature through run_steps and make_suite.",
      "requirement": "bench/tasks/plain-feature/human.toml",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no items, so no id result is owed. The contract sweep found the one consumer, tests/test_bench_harness_ac02.py:17. tests/test_bench_harness_ac08.py:82 uses fake_harbor (no real run): no hit, correctly.",
      "requirement": "Scope sweep coverage",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-99/prototype-pause-resolve.md opens and matches pause.py and signals.py.",
      "requirement": "Evidence citation",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T16:39:14+00:00 — tdd-reviewer <!-- agent-json:e051152ac1 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The 'scripted' Examples row gives only a partial outcome ('answered by: script, the run is resumed'). The final counts for that row are not stated (persona == 3, scripted == 1, rounds == 4, and what ends it: the next unscripted pause gives reason 'persona cap')."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Scripted row Then: the 4th pause is resolved with e1's answer; resume called 4 times; the 5th (unscripted) pause has no resolution; persona == 3, scripted == 1, rounds == 4, reason 'persona cap'.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "The 'Also' sentence adds two behaviours (two open pauses answered oldest first with one resume; a pause older than 20 records is found) with no Given/Then values. They are assertable, but they should be Examples rows with concrete Then steps: the order of the resolution records in the store, resume called once with a message naming both ids, 21 or more records written after the pause."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples: | two open | pauses p1 then p2 open | resolutions for p1 then p2 in store order; resume called once; the message holds both ids | ; | old pause | 21 records of another ticket written after the open pause | it is resolved |.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "The entry row names 'empty keywords' but not a missing `keywords` key. Is it required (an error naming `keywords`) or defaulted? The test needs one outcome."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Row: an entry without `keywords`, or with an empty list → error holds `human.toml`, `entry 1` and `keywords`.",
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [
        "The Given ('a model-mode trial') produces no question. Under the plan's own setup (allowed_paths note: RecordingEnv answers empty stdout, which drive reads as no state and no pause), drive ends with 'stopped without a question', so no resume exec and no persona exec happen. That makes 'the command runs in /app with --permission-mode/--settings/ANTHROPIC_MODEL', 'the persona exec runs in /tmp', 'no exec in /app contains the intent' and 'no command carries bypassPermissions' vacuous for those execs. The Given must script the recording env (tests/bench_harness_support.py:62-76, substring script) so that `h state show` returns an in_progress state and the store read returns an open unscripted pause whose question holds quotes, $(…) and a newline.",
        "'a system prompt holding the intent' names no flag. Is it `--system-prompt` or `--append-system-prompt`? The test cannot find the argument without it.",
        "The signature of `persona_command` is not stated (resume_command(msg) is). The seam must be stated before RED."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Given a model-mode trial whose recording env answers `state show` with {\"status\":\"in_progress\"} and the store read with one open unscripted BENCH-1 pause whose question is 'q \"x\" $(touch y)\\nz'. Then: one exec with cwd /tmp whose shlex.split holds `--system-prompt <text containing intent>` and the question as one argument; one exec with cwd /app ending ['--continue', msg] with env ANTHROPIC_MODEL=<model>; and so on. State `persona_command(question, intent) -> str`.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Third shell sink, not covered. AC-10 now checks quoting for the resume and persona commands, but drive also puts the answer (persona output, which is untrusted model text) into the `h signal resolve ... --as <answer>` shell string through env.exec. No AC row passes a hostile answer. Add an AC-03 (or AC-07) row: the persona returns 'a \"b\" $(touch x) `y`\\nz'; the stored resolution text equals it byte for byte (raw store read, the real LocalEnv) and no file x exists in the scratch repo.",
      "suggested_name": "test_a_persona_answer_with_shell_metacharacters_is_stored_verbatim",
      "target": "bench/simulated_human.py::drive (h signal resolve --ref <id> --as <answer>)"
    },
    {
      "blocking": false,
      "missing": "The semantics say pauses of other tickets are ignored (step 2), but no AC row tests it. Add a row: an open human_pause of BENCH-2 only → reason 'stopped without a question', no resolution, resume not called.",
      "suggested_name": "test_a_pause_of_another_ticket_is_ignored",
      "target": "bench/simulated_human.py::drive"
    },
    {
      "blocking": false,
      "missing": "Not specified: the persona cap hits in a round that already answered an earlier pause (two open pauses, the second needs a 4th persona answer). Does the trial end without resuming the answer it already wrote? State it, or keep the multi-pause row clear of the cap.",
      "suggested_name": "test_persona_cap_mid_round_does_not_resume",
      "target": "bench/simulated_human.py::drive"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned and in allowed_paths. scratch_install exists at tests/bench_harness_support.py:125.",
      "requirement": "LocalEnv in tests/bench_human_support.py: runs exec in a scratch install (cwd /app mapped to the repo), with fault injection for 'signal resolve' (AC-07)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_human_support.py.",
      "requirement": "Fake resume (records messages; emits pauses or writes state) and fake persona (records calls; blank, raise, hostile text)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "The substring script at tests/bench_harness_support.py:62-76 is enough. AC-10 must use it (see the AC-10 issue).",
      "requirement": "RecordingEnv scripted answers for `state show` and the store read, for AC-10",
      "status": "EXISTS"
    },
    {
      "notes": "In allowed_paths. Model-mode tests in tests/test_bench_harness_ac02.py:15,57 use plain-feature, so it must exist and be valid before those tests run.",
      "requirement": "bench/tasks/plain-feature/human.toml",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Resolved: AC-01 precedence, counts and end state; AC-02 entry id and negative rows; AC-03 intent check; AC-04 exact counts and the scripted-after-cap row; AC-05 and AC-06 tables and reason null; AC-07 exact reasons, fault injection and resume-fail row; AC-08 end point and rounds = resumes; AC-09 substrings, id rows and no-model row; AC-10 quoting for resume and persona, /tmp, upload and intent checks; multi-pause and raw store read (semantics block); the RecordingEnv empty-stdout note (allowed_paths). Still open: AC-10's Given (see above).",
      "requirement": "Earlier findings resolved",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no items; the contract consumer tests/test_bench_harness_ac02.py:17 is in scope.",
      "requirement": "Scope sweep",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T16:42:55+00:00 — architecture-reviewer <!-- agent-json:ab18734b3e -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005 three layers): not reached. ADR-0005 and ADR-0006 cover `template/.harness/bin/` (docs/adr/0006-code-tree-mirrors-the-layers.md:6). `bench/` is outside the installed template (docs/architecture-implementation.md:20; ADR-0007). The plan changes nothing in `template/` (handoff:247).",
    "R-02 (nothing from private/): the plan adds no file under private/ and names nothing it describes. `human.toml` gets the suite's canary header and an intent derived from the task's own instruction and hidden tests.",
    "R-03 (guard never weaker silently): no Tier B, scope rule or hook changes. AC-10 asserts that no command carries `bypassPermissions` and that the resume keeps `acceptEdits` and `--settings /app/.claude/settings.json`, which matches ADR-0007's 'with the guard on'.",
    "NFR-91-04 / ADR-0007 ('the harness under test is never modified'): holds. `simulated_human.py` imports nothing from the harness and reads the store through `env.exec` with its own parser. Pauses are answered through the harness's own `h signal resolve` (FR-91-03: 'recorded the way a human's is'). The persona cap is 3 (PERSONA_CAP), matching ADR-0007's 'at most 3 per trial' and FR-91-04.",
    "Scope: every file the plan touches is inside the given allowed_paths (bench/simulated_human.py, bench/harness_trial.py, bench/tasks/plain-feature/human.toml, tests/test_bench_human_ac*.py, tests/bench_human_support.py, tests/test_bench_harness_ac02.py, tools/module_view.py, docs/architecture-implementation.md).",
    "Dependency direction inside bench/: harbor_agents/harness.py -> harness_trial -> simulated_human. `simulated_human` defines its own TICKET, H and STORE and does not import `harness_trial`, so there is no cycle. `harbor` is still imported only by `harbor_agents/`, as the module view's bench/ row states (docs/architecture-implementation.md:20)."
  ],
  "findings": [
    {
      "dimension": "single-responsibility",
      "evidence": "The plan puts `persona_command(question, intent)` and `PERSONA_MODEL = \"claude-haiku-5-5\"` in `bench/harness_trial.py`, next to `resume_command`. `resume_command` belongs there: it sits alongside `cycle_command` (bench/harness_trial.py:106) and resumes the session under test. The persona is different. Its model (NFR-91-06), its system prompt holding the hidden intent, and its isolation flags (`--tools \"\"`, `--no-session-persistence`, cwd /tmp) make up the simulated human's policy (FR-91-03, NFR-91-04). With this plan, the module that runs the trial steps also owns how the hidden intent is shown to a model, while `bench/simulated_human.py` owns every other part of the simulated human.",
      "location": "work/handoffs/harness/WF-99-bench-simulated-human.md:283",
      "remediation": "Move the persona's prompt and argv (PERSONA_MODEL, the system-prompt text, the flags) into `bench/simulated_human.py` as a pure function. `harness_trial` then only wires it to `env.exec` with cwd /tmp, as it already does for the store reads. The AC-10 seam can stay as an import or re-export in `harness_trial`. Optional: AC-10 passes either way.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Each resume runs `claude -p --continue` directly, with the cycle's permission mode, settings and model. It does not carry the cycle's turn cap. `h cycle` applies `--max-turns` (default 250) and `--timeout` (template/.harness/bin/commands/many/cycle.py:55-56), and FR-91-15 says a trial stops at the cycle's time and turn caps. With up to MAX_ROUNDS = 10 resumes, the turn limit of a trial is bounded only by Harbor's agent timeout (bench/tasks/plain-feature/task.toml:13). The resume path also has no cap of its own.",
      "location": "work/handoffs/harness/WF-99-bench-simulated-human.md:21",
      "remediation": "Give the resume command the same turn cap the cycle uses, taken from the same source (MAX_TURNS or the cycle's default). Alternatively, state in the plan that per-resume caps belong to the caps ticket (#92) and record that as a follow-up, so FR-91-15 does not lose its owner.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Store-format drift (handoff:233-237). `drive` parses `human_pause` and `resolution` records with its own copy of the open-pause rule in core/rules/pause.py, which NFR-91-04 justifies. If a harness ref under test changes the record shape, `drive` would find no open pause and report 'stopped without a question'. A benchmark artifact would then look like a harness outcome and could bias an A/B verdict silently. Consider a distinct reason when the store holds `human_pause`-like records the parser cannot read. This is a correctness concern for the benchmark, not a broken invariant.",
    "Intent isolation inside the container (handoff:24-26). The persona runs in the same container as the agent, from /tmp with `--no-session-persistence`. I could not confirm from the repository that the Claude CLI then writes nothing under ~/.claude (prompt history, todos, shell snapshots) that the resumed agent session could read. AC-10 checks uploads and /app execs, not the CLI's user-level files. Check this when the CLI is in the image (FU-1, routed to #101).",
    "FR-91-09 asks for 'whether each expected question was asked'. The script schema `{id, class, keywords, answer}` (handoff:31-32) has no field marking an entry as expected. That FR is not claimed by WF-99, but the schema fixed here may need an extension later. Confirm which ticket owns it.",
    "The task's `human.toml` sits at the task root. Harbor builds the image from `environment/`, so it should never reach the container. However, smoke's leak check (`bench/smoke.py:79-85` `hidden_paths`) only covers names under `tests/` and would not catch `human.toml` if it leaked. `bench/smoke.py` is outside allowed_paths, so this is only a note for a follow-up.",
    "The 'module dependency map' handed in is the prose bench/ row of docs/architecture-implementation.md:20. It has no import-direction rules for bench/, and no gate linter enforces any for bench/. The import-direction check above is based on the plan's stated imports, not on a rule table."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T16:46:35+00:00 — tdd-reviewer <!-- agent-json:24b972ddd1 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "weak assertion (not a helper defect): in the 'no id' row the needle 'id' is a substring of common words such as 'invalid' and 'valid'. A message like 'human.toml: entry 1 invalid: class missing' would pass that row. The other field rows use distinctive words (class, answer, keywords).",
      "suggested_name": "test_a_bad_script_fails_before_anything_runs: in the 'no id' row, look for a delimited field name (for example \"'id'\" or \"`id`\" or \"id:\") and have load_script quote the field it names",
      "target": "tests/test_bench_human_ac09.py:26"
    },
    {
      "blocking": false,
      "missing": "the intent-leak check only covers execs whose cwd == '/app'. An exec with cwd=None (Harbor's default workdir is /app) that carries the intent would get through. The AC says 'no exec in /app', so the check matches the AC's wording, but a wrong implementation can still pass.",
      "suggested_name": "test_the_intent_never_reaches_the_project: check every exec whose cwd != '/tmp'",
      "target": "tests/test_bench_human_ac10.py:105-108"
    },
    {
      "blocking": false,
      "missing": "the expected answer 'the answer' depends on the trial's persona wrapper stripping the recorded stdout 'the answer\\n'. No AC states this. bench/harness_trial.py:201 already strips, so this is a hidden expectation, not a defect today.",
      "suggested_name": "state the strip in the persona wrapper's docstring, or answer 'the answer' without a newline in TrialEnv",
      "target": "tests/test_bench_human_ac10.py:25,67"
    },
    {
      "blocking": false,
      "missing": "FakeAgent runs its steps (pause(), which raises AssertionError when h signal emit fails) inside resume. If drive wraps resume in a broad try/except, a fixture failure would show up as reason 'resume failed: …' and could cost a GREEN attempt on a misleading message. Suggestion: have FakeAgent record step exceptions and re-raise them after drive returns.",
      "suggested_name": "FakeAgent.errors, checked by the drive() helper after asyncio.run",
      "target": "tests/bench_human_support.py:158-164"
    },
    {
      "blocking": false,
      "missing": "LocalEnv.tmp (mkdtemp) is never removed, so every test leaves a wf99-tmp-* folder behind. This is hygiene only and does not change any outcome.",
      "suggested_name": "LocalEnv(case, repo): register shutil.rmtree(self.tmp) with case.addCleanup",
      "target": "tests/bench_human_support.py:70-76"
    },
    {
      "blocking": false,
      "missing": "the semantics block says 'An unreadable line is skipped' and 'no later non-blank resolution'. Neither is exercised by any test. These are not AC Then-steps, so this is informational.",
      "suggested_name": "test_a_corrupt_store_line_is_skipped (only if the ACs are widened)",
      "target": "bench/simulated_human.py::drive (store parsing)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_human_support.py:59-67. Each test and subtest gets its own copy, so the whole-store resolution checks in AC-05/06/08 are hermetic.",
      "requirement": "real scratch install of the harness, copied per test (fresh_repo via cached scratch_install)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py:89-124. Records are read as one JSON object per line from the real store, an outside observation. 'checkpoint' with name C1 is valid and not an owned type (template/.harness/bin/core/records/signals.py:69,76).",
      "requirement": "signal store fixtures that use the harness's own CLI (pause, noise, resolutions, store)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py:106-110 writes .harness/run/state/BENCH-1.json. state.read returns the raw JSON without validation (template/.harness/bin/core/records/state.py:70-74), and 'null' is printed when no file exists.",
      "requirement": "state fixture (set_status) at the path h state show reads",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py:81-82. This is the one deliberate exception the ticket documents for AC-07.",
      "requirement": "resolve-failure injection (LocalEnv fail substrings)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_human_ac10.py:20-38.",
      "requirement": "recording env with state and store reads plus a persona answer (TrialEnv)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_harness_ac02.py:18-19 finds the cycle by its exact command. With a plain RecordingEnv, drive sees no state and an empty store and ends 'stopped without a question', so the trial does not raise.",
      "requirement": "WF-98 AC-02 test adapted to the human running after the cycle",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T16:51:53+00:00 — architecture-reviewer <!-- agent-json:c34a1cf1d8 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-02: bench/tasks/plain-feature/human.toml and bench/simulated_human.py contain nothing from private/ and do not name the source project. The intent text is a generic wordfreq spec.",
    "R-03: the guard is not weakened. resume_command keeps --permission-mode acceptEdits and --settings /app/.claude/settings.json (bench/harness_trial.py:122-127). No command or env uses bypassPermissions, and AC-10's test_no_command_skips_the_hooks covers this. The persona runs in /tmp with --tools '' and --no-session-persistence (bench/simulated_human.py:210-214), outside the guarded project, and has no tools.",
    "ADR-0007: the harness under test is still unmodified. The simulated human lives in bench/, imports nothing from the harness (stdlib only, NFR-91-04), and records answers through the harness's own `h signal resolve`. The persona cap of 3 matches the ADR's 'at most 3 per trial' (PERSONA_CAP, bench/simulated_human.py:44). The install still runs the installer from the ref, because _export only narrows which paths are copied (bench/harness_trial.py:133-139). This tightens the ADR's hidden-tests boundary: bench/ (hidden tests, human.toml) no longer reaches the container."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "harness_trial calls simulated_human.drive(env, script, persona=..., resume=...) without passing ticket=, so drive falls back to its own TICKET constant (bench/simulated_human.py:40). The trial's ticket id, the container's /app and the h invocation are now defined in two places (bench/harness_trial.py:41,42,52 and bench/simulated_human.py:40,41,43). If the trial's TICKET changes, the human silently watches the wrong ticket. It would end the run as 'stopped without a question', with no error.",
      "location": "bench/harness_trial.py:217",
      "remediation": "Give the trial's ticket one owner. The simplest fix is for harness_trial to pass ticket=TICKET into drive, so the trial owns the value and drive's default is only a fallback. The other option is to move the shared trial constants (ticket, app dir, h command) into one module that both import. simulated_human must not import harness_trial, which would create a cycle.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "bench/harness_trial.py:133,137: `git archive <commit> -- install.py template ci` fails with 'pathspec did not match' if any of the three paths is missing at the ref under test. At HEAD, install.py reads only template/ and ci/github-actions.yml (install.py:46-48), so the set is complete for HEAD. I could not check that the older refs the benchmark targets (v1.0-era) have ci/ and read nothing else from their checkout, such as examples/ or a root file. I had no shell to list the tree at those tags. A per-ref check, or a test that exports the oldest supported tag, would settle it.",
    "The _export narrowing goes beyond the plan. It traces to FR-91-03 (the intent stays hidden) through AC-10's test_the_intent_never_reaches_the_project, which checks uploads for human.toml and the intent. That test does not assert that the tasks' hidden tests (bench/tasks/*/tests) are kept out of the export, so the second reason given in the INSTALLER_PATHS comment (bench/harness_trial.py:130-132) has no guard of its own.",
    "No import-direction linter in [gates] covers bench/ (ADR-0005/0006 do not govern it). I found only the bench.harness_trial -> bench.simulated_human direction, with no reverse import, so there is no cycle. The `# noqa: F401` at bench/harness_trial.py:27 marks a deliberate re-export of persona_command/PERSONA_MODEL, which the plan-time minor adopted. It is not used to hide a defect.",
    "Scope check: all changed files in the diff are within allowed_paths (work/tickets/WF-99.md:11). I raised no scope finding."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T16:52:52+00:00 — tdd-reviewer <!-- agent-json:720f594376 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: no tagged test writes a malformed line to signals.jsonl, so every WF-99 test stays green if the try/except ValueError around json.loads is removed. The semantics block requires this behaviour ('An unreadable line is skipped'), but no AC Then-step names it. Lines 155-156 (a non-dict JSON line is dropped) are not tested either.",
      "suggested_name": "test_an_unreadable_store_line_is_skipped (AC-08 file: append a non-JSON line and a JSON 'null' line after an open BENCH-1 pause; the pause is still resolved and the run resumes)",
      "target": "bench/simulated_human.py:151-154 (_records: an unreadable store line is skipped)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test writes a blank resolution, so every selected test stays green if the else/discard branch is deleted or if the text.strip() check is dropped. The code matches the installed harness (template/.harness/bin/core/rules/pause.py:68-71, is_answer), so the behaviour is right. It is just not pinned.",
      "suggested_name": "test_a_blank_resolution_leaves_the_pause_open",
      "target": "bench/simulated_human.py:126-129 (open_pauses: a later blank resolution leaves the pause open)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_bench_human_ac10 TrialEnv always answers the persona exec with exit 0. If these lines are deleted, a failing persona CLI with empty stdout gives 'persona empty' instead of 'persona error: exit N ...', and no test notices.",
      "suggested_name": "test_a_failing_persona_command_ends_the_trial_with_persona_error",
      "target": "bench/harness_trial.py:210-211 (persona closure: a non-zero claude exit raises RuntimeError)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: run_steps (tests/bench_harness_support.py:104-107) catches any Exception and checks only the message. ScriptError is a ValueError with the same text, so every AC-09 row stays green without the wrapper. AC-09 names only the message, and no caller catches StepError specifically (grep of bench/), so the impact is cosmetic. An assertIsInstance(err, mod.StepError) would pin run's documented contract.",
      "suggested_name": "test_a_bad_script_fails_as_a_step_error",
      "target": "bench/harness_trial.py:174-175 (ScriptError wrapped as StepError)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_the_resume_keeps_the_hooks_and_the_model does not assert --max-turns 250. AC-10 does not require it, but the docstring says every resume keeps the cycle's turn cap.",
      "suggested_name": "assert argv[argv.index('--max-turns') + 1] == '250' in test_the_resume_keeps_the_hooks_and_the_model",
      "target": "bench/harness_trial.py:125 ('--max-turns', MAX_TURNS in resume_command)"
    },
    {
      "blocking": false,
      "missing": "untested validation branches beyond the AC-09 rows. Removing 88-89 or 93-94 turns a malformed script into a TypeError/AttributeError instead of a named ScriptError. These are outside the AC-09 rows.",
      "suggested_name": "test_a_questions_value_that_is_not_an_array_of_tables_is_refused",
      "target": "bench/simulated_human.py:88-89, 93-94 (load_script: questions not an array; an entry not a table) and :85/:96/:100 non-string or blank variants"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive but harmless: trials install with --ci none, so install.py:48 CI_SOURCE is never read in a trial. 'template' is caught only by the real Harbor trials in G0b (RecordingEnv fakes the install step), not by a unit test.",
      "suggested_name": null,
      "target": "bench/harness_trial.py:133 ('ci' in INSTALLER_PATHS)"
    }
  ],
  "deletion_analysis_per_ac": {
    "AC-01": "sensitive. If simulated_human.py:137-138 (approval before the script) is deleted, test_an_approval_that_also_matches_a_script_entry_is_still_approve gets the script answer and fails. Lines 172 (the message names the pause id and answer), 215-216 (row class/entry) and 220 (rounds) are each asserted.",
    "AC-02": "sensitive. In match (simulated_human.py:140), the class equality, all(), casefold and first-in-order rules each have their own failing row. The scripted counter at 213-214 is asserted.",
    "AC-03": "sensitive. Line 202 (question and intent passed to the persona) is asserted by persona.calls == [(QUESTION, INTENT)]. If shlex.quote(answer) at 208 is removed, the hostile row breaks (the stored text changes or the file x appears). The persona counter at 211-212 is asserted. The intent-free message is asserted.",
    "AC-04": "sensitive. If 199-200 are removed or the check is moved after the persona call, the call count and reason assertions fail. The scripted-after-cap row pins that the cap counts persona answers only.",
    "AC-05": "sensitive. Deleting the ticket filter at 119 answers the BENCH-2 pause. 190-191 are asserted. 166's isinstance guard is exercised by the null-state row.",
    "AC-06": "sensitive. If 187-188 are deleted, the merge-pause row resumes or resolves, and the no-pause row gets reason 'stopped without a question'.",
    "AC-07": "sensitive. Each of 203-204, 205-206, 209-210 and 221-222 has its own row with the exact reason. Persona rows also assert no resolution and persona == 0.",
    "AC-08": "sensitive. Changing 192's >= to > gives 11 resumes. Iterating pauses newest-first breaks the store-order assertion. Reading the store through 'h signal tail' instead of the cat at 146 hides the old pause. 165's ValueError branch is also exercised: the AC-09 control and test_bench_harness_ac02 get empty stdout from RecordingEnv's 'state show'.",
    "AC-09": "sensitive. Each refusal at simulated_human.py:78-79, 82-83, 85-86, 95-97, 99-101 and 102-103 has a row whose needle fails without it. The mode guard at harness_trial.py:171 is pinned by the no-model, no-human.toml test. Insensitive: the StepError wrapper at 174-175 (see gaps).",
    "AC-10": "sensitive. Lines 208-218 are asserted through the harness.json human record, the resume argv/cwd/env and the persona argv/cwd. The INSTALLER_PATHS restriction (harness_trial.py:133,137) is pinned by test_the_intent_never_reaches_the_project: a full git archive uploads bench/tasks/plain-feature/human.toml, whose bytes equal the script and which holds the intent. That is the leak found in GREEN, and the test is the regression proof. Insensitive: --max-turns at 125, the persona non-zero exit at 210-211 (see gaps)."
  },
  "infrastructure": [
    {
      "notes": "tests/bench_human_support.py:58-66 fresh_repo, on top of bench_harness_support.scratch_install",
      "requirement": "real scratch install of the harness at HEAD, copied per test (hermetic store)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py:439-456 LocalEnv, :517-550 FakeAgent/FakePersona; the injection is limited to AC-07's row as the ticket allows",
      "requirement": "fakes only at external boundaries (agent resume, persona model; one documented resolve-failure injection)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py:61-91 RecordingEnv; tests/test_bench_human_ac10.py:91-109 TrialEnv",
      "requirement": "recording env for the harness_trial wiring",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "No blocking gap. Every AC has a tagged file of its own (tests/test_bench_human_ac01.py through ac10.py; one AC per file, so [ac] run stays per-AC). No orphan tags. AGENTS.md declares no coverage floor. The tests live under tests/ as test_*.py, and the support module is outside discovery. Against review-focus.md: R-01 (layers) does not apply to bench/; R-02: the canary GUID and intent in bench/tasks/plain-feature/human.toml name nothing private; R-03: the guard is not weakened, test_no_command_skips_the_hooks pins that bypassPermissions never appears, and resume uses acceptEdits with /app/.claude/settings.json. Two non-blocking items are worth closing in the correction batch: the unreadable-line skip, which the ticket's semantics block requires but no test covers, and the persona exit-code branch. Files: bench/simulated_human.py, bench/harness_trial.py, tests/bench_human_support.py, tests/test_bench_human_ac10.py.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- Plan review: NEEDS_REVISION twice (precedence, entry ids, exact reasons, multi-pause, the raw
  store read, quoting of three shell sinks, AC-10's Given). Revision 3 folded all in.
- **GREEN, AC-10 attempt 1:** the hidden-intent test failed because `_export` archived the whole
  repository, `bench/` included. The leak predates this ticket for the tasks' hidden tests
  (WF-98); it showed only once `human.toml` was committed. Fixed by exporting the installer
  paths only. Attempt 2 green.
- RED: the cached-install helper first lacked TestCase methods; `checkpoint` names are only C1/C3.
- G2: seven deletion-insensitive lines (unreadable store line, blank resolution, the StepError
  wrap, `--max-turns`, the persona exit, two script-shape checks); all got tests, each mutant killed.
### Finding files
- The harness's own resume (`--continue`) was in `core/ports/sessions.py` (the fleet worker).
### Missing automated checks
- Nothing checks that the export carries no `bench/` file except AC-10's unit test (FU-6).
### Standards
- Test against a real scratch install and fake only the agent and the model: the store and
  `h signal resolve` behave as in a trial.
### Expensive calls
- G0b and the full gate: about 150 s of repo tests with real trials on.
### Instructions that changed nothing
- None noted.
### Missing information
- Whether a resumed `claude -p --continue` keeps the cycle's session in a container (unproven
  until #101 runs a model trial).
### Memory queue
- benchmark-plan.md: WF-99 done (PR pending); `bench/simulated_human.py` and `human.toml`;
  the export now carries only the installer (the hidden-tests leak since WF-98 is closed);
  model mode still needs the CLI and auth in the image (#101). Next: #100.
