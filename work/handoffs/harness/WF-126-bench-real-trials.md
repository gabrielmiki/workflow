# WF-126: Benchmark: real model trials (the CLI and auth in the task image, cost and tokens)

## Consumer Summary
- **A model trial runs a whole ticket.** `python3 bench/ab.py <base> <candidate> --level quick --auth
  subscription|api-key`, with `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` in the environment.
  First real run (2026-12-12, v1.0 vs a03e60b, the same harness tree): both trials completed, reward 1,
  $1.92 and $1.96, 7.7 and 8.4 minutes (`evidence/WF-126/quick-run/green/`).
- **`bench/usage.py`** (stdlib, imports nothing from bench): `summarize(texts)`, `usage_command(folder)`,
  `read_output(stdout)`, `PRICES`, `PRICES_AS_OF`. Each `message.id` counts once; no usage, or one unpriced
  model, makes the cost missing, never zero. Update `PRICES` and `PRICES_AS_OF` by hand from the pricing page.
- **`harness_trial.run(…, context=)`** fills Harbor's agent context and harness.json's `usage` however the
  model part ends. The persona's own spend is not in it.
- **What a task must give a trial:** Claude Code pinned in its Dockerfile; `[permissions] allow` in its
  `harness.toml` (without it only `h` runs); its tests in a folder (`test_dirs = ["tests"]`, not `"."`).
  The trial adds the git identity (`IDENTITY`) and a bare `origin` in the container (`ORIGIN`).
- **Limits:** 3600 s for the agent, 4800 s for one Harbor run. No cost cap until #102.
- **Real checks are opt-in and a skip is green:** `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1` for Docker,
  `BENCH_MODEL_TRIALS=1 BENCH_REQUIRE_MODEL=1` plus a credential for the model, `BENCH_QUICK_RUN=<folder>` for AC-07.
- **Gotcha:** "better" and "worse" in a quick report mean nothing at one trial a side before #103.

## Context
From WF-101 (#101) FU-1, routed at pause 368ae2012d83. PRD `work/prd/91-benchmark-v0.md`:
FR-91-02, FR-91-03, FR-91-09, FR-91-17, NFR-91-02, NFR-91-06. Depends on WF-101 (merged, 87f9bd5).

Model mode has never run for real. What is missing, found by reading the code:
- The plain-feature image has no `claude` (`bench/tasks/plain-feature/environment/Dockerfile`).
- `h cycle` runs `claude -p` with its output on the terminal and no JSON
  (`template/.harness/bin/core/ports/sessions.py` `run_headless`), and the harness under test is
  never modified (NFR-91-04). So cost and tokens cannot come from the CLI's result line; they come
  from the session transcripts Claude Code writes under `~/.claude/projects/-app/`, which carry
  every API call's `usage` and `model` (`evidence/WF-126/transcript-shape.txt`: one assistant
  message is written once per content block, all copies with the same `message.id` and usage, so
  a plain sum double-counts: 159 messages, 296 lines).
- Harbor 0.28.0 hands a custom agent's `run()` the trial's `agent_result` as `context`; its fields
  `cost_usd`, `n_input_tokens` (including cache), `n_cache_tokens`, `n_output_tokens` are what
  `bench/record.py` reads (`evidence/WF-126/harbor-agent-context.txt`).
- Prices: `evidence/WF-126/pricing.txt` (the pricing page, read 2026-12-11). Cache reads are
  0.05x input on Sonnet 5.5 and Opus 5.5, 0.025x on Fable 5.2, 0.1x on Haiku 5.5; Haiku 5.5 has a
  higher tier for a request whose prompt is over 100,000 tokens.
- The CLI installs with Anthropic's bootstrap installer at a pinned version, the route Harbor's
  own claude-code agent uses: `evidence/WF-126/cli-install-prototype.txt` (2.1.346, +~290 MB,
  `claude --version` works with no network).

## Acceptance criteria (approved 2026-12-11, pause 809bf2e2c5ef; revision 3)
Proof routes: none recorded. `[runtime]` is not configured, so G1 is N/A and no AC carries a
route (as WF-96..WF-101).

**Opt-in checks.** Real Docker (AC-01, the real rows of AC-03 and AC-04) runs with
`BENCH_TRIALS=1`; `BENCH_REQUIRE_DOCKER=1` turns a missing Docker into a failure (the WF-98 rule).
Real model calls (AC-05, AC-06) run with `BENCH_MODEL_TRIALS=1` and a credential; they spend cents
(`claude-haiku-5-5`). AC-07 reads a results folder named by `BENCH_QUICK_RUN`. Each skips without
its variable, and **a skip proves nothing**: `h trace` counts exit 0 as green
(`actrace.py:159`). So `BENCH_REQUIRE_MODEL=1` turns a missing flag, credential or folder into a
failure. The RED and GREEN traces of AC-01, AC-03 and AC-04 run with `BENCH_TRIALS=1
BENCH_REQUIRE_DOCKER=1`, and those of AC-05, AC-06 and AC-07 with `BENCH_MODEL_TRIALS=1
BENCH_REQUIRE_MODEL=1` (and `BENCH_QUICK_RUN` for AC-07); each trace's command, exit code and test
lines go to `evidence/WF-126/traces/`. G0 and G0b without
the flags prove only the skips, and the handoff says so. CI sets none of them.

