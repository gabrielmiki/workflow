# WF-98: Benchmark: the harness agent, with a no-model mode for smoke

## Consumer Summary
The harness agent: a Harbor trial that is a run of the real harness (#91, FR-91-02, FR-91-05,
FR-91-19's no-model half). Follow-ups: FU-1, FU-2 on #99; FU-3 on #102; FU-4 on #100; FU-5 on
#104 (see Follow-ups).
- **`bench/harness_trial.py`** (stdlib, no `harbor`):
  - `async run(env, instruction, *, ref, task_dir, mode, model, logs_dir) -> dict`. `env` has
    Harbor's `exec(command, cwd=, env=)`, `upload_file`, `upload_dir`. On the host: mode in
    `MODES = ("model", "no-model")`; model mode needs a model; `ticket_text`; `resolve(ref)`.
    Then uploads (`git archive` of the ref to `SRC = /opt/harness-src`; `fake_reviewer.py` to
    `REVIEWER_TARGET`; `<task>/harness.toml` to `CONFIG_TARGET`), and the container steps in
    `/app`: `start`, `install`, `render`, `commit-install`, `ticket`, then `preflight` +
    `solve` (no-model) or `h cycle BENCH-1` (model). A failed step raises
    `StepError("<step>: exit N: <output tail>")`; nothing after it runs.
  - `resolve(ref, root=ROOT) -> sha`: refuses a ref starting with `-`, a missing ref, a commit
    with no `install.py`.
  - `ticket_text(instruction) -> str`: ticket `BENCH-1` (area `app`, `traces_to ["FR-01"]`), the
    instruction verbatim as its Description; refuses an instruction line starting `## `.
  - `cycle_command(model) -> (command, env)`: `python3 .harness/bin/h cycle BENCH-1`,
    `ANTHROPIC_MODEL=<model>`, `PERMISSION_MODE=acceptEdits`.
  - `<logs_dir>/harness.json` = the trial's `agent/harness.json`: `{ref, commit, harness_tree,
    mode, preflight_exit, cycle_exit}`; written after `commit-install`, again after the preflight
    or the cycle. `harness_tree` is the container's `git rev-parse HEAD:.harness/bin`. The model
    mode's `cycle_exit` is recorded, never raised.
- **`bench/harbor_agents/harness.py`**: `HarnessAgent`, loaded as
  `-a bench.harbor_agents.harness:HarnessAgent -m <model> --ak task_dir=<abs> --ak ref=<ref>
  --ak mode=<model|no-model>`; it only calls `harness_trial.run`.
- **`bench/fake_reviewer.py OUTPUT WORKTREE`**: the single reviewer's JSON, no findings, for
  WORKTREE's HEAD. A task's `harness.toml` names it at `/opt/bench/fake_reviewer.py`.
- **`bench/tasks/<task>/harness.toml`**: the harness config of that task's trials
  (`mode = "single"`, `forge = "none"`, tracker local, area `app`). Written against v1.0-era
  config schema: a ref with another schema fails at `install`.
- **`bench/smoke.py`**: `run_trial(task_dir, agent, jobs_dir, harbor=HARBOR, kwargs=None,
  model=None)` (`--ak k=v`, `-m`); `HARNESS_AGENT`; a 4th check `harness` per task (ref `HEAD`,
  no-model): fails on an error, no reward, reward ≠ 1, no or unreadable `harness.json`, a
  `harness_tree` other than the host's `HEAD:template/.harness/bin`, `preflight_exit` ≠ 0.
- **Tests:** real Harbor trials run only with `BENCH_TRIALS=1` (`BENCH_REQUIRE_DOCKER=1` implies
  it and fails without Docker); a plain `unittest discover` skips them. Helpers:
  `tests/bench_harness_support.py` (`RecordingEnv`, `STEPS` markers, `run_steps`,
  `scratch_install`, `validate_single_review`, `real_trial`); `tests/fake_harbor.py` knobs
  `harness` and `harness_corrupt`, argv log via `FAKE_HARBOR_ARGV`.
- **Gotchas:**
  - Harbor gives a custom agent no task folder: `task_dir` must come as `--ak`, absolute.
  - Harbor parses `--ak` values as JSON when it can; the agent takes `str(ref)`.
  - The image needs git (plain-feature's Dockerfile installs it). Model mode also needs the
    Claude CLI and auth in the image: not there yet (FU-1).
  - Each step's exec holds its `STEPS` marker and no other step's; keep that when editing.

## Context
- Ticket: #98 (`work/tickets/WF-98.md` after approval). PRD `work/prd/91-benchmark-v0.md`:
  FR-91-02, FR-91-05, FR-91-19 (the no-model half); NFR-91-04 (the harness is never modified).
  ADR-0007.
- Depends on WF-97 (merged, #115): `bench/smoke.py` (`run_trial`, `check`, `main`),
  `bench/harbor_agents/`, the `plain-feature` task. CI job `.github/workflows/bench-smoke.yml`
  exists (#117, WF-97 FU-1).
- FU-3 from WF-97 (comment on #98): real Harbor trials in `unittest discover` become opt-in?
  Proposed here: yes, `BENCH_TRIALS=1` (see Plan, P-0).
- Evidence: `work/handoffs/harness/evidence/WF-98/prototype-harness-trial.md`: one real Harbor
  0.28.0 trial of plain-feature with a throwaway version of this agent. Ref v1.0, no-model mode,
  image `python:3.12-slim` + git. 33 s wall clock, reward 1.0, no exception. In the container:
  install exit 0, `git rev-parse HEAD:.harness/bin` = `3d2d88f…` = host
  `git rev-parse v1.0:template/.harness/bin`; `h ticket validate` 1/1 valid;
  `h cycle --preflight-only` PREFLIGHT OK; `solve.sh` exit 0.
- Facts the design rests on (read in the code):
  - `h cycle` passes no model (`template/.harness/bin/commands/many/cycle.py`); the permission
    mode comes from `--permission-mode` or env `PERMISSION_MODE` (default `acceptEdits`;
    `bypassPermissions` refused). The model reaches Claude Code through env `ANTHROPIC_MODEL`
    (ticket ASSUMPTION 1).
  - Harbor 0.28.0 gives a custom agent only `logs_dir`, `model_name` (`-m`) and the `--ak k=v`
    kwargs; not the task folder (only the oracle gets `task_dir`). So `task_dir`, `ref` and
    `mode` come in as `--ak`.
  - A `[review] mode = "single"` reviewer writes JSON matching `.harness/review/review-schema.json`
    to `{output}`, with `reviewed_sha` = the head it reviews (`lenses._validate_single`). Lenses
    mode would need `node` in the image; single mode does not.
  - The template is unchanged since v1.0 (`git diff --stat v1.0 HEAD -- template` is empty).

## Acceptance criteria (approved 2026-12-11, pause f7616f5e4608; revision 2)
Terms:
- **The agent** is `bench.harbor_agents.harness:HarnessAgent` (Harbor loads it with
  `-a`). Its kwargs (`--ak`): `ref` (default `HEAD`), `task_dir` (required, an absolute path),
  `mode` (`model` | `no-model`, default `model`). Model: Harbor's `-m`.
- **The steps** live in `bench/harness_trial.py` (stdlib, no `harbor` import):
  `async run(env, instruction, *, ref, task_dir, mode, model, logs_dir)` where `env` is anything
  with Harbor's `exec(command, cwd=, env=)`, `upload_file(src, dst)`, `upload_dir(src, dst)`.
  The agent's `run` only calls it. In order:
  1. **On the host, before anything reaches the container:** a ref starting with `-` is refused;
     the ref is resolved with `git rev-parse --verify --end-of-options <ref>^{commit}`; a commit
     without `install.py` at its root is refused. In model mode an empty model is refused.
  2. Export the ref with `git archive` and upload it to `/opt/harness-src`; upload
     `bench/fake_reviewer.py` to `REVIEWER_TARGET` (`/opt/bench/fake_reviewer.py`) and the task's
     `harness.toml` to `/opt/bench/harness.toml`.
  3. Container steps, each in `/app`, each a named step: `start` (git init, commit the starting
     project), `install` (`install.py /app --ci none --config /opt/bench/harness.toml`),
     `render` (`h render`), `commit-install` (commit, then `git rev-parse HEAD:.harness/bin`),
     `ticket` (the ticket is uploaded with `upload_file` from a host file holding
     `ticket_text(instruction)` to `work/tickets/BENCH-1.md`, then committed).
  4. `agent/harness.json` is written once `commit-install` succeeds, and rewritten after the
     preflight and after the cycle.
  5. no-model: `preflight` (`h cycle --preflight-only`), then upload `<task_dir>/solution` to
     `/solution` and `solve` (`bash /solution/solve.sh`). model:
     `python3 .harness/bin/h cycle BENCH-1` with the pinned model; its exit code goes into
     `harness.json` (`cycle_exit`) and never raises (a run that stops short is data for WF-100;
     classing exit 1/2 as infrastructure errors is WF-102's).
  - **Any step that exits non-zero** (start, install, render, commit-install, ticket, preflight,
    solve) raises an error naming the step and its exit code; no later step runs.
- **`ticket_text(instruction)`**: front-matter `id BENCH-1`, title the instruction's first
  non-comment line, type story, area `app`, `traces_to ["FR-01"]`, complexity simple;
  `## Description` is the instruction; `## Scope` and one draft AC-01 that `/ticket-normalize`
  refines. An instruction with a line starting with `## ` is refused (it would open a section).
  "Holds the instruction verbatim": the text between `## Description` and the next `## `
  heading, with the one blank line on each side removed, equals the instruction with its
  trailing newline stripped.
