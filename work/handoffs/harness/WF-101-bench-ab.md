# WF-101: Benchmark: the ab command, from refs to report

## Consumer Summary
The benchmark's one command (#91, FR-91-01, -10, -17, -18, NFR-91-02, -08; the local half of
NFR-91-03). Follow-ups: see Follow-ups (the real model trials are #126).
- **`bench/ab.py`** (stdlib; runs as `python3 bench/ab.py`):
  - The command line: `main(argv=None, *, root=ROOT, environ=None) -> int`, `python3 bench/ab.py
    BASE HEAD --level smoke|quick|full [--auth subscription|api-key] [--model M] [--pr N]
    [--results DIR] [--machine LABEL] [--tasks DIR] [--harbor CMD] [--docker CMD] [--gh CMD]`.
  - Exit codes: 0 means the report was written (a failed PR post included) or smoke passed; 1 means
    smoke failed; 2 means refused (preflight, usage, a fingerprint mismatch).
  - Defaults: auth `subscription`, model `claude-sonnet-5-5`, results `<root>/bench/results/`
    (ignored by git), machine `$BENCH_MACHINE` or `unlabelled`.
  - Preflight (`Refused`, `ab: refused: <reason>`):
    1. the suite, and the auth credential, plus every credential variable being scrubbable;
    2. `docker info` and `harbor --version` (its last line is the Harbor version);
    3. both refs (`harness_trial.resolve`), then a scratch install per ref
       (`harness_trial.check_install`).
  - The run folder is `<results>/<UTC yyyymmddThhmmssZ>-<sha7>-<sha7>[-N]/`. It holds
    `jobs/smoke/`, `jobs/<NN>-<a|b>-<task>-r<k>/`, `a/records.jsonl`, `b/records.jsonl` and
    `report.md`. The report is `# Benchmark <base> (<sha7>) → <head> (<sha7>): level …, model …,
    auth …, machine …` + a blank line + `compare.render`, then `## Trials without a result`
    when any pair was dropped.
  - `schedule(tasks, repeats)` is repeat-major, with pairs adjacent and the first side
    alternating. Quick runs the first 2 tasks × 1 repeat; full runs every task × 3.
  - A failed model trial is not retried. With a result it is recorded; without one its pair is
    dropped and listed.
  - The scrub of the whole run folder runs in a `finally`. The report is printed (`report: <path>`)
    and posted (`gh pr comment N --body-file`) only after the scrub.
  - `now()` is the clock seam.
- **`bench/scrub.py`**:
  - `AUTH_VARS` (mode → variable);
  - `credential(auth, environ) -> {var: value}` (raises `ScrubError` naming the variable);
  - `without_secrets(environ, keep=())`, the one builder of a subprocess environment.
- **`bench/harness_trial.py`**:
  - `run(…, auth=None, environ=None)`: in model mode the credential goes to the cycle, resume and
    persona execs only;
  - `resolve(ref, root, env=None)`;
  - `check_install(commit, *, root, config, ref=None, env=None)`;
  - `INSTALL_ARGS`, shared with the trial's install step.

  Host git and tar get no credential.
- **`bench/harbor_agents/harness.py`**: `--ak auth=<mode>`. The token comes from the process
  environment, never from a kwarg.
- **`bench/smoke.py`**:
  - `run_trial(…, env=None)`: Harbor runs in its own process group. On a timeout or any exception,
    the group gets SIGTERM, `TERM_GRACE` (60 s), then SIGKILL, and the trial's job folders are
    removed (a removal that fails raises, naming them).
  - `check(…, env=None)`.

  The default environment has no credential.
- **`bench/compare.py`**:
  - `LOWER_IS_BETTER`; a measure in neither table raises `InvalidMeasure`;
  - `load(path)` is the checked loader (`InvalidRecords`);
  - its CLI refuses every bad file with exit 2.
- **Gotchas:**
  - Real model trials still need the Claude CLI and auth in the task image (FU-1).
  - Cost and tokens are missing until the agent reports them (FU-1).
  - Trials run one at a time (FU-3).
  - `bench/results/` is ignored as a whole; WF-110 must commit its data from elsewhere or add a
    negation (FU-4).
- **Tests:** `tests/bench_ab_support.py` provides:
  - `world`: the test repo with `base`/`head`/`noinstall`/`badinstall`, the fake docker and gh,
    the git/tar PATH shim, and logs outside the results folder;
  - `run`: fd-level capture, stdin closed;
  - `expected_report`.

  `tests/fake_harbor.py` gains `--version`, `FAKE_HARBOR_ENV`, `<task>:model[:<ref>]` outcomes,
  `model`, `FAKE_HARBOR_ECHO` and `linger`.

## Context
#101 (PRD `work/prd/91-benchmark-v0.md`, ADR-0007): FR-91-01, FR-91-10, FR-91-17, FR-91-18,
NFR-91-03, NFR-91-08. Dependencies merged on `main`: WF-96 (`bench/compare.py`), WF-97/98
(`bench/smoke.py`, `bench/harness_trial.py`, the harness agent), WF-99 (`bench/simulated_human.py`),
WF-100 (`bench/record.py`, `bench/scrub.py`).

Also NFR-91-02 (no credential in results: AC-05, the whole-folder scrub). Of NFR-91-03 this
ticket ships only the local-only half (AC-08); the committed data is WF-110's.

Follow-ups routed here: WF-96 FU-3 (compare's CLI raises on a bad file), WF-98/99 FU-1..3 (the
CLI and auth in the image, the first real model trial, `~/.claude` check), WF-100 FU-1 (cost and
tokens), FU-2 (write only after the environments stop), FU-3 (measure directions).

Out (other tickets): budget caps and error retries (WF-102), the noise floor (WF-103), variants
and the validation line (WF-106), the manifest, machine-label refusal, privacy scan and results
PR (WF-110).

## Acceptance criteria (approved 2026-12-11, pause b75dbf6a8349; revision 4)
The command: `python3 bench/ab.py BASE HEAD --level smoke|quick|full [--auth subscription|api-key]
[--model M] [--pr N] [--results DIR] [--machine LABEL] [--tasks DIR] [--harbor CMD] [--docker CMD]
[--gh CMD]`.
- Exit 0: the report was written (a failed PR post included), or level smoke passed. Exit 1: smoke
  failed. Exit 2: refused (usage, preflight, a fingerprint mismatch).
- Defaults: auth `subscription`; model `claude-sonnet-5-5` (NFR-91-06); results
  `<root>/bench/results/` (`root` is this checkout unless a test passes another; ignored;
  independent of the cwd); machine `$BENCH_MACHINE` or
  `unlabelled` (WF-110 turns no label into a refusal).
- Smoke runs `smoke.check` per task against this checkout, as WF-97 defines it. The base and head
  installers are checked by the preflight's scratch install (AC-03), not by smoke.
- Levels: `smoke` runs smoke only and writes no report. `quick`: the first `min(2, n)` tasks in name
  order, 1 repeat per version. `full`: every task, 3 repeats per version. An empty suite is refused.
- The run folder is `<results>/<UTC yyyymmddThhmmssZ>-<base sha7>-<head sha7>[-N]/` (a `-2`, `-3`
  suffix when the name is taken). It is created after the preflight and holds:
  - `jobs/smoke/` (smoke's Harbor jobs);
  - `jobs/<NN>-<a|b>-<task>-r<k>/` (one per model trial);
  - `a/records.jsonl` and `b/records.jsonl` (`bench.record.write`, called through the module
    attribute, once per side, after the last trial);
  - `report.md`.
- The report starts with one header line, `# Benchmark <base> (<sha7>) → <head> (<sha7>): level
  <level>, model <model>, auth <mode>, machine <label>`, then a blank line, then `compare.render`.
- The whole run folder is scrubbed (`bench.scrub`) on every exit once it exists (a `finally`): after
  the report, after a refusal such as a fingerprint mismatch, and after an exception. The report is
  printed and posted only after that scrub.
- A model trial that fails is not retried (WF-102). With a `result.json` (an `exception_info`, say)
  its record is built, its unreadable measures missing. Without one it has no record. A (task,
  repeat) with no record on one side or both is dropped from both sides, so the pairs stay
  matched. The run continues. The report's exact bytes: `<header>\n\n` + `compare.render(…)`
  (which ends in `\n`), then, when any pair was dropped, `\n## Trials without a result\n` +
  one `- <task> r<k>\n` per dropped pair in schedule order. When every pair was dropped there is
  no comparison: `<header>\n` + that section, so `<header>\n\n## Trials without a result\n- t1
  r1\n…`, and the exit code is still 0. ab prints no Harbor error text and no record field:
  it prints per trial only `<NN> <a|b> <task> r<k>: reward <x>` or `: error`.
- Order: interleaved and repeat-major (for r in repeats: for task in tasks: a pair). Trials run
  one after another (NFR-91-05's 2-at-a-time is a follow-up).
- Credentials: `CLAUDE_CODE_OAUTH_TOKEN` (subscription) or `ANTHROPIC_API_KEY` (api-key) reaches
  the model trials' Harbor environment only. The harness agent gets `--ak auth=<mode>`, never a
  token; it reads the token from its process environment and passes it only to the cycle, resume
  and persona execs. Every other subprocess gets none of the three variables.

No proof routes: `[runtime]` is not configured, so G1 is N/A. Every AC is proven by its tests.

### AC-01: A quick run goes from refs to report unattended
Given a suite of 3 tasks, base and head refs that resolve, level quick, the auth set, and a fake
Harbor, Docker and gh
When `ab.main` runs in-process with `sys.stdin` a closed stream
Then the fake Harbor's argv log holds smoke's 4 calls for every task, then exactly 4 model-mode
trials whose `(task, ref)` order is `schedule(first 2 tasks, 1)` with a → base sha and b → head sha;
`report.md` equals `compare.render(compare.compare(<a/records.jsonl>, <b/records.jsonl>))`
recomputed by the test from the written files, preceded by the stated header line and a blank
line (its task table lists exactly those 2 tasks); and the exit code is 0
Seam: `bench.ab.main(argv)`.
Plan items:
- each model trial carries `-m <model>`, `--ak ref=<sha>`, `--ak mode=model`, `--ak auth=<mode>`
  and `--ak task_dir=<abs>`;
- with no `--model` and no `BENCH_MACHINE`, every model trial's argv holds `-m claude-sonnet-5-5`
  and every record's `fingerprint.machine` is `unlabelled`;
- a taken run folder name gets the suffix `-2` (the clock is patched through `ab.now`, an external
  boundary);
- WF-100 FU-2: a spy on `bench.record.write` asserts that, at its first call, the argv log already
  holds all 4 model trials.

### AC-02: The versions are interleaved
Given a suite of 2 tasks
When <the schedule is built | the command runs>
Then <observed>
Examples:
| when | observed |
|---|---|
| `schedule(tasks, 3)` | 12 entries, repeat-major; each (task, repeat) has its a and b entries adjacent; the first side alternates a, b, a, b … from one pair to the next |
| `ab.main` at level full (fake Harbor) | the argv log holds 12 model trials whose (task, ref) order equals `schedule(tasks, 3)` mapped a → base sha, b → head sha |
Seams: `bench.ab.schedule(tasks, repeats) -> [(task, repeat, side)]` and `bench.ab.main(argv)`.

### AC-03: A broken environment is refused before any trial
Given <broken>
When `ab.main` starts
Then it exits 2, stderr names <reason>, the fake Harbor's argv log holds no `run` call, and the
`--results <tmp>` every row passes is still empty
Examples:
| broken | reason |
|---|---|
| Docker not running (`<docker> info` exits 1) | `docker` |
| Harbor not runnable (`--harbor` names a missing program) | `harbor` |
| `<harbor> --version` exits non-zero | `harbor` |
| auth subscription, `CLAUDE_CODE_OAUTH_TOKEN` unset | `CLAUDE_CODE_OAUTH_TOKEN` |
| auth api-key, `ANTHROPIC_API_KEY` unset | `ANTHROPIC_API_KEY` |
| auth api-key, `ANTHROPIC_AUTH_TOKEN` set to `Zq9#x` (no scrub could hold it) | `ANTHROPIC_AUTH_TOKEN`, and not its value |
| the base ref missing | the base ref as given |
| the head ref missing | the head ref as given |
| a ref starting with `-` | the ref as given |
| a commit without `install.py` | `install.py` |
| a commit whose installer exits non-zero on a scratch install | `install` and the ref as given |
| a suite with no task | `suite` |
| an unknown level or auth mode | the option (argparse) |
Seam: `bench.ab.main(argv, root=<test repo>)`, with `--docker` and `--harbor`.
Plan item: the scratch install is `harness_trial.check_install(commit, root=…, config=<first
task's harness.toml>)`: the ref exported, then the trial's own installer argv (`INSTALL_ARGS`) in
a scratch git repository. A ref with another config schema fails here, not in a trial.

### AC-04: Smoke decides whether model trials run
Given <smoke>
When `ab.main` runs at <level>
Then <outcome>
Examples:
| smoke | level | outcome |
|---|---|---|
| a task's oracle reward is 0 | quick | no model-mode call in the argv log, no `report.md`, stdout holds `<task>: oracle: reward 0.0, expected 1`, exit 1 (the run folder keeps `jobs/smoke/`) |
| every check passes | smoke | the argv log holds only smoke's 4 × N calls, no `report.md`, exit 0 |
Seam: `bench.ab.main(argv)`.

### AC-05: The auth mode chooses the credential (security invariant)
Given all three credential variables set to distinct fake values of at least 8 characters, and
auth mode <mode>
When <entry point> runs
Then <it> holds <credential>, with its value, and none of the other variables
Examples:
| mode | entry point | it | credential |
|---|---|---|---|
| subscription | a model trial's Harbor process | its environment | `CLAUDE_CODE_OAUTH_TOKEN` |
| api-key | a model trial's Harbor process | its environment | `ANTHROPIC_API_KEY` |
| either | a smoke trial's Harbor process | its environment | none of the three |
| either | `harbor --version`, `docker info`, git, tar, the scratch `install.py`, gh | each process's environment, logged by fakes or by a PATH shim (git, tar) that writes the three variables to a file outside the run folder and execs the real program | none of the three |
| subscription | `harness_trial.run`'s cycle, resume and persona execs | each exec's `env` | `CLAUDE_CODE_OAUTH_TOKEN` |
| api-key | `harness_trial.run`'s cycle, resume and persona execs | each exec's `env` | `ANTHROPIC_API_KEY` |
| either | `harness_trial.run`'s setup execs (start, install, render, commit-install, ticket) | each exec's `env` | none of the three |
| none (`auth=None`, today's callers) | every `harness_trial.run` exec | each exec's `env` | none of the three; the cycle env is exactly `{ANTHROPIC_MODEL, PERMISSION_MODE}` |
| subscription, the token absent from `environ` | `harness_trial.run` in model mode | the result | `StepError` naming `CLAUDE_CODE_OAUTH_TOKEN`; nothing exec'd |
| subscription | `HarnessAgent.run` (harbor stubbed in `sys.modules`) | `harness_trial.run`'s arguments | `auth="subscription"` and the process environment |
| either, the fake Harbor echoing the credential into its trial folder, its stderr and `exception_info` | every Harbor argv (the token goes through the environment, never `--ak`, which Harbor records in its config) | the argv | none of the three values |
| either, the same echo | every file under the run folder after the run (`walk_bytes`, an outside byte walk) | the bytes | none of the three values |
| either, the same echo | ab's stdout and stderr | the text | none of the three values |
| either, the same echo, `--pr 7` | the body gh read | the body | none of the three values |
| either, the same echo, a fingerprint mismatch (AC-10) | every file under the run folder (`walk_bytes`) | the bytes | none of the three values |

The fake Harbor's logs (`FAKE_HARBOR_ARGV`, the new `FAKE_HARBOR_ENV`) are written outside the
run folder.
Seams: `bench.ab.main(argv)`; `bench.harness_trial.run(…, auth=<mode>, environ=<mapping>)` with
`RecordingEnv`; `bench.harbor_agents.harness.HarnessAgent`.

### AC-06: The report is posted when asked
Given <pr> and a fake gh that records its argv and the body file's content
When the report is written
Then <gh>
Examples:
| pr | gh |
|---|---|
| `--pr 7` | called once as `pr comment 7 --body-file <run>/report.md`; the body it read equals `report.md` |
| no `--pr` | never called (its log is empty), exit 0 |
Seam: `bench.ab.main(argv)` with `--gh`.

### AC-07: A failed post keeps the report
Given `--pr 7` and <gh fails>
When the run ends
Then `report.md` is on disk, stderr holds <text>, ab does not raise, and the exit code is 0
Examples:
| gh fails | text |
|---|---|
| the fake gh exits 1 | `gh` and `exit 1` |
| `--gh` names a missing program | `gh` |
Seam: `bench.ab.main(argv)` with `--gh`.

### AC-08: Transcripts and logs stay local
Given a finished quick run, `ab.main(["HEAD", "HEAD", "--level", "quick", "--tasks", <2-task suite>,
"--harbor", <fake>, "--docker", <fake>])`, with no `root` and no `--results`, so in this checkout's
`bench/results/` (the preflight's real scratch install of HEAD is accepted at its cost, a few
seconds)
When `git status --porcelain --untracked-files=all -- bench/results` runs
Then it prints nothing, while the run folder holds `jobs/`, `a/records.jsonl`, `b/records.jsonl`
and `report.md` (so the check is not vacuous)
Seam: `bench.ab.main(argv)`, then `git status`. The rule is `bench/results/` in `.gitignore`.
Cleanup removes only that run folder.

### AC-09: Every record measure has a direction (WF-100 FU-3)
Given `bench.record.MEASURES` and `bench.compare`'s direction tables
When they are checked
Then `compare.HIGHER_IS_BETTER == {pass, tests_passed, completed}`, the new
`compare.LOWER_IS_BETTER == set(record.MEASURES) − HIGHER_IS_BETTER`, and `compare.compare`
raises `InvalidMeasure` naming a measure that is in neither
Seam: `bench.compare.compare(a, b)` and the two tables. `scripted` goes in lower-is-better: a
question the script answered is still a stop.

### AC-10: A fingerprint mismatch refuses the report and keeps the records
Given a quick run whose fake Harbor writes a different `config.agent.model_name` for base and head
(a new `model_by_ref` knob keyed by the `--ak ref=` value; the fake's plan also keys model-mode
trials apart from smoke's harness trial by `mode`)
When the records are compared
Then the exit code is 2, stderr names `model`, `a/records.jsonl` and `b/records.jsonl` exist, and
no `report.md` is written, and no file under the run folder holds a credential value the fake
echoed (`walk_bytes`)
Seam: `bench.ab.main(argv)`.

### AC-11: compare's CLI refuses a bad records file without a traceback (WF-96 FU-3)
Given <file>
When `python3 bench/compare.py <file> <good> --out R.md` runs (the bad file as the A argument)
Then it exits 2, stderr starts `compare: refused:` and holds no `Traceback`, and `R.md` is not
written
Examples:
| file |
|---|
| a path that does not exist |
| a line that is not JSON |
| a line that is a JSON array |
| a record whose measures name a measure in neither direction table |
| a JSON object without `fingerprint` or `measures` (`{}`) |
| bytes that are not UTF-8 |
Seam: `bench.compare.main(argv)` as a subprocess.

### AC-12: A failed model trial is reported, and the run goes on
Given level quick, tasks `t1` and `t2`, and a fake Harbor keyed by ref: <failures>
When the run ends
Then <outcome>, and the exit code is 0
Examples:
| failures | outcome |
|---|---|
| (t1, base) has an exception `boom`; (t2, head) has no result | the stdout lines matching `^\d\d [ab] ` are exactly the 4 trial lines in schedule order (`<NN> <a\|b> <task> r1: error` for those two, `: reward <x>` for the others); `a/records.jsonl` and `b/records.jsonl` hold only t1 r1, A's with the measures `record.build` cannot read from an exception result null; `report.md` equals the header, a blank line, `compare.render(compare.compare(<written a>, <written b>))` and the section listing `- t2 r1` |
| every model trial has no result | `report.md` is the header, a blank line and the section listing `- t1 r1` and `- t2 r1`; both records files are empty |
Seam: `bench.ab.main(argv)`.

## allowed_paths (approved; `.gitignore*` because the validator needs a glob)
- `bench/ab.py`: the command (new).
- `bench/harness_trial.py`: `auth` and `environ` on `run`, the exec envs, `env` on `resolve` and
  `_export`, `INSTALL_ARGS`, `check_install` (AC-03, AC-05).
- `bench/harbor_agents/harness.py`: the `auth` kwarg passed through (AC-05).
- `bench/smoke.py`: `run_trial(…, env=None)`; smoke's trials get no credential (AC-05).
- `bench/compare.py`: `LOWER_IS_BETTER`, the refusal, the CLI's handling of bad files (AC-09,
  AC-11).
- `tests/test_bench_ab_ac*.py`, `tests/bench_ab_support.py`: the tests (new). The support module
  holds the fake gh and docker, the PATH shim for git and tar, the test repo with its refs, and
  the 2- and 3-task suites (copies of plain-feature, whose `harness.toml` HEAD's real installer
  accepts: AC-08 runs it).
- `tests/fake_harbor.py`: `--version` (before argparse), the `FAKE_HARBOR_ENV` log, outcomes keyed by
  `mode` and the `--ak ref=` value, a `model_by_ref` knob written as `config.agent.model_name`, an
  `echo` knob (trial folder, stderr, `exception_info`) (AC-03, AC-05, AC-10, AC-12).
- `.gitignore`: `bench/results/` (AC-08).
- `tools/module_view.py`, `docs/architecture-implementation.md`: the bench row names `ab.py`.

## Scope sweep
- **S-01** (new public identifiers `ab`, `schedule`, `scrub.credential`, `scrub.without_secrets`,
  `scrub.AUTH_VARS`, `harness_trial.check_install`, `harness_trial.INSTALL_ARGS`,
  `LOWER_IS_BETTER`, `InvalidRecords`, `FAKE_HARBOR_ENV`): grep of `tests/`, no hit.
- **`harness_trial.run` gains keyword-only `auth=None, environ=None`.** Callers:
  - `harbor_agents/harness.py`;
  - `tests/bench_harness_support.py`, `tests/test_bench_harness_ac01.py:66`,
    `tests/test_bench_record_ac10.py:64`, `tests/test_bench_human_*`.

  All are keyword calls, and the behaviour is unchanged when `auth` is None.
- **`smoke.run_trial` gains `env=None`.** Callers:
  - `smoke.check`;
  - `tests/bench_smoke_support.py:64`, `tests/test_bench_smoke_ac04.py:113`,
    `tests/test_bench_harness_ac08.py`, `bench_harness_support.real_trial`.

  The positional prefix is unchanged. Smoke's own trials now get no credential.
  `test_bench_harness_ac05` already runs with none.
- **compare refuses a measure in neither table:** `tests/test_bench_compare_ac0*` and
  `bench_support.record_set` use only `pass`, `tests_passed`, `completed`, `cost_usd`, `tokens` and
  `minutes`, all of them directed: no hit. `tests/test_bench_record_ac11.py:27` feeds real records:
  unaffected.
- **`tools/module_view.py` pins the bench row text** (`--check` in the full gate): regenerate.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-96, WF-99, WF-100 code | Internal | ticket | on origin/main (690f081) | proceed |
| Harbor 0.28.0 (`uvx`) | External, pinned in `smoke.HARBOR` | WF-97 | yes (`harbor --version` → 0.28.0) | proceed |
| Docker | Infra | NFR-91-07 | running locally | proceed |
| gh | Infra | FR-91-18 | yes | proceed (faked in tests) |
| Claude Code CLI and auth in the task image | Infra | WF-98/99 FU-1 | no | see the approval question |

## Questions for the approval
1. The ACs, seams and `allowed_paths` above.
2. Scope of the real model trial (WF-98/99 FU-1/FU-3, WF-100 FU-1): the CLI and its auth in the
   task image, the first real quick run, the `--continue` and `~/.claude` checks, and cost/tokens
   reported by the agent. Proposal: a new ticket after this one (it changes the task image, costs
   tokens, and needs the CLI's JSON output wired through Harbor's agent context); #101 ships the
   command, proven with the fake Harbor.

## Impact Analysis
Modules (all outside the installed template; ADR-0007):
- **new `bench/ab.py`** (the Entry of the benchmark): it imports `bench.smoke`,
  `bench.harness_trial` (`resolve`, `check_install`, `StepError`), `bench.record`, `bench.compare`
  and `bench.scrub`. Nothing imports `ab`.
- **`bench/scrub.py`** (amendment `arch-credentials`): `AUTH_VARS`, `credential`, `without_secrets`.
- **`bench/harness_trial.py`**: `run(…, auth=None, environ=None)` (the cycle, resume and persona
  execs get the credential from `scrub.credential`); `resolve` and `_export` take `env` (git and
  tar run with `scrub.without_secrets`); `INSTALL_ARGS`; the public `check_install`.
- **`bench/harbor_agents/harness.py`**: the `auth` kwarg, plus `environ=os.environ`.
- **`bench/smoke.py`**: `run_trial(…, env=None)`. The default environment has no credential
  variable.
- **`bench/compare.py`**: `LOWER_IS_BETTER`; `compare` refuses an undirected measure; `_load`
  validates its records; `main` maps every bad file to exit 2.
- **`tests/fake_harbor.py`**: `--version`, `FAKE_HARBOR_ENV`, per-mode/ref outcomes,
  `model_by_ref`, echo.
- **`.gitignore`**: `bench/results/`.
- **`tools/module_view.py`** and the regenerated `docs/architecture-implementation.md`.

Riskiest points:
1. **Credential routing (AC-05).** The token must never go through argv (`--ak` lands in Harbor's
   `config.json`). It must reach only the model trials' Harbor and the three model execs. Today the
   persona exec has no `env` at all, so it would have no credential in a real run.
2. **The scrub on every exit (finally).** A refusal after the trials must not leave echoed
   credentials in `jobs/`.
3. **compare refusing an undirected measure** changes a library contract. Every current caller
   passes directed measures (sweep).
4. **Smoke's trials losing the credential variables** changes the environment of smoke in CI. It
   is a no-model run, and WF-98 AC-05 already proves it runs without credentials.

Blast radius: the benchmark only. The installed harness, `install.py` and the running copy are
untouched. A two-way door: revert the commits.

Dependencies re-checked while reading the code: none undeclared (Harbor via `uvx`, Docker, gh,
git, tar are host tools; the manifest stands).

## Plan
One module per AC group; tests one file per AC, `tests/test_bench_ab_acNN.py`, helpers in
`tests/bench_ab_support.py`.

**`bench/ab.py`.** Its public surface:
- constants: `ROOT`, `RESULTS = ROOT/bench/results`, `MODEL = "claude-sonnet-5-5"`, and `LEVELS`
  (`quick`: 2 tasks × 1 repeat; `full`: every task × 3);
- `Refused(Exception)`;
- `now()`, the clock seam;
- `schedule(tasks, repeats)`;
- `preflight(args, root, environ) -> Ready(base, head, tasks, harbor_version)`;
- `main(argv=None, *, root=ROOT, environ=None) -> int`.

`main` runs these steps:
1. Parse. `argparse` exits 2 on a bad option.
2. Preflight, in this order: the suite; the auth variable and `scrub.secrets` (which refuses a
   short value); `<docker> info`; `<harbor> --version` (its last line is the Harbor version); the
   base and head refs through `harness_trial.resolve(ref, root)`; then one scratch install per
   ref. A failure raises `Refused`, which prints `ab: refused: …` and exits 2.
3. Create the run folder, with the `-N` suffix if the name is taken.
4. In `try:`
   1. Smoke runs `smoke.check` per task, with `jobs/smoke` and the default (credential-free)
      environment. A failure prints its lines and exits 1.
   2. At level smoke, exit 0.
   3. Otherwise, for each schedule entry, `smoke.run_trial(task, HARNESS_AGENT, jobs/<NN>-…,
      harbor, kwargs={ref, mode: model, auth, task_dir}, model=…, env=scrub.without_secrets(environ,
      keep=(var,)))`, printing the trial line.
   4. Drop the unmatched pairs, then call `record.write` once per side, through the module.
   5. `compare.compare` on the loaded records. A mismatch prints `ab: refused: …` and exits 2.
   6. Write `report.md`.
5. In `finally:`, `scrub.scrub(run, secrets)`.
6. After the scrub: print `report: <path>`, then post it when `--pr` is given (`gh pr comment N
   --body-file`, `scrub.without_secrets(environ)`; a failure is printed and the exit stays 0).

**Credentials (revised after the architecture review: one owner, `bench/scrub.py`).**
- `scrub.AUTH_VARS = {"subscription": "CLAUDE_CODE_OAUTH_TOKEN", "api-key": "ANTHROPIC_API_KEY"}`,
  beside `SECRET_VARS`.
- `scrub.credential(auth, environ) -> {var: value}`. It raises `ScrubError` naming the variable
  when it is unset or empty, or when the mode is unknown.
- `scrub.without_secrets(environ, keep=()) -> dict`: the environment minus `SECRET_VARS`, keeping
  the named ones. It is the only filtered-environment builder. smoke, harness_trial and ab call
  it, and none builds its own.
- `harness_trial.run`, model mode with `auth`:
  - `cred = scrub.credential(auth, environ or os.environ)`; a `ScrubError` becomes a `StepError`;
  - the cycle env is `{**cycle, **cred}`, the resume uses the same, and the persona gets
    `env=cred`;
  - with `auth=None`, nothing changes.
- `harness_trial.resolve(ref, root, env=None)` and `_export(commit, dest, root, env=None)` run
  git and tar with `scrub.without_secrets(env or os.environ)`.
- New public `harness_trial.check_install(commit, *, root, config, env=None)`:
  1. `_export` to a temporary folder;
  2. a scratch git repository with one commit (host git, its own `-c user.*`);
  3. the same installer argv as `run`'s install step, from one shared constant `INSTALL_ARGS`
     (`--ci none --config`).

  On failure it raises `StepError("install: <ref>: exit N: <tail>")`. ab calls only `resolve` and
  `check_install`: no underscore name, no `GIT`.
- `smoke.run_trial(…, env=None)`: `env` replaces `os.environ` as the base (default
  `scrub.without_secrets(os.environ)`); `PYTHONPATH=ROOT` is still prepended.
- The measure directions: `compare` holds both tables (`HIGHER_IS_BETTER`, `LOWER_IS_BETTER`
  written literally), as the format's owner. `record.MEASURES` stays in record, and AC-09 binds
  the two (the reviewer's "acceptable as planned"; deriving MEASURES from compare would reorder
  record's keys for no gain).

Plan items, by AC:
- AC-01:
  - [ ] the defaults asserted (`-m claude-sonnet-5-5`, `unlabelled`);
  - [ ] the `-2` suffix through `ab.now`;
  - [ ] the `record.write` spy (WF-100 FU-2);
  - [ ] each trial's `--ak` set.
- AC-03:
  - [ ] ab calls `harness_trial.check_install(commit, root=…, config=<first task's harness.toml>)`;
    `check_install` makes the scratch commit itself (host `-c user.*`), and both it and `run`'s
    install step build their argv from `INSTALL_ARGS`. ab never touches `GIT`.
- AC-05:
  - [ ] a PATH shim for git and tar (support module);
  - [ ] HarnessAgent with `harbor.agents.base` stubbed in `sys.modules`.
- AC-09:
  - [ ] `compare.LOWER_IS_BETTER` equals `set(record.MEASURES) - HIGHER_IS_BETTER`, written out
    literally in `compare.py` (compare does not import record).
- AC-11:
  - [ ] `_load` raises `InvalidRecords(ValueError)` on a non-object, or a missing or non-object
    `fingerprint`/`measures`;
  - [ ] `main` catches `FingerprintMismatch`, `ValueError` (JSON, UTF-8, InvalidMeasure,
    InvalidRecords) and `OSError`.
- Other:
  - [ ] `tools/module_view.py`'s bench row names `ab.py`; regenerate the implementation view.

Sizes (rough): `ab.py` about 230 lines, the other modules about 60 lines in all; tests about 700.

## Progress
- 2026-12-11:
  - Loaded on branch `feat/101-bench-ab` (cut from 690f081).
  - Plan review: NEEDS_REVISION ×3, then READY. Approved at pause b75dbf6a8349, "A".
  - Architecture plan review: REVISE, then APPROVE (amendment `arch-credentials`: bench/scrub.py).
  - RED: NEEDS_REVISION, then READY. GREEN: AC-01..AC-12 committed through `h commit`.
  - G0b red on the first run: `python3 bench/smoke.py` lost its `bench` import (fixed, with a test).
    The second run also hit a Docker Hub outage (auth.docker.io 500); the rerun was green.
  - G2:
    - architecture APPROVE;
    - tdd NEEDS_REVISION, then READY;
    - security CHANGES_REQUIRED (a timed-out trial could outlive the scrub), then CHANGES_REQUIRED
      (an interrupt skipped the cleanup; a failed removal was silent), then PASS.
  - `h gate full` GREEN.

## Current state
Done: PR #127 merged as 87f9bd5 on 2026-12-11; `h review finalize` set `done` and released the
guard; merge pause 435c10dd141b resolved `merged`.

## Next steps
None for this ticket. Real model trials continue in #126; the leftovers are on #102, #107, #110.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | approval b75dbf6a8349 (A); WF-98/99 FU-1, FU-3; WF-100 FU-1 | new_ticket: real model trials (the Claude CLI and auth in the task image, the first real quick run, the `--continue` and `~/.claude` checks, cost and tokens from the agent) | #126 |
| FU-2 | G2 security PASS P3 (a second Ctrl-C during the grace wait skips the SIGKILL and the folder removal); the accepted residual (a container left running after SIGKILL is not checked with `docker ps`) | comment_on #102 (time caps and infrastructure errors) | #102 |
| FU-3 | NFR-91-05 (2 trials at a time); trials run one after another | comment_on #107 (the baseline measures the time targets) | #107 |
| FU-4 | G2 architecture note: ADR-0007 commits a run's data, but `bench/results/` is ignored whole | comment_on #110 | #110 |
| FU-5 | G2 tdd: ab's `ValueError` arm (InvalidMeasure/InvalidRecords) is unreachable through `ab.main` | drop: record.write writes only directed, well-formed records; AC-09 and AC-11 cover compare's refusals | — |
| FU-6 | G2 tdd: the inner `without_secrets` in `_harness_failure` is redundant | drop: kept as defense in depth for a direct call | — |
| FU-7 | G2 architecture: `python3 -m bench.ab` would avoid the sys.path insertion | drop: no top-level name shadows a stdlib module today; the script form is the documented one | — |

## Post-mortem
### What went wrong
- **The plan review took four rounds.** The scrub on every exit, the failed-trial rule and the
  report's bytes were all left unsaid until the reviewer asked.
- **The first plan split the credential vocabulary across three modules.** The architecture
  review moved it to `scrub`.
- **I wrote production code while the RED review ran.** That forced a stash to re-prove RED after
  the test fixes. Cheap, but out of order.
- **In-process tests hid that `python3 bench/smoke.py` (and `ab.py`) no longer imported `bench`.**
  G0b's subprocess tests caught it.
- **Security, three rounds:**
  1. a timeout killed only `uvx`, so Harbor and its container could write after the scrub;
  2. my fix, a new process group, made Ctrl-C bypass the cleanup;
  3. a failed removal was silent.

  Each one was reproduced by a test before its fix.
### Finding files
- Harbor's mount behaviour comes from WF-100's evidence; the fake Harbor's layout is in WF-97's
  prototype notes.
### Missing automated checks
- Nothing runs every `bench/*.py` that has a `__main__` as a script (only smoke's own tests did).
### Standards
- A subprocess that may hold a credential runs in its own process group. Every abnormal exit stops
  the group and removes what it can write to; a failed removal is loud.
- Test negative output claims at file-descriptor level, not only `sys.stdout`.
### Expensive calls
- G0b with real trials: 170–300 s, run four times (once red on the import, once on a Docker Hub
  outage).
### Instructions that changed nothing
- None noted.
### Missing information
- Whether Harbor tears down its containers on SIGTERM (assumed; FU-2).
### Memory queue
- benchmark-plan.md: WF-101 done (PR pending). `bench/ab.py` is the command. The credentials live
  in `scrub` (`AUTH_VARS`, `credential`, `without_secrets`). Harbor runs in its own process group,
  and a timeout or interrupt removes the trial's folders. Real model trials are the new FU-1
  ticket. Next: the FU-1 ticket, or #102.

## Agent Outputs

### 2026-12-11T19:39:59+00:00 — tdd-reviewer <!-- agent-json:7e5a4c4e39 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The 'Then report.md holds compare's measures table for those 2 tasks' step does not map to one assertion. compare's measures table has one row per measure, not per task. Only the pass table is per task.",
        "The stdin-closed mechanism is not stated. ab.main runs in-process, so the AC must say how stdin is closed: a subprocess with stdin=DEVNULL, or sys.stdin swapped for a closed stream.",
        "The plan item wraps record.write as a spy. That only works if ab calls it through the module attribute (bench.record.write), not after `from bench.record import write`. The plan must state this binding, or the spy watches nothing.",
        "The AC does not say where smoke's Harbor jobs go. AC-08 says the run folder holds jobs/, but the AC does not say whether that includes smoke's trial folders."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Then: report.md equals compare.render(compare.compare(<a/records.jsonl>, <b/records.jsonl>)), recomputed by the test from the written files. Its task table lists exactly the 2 first tasks. The 4 model-trial argv lines carry --ak ref=<base sha> / <head sha> in the order schedule(tasks[:2], 1) gives. Exit 0. Run with stdin=subprocess.DEVNULL (or sys.stdin a closed StringIO). The spy patches bench.record.write.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The seam is a pure function. Nothing ties ab.main's executed order to schedule(), so main could ignore it and AC-02 would still pass.",
        "The level-to-schedule mapping (full = every task × 3 repeats per FR-91-01 / PRD l.67; quick = first 2 tasks × 1) is never stated in the AC set. No test proves that main at level full uses every task and 3 repeats.",
        "The pair order (task-major or repeat-major) is unpinned. It is testable as a property, but drift protection is better repeat-major. State the order you want."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add a row through bench.ab.main(argv) at level full with a 2-task suite: the fake Harbor's argv log holds 12 model trials, and their (task, ref) order equals schedule(tasks, 3) mapped a→base sha, b→head sha. State the levels table in the command header.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The row 'an auth value shorter than 8 characters' is ambiguous: which variable? scrub.secrets (bench/scrub.py:37-49) raises for ANY of the three SECRET_VARS shorter than 8, and record.write calls it only after every trial ran. If preflight checks only the selected variable, a short unused ANTHROPIC_AUTH_TOKEN refuses the run late, after the trials have spent tokens. Specify that any of the three, when set and shorter than 8, means exit 2 before any trial, with stderr naming that variable and not its value.",
        "A row is missing: a suite with no task, or with fewer tasks than the level needs (the real suite bench/tasks/ holds 1 task, and quick asks for 2). Say whether this refuses (exit 2) or runs on what exists.",
        "The Docker check command is not named. Say which argv `--docker` is called with (e.g. `<docker> info`) so the fake can be written.",
        "'stderr naming the ref' is unclear: say whether that is the ref string as given."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add rows: '| ANTHROPIC_AUTH_TOKEN set to a 5-character value under auth api-key | ANTHROPIC_AUTH_TOKEN |' and '| a suite with no task | suite |' (plus the 1-task quick decision).",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "'smoke's failure line is printed' does not name the stream or the text. Pin it: stdout holds '<task>: oracle: reward 0.0, expected 1' (smoke.check's format, bench/smoke.py:132-134).",
        "The AC does not say whether a run folder (with smoke's jobs/) is left behind when smoke fails.",
        "The happy path of level smoke ('Level smoke runs smoke only and writes no report', exit 0) has no AC."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add a row or AC: level smoke with all checks passing exits 0, the argv log holds only smoke's 4×N calls (no --ak mode=model), and no report.md is written.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Security invariant. The entry points are incomplete: only the Harbor process and the agent execs are listed. Every other subprocess ab spawns must have its own row with 'none of the three': `harbor --version`, the `--docker` check, the git ref resolution, the scratch `install.py` (it runs the base and head refs' installer on the host), and gh.",
        "The channels are incomplete: ab's own stdout and stderr are not covered. smoke.run_trial copies Harbor's last stderr line into Trial.error (bench/smoke.py:56-57), and record.build copies exception_info.exception_message into the record. If ab prints either, a credential the agent echoed reaches the terminal or the CI log. Add: with the fake Harbor echoing the credential to its stderr and into exception_info, ab's stdout and stderr hold no credential value.",
        "The channels are incomplete: the gh post is not covered. The body gh read (AC-06's capture) must hold no credential value, which requires the post to happen after the scrub. State that order.",
        "The harness agent pass-through (bench/harbor_agents/harness.py: --ak auth → harness_trial.run(auth=…, environ=os.environ)) is tested by no row. HarnessAgent imports harbor and no test instantiates it today, so deleting that line leaves every planned test green. Either add a test that stubs harbor.agents.base in sys.modules and runs HarnessAgent.run against RecordingEnv, or flag it as verifiable only with a real Harbor (check 7).",
        "The row for harness_trial.run with auth=None (the existing callers) is missing: each exec's env holds none of the three, and the cycle env stays exactly {ANTHROPIC_MODEL, PERMISSION_MODE}.",
        "The edge where the selected variable is absent from `environ` inside harness_trial.run (StepError naming it, nothing exec'd) has no row.",
        "The FAKE_HARBOR_ENV log must be written outside the run folder, or the byte walk would be checking the test's own log. State this in the plan."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add Examples rows: '| subscription or api-key | harbor --version, the docker check, git, the scratch install, gh | each process environment | none of the three |'; '| either | ab's stdout and stderr, fake Harbor echoing the credential to stderr and exception_info | the captured text | none |'; '| either | gh's body file | the captured body | none |'; '| none (auth=None) | harness_trial.run's execs | each exec's env | none of the three |'. Add a seam test for HarnessAgent with a stubbed harbor module.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "The negative row is missing: without --pr, gh is never called. The fake gh's argv log must be empty."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add row: no --pr → fake gh log has 0 lines and exit 0.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "'stderr names the failed post (gh's exit code)' is not concrete. Pin it: stderr contains 'gh' and 'exit 1'.",
        "A row is missing: --gh names a missing program (FileNotFoundError). It should give the same outcome (report kept, exit 0) and must not raise."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Examples: | gh exits 1 | 'exit 1' | and | --gh names a missing program | 'gh' |; both keep report.md and exit 0.",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "The AC must run with the default --results (no flag). Otherwise it does not prove that the default is bench/results/.",
        "The test writes into the real checkout. It must remove only its own run folder (identified by its sha7 pair and timestamp) and must not depend on other entries under bench/results/. The AC does not say what happens when two runs collide in the same UTC second; state refuse or suffix."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "When ab.main runs without --results (cwd-independent, ROOT/bench/results/)… Then `git status --porcelain --untracked-files=all -- bench/results` prints nothing, while the run folder holds jobs/, a/records.jsonl, b/records.jsonl and report.md. Cleanup removes that run folder only.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "The AC does not name the exception class. Name it (e.g. compare.InvalidMeasure, already a ValueError) so the CLI keeps catching it. The CLI must map it to exit 2 (compare.main catches only FingerprintMismatch and InvalidMeasure, bench/compare.py:205).",
        "'Every measure in exactly one table' would pass with a measure in the wrong table. State the higher-is-better set ({pass, tests_passed, completed}) so a misplaced measure fails.",
        "WF-96 FU-3 (compare's CLI raises on a bad file) is routed to this ticket in Context but has no AC."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Then HIGHER_IS_BETTER == {pass, tests_passed, completed} and LOWER_IS_BETTER == set(MEASURES) − that. compare raises InvalidMeasure naming the measure. compare.main on it, or on an unreadable or non-JSON records file, exits 2 with 'compare: refused: …' and no traceback (WF-96 FU-3, as its own AC or as rows here).",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The usage line names exit 2 for a fingerprint mismatch, but no AC covers it. Case: the fake Harbor writes a different config.agent.model_name for base and head. Expected: exit 2, stderr names 'model', and the records are kept, no report.md.",
      "suggested_name": "test_a_fingerprint_mismatch_refuses_the_report_and_keeps_the_records",
      "target": "bench/ab.py::main (fingerprint mismatch)"
    },
    {
      "blocking": true,
      "missing": "No AC covers the happy path of level smoke (exit 0, no model trial, no report).",
      "suggested_name": "test_level_smoke_runs_smoke_only_and_writes_no_report",
      "target": "bench/ab.py::main --level smoke"
    },
    {
      "blocking": true,
      "missing": "Nothing proves that main executes schedule()'s order or that full uses every task × 3 repeats.",
      "suggested_name": "test_full_runs_every_task_three_times_in_schedule_order",
      "target": "bench/ab.py::main ↔ bench/ab.py::schedule"
    },
    {
      "blocking": true,
      "missing": "No test covers the auth/environ pass-through, so deleting it leaves every test green (AC-05).",
      "suggested_name": "test_the_harness_agent_passes_auth_and_the_process_environment",
      "target": "bench/harbor_agents/harness.py::HarnessAgent.run"
    },
    {
      "blocking": true,
      "missing": "These AC-05 channels have no Examples row: ab's output, gh's body, and the environments of harbor --version, docker, git, install.py and gh.",
      "suggested_name": "test_no_credential_reaches_ab_output_or_auxiliary_processes",
      "target": "bench/ab.py stdout/stderr, gh body, non-trial subprocess envs"
    },
    {
      "blocking": true,
      "missing": "WF-96 FU-3 is routed here but has no AC: a bad records file must exit 2, not raise.",
      "suggested_name": "test_compare_cli_refuses_an_unreadable_records_file",
      "target": "bench/compare.py::main"
    },
    {
      "blocking": false,
      "missing": "The callers of harness_trial.run are listed incompletely: tests/test_bench_record_ac10.py:64 and tests/test_bench_harness_ac01.py:66 are missing. The callers of smoke.run_trial are also incomplete: tests/bench_smoke_support.py:64 and tests/test_bench_smoke_ac04.py:113 are missing. All of these calls are keyword or positional-prefix, so no break is expected. tests/test_bench_record_ac11.py:27 feeds real records to compare.main; it is unaffected once every MEASURES name is directed. The compare sweep deferred 'to RED' can be answered now: no hit. tests/test_bench_compare_ac0{1..8} and bench_support.record_set use only pass, tests_passed, completed, cost_usd, tokens and minutes, all of them in record.MEASURES. The scope-sweep.md checklist itself has no item ids, so no id is missing.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/fake_harbor.py; planned in allowed_paths. argparse requires verb and -p today, so `--version` must be handled before parse.",
      "requirement": "fake Harbor: `--version`, FAKE_HARBOR_ENV (records the credential variables' values to a log outside the run folder), an echo knob (writes the credential into the trial folder, its stderr and exception_info)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Neither exists yet. Planned in tests/bench_ab_support.py (allowed).",
      "requirement": "fake gh recording argv and the body file's content; fake docker (exit 0/1)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py. Note that harness_trial.run resolves refs against ROOT, not root=; that is harmless with the fake Harbor.",
      "requirement": "test git repo with refs: one ref without install.py, one with an install.py that exits 1, one valid (ab.main(argv, root=…))",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py. The real suite holds only plain-feature.",
      "requirement": "a 3-task and a 2-task suite fixture (copies of bench/tasks/plain-feature with human.toml and harness.toml)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_record_support.py:207 walk_bytes",
      "requirement": "outside byte walk",
      "status": "EXISTS"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_harness_support.py:61 RecordingEnv (records env per exec)",
      "requirement": "recording Harbor environment for the exec envs",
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

### 2026-12-11T19:43:08+00:00 — tdd-reviewer <!-- agent-json:ea35fe1c9a -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Revision-1 findings resolved: concrete Then, sys.stdin a closed stream, record.write called through the module attribute, smoke's jobs under jobs/smoke/.",
        "New, minor: 'report.md equals compare.render(...) after the report header' never says what the header is. As written, the test can only assert endswith(), and the header itself is unpinned.",
        "New, minor: the defaults (model claude-sonnet-5-5, machine $BENCH_MACHINE or 'unlabelled') are stated in the header, but no Then asserts them. The plan item checks '-m <model>' generically."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Then: report.md == <one stated header line> + '\\n' + compare.render(compare.compare(a, b)). With no --model and no BENCH_MACHINE, each model trial's argv holds '-m claude-sonnet-5-5' and each record's fingerprint.machine == 'unlabelled'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Revision-1 findings resolved: a main-level row at level full, repeat-major order, and the level table in the header."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Revision-1 findings resolved: the short-variable row (any variable, name without value), the empty suite, '<docker> info', and the ref as given.",
        "New, minor: with root=<test repo>, the header does not say whether the default results folder follows root or stays in this checkout's bench/results/. The 'no run folder is created' check needs to know where to look. Either pass --results <tmp> in every row, or state that results default to <root>/bench/results/.",
        "New, minor: in the 5-character ANTHROPIC_AUTH_TOKEN row, pick a value that cannot occur in the rest of stderr (not e.g. 'abcde'), or the 'not its value' assertion is weak."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Every row passes --results <tmp>; Then: <tmp> has no entries. Short token value: e.g. 'Zq9#x'.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Revision-1 findings resolved: the stdout line is pinned, jobs/smoke/ is kept, and the level-smoke happy row is added.",
        "New, non-blocking: smoke.check's harness trial installs ref HEAD of this checkout and compares against ROOT's HEAD:template/.harness/bin (bench/smoke.py:113,150-151), not against BASE or HEAD of the run. State in the plan that ab's smoke checks the checkout and that the base and head installers are proven by the AC-03 scratch install. Otherwise a reader assumes smoke validated the refs being compared."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Header: 'Smoke runs smoke.check per task against this checkout (as WF-97 defines it); the refs' installers are checked by the preflight scratch install.'",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Revision-1 findings resolved: the auxiliary-process row, auth=None, the missing token, HarnessAgent with harbor stubbed, ab's stdout and stderr, the gh body, and the fake logs kept outside the run folder.",
        "Entry point missing: `tar` (harness_trial._export pipes git archive into tar, bench/harness_trial.py:142-144, and the AC-03 scratch install reuses _export). The header says 'every other subprocess', so tar needs its own place in the auxiliary row.",
        "The observation is unstated for processes the test does not own. Fake docker and gh, and the test repo's install.py, can log their own env. Real git and tar cannot. Name the outside observation, e.g. a shim directory first on PATH whose git and tar log os.environ's three variables and exec the real binary.",
        "The channel list covers only the happy path. A run that exits without a report (AC-10's fingerprint mismatch, exit 2, after model trials whose jobs/ hold echoed credentials) is not covered. The header only promises a scrub 'after the records and the report are written'. See the blocking gap."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Auxiliary row: '`harbor --version`, `docker info`, git, tar, the scratch install.py, gh'. Plan item: a PATH shim logs each of them to a file outside the run folder. Add a channel line: 'after a fingerprint mismatch (AC-10) no file under the run folder holds a credential value (walk_bytes)'.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Revision-1 finding resolved: the no --pr row."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Revision-1 findings resolved: 'gh' and 'exit 1' are pinned, and the missing-program row is added."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "Revision-1 findings resolved: the default results, cleanup of its own run folder only, and the -N suffix for collisions.",
        "New, minor: no --results also implies the default root, so the refs must resolve in this checkout, and the AC-03 scratch install runs the real install.py of those refs. State which refs the test uses (e.g. HEAD HEAD) and that the real scratch install is accepted at this cost."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Given: `ab.main(['HEAD','HEAD','--level','quick','--tasks',<2-task suite>,'--harbor',<fake>,'--docker',<fake>])` with no root or --results.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "Revision-1 findings resolved: the sets are explicit, InvalidMeasure is named, and FU-3 moved to AC-11."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [
        "The fake Harbor writes no `config` today, and record.build reads fingerprint.model from result.json config.agent.model_name (bench/record.py:140). The fake's plan is keyed '<task>:<agent>' (tests/fake_harbor.py:69). That key cannot tell base from head, or a model trial from smoke's harness trial: both use HarnessAgent on the same task. The planned 'model knob' must be keyed by the `--ak ref=` value (or by mode+ref).",
        "Missing Then: after this exit-2 path, the run folder is scrubbed (no credential bytes under jobs/). See the blocking gap."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "fake_harbor: `model_by_ref: {<sha>: <name>}` written as config.agent.model_name. Then adds: 'and walk_bytes(run folder) holds no credential value'.",
      "testable": true
    },
    {
      "ac": "AC-11",
      "issues": [
        "A likely traceback is missing from the rows: a JSON object without `fingerprint` or `measures` (e.g. `{}`) raises KeyError in _check_fingerprints (bench/compare.py:138). A file that is not UTF-8 raises UnicodeDecodeError in _load (bench/compare.py:192). Both are bad records files under FU-3.",
        "Minor: say whether the bad file is A, B or both (one row each, or 'as A' throughout)."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Add rows: '| a JSON object without fingerprint |', '| bytes that are not UTF-8 |'. State 'as the A argument'.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Security invariant. The header scrubs the run folder only 'after the records and the report are written'. AC-10's fingerprint mismatch exits 2 with no report, after model trials whose Harbor jobs (transcripts, the fake's echo) sit under jobs/, outside the a/ and b/ folders that record.write scrubs (bench/record.py:326-330 scrubs results_dir only). No AC asserts a scrub on that path. Any other early exit after the model trials (a record.write ScrubError, an exception mid-run) is unstated too. State that the whole-folder scrub runs on every exit after the first model trial, and assert it on the mismatch path with walk_bytes and the echo knob.",
      "suggested_name": "test_a_fingerprint_mismatch_leaves_no_credential_in_the_run_folder",
      "target": "bench/ab.py::main (exit paths without a report)"
    },
    {
      "blocking": true,
      "missing": "No AC says what an unattended run does when a model trial fails: Harbor writes no result.json, sets exception_info, or the program dies. Does the run continue? Is the trial recorded (missing measures) or dropped? Which exit code results? The header prints '<NN> <a|b> <task> r<k>: error' for it, but no Then asserts that line or the reward line, so a main that prints nothing passes AC-05's stdout check. Retries are WF-102, but the no-retry behaviour belongs here. Add an AC with a fake Harbor plan where one model trial has `no_result` and another has an `exception`: stdout holds exactly the per-trial lines (reward / error) in schedule order, the run continues, the report is written with that trial counted as missing, and the exit code is 0.",
      "suggested_name": "test_a_failed_model_trial_prints_error_and_counts_as_missing",
      "target": "bench/ab.py::main (a model trial that fails)"
    },
    {
      "blocking": false,
      "missing": "The '-N' suffix when the run folder name is taken has no AC. It is reachable by pre-creating the folder with a clock seam (the clock is an external boundary, so a double is allowed).",
      "suggested_name": "test_a_taken_run_folder_name_gets_a_numeric_suffix",
      "target": "bench/ab.py::main (run folder name)"
    },
    {
      "blocking": false,
      "missing": "Revision-1 sweep finding resolved: the caller lists are complete and the compare sweep is answered. .harness/checklists/scope-sweep.md defines no item ids, so no id is missing.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/fake_harbor.py. The plan key is '<task>:<agent>' (line 69), and there is no config block in result.json (lines 88-97). Planned in allowed_paths.",
      "requirement": "fake Harbor: `--version` before argparse, the FAKE_HARBOR_ENV log, a per-ref `model` knob writing config.agent.model_name, an echo knob (trial folder, stderr, exception_info), and outcome keys that tell model-mode trials from smoke's harness trial",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed). The git/tar shim is not mentioned in the plan.",
      "requirement": "fake gh (argv + body content), fake docker (exit 0/1), and a PATH shim for git and tar that logs the env for AC-05",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed).",
      "requirement": "test git repo with refs: valid, without install.py, with an install.py that exits 1 (and logs its env)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py. The real suite holds only plain-feature.",
      "requirement": "2- and 3-task suite fixtures",
      "status": "INCOMPLETE"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_record_support.py:207 walk_bytes",
      "requirement": "outside byte walk",
      "status": "EXISTS"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_harness_support.py:61 RecordingEnv",
      "requirement": "recording Harbor environment for the exec envs",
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

### 2026-12-11T19:44:46+00:00 — tdd-reviewer <!-- agent-json:6e65c86064 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Revision-2 findings resolved: the header line is pinned, report.md = header + blank line + compare.render(...), the defaults are asserted (-m claude-sonnet-5-5, machine 'unlabelled'), and the -2 suffix goes through the ab.now clock seam."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Revision-2 findings resolved: every row passes --results <tmp>, which must stay empty, and the short value is 'Zq9#x'."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Revision-2 finding resolved: the header says smoke checks the checkout and that the preflight scratch install checks the refs' installers."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Revision-2 findings resolved: tar is in the auxiliary row, a PATH shim for git and tar logs outside the run folder, the mismatch-path walk_bytes line is added, and the header's finally-scrub covers every exit."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "Revision-2 finding resolved: HEAD HEAD, with the real scratch install accepted.",
        "New, minor: the scratch install uses the first task's harness.toml (AC-03 plan item), so the 2-task suite fixture must carry a harness.toml that HEAD's real install.py accepts. State this in the bench_ab_support fixture note."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [
        "Revision-2 findings resolved: a model_by_ref knob keyed by the --ak ref= value, the plan keyed by mode, and a walk_bytes Then.",
        "New, minor: allowed_paths for tests/fake_harbor.py still says 'a `model` knob'. Rename it to `model_by_ref`, and add the mode/ref keying of outcomes, which AC-12 also needs."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-11",
      "issues": [
        "Revision-2 findings resolved: the '{}' row, the non-UTF-8 row, and the bad file as A."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-12",
      "issues": [
        "Contradiction on stdout: 'stdout holds exactly one line per model trial', but the header prints the report after the scrub, and smoke prints too (AC-04 shows a smoke line on stdout). Taken literally, the assertion can never pass. Pin it as: the lines matching '^\\d\\d [ab] ' are exactly the N trial lines in schedule order.",
        "Contradiction on the report: the header defines report.md as the header line + a blank line + compare.render(...). The 'Trials without a result' section is not produced by compare.render (bench/compare.py:172-188), so where it goes, and in what format, is unstated. AC-01's equality cannot then also cover this case. State it, e.g. 'when any task was dropped, report.md is header + blank + render + \"\\n## Trials without a result\\n\" + one \"- <task> r<k>\" line per dropped (task, repeat)', and assert equality against that recomputation.",
        "The trials are not pinned. If the no_result trial and the exception trial land on the same (task, repeat), the pair is dropped and 'the trial with the exception counted with its missing measures' cannot be observed. Name them: e.g. at level quick with tasks t1 and t2, (t1, a, r1) has an exception and (t2, b, r1) has no_result.",
        "'Counted with its missing measures' has no assertion. Make it observable: a/records.jsonl holds a t1 r1 record whose measures (the ones record.build cannot read from an exception result) are null or absent; neither side's records hold t2 r1; and the report's measure rows show the matching 'missing' count.",
        "Header wording: 'a task left with no record on either side' reads as 'neither side has one'. The intent is 'on one side or both': say so."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "Given quick, 2 tasks, the fake keyed by ref: (t1, base) exception 'boom', (t2, head) no_result. Then the stdout lines matching '^\\d\\d [ab] ' are exactly '01 a t1 r1: error', '02 b t1 r1: reward <x>', … in schedule order; a/records.jsonl and b/records.jsonl hold only t1 r1, with A's unreadable measures missing; report.md == header + '\\n' + render(compare(written a, b)) + the stated 'Trials without a result' section listing 't2 r1'; exit 0.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Edge case, non-blocking: if every pair is dropped, the records are empty on both sides, and compare/render gets empty lists. The exit code and the report content are unstated. One row in AC-12 (every model trial no_result) would settle it.",
      "suggested_name": "test_every_trial_without_a_result_still_writes_a_report",
      "target": "bench/ab.py::main (every task dropped)"
    },
    {
      "blocking": false,
      "missing": "None. .harness/checklists/scope-sweep.md defines no item ids, and the caller lists are unchanged from revision 2.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/fake_harbor.py is planned in allowed_paths. Align the allowed_paths knob names.",
      "requirement": "fake Harbor: --version, FAKE_HARBOR_ENV, a model_by_ref knob writing config.agent.model_name, an echo knob, and outcomes keyed by mode and ref (AC-10 and AC-12; today the key is '<task>:<agent>', tests/fake_harbor.py:69)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed); now named in AC-05.",
      "requirement": "fake gh, fake docker, PATH shim for git and tar logging the env outside the run folder",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed).",
      "requirement": "test git repo with refs (valid, without install.py, failing install.py); 2- and 3-task suites with a harness.toml that HEAD's real install accepts (AC-08)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_record_support.py:207 walk_bytes",
      "requirement": "outside byte walk",
      "status": "EXISTS"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_harness_support.py:61 RecordingEnv",
      "requirement": "recording Harbor environment for exec envs",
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

### 2026-12-11T19:45:42+00:00 — tdd-reviewer <!-- agent-json:d3b7e78620 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "Revision-3 finding resolved: the bench_ab_support note (allowed_paths) says the suites copy plain-feature, whose harness.toml HEAD's real installer accepts."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-10",
      "issues": [
        "Revision-3 finding resolved: allowed_paths now names the model_by_ref knob and outcomes keyed by mode and the --ak ref= value."
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-11",
      "issues": [],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-12",
      "issues": [
        "Revision-3 findings resolved. Stdout is matched on '^\\d\\d [ab] ' in schedule order. The trials are pinned: (t1, base) exception, (t2, head) no_result. The records content is stated: only t1 r1, with A's unreadable measures null. This matches record.build, which sets an unreadable measure to None (bench/record.py:308-320). Report equality is recomputed from the written files plus the stated section. The header now says 'on one side or both'. An every-trial-no-result row is added (exit 0, empty records files). record.write with no trials writes an empty file (bench/record.py:326-340).",
        "New, non-blocking: the exact bytes of the every-pair-dropped report are ambiguous. The header defines the section as starting with '\\n' ('\\n## Trials without a result\\n'). That leaves 'the header line, a blank line and that section' open to two readings: 'header\\n' + '\\n' + '\\n## …' (two blank lines) or 'header\\n\\n## …' (the section's leading newline is the blank line). Row 2 asserts equality, so pin one string. The same applies to row 1: does compare.render's output end in '\\n' before the section's '\\n'?"
      ],
      "route": "none (no [runtime]; tests only)",
      "route_plausible": true,
      "suggested_fix": "State the full report string for the no-comparison case, e.g. report.md == '<header>\\n\\n## Trials without a result\\n- t1 r1\\n- t2 r1\\n'. For the case with a comparison, state it as render(...) + '\\n## Trials without a result\\n' + lines, where render's output ends in '\\n'.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Pin the exact byte layout of the 'Trials without a result' report when every pair is dropped, and where it joins compare.render's output (see AC-12).",
      "suggested_name": "test_every_trial_without_a_result_still_writes_a_report",
      "target": "bench/ab.py::main (report section bytes)"
    },
    {
      "blocking": false,
      "missing": "None. .harness/checklists/scope-sweep.md defines no item ids, and the caller lists are unchanged from revision 3.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/fake_harbor.py, planned in allowed_paths with the knob names now aligned",
      "requirement": "fake Harbor: --version before argparse, FAKE_HARBOR_ENV, outcomes keyed by mode and --ak ref=, a model_by_ref knob written as config.agent.model_name, an echo knob",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed)",
      "requirement": "fake gh, fake docker, a PATH shim for git and tar that logs the env outside the run folder",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py (allowed)",
      "requirement": "a test git repo with refs (valid, without install.py, with a failing install.py); 2- and 3-task suites copied from plain-feature",
      "status": "INCOMPLETE"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_record_support.py:207 walk_bytes",
      "requirement": "outside byte walk",
      "status": "EXISTS"
    },
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_harness_support.py:61 RecordingEnv",
      "requirement": "recording Harbor environment for the exec envs",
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

### 2026-12-11T19:56:37+00:00 — architecture-reviewer <!-- agent-json:65d1456177 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005 layering) and ADR-0006 (code tree): nothing in the plan touches template/, install.py or the running copy. allowed_paths (plan lines 240-255) stays within bench/, tests/, .gitignore, tools/module_view.py and docs/architecture-implementation.md. bench/ is outside the installed harness under ADR-0007, so the Entry/Commands/Core rule does not apply to it.",
    "ADR-0007 'the harness under test is never modified': kept. The auth plumbing goes in bench/harness_trial.py and the harness agent, and the token reaches the cycle, resume and persona execs through exec env, never through --ak (which Harbor records in config.json).",
    "ADR-0007 'transcripts and logs stay local': covered by bench/results/ in .gitignore (AC-08).",
    "NFR-91-02: the whole-folder scrub runs in a finally on every exit, before the report is printed or posted. This fixes a real gap: record.write scrubs only results_dir (bench/record.py:326-330), not jobs/.",
    "R-02: nothing in the plan names private/ content."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "The plan puts AUTH_VARS (auth mode -> credential variable) and credential_env in harness_trial (plan lines 302 and 368-371), and ab imports AUTH_VARS from there (line 299). bench/scrub.py:1 says it holds 'The credential definitions of the benchmark'. It already owns SECRET_VARS (bench/scrub.py:27) and imports nothing from bench, so every module can depend on it. With the plan, the credential vocabulary is split across two modules (ADR-0001). ab's preflight would also depend on the trial-steps module just to learn which variable an auth mode needs.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:368",
      "remediation": "Move AUTH_VARS next to SECRET_VARS in bench/scrub.py, plus a pure helper that returns {var: value} for a mode or raises a scrub-level error naming the variable. harness_trial.run then turns that error into StepError at its own boundary. ab, harness_trial and the harness agent all read the mapping from scrub. No new import edge is needed: harness_trial already gains scrub in the map.",
      "severity": "MAJOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "The same security rule is planned three times: 'an environment with SECRET_VARS removed, optionally keeping one'. It appears as harness_trial._host_env (plan line 374), as smoke.run_trial's credential-free default env (line 306-307) and as ab.clean_env(environ, keep=()) (line 342). AC-05 is the security invariant (NFR-91-02). If three copies drift, for example a fourth variable added to SECRET_VARS but not handled by every copy, a credential leaks into a subprocess and no structural rule catches it.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:374",
      "remediation": "Have one owner, bench/scrub.py. Add a single function there: the environment minus SECRET_VARS, keeping the named variables. smoke, harness_trial and ab all call it, and none of them builds its own filtered environment. That way smoke does not need to import ab or harness_trial.",
      "severity": "MAJOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "ab reaches into harness_trial internals. It calls the private _export (bench/harness_trial.py:141) and uses GIT (bench/harness_trial.py:56), which is the shell prefix for git commits inside the trial container, to commit a host-side scratch repository (plan lines 117-119, 383-384). The scratch install also restates the install argv 'python3 install.py <repo> --ci none --config <harness.toml>', which harness_trial already owns (bench/harness_trial.py:225). Knowledge of how a ref is exported and installed (INSTALLER_PATHS, the installer flags, the commit identity) would then live in two modules. A change to the trial's install step would silently stop matching the preflight that claims to check it ('a ref with another config schema fails here, not in a trial').",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:299",
      "remediation": "Make the host-side install check a public function of harness_trial, for example one that takes a commit, the root and a config path and raises StepError naming 'install' and the ref. It reuses _export, INSTALLER_PATHS and the same installer argv that run() uses. ab calls only that function plus resolve. It imports no underscore name and no container shell constant.",
      "severity": "MAJOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The plan adds compare.LOWER_IS_BETTER as a literal copy of set(record.MEASURES) - HIGHER_IS_BETTER (plan lines 389-390), and compare.compare starts refusing an undirected measure. compare.py:6 says this module 'owns the format; the record builder writes to it'. Yet the list of measure names stays owned by record.MEASURES, and only a test (AC-09) keeps the two in sync. The stricter contract itself is sound and fits compare's ownership of the format: the scope sweep shows no current caller breaks.",
      "location": "bench/compare.py:24",
      "remediation": "Acceptable as planned, with AC-09 as the binding. Cleaner still: give the measure vocabulary one owner. compare, as the format owner, would hold both direction tables, and record would derive MEASURES from them (record -> compare follows the writer-to-format direction and leaves compare dependency-free). Record the choice in the handoff either way.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "The Context cites FR-91-01, 10, 17, 18 and NFR-91-03, 08. It does not cite NFR-91-02 (work/prd/91-benchmark-v0.md:114, 'Results never contain a credential'). Yet the credential routing, the scrub of the whole run folder on every exit, and the credential-free environments of every other subprocess (AC-05, plan steps 4-5) exist for that requirement. Separately, NFR-91-03 (committed data) is cited, but its manifest and results PR are out of scope (WF-110). What this ticket ships is the local-only half, the bench/results/ gitignore in AC-08.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:7",
      "remediation": "Add NFR-91-02 to the traced requirements. Note that this ticket covers only the 'transcripts and logs stay local' part of NFR-91-03, and that WF-110 covers the rest.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The import direction among bench modules is not enforced by any linter in [gates] (tools/module_view.py --check covers the installed layers, as far as the plan shows). The proposed map has no cycle: ab -> smoke, harness_trial, record, compare, scrub; smoke and harness_trial -> scrub; scrub and compare remain leaves. Nothing can be checked at file:line until the diff exists.",
    "smoke.run_trial(..., env=None): the plan does not say whether a given env is the base onto which run_trial still adds PYTHONPATH=ROOT (bench/smoke.py:46-47), or the complete environment. If env is used verbatim, Harbor cannot import bench.harbor_agents.harness in a model trial. Fix the contract: env replaces os.environ as the base, and PYTHONPATH is still prepended.",
    "harness_trial._host_env is specified as 'os.environ minus SECRET_VARS' (plan line 374). ab, by contrast, works from an injected environ (main(..., environ=None)), and resolve and _export take no environ. If the preflight calls resolve and the scratch install with a test-injected environ, the host git and tar calls still read the real process environment. This is harmless for leakage because secrets are removed either way, but the seam is inconsistent. Prefer passing the filtered env explicitly.",
    "allowed_paths is supplied and the plan's Impact Analysis lists only those paths, so the scope check finds nothing outside it. Moving AUTH_VARS and the env helper into bench/scrub.py, as recommended above, would need bench/scrub.py added to allowed_paths through an amendment.",
    "tools/module_view.py:54-60 pins the bench row. The plan regenerates it to name ab.py. If AUTH_VARS and the env helper move to scrub, the row's description of scrub.py ('the credential definitions and the results scrubber') stays accurate."
  ],
  "verdict": "REVISE"
}
```

### 2026-12-11T19:58:07+00:00 — architecture-reviewer <!-- agent-json:99a7fbb9f0 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "NFR-91-02 is now traced (handoff line 12). The design gives every credential a single owner: bench/scrub.py already holds SECRET_VARS (bench/scrub.py:27) and secrets() (bench/scrub.py:37). AUTH_VARS, credential() and without_secrets() go beside them. scrub stays stdlib-only and imports nothing from bench (bench/scrub.py:13), so it stays a leaf that the NFR-91-09 pre-commit scan can still reuse.",
    "The credential path through the trial: the token reaches the cycle, resume and persona execs only through exec env (plan lines 379-383), never through --ak. auth=None leaves today's callers unchanged (AC-05's last rows). The whole-folder scrub in a finally runs before any print or post (plan steps 5-6).",
    "NFR-91-03: only the local-only half is claimed (bench/results/ gitignored, AC-08). The manifest and results PR stay with WF-110 (handoff line 13).",
    "ADR-0005/0006: no change reaches template/, install.py or the running copy. ADR-0007: the harness under test is not modified, and check_install only exports a ref and runs that ref's own installer in a scratch repository.",
    "R-02: nothing in the plan names private/ content."
  ],
  "findings": [
    {
      "dimension": "single-responsibility",
      "evidence": "The revised Credentials block makes scrub.without_secrets 'the only filtered-environment builder', so that 'smoke, harness_trial and ab call it, and none builds its own' (lines 376-378). But ab's public surface still lists `clean_env(environ, keep=())` (line 346), and step 4.3 still builds the model-trial env with `env=clean_env(environ, keep=(var,))` (line 363). That leaves a second public owner of the same security rule in ab, which is exactly what the previous MAJOR asked to remove.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:346",
      "remediation": "Remove clean_env from ab's public surface. Step 4.3 and the gh post (step 6) should call scrub.without_secrets(environ, keep=(var,)) and scrub.without_secrets(environ) directly.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The AC-03 plan checkbox still reads 'the scratch install uses the first task's harness.toml and `harness_trial.GIT` for the scratch repository's commit'. This contradicts line 393 ('ab calls only resolve and check_install: no underscore name, no GIT'). GIT (bench/harness_trial.py:56) is the commit prefix used inside the trial container. The checkbox is what GREEN ticks off, so it could bring back the reach into harness_trial internals that the revision removed.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:408",
      "remediation": "Reword the AC-03 plan item: ab calls harness_trial.check_install(commit, root=..., config=<first task's harness.toml>). check_install makes the scratch commit itself, with its own host-side `-c user.*` identity, and shares INSTALL_ARGS with run's install step. ab does not touch GIT.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "The Impact Analysis still gives bench/harness_trial.py `AUTH_VARS (mode → variable) and credential_env(auth, environ)` (line 306) and a private `_host_env` (line 308). The approved allowed_paths entry (line 245) and scope sweep S-01 (line 261) still name `credential_env`. The revised block (lines 371-393) moves all three into bench/scrub.py (amendment arch-credentials, line 1228). The plan now names two owners for the credential vocabulary, which is the ADR-0001 split the previous review flagged.",
      "location": "work/handoffs/harness/WF-101-bench-ab.md:306",
      "remediation": "Bring the Impact Analysis (lines 305-308), the harness_trial allowed_paths description (line 245) and S-01 (line 261) in line with the revised block. AUTH_VARS, credential and without_secrets belong to scrub. harness_trial gains run(auth, environ), resolve/_export(env), INSTALL_ARGS and check_install, and no credential_env or _host_env. S-01 should sweep the new public names that are actually added (scrub.credential, scrub.without_secrets, scrub.AUTH_VARS, harness_trial.check_install, harness_trial.INSTALL_ARGS).",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The previous MAJORs are resolved in substance. (1) Credential vocabulary: one owner, scrub. (2) Environment filtering: a single without_secrets. (3) ab uses only resolve, check_install and StepError, and INSTALL_ARGS is shared with run's install step (bench/harness_trial.py:225 is the line to refactor). The MINOR on measure directions is recorded with its rationale (plan lines 396-399), and NFR-91-02 is traced. The three findings above are leftover plan text that contradicts the revision, not new design problems.",
    "The dependency map supplied is acyclic: scrub, compare and simulated_human are leaves; record and harness_trial depend on scrub and simulated_human; smoke depends on scrub; ab depends on smoke, harness_trial, record, compare and scrub; harbor_agents/harness depends on harbor and harness_trial. Smoke's new edge to scrub keeps it independent of ab and harness_trial. No linter in [gates] enforces import direction among bench modules (tools/module_view.py --check pins the row text), so the map can only be checked against the diff.",
    "INSTALL_ARGS: run's install step runs inside the container with in-container paths ({SRC}/install.py {APP} ... {CONFIG_TARGET}, bench/harness_trial.py:225), while check_install runs on the host with the export's paths. Only the flag tail (--ci none --config) can be shared. That matches the plan's wording (line 390), but the claim 'a ref with another config schema fails here, not in a trial' only holds if both call sites build their argv from that constant. Verify this in the diff.",
    "harbor_agents/harness passing environ=os.environ to harness_trial.run is consistent with the map: it needs no scrub edge because harness_trial calls scrub.credential.",
    "allowed_paths: bench/scrub.py is admitted only through amendment arch-credentials (line 1228), not in the approved list (lines 243-258). The scope check passes with the amendment in place.",
    "The bench row in tools/module_view.py describes scrub.py as 'the credential definitions and the results scrubber'. That stays accurate after the move. Only the ab.py mention has to be regenerated."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T20:06:55+00:00 — tdd-reviewer <!-- agent-json:8b8dc46a64 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: this test fails even when the code is correct. In a model-mode trial the fake Harbor runs `harness_record()`, which calls `git rev-parse` through PATH. ab hands Harbor `environ`, whose PATH starts with the git/tar shim, plus the credential (plan step 3: `without_secrets(environ, keep=(var,))`). So the shim logs a `git` record whose `vars` hold CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY. Then `test_every_other_subprocess_gets_no_credential` (`for r in version + tools: assertEqual(r['vars'], only(None))`) fails for a git process ab never ran. Fix the fixture, not ab. Either the fake runs its own git with the three VARS removed from its env (or with the shim dropped from PATH), or the shim skips logging when a marker the fake sets is present.",
      "suggested_name": "test_every_other_subprocess_gets_no_credential (fixture fix in fake_harbor.harness_record)",
      "target": "tests/fake_harbor.py:56-61, :113-114 with tests/bench_ab_support.py:143-149; asserted at tests/test_bench_ab_ac05.py:64-70"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: the test repository's refs hold only install.py (and README.md). git archive with a pathspec that matches nothing (`template`, `ci`) exits with 'fatal: pathspec … did not match any files'. So `check_install` raises 'install: <ref>: the export failed' for every ref. Every run that should reach the trials (AC-01, 02, 04, 05, 06, 07, 10, 12) is then refused with exit 2. AC-03's `test_an_installer_that_fails` (tests/test_bench_ab_ac03.py:78-81) passes for the wrong reason: the export fails, not the installer's exit 1. Fix: commit a placeholder under `template/` and `ci/` on `base` before the branches are cut, so all four refs inherit them. Optionally, in the badinstall row, also assert stderr holds `exit 1`, so it cannot pass on an export failure.",
      "suggested_name": "make_repo: base commit carries template/.keep and ci/.keep",
      "target": "tests/bench_ab_support.py:71-95 (make_repo) vs bench/harness_trial.py:148,152 (INSTALLER_PATHS = install.py, template, ci; `git archive … -- install.py template ci`)"
    },
    {
      "blocking": true,
      "missing": "RED negative claim without an outside observation: the AC-05 row says the fake echoes the credential into 'its stderr'. That echo reaches ab only when no result.json is found: smoke.run_trial (bench/smoke.py:55-57) copies Harbor's last stderr line into Trial.error. The plan review named exactly this channel. The echoing run's plan (`t1:model` exception, a result on both sides) never takes that path, so the stderr echo is produced but never consumed, and ab printing Trial.error would stay green. Add a trial with no result (e.g. `t1:model:<head sha>: {no_result: true}`) to the echoing run, or add a second echoing test. Then assert that stdout, stderr, the gh body and the walk_bytes of the run folder hold none of the three values.",
      "suggested_name": "test_a_trial_without_a_result_does_not_leak_harbors_stderr",
      "target": "tests/test_bench_ab_ac05.py:93-101 (Channels.test_no_credential_on_any_channel_after_a_run)"
    },
    {
      "blocking": true,
      "missing": "RED negative claim without an outside observation: 'ab's stdout and stderr hold no credential' is observed only through Python's sys.stdout and sys.stderr objects. A subprocess ab starts without capturing its output (harbor, gh, install.py) writes to the inherited file descriptors 1 and 2, past the StringIO. An echoing Harbor run without capture_output would leak to the terminal or CI log and the test would stay green. Observe at descriptor level: run `ab.main` in a child process (`python -c 'import sys; from bench import ab; sys.exit(ab.main(...))'` with stdin=DEVNULL), or os.dup2 descriptors 1 and 2 onto temporary files for the call.",
      "suggested_name": "run(): fd-level capture of stdout/stderr",
      "target": "tests/bench_ab_support.py:164-180 (run: contextlib.redirect_stdout/redirect_stderr)"
    },
    {
      "blocking": false,
      "missing": "the assertion does not match the AC text: the AC says `StepError` naming CLAUDE_CODE_OAUTH_TOKEN. The test accepts any exception whose str holds the name, so a bare `environ['CLAUDE_CODE_OAUTH_TOKEN']` KeyError passes. Add `assertIsInstance(err, mod.StepError)`.",
      "suggested_name": "test_a_missing_token_is_refused_before_anything_runs (assertIsInstance StepError)",
      "target": "tests/test_bench_ab_ac05.py:190-195 (test_a_missing_token_is_refused_before_anything_runs)"
    },
    {
      "blocking": false,
      "missing": "the AC preamble says 'ab prints no Harbor error text and no record field'. The test filters stdout to the lines matching `^\\d\\d [ab] `, so a printed 'FakeError: boom' line or a dumped record passes. Add `assertNotIn('boom', out + err)`, and check that every non-empty stdout line is either a trial line or a smoke line.",
      "suggested_name": "test_a_failed_trial_prints_no_harbor_error_text",
      "target": "tests/test_bench_ab_ac12.py:22-43"
    },
    {
      "blocking": false,
      "missing": "deletion-weak substring checks. The 'harbor' reason is already inside the missing path `no-such-harbor` and inside the fake's command `…/fake_harbor.py`. The 'docker' reason is inside the fake's path `…/bin/docker`. The 'gh' reason is inside `no-such-gh`. An error that only echoes the command satisfies the check. Name the missing programs neutrally (e.g. `missing-prog`) so the reason word must come from ab. The exit code and no-run-call assertions still hold, so this is not vacuous.",
      "suggested_name": "neutral fake program names in the refusal rows",
      "target": "tests/test_bench_ab_ac03.py:20-36, tests/test_bench_ab_ac07.py:22-28"
    },
    {
      "blocking": false,
      "missing": "over-specific: `assertIs(calls[0]['environ'], os.environ)` refuses a correct pass-through that copies the environment (`dict(os.environ)`). That can cost a GREEN attempt. Consider asserting the credential value is present in the mapping instead of object identity, or keep it and tell the implementer to pass the object itself.",
      "suggested_name": "test_the_agent_passes_the_auth_mode_and_the_process_environment",
      "target": "tests/test_bench_ab_ac05.py:227"
    },
    {
      "blocking": false,
      "missing": "no test checks the `jobs/<NN>-<a|b>-<task>-r<k>/` folder per model trial, or `jobs/smoke/` on a successful run (AC-04 checks `jobs/smoke/` only when smoke fails).",
      "suggested_name": "test_each_model_trial_has_its_own_jobs_folder",
      "target": "tests/test_bench_ab_ac01.py (AC preamble: run folder layout)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/fake_harbor.py:55-61: its own git call inherits the credential and the shim PATH, which pollutes the tool log (first gap)",
      "requirement": "fake Harbor WF-101 knobs (--version, FAKE_HARBOR_ENV, mode/ref outcomes, model, FAKE_HARBOR_ECHO)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_ab_support.py:71-95: refs need template/ and ci/ for harness_trial._export (second gap)",
      "requirement": "test git repository with installable refs",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_harness_support.py, tests/bench_record_support.py",
      "requirement": "RecordingEnv, STEPS, holding/walk_bytes",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T20:09:36+00:00 — tdd-reviewer <!-- agent-json:b39a7b6470 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Possible extra GREEN attempt (not blocking): the stdout check accepts only trial lines and lines starting with 'report: '. Neither the ticket nor the plan (handoff step 6, 'print the report's path') fixes that prefix. An implementation that prints only the path would fail this check while doing what the plan says. Either state the 'report: <path>' format in the plan or GREEN brief, or accept a line that equals or ends with str(run_dir / 'report.md').",
      "suggested_name": "test_an_exception_counts_and_a_missing_result_drops_the_pair (accept the report-path line by its path)",
      "target": "tests/test_bench_ab_ac12.py:30-31"
    },
    {
      "blocking": false,
      "missing": "Weak guard (not blocking): test_a_trial_without_a_result_does_not_leak_harbors_stderr never checks that the fake actually echoed. Its sibling at :99-100 does this with an echo.txt check. If the echo never fired, the clean-channel assertions would pass without proving anything. Add assertTrue(list(the_run(self, w).rglob('echo.txt'))), as the sibling test does.",
      "suggested_name": "test_a_trial_without_a_result_does_not_leak_harbors_stderr (assert the echo fired)",
      "target": "tests/test_bench_ab_ac05.py:103-115"
    },
    {
      "blocking": false,
      "missing": "Small hardening (not blocking): _fd_capture flushes sys.__stdout__ and sys.__stderr__ before the redirect but not inside the finally, before dup2 restores the descriptor. Anything still in those buffers after the call is written to the real terminal, so the capture misses it. Flush both in the finally before os.dup2(saved, fd).",
      "suggested_name": "run(): flush the real streams before the descriptors are restored",
      "target": "tests/bench_ab_support.py:175-181"
    }
  ],
  "infrastructure": [
    {
      "notes": "Finding 1 resolved. /home/gmiki/GitHub/workflow/tests/fake_harbor.py:55-62: harness_record runs git with the three VARS removed. The PATH shim still logs those git calls, but with every var null, which matches only(None) at test_bench_ab_ac05.py:69-70.",
      "requirement": "fake Harbor WF-101 knobs (--version, FAKE_HARBOR_ENV, mode/ref outcomes, model, FAKE_HARBOR_ECHO)",
      "status": "EXISTS"
    },
    {
      "notes": "Finding 2 resolved. /home/gmiki/GitHub/workflow/tests/bench_ab_support.py:79-83: the base commit carries template/README.md and ci/README.md, and every ref inherits them. test_bench_ab_ac03.py:81 also asserts 'exit 1'.",
      "requirement": "test git repository with installable refs",
      "status": "EXISTS"
    },
    {
      "notes": "Finding 4 resolved. /home/gmiki/GitHub/workflow/tests/bench_ab_support.py:167-205 dup2s descriptors 1 and 2 into temporary files, as well as redirecting at Python level.",
      "requirement": "descriptor-level capture of stdout and stderr in run()",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py, tests/bench_record_support.py",
      "requirement": "RecordingEnv, STEPS, holding/walk_bytes",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "resolution_of_previous_findings": {
    "F1 fake's git inherits credential": "resolved (fake_harbor.py:58-62)",
    "F2 refs lack template/ and ci/": "resolved (bench_ab_support.py:79-81). The badinstall row asserts 'exit 1' (test_bench_ab_ac03.py:81)",
    "F3 stderr echo never consumed": "resolved (test_bench_ab_ac05.py:103-115): a head-side no_result model trial with echo on, --pr, assert_clean on argv, run folder, out, err and gh body. With no_result the fake's last stderr line is the echo (fake_harbor.py:113, 120-121). See the non-blocking guard note above",
    "F4 Python-level capture only": "resolved (bench_ab_support.py:167-205)",
    "F5 StepError type": "resolved (test_bench_ab_ac05.py:207)",
    "F6 AC-12 stdout check": "resolved (test_bench_ab_ac12.py:20, 28-31). See the non-blocking 'report: ' prefix note above",
    "F7 neutral program names": "resolved: d-prog, g-prog, missing-prog (bench_ab_support.py:137-139, test_bench_ab_ac03.py:29, test_bench_ab_ac07.py:27). The docker and harbor-version rows assert 'exit 1' and 'exit 3' (test_bench_ab_ac03.py:23, :36)",
    "F8 identity check on environ": "resolved (test_bench_ab_ac05.py:241-243)",
    "F9 jobs layout": "resolved (test_bench_ab_ac01.py:52-62). Tagged AC-01 only, so each file still carries the tag of a single AC"
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T20:20:34+00:00 — architecture-reviewer <!-- agent-json:b5f335abba -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005, layers): bench/ is outside the installed template's three layers. The imports in the diff match the planned dependency map exactly. ab imports compare, harness_trial, record, scrub and smoke (bench/ab.py:53). smoke imports scrub (bench/smoke.py:27). harness_trial imports scrub and simulated_human (bench/harness_trial.py:39-40). harbor_agents/harness still imports only harbor and harness_trial, and gains only stdlib `os` (bench/harbor_agents/harness.py:16). compare gains no import, so it stays a leaf, and so do scrub and simulated_human.",
    "R-02: nothing from private/ and nothing naming the source project appears in the diff.",
    "R-03: the diff touches no guard, Tier B, scope rule or hook.",
    "Credential vocabulary has one owner (plan check 1): SECRET_VARS (bench/scrub.py:27), AUTH_VARS (bench/scrub.py:34), credential() (bench/scrub.py:41) and without_secrets() (bench/scrub.py:54) all live in scrub. No production module repeats a variable name. ab (bench/ab.py:92-97, 162-163, 191), smoke (bench/smoke.py) and harness_trial (`_host_env`, the cred lookup in run) all build their filtered environments through scrub.without_secrets or scrub.credential. The only copies of the variable names are in test code (tests/bench_ab_support.py VARS, tests/fake_harbor.py VARS), where an independent list works as an oracle rather than a second owner.",
    "ab uses no underscore name of harness_trial (plan check 2): it calls only harness_trial.resolve, harness_trial.check_install and harness_trial.StepError (bench/ab.py:121-124). It does not touch GIT, _export or _tail.",
    "INSTALL_ARGS is shared by both install call sites (plan check 3). It is defined once at bench/harness_trial.py:58 and used by check_install (bench/harness_trial.py:180) and by run's container install step (bench/harness_trial.py:276).",
    "FR-91-17 credential flow, structurally: the credential reaches only the model trials' Harbor environment (without_secrets(environ, keep=(var,)) in ab._trials). Inside the trial it goes only to the cycle, resume and persona execs (bench/harness_trial.py:291, 297, 304). The harness agent gets only `--ak auth=<mode>`, never a value. The scrub runs in a `finally` before the report is printed or posted.",
    "Scope: every file in the diff is within allowed_paths (.gitignore, the bench/ab, compare, harness_trial, harbor_agents/harness, scrub and smoke modules, docs/architecture-implementation.md, tests/bench_ab_support.py, tests/fake_harbor.py, tests/test_bench_ab_ac01-12.py, tools/module_view.py). bench/scrub.py is covered by the amendment arch-credentials.",
    "Requirements traceability: ab.py is FR-91-01, -10, -17 and -18 plus NFR-91-08. The .gitignore rule is NFR-91-03 (the part about transcripts and logs). The compare direction tables and the loader checks are WF-100 FU-3 and WF-96 FU-3, both in the ticket's scope. The harness_trial and smoke environment parameters serve AC-05. No component lacks a requirement, and each traced requirement has a component."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "ab defines its own `_load` and uses it at bench/ab.py:150 to parse a/records.jsonl and b/records.jsonl. compare is the owner of the records format and has its own `_load` (bench/compare.py:210). With this ticket, compare's `_load` checks each line and raises InvalidRecords. ab's copy does no such check. That leaves two parsers for one format, and the ab path skips the validation this same diff added (AC-11). The records come from record.write in the same run, so nothing is exposed today, but the two parsers can drift apart.",
      "location": "bench/ab.py:143",
      "remediation": "Give compare one public loader for the records file (the checked `_load`, made public) and have ab call it. Remove ab's private copy. ab already imports compare, so no new dependency appears. ab's existing refusal branch would then also catch InvalidRecords.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The post-plan sys.path insertion (bench/ab.py:50-51, bench/smoke.py:24-25) only runs when the file is executed as a script, so package imports are unaffected. It puts the repository root at sys.path[0]. Today no top-level name in the root (install.py, tools/, tests/, bench/, docs/, template/, ci/, examples/) shadows a stdlib module, but a future top-level module could. No ADR covers how bench scripts are invoked. If the project wants one convention, `python3 -m bench.ab` would make the insertion unnecessary. This is not a deviation from ADR-0005 or ADR-0006, which govern the installed template.",
    "ADR-0007 (amended 2026-12-11) says each run's report, records, noise-floor entry and manifest are committed through their own PR. This diff ignores all of bench/results/ (.gitignore). That fits this ticket's scope, where the results PR is out and deferred to WF-110. WF-110 will need either to copy the committed data outside bench/results/ or to add a negation rule, or the ignore rule will drift from the ADR. This is a note, not a finding.",
    "The `# noqa: E402` sits on its own line after the import (bench/ab.py:54, bench/smoke.py:28), so it suppresses nothing. No linter in the gates appears to check E402, so this has no structural effect. It is mentioned only because a suppression comment was added.",
    "No import-direction linter in the gates covers bench/: `tools/module_view.py --check` checks the template's layers. The dependency-map conformance above was checked by hand against the import lines cited."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T20:21:19+00:00 — security-reviewer <!-- agent-json:d1b5f99f2e -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN / ANTHROPIC_API_KEY (whichever the auth mode forwards)",
      "dimension": "data-protection",
      "evidence": "ab now gives the model trials' Harbor process the credential (ab.py:163 `without_secrets(environ, keep=(var,))`, passed to smoke.run_trial at ab.py:168). When a trial runs past TRIAL_TIMEOUT (1200 s), smoke.py:57 `subprocess.run(..., timeout=TRIAL_TIMEOUT)` sends SIGKILL to the direct child only, which is `uvx` under the default HARBOR command. smoke.py:60-61 then returns `Trial(None, 'harbor timed out…')` and the run carries on. SIGKILL gives nothing a chance to clean up. The `harbor` process uvx started can be left running, and so can its Docker container and the cycle, resume and persona execs, all holding CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY. Harbor bind-mounts the trial's agent/ folder, which is under run_dir (harness_trial._write docstring), so those leftover processes can still write into the run folder. The only scrub runs once, in the `finally` at ab.py:251-252, and scrub.py's own docstring requires 'Call it only once every trial's environment has stopped'. On this path nothing guarantees that, so a credential written after the scrub stays in plaintext under bench/results/. That breaks the ticket's rule that the whole run folder is scrubbed on every exit (WF-101, NFR-91-02), and a credential-holding process outlives the run. A full model trial (`h cycle` through a whole ticket plus persona and resumes) can plausibly run longer than 1200 s. Whether uvx passes the kill on to its child and whether Harbor removes its containers when its parent is killed is assumed, not verified. Nothing in ab or smoke enforces either. No test covers a model trial that times out. The PR comment is not affected, because it is built from the scrubbed records and report.",
      "location": "/home/gmiki/GitHub/workflow/bench/smoke.py:57-61 (reached from /home/gmiki/GitHub/workflow/bench/ab.py:163-168 and :251-252)",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "In smoke.run_trial, start Harbor in its own process group (`start_new_session=True`, via Popen and communicate with a timeout). On timeout, send SIGTERM or SIGINT to the whole group so Harbor can tear down its environment, wait a bounded grace period, then SIGKILL the group. Then confirm the trial's containers are gone (for example `docker ps` filtered by Harbor's label, then `docker rm -f`, run with scrub.without_secrets). If that cannot be confirmed, stop the run before the final scrub: refuse with a message naming the trial and leave no unscrubbed folder. Add an AC-05-style test where the fake Harbor ignores SIGTERM or forks a child that writes the token after the timeout, and assert that walk_bytes on the run folder is clean and no child is left running.",
      "severity": "P2"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN",
      "dimension": "invariant-tests",
      "evidence": "The ticket requires the run folder to be scrubbed 'on every exit once it exists (a finally): after the report, after a refusal such as a fingerprint mismatch, and after an exception'. tests/test_bench_ab_ac05.py covers a normal run, a trial with no result and a fingerprint mismatch. No test makes `ab.main` raise an unexpected exception after the run folder exists (for example `record.write` or `smoke.check` raising) and then walks the run folder for the echoed values. The code is correct today because of the `finally`, but this security path has no test. Separately, the host git and tar calls that `harness_trial.run` makes inside the credential-bearing Harbor process (resolve and _export with env=None, so `_host_env(os.environ)`) are scrubbed by construction. AC-05's AgentExecs tests check only container execs, not those host subprocess environments.",
      "location": "/home/gmiki/GitHub/workflow/bench/ab.py:251-252",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Add an @ac(WF-101:AC-05) test in which the fake echoes, `bench.record.write` (or `compare.render`) is patched to raise RuntimeError after the trials, the exception is asserted to propagate, and `holding(run_dir, value)` is asserted to be empty for every token. Optionally, in AgentExecs, patch `os.environ` with TOKENS and wrap subprocess.run to assert that the env given to resolve/_export holds none of the three variables.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-11T20:21:44+00:00 — tdd-reviewer <!-- agent-json:2369616783 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac05.py Channels.* and tests/test_bench_ab_ac10.py stay green without the `finally:` at bench/ab.py:251 (scrub moved after the try block). Every tested exit reaches the end of the try normally (report, or code=2 on a mismatch). No test covers the 'after an exception' exit the ticket names, or the smoke-failure `return 1` at bench/ab.py:236. A trial folder holding an echoed credential would stay unscrubbed when record.write or compare raises.",
      "suggested_name": "test_an_exception_after_the_trials_still_scrubs_the_run_folder (FAKE_HARBOR_ECHO=1, record.write patched to raise; assertRaises, then holding(run_dir, value) == [] for every token)",
      "target": "bench/ab.py:251-252 (scrub in a finally)"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac05.py::CommandProcesses.test_every_other_subprocess_gets_no_credential stays green without `env=scrub.without_secrets(os.environ)` at bench/smoke.py:122. This git call reads os.environ, not the `environ` ab.main receives. The test puts its tokens and its PATH shim only in w.environ, so this process is never logged, yet in a real run (environ is os.environ) it would get all three credential variables. The AC-05 row names git.",
      "suggested_name": "test_smokes_harness_check_git_gets_no_credential (patch os.environ with TOKENS and the shim PATH, or pass environ through check to _harness_failure and assert the shim log)",
      "target": "bench/smoke.py:122 (_harness_failure git rev-parse)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac05.py::Channels.test_no_credential_on_any_channel_after_a_run stays green if _post moves above the finally. report.md never holds a credential, so the gh body check cannot see the order.",
      "suggested_name": "test_the_report_is_posted_only_after_the_scrub (spy on scrub.scrub records whether the gh log is empty at its call)",
      "target": "bench/ab.py:255-257 (print and post after the scrub)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac08.py stays green if `Path(root) / RESULTS` becomes the cwd-relative `RESULTS`, because the gate runs from the repository root. 'independent of the cwd' is not tested.",
      "suggested_name": "test_the_default_results_folder_ignores_the_cwd (chdir to a temp folder, then assert the run folder is under root/bench/results)",
      "target": "bench/ab.py:217 (results default independent of the cwd)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac12.py runs only at quick (1 repeat), so iterating task-major at bench/ab.py:176 stays green. The order of the 'Trials without a result' section across repeats is untested.",
      "suggested_name": "test_dropped_pairs_are_listed_in_schedule_order_at_level_full",
      "target": "bench/ab.py:176 (dropped pairs in schedule order, repeat-major)"
    },
    {
      "blocking": false,
      "missing": "Only the defaults are tested. Nothing checks that an override reaches the header, the records' fingerprint.machine, or `-m`.",
      "suggested_name": "test_bench_machine_and_model_reach_the_header_records_and_argv",
      "target": "bench/ab.py main (--machine, $BENCH_MACHINE, --model)"
    },
    {
      "blocking": false,
      "missing": "The 'either' rows run only with auth subscription. No channel test (argv, walk_bytes, stdout/stderr, gh body) runs with --auth api-key.",
      "suggested_name": "test_no_credential_on_any_channel_after_an_api_key_run",
      "target": "tests/test_bench_ab_ac05.py::Channels"
    },
    {
      "blocking": false,
      "missing": "The `compare.InvalidMeasure` branch of the except in main exits 2, but nothing exercises it through ab.main.",
      "suggested_name": "test_an_undirected_measure_exits_2_without_a_report",
      "target": "bench/ab.py _report (InvalidMeasure caught at the ab level)"
    },
    {
      "blocking": false,
      "missing": "Hermeticity risk, low: mock.patch.dict(sys.modules) also evicts any bench module first imported inside it (bench.harness_trial when run alone). Later tests could then see a second copy of the module with different class objects. File order hides this today.",
      "suggested_name": "import bench.harness_trial before the patch.dict block",
      "target": "tests/test_bench_ab_ac05.py::HarnessAgentPassThrough"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/fake_harbor.py",
      "requirement": "fake Harbor with version check, env log, model_by_ref keying, echo",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py",
      "requirement": "world fixture: test repo with base/head/noinstall/badinstall, fake docker/gh, git/tar PATH shim, logs outside the results folder",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_record_support.py holding/walk_bytes",
      "requirement": "outside byte walk of the run folder",
      "status": "EXISTS"
    },
    {
      "notes": "the world puts tokens and the shim only in w.environ; see the smoke.py:122 gap",
      "requirement": "credential observation for subprocesses that read os.environ rather than the passed environ",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T20:28:22+00:00 — tdd-reviewer <!-- agent-json:bdb080cf99 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac05.py::CommandProcesses::test_every_other_subprocess_gets_no_credential stays green without the scrub.without_secrets wrapper at bench/smoke.py:169. smoke.check (bench/smoke.py:163) already hands over a scrubbed env, so this inner wrapper is a redundant second scrub, not a branch. The fix that was asked for is proven: going back to os.environ drops the PATH shim, so tests/test_bench_ab_ac05.py:74 fails. Removing the scrub at bench/smoke.py:163 makes tests/test_bench_ab_ac05.py:50 and :78 fail.",
      "suggested_name": "none needed; optional: test_harness_failure_scrubs_a_raw_env (calls _harness_failure directly with a token-bearing env)",
      "target": "bench/smoke.py:169 (_harness_failure git env)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: narrowing the except to FingerprintMismatch alone breaks no test through ab.main. The ValueError arm (InvalidMeasure, InvalidRecords) cannot be reached through the public seam, because record.write always writes directed, well-formed records. AC-09 and AC-11 cover the refusal in compare directly. Reaching this arm would mean mocking an internal module, which this review's rules forbid, so it is accepted as is.",
      "suggested_name": "test_ab_refuses_a_hand_corrupted_records_file (only if a seam that runs from existing records is ever added)",
      "target": "bench/ab.py:240 (except (FingerprintMismatch, ValueError))"
    },
    {
      "blocking": false,
      "missing": "Not a coverage gap. The test depends on wall-clock timing: TRIAL_TIMEOUT 3 s, TERM_GRACE 1 s, a 5 s deadline for the group to die and an 8 s sleep past the escaped writer's 6 s. It costs about 8 s per run and may flake on a loaded machine. It is deletion-sensitive on all three parts: start_new_session (without it killpg raises ProcessLookupError, the child survives and the test fails at :365), the SIGKILL step (the child inherits SIG_IGN for SIGTERM across exec, so SIGTERM alone does not stop it) and the rmtree of new job folders (without it late.txt appears, or the token lands after the scrub, and :368 or :370 fails).",
      "suggested_name": "n/a",
      "target": "tests/test_bench_ab_ac05.py:339 (test_a_timed_out_trial_leaves_no_credential_and_no_process)"
    }
  ],
  "deletion_answers": {
    "--machine / BENCH_MACHINE / --model (bench/ab.py:210)": "Sensitive. Each override has its own subtest checking the argv, the records and the report (tests/test_bench_ab_ac01.py:244-264).",
    "cwd independence (bench/ab.py:211)": "Sensitive. A results folder resolved against the cwd creates <cwd>/bench and tests/test_bench_ab_ac08.py:416 fails.",
    "dropped pairs at level full": "Sensitive to the order in which pairs are listed (tests/test_bench_ab_ac12.py:432-444).",
    "harness check git env (bench/smoke.py:167-169)": "Sensitive to going back to os.environ (no PATH shim, so the call is not logged and :74 fails). The inner without_secrets is redundant (see the non-blocking gap above).",
    "post after scrub (bench/ab.py:250-251)": "Sensitive. If _post moves inside the try, the spy sees a gh record at scrub time and tests/test_bench_ab_ac05.py:336 fails.",
    "scrub_finally (bench/ab.py:245-246)": "Sensitive. If the scrub is moved out of the finally, the RuntimeError from the patched record.write skips it, echo.txt keeps the tokens and tests/test_bench_ab_ac05.py:318-319 fails. The test confirms the echo happened (:317), so it cannot pass vacuously.",
    "timeout process-group kill and folder removal (bench/smoke.py:112-125, 134-150)": "Sensitive on start_new_session, SIGKILL and rmtree (see the third note above)."
  },
  "infrastructure": [
    {
      "notes": "tests/fake_harbor.py:_linger",
      "requirement": "fake Harbor 'linger' knob (ignores SIGTERM, child in group, escaped writer)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py:144-152; the fake's own lookup is marked with --verify (tests/fake_harbor.py:202) and filtered out at tests/test_bench_ab_ac05.py:72-73",
      "requirement": "PATH shim logging the environment of each git and tar call",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "summary": "Both blocking gaps from the previous verdict are closed. The finally is now pinned by an exception that propagates out of ab.main, and smoke's harness-check git is shown to run through the environment it is given (PATH shim) with no credential. No ACs are uncovered and there are no orphan tests: all 12 ACs have tagged tests in their own files. What remains is non-blocking: a redundant inner scrub, an ab.main except arm that cannot be reached without mocking an internal module, and a timeout test that depends on wall-clock timing. Files: /home/gmiki/GitHub/workflow/bench/ab.py, /home/gmiki/GitHub/workflow/bench/smoke.py, /home/gmiki/GitHub/workflow/tests/test_bench_ab_ac05.py, /home/gmiki/GitHub/workflow/tests/fake_harbor.py, /home/gmiki/GitHub/workflow/tests/bench_ab_support.py.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T20:28:28+00:00 — security-reviewer <!-- agent-json:048f192497 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN",
      "dimension": "data-protection",
      "evidence": "The fix fully handles the timeout case. It also adds a new problem on the interrupt path. Harbor now starts with start_new_session=True (line 61), so it no longer shares the terminal's foreground process group. A Ctrl-C therefore sends SIGINT to ab only, not to Harbor. The old subprocess.run also killed its child on any exception. The new code catches only subprocess.TimeoutExpired (line 66). A KeyboardInterrupt, or any other exception raised inside proc.communicate (line 65), propagates without calling _stop and without removing the trial's job folders. ab.main's finally (bench/ab.py:245-246) then scrubs run_dir once while Harbor, which holds the credential in its env, and its container keep running detached and writing into run_dir/jobs/<trial>/. Anything they write after the scrub (agent logs, result.json with exception_info, an echoing agent's output) is left unredacted in the results folder. This is the same leak class as the earlier P2, reached through the exit the owner is most likely to use on a 20-minute trial. No test covers it: the new exception test patches record.write, which runs after the trials have finished.",
      "location": "bench/smoke.py:59-72",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Treat every abnormal exit like a timeout. Wrap communicate so that `except BaseException:` runs _stop(proc) and removes the new job folders, then re-raises. A TimeoutExpired keeps its Trial(None, 'timed out') return. Equivalently, use a try/finally that stops and cleans up whenever communicate did not return normally. Add an AC-05 test: patch Popen.communicate, or use the linger fake with a timer, to raise KeyboardInterrupt during a trial. Assert that the Harbor group is dead, that the trial's folders are gone, and that no token is under run_dir after the escaped writer's delay.",
      "severity": "P2"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN",
      "dimension": "data-protection",
      "evidence": "shutil.rmtree(path, ignore_errors=True) hides a failed removal without saying so. Files a container creates through a bind mount are often owned by root, and a non-root user cannot unlink entries inside a root-owned directory. Any such files stay in place, and the comment's guarantee ('a late write lands outside the results') quietly does not hold. The final scrub is still a backstop: it fails loudly (PermissionError on open, or mkstemp failing in a root-owned directory) rather than leaving a token silently. But the run then ends with an exception and the token is still on disk.",
      "location": "bench/smoke.py:71",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Use an onerror/onexc handler that records what could not be removed. After the loop, check that each new path is gone. If one is not, return a Trial error that names the folder (no value), or raise, so the operator knows a leftover folder needs manual cleanup.",
      "severity": "P3"
    }
  ],
  "notes": [
    "Earlier P2 (timeout): fixed, apart from the interrupt-path regression above. Each trial gets its own jobs_dir (bench/ab.py:162), so jobs_before is empty and every Harbor-created folder is removed. _stop sends SIGTERM, waits, then SIGKILLs the whole group, even when the leader exited inside the grace period, so stragglers in the group are also killed. The pipes are closed without being drained. A process that escaped the group and writes by path to a removed directory gets ENOENT. A bind-mounted container writing into a deleted directory also cannot create entries. The test test_a_timed_out_trial_leaves_no_credential_and_no_process (tests/test_bench_ab_ac05.py) covers both the same-group child and the new-session writer.",
    "Accepted residual: after a SIGKILL, a container Harbor did not tear down keeps running with the credential in its environment until it exits. This is a cost and process concern, not a leak into the results. It is not verified with docker ps. Stated as accepted by the caller; not raised as a finding.",
    "Earlier P3 (exception exit): fixed for exceptions after the trials (record.write raising). The interrupt-during-trial case is the P2 above.",
    "Harness check: smoke.check always passes a filtered, non-None env (bench/smoke.py:163, 192), and _harness_failure's git call now uses scrub.without_secrets(env). The aux-process test checks that this git call appears in the clean log. Fixed.",
    "Other changes: the gh-after-scrub spy test, the api-key channel test, and the switch to compare.load (ValueError covers InvalidMeasure and InvalidRecords) add no new security issues.",
    "Scanner: none configured (work/handoffs/harness/evidence/WF-101/security-scan.txt), so there is nothing to triage.",
    "Files: /home/gmiki/GitHub/workflow/bench/smoke.py, /home/gmiki/GitHub/workflow/bench/ab.py, /home/gmiki/GitHub/workflow/bench/scrub.py, /home/gmiki/GitHub/workflow/tests/test_bench_ab_ac05.py, /home/gmiki/GitHub/workflow/tests/fake_harbor.py"
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-11T20:42:14+00:00 — security-reviewer <!-- agent-json:ebc5d0aa45 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN (whichever credential the auth mode keeps)",
      "dimension": "data-protection",
      "evidence": "The cleanup now lives in an `except BaseException` handler (bench/smoke.py:66-71). The handler body is not itself protected, though. `_stop` blocks in `proc.wait(timeout=TERM_GRACE)` for up to 60 s after SIGTERM. A second Ctrl-C during that wait, which is common when a person sees the command hang, raises KeyboardInterrupt out of `_stop`. That skips the SIGKILL to the group and `_remove_new`. A Harbor that ignores SIGTERM (as the linger fake models) then outlives the command while still holding the kept credential in its environment (bench/ab.py:157). The `finally: scrub.scrub(run_dir, secrets)` in bench/ab.py:245-246 still runs over the run folder, so files already there are scrubbed. A write by the surviving group after the scrub would land unscrubbed. This needs both a double interrupt and a process that refuses SIGTERM, so it is narrow hardening, not a regression.",
      "location": "bench/smoke.py:104",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Make the stop-and-remove sequence hard to interrupt. One option is to send SIGKILL to the group in a `finally` inside `_stop`, so an interrupt during the grace wait still kills the group, and to call `_remove_new` from a `finally` around `_stop` in run_trial. Another is to ignore SIGINT for the length of the cleanup and then restore the handler. A test can run `_thread.interrupt_main` twice, the second time during the grace wait, and check that the group is dead and the folder is empty.",
      "severity": "P3"
    }
  ],
  "notes": [
    "Previous P2 (an interrupt or exception during communicate skipped the stop and cleanup): RESOLVED. bench/smoke.py:66-71 catches BaseException. It runs `_stop(proc)` (killpg SIGTERM, grace, SIGKILL, pipes closed) and then `_remove_new`. It returns the timeout Trial only for TimeoutExpired and re-raises anything else with a bare `raise`, so the KeyboardInterrupt keeps its type and the ab `finally` scrub (bench/ab.py:245-246) still runs. tests/test_bench_ab_ac05.py:106-133 runs this path with a real `_thread.interrupt_main`. It checks that the same-group child is dead, the trial's jobs folder is empty, and no token is under the run folder after the escaped writer's delay.",
    "Previous P3 (rmtree ignore_errors hid a failed removal): RESOLVED. bench/smoke.py:112-124 records each failure through onexc (3.12+) or onerror, and also checks whether the path still exists. It raises a RuntimeError that names only folder paths, never a value. When the RuntimeError comes from inside the except handler, the original exception stays attached as `__context__`, and the ab `finally` scrub still runs. tests/test_bench_ab_ac05.py:135-158 covers this with a read-only folder.",
    "Nothing else new found. The RuntimeError text carries paths only. rmtree on a symlinked entry fails into the onexc/onerror handler and so is also reported, not ignored. With a per-trial jobs_dir (bench/ab.py:162), `_remove_new` touches only folders this trial created.",
    "Scanner: none configured (work/handoffs/harness/evidence/WF-101/security-scan.txt), so there was nothing to triage.",
    "review-focus invariants R-01..R-03: the fix touches none of them. bench/ imports only bench modules and the stdlib."
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

## allowed_paths amendments
- `bench/scrub.py` [break arch-credentials] — architecture plan review: the credential vocabulary (AUTH_VARS, the credential lookup, the credential-free environment) has one owner, bench/scrub.py, beside SECRET_VARS, instead of three copies (AC-05) _(requested by main session at 2026-12-11T19:56:59+00:00)_
