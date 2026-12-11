# WF-100: Benchmark: the trial record, with credentials scrubbed

## Consumer Summary
The trial record and the results scrubber (#91, FR-91-08, FR-91-09, NFR-91-02). Follow-ups: FU-1,
FU-2, FU-3 on #101; FU-4 on #110; FU-5 on #105 (see Follow-ups).
- **`bench/record.py`** (stdlib; imports `bench.scrub` and `bench.simulated_human` only):
  - `build(trial_dir, *, task_dir, repeat, harbor_version, machine) -> dict`: one Harbor 0.28.0
    trial folder → one record in `bench/compare.py`'s format plus `missing` (measure → reason),
    `store` (`{records, unreadable}` or `null` without a store) and `error` (Harbor's exception
    message). Every name of `MEASURES` is a key; an unreadable one is `null` with a reason, never
    `0`. It never raises on a trial's content, and reads every trial file without following links
    or blocking (regular files only, up to `MAX_READ` = 64 MiB).
  - Sources: `result.json` (`pass` = reward == 1, `cost_usd`, `tokens` = input + output, `minutes` =
    agent_execution, fingerprint `model` and `task_hash` = `task_checksum`); `verifier/test-stdout.txt`
    (`tests_passed` from unittest's summary); `agent/harness.json` (`harness_tree`, `human`:
    `completed`, `scripted`, `persona`, and `expected_missed` against the task's `human.toml`);
    `agent/signals.jsonl` (the measures of docs/evaluation.md §2 for ticket `BENCH-1`; resolutions,
    written with ticket `-`, join by `detail.ref`; the last non-blank answers, a blank reopens).
    `PHASES` fixes the `minutes_<phase>` keys. The unreadable-line rule and the whole-store rule
    are in the AC section.
  - `write(results_dir, trials, *, harbor_version, machine, environ) -> Path`: `records.jsonl`
    (redacted in memory first), then `scrub` of the whole folder in a `finally`. Call it only once
    every trial's environment has stopped.
- **`bench/scrub.py`** (stdlib, nothing from `bench`; NFR-91-09's scan should reuse it):
  `SECRET_VARS` (`ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_AUTH_TOKEN`),
  `TOKEN_FORMATS` (`sk-ant-…{20,}`), `REDACTED`, `MIN_SECRET` = 8; `secrets(environ)` (refuses a
  shorter value with `ScrubError`, naming the variable); `redact(data, secrets)` (raw and
  JSON-escaped forms, then the formats); `scrub(folder, secrets)`: removes every link, rewrites
  regular files through `mkstemp` + `os.replace` (never through a link or a hard link; FIFOs and
  sockets untouched), redacts names, raises on anything it cannot list or read, error text
  redacted.
- **`bench/harness_trial.py`**: model mode copies the container's store to
  `<logs_dir>/signals.jsonl` after the human (in a `finally`). Every host write into the mounted
  logs folder (`harness.json` too) goes through `_write`: `mkstemp` + `fchmod` + `os.replace`, so a
  link the agent planted is replaced, never followed. `TICKET`/`APP` come from `simulated_human`.
- **`bench/simulated_human.py`**: `Entry.expected` (default false); `load_script` refuses a
  non-boolean.
- **Gotchas:**
  - Cost and tokens are missing in real trials until the harness agent reports them (FU-1, #101).
  - `records.jsonl` can hold home paths or the username (in `error`); it must not be committed
    before NFR-91-09's scan exists (FU-4, #110).
  - Not scrubbed: base64, UTF-16, a token split across lines (FU-4).
  - Tests: `tests/bench_record_support.py` (`trial`, `task`, `rec`, `resolution`, `full_store`,
    `EXPECTED`, `walk_bytes`/`holding`: an outside, no-follow byte walk).

## Context
PRD `work/prd/91-benchmark-v0.md` (#91): FR-91-08, FR-91-09, NFR-91-02. Depends on WF-98 (#98,
merged); reads the outputs of WF-96 (record format, `bench/compare.py`) and WF-99 (`harness.json`
`human`). Comments routed to #100: WF-96 FU-2 (build to `compare.py`'s format), WF-98 FU-4 (read
`harness_tree` from `agent/harness.json`), WF-98 F-01 (scrub exception messages too), WF-99 FU-4
(flag a store the parser cannot read), WF-99 FU-5 (an `expected` flag for "whether each expected
question was asked").

Harbor 0.28.0 facts (from its installed source, `harbor/models/trial/result.py` and
`harbor/models/agent/context.py`): a trial's `result.json` holds `task_checksum`,
`config.agent.model_name`, `agent_result {n_input_tokens, n_cache_tokens, n_output_tokens,
cost_usd}` (each may be null; the whole object may be null), `verifier_result.rewards.reward`,
`exception_info.exception_message`, and `agent_execution {started_at, finished_at}`. The harness
agent fills no `agent_result` today, so cost and tokens are missing until #101 reports them.

## Acceptance criteria (approved 2026-12-11, pause 585516cd0f61; revision 3)
Seams (stdlib; nothing imports the harness, which in a trial is at another ref). `build` and
`write` live in a new module `bench/record.py`; `scrub`, `secrets`, `SECRET_VARS` and
`TOKEN_FORMATS` in a new module `bench/scrub.py`, which imports nothing from `bench` (the
architecture review of the plan; seams otherwise as approved):
- `build(trial_dir, *, task_dir, repeat, harbor_version, machine) -> dict`: one trial's record.
  It never raises on a trial's content: an unreadable source makes its measures missing.
- `write(results_dir, trials, *, harbor_version, machine, environ) -> Path`: `trials` is a list
  of `(trial_dir, task_dir, repeat)`; writes `<results_dir>/records.jsonl` (one `build` per
  line, in order), then `scrub.scrub(results_dir, scrub.secrets(environ))`; returns the records
  file.
- `scrub(folder, secrets) -> list[Path]`: walks `folder` without following links
  (`os.walk(followlinks=False)`, `lstat`). Every symbolic link under it is **removed** (a kept
  link is a channel to whatever it points at). Every regular file, read whole as bytes, has each
  secret value and each `TOKEN_FORMATS` match replaced by `[REDACTED]`; a read-only file is made
  writable for the rewrite and its mode restored; any other `OSError` propagates (the write fails
  loudly, never skips a file). Secrets are replaced longest first. Returns the files changed.
- `secrets(environ) -> list[str]`: the values of `SECRET_VARS = ("ANTHROPIC_API_KEY",
  "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_AUTH_TOKEN")`, stripped, empty ones dropped.
  `TOKEN_FORMATS`: `sk-ant-[A-Za-z0-9_-]{20,}`.
- `bench/harness_trial.py`, model mode: after the simulated human (in a `finally`), `cat
  /app/work/signals/signals.jsonl` (absolute path, built from `simulated_human.APP` and `STORE`); its stdout is written to
  `<logs_dir>/signals.jsonl`, the trial's `agent/signals.jsonl`. A non-zero exit writes no file.

G2 additions to the seams (security and tdd reviews at G2; each pinned by a test that fails on the
earlier code; no AC's Given/When/Then changed):
- `scrub` also redacts each secret's JSON-escaped form and redacts **names** (a bottom-up rename;
  a clash raises). It reads each file with `O_NOFOLLOW | O_NONBLOCK` after an `lstat` that must say
  regular file (a FIFO or a socket is left alone, never opened), checks the inode it opened is the
  one it saw, and replaces the file through `mkstemp` + `fchmod` + `os.replace`, so it never writes
  through a link or a hard link. Every walk raises on a folder it cannot list. Every error it raises
  has its text redacted and no filename. Call it only once every trial's environment has stopped.
- `secrets` refuses (`ScrubError`, naming the variable, never the value) a value shorter than
  `MIN_SECRET = 8`: replacing it everywhere would corrupt the results. The refusal comes before
  anything is written, so the results folder is then left as it was, unscrubbed: the run fails.
- `write` redacts the record lines in memory before writing them and runs `scrub` in a `finally`.
- `build` reads every trial file without following links or blocking, regular files only, up to
  `MAX_READ` (64 MiB); a link or a special file is missing ("not a regular file"). Store content
  never makes it raise (non-string `detail.ref` or `id`, numbers or nesting too large).
- `harness_trial` writes `harness.json` and `signals.jsonl` into the mounted logs folder through
  `mkstemp` + `fchmod` + `os.replace`: a link the agent planted there is replaced, never followed
  (G2 security P1, which also covered WF-98's `harness.json` writes).
- A resolution rule stated: the last non-blank resolution of a record answers it; a later blank one
  reopens it (as the harness's own `pause.answers`).

The record (WF-96's format, `bench/compare.py`, plus three keys `compare` ignores):
`{"task", "repeat", "fingerprint": {"model", "harness_tree", "task_hash", "harbor_version",
"machine"}, "measures": {…}, "missing": {measure: reason}, "store": {"records", "unreadable"},
"error"}`. `task` is the task folder's name; `fingerprint.model` is `config.agent.model_name`,
`harness_tree` comes from `agent/harness.json`, `task_hash` is Harbor's `task_checksum`; a field
that cannot be read is `null`. `error` is `exception_info.exception_message` or `null`.
Every measure name below is always a key of `measures`; a missing one is `null` with a non-empty
reason in `missing`, never `0`.

| Measure | Source |
|---|---|
| `pass` | `result.json` `verifier_result.rewards.reward == 1` |
| `tests_passed` | `verifier/test-stdout.txt`: unittest's `Ran N tests` and `OK` or `FAILED (failures=a, errors=b, skipped=c)` (each count optional, also `skipped=c` after `OK`): `(N − a − b − c) / N`; `N = 0` is missing |
| `completed` | `agent/harness.json` `human.completed` |
| `cost_usd` | `agent_result.cost_usd` |
| `tokens` | `agent_result.n_input_tokens + n_output_tokens` (both needed) |
| `minutes` | `agent_execution.finished_at − started_at` |
| `scripted`, `persona` | `agent/harness.json` `human.scripted`, `human.persona` |
| `expected_missed` | the task's `human.toml` entries with `expected = true` that no `human.answers` row names (AC-08) |
| `gate_failures`, `ac_iterations`, `test_escapes`, `human_pauses`, `compactions`, `aborts`, `status_overrides` | count of `gate_failure`, `ac_iteration`, `test_escape`, `human_pause`, `compaction`, `abort`, `status_override` records |
| `scope_blocks_amended`, `scope_blocks_drift` | `scope_block` records with reason `out_of_scope`, with or without a `resolution` record whose `detail.resolution` is `amended` and `detail.ref` is the block's id |
| `guard_refusals` | `scope_block` records with reason `foundation` or `harness` |
| `review_findings` | sum of `detail.findings` of `review_verdict` records with outcome `published` |
| `pause_minutes` | sum over answered pauses (a later non-blank resolution) of the resolution's `at` minus the pause's `at`; `0` when the store holds no answered pause |
| `context_tokens_max` | the largest `detail.tokens` of `context_size` records; missing when there is none |
| `minutes_<phase>`, one key per phase of `PHASES = ("normalize", "plan", "red", "green", "g1", "g2", "close", "pr-review")` | the time from the `phase` record whose `detail.to` is that phase to the next `phase` record, summed; missing when the phase never ended |

Signal measures read only records of ticket `BENCH-1`. A `resolution` is written with ticket
`-` (`h signal resolve`), so it is joined by `detail.ref` whatever its ticket: it counts when the
record it references is a `BENCH-1` record. A store record is **unreadable** when the
line is not JSON, is not an object, has no string `type` or no string `ticket`, is a
`human_pause` with no string `id`, or is a `resolution` with no `detail.ref`. `store` counts the
readable and the unreadable lines (blank lines are neither). A store with no readable line but at
least one unreadable line is unreadable as a whole: every signal measure is missing, with a reason
naming it. An empty store file is a real store: counts `0`, `pause_minutes` `0`,
`context_tokens_max` and every `minutes_<phase>` missing.

### AC-01: A finished trial has a full record
Seam: `build`.
Given a trial folder with:
- `result.json`: reward 1.0; `agent_result` `{n_input_tokens 1000, n_output_tokens 200,
  cost_usd 0.5}`; `agent_execution` from `…T10:00:00` to `…T10:30:00`; `task_checksum "abc"`;
  `config.agent.model_name "m"`;
- `agent/harness.json`: `harness_tree "t"`, `human {completed true, scripted 1, persona 2,
  answers [{entry "q1"}]}`;
- a task folder whose `human.toml` has `q1` and `q2` with `expected = true`;
- `agent/signals.jsonl`, `BENCH-1` unless named: gate_failure ×2, ac_iteration ×3, test_escape ×1,
  compaction ×1, abort ×1, status_override ×1; scope_block `out_of_scope` ×2, one with an
  `amended` resolution (the resolution's ticket `-`, as `h signal resolve` writes it);
scope_block `detail.reason` `foundation` ×1 and `harness` ×1; review_verdict
  `published` findings 2 and 3, and one `blocked`; human_pause ×2, one answered 5 minutes later
  (resolution ticket `-`);
  context_size 100 and 300; phase records to `red` at 10:00, `green` at 10:03, `g2` at 10:10;
  and one record of every one of those types (a larger context_size, a phase pair) for ticket
  `BENCH-2`, plus a resolution (ticket `-`) answering a `BENCH-2` pause 60 minutes later and one
  marking a `BENCH-2` block `amended`;
- `verifier/test-stdout.txt` per row:

| test-stdout | tests_passed |
|---|---|
| `Ran 6 tests in 0.01s` / `OK` | 1.0 |
| `Ran 6 tests in 0.01s` / `FAILED (failures=1, errors=1, skipped=1)` | 0.5 |

When its record is built (`harbor_version "0.28.0"`, `machine "box"`, `repeat 2`)
Then the record is `task` the task folder's name, `repeat 2`, fingerprint `{m, t, abc, 0.28.0,
box}`, `missing` holding only the six `minutes_<phase>` keys that never ended, `store {records
<the line count>, unreadable 0}`, `error null`, and measures: pass true, tests_passed per row,
completed true, cost_usd 0.5, tokens 1200, minutes 30.0, scripted 1, persona 2,
expected_missed 1, gate_failures 2, ac_iterations 3, test_escapes 1, compactions 1, aborts 1,
status_overrides 1, scope_blocks_amended 1, scope_blocks_drift 1, guard_refusals 2,
review_findings 5, human_pauses 2, pause_minutes 5.0, context_tokens_max 300, minutes_red 3.0,
minutes_green 7.0

### AC-02: Pass and completed are separate
Seam: `build`.
Given a trial whose reward is 1 but whose `human.completed` is false
When its record is built
Then `pass` is true and `completed` is false

### AC-03: Unreadable measures are missing
Seam: `build`.
Given AC-01's trial folder with one change per row:

| Change | Missing measures | Fingerprint nulls |
|---|---|---|
| no `agent/signals.jsonl` | every signal measure, all eight `minutes_<phase>` included | — |
| a store whose only `BENCH-1` records are one gate_failure (no context_size, no pause) | `context_tokens_max` (pause_minutes is `0`, gate_failures `1`) | — |
| no `result.json` | `pass`, `cost_usd`, `tokens`, `minutes` | `model`, `task_hash` |
| `result.json` not JSON | `pass`, `cost_usd`, `tokens`, `minutes` | `model`, `task_hash` |
| `agent_result` null | `cost_usd`, `tokens` | — |
| `n_output_tokens` null only | `tokens` (cost_usd kept) | — |
| `agent_execution` null, or `finished_at` null | `minutes` | — |
| `verifier_result` null (the trial raised) | `pass` | — |
| no `verifier/test-stdout.txt` | `tests_passed` | — |
| test-stdout `Ran 0 tests` / `OK` | `tests_passed` | — |
| `human` absent from `harness.json` (a no-model trial) | `completed`, `scripted`, `persona`, `expected_missed` | — |
| no `agent/harness.json` | `completed`, `scripted`, `persona`, `expected_missed` | `harness_tree` |
| no `human.toml` in the task folder, or one `load_script` rejects | `expected_missed` | — |
| phase records to `red`, `green`, `red`, `green`, `g2`, 2 minutes apart | none: `minutes_red` 4.0 and `minutes_green` 4.0 (both stints summed) | — |
| a phase record to `custom` between `green` and `g2` | none: no `minutes_custom` key, no error; `minutes_green` ends at `custom` | — |

When its record is built
Then `build` returns without raising, each listed measure is `null` with a non-empty reason in
`missing`, each listed fingerprint field is `null`, and every other measure keeps its AC-01 value

### AC-04: No credential reaches results (security invariant)
Seam: `write`, with `environ = {"CLAUDE_CODE_OAUTH_TOKEN": V}`, `V` a 40-character value
outside `TOKEN_FORMATS` (AC-06 covers the formats).
Given `V` in each of these places under the results folder, with two trials of which the second
has a `result.json` that is not JSON:

| Channel |
|---|
| a transcript, `<trial>/agent/claude.txt` |
| a log, `<trial>/agent/setup/stdout.txt` |
| an environment dump, `<trial>/agent/env.txt` (`KEY=value` lines) |
| `result.json`'s `exception_info.exception_message` (WF-98 F-01) |
| Harbor's `<trial>/exception.txt` traceback |
| `agent/harness.json` |
| `agent/signals.jsonl` |
| a file at the results root, outside any trial (Harbor's job-level files) |
| a dotfile in a dot-folder, `<trial>/agent/.claude/session.jsonl` |
| a file two folders deep with no extension |
| a file that is not UTF-8 (the value between invalid bytes) |
| a read-only file (mode 0444; the row is skipped when the tests run as root, where 0444 does not stop a write) |
| the second trial's malformed `result.json` |
| the built record itself (`records.jsonl`, through `error`) |

When the trial's results are written
Then no regular file under the results folder contains `V` as bytes, read directly by a walk that
does not follow links (not through `scrub`'s return), `records.jsonl` still parses as one JSON
object per trial, and the read-only file's mode is still 0444 (`os.lstat`)

### AC-05: Every auth variable is scrubbed
Seam: `write`.
Given per row an `environ` and a transcript holding each non-empty value, none in a known format:

| environ | |
|---|---|
| `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN`, `ANTHROPIC_AUTH_TOKEN` all set, distinct | |
| `ANTHROPIC_API_KEY = "abcd1234wxyz"`, `ANTHROPIC_AUTH_TOKEN = "abcd1234wxyzEFGH5678"` (one a prefix of the other) | |
| `ANTHROPIC_API_KEY` set with a trailing newline in `environ` | |
| `ANTHROPIC_AUTH_TOKEN = ""` only | the files are unchanged byte for byte |

When the trial's results are written
Then no set value (stripped), nor the part of the longer value past the shorter one, appears in
any file under the results folder

### AC-06: A token in a known format is scrubbed even when it is not in the environment
Seam: `write`, with an empty `environ`.
Given a log holding `sk-ant-oat01-` followed by 40 token characters, one holding `sk-ant-api03-`
followed by 40, and one holding `sk-ant-` followed by 19 (below the format's length), each with a
space on both sides
When the trial's results are written
Then the first two strings appear in no file under the results folder, the 19-character one is
unchanged, and the text around each is unchanged

### AC-07: A link out of the results folder is removed, never followed
Seam: `scrub`.
Given per row a symbolic link under the results folder, to a target holding `V`:

| Link |
|---|
| to a file |
| to a folder holding a file |
| to a file inside the results folder (the target itself is scrubbed) |

When the results folder is scrubbed
Then the link no longer exists under the results folder, and an outside target is unchanged byte
for byte (read from outside) while an inside target no longer holds `V`

### AC-08: An expected question that was never asked is counted (WF-99 FU-5)
Seam: `build`, and `simulated_human.load_script`.
Given per row a task's `human.toml` and a trial whose `human.answers` names entry `q1`:

| human.toml | Outcome |
|---|---|
| `q1`, `q2` with `expected = true`, `q3` without `expected` | `expected_missed` is 1 |
| entry 2 with `expected = "yes"` | `load_script` raises `ScriptError` whose text holds `entry 2` and `expected`, and `build` records `expected_missed` missing |

When the script is loaded and the record is built
Then the outcome is the row's

### AC-09: A store the parser cannot read is flagged, not read as quiet (WF-99 FU-4)
Seam: `build`.
Given per row a store:

| Store | Outcome |
|---|---|
| gate_failure, gate_failure, compaction (readable); a non-JSON line, a JSON array line, a `human_pause` with no `id`, a record with no `type`, one with `ticket: 5`, a `resolution` with no `detail.ref`; a blank line | `store {records 3, unreadable 6}`; gate_failures 2, compactions 1, human_pauses 0 |
| only non-JSON lines (4) | `store {records 0, unreadable 4}`; every signal measure missing, with a reason naming the unreadable store |
| an empty file | `store {records 0, unreadable 0}`; every count 0, `pause_minutes` 0, `context_tokens_max` and every `minutes_<phase>` missing |

When its record is built
Then the outcome is the row's

### AC-10: A model-mode trial copies its store
Seam: `harness_trial.run`, model mode, `RecordingEnv` (`tests/bench_harness_support.py`, imported;
it answers by first substring, so the script keys on `/app/work/signals`, which drive's relative
`cat work/signals/signals.jsonl` does not contain).
Given per row the answer of `cat /app/work/signals/signals.jsonl`:

| cat | Outcome |
|---|---|
| exit 0, a two-line store | `<logs_dir>/signals.jsonl` equals that stdout byte for byte |
| exit 1 | `<logs_dir>/signals.jsonl` does not exist (`Path.exists`) |

When the trial runs
Then the outcome is the row's

### AC-11: Written records load into the comparison
Seam: `write`, then `bench/compare.py`'s `main([A, B, "--out", R])` (its public entry).
Given two results folders, each written by `write` from trials with the same fingerprint fields
except `harness_tree`, one of them with missing measures and a `null` fingerprint field it shares
with the other
When both records files are compared
Then `main` exits 0 and the report at `R` has a measures-table row for every measure name

Proof routes: none recorded (no `[runtime]`; G1 is N/A).

## allowed_paths (approved)
- `bench/record.py`: new, the builder (`build`, `write`).
- `bench/harness_trial.py`: the store copy (AC-10).
- `bench/simulated_human.py`: the `expected` flag (AC-08).
- `tests/test_bench_record_ac*.py`, `tests/bench_record_support.py`: the tests (trial-folder
  builder with overrides, raw store-record factory, a byte-level results walker that never calls
  `scrub`).
- `bench/scrub.py` (amendment, break `arch-split`): the credential definitions and the scrubber.
- `tools/module_view.py`, `docs/architecture-implementation.md`: the bench row names `record.py` and `scrub.py`
  (`module_view --check` is in the full gate).

## Scope sweep
- S-01 (new public identifiers `build`, `write`, `scrub`, `secrets`, `SECRET_VARS`,
  `TOKEN_FORMATS`, `record.py`, `expected`): `grep -rn` over `tests/` and `tools/`: no hit
  outside `tools/module_view.py`'s bench row → in scope.
- Contract change, `Entry` gains `expected`: built in one place
  (`bench/simulated_human.py:105`); no test constructs `Entry`. No hit.
- Contract change, model mode execs one more command after the human: WF-98/99 tests that read
  the last exec could break. `tests/test_bench_harness_ac02.py` already finds the cycle by its
  command (WF-99). Any other break is an amendment at G0b with its reason.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-98 harness agent (`harness.json`, `harness_trial.run`) | Internal code | ticket | on `origin/main` (8c532db's ancestors) | proceed |
| WF-96 record format (`bench/compare.py`) | Internal code | #100 comment | on `origin/main` | proceed |
| WF-99 `human` in `harness.json`, `load_script` | Internal code | #100 comments | on `origin/main` | proceed |
| Harbor 0.28.0 `result.json` fields | External package | PRD | pinned in `bench/smoke.py` (`harbor==0.28.0`) | proceed + note: read with `.get`, every field may be absent |

## Questions for the approval
- AC-08 and AC-09 come from the WF-99 follow-ups routed here; they can be dropped back to a
  later ticket.

## Impact Analysis
- **New:**
  - `bench/scrub.py` (stdlib, imports nothing from `bench`): the credential definitions
    (`SECRET_VARS`, `TOKEN_FORMATS`, `REDACTED`), `secrets(environ)` and `scrub(folder, secrets)`.
    NFR-91-09's pre-commit scan will add its detect-only function beside them (architecture
    review, plan, MAJOR; scope amendment `bench/scrub.py`, break `arch-split`).
  - `bench/record.py` (stdlib): `build` and `write`; `write` composes `build` and
    `scrub.scrub`. It imports `bench.scrub` and `bench.simulated_human` (`load_script`, `TICKET`)
    and nothing from the harness or from `bench/compare.py` (it writes compare's format; AC-11
    proves compare reads it). The seams of the approved ACs are unchanged except that `scrub`
    and `secrets` live in `bench.scrub` (AC-07's seam).
- **Changed:**
  - `bench/harness_trial.py`, model mode: one more exec, in a `finally` after `drive`, `cat` of
    the store at `simulated_human.APP`/`STORE`, written to `<logs_dir>/signals.jsonl` on exit 0.
  - `bench/simulated_human.py`: `Entry` gains `expected: bool = False` (last field, default);
    `load_script` refuses a non-boolean.
  - `tools/module_view.py`: the bench row names `record.py`; `docs/architecture-implementation.md`
    is regenerated.
- **Riskiest points:**
  - `scrub` rewrites files in place. A wrong walk could reach outside the results folder through
    a link (AC-07 removes links before anything else, and `os.walk(followlinks=False)` never
    descends into one). A replacement could corrupt `records.jsonl` (AC-04 parses it after).
  - The store parser must match the store the harness writes at a ref we do not control
    (resolutions have ticket `-`; AC-09 flags what it cannot read).
  - The extra exec in model mode may break WF-98/99 tests that read the last exec (G0b).
- **Blast radius:** the benchmark only (`bench/`, `tests/`); nothing in `template/` or the running
  copy. Nothing calls `write` yet (WF-101 will).
- **Dependencies re-checked:** none undeclared. Harbor fields are read with `.get`; the module does
  not import `harbor`.

## Plan
Ordered by AC; every file is inside `allowed_paths`.

`bench/scrub.py`: `SECRET_VARS`, `TOKEN_FORMATS` (one compiled bytes regex
`rb"sk-ant-[A-Za-z0-9_-]{20,}"`), `REDACTED = b"[REDACTED]"`, `secrets`, `scrub`.

`bench/record.py` layout:
- Constants: the ticket is `simulated_human.TICKET` (one definition); `PHASES`, `COUNTS` (measure →
  record type), `SIGNAL_MEASURES` (the counts, the scope/review/pause/context measures and the
  eight `minutes_<phase>`), `MEASURES` (every name, in order).
- `_json(path) -> (value, reason)`; `_harbor(trial) -> (measures, missing, fingerprint part,
  error)`; `_tests_passed(text) -> (value, reason)`; `_human(trial, task_dir)`;
  `_store(path) -> (records | None, counts, reason)`; `_signals(records) -> (measures, missing)`.
- `build` assembles them: every name of `MEASURES` is a key; `missing` holds a reason for each
  `None`.
- (in `bench/scrub.py`) `secrets(environ)`; `scrub(folder, secrets)`: first pass removes every link (`os.walk`,
  `followlinks=False`, `lstat`, `S_ISLNK` for files and folders); second pass rewrites each
  regular file whose bytes change (longest secret first, then `TOKEN_FORMATS`), `chmod u+w` for
  the write and the original mode restored; no `except` around the rewrite (the G2 note from the
  plan review: an `OSError` propagates).
- `write`: builds every record, writes `records.jsonl`, then `scrub.scrub(results_dir,
  scrub.secrets(environ))`.

Per AC:
- [x] AC-01 `build` happy path: `_harbor`, `_tests_passed` (both rows), `_human`, `_signals` with
  the resolution join by `detail.ref`. Test: `tests/test_bench_record_ac01.py`. Support:
  `tests/bench_record_support.py`: `trial(tmp, **overrides)` builds AC-01's folder (each source
  replaceable or removable), `rec(type, ticket, at, **detail)` and `resolution(ref, at, text)`
  (ticket `-`), `task(tmp, entries)` writes `human.toml`, `walk_bytes(folder)` (lstat walk, never
  calls `scrub`).
- [x] AC-02 `completed` from `human.completed` only. `test_bench_record_ac02.py`.
- [x] AC-03 every row: reasons, fingerprint nulls, no raise; the phase rule (summed stints,
  unknown phase ignored). `test_bench_record_ac03.py`.
- [x] AC-04 `write` + `scrub` over the 14 channels; records parse; 0444 kept (skip under root).
  `test_bench_record_ac04.py`.
- [x] AC-05 `secrets`: strip, drop empty, longest first. `test_bench_record_ac05.py`.
- [x] AC-06 `TOKEN_FORMATS`. `test_bench_record_ac06.py`.
- [x] AC-07 links removed. `test_bench_record_ac07.py`.
- [x] AC-08 `Entry.expected` + `load_script` check + `expected_missed`. `test_bench_record_ac08.py`.
- [x] AC-09 the unreadable rule, whole-store-unreadable, empty store. `test_bench_record_ac09.py`.
- [x] AC-10 `harness_trial` store copy, the path built from `simulated_human.APP` and
  `simulated_human.STORE` (one owner of the store's location, architecture review MINOR), in a
  `finally` around `drive` so a raising `drive` still leaves the store; the script keys on
  `/app/work/signals`.
  `test_bench_record_ac10.py`.
- [x] AC-11 `write` twice, `compare.main` exit 0, a row per measure. `test_bench_record_ac11.py`.
- [x] Map: `tools/module_view.py` bench row names `record.py` and `scrub.py`; regenerate
  `docs/architecture-implementation.md`.

## Progress
- 2026-12-11: loaded; branch `feat/100-bench-trial-record` from `origin/main` 5b8c999.
- Approved (pause 585516cd0f61) after tdd-reviewer plan READY (3rd pass); architecture plan
  APPROVE after one REVISE (scrubber split, amendment `bench/scrub.py`).
- RED: 11 files, 40 assertion failures; RED review READY, four tightenings applied.
- GREEN: AC-01 (record.py, scrub.py, Entry.expected) 5384267; AC-02..09 test commits; AC-10 store
  copy; AC-11; module view.
- G2: security BLOCK → CHANGES_REQUIRED → PASS; tdd NEEDS_REVISION ×2 → READY; architecture
  APPROVE. Every fix has a test that fails on the code before it (checked by swapping in the
  previous files).
- Gates on the final head: G0 ok, G0-scope ok, G0b GREEN (207 tests with real trials, selftest
  471), G1 N/A (not configured), G2 GREEN (`h gate full`).

## Current state
PR #123 open, `in_review`. Cross-family review of cdcbc67: 5 findings, all fixed (F-01/F-02 by the
owner's decision 6e84d4170670); final head 35e03f3, CI green. Waiting for the merge: pause f142504af771
(resolve it with `merged`).

## Next steps
- `/ticket-pr-review WF-100` after the PR opens.
- After the merge: finalize, the chore PR with the ticket, this handoff, `evidence/WF-100/` and
  the signals.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | Context (Harbor facts); G2 | `comment_on #101`: the harness agent fills Harbor's `agent_result` (cost, tokens), else both measures stay missing | #101 |
| FU-2 | security re-review residual 3 | `comment_on #101`: the ab command calls `record.write` only after every trial's environment has stopped | #101 |
| FU-3 | architecture review (uncertain) | `comment_on #101`: `record.MEASURES` and `compare.HIGHER_IS_BETTER` can drift; a test that every record measure has a direction | #101 |
| FU-4 | architecture compliance note; security residuals 1, 2 | `comment_on #110`: no `records.jsonl` is committed before NFR-91-09's scan (home path, username in `error`); the scan reuses `bench/scrub.py` and adds base64, UTF-16 and split tokens | #110 |
| FU-5 | AC-08 | `comment_on #105`: the ambiguous-AC task marks its question `expected = true` in `human.toml`, or `expected_missed` measures nothing | #105 |

## Agent Outputs

### 2026-12-11T17:24:14+00:00 — tdd-reviewer <!-- agent-json:9b496cfa4d -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Two seams and two behaviours in one AC. The store copy (harness_trial.run writes <logs_dir>/signals.jsonl; no file when `cat` fails) sits in a parenthetical 'plan item', not in a Then. It has no tag of its own, its negative claim ('no store file') is not an outcome, and with one AC per file its RED/GREEN trace runs alongside the builder's tests.",
        "'one record of each counted type' does not give hand-computable values for the derived measures. pause_minutes needs a human_pause plus a resolution with known `at` stamps; scope_blocks_amended vs _drift needs one out_of_scope block with an `amended` resolution and one without; guard_refusals needs a foundation block and a harness block; review_findings needs `detail.findings` on a `published` review_verdict; minutes_<phase> needs at least two phase records with `detail.to`. The Examples should list each fixture record and the expected value of each measure.",
        "'the other ticket's record counts nowhere' is deletion-sensitive only if the other ticket has a record of every counted type (including a phase pair and a context_size larger than BENCH-1's). As written ('one for another ticket') it would catch the missing filter for one measure only.",
        "expected_missed needs task_dir/human.toml in the Given; the AC does not provide it.",
        "tests_passed is exercised only with `OK` (1.0). No AC exercises the FAILED (failures=a, errors=b, skipped=c) parse."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Split out AC-10 'A model-mode trial copies its store'. Seam: harness_trial.run with RecordingEnv. Then 1: <logs_dir>/signals.jsonl equals the stdout of `cat /app/work/signals/signals.jsonl`. Then 2 (an Examples row): when that exec returns non-zero, <logs_dir>/signals.jsonl does not exist, checked with Path.exists. Rewrite AC-01's Given as an Examples table of fixture records with the expected value per measure (e.g. pause_minutes = 5.0, review_findings = 2, minutes_red = 3.0). Give the other ticket one record of every counted type. Add a row 'Ran 6 tests / FAILED (failures=1, errors=1, skipped=1)' → tests_passed = 0.5.",
      "testable": false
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
      "issues": [
        "The 'agent/signals.jsonl' row lists `minutes_<phase>`, but phase keys are dynamic ('per phase that ended'). With no store there is no phase list, so which keys are null and have a reason in `missing` is undefined, and the Then cannot be asserted. Either fix the phase vocabulary (a constant in record.py) or specify one key, e.g. `minutes_phases`, in `missing`.",
        "context_tokens_max and pause_minutes are a max and a sum, not counts. A present store with no context_size record or no answered pause would make the 'real 0' rule produce 0 for 'no observation'. State the value (null + reason, or 0) as a row.",
        "Missing rows: (a) no result.json at all, a trial Harbor never finished: pass, cost_usd, tokens and minutes are missing, fingerprint.model and task_hash are null, and build does not raise; (b) agent_result with n_output_tokens null only: tokens missing, cost_usd kept; (c) agent_execution null or finished_at null: minutes missing; (d) result.json that is not JSON; (e) `Ran 0 tests`: tests_passed missing, with no ZeroDivisionError; (f) task_dir with no human.toml, or a human.toml load_script rejects: expected_missed missing, build does not raise."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add rows (a) to (f), each with its measures and the expected fingerprint nulls. Define the phase key rule. Add one row each for an empty-but-present store with no context_size and no answered pause.",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "Conflicts with AC-07. 'no file under the results folder contains the value (checked by reading every file directly)' fails as soon as AC-07's fixture is in the same tree: a reader that follows the symlink finds the value in the outside file. The AC must say whether its checker skips symlinks (os.walk without followlinks, lstat) and what scrub does with a link (leaves it, or removes it). Leaving a link to a credential file inside results is itself a leak channel when results are copied with -L or archived with dereference.",
        "Missing channels: (1) a file at the results root, outside any trial (Harbor's job-level log/config/result.json); (2) a dotfile in a dot-folder, e.g. <trial>/agent/.claude/session.jsonl; (3) Harbor's <trial>/exception.txt traceback (WF-98 F-01 names exception text, not only the result.json field); (4) a trial whose result.json is not JSON or whose build fails: write must still scrub every file, so the scrub cannot sit after a build that raises (an error-path channel); (5) a read-only file (mode 0444): either it is scrubbed or write raises naming it, never a silent skip; (6) the value straddling a read-chunk boundary in a file larger than the chunk, if scrub streams; (7) a symlinked directory pointing outside (AC-07 covers only a file link).",
        "With environ = {CLAUDE_CODE_OAUTH_TOKEN: <token>}, if <token> has the sk-ant- format, TOKEN_FORMATS alone scrubs it. The channel test then does not prove the environ path reaches each channel, and vice versa. State that <token> is a non-format value (TOKEN_FORMATS is covered by AC-06), or run each channel row once per mechanism.",
        "Then should also assert that records.jsonl is still a valid line per trial after the scrub, so a scrub that truncates or corrupts the file cannot pass by removing the value."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add Examples rows for channels (1) to (5) and (7), and (6) if streaming. Fix the token as a value outside TOKEN_FORMATS. Define the checker as os.walk(followlinks=False) over regular files (lstat), and add 'and every symlink under results still points where it did, or is removed' (pick one). Add a Then that records.jsonl parses with one JSON object per trial.",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "SECRET_VARS has three names. ANTHROPIC_AUTH_TOKEN is never exercised, so dropping it from the tuple would leave every test green (deletion-insensitive).",
        "Edge cases with no row: one secret is a substring of another (replacement order: the longer must be redacted whole); a value with a trailing newline or surrounding spaces in environ; an empty value (secrets() must drop it, or every byte boundary matches)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Title 'Every auth variable is scrubbed'. Set all three SECRET_VARS with non-format values; Then none of the three appears. Add rows: overlapping secrets ('abcd1234' and 'abcd1234efgh') → no fragment of the longer remains; ANTHROPIC_AUTH_TOKEN='' → write succeeds and the files are unchanged byte for byte.",
      "testable": false
    },
    {
      "ac": "AC-06",
      "issues": [
        "Optional: a boundary row (sk-ant- followed by 19 characters is left unchanged) pins the {20,} quantifier."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Then covers only the outside file. It does not say what happens to the link under results; see AC-04. A link that is kept still exposes the outside file to anyone who copies the results with dereference.",
        "Only a file link is covered. A symlinked directory pointing outside is a separate walk path (os.walk followlinks, or Path.rglob behaviour on 3.11) and needs its own row."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples: file link; directory link. Then: the outside file is unchanged byte for byte (read from outside) AND <the decided rule for the link>.",
      "testable": false
    },
    {
      "ac": "AC-08",
      "issues": [
        "The seam line claims load_script raises ScriptError naming the entry for a non-boolean `expected`, but no Then asserts it. The error branch is untested.",
        "Default false is not asserted (an entry without `expected` is not counted)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add Examples rows. (1) human.toml with `expected = \"yes\"` on entry 2: load_script raises ScriptError and str(exc) contains 'entry 2' and 'expected'. (2) A third entry without `expected` that no answer names: expected_missed is still 1.",
      "testable": false
    },
    {
      "ac": "AC-09",
      "issues": [
        "'A record the parser cannot read' is defined only by example. A human_pause with no `id` is a valid JSON object, so the rule must say which shapes are unreadable: missing `type`, missing `ticket`, a timed type missing `at`, a human_pause missing `id`, a resolution missing `detail.ref`? Without the rule the count of 3 is arbitrary and an implementation can satisfy it by special-casing.",
        "'the measures count the three readable records only' needs the three records' types and the expected measure values.",
        "The WF-99 FU-4 case 'a store the parser cannot read', the whole store, has no row. With records = 0 and unreadable > 0, are the signal measures null with a reason (as the missing rule suggests) or real zeros?"
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "State the unreadable rule as a list in the AC. Name the three readable records (e.g. gate_failure, gate_failure, compaction → gate_failures = 2, compactions = 1). Add a row: a store of only non-JSON lines → store = {records: 0, unreadable: N}, and every signal measure null with a reason.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No AC proves the written records.jsonl is accepted by compare. Extra keys, null fingerprint fields and dynamic minutes_<phase> keys must not raise InvalidMeasure or KeyError in compare.compare. WF-96 FU-2 asks for build to compare's format.",
      "suggested_name": "test_written_records_load_into_compare",
      "target": "bench/record.py::write (contract with bench/compare.py)"
    },
    {
      "blocking": true,
      "missing": "The store copy, success and `cat` failure, is not an AC Then (see AC-01). The scope sweep also notes that one more exec after the human can break WF-98/99 tests that read the last exec.",
      "suggested_name": "test_model_run_copies_store_to_logs_dir / test_model_run_writes_no_store_when_cat_fails",
      "target": "bench/harness_trial.py::run (model mode store copy)"
    },
    {
      "blocking": true,
      "missing": "No AC on a trial whose build fails (malformed result.json). The other trials' records must still be written and the scrub must still run over every file.",
      "suggested_name": "test_write_scrubs_all_files_when_a_trial_result_is_malformed",
      "target": "bench/record.py::write (build failure path)"
    },
    {
      "blocking": true,
      "missing": "The FAILED (failures, errors, skipped) arithmetic and the Ran 0 tests case have no AC.",
      "suggested_name": "test_tests_passed_from_failed_summary",
      "target": "bench/record.py::build tests_passed"
    },
    {
      "blocking": true,
      "missing": "The ANTHROPIC_AUTH_TOKEN entry of SECRET_VARS and empty-value filtering are unexercised.",
      "suggested_name": "test_every_secret_var_is_scrubbed",
      "target": "bench/record.py::secrets"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_record_support.py (in allowed_paths).",
      "requirement": "Trial-folder fixture builder (result.json, agent/harness.json, agent/signals.jsonl, verifier/test-stdout.txt, task_dir/human.toml) with per-field overrides and omissions for AC-03's rows",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_record_support.py; build from the raw shape in template/.harness/bin/core/records/signals.py emit, not from load()'s folded `resolved` field, since the store copy is raw.",
      "requirement": "Signal record factory producing raw store lines (id, at, type, ticket, detail) for every counted type plus resolution records",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_record_support.py; it must not call record.scrub.",
      "requirement": "Byte-level results-tree checker that walks without following links and reads every regular file as bytes (outside observation for AC-04/05/06/07)",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_harness_support.py RecordingEnv exists; check it can answer a specific command after the human's own `cat` calls. That file is not in allowed_paths: amend, or add the fake to bench_record_support.py.",
      "requirement": "RecordingEnv that can script the `cat /app/work/signals/signals.jsonl` result after drive (success and non-zero)",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md defines no item ids, so none is missing. The handoff's 'S-01' label is the ticket's own, not a checklist id.",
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

### 2026-12-11T17:26:45+00:00 — tdd-reviewer <!-- agent-json:9592533df1 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The ticket filter drops every real resolution record. `h signal resolve` writes the `resolution` with ticket \"-\" (template/.harness/bin/core/records/signals.py:176: `emit(cfg, \"resolution\", \"-\", ...)`). The rule 'Signal measures read only records of ticket BENCH-1' (handoff line 69) therefore filters out every resolution in a real store, so scope_blocks_amended would always be 0 and pause_minutes always 0 in a real trial. A fixture that writes its resolutions with ticket BENCH-1 passes AC-01 and hides the defect.",
        "Everything else in revision 2's AC-01 checks out against the code: minutes_red 3.0 and minutes_green 7.0 from the phase records, six missing phase keys, review_findings 5 from the integer `detail.findings` (review.py:391), and guard_refusals 2 from `detail.reason` (guard.py:274)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Rule: resolutions are joined to BENCH-1 records by `detail.ref`, whatever their ticket; only the referenced record's ticket filters. In AC-01's fixture, write both resolutions (the amended block and the answered pause) with ticket \"-\", as the store does. Add a resolution with ticket \"-\" that references a BENCH-2 pause; it must not count. Also name the field: 'scope_block `detail.reason`'.",
      "testable": false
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
      "issues": [
        "Non-blocking: no row for a phase name outside PHASES (set_phase accepts any string, state.py:413), or for a phase entered twice ('summed'). Rows would pin 'ignored' and 'summed'."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Optional rows: phases red→green→red→green → minutes_red is the sum of both stints; a phase record to 'custom' → no key and no error.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The seam promises two behaviours no Then asserts: 'a read-only file is made writable for the rewrite and its mode restored', and 'a file that cannot be rewritten raises ScrubError naming it'. The read-only row checks only that V is gone. An implementation that leaves the file at 0644 passes, and nothing pins ScrubError (deletion-insensitive).",
        "The read-only row proves nothing when the tests run as root: root writes 0444 files anyway, so an implementation that skips chmod passes. The test needs to skip or assert os.geteuid() != 0, or the row needs another way to be meaningful."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add to the Then: 'and the read-only file's mode is still 0444 (os.lstat)'. For ScrubError: add a row with a reachable failure (e.g. a read-only file inside a 0555 folder, if the rewrite uses replace; or whatever the plan's rewrite cannot do) → write raises ScrubError whose text names the path. Otherwise drop the ScrubError clause from the seam. Mark the permission rows skipUnless(os.geteuid() != 0) and say so in the AC.",
      "testable": false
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
      "issues": [
        "Non-blocking: the text around the 19-character string must not be token characters, or the regex will extend the match. State the delimiters, e.g. a space on each side."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Non-blocking: the seam says every link is removed, including a link that points inside the results folder; no row covers it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Optional row: a link to a file inside results → the link is gone and its target is scrubbed.",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "The unreadable rule has six clauses; the rows exercise three (not JSON, not an object, human_pause with no id). 'no string type', 'no string ticket' and 'resolution with no detail.ref' have no row, so deleting any of them leaves every test green. 'Blank lines are neither' is also unpinned.",
        "The rule for row 2 is not written in the rule paragraph. What makes every signal measure missing: records == 0 and unreadable > 0? And a present but empty store (records 0, unreadable 0) has no row; it should give real-zero counts and context_tokens_max missing."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Extend row 1 with a record with no `type`, one with `ticket: 5`, a resolution with no detail.ref, and a blank line → store {records 3, unreadable 6}. State the rule: 'records == 0 and unreadable > 0 → every signal measure missing, reason names the unreadable store'. Add a row: an empty store file → store {0, 0}, counts 0, context_tokens_max missing.",
      "testable": false
    },
    {
      "ac": "AC-10",
      "issues": [
        "Writable as specified. RecordingEnv answers by first substring match (tests/bench_harness_support.py:72). The absolute `cat /app/work/signals/signals.jsonl` does not contain drive's relative `cat work/signals/signals.jsonl` (simulated_human.py:146), so the script entry must use the '/app/work/signals' substring for the two to stay distinct. Note this in the plan."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-11",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No test feeds resolutions with ticket \"-\" as the real store writes them (signals.py:176). scope_blocks_amended and pause_minutes are deletion-insensitive to a ticket filter that drops them.",
      "suggested_name": "test_resolutions_with_no_ticket_join_by_ref",
      "target": "bench/record.py::build (resolution join)"
    },
    {
      "blocking": true,
      "missing": "Stated behaviour with no Then; vacuous under root.",
      "suggested_name": "test_scrub_restores_read_only_mode / test_scrub_raises_naming_unwritable_file",
      "target": "bench/record.py::scrub (read-only mode restore, ScrubError)"
    },
    {
      "blocking": true,
      "missing": "The type, ticket and resolution-ref clauses and the blank-line rule have no row.",
      "suggested_name": "test_every_unreadable_shape_is_counted",
      "target": "bench/record.py::build (unreadable rule clauses)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned in tests/bench_record_support.py (in allowed_paths). The factory must write resolutions with ticket \"-\".",
      "requirement": "Trial-folder builder, raw store-record factory, byte-level walker that never calls scrub",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_harness_support.py:61; imported, not edited.",
      "requirement": "RecordingEnv scripting the absolute store cat",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md defines no item ids; nothing missing.",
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

### 2026-12-11T17:27:26+00:00 — tdd-reviewer <!-- agent-json:5b4e718e86 -->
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
        "Non-blocking: the seam says 'any other OSError propagates', but no row checks it. A try/except that skips a file would pass every test. The claim is the default Python behaviour and is hard to trigger as a fixture, so accept it for now and give it a G2 review note."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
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
      "issues": [
        "Wording only: the Given says each link points 'outside it', but row 3 points inside. Change it to 'a symbolic link under the results folder, per row'."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-11",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "No row makes the rewrite fail. Check at G2 by reading the code: no except clause may swallow an OSError around the rewrite.",
      "suggested_name": "test_scrub_propagates_rewrite_failure",
      "target": "bench/record.py::scrub (OSError propagation)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned in tests/bench_record_support.py, which is in allowed_paths. Built in RED, so this does not block the plan.",
      "requirement": "Trial-folder builder with overrides, raw store-record factory (resolutions with ticket \"-\"), byte-level results walker that never calls scrub",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_harness_support.py:61; imported, not edited.",
      "requirement": "RecordingEnv scripting the absolute store cat",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md defines no item ids; nothing missing.",
      "requirement": "Scope sweep",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T17:33:53+00:00 — architecture-reviewer <!-- agent-json:c0ed96faf6 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "NFR-91-02 (no credential in results): the plan scrubs the whole results folder after records.jsonl is written. It covers every channel AC-04 lists, the built record included, and removes links instead of following them. Structurally this meets the obligation.",
    "Committed data (ADR-0007 'Relevant data is committed ... after a scan for credentials and personal paths'; NFR-91-03 and NFR-91-09): records.jsonl is one of the committed artifacts. Its `error` field (exception_info.exception_message) and the trial's raw files can hold home paths or the OS username, and scrub() does not cover those (by design: that is NFR-91-09's later scan). Until that scan exists, records.jsonl must not be committed. WF-101 or the scan ticket has to own this.",
    "R-02 (nothing from private/): nothing in the plan touches private/. The fixtures should keep generic labels (machine 'box', model 'm')."
  ],
  "findings": [
    {
      "dimension": "single-responsibility",
      "evidence": "The plan puts two unrelated responsibilities in one module, bench/record.py (allowed_paths line 263: 'the builder and the scrubber'; layout lines 320-335). The first is the trial-record builder: Harbor result.json, harness.json, human.toml and signal-store parsing into compare's measures. It changes when Harbor's format or the signal vocabulary changes. The second is the credential definitions and the in-place tree redaction: SECRET_VARS, TOKEN_FORMATS, REDACTED, secrets(), scrub(). That part changes when the auth variables or token formats change. The PRD already names a second consumer of the credential definitions: the NFR-91-09 pre-commit scan (work/prd/91-benchmark-v0.md:128, :148) checks the run's token values and known token formats. As planned, that scan would have to import record.py, and through it simulated_human and all the Harbor parsing, just to reach SECRET_VARS and TOKEN_FORMATS. The other way out is a second copy of the token regex, and two copies of a security pattern drift apart. The PRD also scopes the security review to 'the scrubber ... and the privacy scan' (91-benchmark-v0.md:171). With the scrubber inside the builder, the reviewed unit has no boundary of its own.",
      "location": "work/handoffs/harness/WF-100-bench-trial-record.md:330",
      "remediation": "Move SECRET_VARS, TOKEN_FORMATS, REDACTED, secrets() and scrub() into a separate stdlib-only bench module, e.g. bench/scrub.py or bench/credentials.py, that imports nothing from bench. It owns the credential definitions. NFR-91-09's scan later adds its detect-only function beside them, reusing secrets() and TOKEN_FORMATS. record.py keeps build(). write() stays in record.py and composes build plus the new module's scrub(), so the dependency runs record -> scrub module and never back. This needs one scope amendment (`h state amend`) to add the new path to allowed_paths and point the seams of AC-05, AC-06 and AC-07 at it. No AC changes otherwise, and AC-04 stays on write().",
      "severity": "MAJOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "simulated_human owns the store location (STORE = 'work/signals/signals.jsonl', APP = '/app', lines 42-43). The AC-10 plan has harness_trial.py hard-code a second literal, '/app/work/signals/signals.jsonl' (handoff line 299). harness_trial already imports simulated_human (bench/harness_trial.py:37), so the store path would then live in two modules.",
      "location": "bench/simulated_human.py:42",
      "remediation": "Build the absolute path in harness_trial from simulated_human.APP and simulated_human.STORE, so simulated_human stays the one owner of where the store lives. The resulting string is unchanged, so AC-10's substring keying still holds.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The plan defines TICKET = 'BENCH-1' in record.py, which would be its third definition after bench/harness_trial.py:41 and bench/simulated_human.py:40. record.py already imports bench.simulated_human for load_script.",
      "location": "work/handoffs/harness/WF-100-bench-trial-record.md:321",
      "remediation": "Take the trial's ticket id from simulated_human.TICKET (already a dependency) instead of declaring another constant. That way the ticket that drive answers for and the ticket the record filters on cannot diverge.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Dependency direction is acceptable. record -> simulated_human (load_script) is a one-way, stdlib-only edge with no cycle. Nothing imports record.py yet. record.py does not import compare.py, even though compare.py owns the record format. That two-sided format is held only by the AC-11 contract test (compare.main reads what write produces). I accept this as intended (WF-96 FU-2), but record.MEASURES and compare.HIGHER_IS_BETTER (bench/compare.py:24) can drift without a test failing. One example is a new 'higher is better' measure such as `expected_missed` direction, which is decided only in compare.",
    "The harness_trial change fits that module: copying the store out of the container is a trial step, done through env.exec, with the harness unmodified (ADR-0007, NFR-91-04). Placement: if simulated_human.drive raises an exception it does not catch (for example env.exec raising inside _status or _records, bench/simulated_human.py:160-166), the store copy after it never runs and the trial loses its signal measures. Whether the copy belongs in a finally block is a behaviour question for GREEN or G2, not a structural one.",
    "The simulated_human Entry change fits: simulated_human owns the human.toml format and its validation (load_script, bench/simulated_human.py:74-106). Adding `expected` there, and having record.py reuse load_script rather than parse human.toml a second time, keeps a single parser.",
    "Scope check: all planned files are inside the ticket's allowed_paths (work/tickets/WF-100.md:11). If the scrubber split above is accepted, the new module's path needs an amendment.",
    "ADR-0005 and ADR-0006 govern template/.harness/bin and do not apply to bench/. No linter in the gates checks bench/ import direction, so these judgements rest on the plan text and the handed-in map, not on a diff."
  ],
  "verdict": "REVISE"
}
```

### 2026-12-11T17:34:40+00:00 — architecture-reviewer <!-- agent-json:2349a24d16 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "NFR-91-02: bench/scrub.py (handoff lines 297-300, 328-329, 340-346) is now a separate unit with no bench imports, so the security reviewer can review it on its own boundary (PRD 91-benchmark-v0.md:171). write() still scrubs the whole results folder after records.jsonl is written, so the obligation still holds.",
    "NFR-91-09 / ADR-0007 committed data: until the pre-commit scan exists, records.jsonl (its `error` field) can hold home paths or the OS username. The coordinator has accepted this as a follow-up for WF-101 or the scan ticket, to be recorded at close. That follow-up must be in place before any records.jsonl is committed.",
    "R-02: nothing in the revised plan touches private/."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "Under the module-view entry, the plan changes the bench row to name only `record.py` (lines 270-271, 311-312, 371-372). bench/scrub.py is a new module with its own responsibility, and NFR-91-09's scan will build on it. Left out of the row, the generated docs/architecture-implementation.md would not show it, even though the bench row lists every other bench module (tools/module_view.py:54-59).",
      "location": "work/handoffs/harness/WF-100-bench-trial-record.md:270",
      "remediation": "Have the bench row in tools/module_view.py name both modules: `record.py` builds a trial's record, and `scrub.py` holds the credential definitions and the results scrubber. Then regenerate docs/architecture-implementation.md. Both paths are already in allowed_paths.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Parts of the approved spec still describe the old structure. The Acceptance-criteria preamble (handoff lines 22-37; work/tickets/WF-100.md:33-48) puts every seam, `scrub` and `secrets` included, 'in a new module `bench/record.py`'. The allowed_paths list still calls record.py 'the builder and the scrubber' (handoff line 263). The Impact Analysis 'Changed' entry still describes a hard-coded `/app/work/signals/signals.jsonl` exec 'after `drive`' (lines 307-308), while the Plan builds the path from simulated_human.APP and STORE and runs the copy in a `finally` (lines 365-367). If RED and G2 read the AC text, they will look for `record.scrub` and `record.secrets`.",
      "location": "work/handoffs/harness/WF-100-bench-trial-record.md:22",
      "remediation": "Correct the seam preamble in both the ticket and the handoff: `scrub`, `secrets`, `SECRET_VARS` and `TOKEN_FORMATS` live in `bench/scrub.py`, and `build` and `write` live in `bench/record.py`. Update line 263 and the Impact 'Changed' entry to match the Plan. No AC's Given/When/Then changes.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Earlier findings checked against the revision. The MAJOR (scrubber split) is resolved: bench/scrub.py is stdlib-only and imports nothing from bench, and record.write composes build with scrub.scrub. Dependencies now run record -> scrub and record -> simulated_human, with no back edges and no cycle (handoff lines 297-305, 345-346). The MINOR on the store path is resolved in the Plan (lines 365-367). The MINOR on the ticket id is resolved: it comes from simulated_human.TICKET (line 332).",
    "Scope: the amendment for bench/scrub.py appears in the handoff ('allowed_paths amendments', line 897; line 269). It is not in the ticket front matter (work/tickets/WF-100.md:11). I assume `h state amend` records it in the run state that `h scopecheck` reads. If scopecheck reads the front matter instead, G0-scope will refuse bench/scrub.py.",
    "The `finally` around drive copies the store and then lets drive's exception propagate, so in that case harness.json gets no `human` key. build already treats a missing `human` as missing measures (AC-03), so the result stays consistent. This is a behaviour point for GREEN, not a structural one.",
    "record.MEASURES and compare.HIGHER_IS_BETTER (bench/compare.py:24) can still drift apart with no test failing. AC-11 checks only that compare loads the records and produces a row per measure, not which direction each measure counts as better. Not a defect in this plan.",
    "ADR-0005 and ADR-0006 do not govern bench/. No gate linter checks bench/ imports, so these judgements rest on the plan text and the dependency map I was given."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T17:39:33+00:00 — tdd-reviewer <!-- agent-json:0df61c2915 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "RED helper defect (hermeticity, minor): the task folder is created at self.results.parent / (self.results.name + '-task'). That is a sibling of the tmpdir, not inside it, so no cleanup removes it, and every run leaves a /tmp/wf100-results-*-task/taskx folder behind. It does not change the outcome, because the name is unique per run.",
      "suggested_name": "use task(tmpdir(self)) as test_bench_record_ac05/ac06 do",
      "target": "tests/test_bench_record_ac04.py:62"
    },
    {
      "blocking": false,
      "missing": "Possible vacuous pass: holding(results, V) == [] is also true for a scrubber that deletes or truncates every file holding V, not only one that rewrites them. In AC-04, only records.jsonl's presence (line 78) and the read-only file (line 83) are checked after write. The other channels (transcript, env dump, dotfile, not-UTF-8 file, the deep file) are never checked to still exist with their surrounding bytes and a [REDACTED] marker. AC-06 checks the surrounding text, but only for one log.",
      "suggested_name": "test_every_channel_is_rewritten_not_removed (each channel path is still a regular file and contains b'[REDACTED]')",
      "target": "tests/test_bench_record_ac04.py:70, tests/test_bench_record_ac05.py:24"
    },
    {
      "blocking": false,
      "missing": "Weaker than the AC: 'unreadable' is checked once in the joined text of all reasons, so a single measure's reason satisfies it. AC-09 row 2 asks for every signal measure to be missing with a reason naming the unreadable store.",
      "suggested_name": "check each record['missing'][m] for m in SIGNAL_MEASURES in its own assertion",
      "target": "tests/test_bench_record_ac09.py:41"
    },
    {
      "blocking": false,
      "missing": "The test takes the measure names from the written record itself. A builder that left measures out would shrink the set of rows checked, and the test would still pass. AC-01 pins the key set, so this is covered elsewhere, but AC-11 on its own does not prove 'a row for every measure name'.",
      "suggested_name": "iterate over bench_record_support.EXPECTED keys instead of the record's own keys",
      "target": "tests/test_bench_record_ac11.py:31"
    }
  ],
  "infrastructure": [
    {
      "notes": "Checked against each measure's rule. BENCH-1: gate 2, ac_iteration 3, escape/compaction/abort/status_override 1 each. Out-of-scope blocks a.py (with an 'amended' resolution, ticket '-', ref = a.py's id) and b.py, so amended 1 and drift 1. foundation+harness give 2. Published reviews 2+3 = 5, blocked excluded. Pauses at 10:00/10:02, p1 resolved 10:05, so pause_minutes 5.0 and human_pauses 2. context 100/300, max 300. Phase records to red 10:00, green 10:03, g2 10:10 give red 3.0, green 7.0 and six phases missing. AC-01 test_identity asserts exactly those six keys in missing. tests_passed for the FAILED row is (6-1-1-1)/6 = 0.5. The BENCH-2 noise catches the usual mistakes. Its pause ids differ (p1BENCH-2), and its 60-minute resolution would make pause_minutes 65. Its context 1999 would raise context_tokens_max. Its g2→close pair at 10:40 would set minutes_g2. Its amended resolution would make scope_blocks_amended 2. BENCH-1 phase records come before BENCH-2's in the store, so a parser that takes the next phase record across tickets also gives a wrong minutes_g2. All lines are readable (resolutions have detail.ref, pauses have string ids), so store.records = len(full_store()) holds.",
      "requirement": "AC-01 store fixture matching hand-computed EXPECTED (tests/bench_record_support.py:89-118, 183-191)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_record_support.py:207-226. Uses os.walk(followlinks=False) and os.lstat and records links separately. AC-04/05/06/07 use it. AC-07 also reads outside targets directly.",
      "requirement": "Byte-level outside observation that never calls scrub (walk_bytes/holding)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py:61-76 answers by first substring. The commands harness_trial.run issues today (bench/harness_trial.py:190-221, simulated_human.py:146 'cat work/signals/signals.jsonl' with cwd=/app, :161, :207) do not contain '/app/work/signals', so only the new copy can match. test_no_store_no_file also asserts the cat happened (line 29), so the exit-1 row cannot pass by never reading the store.",
      "requirement": "AC-10 RecordingEnv script keyed on /app/work/signals",
      "status": "EXISTS"
    },
    {
      "notes": "'questions = \"x\"' is refused by load_script today (bench/simulated_human.py:88-89). In NOT_BOOL the replace target 'answer = \"B\"\\nexpected = true' matches HUMAN_TOML lines 67-68 exactly, so entry 2 really gets expected = \"yes\". The error text 'human.toml: entry 2: …' (simulated_human.py:92) will contain 'entry 2'.",
      "requirement": "AC-03/AC-08 rejected human.toml fixtures",
      "status": "EXISTS"
    },
    {
      "notes": "Each of tests/test_bench_record_ac01.py … ac11.py carries exactly its own tag in the module docstring. No file carries two ACs.",
      "requirement": "Per-file AC tags (one AC per file, [ac] tag '@ac(WF-100:AC-NN)')",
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

### 2026-12-11T17:45:31+00:00 — architecture-reviewer <!-- agent-json:cc2634ff9f -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "NFR-91-02 / ADR-0007 'committed after a scan for credentials': the credential definitions (SECRET_VARS, TOKEN_FORMATS, REDACTED) live in bench/scrub.py:19-21, a stdlib-only module that imports nothing from bench (bench/scrub.py:14-17). NFR-91-09's detect-only scan can reuse them, as the plan review asked. record.write runs the scrub after records.jsonl is written (bench/record.py:300-302), so the built record, including the `error` channel, is covered.",
    "G2 note from the plan review is honored: scrub has no `except` around the rewrite (bench/scrub.py:48-61), so an OSError propagates. Links are removed in a first pass with os.walk(followlinks=False) and lstat/S_ISLNK (bench/scrub.py:42-46), before any file is rewritten.",
    "R-02: no private/ content or project naming seen in the changed files. R-01 and R-03 do not reach bench/ (ADR-0005 governs template/ only; no guard, scope rule or hook is touched)."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "harness_trial.py still defines its own `TICKET = \"BENCH-1\"` (line 42) and `APP = \"/app\"` (line 43). These copy simulated_human.py:40 and :43. The new record.py:28 filters the store on `simulated_human.TICKET`, but the ticket the trial actually uploads and drives comes from harness_trial's copy (harness_trial.py:214, :236). The copies predate this diff, but the new reader now depends on the two staying equal. If they drift, every signal measure silently counts 0 instead of being reported missing. The plan named simulated_human as the one owner of APP/STORE/TICKET, and _copy_store (harness_trial.py:161) follows it. The trial setup does not.",
      "location": "bench/harness_trial.py:42",
      "remediation": "Make simulated_human the single definition. harness_trial should take TICKET and APP from it instead of redefining them, so the ticket the trial creates, the ticket the human drives and the ticket the record filters on are one value. This can go to a follow-up if it is out of this ticket's scope.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Scope check: I am read-only and could not run `git diff`. I checked only the files named in the invocation. All of them are in the ticket's allowed_paths (bench/record.py, bench/scrub.py by amendment `arch-split`, bench/harness_trial.py, bench/simulated_human.py, tools/module_view.py, docs/architecture-implementation.md). Any other file changed on the branch was not checked; `h scopecheck` is the authority here.",
    "bench/harness_trial.py:234-238: `_copy_store` runs in a `finally` with no guard of its own. If `drive` raises and the `cat` exec also raises (for example, the container is gone), the copy error replaces drive's exception as the one raised (drive's survives only as __context__). If `drive` succeeds and the copy raises, `_record` at line 239 never runs, so harness.json loses the `human` block. Both are failure-path behaviours of the plan's 'finally around drive', not boundary breaks. Whether the copy should be best-effort is a design choice for the author.",
    "Import direction in bench/ (no linter in [gates] covers bench/): the direct evidence matches the plan and the given map. record.py imports only bench.scrub and bench.simulated_human (bench/record.py:25-26). scrub.py imports nothing from bench. compare.py stays self-contained (bench/compare.py:11-19), so record.py writes compare's format without importing it. harbor stays confined to harbor_agents/.",
    "The architecture-implementation.md bench row (line 20) names record.py and scrub.py, matching tools/module_view.py:54-60. I did not run `module_view --check` to confirm the generated file matches byte for byte."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T17:47:21+00:00 — security-reviewer <!-- agent-json:af51b12e0b -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "any host file the benchmark user can write, including the user's own credential stores (for example ~/.claude/.credentials.json holding CLAUDE_CODE_OAUTH_TOKEN)",
      "dimension": "isolation",
      "evidence": "_copy_store writes the store to the host with `(logs_dir / \"signals.jsonl\").write_bytes(...)`, which follows a symlink at that path. logs_dir is Harbor's trial agent_dir (harbor/trial/trial.py:1380 `logs_dir=self.paths.agent_dir`), and Harbor's Docker environment (mounted=True, docker/docker.py:390) bind-mounts that directory into the container at /logs/agent (harbor/environments/base.py:316-319). The model under test runs as root with a permissive mode, so it can create `/logs/agent/signals.jsonl -> /home/<user>/.bashrc` (or any absolute host path) before the `finally` at harness_trial.py:237-238 runs. The host then resolves the link on the host and writes the store's bytes, which the agent controls through `cat /app/work/signals/signals.jsonl`, into that host file. That is a write from inside the sandbox to the host. From there the agent can run code on the host, which holds the credentials NFR-91-02 protects. scrub's link removal (scrub.py:42-46) runs later in record.write and does not stop this, because the write happens during the trial. The pre-existing `_record` at harness_trial.py:172 (`harness.json`, written again at 221 and 239 after the agent has run) has the same pattern and should be fixed with it.",
      "location": "bench/harness_trial.py:166",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Never open a path in the mounted agent dir for writing by name. Write to a temp file created with tempfile.mkstemp(dir=logs_dir) (O_EXCL, so it never follows a link), then call os.replace(tmp, logs_dir / 'signals.jsonl'). rename replaces a link at the destination and does not follow it. Do the same in _record. Add an AC-10 test row: logs_dir/signals.jsonl (and harness.json) planted as a symlink to an outside file, then after run() the outside file is unchanged byte for byte and signals.jsonl is a regular file.",
      "severity": "P1"
    },
    {
      "data_at_risk": "ANTHROPIC_API_KEY, CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_AUTH_TOKEN values; sk-ant-* tokens",
      "dimension": "data-protection",
      "evidence": "Both walks call `os.walk(folder, followlinks=False)` with no onerror (lines 42 and 48). By default os.walk ignores scandir errors, so it silently skips any directory it cannot list: links inside that directory are not removed and files inside it are not redacted. The docstring at scrub.py:39 promises 'An OSError propagates: a file that cannot be scrubbed fails the write, never is skipped', and this breaks that promise. It is a realistic case: the container runs as root and writes into the bind-mounted agent dir, so a root-owned 0700 directory (for example a tool's dot-folder) is unreadable to the host user, and its files can keep a token while write() returns successfully.",
      "location": "bench/scrub.py:42",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "Pass an onerror that re-raises (`def _raise(e): raise e`) to both os.walk calls. Add an AC-04 row: a directory under results with mode 0o000 holding V, where write raises OSError naming the path (skipped under root, like the read-only row).",
      "severity": "P2"
    },
    {
      "data_at_risk": "SECRET_VARS values; sk-ant-* tokens",
      "dimension": "data-protection",
      "evidence": "scrub only rewrites file contents. It never checks file or directory names (scrub.py:43-61), and AC-04's channel table has no name row. The agent dir is writable from inside the container (see the P1 finding), so a file or directory named after a token (for example a tool's cache key, or anything the agent creates) stays in results unredacted. NFR-91-02 says results 'never contain a credential' and that values are scrubbed 'from everything written to results', and names are written to results too.",
      "location": "bench/scrub.py:43",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "In the walk, test os.fsencode(name) against the values and TOKEN_FORMATS, and either rename the entry (deepest first) to a redacted name or raise naming its parent. Add an AC-04 row with a file and a directory whose names hold V and an sk-ant- token.",
      "severity": "P2"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "scrub checks a path with lstat (line 51), then read_bytes (54), os.chmod (58, 60) and write_bytes (59) open it again by name, and all of those follow links. If anything can write into results during the scrub, a regular file swapped for a link between the lstat and the write makes scrub chmod and overwrite the link's target outside the folder. For example, a concurrent trial's container still bind-mounted to a trial dir under the same results folder could do this. Writing in place also rewrites a hard-linked inode (st_nlink > 1) shared with a file outside results. Today nothing calls write() while containers run (WF-101 will), so this is a note.",
      "location": "bench/scrub.py:51",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Read with os.open(path, O_RDONLY | O_NOFOLLOW) and fstat the descriptor (it must be S_ISREG). Write the clean bytes to mkstemp in the same directory, fchmod it to the original mode, and os.replace it onto the path. That follows no link, cannot touch a hard-linked outside inode, and keeps 0444 without making the original writable. Document in write() that it must be called only after every trial's environment is stopped.",
      "severity": "P3"
    },
    {
      "data_at_risk": "the `error` field of records.jsonl",
      "dimension": "data-protection",
      "evidence": "write() writes records.jsonl, including the raw `error` (Harbor's exception_message), to its final path before scrubbing (line 301, then 302). If scrub raises, which it is meant to do for an unreadable file, records.jsonl and every file not yet visited stay on disk unredacted. The run fails loudly, but the unscrubbed artifact is left in the folder that later gets committed (NFR-91-03).",
      "location": "bench/record.py:301",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Redact the record lines in memory (scrub._redact over the encoded lines, or a public redact_bytes) before writing records.jsonl. On a scrub failure, rename or mark the results folder as not committable, for example with a sentinel file the pre-commit scan refuses.",
      "severity": "P3"
    },
    {
      "data_at_risk": "SECRET_VARS values",
      "dimension": "data-protection",
      "evidence": "_redact matches only the raw UTF-8 bytes of each value and the plain sk-ant- format. It misses: JSON-escaped forms (a value with non-ASCII, quote or backslash characters is written as \\uXXXX or \\\" by json.dumps); base64 or UTF-16 encodings; a token split by line wrapping or ANSI escape codes in a terminal transcript (the regex catches the first 20+ characters and leaves the tail); and a value shorter than any useful length. In the other direction, a short or common value (for example a dummy ANTHROPIC_API_KEY of '1' or 'true') is replaced everywhere and silently corrupts records.jsonl and compare's input. Real Anthropic tokens are ASCII [A-Za-z0-9_-], so the risk of a miss is low.",
      "location": "bench/scrub.py:30",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "Also redact the json.dumps-escaped form of each value. Refuse (raise) a secret value shorter than, say, 16 characters instead of redacting it everywhere. Record the encoding gaps (base64, UTF-16, wrapped tails) for NFR-91-09's pre-commit scan.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "BLOCK"
}
```

### 2026-12-11T17:48:11+00:00 — tdd-reviewer <!-- agent-json:51e1d41cb5 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The plan-review G2 note on swallowed OSErrors fails here, though not through an `except` in the code. There is no `except` around the rewrite: read_bytes, chmod and write_bytes at scrub.py:54-60 all propagate. But `os.walk(folder, followlinks=False)` is called with no `onerror`, and by default os.walk silently ignores the OSError from listing a directory. A directory under the results folder that the user cannot list (e.g. a root-owned 0700 `agent/.claude/` copied out of the container) is skipped without a sound. Its files keep the credential and `write` returns as if it succeeded. That contradicts the seam's 'any other OSError propagates (the write fails loudly, never skips a file)'. No test reaches it. The tests' own outside observer, walk_bytes at tests/bench_record_support.py:210, has the same blind spot, so an absence check over such a tree would pass vacuously too. Fix: pass an onerror that re-raises in both walks (and in walk_bytes). The test must assert that the call raises, not that V is absent.",
      "suggested_name": "test_an_unlistable_folder_under_results_fails_the_write (skipUnless geteuid != 0; a 0o000 subfolder holding V; assertRaises(OSError) from write)",
      "target": "bench/scrub.py:42 and bench/scrub.py:48 (both os.walk calls)"
    },
    {
      "blocking": true,
      "missing": "`write` runs scrub only after every build has returned, so any raise in `build` leaves the results folder unscrubbed (the AC-04 security invariant). The only guard is 'build never raises on a trial's content', and the tests cover that only for JSONDecodeError (AC-03 and AC-04 row 13). Store content the agent under test controls can still make build raise: (a) a resolution whose detail.ref is a list or dict passes `_readable` (record.py:187 checks truthiness only), then `out[ref]` / `out.pop(ref)` at record.py:224-226 raise TypeError (unhashable); (b) a scope_block out_of_scope record whose `id` is a list raises TypeError at record.py:239 (`answers.get(r.get('id'))`); (c) a JSON integer of more than 4300 digits makes json.loads raise a plain ValueError, which neither record.py:86 nor record.py:203 catches (both catch only JSONDecodeError). Each case is deletion-insensitive in reverse: no test feeds it, so the 'never raises' claim and the scrub-always-runs property are unproven. Fix: require a string `detail.ref` (unreadable otherwise) and use `isinstance(r.get('id'), str)` before the lookup; catch ValueError/RecursionError in both loaders; and/or scrub in a `finally` in write.",
      "suggested_name": "test_a_store_line_with_a_non_string_ref_is_unreadable_and_build_does_not_raise; test_write_scrubs_even_when_a_record_cannot_be_built",
      "target": "bench/record.py:298-302 (write) with record.py:187, :222-226, :239, :85, :202 (build)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_record_ac10.py::StoreCopy stays green without the try/finally at harness_trial.py:234/237. In both rows drive returns normally, so making _copy_store a plain statement after drive changes no outcome. The seam states 'after the simulated human (in a finally)' and the plan says 'so a raising drive still leaves the store'.",
      "suggested_name": "test_the_store_is_copied_when_the_human_raises (script the resume or persona exec to make drive raise; assert err is not None and <logs>/signals.jsonl equals the cat stdout)",
      "target": "bench/harness_trial.py:234-238 (try/finally around simulated_human.drive)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: every fixture has reward 1.0, so replacing `reward == 1` with `True` keeps AC-01/AC-02/AC-03 green. No test shows reward 0.0 giving pass False (a value, not missing). This is the headline measure.",
      "suggested_name": "test_a_zero_reward_is_a_failed_pass_not_a_missing_one",
      "target": "bench/record.py:114 (pass)"
    },
    {
      "blocking": false,
      "missing": "Differs from the AC table with no test noticing. `re.findall(r'(\\w+)=(\\d+)', ...)` also matches unittest's 'expected failures=N' (as key 'failures'), and dict() keeps the last match. So 'FAILED (failures=1, expected failures=2)' counts 2 failures, and 'OK (expected failures=1)' counts a lost test. The table's `skipped=c after OK` form is also never exercised: the two AC-01 rows are bare OK and FAILED(...), so a mutant that parses counts only after FAILED stays green. Anchor the keys, e.g. `(?:^|, )(failures|errors|skipped)=(\\d+)`.",
      "suggested_name": "test_tests_passed_ignores_expected_failures_and_reads_skipped_after_ok",
      "target": "bench/record.py:144 (tests_passed counts)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the only resolution of an out_of_scope block in the fixture is 'amended', so dropping the `== 'amended'` comparison (any resolution counts as amended) keeps AC-01 green. The amended/drift split is not pinned against a non-'amended' resolution.",
      "suggested_name": "test_a_block_resolved_otherwise_than_amended_is_drift",
      "target": "bench/record.py:239 (scope_blocks_amended)"
    },
    {
      "blocking": false,
      "missing": "The rule here differs from the AC table and no test reaches the branch. The table says a pause is answered by 'a later non-blank resolution' and a block is amended if 'a resolution record' with resolution amended exists. The code keeps only the last non-blank resolution and lets a later blank one remove it (record.py:226). Deleting the else/pop, or the non-blank check, keeps every test green. Either state the reopen and last-wins rule in the AC or follow the table, then pin it with a row.",
      "suggested_name": "test_a_blank_resolution_after_an_answer_reopens_the_pause",
      "target": "bench/record.py:215-227 (_answers: last non-blank wins, blank reopens)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the blocked review_verdict fixture has no `findings`, so the `_number` filter alone already excludes it, and dropping `outcome == 'published'` keeps AC-01 green. The impact is low (review.py:384 writes blocked verdicts without findings), but the rule in the table is unpinned. Give the blocked fixture findings=7.",
      "suggested_name": "test_findings_of_a_blocked_review_are_not_counted",
      "target": "bench/record.py:246 (review_findings outcome filter)"
    },
    {
      "blocking": false,
      "missing": "The original mode is restored only if write_bytes succeeds. It is not in a `finally`, so a failed rewrite leaves the file u+w. The error still propagates as required, so this is non-blocking.",
      "suggested_name": "test_a_failed_rewrite_still_restores_the_mode",
      "target": "bench/scrub.py:58-60"
    }
  ],
  "deletion_answers_per_ac": {
    "AC-01": "Sensitive. Exact dict equality on measures, so removing the BENCH-1 filter fails every signal measure (BENCH-2 noise differs for gate_failures, ac_iterations, amended, pause 60 min, context 1999, phases). Joining resolutions by ref with ticket '-' is required for amended=1 and pause_minutes=5.0. Both stdout rows are pinned. Insensitive: pass `== 1` (gap above), the 'amended' text check (above) and the published filter (above).",
    "AC-02": "Sensitive. Deriving completed from reward, or hard-coding it, fails.",
    "AC-03": "Sensitive for every row. Each source's missing set, the fingerprint nulls and the unchanged others are compared to EXPECTED. pause_minutes 0 not None is pinned; summed stints are pinned (an overwrite gives 2.0). The `name in PHASES` filter at record.py:265 is insensitive, but the output keys come only from PHASES, so the AC's claim holds either way; no gap.",
    "AC-04": "Sensitive. V lies outside TOKEN_FORMATS, so dropping secrets()/environ from write fails. Dropping chmod u+w raises PermissionError (non-root); dropping the mode restore fails the lstat 0444 check; records.jsonl parse and count are checked. Blind spot: an unlistable folder (blocking gap above).",
    "AC-05": "Sensitive. Dropping ANTHROPIC_AUTH_TOKEN from SECRET_VARS, the strip, or the longest-first order (the EFGH5678 tail) each fails. The empty-value filter exists twice (secrets() and scrub.py:41), so deleting either one alone stays green, but the behaviour is protected.",
    "AC-06": "Sensitive. Changing {20,} to {19,} redacts SHORT; removing the format sub leaves OAT/API; the surrounding text is checked.",
    "AC-07": "Sensitive. followlinks=True or skipping dir links leaves linkdir, or rewrites the outside target that is read from outside.",
    "AC-08": "Sensitive. A default of True gives expected_missed 2; dropping the bool check makes assertRaises fail; build records the measure as missing.",
    "AC-09": "Sensitive for each of the six unreadable clauses (a deleted clause gives records 4 or a KeyError), for the blank-line skip (it would give unreadable 7), and for the whole-store rule.",
    "AC-10": "Sensitive for the copy and for 'no file on exit 1' (the exec is asserted to have happened). Insensitive for the finally (gap above).",
    "AC-11": "Sensitive. compare.main is a separate module; exit 0 and a row for each name are asserted."
  },
  "files": [
    "bench/scrub.py",
    "bench/record.py",
    "bench/harness_trial.py",
    "bench/simulated_human.py",
    "tests/bench_record_support.py",
    "tests/test_bench_record_ac10.py"
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_record_support.py. walk_bytes (line 210) uses os.walk with no onerror, so it cannot see inside an unlistable folder; give it an onerror that raises as well.",
      "requirement": "Trial-folder builder, raw store-record factory (resolutions with ticket '-'), byte-level walker that never calls scrub",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py:61, imported. For the finally row it also needs an entry that makes drive raise.",
      "requirement": "RecordingEnv scripting the absolute store cat",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_record_ac01.py … ac11.py each carry exactly one @ac(WF-100:AC-NN). tools/module_view.py:58 names record.py and scrub.py; docs/architecture-implementation.md:20 is regenerated. AGENTS.md declares no coverage floor.",
      "requirement": "Per-file AC tags, one AC per file; module-view bench row",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "outside_observation": "All ACs observe from outside the mechanism. AC-01..03, 08 and 09 use independently written raw fixtures and the returned record. AC-04..06 read bytes through walk_bytes, never through scrub's return. AC-04 checks the mode with os.lstat. AC-07 reads the target from outside and uses os.path.lexists. AC-10 checks Path.exists on logs_dir plus the recorded execs. AC-11 runs bench/compare.py's main. The one hole is that walk_bytes, like scrub, cannot see inside an unlistable folder.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T17:52:03+00:00 — security-reviewer <!-- agent-json:54a15781ab -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "the permission bits of any host file the benchmark user owns, including credential stores",
      "dimension": "isolation",
      "evidence": "The P1 fix closes the content write: mkstemp + os.replace never write through a planted link, and test_bench_record_ac10.py:42 PlantedLinks proves it. One call still crosses the boundary: `os.chmod(tmp, 0o644)` changes the temp file's mode by name after the file is closed, and os.chmod follows links. The temp file sits in the bind-mounted agent dir (Harbor base.py:316-319). The container can list that dir and watch it with inotify, so it can swap the `.signals.jsonl.XXXX` or `.harness.json.XXXX` entry for a symlink between mkstemp and line 179. The host then sets 0644 on any host file the user owns, such as ~/.claude/.credentials.json or ~/.ssh/id_*. That exposes it to other local users, or makes ssh refuse the key. scrub._replace (scrub.py:79) already does this correctly with fchmod.",
      "location": "bench/harness_trial.py:179",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Inside the `with os.fdopen(...)` block, replace `os.chmod(tmp, 0o644)` with `os.fchmod(f.fileno(), 0o644)`, so the mode is set through the descriptor and no name is resolved after mkstemp. Optionally add a test whose RecordingEnv swaps the temp entry for a link, or assert that os.chmod is never called with a path under logs_dir.",
      "severity": "P2"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "The second pass calls `os.open(path, O_RDONLY | O_NOFOLLOW)` before it knows the entry's type, and checks S_ISREG only afterwards with fstat (line 103). The container is root in the bind-mounted agent and verifier dirs, so it can create a FIFO there: opening it with O_RDONLY blocks until a writer appears, and once the container has stopped none ever does, so write() hangs forever. A Unix socket makes os.open raise ENXIO, which fails the write. Both outcomes fail closed (no credential leaks), but the agent under test can trigger either one.",
      "location": "bench/scrub.py:101",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Call os.lstat first and skip (or explicitly refuse) anything that is not S_ISREG. Then open with O_RDONLY | O_NOFOLLOW | O_NONBLOCK and check that fstat is S_ISREG with the same st_dev/st_ino as the lstat. Add a row with a FIFO under results, asserting that write returns, or raises, within a timeout.",
      "severity": "P3"
    },
    {
      "data_at_risk": "SECRET_VARS values and sk-ant-* tokens that appear in path names",
      "dimension": "data-protection",
      "evidence": "The names pass runs bottom-up, so when a child is renamed its parent `top` has not been redacted yet. The FileExistsError text at line 117 interpolates `target = Path(top) / clean`, which carries a secret in any ancestor name in clear. Likewise, the OSErrors re-raised by _raise (line 70) and by os.open (101) carry `filename` set to the unredacted path. Whatever WF-101 does with the exception (prints it, logs it, or writes it into the run's results or CI log) then holds the token.",
      "location": "bench/scrub.py:117",
      "owasp": "A09:2021-Security Logging and Monitoring Failures",
      "remediation": "Wrap scrub's body so every raised exception has its message and its filename/filename2 passed through redact(..., secrets) (raise a ScrubError from None with the redacted text). Build the clash message only from redacted components. Add a test: a parent folder named with V plus a child clash, and V not in str(exc).",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "build()'s loaders read through links: `path.is_file()` and `read_text()` at record.py:82-85 (result.json, agent/harness.json), 135-137 (verifier/test-stdout.txt) and 196-199 (agent/signals.jsonl in no-model mode). scrub, which removes links, runs only after build. The verifier and agent dirs are bind-mounted, so the agent can leave verifier/test-stdout.txt (the verifier writes it inside the container, where the link does not resolve to the host) or agent/signals.jsonl (no-model mode) as a link to a host file. The host then reads that file. Only numbers and line counts derived from it reach the record, so nothing exfiltrates in practice. But a link to /dev/zero or to a huge file exhausts memory, and the record's measures would describe a host file.",
      "location": "bench/record.py:135",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Read trial files through a helper that opens with O_RDONLY | O_NOFOLLOW | O_NONBLOCK, requires S_ISREG from fstat, and caps the size read. Treat a link or a non-regular file as missing, with the reason 'not a regular file'.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-11T17:52:22+00:00 — tdd-reviewer <!-- agent-json:9b8972df75 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "This is a regression introduced by the fix. The scrub now opens each entry before checking its type with fstat. Opening a FIFO read-only without O_NONBLOCK blocks until a writer appears, so a named pipe under the results folder hangs `write` for good. The agent can create one with `mkfifo` in the bind-mounted logs folder; this is the same threat model as the planted-link fix (PlantedLinks). The earlier version checked S_ISREG with lstat first, so it skipped FIFOs. A hang is not the 'fails loudly, never skips' the seam promises. One-line fix: add os.O_NONBLOCK to the flags (it has no effect on regular files), or check S_ISREG with lstat before the open and keep fstat as the race guard. No test reaches the branch.",
      "suggested_name": "test_a_named_pipe_under_results_does_not_hang_the_write (os.mkfifo under agent/; run write in a thread or subprocess with a timeout; it returns or raises, and no regular file holds V)",
      "target": "bench/scrub.py:101 (second walk: os.open(path, os.O_RDONLY | os.O_NOFOLLOW) before the S_ISREG check)"
    },
    {
      "blocking": false,
      "missing": "One 'never raises on a trial's content' path is left. An answers row whose `entry` is a list or dict raises TypeError (unhashable) in the set comprehension. The risk is low: the host writes harness.json last through _write, and write() now scrubs in a `finally`, so this would be a crash with no leak. Fix: `if isinstance(row, dict) and isinstance(row.get('entry'), str)`.",
      "suggested_name": "test_an_answer_row_with_a_non_string_entry_is_ignored",
      "target": "bench/record.py:174 (_human: asked = {row.get('entry') …})"
    },
    {
      "blocking": false,
      "missing": "Each new class (RulesPinned, HardChannels, Forms, HostileShapes, PlantedLinks/HumanRaises) is defined after the file's `if __name__ == '__main__': unittest.main()` block. `python3 -m unittest` and discover still collect them, but running a file directly (`python3 tests/test_bench_record_ac04.py`) exits inside unittest.main() before the new classes exist, so they silently do not run. Move the main block to the end of each file.",
      "suggested_name": null,
      "target": "tests/test_bench_record_ac01.py:35-39, ac04.py:95-102, ac05.py:~44-48, ac09.py:~54-58, ac10.py:33-37"
    },
    {
      "blocking": false,
      "missing": "These are new seam behaviours beyond the approved AC text, which says 'stripped, empty ones dropped' and nothing about names or escaped forms. Tests pin them: ac05 Forms and ac04 test_names_are_redacted. Record them in the handoff's seam lines and AC tables, so the approved spec matches the code. Also state there that a refused short secret leaves the results folder unscrubbed, TOKEN_FORMATS matches included: the write raises before scrub runs.",
      "suggested_name": null,
      "target": "bench/scrub.py:37-49 (secrets: MIN_SECRET refusal), bench/scrub.py:52-60 (JSON-escaped forms), name redaction at scrub.py:111-119"
    },
    {
      "blocking": false,
      "missing": "test_the_scrub_runs_even_when_a_record_cannot_be_built patches the internal `build`, not an external boundary. This is accepted as fault injection: build is now designed never to raise, so no real input reaches the `finally`. The test is deletion-sensitive; removing the finally leaves V in claude.txt. Not blocking.",
      "suggested_name": null,
      "target": "tests/test_bench_record_ac04.py:146-154"
    }
  ],
  "files": [
    "bench/scrub.py",
    "bench/record.py",
    "bench/harness_trial.py",
    "tests/bench_record_support.py",
    "tests/test_bench_record_ac04.py",
    "tests/test_bench_record_ac09.py",
    "tests/test_bench_record_ac10.py"
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_record_support.py. walk_bytes:213 now passes onerror=_raise. The blocked review_verdict carries findings=7 (line 106).",
      "requirement": "Trial builder, raw record factory, byte-level walker that never calls scrub",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_record_ac10.py (Agent, Broken).",
      "requirement": "RecordingEnv subclasses for planted links and a raising human",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "outside_observation": "Unchanged and sound. New tests observe from outside: the outside hard-link target and the planted-link victims are read directly, names come from rglob, bytes from walk_bytes, and records.jsonl is read directly after a raising write.",
  "previous_findings_rechecked": {
    "B1 os.walk onerror": "Closed. All three walks at scrub.py:90, 98 and 111 pass onerror=_raise. test_a_folder_that_cannot_be_listed_fails_the_write fails without it, and its records.jsonl check fails if the record were written unredacted (record.py:305). Removing dirs.remove at scrub.py:96 would itself raise through onerror in AC-07's folder-link test, so that line is pinned too.",
    "B2 build raises / scrub after build": "Closed. record.py:188 requires a string ref; record.py:239 requires a string id; record.py:86 and :204 catch ValueError and RecursionError. HostileShapes pins each of these, and write's finally at record.py:306 is pinned by the patched-build test.",
    "amended text": "Closed: test_a_block_resolved_otherwise_than_amended_is_drift.",
    "blank resolution reopens": "Pinned by a test; the coordinator will state the rule in the handoff table.",
    "count regex": "Closed. record.py:129 anchors the keys; three subTest rows pin it.",
    "finally around drive": "Closed. HumanRaises fails without the try/finally at harness_trial.py:249-253.",
    "mode restore": "Closed. _replace (scrub.py:74-83) fchmods the new file; test_a_read_only_file_keeps_its_mode and the hard-link test both fail on an in-place rewrite.",
    "pass reward == 1": "Closed: test_a_zero_reward_is_a_failed_pass_not_a_missing_one.",
    "review outcome filter": "Closed: the blocked fixture carries findings=7."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T17:54:10+00:00 — security-reviewer <!-- agent-json:7d3bcb39d0 -->
```json
{
  "blocked_reason": null,
  "findings": [],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-11T17:54:35+00:00 — tdd-reviewer <!-- agent-json:bca34ed430 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Any OSError from os.open other than FileNotFoundError is reported as '<name> is not a regular file'. That includes EACCES on a root-owned 0600 result.json, so the reason in `missing` is wrong. The value is still correctly null, so this is a reason-text issue only. Separate ELOOP (the link case) from the other errors, e.g. '<name> cannot be read: <strerror>'. No test reaches the EACCES branch.",
      "suggested_name": "test_an_unreadable_source_is_missing_with_its_reason",
      "target": "bench/record.py:91-92 (_read)"
    },
    {
      "blocking": false,
      "missing": "This pins the structure, not the behaviour. It patches the process-wide os.chmod to prove _write uses fchmod, because the race it guards against cannot be observed from outside. It is acceptable as a pin and is deletion-sensitive: an os.chmod(tmp, …) makes run fail and err not None. The test is still green if _write sets no mode at all (mkstemp's 0600) instead of 0o644. If the mode matters, add an assertion on the file's mode.",
      "suggested_name": "assert stat.S_IMODE(os.lstat(logs/'signals.jsonl').st_mode) == 0o644 in the same test",
      "target": "tests/test_bench_record_ac10.py:88-96 (NoChmodByName)"
    }
  ],
  "files": [
    "bench/scrub.py",
    "bench/record.py",
    "bench/harness_trial.py",
    "tests/test_bench_record_ac03.py",
    "tests/test_bench_record_ac04.py",
    "tests/test_bench_record_ac08.py",
    "tests/test_bench_record_ac10.py"
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_record_support.py",
      "requirement": "Trial builder, raw record factory, byte-level walker (onerror raises, lstat, never calls scrub)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_record_ac10.py",
      "requirement": "RecordingEnv subclasses for planted links, a raising human, and the descriptor-only mode",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "new_code_deletion_check": {
    "harness_trial._write fchmod": "Pinned structurally by NoChmodByName (see the non-blocking note above).",
    "name-clash message (scrub.py:129)": "Pinned by test_a_name_clash_never_carries_a_secret_in_its_text. The message is built from the results root and the redacted name, so it would hold no V even without the wrapper. The test pins the message itself.",
    "record._read O_NOFOLLOW / S_ISREG": "Sensitive. ac03 LinkedSources: following the link would read the outside RESULT, the outside OK stdout or the outside one-line store, and the measures would not be missing.",
    "scrub OSError redaction wrapper (scrub.py:91-95)": "Sensitive. test_an_error_never_carries_a_secret_in_a_path: a PermissionError from scandir carries the dir-V path in str(exc). The wrapper also drops `filename`, which the test checks."
  },
  "outside_observation": "Every AC is still observed from outside the mechanism. The new tests use: an outside link target never read through (LinkedSources); a thread watchdog (FIFO); the exception text as the caller sees it (error redaction); and Path reads of logs_dir (NoChmodByName).",
  "previous_findings_rechecked": {
    "FIFO hang (blocking)": "Closed. scrub.py:110-112 checks S_ISREG with lstat before any open. scrub.py:113 opens with O_NOFOLLOW|O_NONBLOCK, and scrub.py:116 checks the type and the (dev, ino) pair through the descriptor. HostileEntries.test_a_named_pipe_does_not_hang_the_write (ac04:163) runs write in a daemon thread with join(20). It fails on the old code and on a mutant that drops the lstat check without O_NONBLOCK.",
    "answers entry unhashable": "Closed. record.py:196 keeps only string entries; ac08 OddAnswers raised TypeError before the fix.",
    "seam additions in the handoff": "Accepted as reported: 'G2 additions to the seams' records the short-secret refusal, which leaves the folder unscrubbed and fails the write, and the last-non-blank/blank-reopens rule.",
    "unittest.main placement": "Closed. The main block is now the last statement of every test_bench_record_ac*.py."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## allowed_paths amendments
- `bench/scrub.py` [break arch-split] — architecture-reviewer plan REVISE (MAJOR): the credential definitions and scrub() get their own stdlib module, so NFR-91-09's pre-commit scan reuses them without importing the record builder _(requested by main session at 2026-12-11T17:34:00+00:00)_

## Post-mortem
### What went wrong
- Plan review: NEEDS_REVISION twice. The second pass caught a real design bug: `h signal resolve`
  writes resolutions with ticket `-`, so a filter on `BENCH-1` would have read every amended block
  and every pause wait as 0 in a real trial.
- Architecture plan review: REVISE, the scrubber needed its own module (NFR-91-09 reuses it).
- G2 security: BLOCK. The trial's logs folder is bind-mounted into the container (Harbor
  `environments/base.py`), so a host write by name follows a link the agent plants: the store
  copy, and WF-98's `harness.json` writes, could overwrite any host file. Reproduced by a test
  (the victim file got the store's bytes), fixed with `mkstemp` + `os.replace`. Then a chain of
  smaller ones: walks that swallow errors, names, hard links, a chmod by name, a FIFO hang (which
  my own first fix introduced), secrets in error text, reads through links.
- G2 tdd: rules no test reached (zero reward, expected failures, amended vs drift, the blocked
  review's findings), and store shapes that made `build` raise before the scrub.
### Finding files
- Harbor's mount and model schemas were in the uv cache (`harbor/environments/base.py`,
  `harbor/models/trial/result.py`, `harbor/models/agent/context.py`).
### Missing automated checks
- Nothing checks that a host write into a mounted trial folder goes through `_write` (a grep for
  `write_text`/`write_bytes` under `bench/` near `logs_dir` would).
### Standards
- Treat every file in a trial folder as written by the agent under test: no follow, no block,
  regular files only, size cap; write by temp file and rename.
- Test a security fix by first reproducing the exploit (the planted-link victim).
### Expensive calls
- G0b and the full gate: about 150 s each with real trials; run three times after G2 fixes.
### Instructions that changed nothing
- None noted.
### Missing information
- Whether Harbor's agent dir mount is writable by the container user in every environment type
  (Docker is; others unchecked).
### Memory queue
- benchmark-plan.md: WF-100 done (PR pending); `bench/record.py` (`build`, `write`) and
  `bench/scrub.py`; host writes into a trial's mounted folders go through temp file + rename (a
  planted link was a host-write escape); cost and tokens missing until #101; no records committed
  before the NFR-91-09 scan (#110). Next: #101.