- **`agent/harness.json`**: `{"ref", "commit", "harness_tree", "mode", "preflight_exit",
  "cycle_exit"}`. `commit` is the host's resolved sha; `harness_tree` is the stdout of the
  container's `git rev-parse HEAD:.harness/bin`; `preflight_exit` is null in model mode and
  `cycle_exit` null in no-model mode.
- **A recording environment** (tests only, `tests/bench_harness_support.py`): records every
  `exec` (command, cwd, env) and every upload (destination, and the source's bytes at call time),
  and answers each `exec` from a script matched by substring: exit code and stdout (default 0,
  empty; the rev-parse defaults to a 40-hex sentinel).
- **Real trial**: `bench.smoke.run_trial` against real Harbor and Docker. Runs only under
  `BENCH_TRIALS=1` (AC-09). This ticket's trace and gate runs are invoked as
  `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 python3 .harness/bin/h …`, and the evidence is the
  unittest line with no `skipped=`.

### AC-01: The harness is installed at the ref, unmodified
Given ref v1.0 and the plain-feature task
When a real trial runs the agent in no-model mode
Then the trial's `agent/harness.json` has ref `v1.0`, commit the host's `git rev-parse v1.0^{commit}`, mode `no-model`, and a `harness_tree` equal to the host's `git rev-parse v1.0:template/.harness/bin`

Seam: `smoke.run_trial(TASK, HARNESS_AGENT, jobs, kwargs={ref: v1.0, task_dir: TASK, mode: no-model})`, then `<trial>/agent/harness.json`.
Row (recording env): the env answers the container's rev-parse with a sentinel; `harness.json`'s
`harness_tree` is that sentinel, so the value comes from the container, not the host.
Without the tag the test fails with a message naming `git fetch --tags` (no skip).

### AC-02: The cycle runs with the pinned model and hooks on
Given model mode, model `claude-sonnet-5-5` and a recording environment
When `harness_trial.run` runs
Then its last exec is `python3 .harness/bin/h cycle BENCH-1` in `/app` with env `ANTHROPIC_MODEL=claude-sonnet-5-5` and `PERMISSION_MODE=acceptEdits`, no exec and no uploaded file carries `bypassPermissions`, and `harness.json` is `{mode: model, preflight_exit: null, cycle_exit: 0}` in those fields

Rows: model mode with an empty model raises naming the model, with no exec and no upload; a
cycle exit of 3 gives `harness.json` with mode `model` and `cycle_exit: 3`, and raises nothing.
Not proven here: that Claude Code honours `ANTHROPIC_MODEL` (ticket ASSUMPTION 1). That needs
the CLI and auth in the image: an obligation of WF-99, the first real cycle (follow-up).

### AC-03: The task config uses the fake reviewer
Given the harness installed at HEAD into a scratch git repository with plain-feature's `harness.toml`, and a fresh commit whose sha the test reads with its own `git rev-parse HEAD`
When `h config` runs there, and the installed `commands.review.lenses.run_session` runs the `[review] command` from the installed `commands.review.review.settings`, with `/opt/bench/fake_reviewer.py` mapped to the repository's `bench/fake_reviewer.py`
Then `h config` exits 0, and the session's output has `findings == []`, `review_complete` true, `reviewed_sha` equal to the test's own sha, and the installed `lenses._validate_single` returns no problem for it

Why the private `_validate_single`: the public route (`h review review`) needs an `in_review`
ticket and a forge; the validation is the check that route applies. Row: validated against the
previous commit's sha, `_validate_single` returns a "reviewed_sha … is not" problem. The test
also pins that the config's command names `harness_trial.REVIEWER_TARGET`.

### AC-04: The ticket is written from the instruction
Given plain-feature's `instruction.md` and the harness installed at HEAD with the task config (scratch repository)
When `harness_trial.ticket_text(instruction)` is written to `work/tickets/BENCH-1.md`
Then the installed `h ticket validate work/tickets/BENCH-1.md` exits 0, and the ticket's `## Description` holds the instruction verbatim

Rows (recording env): the bytes uploaded to `/app/work/tickets/BENCH-1.md` equal
`ticket_text(instruction)` for an instruction holding `` ` ``, `'`, `$(…)` and an HTML comment;
an instruction with a `## X` line is refused with an error naming the line, before any exec.

### AC-05: No-model mode runs end to end without auth
Given ref HEAD, no-model mode, and the test removing `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` from the environment `run_trial` copies (`mock.patch.dict`)
When a real trial runs the agent on plain-feature
Then the reward is 1.0, `Trial.error` is None, and `harness.json` is `{ref: HEAD, commit: <host HEAD sha>, harness_tree: <host HEAD:template/.harness/bin>, mode: no-model, preflight_exit: 0, cycle_exit: null}`

### AC-06: A bad ref ends the trial before any container command
Given a ref that cannot be installed
When `harness_trial.run` runs against a recording environment
Then it raises an error whose message names the ref, and the environment recorded no exec and no upload

Examples: `no-such-ref`; `--output=/tmp/x` (option-like; no file is created on the host);
a commit with no `install.py` at its root (the repository's first commit).
Row (real trial): `Trial.error` names `no-such-ref` and the reward is not 1.

### AC-07: A failed step stops the trial at that step
Given no-model mode and a recording environment where one step exits 1
When `harness_trial.run` runs
Then it raises an error naming that step and its exit code, and no exec or upload of a later step is recorded

Examples, one per step: start, install, render, commit-install, ticket, preflight, solve.
For preflight also: `harness.json` has `preflight_exit: 1`, nothing was uploaded under
`/solution` and no exec mentions `solve.sh`.

### AC-08: Smoke runs the harness agent on every task
Given a suite and the fake Harbor
When `python3 bench/smoke.py` runs
Then each task gets one `harness` trial, called with `-a bench.harbor_agents.harness:HarnessAgent --ak ref=HEAD --ak mode=no-model --ak task_dir=<the task's absolute path>`, and smoke exits 1 with a line `<task>: harness: <detail>` whenever that trial fails

A harness trial fails on: a reward other than 1; an exception (even with reward 1: the error
wins); no verifier reward; no `agent/harness.json`; a `harness_tree` other than the host's
`git rev-parse HEAD:template/.harness/bin`; `preflight_exit` other than 0. One row each, plus a
second task failing only `harness`, plus all pass → exit 0. The fake Harbor records its argv
to a file, so the `--ak` values are observed outside smoke.

### AC-09: Real trials run only when asked
Given the Docker rule of the benchmark's tests (`require_docker`)
When a test that needs a real trial starts
Then it is skipped without `BENCH_TRIALS=1` even with Docker present, runs with it when Docker is present, and fails (not skips) when `BENCH_REQUIRE_DOCKER=1` and Docker is missing

Examples (Docker present? × flags → outcome): yes, none → skip; yes, BENCH_TRIALS=1 → run;
no, BENCH_TRIALS=1 → skip; no, BENCH_REQUIRE_DOCKER=1 → fail; yes, BENCH_REQUIRE_DOCKER=1 → run.
Seam: `bench_smoke_support.require_docker(case)` with the Docker probe patched.

## allowed_paths (approved)
| Glob | Why |
|---|---|
| `bench/harness_trial.py` | the steps (new, stdlib) |
| `bench/fake_reviewer.py` | the fake cross-family reviewer (new, FR-91-05) |
| `bench/harbor_agents/**` | the agent adapter `harness.py` (new) |
| `bench/smoke.py` | the `harness` check; `run_trial` gains `kwargs` and `model` |
| `bench/tasks/**` | `plain-feature/harness.toml` (new); the Dockerfile adds git |
| `tests/test_bench_harness_ac*.py` | this ticket's tests |
| `tests/bench_harness_support.py` | the recording environment, the scratch install |
| `tests/bench_smoke_support.py` | AC-09: the `BENCH_TRIALS` opt-in |
| `tests/fake_harbor.py` | accepts `-m`/`--ak`, records argv, harness agent default reward 1 |
| `tests/test_bench_smoke_ac*.py` | WF-97's tests: the extra check changes the fake's call count / rows if needed |
| `tools/module_view.py`, `docs/architecture-implementation.md` | the `bench/` row names the new files |

## Scope sweep
- New identifiers `HarnessAgent`, `harness_trial`, `cycle_invocation`, `ticket_text`,
  `BENCH_TRIALS`, `HARNESS_AGENT`: no hit in `tests/`, `tools/`, `bench/`, `template/`.
  `fake_reviewer` hits only a local name in `template/.harness/tests/test_review.py` (unrelated).
- `.harness/checklists/scope-sweep.md` defines no sweep items (its S-01 is a commented example).
- The Dockerfile change (git added) rebuilds the image WF-97's real trials use (oracle, nop,
  listing): GREEN and G0b re-run them under `BENCH_TRIALS=1`.
- WF-97 pins hit: `tests/fake_harbor.py` defaults any non-oracle/nop agent to a listing with no
  reward, so the new check would fail under the fake → in scope. `tests/test_bench_smoke_ac04.py`
  rows key the plan by `<task>:<agent>`; the all-pass row now runs 4 trials → in scope.
- `tools/module_view.py` `REPO_TREE` row for `bench/` lists its files → in scope, with the
  regenerated `docs/architecture-implementation.md`.
- `.github/workflows/bench-smoke.yml` runs `python3 bench/smoke.py`: unchanged, picks up the new
  check; checkout is shallow, so smoke uses ref `HEAD` (no tag needed). Not in scope (denylist).

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-97 (#97): smoke, harbor_agents, plain-feature | internal | ticket | yes, on origin/main (3d481e1) | proceed |
| Harbor 0.28.0 | external | `bench/smoke.py` `HARBOR` (uvx, pinned) | yes | proceed |
| Docker | infra | real trials | yes (`docker info` exit 0) | proceed + note: CI's harness job has no uv, so real trials skip there; bench-smoke CI runs them |
| tag v1.0 | internal | AC-01 | local only (not pushed) | proceed + note: AC-01's test needs the tag; smoke uses `HEAD` |
| Claude Code CLI in the image | infra | model mode | no | proceed + note: model mode is only built and recorded here (AC-02); installing the CLI and auth in the image is a follow-up (WF-99, the first real cycle) |

## Impact Analysis
- **New modules** (all under `bench/`, outside the installed template, so NFR-91-04 holds):
  `bench/harness_trial.py` (the steps, stdlib), `bench/fake_reviewer.py` (a script run inside
  the container), `bench/harbor_agents/harness.py` (the adapter; with `list_files.py`, the only
  code importing `harbor`).
- **Changed:** `bench/smoke.py` (`run_trial` gains `kwargs` and `model`; `check` gains the
  `harness` check); `bench/tasks/plain-feature/environment/Dockerfile` (git); new
  `bench/tasks/plain-feature/harness.toml`; `tests/fake_harbor.py`;
  `tests/bench_smoke_support.py` (AC-09); `tools/module_view.py` REPO_TREE row for `bench/`.
- **Riskiest points:**
  - the Dockerfile change rebuilds the image every WF-97 real trial uses: re-run them under
    `BENCH_TRIALS=1` at G0b;
  - `harness.toml` is written against today's config schema; a later harness tag that changes
    the schema breaks `install --config` at an older or newer ref (named in the Consumer
    Summary; A/B runs compare v1.0-era refs for now);
  - `git archive` runs on the host with a user-given ref: AC-06 refuses option-like refs and
    resolves with `--end-of-options`;
  - CI's bench-smoke job now runs 4 trials per task (about +35 s) with ref `HEAD` on a shallow
    checkout; `git archive HEAD` works there.
- **Blast radius:** the benchmark only. No template, installer or harness file changes; the
  harness CI job's tests skip real trials (no uv, and AC-09).
- **Dependencies re-checked:** none new beyond the manifest.

## Plan
Ordered by AC. Every file is inside `allowed_paths`. Tests one file per AC:
`tests/test_bench_harness_acNN.py`; shared helpers in `tests/bench_harness_support.py`
(`RecordingEnv`, `run_steps(...)` = `asyncio.run(harness_trial.run(...))`, `scratch_install(case, ref)`
= git archive of the ref + `install.py --config` into a temp git repo, with the reviewer path
mapped).

- **AC-09 first (P-0)**, since every real-trial test depends on it:
  `require_docker(case)`: if neither `BENCH_TRIALS` nor `BENCH_REQUIRE_DOCKER` is `1`, skip
  ("set BENCH_TRIALS=1"); else the existing Docker probe; missing Docker fails under
  `BENCH_REQUIRE_DOCKER=1`, skips otherwise. Test patches `_docker_missing` and the env: the 5
  example rows.
- **AC-01..AC-07: `bench/harness_trial.py`**
  - constants: `ROOT`, `TICKET = "BENCH-1"`, `REVIEWER_TARGET = "/opt/bench/fake_reviewer.py"`,
    `CONFIG_TARGET = "/opt/bench/harness.toml"`, `SRC = "/opt/harness-src"`, `APP = "/app"`,
    `GIT = "git -c user.name=bench -c user.email=bench@localhost"`;
    `AUTH_VARS` not needed (WF-100).
  - `class StepError(RuntimeError)`; `resolve(ref, root=ROOT) -> sha` (refuses `-` prefix, rev-parse
    `--verify --end-of-options <ref>^{commit}`, `git cat-file -e <sha>:install.py`);
  - `ticket_text(instruction) -> str` (refuses `## ` lines);
  - `cycle_command(model) -> (command, env)`;
  - `async run(env, instruction, *, ref, task_dir, mode, model, logs_dir)`: the steps of Terms,
    each through `_step(env, name, command)` that raises `StepError(f"{name}: exit {rc}: …")`;
    `harness.json` written by `_record(logs_dir, **fields)`.
  - AC-02, AC-04 (transport), AC-06, AC-07 and AC-01's sentinel row run against `RecordingEnv`.
- **AC-03: `bench/fake_reviewer.py`** (`python3 fake_reviewer.py OUTPUT WORKTREE`; reads stdin,
  writes the zero-finding JSON with `git -C WORKTREE rev-parse HEAD`) and
  **`bench/tasks/plain-feature/harness.toml`** (as in the evidence file, plus
  `[areas.app] test_dirs = ["."]` so G0b runs something). Test: `scratch_install` at HEAD;
  `h config` subprocess exit 0; load the installed `bin` on `sys.path` in a subprocess (the
  installed harness's modules shadow nothing in this repo: run as
  `python3 -c` with `cwd` = the scratch repo's `.harness/bin`) calling `settings`,
  `run_session`, `_validate_single`; mismatch row.
- **AC-04:** `ticket_text` + installed `h ticket validate`; Description equality; the two
  recording-env rows.
- **AC-01, AC-05, AC-06 real row: `bench/harbor_agents/harness.py`** `HarnessAgent(BaseAgent)`:
  `__init__(logs_dir, model_name=None, *, ref="HEAD", task_dir, mode="model", **kw)`; `run` calls
  `harness_trial.run(environment, instruction, …)`. `smoke.run_trial(task_dir, agent, jobs_dir,
  harbor=HARBOR, kwargs=None, model=None)` adds `--ak k=v` per kwarg and `-m model`.
  `HARNESS_AGENT = "bench.harbor_agents.harness:HarnessAgent"`.
  Dockerfile: `RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*`.
- **AC-08: `smoke.check`** adds the `harness` check after `hidden`:
  `run_trial(task, HARNESS_AGENT, jobs/<task>/harness, harbor, kwargs={"ref": "HEAD", "mode":
  "no-model", "task_dir": str(task.resolve())})`; failure order: error → no reward → reward ≠ 1 →
  no/unreadable `harness.json` → tree ≠ host `git rev-parse HEAD:template/.harness/bin` →
  `preflight_exit` ≠ 0. `tests/fake_harbor.py`: accepts `-m` and repeated `--ak`, appends its
  argv as one JSON line to `$FAKE_HARBOR_ARGV` when set; default for the harness agent: reward 1
  and a `harness.json` with the host HEAD tree and `preflight_exit 0`; knob `harness` (a dict
  merged into it, or null for no file). The WF-97 all-pass row keeps passing on the defaults.
- **Repository map:** `tools/module_view.py` `bench/` row names `harness_trial.py` and
  `fake_reviewer.py`; regenerate `docs/architecture-implementation.md`.
- Architecture-reviewer minors (APPROVE), folded in: `StepError` carries the step's stderr
  tail, and the contract says the task config is valid for v1.0-era refs (a schema change shows
  as an `install` failure with its stderr); the private `_validate_single` is reached through one
  helper in `tests/bench_harness_support.py` that names the coupling; no `bench/` production module
  imports the installed harness. Follow-ups at close: FR-91-19's full no-model cycle depth and
  ASSUMPTION 1 (`ANTHROPIC_MODEL`) to WF-99.
- RED review (NEEDS_REVISION) fixes: the AC-08 harness.json rows carry reward 1.0 (the fake
  replaces its default with a plan entry); `run_steps` re-raises TypeError/AttributeError/
  NameError/ImportError; the empty-model refusal says "model mode needs a model". Constraints
  GREEN keeps: `ticket_text` is checked on the host with the step-1 checks, before any upload
  (AC-04's row asserts no call at all, on purpose); each step's exec holds its marker from
  `STEPS` in `tests/bench_harness_support.py` and no other step's: the ticket step adds
  `work/tickets/BENCH-1.md` by name, and no commit message names `install.py`.
- Trace and gates run as `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 python3 .harness/bin/h …`.

## Progress
- 2026-12-11: loaded, prototype trial run, ACs approved (pause f7616f5e4608), guard armed, plan.
- RED: 9 test files, `h trace --expect red` exit 0, every failure an assertion; RED review
  NEEDS_REVISION (fake plan rows, run_steps re-raise, model message), fixed.
- GREEN, no attempt spent: AC-09 bc887ad, 7d24313 (the probe case was collected on its own);
  AC-01 6806e28 (all production code); AC-02 a4cb3d9; AC-03 722ecf3; AC-04 e8965b3; AC-05
  257b093; AC-06 54c9499; AC-07 eae6226; AC-08 f5c368f; repository map (module_view + doc).
- G0 (`BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 h trace WF-98`): ok, 9 files, no skip; real trials
  AC-01 18 s, AC-05 15 s, AC-06 12 s. G0-scope: no violations. G0b: GREEN, `unittest discover -s
  tests` 119 tests OK in 155 s, no skip (WF-97's real trials on the rebuilt image), selftest 471 OK.
- G1: N/A (not configured).
- G2: architecture-reviewer APPROVE (no findings); tdd-reviewer final NEEDS_REVISION (7 lines
  deletion-insensitive, 2 blocking), fixed with tests in 5 commits, each mutant killed; re-review
  READY. G0/G0-scope/G0b re-run green (122 tests, no skip). `h gate full`: G2 GREEN (122 repo
  tests in 175 s, selftest 471, module_view --check).

## Current state
`in_review`. PR #119, head 822227b (reviewed d1adfd0), CI green. Merge pause **3293be245958**:
waiting on the owner's merge. Cross-family review (6 lenses): F-01 security escalated, owner
decision A (pause 0b6b35f3cfcb): routed to #100, no change here; F-02 fixed fa505e7; F-03 fixed
822227b; F-04 fixed 07f07ec. The first review attempt was blocked by the reviewer's usage limit.

## Next steps
- After the merge: `/ticket-pr-review WF-98` (finalize, memory queue, chore PR).

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | AC-02 note; ASSUMPTION 1; manifest row "Claude Code CLI in the image" | `comment_on 99`: model mode needs the Claude CLI and auth in the image, and the first real cycle must show Claude Code honours `ANTHROPIC_MODEL` | #99 |
| FU-2 | architecture-reviewer (plan, minor 1): FR-91-19's depth | `comment_on 99`: smoke's no-model trial stops at the cycle's preflight (a real cycle needs a model); say there whether that is the agreed smoke depth | #99 |
| FU-3 | Terms step 5; architecture-reviewer G2 note (`_export` raises CalledProcessError) | `comment_on 102`: in model mode, `cycle_exit` 1 (preflight) or 2 (CLI missing) is recorded like a run that stopped short; WF-102 should class them as infrastructure errors; an export failure is not a named step | #102 |
| FU-4 | architecture-reviewer G2 note | `comment_on 100`: the trial record reads `agent/harness.json` (the fingerprint's harness tree); keep its schema in one module (today smoke and harness_trial both know two fields) | #100 |
| FU-5 | Impact Analysis (config schema) | `comment_on 104`: each new task needs its own `harness.toml` (v1.0-era schema) and git in its image | #104 |
| FU-6 | manifest row "tag v1.0" | `drop: AC-01's real test fails naming git fetch --tags when the tag is absent; pushing v1.0 is the owner's call` | — |
| FU-7 | architecture-reviewer G2 note | `drop: bench/ import rules (harbor only in harbor_agents/, no installed-harness import) are checked by review; a gate is worth it only if bench/ grows` | — |

## Agent Outputs

### 2026-12-11T14:26:42+00:00 — tdd-reviewer <!-- agent-json:25d2c04b4c -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "harness_tree is a self-report: harness.json is written by the code under test. A real trial cannot tell whether the value came from the container's `git rev-parse HEAD:.harness/bin` or was computed on the host from the ref. 'Unmodified' is then only as good as the agent's honesty.",
        "Only harness_tree is asserted. `ref`, `commit` and `mode`, which Terms define as fields of harness.json, are pinned by no AC.",
        "The tag v1.0 exists locally only (dependency manifest). Nothing says what the test does when the tag is absent (a fresh clone, or CI's shallow checkout). Today it would fail with an unrelated git error.",
        "Real trial only. Under P-0 it is skipped unless BENCH_TRIALS=1, and neither `[ac] run` nor `[gates] full` sets that flag (see P-0 gap)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: harness.json has ref == 'v1.0', commit == the host's `git rev-parse v1.0^{commit}`, mode == 'no-model', and harness_tree == the host's `git rev-parse v1.0:template/.harness/bin`. Add a recording-env row: the env answers the rev-parse exec with stdout 'deadbeef…', and harness.json's harness_tree equals that sentinel, which proves the value comes from the container. State the missing-tag behaviour: the test fails, naming `git tag v1.0` / `git fetch --tags`.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "In model mode, preflight_exit is undefined: harness.json carries it, but model mode runs no separate preflight. Say what it is (null) and assert it.",
        "The row 'a cycle exit of 3 is recorded' should also assert mode == 'model' and that harness.json exists after the run. Without those, an exception swallowed before the write passes the 'raises nothing' half.",
        "This AC cannot prove that ANTHROPIC_MODEL reaches Claude Code (ASSUMPTION 1). It needs the full running system with the CLI and auth in the image. Record that as a WF-99 obligation, not as proven here.",
        "The bypassPermissions negative is observed through the recording env, which sits outside the mechanism, so that part is fine. It should also cover the uploads' content: no uploaded file carries bypassPermissions, because the config/settings are uploaded."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add Then: harness.json == {mode: 'model', preflight_exit: null, cycle_exit: 0} on the default script. Keep both rows. Add a note: 'ANTHROPIC_MODEL honoured by Claude Code' is verified in WF-99.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The seam `_validate_single` is a private function of the installed harness. That is acceptable only because a full `h review final` needs a forge and a PR. Name the exact callable and say why the public route is out of reach, so a GREEN attempt does not reimplement the check.",
        "head_sha passed to run_session/validation must come from an independent `git -C <scratch> rev-parse HEAD`, taken after a fresh commit the test makes. Otherwise a fake reviewer that echoes a constant could pass if the test reuses a value it read from the reviewer output.",
        "There is no error or edge row. Missing: the reviewer run where the worktree HEAD has moved since the head_sha was taken must be rejected (reviewed_sha mismatch). That shows the validation in use is live (deletion sensitivity of the reviewed_sha check in the fake)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: h config exits 0; run_session(...) returns data with findings == [], review_complete == true, reviewed_sha == the independent rev-parse; the installed _validate_single(cfg, data, head) returns []. Row: with head_sha = the previous commit, the validation returns a 'reviewed_sha … is not' problem.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Only `ticket_text` is tested. The transport into the container (heredoc, echo or upload) is untested, and plain-feature's instruction holds backticks and an HTML comment. Shell quoting in an exec could alter it while AC-04 stays green.",
        "No edge row: an instruction containing a line that starts with `## ` (it would end the Description section early or add a section), or one containing `'`, `$(` or a trailing newline.",
        "'verbatim' needs a defined comparison: the text between `## Description` and the next `## ` heading, stripped of exactly one surrounding blank line, equals the instruction."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add a recording-env row: what run() places at /app/work/tickets/BENCH-1.md (an upload_file's source bytes, or the exec's payload) equals ticket_text(instruction) byte for byte, for an instruction containing ` ' $( ) and a '## X' line. Either ticket_text neutralises '## ' lines and says so, or the AC states that such an instruction is refused with an error.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The Given (no auth variables) must be set by the test on the Harbor process env. run_trial copies os.environ, so the test must remove the three keys (patch.dict with deletion, or a run_trial env parameter). Name which, so the precondition does not depend on the developer's shell.",
        "harness.json should also assert mode == 'no-model' and that harness_tree is a 40-hex value (or equals the host's `git rev-parse HEAD:template/.harness/bin`).",
        "Real trial only: skipped by default under P-0 (see the P-0 gap)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: reward == 1.0, Trial.error is None, harness.json == {ref: 'HEAD', commit: <host HEAD sha>, harness_tree: <host HEAD:template/.harness/bin>, mode: 'no-model', preflight_exit: 0, cycle_exit: null}.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "The real-trial row claims 'reward is null'. Nothing in evidence shows that Harbor 0.28.0 skips the verifier after an agent exception. If the verifier still runs, the reward is 0 (the nop outcome), not null. The prototype covers only the success path. Either prototype it into evidence/WF-98/ or assert only 'Trial.error names no-such-ref and reward != 1'.",
        "Edge row missing: a ref that looks like an option (e.g. `--output=/tmp/x`) reaches `git rev-parse` / `git archive` on the host as an argument. It must be refused, or resolved with `--end-of-options` / `--verify <ref>^{commit}`, with no exec and no upload.",
        "Edge row missing: a ref that resolves to a commit with no install.py (pre-template history). It should be refused on the host before any upload."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Rows: 'no-such-ref' and '--output=/tmp/x' each raise naming the ref, with recorded exec == [] and uploads == []. Real row: Trial.error contains 'no-such-ref' and reward is not 1.0 (or null, if prototype evidence shows the verifier is skipped).",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Contradiction in Terms: the order records agent/harness.json BEFORE the preflight, yet harness.json carries preflight_exit. State when harness.json is (re)written. On preflight failure, does it exist with preflight_exit: 1? Assert it.",
        "Only the preflight failure is covered. Other container steps (git init/commit, install.py, h render, the rev-parse, the ticket commit) have no error row. A non-zero exit from install.py silently continuing is the likeliest regression.",
        "The no-model behaviour when solve.sh exits non-zero is unspecified: raise, or leave it to the verifier?"
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: raises with 'preflight' in the message; harness.json has preflight_exit == 1; no upload_file/upload_dir has dst under /solution; no exec contains 'solve.sh'. Row: install.py exits 1, so the error names the install, no ticket is written and no preflight is run. State and test the solve.sh != 0 behaviour.",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "Row missing: harness reward 1 with an exception (WF-97 has the same row for oracle and nop, and Trial.error must win).",
        "--ak task_dir=<task> needs a defined form (an absolute path). Harbor's cwd is not the repository, so a relative path would break real runs while the fake accepts it.",
        "Under P-0, CI's bench-smoke job is the only place a real harness trial runs by default. Smoke checks only reward == 1, so the 'unmodified harness' claim (AC-01, NFR-91-04) is never checked in CI. Consider making smoke also read agent/harness.json and require harness_tree == the host's `git rev-parse HEAD:template/.harness/bin` and preflight_exit == 0, with a row for each mismatch."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Rows: reward 1 + exception gives '<task>: harness: FakeError: boom'; the fake records argv, and the test asserts --ak task_dir equals the absolute task path. Optionally add rows: harness.json missing / tree mismatch / preflight_exit != 0 each give a '<task>: harness:' line.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "P-0 makes every real trial (AC-01, AC-05, the AC-06 real row, and WF-97's AC-01..03) skip unless BENCH_TRIALS=1. Neither `[ac] run` nor `[gates] full` in .harness/config.toml sets that flag, and `h trace` has no skip handling, so a skipped test reads as green at G0 and G2. As planned, those ACs pass vacuously. The plan must say how the ticket's trace/gate runs set BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1, and record the run's skip count as evidence (e.g. 'Ran N tests, OK' with no 'skipped=').",
      "suggested_name": "test_real_trial_acs_run_with_no_skip_under_bench_trials",
      "target": "tests/bench_smoke_support.py::require_docker (P-0)"
    },
    {
      "blocking": true,
      "missing": "P-0 changes test behaviour (skips with Docker present) but has no AC or test. Needed rows: Docker present and no flag gives SkipTest; BENCH_TRIALS=1 with Docker present runs; BENCH_REQUIRE_DOCKER=1 with Docker missing fails; BENCH_TRIALS=1 with Docker missing skips.",
      "suggested_name": "test_require_docker_skips_without_bench_trials_and_fails_when_required",
      "target": "tests/bench_smoke_support.py::require_docker (P-0 behaviour)"
    },
    {
      "blocking": true,
      "missing": "Error rows for non-zero exits of install.py, h render and the ticket commit (only ref and preflight are covered).",
      "suggested_name": "test_failed_install_stops_before_the_ticket_and_preflight",
      "target": "bench/harness_trial.py::run (container steps)"
    },
    {
      "blocking": true,
      "missing": "The ticket bytes placed in the container equal ticket_text(instruction) for an instruction with shell metacharacters.",
      "suggested_name": "test_ticket_reaches_the_container_byte_for_byte",
      "target": "bench/harness_trial.py::run (ticket transport)"
    },
    {
      "blocking": true,
      "missing": "harness_tree in harness.json is taken from the container exec's stdout, not computed on the host.",
      "suggested_name": "test_harness_tree_is_the_containers_rev_parse_output",
      "target": "bench/harness_trial.py::run (harness_tree source)"
    },
    {
      "blocking": true,
      "missing": "An option-like ref (e.g. '--output=/tmp/x') is refused before any host git side effect or container command.",
      "suggested_name": "test_option_like_ref_is_refused_before_any_exec",
      "target": "bench/harness_trial.py::run (ref resolution)"
    },
    {
      "blocking": false,
      "missing": "Evidence for Harbor 0.28.0 skipping the verifier after an agent exception (reward null). Not under work/handoffs/harness/evidence/WF-98/. The prototype covers only the success path.",
      "suggested_name": "evidence/WF-98/prototype-agent-exception.md",
      "target": "AC-06 real-trial row"
    },
    {
      "blocking": false,
      "missing": ".harness/checklists/scope-sweep.md lists no item ids (template comment only), so no id is missing. The ticket's 'S-01: no hit' refers to the commented example, not a real sweep item: drop it or say 'no sweep items defined'. The sweep also does not mention that the Dockerfile change (adding git) alters the oracle/nop/listing images that WF-97's tests depend on. Re-run WF-97's real trials (with BENCH_TRIALS=1) as part of GREEN.",
      "suggested_name": "n/a",
      "target": "Scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "planned in tests/bench_harness_support.py (in allowed_paths). Needs per-command scripted stdout (for the rev-parse sentinel) as well as exit codes.",
      "requirement": "recording environment (fake Harbor env: exec/upload_file/upload_dir recorded, scripted exit codes and stdout)",
      "status": "MISSING"
    },
    {
      "notes": "planned in tests/bench_harness_support.py; shared by AC-03 and AC-04",
      "requirement": "scratch install of the harness at HEAD with plain-feature harness.toml",
      "status": "MISSING"
    },
    {
      "notes": "tests/fake_harbor.py:34-41 argparse rejects --ak/-m; default() gives any other agent reward None (line 31). In scope.",
      "requirement": "fake_harbor accepts -m/--ak, records argv, harness agent default reward 1",
      "status": "INCOMPLETE"
    },
    {
      "notes": "bench/smoke.py:33-40 takes no kwargs and copies os.environ wholesale",
      "requirement": "run_trial kwargs/model and a way to strip auth env for AC-05",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/config.toml [ac] run / [gates] full set no env; see blocking gap",
      "requirement": "BENCH_TRIALS opt-in wired into the ticket's trace/gate runs",
      "status": "MISSING"
    },
    {
      "notes": "local only, not pushed; specify the failure message when absent",
      "requirement": "tag v1.0 available to AC-01's test",
      "status": "INCOMPLETE"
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

### 2026-12-11T14:30:05+00:00 — architecture-reviewer <!-- agent-json:b79a9eb067 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005 layers): no harness module is added or changed. bench/harness_trial.py drives the installed harness only through its CLI (install.py, h render, h ticket validate, h cycle) inside the container, so bench/ does not reach into the harness's layers in production code.",
    "R-02: the planned harness.toml and fake_reviewer.py (as in evidence/WF-98/prototype-harness-trial.md) name nothing private or project-identifying. The jobs folders and host paths stay out of committed files.",
    "R-03 / FR-91-02 'guard on': model mode passes PERMISSION_MODE=acceptEdits, and AC-02 asserts that no exec and no uploaded file carries bypassPermissions. The guard is not weakened.",
    "NFR-91-04 / ADR-0007: the fake reviewer, the task config and the trial driver all live under bench/ and are uploaded to /opt/bench, outside the installed /app tree. AC-01 and the smoke harness_tree check compare the container's `HEAD:.harness/bin` against the host's `<ref>:template/.harness/bin`. The `[review] command` placeholders `{output}` and `{worktree}` used by the fake reviewer are ones run_session already fills (lenses.py:194-195), so no harness change is needed.",
    "The boundary is sound: harness_trial.py is stdlib-only and harbor-free, and harbor_agents/harness.py is a thin adapter. That keeps `harbor_agents/` as the only harbor importer, which is consistent with the existing REPO_TREE description (tools/module_view.py:54-57)."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "FR-91-19 asks for a no-model fake agent that runs the pipeline end to end. The plan claims only 'the no-model half'. No-model mode stops at `h cycle --preflight-only` followed by `solve.sh` (line 56). Model mode is built but not exercised end to end, and AC-02 says that ANTHROPIC_MODEL reaching Claude Code is a WF-99 obligation (lines 100-101). The Follow-ups table, though, is empty (lines 290-291). The uncovered part of FR-91-19 (the cycle itself in smoke) and the WF-99 obligation are therefore not linked to any component or tracker.",
      "location": "work/handoffs/harness/WF-98-bench-harness-agent.md:8",
      "remediation": "Add Follow-ups rows for the uncovered part of FR-91-19 (a full no-model cycle in smoke, or a statement that preflight is the agreed smoke depth) and for ASSUMPTION 1 (WF-99). Then every FR-91-19 clause maps either to a component here or to a tracked ticket.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The AC-03 test loads the installed harness's `bin` and calls the private `commands.review.lenses._validate_single` (template/.harness/bin/commands/review/lenses.py:441) along with `run_session` (lenses.py:180) and `review.settings` (review.py:112). Only test code does this, and the reason is stated: the public route needs an in_review ticket and a forge (handoff line 108). Even so, benchmark tests now depend on a private symbol of a Commands-layer module. A rename inside the harness would break bench tests with no ADR-0005/0006 signal. Production bench code (harness_trial.py, the adapter, smoke) stays on the CLI, which is correct.",
      "location": "work/handoffs/harness/WF-98-bench-harness-agent.md:256-259",
      "remediation": "Keep the private call limited to the one AC-03 test, behind a single helper in tests/bench_harness_support.py. Name the symbol in that helper's docstring as a pinned coupling, so that a harness refactor has one place to update. No bench/ production module may import the installed harness's modules.",
      "severity": "MINOR"
    },
    {
      "dimension": "configuration",
      "evidence": "One `bench/tasks/plain-feature/harness.toml` is written against today's config schema and passed to `install.py --config` at any ref. The plan records this as a risk, but nothing in the structure ties the config to the ref range it is valid for. A future A/B between refs whose schemas differ would fail at the `install` step (a StepError, which reads as an infrastructure failure rather than a schema mismatch).",
      "location": "work/handoffs/harness/WF-98-bench-harness-agent.md:216-218",
      "remediation": "Either state in harness_trial's contract that the task config is valid for v1.0-era refs and surface the install step's stderr in the StepError, or plan a later per-schema config selection. Record either choice in the Consumer Summary as planned.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "allowed_paths scope check: the plan's changed files (handoff lines 205-212, 276-277) all fall inside the approved allowed_paths (lines 166-178). No diff exists yet, so this was checked against the plan only.",
    "smoke.check (bench/smoke.py:89) grows to four trial kinds, each with its own failure ordering. This is still one responsibility (the smoke expectations of a task), but if WF-99+ adds more harness.json fields, consider having harness_trial own the harness.json reading and validation rather than smoke.",
    "BENCH_TRIALS opt-in (AC-09) traces to WF-97 FU-3, not to a PRD FR/NFR. It is test infrastructure and acceptable, but nothing in .harness/config.toml makes the gates set it. The guarantee rests on the operator invoking `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 h …` (handoff line 278). The bench-smoke CI job runs smoke directly, not the unittest real trials.",
    "harness_trial.run's host-side steps (git rev-parse, git cat-file, git archive) default to ROOT, which couples the trial driver to this repository's layout (install.py at the commit root). The plan's `resolve(ref, root=ROOT)` parameter keeps that seam; no evidence of a problem."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T14:35:42+00:00 — tdd-reviewer <!-- agent-json:a6e5639cff -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: three AC-08 rows cannot pass against a correct smoke check. In the fake, `plan.get(f\"{task.name}:{a.agent}\", default(a.agent))` (fake_harbor.py:68) replaces the whole default when a plan entry exists. It does not merge into it. The rows 'no harness.json' ({\"harness\": None}), 'another tree' ({\"harness\": {\"harness_tree\": \"0\"*40}}) and 'preflight failed' ({\"harness\": {\"preflight_exit\": 1}}) carry no `reward`, so `outcome.get(\"reward\")` (fake_harbor.py:84) is None and the fake writes `verifier_result: null`. The approved failure order is error → no reward → reward≠1 → harness.json → tree → preflight_exit, so a correct smoke prints `plain-feature: harness: no verifier reward`. The rows expect 'no harness.json', 'harness_tree' and 'preflight_exit', so they fail even with the right code. RED hides this because every row fails today. Fix: add `\"reward\": 1.0` to those three plan entries. The other option is to merge the plan entry over `default()` for the harness agent only; merging for all agents would change WF-97's oracle, nop and listing rows.",
      "suggested_name": "test_a_failing_harness_trial_fails_smoke_naming_the_task (rows: no harness.json / another tree / preflight failed, with reward 1.0)",
      "target": "tests/test_bench_harness_ac08.py:21-23 with tests/fake_harbor.py:68,84"
    },
    {
      "blocking": false,
      "missing": "RED test stricter than the approved AC-04 wording. The approved row reads 'refused with an error naming the line, before any exec'. The test asserts `env.calls == []`, which also forbids the uploads that Terms step 2 does before any exec (harness source, reviewer, config). A GREEN that calls ticket_text inside the `ticket` step meets the wording but fails this test. Either change the assertion to `env.execs() == []`, or record in the plan that ticket_text is validated on the host with the step-1 checks, before any upload, and keep the stricter assertion on purpose.",
      "suggested_name": "test_an_instruction_that_opens_a_section_is_refused_before_anything_runs",
      "target": "tests/test_bench_harness_ac04.py:54-58"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (pass for the wrong reason): run_steps catches every Exception, and the empty-model row checks only `assertIn(\"model\", str(err))` plus `env.calls == []`. If `run` lacks or misnames the `model` parameter, the resulting `TypeError: run() got an unexpected keyword argument 'model'` passes that row: no call was recorded and the message contains 'model'. Make run_steps re-raise TypeError, AttributeError, NameError and ImportError so programming errors never count as the expected refusal. Also tighten the row's message check to something only a refusal produces, for example 'model' together with 'mode', or an exact phrase the plan fixes.",
      "suggested_name": "test_model_mode_without_a_model_is_refused_before_anything_runs",
      "target": "tests/bench_harness_support.py:101-106 (run_steps) and tests/test_bench_harness_ac02.py:43"
    },
    {
      "blocking": false,
      "missing": "Implementation constraint implied by the tests but missing from the AC or plan wording: the `ticket` step's commit exec must contain the literal path `work/tickets/BENCH-1.md` (AC-07 counts exactly one exec holding the marker; AC-04 asserts 'the ticket is never committed'). A GREEN that commits with `git add -A && git commit -m 'BENCH-1'` fails AC-07's ticket row with 0 hits and fails AC-04. Likewise every step must keep its marker in its own exec and in no other (for example, no commit message containing `install.py`). The support docstring says this. Add one line to the Plan (`_step` commands: `git add work/tickets/BENCH-1.md && git commit …`) so GREEN does not spend an attempt finding it.",
      "suggested_name": "n/a (plan note)",
      "target": "tests/bench_harness_support.py:31-39 (STEPS)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:61-91. Its exec(command, cwd, env, timeout_sec, user) and its result's return_code, stdout and stderr match how Harbor 0.28.0 is called.",
      "requirement": "RecordingEnv (exec, upload_file and upload_dir recorded with bytes at call time; substring script; rev-parse sentinel)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py:123-147. It reads TASK/harness.toml from the working tree and install.py from `git archive <ref>`; the template is unchanged since v1.0, so this holds. work/tickets/ ships in template/work/tickets/.gitkeep, so the write in AC-04 works.",
      "requirement": "scratch_install at a ref with plain-feature's harness.toml and the reviewer path mapped",
      "status": "EXISTS"
    },
    {
      "notes": "The signatures match template/.harness/bin/commands/review/lenses.py:180 and :441 and review.py:112. The mismatch message at lenses.py:448 ('reviewed_sha … is not the PR head …') satisfies the AC-03 row filter. run_session writes its output to cwd.parent (the scratch tmp), outside the repository.",
      "requirement": "validate_single_review probe (installed review.settings, lenses.run_session, lenses._validate_single)",
      "status": "EXISTS"
    },
    {
      "notes": "The argv recording and harness.json default are correct, but plan entries replace the defaults (fake_harbor.py:68), so a harness row with no reward has no verifier reward (blocking gap above).",
      "requirement": "fake Harbor: -m and --ak, argv recording, harness defaults, `harness` knob",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/test_bench_harness_ac09.py patches bench_smoke_support._docker_missing, which require_docker looks up as a module global, and clears both flags with patch.dict(clear=True). All 5 rows are observed through a real TestResult.",
      "requirement": "require_docker opt-in harness (AC-09)",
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

### 2026-12-11T14:45:20+00:00 — architecture-reviewer <!-- agent-json:b6ac3a8adc -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005): the diff adds or changes no harness module. bench/harness_trial.py imports only the standard library (diff lines 107-112) and reaches the installed harness only through container commands (install.py, h render, h cycle) at bench/harness_trial.py:142-170. bench/harbor_agents/harness.py:12-14 imports only harbor and bench.harness_trial. No bench/ production module imports the installed harness. Plan minor 3 is applied.",
    "R-02: the new committed files (harness.toml, fake_reviewer.py, harness_trial.py, tests) contain only generic names (bench-task, bench@localhost, /opt/bench, /app). They hold no host paths, no private/ content and no project-identifying text.",
    "R-03 / FR-91-02 'guard on': cycle_command (bench/harness_trial.py:91-94) sets PERMISSION_MODE=acceptEdits. tests/test_bench_harness_ac02.py checks that no exec, exec env or benchmark upload carries bypassPermissions. No Tier B, scope rule or hook is touched, so the guard is not weakened.",
    "NFR-91-04 / ADR-0007 ('never modified', 'unmodified installer'): the ref is exported with git archive and installed with its own install.py and its existing --config flag (bench/harness_trial.py:97-100, 143). The fake reviewer and the task config live under bench/ and are uploaded to /opt/bench, outside /app. harness_tree comes from the container's `git rev-parse HEAD:.harness/bin` (bench/harness_trial.py:145-148). smoke (bench/smoke.py:98-118) compares it with the host's HEAD:template/.harness/bin. This also gives ADR-0007's 'harness tree hash' fingerprint a source.",
    "Plan minor 1 is applied. StepError carries the output tail: _tail at bench/harness_trial.py:103-105 is used by _step at :108-112 and by the preflight raise at :167. The module docstring at bench/harness_trial.py:13-14 and the harness.toml header at bench/tasks/plain-feature/harness.toml:2-4 both say the config is valid for v1.0-era refs and that a schema change shows up as an install failure carrying the installer's output.",
    "Plan minor 2 is applied. The private lenses._validate_single, together with review.settings and lenses.run_session, is reached only through validate_single_review (tests/bench_harness_support.py:172-186, probe text at :158-169). Its docstring names this as a pinned coupling and gives the reason for it. Only tests/test_bench_harness_ac03.py calls the helper. The probe runs in a subprocess with cwd set to the scratch install and PYTHONPATH stripped, so the installed modules never enter this repository's import space.",
    "Scope: every file in the diff (bench/fake_reviewer.py, bench/harbor_agents/harness.py, bench/harness_trial.py, bench/smoke.py, bench/tasks/plain-feature/environment/Dockerfile, bench/tasks/plain-feature/harness.toml, docs/architecture-implementation.md, tests/bench_harness_support.py, tests/bench_smoke_support.py, tests/fake_harbor.py, tests/test_bench_harness_ac01..09.py, tools/module_view.py) matches an approved allowed_paths glob.",
    "Boundaries: the layering matches the dependency map. harness_trial.py (stdlib, no harbor) <- harbor_agents/harness.py (thin adapter whose run only delegates, bench/harbor_agents/harness.py:35-37) <- smoke.py, which names the agent only by import string (bench/smoke.py HARNESS_AGENT, next to LIST_AGENT). The REPO_TREE row (tools/module_view.py:54-59) and the regenerated docs/architecture-implementation.md:20 still say harbor_agents/ is the only code importing harbor, and the code agrees."
  ],
  "findings": [],
  "uncertain": [
    "requirements-traceability (carried over from the plan review): the handoff's Follow-ups table is still empty (work/handoffs/harness/WF-98-bench-harness-agent.md:302-304). The Plan defers to close the rows for the uncovered part of FR-91-19 (full no-model cycle depth) and for ASSUMPTION 1 (ANTHROPIC_MODEL, WF-99). This is not a structural defect in the diff. /ticket-close must add both rows, or FR-91-19 keeps an untracked clause.",
    "bench/harness_trial.py:97-100 (_export) uses check=True, so a git archive or tar failure raises CalledProcessError, not a StepError naming the step. resolve() has already refused bad refs, so this path is unlikely. If it does happen, the trial error is less legible than the contract's 'error naming the step'. No AC covers it.",
    "bench/smoke.py:98-118 (_harness_failure) duplicates knowledge of harness.json's schema, which harness_trial.py owns: the field names harness_tree and preflight_exit. This is acceptable at two fields. If WF-99+ adds fields, a reader or validator owned by harness_trial would keep that schema in one module.",
    "Two separate host reads of 'HEAD' resolve the ref: harness_trial.resolve inside the trial, and smoke's `git rev-parse HEAD:template/.harness/bin` after the trial. They agree unless HEAD moves during a smoke run, which does not happen in CI. Noted only as a coupling to the checkout staying still.",
    "Import-direction rules for bench/ are not covered by tools/module_view.py --check, which covers the template layers. The 'no harbor import outside harbor_agents/' and 'no installed-harness import in bench/' properties were checked by reading the diff, not by a gate."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T14:46:32+00:00 — tdd-reviewer <!-- agent-json:ea1419062c -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_bench_harness_ac03.py and tests/test_bench_harness_ac02.py::test_model_mode_runs_the_cycle_with_the_model_and_accept_edits stay green without bench/harness_trial.py:138. AC-03 maps /opt/bench/fake_reviewer.py to the host copy, so it never checks the container upload. AC-02 only asserts that the non-harness uploads are non-empty, and the config and ticket uploads keep that true. The real trials (AC-01, AC-05) run no-model, where preflight only checks that `python3` exists (template/.harness/bin/commands/run/preflight.py:115-120), so the missing reviewer goes unnoticed. This line is the only way FR-91-05's reviewer reaches the container.",
      "suggested_name": "test_the_fake_reviewer_is_uploaded_to_the_path_the_config_names (recording env: one upload_file to harness_trial.REVIEWER_TARGET whose bytes equal bench/fake_reviewer.py; tagged AC-03)",
      "target": "bench/harness_trial.py:138 (await env.upload_file(REVIEWER, REVIEWER_TARGET))"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_bench_harness_ac07.py::test_each_failing_step_raises_naming_it_and_nothing_runs_after_it[ticket] and tests/test_bench_harness_ac01.py::test_the_recorded_tree_is_the_containers_answer stay green without bench/harness_trial.py:148. Terms item 4 says harness.json is written once commit-install succeeds. In every tested path a later write rewrites it (line 159 in model mode, line 164 at preflight), so no test sees whether the first write happened. A trial that fails at the `ticket` step should still leave a record holding harness_tree, and no test checks that.",
      "suggested_name": "test_a_failed_ticket_step_leaves_harness_json_with_the_tree (in the AC-07 loop: harness_json(logs) is None for start/install/render/commit-install, and for ticket it holds harness_tree == SENTINEL with preflight_exit None)",
      "target": "bench/harness_trial.py:148 (_record after commit-install)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_harness_ac06.py::test_a_bad_ref_is_refused_naming_it_with_nothing_sent[--output=...] stays green without bench/harness_trial.py:51. With the guard gone, `rev-parse --verify --quiet --end-of-options` (line 53) fails on the option-like ref, and line 56 raises 'ref ... does not exist', which still names the ref with no exec. If you delete `--end-of-options` and keep the guard, the test also stays green. The test therefore never exercises either layer with the other bypassed. Also, `target.exists()` is a weak check: neither rev-parse nor cat-file can write a file. The dangerous command (`git archive`, line 97) only runs after resolve succeeds. Behaviour is safe either way, so this is defence in depth.",
      "suggested_name": "test_an_option_like_ref_is_refused_as_not_a_ref_name (assert 'not a ref name' in the error for the --output= row)",
      "target": "bench/harness_trial.py:51 (ref.startswith('-') refusal)"
    },
    {
      "blocking": false,
      "missing": "Sensitive only by accident. With line 55 deleted, sha becomes '' and `cat-file -e :install.py` checks the host index, which has install.py, so resolve returns ''. `_export('')` then raises a CalledProcessError whose text does not name 'no-such-ref', so the no-such-ref row of tests/test_bench_harness_ac06.py fails. It would be sturdier for the row to assert the 'does not exist' message.",
      "suggested_name": "test_a_missing_ref_is_refused_as_not_existing",
      "target": "bench/harness_trial.py:55-56 (rev-parse returncode check)"
    },
    {
      "blocking": false,
      "missing": "untested branch: no test passes an unknown mode. If you delete it, mode 'bogus' silently runs the no-model path.",
      "suggested_name": "test_an_unknown_mode_is_refused_before_anything_runs",
      "target": "bench/harness_trial.py:125-126 (mode not in MODES)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_harness_ac07.py stays green if _tail is dropped from line 110. RecordingEnv already answers stderr 'stderr of <marker>', but no test asserts it appears in the error.",
      "suggested_name": "test_a_failed_step_error_carries_its_stderr_tail",
      "target": "bench/harness_trial.py:102-105,110 (_tail: StepError carries the step's stderr tail, architecture-reviewer minor)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test calls run_trial with a model, so every test stays green without bench/smoke.py:42-43. This is a new public parameter of run_trial.",
      "suggested_name": "test_run_trial_passes_the_model_with_dash_m (fake Harbor argv file)",
      "target": "bench/smoke.py:42-43 (run_trial `-m model`)"
    },
    {
      "blocking": false,
      "missing": "untested return: no AC-08 row writes a corrupt or non-object harness.json. If you delete the try/except, smoke crashes with a traceback instead of printing '<task>: harness: unreadable harness.json: ...'. The fake Harbor's `harness` knob only merges a dict, so this row needs a corrupt-harness knob.",
      "suggested_name": "test_a_corrupt_harness_json_fails_smoke_naming_the_task",
      "target": "bench/smoke.py:111-112 (_harness_failure: unreadable harness.json)"
    }
  ],
  "deletion_answers": {
    "AC-01": "Sensitive. Changing harness_tree to anything other than done.stdout (bench/harness_trial.py:146) fails test_the_recorded_tree_is_the_containers_answer (it expects SENTINEL), and so does a wrong commit. The real trial at v1.0 pins the tree against the host's template/.harness/bin.",
    "AC-02": "Sensitive. Inverting or deleting the model branch (line 155), its `return record`, line 159 (_record), cycle_command's env, or the model refusal (128-129) each fails a tagged test. If the cycle goes through _step instead of env.exec, the exit-3 row fails.",
    "AC-03": "The config and validation are sensitive. The container wiring is not: line 138 is a blocking gap.",
    "AC-04": "Sensitive. Deleting the '## ' refusal (lines 70-71) fails test_an_instruction_that_opens_a_section_is_refused_before_anything_runs. Deleting the ticket upload (152) or the ticket step (153) fails the byte-for-byte row.",
    "AC-05": "Sensitive through the real trial only (it ran at G0 under BENCH_TRIALS=1): it covers the solution upload (167), _export, the config upload (139) and line 164.",
    "AC-06": "The cat-file refusal (58-60) is sensitive: deleting it means upload_dir gets called. The rev-parse refusal (55) is sensitive only by accident. The '-' guard (51) is insensitive (non-blocking).",
    "AC-07": "Sensitive per step. Deleting a _step call, or the raise at line 110, fails its subtest. Deleting the preflight raise (165-166) fails both the solve.sh check and the /solution upload check. Line 148 is insensitive (blocking gap above).",
    "AC-08": "Every return of _harness_failure except 'unreadable' is sensitive. The error return is covered by the 'exception with reward 1' row. 'no verifier reward' fails because the fallback text would be 'reward None'. The reward check, the missing harness.json check (the fallback text 'unreadable harness.json: [Errno 2]...' does not contain 'no harness.json'), the tree check, the preflight check and the all-pass None return each have a row. The --ak loop is covered by the argv-file test.",
    "AC-09": "Sensitive. All 5 rows pin the opt-in in tests/bench_smoke_support.py require_docker."
  },
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:67-97 (repo file numbering); it records upload bytes, so the reviewer-upload assertion needs no new fixture",
      "requirement": "RecordingEnv (exec/upload recorder with substring script)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/fake_harbor.py; a corrupt-harness.json knob is missing (only for the non-blocking unreadable row)",
      "requirement": "fake Harbor accepting -m/--ak, argv file, harness knob",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_smoke_support.py require_docker",
      "requirement": "BENCH_TRIALS opt-in for real trials",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py",
      "requirement": "scratch install + validate_single_review",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "One AC per test file, and the tags match `[ac] tag` in .harness/config.toml:31. Tests sit in tests/ under the names allowed_paths gives them. AGENTS.md declares no coverage floor. Files: bench/harness_trial.py, bench/smoke.py, tests/test_bench_harness_ac02.py, tests/test_bench_harness_ac03.py, tests/test_bench_harness_ac06.py, tests/test_bench_harness_ac07.py, tests/bench_harness_support.py.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T14:52:50+00:00 — tdd-reviewer <!-- agent-json:a01cbcbd65 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:74 (the fake env gives each step 'stderr of <marker>'); tests/fake_harbor.py:14,82",
      "requirement": "RecordingEnv / run_steps helpers and fake_harbor knob harness_corrupt",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "All seven gaps from the earlier review now have tests. I read the test files and bench/harness_trial.py. I could not run git or the tests in this context, so the mutation results and gate runs are taken from the caller's report; reading the code agrees with them. Deletion check, gap by gap: (1) bench/harness_trial.py:138-139 (reviewer and config uploads): tests/test_bench_harness_ac03.py:49-52 compares the uploaded bytes at REVIEWER_TARGET and CONFIG_TARGET, so it fails if either upload is deleted. (2) bench/harness_trial.py:148 (first _record): tests/test_bench_harness_ac07.py:22-26 expects no harness.json before commit-install succeeds, and a record with harness_tree == SENTINEL after a failed ticket, preflight or solve step, so deleting line 148 fails the 'ticket' subtest. (3) bench/harness_trial.py:51-60: tests/test_bench_harness_ac06.py:24-33 checks each reason string and that env.calls is empty, and line 34 checks that no '--output=' target file was created on the host. Deleting the '-' guard turns 'not a ref name' into 'does not exist' (git runs with --end-of-options), so the test fails. (4) bench/harness_trial.py:125-126 (unknown mode): tests/test_bench_harness_ac02.py:46-52 checks that 'bogus' appears in the error and that env.calls is empty. Without the check, 'bogus' would fall into the no-model path and run container steps. (5) bench/harness_trial.py:102-110 and 166 (_tail): tests/test_bench_harness_ac07.py:20 checks that 'stderr of <marker>' is in the error for every step, preflight included. (6) The -m and --ak arguments in bench/smoke.py run_trial: tests/test_bench_harness_ac08.py:72-86 reads the argv the fake recorded and checks the -m value and the --ak values in order. (7) bench/smoke.py:112 (unreadable harness.json): tests/test_bench_harness_ac08.py:23-26 has a 'not JSON' row and a 'not an object' row, each expecting 'unreadable harness.json' on the '<task>: harness: ' line. Every new test carries the @ac(WF-98:AC-NN) tag of the AC it extends (AC-02, 03, 06, 07, 08). No new orphan tests and no AC left without a test.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- The first plan review found the opt-in (P-0) untested and unwired: a skipped real trial would
  have read as green at every gate. It became AC-09, and every trace and gate of this ticket ran
  with `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1`, checked for zero skips.
- RED: a fake Harbor edit dropped the listing agent's default (caught by AC-08's own run), and
  three AC-08 rows could never pass (a plan entry replaces the fake's default reward).
- GREEN: the AC-09 probe case sat at module level and was collected as a test of its own.
- G2: seven lines survived deletion (the reviewer upload, the first `harness.json` write, the
  `-` ref guard, `_tail`, the mode check, `-m`, the unreadable-record branch). All seven got
  tests, each mutant killed.
### Finding files
- Harbor's custom-agent kwargs (`task_dir` only for the oracle; `--ak` parsing) came from
  reading Harbor 0.28.0's installed source (`agents/factory.py`, `trial/trial.py`,
  `cli/utils.py` `parse_kwargs`).
### Missing automated checks
- No gate enforces `BENCH_TRIALS` in a ticket's traces: the operator must set it.
- `module_view --check` does not cover `bench/`'s import rules (FU-7).
### Standards
- A recording environment with step markers makes every container step's failure testable
  without Docker; real trials prove the end-to-end path only.
### Expensive calls
- Real harness trials: 12–28 s each. G0b and the full gate run about 160–175 s of repo tests
  with real trials on.
### Instructions that changed nothing
- None noted.
### Missing information
- Whether FR-91-19's "end to end" means through the preflight or through a cycle (FU-2).
### Memory queue
- benchmark-plan.md: WF-98 done (PR pending); real trials opt-in `BENCH_TRIALS=1`; the harness
  agent and its `--ak` contract; model mode not yet runnable (Claude CLI in the image, #99).