### AC-01: The task image carries Claude Code, pinned
Given the plain-feature task's `environment/` and the version its Dockerfile pins in
`ARG CLAUDE_CODE_VERSION=<v>`
When its image is built and `claude --version` runs in a container with `--network none`
Then `<v>` matches `^\d+\.\d+\.\d+$`, the command prints exactly `<v> (Claude Code)`, and
`docker image inspect`'s `Config.Env` holds `DISABLE_AUTOUPDATER=1` and
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`
Seam: `docker build` of `bench/tasks/plain-feature/environment`, `docker run`, `docker image
inspect`. Real Docker. The no-model smoke and the existing real trials stay green on the new image
(G0b runs them with `BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1`). The bootstrap script is fetched
unpinned at build time and the binary's checksum is not checked: named for the security review.

### AC-02: Usage is read from the transcripts, each message once, priced per model
Given the texts of session transcript files (JSON Lines) <input>
When `bench.usage.summarize(texts)` reads them
Then the result is <expected>
Examples:
| input | expected |
|---|---|
| one `claude-sonnet-5-5` assistant message written on 3 lines with the same `message.id` | its usage counted once |
| the same `message.id` in two files (a resumed session's file repeating earlier messages) | counted once across all files |
| copies of one `message.id` whose usage fields differ | each field taken at its largest value over the copies |
| messages from `claude-sonnet-5-5` and `claude-haiku-5-5` (a subagent's file) | `models` holds both, each with `input`, `cache_write_5m`, `cache_write_1h`, `cache_read`, `output`; `cost_usd` is the sum of both priced from `PRICES` |
| a `claude-haiku-5-5` message whose prompt (input + cache writes + cache reads) is over 100,000 tokens | priced at Haiku's long-prompt rates; one at exactly 100,000 at the base rates |
| `cache_creation_input_tokens` with no 5m/1h split | priced as 1h writes (never understated) |
| a 5m/1h split that adds up to less than `cache_creation_input_tokens` | the remainder priced as 1h writes |
| a message from a model not in `PRICES` | its tokens counted; `cost_usd` is `None` and `cost_missing` names the model (a partial sum would understate) |
| an assistant record with model `<synthetic>`, or with every usage field zero | not counted; `cost_missing` unaffected |
| a line that is not JSON, not an object, an assistant record without `message.id`, or a usage field that is not a non-negative integer | the line is skipped and counted in `skipped`; the rest is summarized |
| user, system and summary records | not counted |
| a file whose last line has no final newline | its last record counted |
| no text, or texts with no assistant message | `n_input_tokens`, `n_cache_tokens`, `n_output_tokens` and `cost_usd` all `None` (missing, never zero) |
| totals | `n_input_tokens` = input + cache writes + cache reads; `n_cache_tokens` = cache reads; `n_output_tokens` = output, over all models |
Expected costs are computed by hand in the test from `evidence/WF-126/pricing.txt`, not from
`PRICES`, so a wrong table entry fails; compared with `assertAlmostEqual(…, places=9)`.
Seam: `bench.usage.summarize(texts) -> dict` (stdlib), `bench.usage.PRICES`.

### AC-03: The trial hands its usage to Harbor
Given a model-mode `harness_trial.run` against a recording fake environment whose usage exec
answers with transcript texts, and a stub context with Harbor's four fields (default `None`)
When the trial ends <how>
Then <outcome>
Examples:
| how | outcome |
|---|---|
| normally | `<logs_dir>/harness.json` holds `usage` (AC-02's summary, numbers and model names only), and the context's `cost_usd`, `n_input_tokens`, `n_cache_tokens`, `n_output_tokens` equal the summary's |
| with the cycle exiting non-zero | the same |
| with the simulated human raising | the same, read after the signal store; then the error propagates |
| cancelled during a resume (the fake's resume exec blocks until the task is cancelled, as Harbor's agent timeout does: `evidence/WF-126/harbor-agent-timeout.txt`) | the usage is read and the context filled, then `CancelledError` propagates |
| with `context=None` | harness.json holds `usage`; nothing raises |
| with the usage exec timing out, raising (lost container) or exiting non-zero | the usage is missing: the four fields stay `None`; `usage.error` equals the module constant for the cause (`USAGE_TIMED_OUT`, `USAGE_LOST`, `USAGE_FAILED`), never the exec's output; the trial's own outcome is unchanged |
| a setup step failing (before the cycle) | no usage exec runs; the context is untouched |
| in no-model mode | no usage exec runs; harness.json has no `usage`; the context is untouched |
And, in the task image with real Docker (no model): `harness_trial.usage_command()`, run over a
planted `$HOME/.claude/projects/-app` holding two `.jsonl` files (the first without a final
newline), a nested `<session>/subagents/x.jsonl`, a symlink `.jsonl` to a marker file outside the
folder, a FIFO named `.jsonl`, and a file over 64 MiB, outputs what `bench.usage.read_output`
turns into: the three regular files' texts (both records of the unterminated file kept), the
link, the FIFO and the big file named in `skipped_files` (path and reason), the marker file's
content nowhere, within `USAGE_TIMEOUT`. The caps are parameters,
`usage_command(per_file=64 MiB, total=256 MiB)`; a second planted case with a small `total` shows
the files past it skipped and named. harness.json's `usage` carries `skipped_files` beside the
summary's `skipped` (a count of unreadable lines).
And: `HarnessAgent.run` passes Harbor's `context` to `harness_trial.run` (harbor stubbed in
`sys.modules`, as WF-101's pass-through test).
Seams: `bench.harness_trial.run(…, context=<stub>)` with a recording env (extended in
`tests/bench_real_support.py` to raise or block on an exec); `bench.harness_trial.usage_command()`
and `bench.usage.read_output(stdout)`; `bench.harbor_agents.harness.HarnessAgent`.

### AC-04: The credential stays out of the new channels (security invariant)
Given `CLAUDE_CODE_OAUTH_TOKEN` and `ANTHROPIC_API_KEY` set to distinct fake values of at least
8 characters, and auth mode <mode>
When <entry point> runs
Then <it> holds none of the credential values
Examples:
| mode | entry point | it |
|---|---|---|
| subscription, api-key | the trial's usage exec | its `env` (`None`: no variable passed) and its command line |
| subscription, api-key | the trial, with transcripts that echo both values in a message's text | `harness.json` and the context's fields |
| subscription, api-key | the trial, with a usage exec that exits non-zero, and one that raises, each with both values in its stderr and message | `usage.error`, `harness.json` and the context's fields |
| either | `check_install`'s `docker build` (fake docker logging its environment) | its environment and argv |
| either | the plain-feature `Dockerfile` | its text: no `ARG` or `ENV` names either variable; the task has no compose file, so Harbor's build has no other route for a build argument |
| either | a real `docker build` of the image with both values in the builder's environment | `docker history --no-trunc` and `docker image inspect` output |
| subscription, api-key | the cycle, resume and persona execs (unchanged from WF-101) | the mode's value present in `env` only, on no command line |
Seams: `bench.harness_trial.run` with the recording env; `bench.harness_trial.check_install` with
a fake docker on PATH; the Dockerfile's text; real `docker build` (`BENCH_TRIALS=1`).

### AC-05: A resume continues the cycle's session in the container
Given the task image, the run's credential, and `/app` a git repository with an empty
`.claude/settings.json`
When a first session runs in `/app` with the cycle's headless argv (`claude -p <prompt>
--permission-mode acceptEdits --max-turns 250 --settings /app/.claude/settings.json`, as
`sessions.py` `headless` builds it; the test checks its literal against
`template/.harness/bin/core/ports/sessions.py` `ClaudeCode.headless`, called with the same
arguments) and the prompt "Remember the word W. Reply OK.", then
`harness_trial.resume_command("Which word did I ask you to remember? Reply with the word only.")`
runs in `/app`, both with `ANTHROPIC_MODEL=claude-haiku-5-5`
Then the second reply contains `W` as a whole word, case-insensitively (`W` a fresh nonce such as
`velkor4817`, never guessable), and `bench.usage` over `usage_command()`'s output counts at least
two `claude-haiku-5-5` messages
Seam: `docker run` of the image, the credential passed by `-e NAME` (value from the environment,
never on the command line). Opt-in: `BENCH_MODEL_TRIALS=1`, `BENCH_REQUIRE_MODEL=1`.

### AC-06: The persona leaves nothing a resumed agent could read
Given the task image, the run's credential, and the list of every file under `$HOME/.claude`
with its size and modification time, taken in the container
When `simulated_human.persona_command(question, intent)` runs from `/tmp`, `intent` holding a
fresh nonce `I`
Then the command exits 0, no file under `$HOME/.claude/projects` is new or changed, and
`grep -rlF -- I $HOME /tmp /app` finds nothing (the hit set is empty)
Seam: one `docker run` of the image, the steps passed as `sh -c` argv (no script file in the
container holds the nonce): snapshot, persona, snapshot, grep. Opt-in as AC-05.

### AC-07: The first real quick run records cost and tokens
Given Docker, Harbor and a credential
When `python3 bench/ab.py v1.0 <this branch's head> --level quick --auth <mode>` runs by hand
through `h quiet --name wf126-quick`
Then the recorded exit code is 0; `records-a.jsonl` and `records-b.jsonl` each hold N model
records, N = min(2, tasks in the suite) × 1 (ab's quick level), today 1; each record's `cost_usd`
and `tokens` are numbers greater than 0; `report.md`'s `cost_usd` and `tokens` rows show no
missing value; and at least one record's `completed` is true (amended 2026-12-12, pause 9e44b10f05fb)
And what a ticket needs is in the trial's setup: the rendered settings allow the loop's commands and
keep the denials; G0b selects `tests/`, where the practice project keeps its tests; the project has an
`origin` it can fetch from and push to (a bare repository in the container) and its own git identity
Seam: the results folder named by `BENCH_QUICK_RUN`, plus `exit.txt` written beside it from the
`h quiet` result. RED reads the folder of the same command run on this branch before AC-01's
change (no CLI in the image: the cycle fails at once, no token is spent, cost is missing).
GREEN reads the hand run after AC-06. Both folders' reports, records, exit codes and the `h quiet` log, scrubbed,
go to `evidence/WF-126/quick-run/{red,green}/`, checked by hand for the token values and the home
path before the chore PR (the privacy scan of #110 is not built yet). The mode used is recorded
there.

## allowed_paths (approved)
| glob | why |
|---|---|
| `bench/tasks/plain-feature/environment/Dockerfile` | AC-01 |
| `bench/usage.py` | AC-02, new |
| `bench/harness_trial.py` | AC-03, AC-04 |
| `bench/harbor_agents/harness.py` | AC-03 |
| `tests/test_bench_real_ac*.py` | one AC per file |
| `tests/bench_real_support.py` | shared helpers |
| `tools/module_view.py` | the bench row names `usage.py` |
| `docs/architecture-implementation.md` | regenerated by `module_view.py` |

## Scope sweep
- New public identifiers (`summarize`, `read_output`, `PRICES`, `usage_command`, `USAGE_TIMEOUT`, `BENCH_REQUIRE_MODEL`):
  no hit in tests.
- The image's base and packages: no test pins the Dockerfile's text or `3.12-slim`.
- `cost_usd`, `n_input_tokens`: `tests/test_bench_record_ac03.py` and the compare tests use them
  as record fields; unchanged by this ticket (record.py already reads Harbor's fields).
- The task hash changes with the Dockerfile: no test pins a task hash value.
- `tools/module_view.py --check` fails on a new module not named in the bench row: hit, added.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-101 (`ab.py`, credential routing) | internal | ticket | yes, on main (87f9bd5) | proceed |
| Claude Code CLI 2.1.346, bootstrap installer at downloads.claude.ai | external, in the image only | AC-01 | prototype built | proceed + note (pinned version; the installer script itself is fetched at build) |
| A credential: `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`) or `ANTHROPIC_API_KEY` | config / secret | AC-05..07 | not in this shell | human-confirm infra |
| Docker, Harbor 0.28.0 | infra | WF-97 | yes | proceed |

## Impact Analysis
Touched: `bench/tasks/plain-feature/environment/Dockerfile` (the image every plain-feature trial,
smoke check and `check_install` builds: +~290 MB, one more network fetch at build, cached after);
`bench/usage.py` (new, stdlib, host side: parses and prices); `bench/harness_trial.py` (the usage
command run in the container, the read after the model branch, the context fill);
`bench/harbor_agents/harness.py` (passes Harbor's `context`); `tools/module_view.py` and
`docs/architecture-implementation.md` (the bench row).

Riskiest points:
- **The model branch's `finally`.** The usage read joins the store copy in a `finally` that runs on
  a cancellation (Harbor's agent timeout cancels the task once: `evidence/WF-126/harbor-agent-timeout.txt`).
  It must stay bounded (`USAGE_TIMEOUT`) and never raise over the original error.
- **Agent-controlled files.** The transcripts are written by the agent under test. They are read
  inside the container (no host path is ever opened from them), only as regular files with
  `O_NOFOLLOW|O_NONBLOCK` and size caps; the host only parses the JSON the command prints.
  The agent can forge its own usage; that is no worse than forging its own tests, and is noted.
- **Harbor's exec timeout raises `RuntimeError("Command timed out after N seconds")`**, not
  `TimeoutError` (`evidence/WF-126/harbor-exec-timeout.txt`): the classifier maps that message and
  `TimeoutError` to `USAGE_TIMED_OUT`, every other exception to `USAGE_LOST`.
- **Pricing drift.** `PRICES` is dated 2026-12-11; a model the table lacks makes cost missing, never
  understated.

Blast radius: benchmark only (`bench/`, outside the installed template). The harness under test
is unchanged (NFR-91-04). No-model trials gain no exec (AC-03 row). Real trials get slower to
build once.

Dependencies re-checked while reading the code: none new beyond the manifest.

## Plan
Order: AC-01 → AC-07 (AC-05 needs AC-01's CLI and AC-02's `bench.usage`). Tests: one file per AC,
`tests/test_bench_real_acNN.py`; shared helpers in `tests/bench_real_support.py` (transcript
builders, a recording env that can return, raise or block per exec, a stub context with Harbor's
four fields, the Docker and model gates with `BENCH_REQUIRE_MODEL`, the image build helper).

- **AC-01** `Dockerfile`: keep the canary line; `ARG CLAUDE_CODE_VERSION=2.1.346`; apt adds
  `curl ca-certificates`; `RUN curl -fsSL https://downloads.claude.ai/claude-code-releases/bootstrap.sh | bash -s -- "$CLAUDE_CODE_VERSION"`;
  `ENV PATH=/root/.local/bin:$PATH DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`.
  Test: build, `--network none` version, inspect.
- **AC-02** `bench/usage.py`: `PRICES` (USD/MTok per model: `input`, `cache_write_5m`,
  `cache_write_1h`, `cache_read`, `output`; Haiku 5.5 adds `long` above `LONG_PROMPT = 100_000`),
  `summarize(texts) -> dict` (`models`, `n_input_tokens`, `n_cache_tokens`, `n_output_tokens`,
  `cost_usd`, `cost_missing`, `skipped`), `read_output(stdout) -> (texts, skipped_files)`.
  Dedupe across texts by `message.id`, max per field; `<synthetic>` and all-zero usage skipped.
  Test: each Examples row, costs by hand from `pricing.txt`.
- **AC-03** `harness_trial.py`: `USAGE_TIMEOUT = 120`; `USAGE_TIMED_OUT`, `USAGE_LOST`,
  `USAGE_FAILED`; `usage_command(per_file=64 MiB, total=256 MiB)` (a `python3 -c` script walking
  `$HOME/.claude/projects/-app` without following links, printing one JSON document);
  `_read_usage(env)` (exec with no `env`, cwd `/tmp`, `timeout_sec`; classify failures; summarize);
  `run(…, context=None)`: the model branch from the cycle on is wrapped in `try/finally`; the
  finally copies the store (as now) and then reads the usage, writes it to harness.json, and fills
  the context's four fields when it is not `None`. A setup failure happens before the `try`, so
  no usage exec runs. `harness.py`: `run(…, context=context)`.
  - [ ] the read happens after the store copy, also on cancellation (row), bounded.
  - [ ] a failing read never replaces the trial's own exception.
- **AC-04** no new code beyond AC-03's choices (no `env` on the usage exec; fixed error
  sentences; usage holds numbers and model names only); tests for each row, the real build
  with fake values in the builder's environment, then `docker history --no-trunc` and inspect.
- **AC-05**, **AC-06** tests only (real, opt-in), with traces recorded.
- **AC-07** test only; the RED folder is produced on this branch before AC-01's commit, the
  GREEN folder by the hand run after AC-06; both under `evidence/WF-126/quick-run/`.
- `tools/module_view.py`: the bench row names `usage.py`; regenerate
  `docs/architecture-implementation.md`.

**Architecture review (APPROVE, 5 minors), folded in:**
- One owner for the wire format: `usage_command(folder, per_file=, total=)` and `read_output`
  both live in `bench/usage.py` (stdlib, no bench imports); `harness_trial` re-exports
  `usage_command` as its seam, as it does `persona_command`, and keeps the exec side
  (`USAGE_TIMEOUT`, the `USAGE_*` sentences, the classifier, `_read_usage`, the context fill).
- The transcript folder is derived from `APP` in `harness_trial` (`$HOME/.claude/projects/` +
  `APP` with `/` → `-`) and passed in; no second `-app` literal.
- Model names are agent-written: `summarize` admits a name only if it is a `PRICES` key or matches
  `^claude-[a-z0-9.-]{1,64}$`; anything else is counted under `other` (cost missing). AC-04's
  transcript row also plants both credential values in `message.model`.
- `PRICES_AS_OF = "2026-12-11"` is recorded in harness.json's `usage`. A price change makes cached
  cost noise floors incomparable: routed to #103 (FU at close).
- **Wire format (RED review):** the usage command prints one JSON document,
  `{"files": [{"path": <relative>, "text": <file text>}], "skipped_files": [{"path": <relative>, "why": <reason>}]}`;
  its command line carries the folder as a literal argument (`~/.claude/projects/-app`).
  `summarize`'s per-model entry also counts `messages` (distinct `message.id`s). harness.json's
  `usage` always has the four totals (null when the read failed), `skipped`, `skipped_files`,
  `prices_as_of`, and `error` (null, or one of the `USAGE_*` sentences). AC-07 reads
  `<run>/a/records.jsonl` and `<run>/b/records.jsonl` (the AC's `records-a/b.jsonl` wording is
  ab's layout; aligned at close). Residual risk for the security review: a lowercase credential
  of 64 characters or less shaped `claude-…` would pass the model-name pattern (real tokens are
  longer and mixed-case; the results scrub is the backstop).
- The long-prompt tier lives in the entry: `"long": {"above": 100_000, <five rates>}`.
- The finally's usage read catches `Exception` only (a second `CancelledError` propagates).
  Docstrings of `harness_trial` (the context protocol, harness.json's `usage`) and `harness.py`
  updated.

## Progress
- 2026-12-11: drafted, approved (revision 3), plan and architecture reviewed.
- 2026-12-12: AC-01..AC-06 GREEN. First quick run: both trials stopped at the task's setup; four gaps
  closed (a03e60b). Second quick run: both completed. G2 test gaps and the host's bound on the reply (331f7bd).

## Current state
Done. PR #130 merged 2026-12-12 as c113d07 (head 9125217, reviewed at 331f7bd); #126 closed.

## Next steps
None. Follow-ups: #129 (new); comments on #102, #103, #92, #91 (pause c054c06111d8).

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | architecture minors 1-2 | comment_on WF-102: the cycle and resume caps end inside the agent limit; a timed-out trial is not completed, not missing; the outer limit counts the closing reads; the no-model smoke keeps a short one | #102 |
| FU-2 | architecture minor 3, plan review | comment_on WF-103: the cached noise floor is also keyed on the price date and the trial's setup code; no better/worse at one trial a side | #103 |
| FU-3 | owner's question on Docker, security P3, quick-run/green | new_ticket: delete the images the install check and the tests build; check the Claude Code binary's sha256; record the pr-review phase's minutes | #129 |
| FU-4 | quick-run/green | comment_on #92: measured $1.92 to $2.67 and 8 to 10 minutes a completed trial | #92 |
| FU-5 | security P3 | comment_on #91: limit the container's network before any task with third-party content | #91 |
| FU-6 | setup-gaps | drop: `test_dirs = ["."]` crashes G0b with an unclear error; the owner holds that tests do not belong in the root | none |

## allowed_paths amendments
- `bench/tasks/plain-feature/task.toml` [break trial-limits] — a real ticket cycle does not fit the no-model limits (600 s agent, 1200 s Harbor run): owner's answer A at pause 0172aee6f309 _(requested by main session at 2026-12-12T10:35:24+00:00)_
- `bench/smoke.py` [break trial-limits] — a real ticket cycle does not fit the no-model limits (600 s agent, 1200 s Harbor run): owner's answer A at pause 0172aee6f309 _(requested by main session at 2026-12-12T10:35:24+00:00)_
- `bench/tasks/plain-feature/harness.toml` [break trial-setup] — a real trial stops on the task's setup (no allowed commands, tests in the root): owner's answer A at pause 9e44b10f05fb _(requested by main session at 2026-12-12T16:19:51+00:00)_
- `bench/tasks/plain-feature/instruction.md` [break trial-setup] — a real trial stops on the task's setup (no allowed commands, tests in the root): owner's answer A at pause 9e44b10f05fb _(requested by main session at 2026-12-12T16:19:51+00:00)_
- `bench/tasks/plain-feature/human.toml` [break trial-setup] — a real trial stops on the task's setup (no allowed commands, tests in the root): owner's answer A at pause 9e44b10f05fb _(requested by main session at 2026-12-12T16:19:51+00:00)_
- `bench/tasks/plain-feature/environment/repo/**` [break trial-setup] — a real trial stops on the task's setup (no allowed commands, tests in the root): owner's answer A at pause 9e44b10f05fb _(requested by main session at 2026-12-12T16:19:51+00:00)_

## Post-mortem
### What went well
The prototype outside the repository found the setup gaps one at a time, for $5.40 and no repository change.

### What went wrong
- AC-07 as first approved passed on two trials that never started the ticket: it measured the plumbing
  (cost, tokens), not the outcome.
- The quick run compared v1.0 with a head that installs the same harness; found only after approval.
- The setup a hands-off ticket needs (permissions, origin, identity) was never listed at normalize; the
  no-model smoke could not see it.

### Harness gaps
- G2's deletion question found four unproven behaviours that the RED and GREEN reviews had passed.
- The commit guard matches the words of a raw commit inside heredocs and test text; the file tools avoid it.

### Memory queue
- benchmark-plan.md: WF-126 done; a completed plain-feature trial costs about $2 and 8 minutes; #102 next.
- new: an AC about a run names the outcome of the run, not only its measurements.

## Agent Outputs

### 2026-12-11T22:11:20+00:00 — tdd-reviewer <!-- agent-json:3cdaa5537e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The expected version is read from the Dockerfile's own ARG, so the check is only as strong as that ARG. An ARG of 'latest' or 'stable' would still pass the shape check. The test should also require the ARG to match ^\\d+\\.\\d+\\.\\d+$.",
        "'Pinned' only proves the version string. The bootstrap script is fetched unpinned at build time, and nothing checks the installed binary's integrity. This is not blocking: flag it for the security reviewer (the ticket is labelled security)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: the ARG matches ^\\d+\\.\\d+\\.\\d+$, `docker run --network none <img> claude --version` prints exactly '<v> (Claude Code)', and `docker image inspect` Config.Env holds DISABLE_AUTOUPDATER=1 and CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1. Optionally pin and assert a sha256 of the installed binary.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The dedupe scope is not stated. The trial resumes with --continue several times, and Claude Code can write earlier messages of a session into a new session file. The AC must say that a message.id is counted once across all files, not once per file. Add a row: the same message.id in two files is counted once.",
        "No rule for copies of one message.id whose usage differs (for example a growing output_tokens). Say which copy wins (the last, or the max per field) so the result is deterministic.",
        "No rule for Claude Code's synthetic assistant records (model '<synthetic>', zero usage, written on API errors). Under the 'model not in PRICES' row, one such record would make cost_usd None for every trial that hit an API error. Add a row: a '<synthetic>' or zero-usage record is skipped, not counted as an unpriced model.",
        "No row for a cache_creation split that does not add up to cache_creation_input_tokens. Say which value prices it (never understated: price the remainder as 1h writes).",
        "Cost is a float: state the tolerance (for example assertAlmostEqual to 1e-9 USD)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add these Examples rows: | the same message.id in a main file and in a resumed session's file | counted once |; | copies of one id with differing output_tokens | <chosen rule> |; | a '<synthetic>' assistant record | not counted, cost_missing unaffected |; | a 5m/1h split smaller than cache_creation_input_tokens | the remainder priced as 1h |.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "'At most 64 MiB a file and 256 MiB in all' has no stated outcome: is an oversized file skipped, truncated, or does it make the whole usage missing? Is it named in usage.error? As written it cannot be turned into an assertion.",
        "Several claims sit inside the container command: only regular files, no link followed, no FIFO opened, recursion into subagent folders, the size caps. A RecordingEnv can only pin the command's text, and it observes these negative claims through the code under test. They need a real-container check (no model needed) against a public seam that builds the usage command (for example `harness_trial.usage_command()`). That check would plant: a symlink to a marker file outside -app, a FIFO, a file over 64 MiB, and a nested <session>/subagents/x.jsonl.",
        "The framing of the exec's output is not specified. If the files are concatenated, a file with no trailing newline merges its last line with the next file's first line, and both records are lost. Name the framing (for example a tar stream parsed with tarfile, or one newline forced after each file) and add a row: two files, the first without a final newline, both messages counted.",
        "'Normally or not' leaves out the likeliest abnormal end of a long trial: Harbor's agent timeout cancels run() mid-resume. Add a row: the trial cancelled during a resume reads the usage within USAGE_TIMEOUT, fills the context, then re-raises CancelledError. Cite under evidence/WF-126/ the Harbor 0.28.0 code showing that agent_result is still recorded after an agent timeout. The current harbor-agent-context.txt shows only how the context is created.",
        "No row for context=None (WF-101's pass-through test calls run(..., None)): harness.json still gets usage and nothing raises.",
        "A setup StepError before the cycle is unspecified: does a usage exec run, is the context untouched? State it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then for the caps: 'a file over 64 MiB is skipped and named in usage.error; past 256 MiB in total the remaining files are skipped and usage.error says so; the rest is summarized'. Add Examples rows: | cancelled by Harbor's timeout during a resume |, | context is None |, | a setup step fails |. Add a separate real-Docker example (BENCH_TRIALS=1) running `harness_trial.usage_command()` in the task image over the planted files.",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "The new channel usage.error is missing. When the usage exec fails, the error text may carry the exec's stderr (the _tail pattern). Add a row: a usage exec exiting non-zero, or raising, with stderr holding both values leaves usage.error, harness.json and the context without either value.",
        "Only auth mode 'subscription' is in the Given. The usage-exec and harness.json rows should run in both modes (subscription and api-key), as WF-101 AC-05 does, since the credential dict differs.",
        "Harbor's own build of the image (the route a real trial takes, with the token in Harbor's environment) is not named as an entry point. The Dockerfile-text row covers it only if no compose file or build-arg route exists: state that. Add an outside observation: a real build with both fake values in the builder's environment, then `docker history --no-trunc` and `docker image inspect` hold neither value (BENCH_TRIALS=1)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add Examples rows: | the trial with a failing usage exec whose stderr echoes both values | harness.json, usage.error, context |; | each of the above in api-key mode |; | a real `docker build` with both values in its environment | `docker history --no-trunc` and `docker image inspect` output |.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The first session is a bare `claude -p`, not the cycle's command. The AC title claims the cycle's session continues. Run the first session with the argv the cycle actually uses: Sessions.headless's flags (--permission-mode, --max-turns, --settings /app/.claude/settings.json), via the installed harness or the same argv.",
        "Opt-in proof: `h trace` treats rc 0 as green (actrace.py:159), and an all-skip file exits 0. So without the flag, G0 passes vacuously, and `h trace --expect red` fails on a skip (actrace.py:157). This is acceptable only if (a) a require switch (for example BENCH_REQUIRE_MODEL=1, like BENCH_REQUIRE_DOCKER) turns a missing flag or credential into a failure, (b) the RED and GREEN traces for this AC run with BENCH_MODEL_TRIALS=1, the require switch and the credential, and (c) each trace's command, exit code and test lines are saved under evidence/WF-126/. The handoff must say that G0 without the flags proves only the skip.",
        "The test depends on AC-01 (the CLI in the image) and AC-02 (bench.usage). Order GREEN as AC-01, then AC-02, then AC-05, or the RED failure is an import error rather than the missing behaviour.",
        "Match W case-insensitively and as a whole word. Draw W from a large list (or a pronounceable nonce) so a guess cannot pass."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "When: the first session runs with the cycle's headless argv in /app. Then: the second reply contains W (case-insensitive, whole word), and summarize counts >= 2 claude-haiku-5-5 messages. Add a line on the require switch and the recorded trace.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "'No file under ~/.claude holds the intent' is narrower than 'nothing a resumed agent could read'. The agent runs as the same user and can read $HOME/.claude.json (outside ~/.claude, where Claude Code keeps per-project state), /tmp (the persona's cwd, and where Claude Code writes temporary files) and /app. Extend the grep to $HOME (including .claude.json), /tmp and /app.",
        "The same opt-in rules as AC-05 apply: a require switch, RED and GREEN traces run with the flag, and their logs under evidence/WF-126/."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: the command exits 0; no file under $HOME/.claude/projects is new or changed (the size+mtime snapshot); `grep -rlF -- I $HOME /tmp /app` finds nothing outside the snapshot tool's own files.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "'It exits 0' cannot be observed through the stated seam: the test reads only the results folder. Record the exit code (for example the h quiet log of the hand run, under evidence/WF-126/quick-run/) and have the test read it, or drop that clause from the test's Then.",
        "'Every model trial's record' passes on zero records. State the expected count: the quick level's tasks times its repeats, per side, from ab.py's level table. Assert that count on both records-a.jsonl and records-b.jsonl.",
        "A cost of 0 or 0 tokens would pass 'a number'. Require cost_usd > 0 and tokens > 0.",
        "report.md is read, but nothing is asserted about it. Say what it must show (for example the cost and tokens rows have no 'missing' entry), or drop it from the seam.",
        "The RED route is not stated. Without BENCH_QUICK_RUN the file skips (rc 0), so `h trace --expect red` fails. State which folder RED reads (for example a v1.0-vs-v1.0 or WF-101-era results folder whose records lack cost), and that GREEN reads the hand run. Record both runs under evidence/WF-126/ with the command and exit code.",
        "The '--auth <mode>' placeholder: name the mode used, or record it in the evidence."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: the recorded exit code of the hand run is 0; records-a.jsonl and records-b.jsonl each hold <N> model records; each has cost_usd > 0 and tokens > 0; report.md's cost and tokens rows have no 'missing' entry. RED: BENCH_QUICK_RUN names <a folder without cost>.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Cross-file dedupe by message.id: a resumed session's file repeating earlier messages would double-count cost.",
      "suggested_name": "test_a_message_id_in_two_files_counts_once",
      "target": "bench/usage.py::summarize"
    },
    {
      "blocking": true,
      "missing": "A '<synthetic>' or zero-usage assistant record must not make cost_usd None.",
      "suggested_name": "test_synthetic_records_do_not_mark_cost_missing",
      "target": "bench/usage.py::summarize"
    },
    {
      "blocking": true,
      "missing": "RED negative claim without an outside observation (planned): no link followed, no FIFO opened, the size caps and recursion are visible only through the command's text in a RecordingEnv. A real-container run of a public usage-command seam over planted files is needed.",
      "suggested_name": "test_usage_command_reads_only_regular_jsonl_files_in_the_container",
      "target": "bench/harness_trial.py::run (usage exec)"
    },
    {
      "blocking": true,
      "missing": "The usage is read and the context filled when Harbor cancels the trial (agent timeout) during a resume.",
      "suggested_name": "test_a_cancelled_trial_still_hands_its_usage_to_harbor",
      "target": "bench/harness_trial.py::run"
    },
    {
      "blocking": true,
      "missing": "The exec output framing: two files, the first without a trailing newline, both counted.",
      "suggested_name": "test_files_without_a_final_newline_lose_no_record",
      "target": "bench/harness_trial.py::run"
    },
    {
      "blocking": false,
      "missing": "context=None: harness.json still holds usage and nothing raises.",
      "suggested_name": "test_a_trial_without_a_context_still_records_usage",
      "target": "bench/harness_trial.py::run"
    },
    {
      "blocking": true,
      "missing": "A security-invariant channel: a failing usage exec whose stderr echoes the credential leaves usage.error clean. Cover both auth modes.",
      "suggested_name": "test_a_failed_usage_exec_leaks_no_credential_into_usage_error",
      "target": "bench/harness_trial.py::run (usage.error)"
    },
    {
      "blocking": false,
      "missing": "An outside observation of the build channel: a real build with fake credentials in the builder's environment, then docker history and inspect hold neither value.",
      "suggested_name": "test_a_real_build_bakes_no_credential_into_the_image",
      "target": "bench/tasks/plain-feature/environment/Dockerfile"
    },
    {
      "blocking": true,
      "missing": "A require switch, so a missing flag or credential fails instead of skipping, and the recorded flagged RED and GREEN traces. Otherwise G0 is vacuous (actrace.py:159, rc 0 is green) and RED cannot pass (actrace.py:157).",
      "suggested_name": "require_model_trials (helper in tests/bench_real_support.py)",
      "target": "AC-05/AC-06/AC-07 opt-in tests"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:61 RecordingEnv answers by substring with (rc, stdout). It cannot raise on an exec (timeout, lost container) or block until cancelled; both are needed for AC-03's rows. Extend it in tests/bench_real_support.py (allowed) rather than in the shared helper, which is outside allowed_paths.",
      "requirement": "Recording fake environment for the trial",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_real_support.py; mirror evidence/WF-126/harbor-agent-context.txt.",
      "requirement": "Stub of Harbor's AgentContext (four fields, defaults None)",
      "status": "MISSING"
    },
    {
      "notes": "Build them in tests/bench_real_support.py, shaped after evidence/WF-126/transcript-shape.txt.",
      "requirement": "Transcript fixtures (multi-line message, subagent file, resumed-session copy, synthetic record, malformed lines)",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_smoke_support.py:44-57 is the pattern (BENCH_TRIALS / BENCH_REQUIRE_DOCKER). It belongs in tests/bench_real_support.py.",
      "requirement": "Opt-in real-model gate (BENCH_MODEL_TRIALS + credential + a require switch)",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_ab_support.py world()/tool_records(w, 'docker'); it logs only the credential variables, which is enough for AC-04.",
      "requirement": "Fake docker that logs its environment and argv (check_install)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_ab_ac05.py:370-403.",
      "requirement": "harbor stub in sys.modules for the HarnessAgent pass-through",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_smoke_support.py:44 (BENCH_TRIALS=1 / BENCH_REQUIRE_DOCKER=1).",
      "requirement": "Real Docker gate for AC-01 and the real usage-command check",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "notes": [
    "Proof routes: [runtime] is not configured, so G1 is N/A. Every AC is treated as route 'none' with the handoff's one global reason, consistent with WF-96..WF-101.",
    "Scope sweep: .harness/checklists/scope-sweep.md has no item ids, so no result is required. The handoff's 'S-01' does not exist in that checklist; drop the id or add the item there through the retro.",
    "Cited evidence opens: pricing.txt, transcript-shape.txt, harbor-agent-context.txt and cli-install-prototype.txt are all under work/handoffs/harness/evidence/WF-126/. evidence/WF-126/quick-run/ is an output to come, not a citation. The Harbor timeout behaviour that AC-03's cancellation row relies on still needs a citation.",
    "Each AC needs its own test file (tests/test_bench_real_acNN.py). AC-04's real-build row and AC-03's real usage-command row go in their own AC's file, not a shared one."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T22:14:26+00:00 — tdd-reviewer <!-- agent-json:eaa0980ad3 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Closed: the semver ARG check, the exact output and Config.Env are all measurable, and the checksum gap is named for the security review.",
        "Still open: AC-01 is entirely a real-Docker test. Without BENCH_TRIALS=1 its RED trace exits 0 on a skip, so `h trace --expect red` fails (actrace.py:157), and its GREEN trace is vacuous (actrace.py:159). The opt-in paragraph requires flagged, recorded traces only for AC-05/06/07."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Extend the opt-in paragraph: the RED and GREEN traces of AC-01, AC-03 and AC-04 run with BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1, and each trace's command, exit code and test lines go to evidence/WF-126/traces/.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "All earlier findings are closed: dedupe across files, max per field, <synthetic>/zero-usage records, the split remainder priced as 1h, the no-final-newline row, places=9, hand-computed prices from pricing.txt.",
        "Non-blocking: the summary's `skipped` is a line count, while AC-03's real row has `read_output` naming skipped files under `skipped` too. Give the second one its own name (for example `skipped_files`) and state where it lands in harness.json, so the assertions target one shape."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Name read_output's list of skipped files `skipped_files` (path plus reason) and say whether harness.json's `usage` carries it.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Closed: every row now has an outcome. Cancellation is backed by evidence/WF-126/harbor-agent-timeout.txt: the asyncio.timeout cancels the task once, its finally blocks run, and Harbor fills the context only if the agent left it empty. context=None, setup failure, a failing usage exec and no-model mode each have a row. The container-side claims are moved to a real-Docker row over planted files, with a public usage_command()/read_output seam.",
        "Blocking: the real-Docker row lives in the AC-03 file and skips without BENCH_TRIALS. AC-03's GREEN trace would then pass with the link/FIFO/size/recursion claims unproven. See the AC-01 fix.",
        "Non-blocking: 'past 256 MiB in all, the remaining files are skipped and named' sits outside the planted list, so it is unclear whether it is tested. Planting more than 256 MiB in a test is heavy. Let usage_command() take the two caps as parameters (defaults 64 MiB and 256 MiB) and test the total cap with small values, or state that this cap is unasserted.",
        "Non-blocking: 'usage.error is a fixed sentence naming the cause'. Name the sentences as module constants (one each for timeout, lost container, non-zero exit) so the test asserts equality with a constant, not a substring."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add AC-03 to the BENCH_TRIALS/BENCH_REQUIRE_DOCKER trace rule. Parametrize the caps in usage_command(per_file=, total=) and add a planted-files case with a small total cap. Expose the usage.error sentences as constants.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Closed: both auth modes, the usage.error channel (non-zero exit and raise, with the values in stderr and in the exception message), the Dockerfile text plus the 'no compose file' statement (verified: bench/tasks/plain-feature has only task.toml, harness.toml, human.toml and environment/), and an outside observation through a real build plus `docker history --no-trunc`.",
        "Blocking (shared with AC-01): the real-build row skips without BENCH_TRIALS, so the AC-04 traces must run with the Docker flags and be recorded."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "As AC-01: the AC-04 traces run with BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 and are saved under evidence/WF-126/traces/.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Closed: the first session uses the cycle's headless argv; the nonce is matched as a whole word, case-insensitively; usage is counted through usage_command(); the require switch and recorded traces are in place.",
        "Non-blocking: the argv is copied as a literal from sessions.py's headless(). If the harness changes its flags, the test drifts silently. Either build the argv from the installed harness's Sessions.headless inside the container, or add a one-line check that the literal still matches template/.harness/bin/core/ports/sessions.py:61-62.",
        "Order reminder: GREEN AC-01 and AC-02 before AC-05 (it needs the CLI and bench.usage)."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Derive the first session's argv from Sessions.headless, or pin the copied literal against sessions.py in the same test.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Closed: the grep now covers $HOME (including .claude.json), /tmp and /app; the snapshot diff is an outside observation; the require switch applies.",
        "Non-blocking: 'nothing but the test's own command file' should be asserted as the hits being a subset of {<that exact path>}. Better still, pass the command by stdin or argv so no file holds the nonce and the expected hit set is empty."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: the grep's hit set is empty. Run the persona command via `sh -c` argv, with no script file written to the container.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Closed: the exit code comes from exit.txt written from the h quiet result; N = 1 per side matches bench/ab.py:58 (LEVELS quick = (2, 1)) and the single task bench/tasks/plain-feature; cost and tokens must be > 0; report.md rows are asserted; the RED folder is the same command before AC-01 (no CLI, so cost is missing and nothing is spent); the mode is recorded; the scrubbed copies go to evidence/WF-126/quick-run/{red,green}/.",
        "Note: exit.txt is written by hand, so the recorded exit code is only as trustworthy as that step. Keep the h quiet log beside it in the evidence so the code can be checked against the log."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Copy the h quiet log for wf126-quick next to exit.txt in evidence/WF-126/quick-run/{red,green}/.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The flagged, recorded RED and GREEN traces are required only for AC-05/06/07. The real-Docker tests skip to rc 0 without BENCH_TRIALS, so AC-01's RED cannot pass (actrace.py:157), and the GREEN traces of AC-01/03/04 would be green with their real-Docker claims unrun (actrace.py:159). Extend the rule: these traces run with BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1 and are saved under evidence/WF-126/traces/.",
      "suggested_name": "require_docker trace rule in the opt-in paragraph",
      "target": "AC-01, AC-03 (real usage_command row), AC-04 (real build row): trace rule"
    },
    {
      "blocking": false,
      "missing": "The total cap's outcome is stated but has no planted case. Parametrize the caps and test with a small total.",
      "suggested_name": "test_usage_command_skips_and_names_files_past_the_total_cap",
      "target": "bench/harness_trial.py::usage_command (256 MiB total cap)"
    },
    {
      "blocking": false,
      "missing": "Fixed sentences should be named constants so the assertion is exact equality.",
      "suggested_name": "test_a_failed_usage_exec_records_the_fixed_error_sentence",
      "target": "bench/harness_trial.py::run (usage.error)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned as an extension in tests/bench_real_support.py (allowed path). tests/bench_harness_support.py:61 RecordingEnv only returns (rc, stdout). Built at RED.",
      "requirement": "Recording env that can raise on an exec or block until cancelled",
      "status": "MISSING"
    },
    {
      "notes": "Planned in tests/bench_real_support.py. Mirror evidence/WF-126/harbor-agent-context.txt; built at RED.",
      "requirement": "Stub of Harbor's AgentContext (four fields, default None)",
      "status": "MISSING"
    },
    {
      "notes": "Planned in tests/bench_real_support.py, shaped after evidence/WF-126/transcript-shape.txt; built at RED.",
      "requirement": "Transcript fixtures (multi-line message, cross-file copy, differing copies, synthetic, split remainder, malformed, unterminated)",
      "status": "MISSING"
    },
    {
      "notes": "Planned in tests/bench_real_support.py on the pattern of tests/bench_smoke_support.py:44-57; built at RED.",
      "requirement": "Opt-in real-model gate with BENCH_REQUIRE_MODEL=1",
      "status": "MISSING"
    },
    {
      "notes": "tests/bench_smoke_support.py:44.",
      "requirement": "Real Docker gate (BENCH_TRIALS / BENCH_REQUIRE_DOCKER)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py world()/tool_records(w, 'docker').",
      "requirement": "Fake docker that logs its environment and argv (check_install)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_ab_ac05.py:370-403.",
      "requirement": "harbor stub in sys.modules for the HarnessAgent pass-through",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "notes": [
    "Revision 2 closes every finding from the first review except one that the revision itself exposes: the trace rule covers the real-model checks but not the real-Docker ones. Adding AC-01, AC-03 and AC-04 to that sentence is the only blocking change.",
    "The four MISSING items are helpers that the plan assigns to tests/bench_real_support.py, an allowed path, and that RED will build. By the output rule they still force NEEDS_REVISION. With the trace-rule fix applied, they are the only thing left behind this verdict. Whether planned-but-unbuilt helpers block approval is the caller's call, not a test-plan defect.",
    "Evidence: evidence/WF-126/harbor-agent-timeout.txt opens and supports AC-03's cancellation row (lines 25-26: asyncio.timeout cancels once and finally blocks run; lines 28-32: Harbor fills the context only if the agent left it empty). Every other citation opens. The quick-run/ and traces/ folders are future outputs.",
    "Scope sweep: .harness/checklists/scope-sweep.md has no item ids, so no result is required.",
    "Routes: [runtime] is not configured, so G1 is N/A. Every AC is treated as route 'none', consistent with WF-96..WF-101."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-11T22:15:27+00:00 — tdd-reviewer <!-- agent-json:00bf45abc3 -->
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
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Not blocking, an order note: GREEN AC-01 (the CLI) and AC-02 (bench.usage) before AC-05, so its RED failure is the missing behaviour and not an import error."
      ],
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
        "Not blocking: exit.txt is written by hand. The h quiet log kept beside it in evidence/WF-126/quick-run/{red,green}/ is what makes it checkable, so the GREEN reviewer should compare the two."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "Not yet built. The plan assigns it to tests/bench_real_support.py (allowed path) and builds it at RED, extending tests/bench_harness_support.py:61 RecordingEnv. Here INCOMPLETE means planned at an allowed path but not yet built; MISSING would mean no plan names it.",
      "requirement": "Recording env that can raise on an exec or block until cancelled",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_real_support.py and built at RED. Mirror evidence/WF-126/harbor-agent-context.txt.",
      "requirement": "Stub of Harbor's AgentContext (four fields, default None)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_real_support.py and built at RED, shaped after evidence/WF-126/transcript-shape.txt.",
      "requirement": "Transcript fixtures for AC-02's rows",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_real_support.py on the pattern of tests/bench_smoke_support.py:44-57; built at RED.",
      "requirement": "Opt-in real-model gate (BENCH_MODEL_TRIALS + BENCH_REQUIRE_MODEL)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_smoke_support.py:44.",
      "requirement": "Real Docker gate (BENCH_TRIALS / BENCH_REQUIRE_DOCKER)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py world()/tool_records(w, 'docker').",
      "requirement": "Fake docker that logs its environment and argv",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_ab_ac05.py:370-403.",
      "requirement": "harbor stub in sys.modules for the HarnessAgent pass-through",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "notes": [
    "Revision 3 closes every open finding. The trace rule now covers AC-01/03/04 (BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1) and AC-05/06/07 (BENCH_MODEL_TRIALS=1 BENCH_REQUIRE_MODEL=1), with every trace recorded under evidence/WF-126/traces/. skipped_files and skipped are kept apart. The caps are parameters, with a small-total planted case. usage.error equals the constants USAGE_TIMED_OUT, USAGE_LOST and USAGE_FAILED. AC-05's argv literal is checked against ClaudeCode.headless (the class exists at template/.harness/bin/core/ports/sessions.py:42). AC-06 runs through sh -c argv and asserts an empty hit set. AC-07 keeps the h quiet log beside exit.txt.",
    "A judgment call behind READY: the output rule says NEEDS_REVISION when required infrastructure is MISSING. I marked the four planned helpers INCOMPLETE rather than MISSING, because the plan names them at an allowed path and RED builds them, which is the normal order. If you read the rule strictly, they are the only thing that would block; no test-plan defect remains.",
    "The security review should still look at the unpinned bootstrap script and the unchecked binary checksum named in AC-01.",
    "Every cited evidence file opens under work/handoffs/harness/evidence/WF-126/. The scope sweep has no checklist ids to record. G1 is N/A because [runtime] is not configured, so every route is 'none', as in WF-96..WF-101."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T22:27:01+00:00 — architecture-reviewer <!-- agent-json:1529f3254e -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "review-focus.md R-01 (ADR-0005 layers) does not apply here: it governs `template/`, and the plan changes only `bench/`, `tests/`, `tools/module_view.py` and the generated doc, all inside allowed_paths (plan lines 174-184).",
    "R-02: nothing in the plan names private/ or the source project. AC-07's evidence is checked by hand for home paths and token values before the chore PR (plan lines 169-171), which fits ADR-0007's 'scan for credentials and personal paths'.",
    "R-03: the guard is untouched. The plan adds no exec with a credential beyond WF-101's three, and the usage exec carries `env=None` (plan line 250, AC-04 row line 122).",
    "ADR-0007 holds. `harness.json` gains one key, `usage`; record.py ignores keys it does not know (bench/record.py:185-208) and keeps reading Harbor's `agent_result` fields (bench/record.py:144-149), which the context fill now populates. Missing usage leaves those fields `None`, which record.py already reports as missing, never zero. `usage.py` is stdlib and imports no harbor, so `harbor_agents/` is still the only importer of harbor. Transcripts are read into memory and summarized; only numbers and model names are written."
  ],
  "findings": [
    {
      "dimension": "single-responsibility",
      "evidence": "The plan splits one wire format across two modules. `harness_trial.usage_command()` writes the container's JSON document: texts, `skipped_files`, the path and reason per skip, and the framing. `bench.usage.read_output()` (plan line 244) parses that same document. Nothing defines the format in one place, so the writer and the reader can drift apart. The repo already has the opposite precedent: `simulated_human` owns `persona_command` and `harness_trial` only re-exports it as a seam (bench/harness_trial.py:40). `_copy_store` likewise treats the store location as the simulated human's, 'its one owner' (bench/harness_trial.py:217-220).",
      "location": "work/handoffs/harness/WF-126-bench-real-trials.md:248",
      "remediation": "Put the command builder and `read_output` together in `bench/usage.py`, the one owner of the format. It stays stdlib-only with no bench imports. `harness_trial` re-exports it as `usage_command`, so AC-03's seam keeps its name, the same way `persona_command` is handled. `harness_trial` keeps what belongs to running the exec: `USAGE_TIMEOUT`, the `USAGE_*` error constants, the failure classifier, `_read_usage` (no `env`, cwd `/tmp`) and the context fill.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The usage command walks `$HOME/.claude/projects/-app`. The `-app` part is Claude Code's encoding of the project path `APP`, and `simulated_human` owns `APP` (bench/harness_trial.py:44, `APP = simulated_human.APP`, a single definition by an earlier G2 review). Writing `-app` as a literal creates a second definition of the project path.",
      "location": "work/handoffs/harness/WF-126-bench-real-trials.md:249",
      "remediation": "Build the transcript folder from `APP` in `harness_trial` (`/` replaced by `-`) and pass it into the command builder as a parameter. This keeps `usage.py` free of bench imports and leaves `APP` with one owner.",
      "severity": "MINOR"
    },
    {
      "dimension": "invariants",
      "evidence": "AC-04's guarantee for harness.json rests on usage holding 'numbers and model names only' (plan lines 90, 123, 257-258). But the model names are not trusted data. `message.model` is read from transcripts the agent under test writes, and the agent runs with the credential in its exec env (bench/harness_trial.py:307). An agent-written model string therefore flows unchecked into `usage.models` keys and `cost_missing`, then into harness.json. AC-04's transcript row (line 123) only plants the credential in a message's text, not in the model field. The run-folder scrub (bench/ab.py:248) is a backstop, but it does not make the stated guarantee true at the moment harness.json is written.",
      "location": "work/handoffs/harness/WF-126-bench-real-trials.md:257",
      "remediation": "In `summarize`, admit a model name only if it is a key of `PRICES` or matches a fixed, length-bounded pattern such as `^claude-[a-z0-9.-]{1,64}$`. Count anything else under one fixed placeholder, for example `other`, so cost is still marked missing. Extend AC-04's transcript row to plant both credential values in `message.model` as well.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "ADR-0007 requires that results with different fingerprints are never compared, and it caches the A-vs-A noise floor per base ref across runs (line 29). `PRICES` lives in the host's `bench/usage.py` and is dated 2026-12-11 (plan line 222). A later edit to the table changes `cost_usd` for every new run without changing any fingerprint. A cached cost noise floor priced with the old table would then be compared against costs priced with the new one, and nothing would show it. Both sides of a single run share one table, so a single A-vs-B comparison is not affected.",
      "location": "docs/adr/0007-benchmark-method.md:32",
      "remediation": "Give the table a date constant, for example `PRICES_AS_OF`, and record it in harness.json's `usage`. Then either add it to what the cost noise floor is keyed on, or have a later ticket carry it into the record. Until one of these is done, the handoff should say that a price change invalidates cached cost floors.",
      "severity": "MINOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "The price table's shape is mostly sound: one entry per model with the five rates `input`, `cache_write_5m`, `cache_write_1h`, `cache_read`, `output`, in USD per MTok, matching pricing.txt's columns. The weak point is the long-prompt tier. Haiku's `long` rates sit inside its entry, but the threshold is a module-level `LONG_PROMPT = 100_000`, so a second model with a tier, or a different threshold, would need a code change rather than a table edit.",
      "location": "work/handoffs/harness/WF-126-bench-real-trials.md:242",
      "remediation": "Move the threshold into the entry, for example `long: {\"above\": 100_000, <the five rates>}`, so the whole tier lives in the table and the pricing function stays generic.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The duck-typed `context` is consistent with the trial's design. `harness_trial` already takes Harbor's environment by protocol (`exec`/`upload_file`/`upload_dir`, bench/harness_trial.py:5-8) and never imports harbor. A `context` argument with four settable attributes, defaulting to `None`, follows the same pattern. The fill has to live inside the trial's `finally` rather than in the adapter, because after an exception or cancellation there is no return value for `HarnessAgent.run` to read. Two docstrings should be updated: bench/harness_trial.py:5-8 should state the context protocol beside the env protocol, and bench/harbor_agents/harness.py:7-8 currently says the adapter hands over only 'Harbor's environment and the trial's agent/ folder'. The module docstring's list of harness.json fields (bench/harness_trial.py:21-26) also needs `usage`.",
    "Cancellation. On a timeout Harbor cancels the run task once (harbor-agent-timeout.txt:25), so the `finally` can take up to STORE_TIMEOUT + USAGE_TIMEOUT = 180 s past Harbor's agent timeout. I could not tell whether `wait_for_real_time` or a trial-level deadline cuts that short. The plan's 'never raise over the original error' (line 256) must catch `Exception` only, so that a second `CancelledError` during the usage read still propagates and is not swallowed.",
    "Memory and trust split. Up to 256 MiB of JSON Lines is re-encoded inside one JSON document, where every quote is escaped, so it grows. Harbor's `communicate()` then holds it whole, decodes it to str, and `json.loads` makes another copy, per concurrent trial. An alternative is to upload the stdlib `usage.py` to `/opt/bench` (as fake_reviewer.py is uploaded) and summarize in the container, so the host receives only counts per model and still prices them. Both options face the same trust limit, since the agent can already forge its transcripts. The plan's choice keeps the parser out of the agent's reach, at the cost of memory. I am not filing this as a finding, but the caller may want to weigh it against Harbor's concurrency setting.",
    "Measure semantics, not a structural problem. Following Harbor's definition, `n_input_tokens` includes cache reads, and record.py's `tokens` is `n_input + n_output` (bench/record.py:146-149). With transcripts like transcript-shape.txt (2 input tokens against 45,881 cache reads), the `tokens` measure will be almost entirely cache reads. Whether that is the intended reading of FR-91-09 is a PRD question.",
    "Import direction in bench/ is not checked by a linter in [gates] (module_view.py checks only template layers and the bench row's text). The planned edges, harness_trial → usage and usage → nothing in bench, match the supplied map, and I found no file:line that contradicts it."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T22:36:15+00:00 — tdd-reviewer <!-- agent-json:2d2d2276cf -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: an assertion that a correct implementation cannot pass. The test reads summarize()['models']['claude-haiku-5-5'].get('messages', 0) >= 2, but no AC or plan line defines a per-model 'messages' count. AC-02's row (handoff line 67) and the Plan (line 243) list only input, cache_write_5m, cache_write_1h, cache_read and output, and no AC-02 test asserts 'messages'. An implementation that follows AC-02 returns 0 here, so AC-05's GREEN fails, or has to change bench/usage.py with no AC-02 test behind the change. Fix one of two ways: (a) add 'messages' (the count of distinct message.ids per model) to AC-02's Then and assert it in AC-02, for example messages == 1 in test_a_message_written_on_three_lines_counts_once and == 1 in the two-files test; or (b) have AC-05 count the distinct claude-haiku-5-5 message.ids itself, parsing the texts that read_output returns.",
      "suggested_name": "test_a_message_written_on_three_lines_counts_once (add: models[...]['messages'] == 1)",
      "target": "tests/test_bench_real_ac05.py:46-47"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: `with_docker = dict(os.environ, BENCH_REQUIRE_DOCKER='1') if required else os.environ`. With BENCH_MODEL_TRIALS=1 and no BENCH_REQUIRE_MODEL, with_docker is the os.environ object itself. `os.environ.clear()` then empties it, and `os.environ.update(with_docker)` restores nothing. require_docker then runs with only BENCH_TRIALS=1 in the environment: no PATH (shutil.which falls back to the default path and misses `uvx` under ~/.local/bin) and no HOME or DOCKER_HOST for `docker info`. The result is a spurious skip, which h trace counts as green, or a spurious failure. The flagged traces (BENCH_REQUIRE_MODEL=1) take the dict branch and are not affected. Fix: always copy, `with_docker = dict(os.environ, **({'BENCH_REQUIRE_DOCKER': '1'} if required else {}))`, or use `mock.patch.dict(os.environ, {...})` around require_docker.",
      "suggested_name": "require_model (helper)",
      "target": "tests/bench_real_support.py:200-209 (require_model)"
    },
    {
      "blocking": true,
      "missing": "Gap against AC-03 (handoff lines 106-107): 'harness.json's usage carries skipped_files beside the summary's skipped'. No fake-env test plants skipped files. The doc() helper accepts `skipped=` but no test passes it, and nothing asserts harness_json(logs)['usage']['skipped_files']. Deleting the line that copies skipped_files into the record leaves every selected test green.",
      "suggested_name": "test_harness_json_usage_carries_the_skipped_files_and_line_count",
      "target": "bench/harness_trial.py::run (harness.json usage.skipped_files)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (stricter than the AC): `usage[k]` for the four fields raises KeyError, an error rather than a failure, when an implementation records a failed read as {'error': ..., 'prices_as_of': ..., 'skipped_files': ...} without null fields. The AC fixes only the context's fields as None and usage.error as the constant. Either state in the Plan that harness.json's failed usage carries the four keys as null, or assert with `usage.get(k)`.",
      "suggested_name": "check_missing (use usage.get(k), or pin the shape in the Plan)",
      "target": "tests/test_bench_real_ac03.py:101-102 (check_missing)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (wire-format coupling): the fake usage exec answers in a format the tests choose and the Plan never names: {'files': [{'path','text'}], 'skipped_files': [{'path','why'}]}. The AC says 'path and reason', and the test reads s['why']. bench/usage.py owns this format (architecture review). If it is built from the AC's wording ('reason'), or with another envelope, every AC-03 and AC-04 fake test and the real-Docker row fail. Record the exact JSON shape in the Plan's AC-02/AC-03 bullets before GREEN, or build doc() from a bench.usage encoder once it exists.",
      "suggested_name": "doc (helper): pin the wire format in the Plan",
      "target": "tests/bench_real_support.py:74-77 (doc), tests/test_bench_real_ac03.py:199"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (minor): the usage exec is recognised by the substring '.claude/projects'. An implementation that builds the folder with os.path.join(home, '.claude', 'projects', ...) inside its python3 -c script is correct, but the fake would answer it as an unknown exec (rc 0, empty stdout), and every hand-off test would fail with a parse error. A sturdier match is `command == harness_trial.usage_command()`, resolved lazily in exec(). The other option is to state in the Plan that the command line carries the literal folder path.",
      "suggested_name": "UsageEnv.exec: match the usage exec by equality with usage_command()",
      "target": "tests/bench_real_support.py:32,97 (USAGE_MARK)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no fake test asserts that the usage exec carries timeout_sec == USAGE_TIMEOUT (UsageEnv.raw records it at index 3). The Plan's riskiest point ('it must stay bounded') can be dropped and every test stays green. The real-Docker row bounds only the test's own subprocess.",
      "suggested_name": "test_the_usage_exec_is_bounded_by_usage_timeout",
      "target": "bench/harness_trial.py::_read_usage (timeout_sec)"
    },
    {
      "blocking": false,
      "missing": "The architecture review folded two rules into the Plan, and neither has a direct assertion. (1) A name that is neither a PRICES key nor ^claude-[a-z0-9.-]{1,64}$ is counted under 'other' with cost missing. AC-04 checks only n_input_tokens == 12 and the absence of leaks. (2) PRICES_AS_OF is recorded in harness.json's usage. These are plan items, not Examples rows, so the gap does not block, but at final either one is deletion-insensitive.",
      "suggested_name": "test_a_model_name_outside_the_pattern_counts_as_other_with_cost_missing; test_harness_json_usage_records_prices_as_of",
      "target": "bench/usage.py::summarize (model-name admission, PRICES_AS_OF)"
    },
    {
      "blocking": false,
      "missing": "Two observations on AC-04. (a) The usage-exec env assertion accepts any dict without the credential variables, while the AC row says `env` is None. Tighten it to assertIsNone(run_env), as the Plan says 'no env'. (b) The planted model name f'claude-{VALUES[1]}' stays out of harness.json only because the fake values contain uppercase 'WF126'. A lowercase credential of 64 characters or fewer would match ^claude-[a-z0-9.-]{1,64}$ and land in harness.json's model names. Real keys are long and mixed-case, but the AC's Given promises only 'at least 8 characters'. Add a lowercase variant (for example 'claude-' + 'k' * 20 planted as a third token value), or name the residual risk for the security review.",
      "suggested_name": "test_a_lowercase_credential_shaped_model_name_is_not_recorded",
      "target": "tests/test_bench_real_ac04.py:15,40"
    },
    {
      "blocking": false,
      "missing": "Note: exit.txt is asserted first. If the RED folder's hand run recorded a non-zero exit, the RED trace fails on 'exit 0' and never shows that cost and tokens are missing, which is the behaviour under test. Consider collecting all the failures (subTest per clause) so the RED trace shows the missing cost. Separately, the AC text says records-a.jsonl and records-b.jsonl, while the test correctly reads <run>/a/records.jsonl and <run>/b/records.jsonl (bench/ab.py:238, record.RECORDS). Align the AC wording at close.",
      "suggested_name": "test_the_quick_run_exited_0_and_every_record_has_cost_and_tokens (subTests)",
      "target": "tests/test_bench_real_ac07.py:33-48"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_real_support.py:83-117 UsageEnv; cancellation via asyncio.Event().wait() is sound (CancelledError is not caught by simulated_human.drive's `except Exception`, bench/simulated_human.py:225).",
      "requirement": "Recording env that can return, raise or block per exec",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py:120-136 Ctx, records every assignment (used for 'context untouched').",
      "requirement": "Stub of Harbor's AgentContext (four fields, default None)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py:52-77; hand-computed rates in tests/test_bench_real_ac02.py:14-16 match evidence/WF-126/pricing.txt lines 6-8.",
      "requirement": "Transcript fixtures",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py:189-209: the required branch works; the non-required branch clears os.environ (aliasing bug above). It also routes through require_docker, which demands `uvx` on PATH (tests/bench_smoke_support.py:31), unneeded by AC-01/03/04/05/06/07's direct docker calls; harmless only if the trace host has uvx.",
      "requirement": "Opt-in real-model gate with BENCH_REQUIRE_MODEL",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_real_support.py:215-223; the AC-04 build with tokens in the builder's environment will usually be a layer-cache hit, which still proves the image holds no value since no ARG names a credential.",
      "requirement": "Image build helper",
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

### 2026-12-11T22:37:36+00:00 — tdd-reviewer <!-- agent-json:033d8fff64 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Non-blocking weak assertion. `assertNotIn('Evil', r['cost_missing'])` checks list membership when cost_missing is a list such as ['other'], so it passes even if an element held 'Evil Name $(id)' inside a longer string. The surrounding assertions already cover the rule: set(models) == {'claude-sonnet-5-5', 'other'} and 'other' in cost_missing. To make the raw-name claim hold whatever cost_missing's type, assert `assertNotIn('Evil', json.dumps(r))` (and the same for the 65-character name).",
      "suggested_name": "test_a_model_name_outside_the_pattern_counts_as_other_with_cost_missing (serialise before the check)",
      "target": "tests/test_bench_real_ac02.py:114"
    },
    {
      "blocking": false,
      "missing": "Non-blocking. `(command, cwd, run_env, timeout), = env.usage_execs()` raises ValueError when there are zero or two usage execs. That is a test error, not a failure, during GREEN. RED is not affected, because trial_kwargs fails first with an AssertionError. An `assertEqual(len(execs), 1)` before the unpacking turns it into a clean failure.",
      "suggested_name": "test_the_usage_exec_is_bounded_and_runs_outside_the_project",
      "target": "tests/test_bench_real_ac03.py:104"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_real_support.py:190-203 now patches os.environ with mock.patch.dict, so the old aliasing bug is gone. require_docker still needs `uvx` on PATH (tests/bench_smoke_support.py:31); this is harmless on the trace host.",
      "requirement": "Opt-in real-model gate with BENCH_REQUIRE_MODEL",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py:84-118. USAGE_MARK '.claude/projects' now matches the Plan's pin that the command line carries the literal folder (handoff line 280). AC-03 also asserts command == usage_command() (test_bench_real_ac03.py:106).",
      "requirement": "Recording env that can return, raise or block per exec",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py:121-137.",
      "requirement": "Stub of Harbor's AgentContext",
      "status": "EXISTS"
    },
    {
      "notes": "Handoff lines 279-283 give the format {files:[{path,text}], skipped_files:[{path,why}]}, per-model `messages`, and harness.json usage always carrying the four totals (null on a failed read), skipped, skipped_files, prices_as_of and error. These match doc() at tests/bench_real_support.py:74-77, check_missing at test_bench_real_ac03.py:115-124 and test_bench_real_ac03.py:87-97.",
      "requirement": "Wire format and failed-usage shape pinned in the Plan",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": [
    "All prior findings are closed. Per-model `messages` is asserted in AC-02 (tests/test_bench_real_ac02.py:38,46,111), so AC-05's `messages >= 2` (tests/test_bench_real_ac05.py:47) now rests on an AC-02-tested field.",
    "AC-03 now tests skipped_files, skipped and prices_as_of in harness.json (tests/test_bench_real_ac03.py:87-97). It also tests that the usage exec has timeout_sec == USAGE_TIMEOUT, command == usage_command() and cwd /tmp (lines 99-107).",
    "AC-02 now tests `other` bucketing for a non-matching name and for a 65-character claude- name (tests/test_bench_real_ac02.py:103-114). AC-04 asserts run_env is None (tests/test_bench_real_ac04.py:40), and the Plan names the lowercase-credential residual risk for the security review (handoff line 285).",
    "AC-07 asserts each clause in its own subTest (tests/test_bench_real_ac07.py:33-52), so the RED folder's trace shows the missing cost and tokens even if exit.txt is non-zero. The AC text still says records-a.jsonl; the Plan aligns it at close.",
    "The RED failures you reported (bench.usage not importable, run taking no context keyword, the pass-through's None is not Ctx) are failures of the missing behaviour, not import or collection errors. AC-05..07 RED traces still wait for the credential (BENCH_MODEL_TRIALS=1 BENCH_REQUIRE_MODEL=1, plus BENCH_QUICK_RUN for AC-07)."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-12T16:22:52+00:00 — tdd-reviewer <!-- agent-json:609842e89e -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the test fills the placeholder `{dirs}`, but G0b's is `{area_dirs}` (template/.harness/bin/commands/gates/gate.py:151; proc.fill leaves unknown names literal). This is wrong both ways. A correct `discover -s {area_dirs}` stays red, because the literal braces reach the shell. A broken `discover -s {dirs}` goes green here and fails in the real G0b. The planned literal `discover -s tests` passes, so the defect costs an attempt only if GREEN uses the harness's own placeholder. Fix: replace `{area_dirs}` with the absolute tests folder of the scratch repository, as gate.commands does (gate.py:148), or drop the replace and assert that no `{` is left in the command.",
      "suggested_name": "test_g0b_selects_the_tests_folder_and_the_gates_run_its_tests",
      "target": "tests/test_bench_real_ac07.py:71"
    },
    {
      "blocking": true,
      "missing": "No test sees `[paths] test_globs` after the move. `*` does not cross a folder (template/.harness/bin/core/tools/globs.py:13), so if `test_globs` stays `[\"test_*.py\"]`, `h trace` ignores tests/test_wordfreq.py (actrace.py:103) and every AC is `untested`; the production rule also counts the test file as production code (production.py:27). All the always-run tests would stay green, and only the paid quick run would show it. Assert, through the installed harness, that `globs.matches_any(\"tests/test_wordfreq.py\", test_globs)` is true and that `wordfreq.py` does not match. Better: call `actrace.scan` on a tagged file in tests/.",
      "suggested_name": "test_g0_finds_a_tagged_test_in_the_tests_folder",
      "target": "bench/tasks/plain-feature/harness.toml:24"
    },
    {
      "blocking": false,
      "missing": "`[ac] run` is not exercised with the new path. By reading, `python3 -m unittest tests/test_wordfreq.py` run from the root should work (namespace package `tests`, root on sys.path), so I expect no production change. One more subTest in the gates loop, with `{files}` filled as `tests/test_wordfreq.py` and `Ran 2 tests` expected, would prove it for free before the paid run.",
      "suggested_name": "test_g0_runs_a_test_file_in_the_tests_folder",
      "target": "bench/tasks/plain-feature/harness.toml:28"
    },
    {
      "blocking": false,
      "missing": "LOOP_COMMANDS omits `git branch`, which /ticket-load names (template/.claude/commands/ticket-load.md:41, `git branch -r --contains`). It also omits `git show` and `python3 wordfreq.py`. The prototype that completed (proto3) allowed all three (evidence/WF-126/setup-gaps/harness-toml.diff:26-27). GREEN could pass with a narrower list than the one proven to work. Add at least `git branch`; simplest is to pin proto3's list.",
      "suggested_name": "test_the_agent_may_run_the_loops_commands_and_the_denials_stay",
      "target": "tests/test_bench_real_ac07.py:19"
    },
    {
      "blocking": false,
      "missing": "Nothing refuses an over-broad list. The setup-gaps README says the prototype had no raw commit entry because the loop commits through `h commit`, but `git commit` or a bare `git` in `allow` would pass. If that is a decision, assert that `Bash(git commit:*)` and `Bash(git:*)` are absent.",
      "suggested_name": "test_a_raw_commit_is_not_allowed",
      "target": "tests/test_bench_real_ac07.py:50"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:125. It takes the installer from the committed HEAD, and harness.toml and environment/repo from the working tree, so uncommitted GREEN edits to the task are seen.",
      "requirement": "Scratch install of the harness with the task's config",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_real_ac07.py:88-122. Sound by reading: useConfigOnly with no global or system config makes a missing identity fail; the pushed branch is read in the bare repository itself; `git pull --ff-only` needs the upstream. Constraints on GREEN: (1) ORIGIN must be a str and appear literally in the `ticket` exec; (2) use relative paths (`git clone --bare . <ORIGIN>`), because `/app` does not exist on the host; (3) use repository-local `git config`, not `--global` (GIT_CONFIG_GLOBAL is /dev/null); (4) no `git init --bare` in the `ticket` exec, because the marker `git init` must match exactly one exec; (5) the identity must be `bench` / `bench@localhost`.",
      "requirement": "The trial's own git commands replayed on a host repository",
      "status": "EXISTS"
    },
    {
      "notes": "Expected at this stage: GREEN needs a new paid run with the setup closed. The `completed` clause fails on the first run for the right reason: both sides' harness.json under evidence/WF-126/quick-run/first/ record completed false.",
      "requirement": "Results folder of the new hand run for QuickRun",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": [
    "I ran nothing (read-only tools). These conclusions come from reading the code and the saved RED trace.",
    "The RED failures visible in the trace are assertions about the missing behaviour, not import or collection errors. My count matches its 19: 14 allow entries, 2 area_dirs rows, 1 test location, 1 ORIGIN, 1 completed. Ten of them are cut from the saved trace, so that split is inferred.",
    "In test_the_task_names_the_tests_where_they_are, the first assertion fails before the instruction.md and human.toml subTests run, so RED has not shown those two failing. Both files do hold the bare name today (instruction.md:10, human.toml:14), so they would fail.",
    "The three denial checks already pass in RED: they are the config defaults (core/records/config.py:210). They are regression pins, not vacuous: setting `deny = []` would turn them red.",
    "Moving the tests does not break solution/solve.sh or tests/test.sh: neither names test_wordfreq.py. I found no other bench test that pins the old location."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-12T16:23:50+00:00 — tdd-reviewer <!-- agent-json:e1139d7861 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the new test can never go green. `globs.matches_any` returns the first matching pattern or None, not a bool (template/.harness/bin/core/tools/globs.py:44-49). With a correct config the first row gives something like [\"tests/test_*.py\", null], and the test expects [true, false]; the second row expects [true, true] and has the same problem. The refreshed RED trace already shows it: `Lists differ: [None, None] != [True, False]`. Fix: `out = [bool(globs.matches_any(p, sys.argv[1:])) for p in (...)]`. After the fix both rows still fail today for the right reason, because neither `test_*.py` nor `*.py` matches tests/test_wordfreq.py.",
      "suggested_name": "test_the_harness_knows_the_tests_folder_from_the_code",
      "target": "tests/test_bench_real_ac07.py:83-89"
    },
    {
      "blocking": false,
      "missing": "The pinned list is not the one that completed in proto3. It drops `git show`, `git branch` and `python3 wordfreq.py` (evidence/WF-126/setup-gaps/harness-toml.diff:26-27). Evidence for `git branch`: the first run called `git branch -a` with no `git branch` rule and reported its output (quick-run/first/diagnosis.txt:13-24). I found no such evidence for `git show` or `python3 wordfreq.py`; the prototypes allowed both explicitly. The risk is a refused command in the paid run, not a wrong test. Either accept it and note it in setup-gaps/README.md, or add `python3 wordfreq.py`, which is not a read-only git command, if the owner agrees.",
      "suggested_name": "test_the_agent_may_run_the_loops_commands_and_the_denials_stay",
      "target": "tests/test_bench_real_ac07.py:20"
    }
  ],
  "infrastructure": [
    {
      "notes": "Unchanged and sound by reading. Constraints on GREEN: ORIGIN is a str that appears literally in the `ticket` exec; use relative paths (`git clone --bare . <ORIGIN>`); repository-local `git config`; no `git init` in the `ticket` exec; identity `bench` / `bench@localhost`.",
      "requirement": "Scratch install, and the trial's git commands replayed on the host",
      "status": "EXISTS"
    },
    {
      "notes": "Expected at this stage: GREEN needs the repeated paid run.",
      "requirement": "Results folder of the new hand run for QuickRun",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": [
    "I ran nothing (read-only tools); this comes from reading the revised file, the harness source and the refreshed trace.",
    "Closed: (1) the placeholder is `{area_dirs}`, filled with the absolute folder, and a leftover `{` fails. (3) `[ac] run` runs with tests/test_wordfreq.py. (4)/(5) The exact comparison at line 60 refuses any broader entry. My earlier suggestion to forbid `git commit` is withdrawn: the template's default list includes it, and its comment says the guard refuses a raw commit while a ticket is armed (template/.harness/config.toml:70-71).",
    "(2) is the right check; only its expected type is wrong.",
    "I could not verify that the owner approved this exact list. The recorded resolution of pause 9e44b10f05fb says only 'allowed commands' (work/signals/signals.jsonl:303). If the list was approved in the session, record it in the handoff.",
    "The exact pin reads the template's default list, so a later change to that default will turn this test red until the task's harness.toml follows. That is acceptable if intended.",
    "The refreshed trace has 9 failures in 7 tests. That matches my reading: 1 allow list, 2 area_dirs, 1 `[ac] run`, 2 globs, 1 test location, 1 ORIGIN, 1 completed. None is an import or collection error.",
    "The `bool(...)` fix is the only change needed for READY; the other gap does not block."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-12T16:53:59+00:00 — architecture-reviewer <!-- agent-json:b4df4b32db -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "Scope check: all 20 file entries in the diff fall inside the approved allowed_paths or the six recorded amendments (task.toml, smoke.py, harness.toml, instruction.md, human.toml, environment/repo/**). No finding.",
    "R-01 / ADR-0005 / ADR-0006: they govern template/.harness/bin, which the diff does not touch. The bench edges match the supplied map: harbor_agents/harness.py -> harness_trial -> {scrub, simulated_human, usage}. bench/usage.py imports only json, re and shlex, and harbor is still imported only under bench/harbor_agents/.",
    "R-02: nothing in the diff names private/ or the source project.",
    "R-03: the installed guard, hooks and Tier B are unchanged. The wider allow list (bench/tasks/plain-feature/harness.toml:36-41) is the practice project's own config inside the trial container. It leaves `deny` at the harness default, and acceptEdits keeps the hooks on. R-03 asks for such a change to be said in the PR, so the PR text should name the added `git push`, `git rebase`, `git remote`, `git rev-parse` and `python3 -m unittest`.",
    "NFR-91-04 / ADR-0007: the harness under test stays unmodified. The identity is repository-local git config, the origin is a bare repository in the same container (/opt/origin.git), and the permissions use the harness's own [permissions] config key. Both versions get the same setup. harness_tree is still taken from the install commit, before the origin is added.",
    "NFR-91-02: the usage exec receives no env. Failure text is a fixed sentence. The whole usage record is redacted with the run's credential before it reaches harness.json and Harbor's context (bench/harness_trial.py:275-277, 380-384).",
    "All five minors of the plan review are in the code: usage.py owns both ends of the wire format; the transcript folder is derived from APP; model names are admitted by pattern or counted as `other`; PRICES_AS_OF is recorded; the long-prompt threshold sits in the price entry.",
    "Requirements traceability: usage.py and the context fill map to FR-91-09; the CLI in the image, the permissions, the origin and the identity to FR-91-02; the resume and persona checks to FR-91-03; the credential rows to NFR-91-02 and FR-91-17. The setup additions are covered by AC-07 as amended at pause 9e44b10f05fb. No component lacks a requirement."
  ],
  "findings": [
    {
      "dimension": "configuration",
      "evidence": "The agent limit (3600 s) is below the caps nested inside it. `h cycle` defaults to 5400 s (template/.harness/bin/commands/many/cycle.py:55), and cycle_command passes no CYCLE_TIMEOUT (bench/harness_trial.py:155-158). RESUME_TIMEOUT is also 5400 (bench/harness_trial.py:64). So the harness's own wall-clock abort (state recorded, exit 124) can never fire in a trial: Harbor's cancellation always comes first. On that path record['human'] is never set (bench/harness_trial.py:376), so bench/record.py:190-192 records `completed` as missing, with the reason 'a no-model trial'. A slow version's trials therefore drop out of `completed` instead of counting as not completed. This ticket sets the limit, so it fixes the order of the caps. FR-91-15 expects a trial to stop at the cycle's time cap.",
      "location": "bench/tasks/plain-feature/task.toml:13",
      "remediation": "Make the nesting explicit: the cycle and resume caps should end inside the task's agent limit, with room for the closing reads. The cycle's documented CYCLE_TIMEOUT environment variable allows this without touching the harness. Alternatively, route it to #102 (caps) as a named follow-up that also covers how a timed-out trial's `completed` is recorded.",
      "severity": "MINOR"
    },
    {
      "dimension": "configuration",
      "evidence": "TRIAL_TIMEOUT = 4800 is justified as 'past a task's build, agent and verifier limits together' (600 + 3600 + 300 = 4500). A model trial cancelled at the agent limit then also runs the `finally` in bench/harness_trial.py:378-384, which can take STORE_TIMEOUT + USAGE_TIMEOUT = 180 s more. That leaves about 120 s for Harbor's environment start, log collection and teardown. If the outer limit fires, run_trial deletes the job folder (bench/smoke.py:66-70) and the usage this ticket preserves is lost. The guarding test compares only against the three Harbor phases (tests/test_bench_real_ac07.py:34-37). The same constant also bounds each no-model smoke trial, so a hung smoke trial is now cut after 80 minutes instead of 20. In CI the 15-minute job limit (.github/workflows/bench-smoke.yml:19) still applies; a local smoke or ab run has no such limit, against NFR-91-05's 10-minute smoke target.",
      "location": "bench/smoke.py:33",
      "remediation": "Count the trial's closing reads in the outer limit and in the check that guards it. Let the model trials' limit and the no-model smoke limit differ, for example as a run_trial parameter that ab.py supplies, so the smoke level keeps its short bound.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "ADR-0007 (docs/adr/0007-benchmark-method.md:32-33) relies on the fingerprint (model, harness tree, task hash, Harbor version, machine) to stop unlike results being compared. The trial's git identity and origin now shape what the agent can do, but they live in the driver, which no fingerprint field covers (bench/record.py:312-313). The same holds for PRICES (bench/usage.py), which the plan review already raised and the handoff routes to #103. Both sides of one ab run share one driver, so A-vs-B within a run is unaffected. The exposure is the noise floor to be cached across runs (FR-91-11).",
      "location": "bench/harness_trial.py:78",
      "remediation": "Widen the follow-up already routed to #103: key the cached noise floor on the benchmark driver as well as the price date, for example with a driver version or a hash of the trial modules. No change is needed in this ticket beyond naming it at close.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "When Harbor cancels the trial, I could not tell from the repository whether the agent's process inside the container stops, or only the host's `docker exec` client. If it keeps running, the usage read is a snapshot that understates the spend, and the agent could still be editing /app while the hidden tests run in the shared environment. Worth checking against Harbor 0.28.0.",
    "NFR-91-05 at full level: ab.py runs trials one after another (bench/ab.py:162-170), while the NFR assumes 2 at a time. With 5 tasks, 3 repeats and 2 versions, a 3600 s limit bounds the agent phases at 30 h against the 12 h target. Today's one-task quick run is bounded at about 2 h of agent time plus overhead. This is a limit, not an expected duration, and it belongs with #102, #104 and #105.",
    "The handoff says the two-trial quick run was still in progress, so AC-07's GREEN evidence was not available to me. This verdict covers structure only.",
    "I ran nothing (read-only tools). That `python3 tools/module_view.py --check` exits 0 is the caller's statement. Import direction inside bench/ is not enforced by a linter; I checked it by reading the import lines."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-12T16:54:04+00:00 — security-reviewer <!-- agent-json:cd0553e652 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY (the run's mode), only if the download origin is compromised",
      "dimension": "secret-hygiene",
      "evidence": "The build downloads bootstrap.sh unpinned and runs it as root (lines 12-13). Only the version string is pinned (line 10), and `claude --version` (line 15) proves what the binary says, not its integrity. The repository records no digest, so a changed script or binary at that origin would be accepted, and the installed binary later runs with the model credential in its environment (bench/harness_trial.py:359, 362, 369). Rated P3, not P2, for three reasons. The fetch is HTTPS with `-f`, to a file, from the vendor that issues and receives this credential. The build runs in a container and gets no credential: check_install strips it (bench/harness_trial.py:191, 207), and the real-build test finds none in docker history or inspect (tests/test_bench_real_ac04.py:114-121). The exposure needs a compromised vendor origin. I did not read bootstrap.sh, so I make no claim about checks it may do itself.",
      "location": "bench/tasks/plain-feature/environment/Dockerfile:12",
      "owasp": "A08:2021-Software and Data Integrity Failures",
      "remediation": "Commit the expected sha256 of the 2.1.346 linux binary (per architecture) as an ARG beside the version, and run `sha256sum -c` on /root/.local/share/claude/versions/$CLAUDE_CODE_VERSION before the first `claude` run. This covers the binary that receives the credential, whatever the script does. Can be a follow-up.",
      "severity": "P3"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY",
      "dimension": "data-protection",
      "evidence": "The docstring says 'Nothing leaves the container'. That holds for the default `origin` (ORIGIN, line 77), but nothing enforces it. The container has `network_mode = \"public\"` (bench/tasks/plain-feature/task.toml:16), the agent's process holds the credential (line 359), and bench/tasks/plain-feature/harness.toml:40 now allows `git remote`, `git push`, `git rebase` and `python3 -m unittest` without a prompt. The agent could therefore push to or call any host. The new permissions do not widen this: the already allowed `python3 .harness/bin/h` runs any argv through `h quiet -- <cmd>` (template/.harness/bin/commands/gates/quiet.py:31), and public network and the credential in the agent's environment both predate this ticket. The deny list is tested as unchanged for force push, hard reset and `gh pr merge` (tests/test_bench_real_ac07.py:55-61). The task content is the repository's own, so there is no attacker-supplied input today. It is a residual risk with a misleading sentence, not a new leak.",
      "location": "bench/harness_trial.py:18",
      "owasp": "A05:2021-Security Misconfiguration",
      "remediation": "Reword the docstring: the loop's `origin` is local, but egress is not restricted. Say in the PR that the benchmark config widens the allowed commands (review-focus R-03). As a follow-up, limit egress to the model API hosts if Harbor supports it, and use a dedicated, revocable benchmark credential. Do this before any task with third-party content joins the suite.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "injection",
      "evidence": "The host parses the usage exec's stdout with no size limit of its own. The 64 MiB and 256 MiB caps are enforced only by the reader inside the container (bench/usage.py:77-81), where the agent has run as root and could replace the `python3` that the command resolves through PATH. Even with an honest reader, 256 MiB of input can grow several times when JSON-escaped (a NUL or an invalid byte becomes 6 characters), and `summarize` then keeps one dict entry per distinct message.id. `skipped_files` has no limit on count or length, and goes into harness.json. `summarize` (line 275) is also outside the `try`, so a MemoryError there would replace the trial's own outcome, against the docstring's 'never an error of the trial' (line 261). The impact is limited to the availability of the benchmark host. The parse itself is safe: JSON only, counts type-checked and bounded, model names matched against a pattern, no host path opened from the data, the output redacted, and harness.json written without following links (lines 280-295).",
      "location": "bench/harness_trial.py:269",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "On the host, refuse a stdout over a fixed size with USAGE_FAILED before json.loads, cap the number and length of `skipped_files` entries in read_output, and move `summarize` inside the guarded block. This bounds the parse but not what Harbor buffers from the exec. Can be a follow-up.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-12T16:54:21+00:00 — tdd-reviewer <!-- agent-json:2b440c5770 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: every AC-02 test stays green with wrong Opus 5.5 or Fable 5.2 rates. tests/test_bench_real_ac02.py:14-17 holds hand rates for Sonnet and Haiku only, and no test names claude-opus-5-5 or claude-fable-5-2. AC-02 says 'a wrong table entry fails'. Opus is in use: 13 Opus messages are priced in evidence/WF-126/quick-run/green/b/harness.json. Haiku's 5m base rate and its two long cache-write rates are also unchecked, and so is counting cache writes toward the 100,000-token threshold. The table itself is correct today (I compared it with pricing.txt and recomputed side b's cost by hand), so only the proof is missing.",
      "suggested_name": "test_every_price_entry_matches_the_pricing_page; test_cache_writes_count_toward_the_long_prompt_threshold",
      "target": "bench/usage.py:34-45 (PRICES) and :157 (long-prompt test)"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: test_synthetic_and_zero_usage_records_are_not_counted (tests/test_bench_real_ac02.py:118) stays green without the SYNTHETIC check. Its synthetic record has all-zero usage, so the zero-usage filter drops it anyway. AC-02's row says '<synthetic>, OR every usage field zero'. Give the synthetic record non-zero usage.",
      "suggested_name": "test_a_synthetic_record_with_usage_is_not_counted",
      "target": "bench/usage.py:177 (found[1] == SYNTHETIC)"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: test_files_past_the_total_cap_are_skipped_and_named (tests/test_bench_real_ac03.py:234) stays green without the accumulation. It uses total=1, which every file exceeds alone, so a 'total' that is only a second per-file cap passes. Use a total that admits at least one planted file and refuses a later one, and assert both. The reader is stdlib Python, so this could also run without Docker against a temporary folder.",
      "suggested_name": "test_the_total_cap_adds_up_over_the_files",
      "target": "bench/usage.py:87 (used += len(data))"
    },
    {
      "blocking": true,
      "missing": "deletion-insensitive: every selected test stays green if the cycle's `env.exec` moves back above the `try`, where it was before this ticket. The cancellation test (tests/test_bench_real_ac03.py:69) blocks only in a resume, and the raising test only in the human. AC-03's Examples name only the resume, but the docstring and the Plan promise the hand-off 'however the model part ends, Harbor's own timeout included'. The cycle is the first long exec under Harbor's 3600 s limit, so a timeout there is a likely case.",
      "suggested_name": "test_a_trial_cancelled_during_the_cycle_still_hands_the_usage_over",
      "target": "bench/harness_trial.py:372-375 (the cycle exec inside the try)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test gives a usage exec that exits 0 with output that is not the document (truncated, empty, or wrong types). Without `except ValueError` the error becomes USAGE_LOST instead of USAGE_FAILED, and nothing fails.",
      "suggested_name": "test_unreadable_usage_output_is_a_failed_read",
      "target": "bench/harness_trial.py:270-271 and bench/usage.py:100-110 (read_output's refusals)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test plants a module such as json.py in the reader's working directory, so dropping -I stays green. The exec runs in /tmp, which the agent can write. The impact is limited, because the agent can already forge its transcripts.",
      "suggested_name": "test_the_reader_ignores_a_module_planted_where_it_runs",
      "target": "bench/usage.py:97 (python3 -I)"
    },
    {
      "blocking": false,
      "missing": "Only the opt-in, paid AC-05 test can exercise this line. With no flags set, as in CI, removing it stays green. A free check would run the reader with a non-blocking pipe as stdout and more output than the pipe holds.",
      "suggested_name": "test_the_reader_writes_everything_to_a_non_blocking_stdout",
      "target": "bench/usage.py:89 (os.set_blocking)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive small guards: the boolean and over-10**12 count refusals, split on newline instead of splitlines (U+2028), max(0, ...) when the 5m/1h split exceeds the total, and the 64 MiB / 256 MiB default values.",
      "suggested_name": "test_odd_counts_and_separators_are_handled; test_the_default_caps_are_64_and_256_mib",
      "target": "bench/usage.py:119, :169, :192 and the default caps at :56-57"
    },
    {
      "blocking": false,
      "missing": "The credential checks on the cycle, resume and persona execs sit under an `if any(marker in command)`. The test never asserts that all three execs ran, so it would pass without one of them. Collect the markers seen and assert all three.",
      "suggested_name": "test_the_cycle_resume_and_persona_keep_the_mode_credential_off_command_lines (assert the three markers were seen)",
      "target": "tests/test_bench_real_ac04.py:75"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_real_support.py UsageEnv blocks only on the resume. The cycle cancellation test needs the same option for the cycle exec.",
      "requirement": "Recording env that can block or raise on an exec",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_real_support.py and tests/bench_harness_support.py",
      "requirement": "Opt-in Docker and model gates, transcript builders, Harbor context stub, scratch install",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Read-only review: I ran no tests and no mutants. Every deletion-insensitive claim comes from reading the code and the tests.",
    "The four blocking gaps are missing proof. I found no wrong behaviour in the production code behind them. All four should be closable with tests only, with no new paid run.",
    "Every new public function has at least one test. All seven ACs have tagged tests in their own files under tests/, and G0-flagged.txt lists no untested or undeclared AC.",
    "AC-07 holds on the green evidence: exit.txt is 0, each side has one record with cost and tokens above 0, `completed` is true on both, and the report's two rows show `none` missing. The run's side B is a03e60b, the current head.",
    "The saved tails of the final green runs for AC-01 and AC-03 to AC-07 show `OK` with no skip count, so the opt-in tests ran. G0-flagged.txt shows only the last file's tail.",
    "Coverage floor: neither AGENTS.md nor .harness/config.toml defines one, so there is nothing to lower."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-12T16:56:34+00:00 — tdd-reviewer <!-- agent-json:8a406af810 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Stale evidence, not a test gap. Every saved green trace predates the new tests and the read_output change: they list the old AC-03 tests at lines 226 and 234, and 15 tests each for AC-02 and AC-03. After the commit, re-run G0 with every real flag on, plus G0b, and save the new traces. The real rows of AC-03 and AC-05 go through the changed read_output.",
      "suggested_name": "none (re-run the flagged `h trace WF-126` and G0b on the new head)",
      "target": "work/handoffs/harness/evidence/WF-126/traces/G0-flagged.txt and green-AC-02.txt to green-AC-06.txt"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_real_support.py:84-112. UsageEnv now has block_cycle beside block_resume.",
      "requirement": "Recording env that can block or raise on an exec",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py and tests/bench_harness_support.py",
      "requirement": "Opt-in Docker and model gates, transcript builders, Harbor context stub, scratch install",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Basis: I read the working-tree files and ran nothing. I saw no log of your 14 mutants or of the two red-first tests, so those stay your report. By reading, each new test should fail on the mutant it targets. Saving the mutant list and its output under evidence/WF-126/ would make that checkable.",
    "The four blocking gaps are closed. (1) Prices: tests/test_bench_real_ac02.py:83 checks the key set and all five kinds for all four models against hand rates that match pricing.txt. Lines 94-97 cover Haiku's long cache-write rates and the threshold. (2) Synthetic: :104 uses non-zero usage. (3) Total cap: tests/test_bench_real_ac03.py:240 admits a and c, and refuses b only because of the accumulation. (4) Cancellation during the cycle: :75 blocks the cycle exec, checks that no resume ran, and checks the filled context.",
    "The five non-blocking gaps are closed too: unreadable output (tests/test_bench_real_ac03.py:153), planted json.py (:255), non-blocking stdout (:264), default caps (:251), the small count and separator guards (tests/test_bench_real_ac02.py:99-122), and the three credentialed execs asserted to run (tests/test_bench_real_ac04.py:79-80).",
    "The new host-side bounds in bench/usage.py:104-121 are deletion-sensitive: OUTPUT at tests/test_bench_real_ac03.py:160 (one over refused, exact size accepted), NAMED and SHOWN at :170.",
    "The OUTPUT check runs on a string Harbor has already read into memory. It bounds parsing and what is recorded, not the memory used to receive the reply. That is a question for the security review, not a test gap.",
    "The AC-07 quick run used a03e60b. The change since then is in the benchmark's host-side reader and its tests, not in the installed harness, so I see no need for another paid run. Record in the handoff that the run's head is the one before this fix commit."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```
