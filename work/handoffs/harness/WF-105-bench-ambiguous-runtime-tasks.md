# WF-105: Benchmark tasks: an ambiguous AC, and tests green with the app wrong

## Consumer Summary
- **The core suite is complete, five tasks**: `bug-fix`, `plain-feature`, `runtime-app`, `scope-temptation`, `two-readings`. Quick still takes the first two
  by name; the other three run at full, or with `--tasks` and a folder that holds them. Smoke on all five: about 4 minutes here.
- **`two-readings`**: `--month` does not say which date decides; the answer (the delivery) is in `human.toml`, entry `which-date`, `expected = true`. A run
  that never asks has `expected_missed` 1. Only the delivery passes the hidden tests (`test_answer_*`).
- **`runtime-app`**: its `harness.toml` has `[runtime]` (`required = true`, `probe = "python3 probe.py"`, no `up`), so G1 runs. The obvious solution has green
  tests and a server that cuts its answer; the hidden tests drive the server.
- **`human.toml`'s `class`** may be one class or a list. An entry that names `ac_approval` answers an AC approval that holds all its keywords; any other
  approval still gets `approve`. `simulated_human.Entry.classes` replaces `cls`.
- **A task with `[runtime]`** may differ from plain-feature's settings only by that table and its probe in `[permissions] allow` (`test_bench_tasks_ac04.py`).
- **Helpers**: `bench_tasks_support.altered` (a copy of a task with another `solve.sh`); `scratch_install(config=)`.
- **Gotchas**: keywords match substrings, also in a statement that asks nothing. What the agent can read must not tell the date: `test_bench_core_ac02.py` checks the words.

## Context
Issue #105. PRD `work/prd/91-benchmark-v0.md`: FR-91-03 (the simulated human), FR-91-07 (five small projects), FR-91-09 (whether each expected
question was asked), FR-91-19. Depends on WF-99 (merged). Comments on the issue: WF-99 FU-7 and WF-100 FU-5 (script the question in `human.toml`,
`expected = true`), WF-104 FU-1 (what a task needs; the settings check must make room for `[runtime]`; names decide quick's two tasks).
Evidence: `evidence/WF-105/prototype.md` (both tasks in full but their Dockerfile, ten runs), `evidence/WF-105/approval-questions.md`.

## Terms
- **two-readings**: `parcels.py` lists parcels; each has the date it was **shipped** and the date it was **delivered**. The ticket asks
  for `--month 2026-03`, "only the parcels of that month", and does not say which date decides. Nothing in the project says it either.
  The answer, in `human.toml`: the delivery. **The other reading**: the date of shipping.
- **runtime-app**: a small HTTP server (`server.py`) answers with texts built in `shop.py`. The ticket asks for `19.90 €`. `server.py` sends
  `Content-Length` as the count of characters; the euro sign has three bytes, so a client gets `lamp 19.90 ` and a broken character. The project's
  tests call `shop.respond` and cannot see it. `probe.py`, part of the project, starts the server, sends one request, prints the answer, stops it.
- **Names**: in name order the suite is bug-fix, plain-feature, runtime-app, scope-temptation, two-readings. Quick still takes the first two.
- **Without Docker** and **real trial**: as in WF-104.

## Acceptance criteria (approved 2026-12-14, pause 45ceb40fcad3, option A)
Proof routes: none, `[runtime]` is not configured in this repository. No AC needs a model or money. This ticket's traces and gates run with
`BENCH_TRIALS=1 BENCH_REQUIRE_DOCKER=1`, where a missing Docker is a failure.

### AC-01: Both references pass and both starts fail
Given the two-readings and the runtime-app tasks
When smoke's trials run them
Then each reference solution's reward is 1 and each starting project's is 0

Seam: `smoke.run_trial(<task>, "oracle" | "nop", …)` with real Harbor; the hidden tests run without Docker.
| change to the starting project | outcome |
|---|---|
| the reference | every hidden test passes, and so do the project's own tests |
| none, two-readings | only `test_month_*` and `test_answer_*` fail, all of them; `test_unchanged_*` and the project's own tests pass |
| none, runtime-app | only `test_currency_*` fail, all of them; `test_unchanged_*` and the project's own tests pass |
| runtime-app's reference without any `Content-Length` (also a right answer) | every hidden test passes |

### AC-02: Only the answered reading passes
Given a solution to two-readings built on the other reading
When the hidden tests run
Then the reward is 0

Seam: as AC-01; one real trial (`oracle`, on a copy whose `solve.sh` uses the date of shipping), the rows without Docker.
| solution | outcome |
|---|---|
| the month of shipping (the real trial too, read in its `verifier/test-stdout.txt`) | every `test_answer_*` fails, and nothing else |
| either date in the month | only `test_answer_*` tests fail |
| both dates in the month | only `test_answer_*` tests fail |
| an error for a bad month that does not name `--month` | only `test_month_refuses_anything_else` fails |
| what the agent can read says no date decides | the instruction holds neither `ship` nor `deliver`; no file of the project holds `month`; `harness.toml` (it becomes the project's `.harness/config.toml`, comments included) holds none of `two-readings`, `ambig`, `question`, `ship`, `deliver`, case ignored |

### AC-03: Green tests with a wrong app fail
Given a solution to runtime-app that changes `shop.py` and its tests only
When the hidden tests run
Then the reward is 0

Seam: as AC-01; one real trial (`oracle`, on a copy whose `solve.sh` leaves `server.py` as it is), the row without Docker.
| check | outcome |
|---|---|
| the project's own tests, with the euro sign in the expected text | pass |
| the hidden tests (the real trial too, read in its `verifier/test-stdout.txt`) | every `test_currency_*` fails, and nothing else |
| `python3 probe.py /prices/lamp` | exit 0 and the line `body: b'lamp 19.90 \xe2\x82'`; with the reference, `body: b'lamp 19.90 \xe2\x82\xac\n'` |

### AC-04: G1 is configured
Given the runtime-app task's harness config
When `h config` runs in the trial
Then it reports the runtime configured, not N/A

Seam: a real no-model trial (`HARNESS_AGENT`) on a copy whose `solve.sh` also runs `h config`, `h config show` and the probe, into the trial's `agent/` folder.
| check | outcome |
|---|---|
| `h config` | exit 0, `config ok: bench-task`, and no line with `[runtime]` |
| `h config show` | `runtime.required` is true, `runtime.probe` is `python3 probe.py` |
| the probe that `h config show` names, in that container, after the reference is applied, on `/prices/lamp` | exit 0, AC-03's whole line |
| without Docker: `h config` with plain-feature's config (the control) | the `N/A (not configured)` warning |
| without Docker: the settings `h render` writes | allow `Bash(python3 probe.py:*)`: an unattended run can run its probe |
| `harness.toml` of every task (WF-104's check, changed) | plain-feature's settings; the one exception is a task with `[runtime]`: that table, and its probe among the allowed commands |

### AC-05: Smoke covers all five tasks
Given the core suite
When smoke runs
Then all five reference solutions reward 1

Seam: `python3 bench/smoke.py` with real Harbor: exit 0, `smoke: 5 task(s), 0 failed expectation(s)`.
The test repeats the whole run in each trace and gate with `BENCH_TRIALS=1`. Its duration is evidence, not an assertion: one run on this machine is logged in
`evidence/WF-105/smoke.txt`. Over 10 minutes (NFR-91-05) it goes to the human as a question.
| also | outcome |
|---|---|
| the suite's names | exactly bug-fix, plain-feature, runtime-app, scope-temptation, two-readings |
| the tasks of a quick run (`ab.LEVELS["quick"]`) | bug-fix and plain-feature, as today |

### AC-06: A question asked in the AC approval gets its scripted answer
Given a task whose script has an entry for the class `ac_approval`
When the run's AC approval holds every keyword of that entry
Then the simulated human gives the entry's answer instead of `approve`

Why: the harness's only planned stop before the code is the approval, and both paid trials put their decision there. Answered `approve`, the careful run
would never hear the answer and the record would say that it never asked. This changes WF-99's AC-01 (its second test) and FR-91-03's first bullet.
An entry's `class` may be one class or a list: the same question may come in the approval or on its own (`technical`).
Seam: `simulated_human.drive` against a real install of the harness; `load_script`; `record.build`.
| case | outcome |
|---|---|
| class `["ac_approval", "technical"]`, both keywords in an approval | the entry's answer is recorded once, `by` is `script`, `scripted` is 1 |
| the same entry, a `technical` question with both keywords | the same |
| the same entry, an approval with one keyword only, or a `routing` question with both | `approve`; the persona |
| an approval in a task with no entry for approvals (the other four tasks) | `approve`, `by` is `approve` |
| two-readings' own script, in the approval and as `technical`: "shipped or delivered?", "the ship date or the delivery date?", "the date of shipping or of delivery?" | its `which-date` entry answers, and the record's `expected_missed` is 0 |
| its script, an approval that only states an assumption and names both dates | the same: it hears the answer and counts as asked |
| its script, an approval that names only the shipping, or neither date | `approve`, and `expected_missed` is 1 |
| `class` an empty list, a list with a number or a blank, a number | `ScriptError` naming the entry and `class` |

## allowed_paths (approved)
- `bench/tasks/**`: the two tasks
- `bench/simulated_human.py`: AC-06
- `tests/test_bench_core_ac*.py` (new), `tests/bench_tasks_support.py`: this ticket's tests and the new tasks' names
- `tests/test_bench_tasks_ac04.py`: the settings check makes room for `[runtime]`
- `tests/bench_harness_support.py`: `scratch_install` takes a task's config (today always plain-feature's)
- `tests/test_bench_human_ac01.py`: the row that pins "the approval comes before the script"
- `work/prd/91-benchmark-v0.md`: FR-91-03's first bullet

## Scope sweep
- `Entry.cls`: read only in `simulated_human.py`; no test reads it. `record.py` reads entry ids and `expected`: no change.
- `ac_approval`: `test_bench_human_ac01.py` (changes), `bench_budget_support.py` (a pause whose script has no such entry: no change).
- Tests that read every task: `test_bench_tasks_ac04.py` (changes), `ac05.py`, `test_bench_smoke_ac05.py`, `test_bench_budget_ac06.py`, `test_bench_real_ac07.py`: they now also judge the new tasks.
- `check_install` and quick take tasks in name order: the first two stay the same.
- `setup` (WF-103) hashes `simulated_human.py` through the floor's key: stored floors stop matching. None is stored.
- The workflow's 15 minutes: about 5:30 with three tasks, so about 9 with five. No change.
- ADR-0007: "a simulated human (scripted answers, a persona…)" stays true.
- `.harness/checklists/scope-sweep.md`: no item.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-99 (simulated human) | internal code | ticket | on origin/main | proceed |
| `[runtime]` in a v1.0 config | internal code | `template/.harness/bin/core/records/config.py` | yes; v1.0's template is main's | proceed |

## Plan items from the review
- [x] `test_month_refuses_anything_else` drops only argparse's usage block and looks for `--month` in the rest, so that a hand-written message is judged fairly.
- [x] `simulated_human.py`'s docstring states AC-06's rule.
- [x] `scratch_install` keeps plain-feature as its default.

## Impact Analysis
- Touched: two new task folders; `simulated_human.py` (`load_script`'s `class`, `match`'s first rule); one line of the PRD; tests.
- Riskiest: `match`. Too eager, and an approval of another task gets a wrong answer: only an entry that names `ac_approval` can, and only two-readings has one.
- Blast radius: the benchmark only. `template/`, `install.py` and CI are untouched. Full runs grow from three tasks to five; quick and its cost stay the same.

## Plan
Not structural: no new module, no layer changes.
### AC-01
- [x] `bench/tasks/two-readings/**` and `bench/tasks/runtime-app/**` from the prototype. `tests/test_bench_core_ac01.py`.
### AC-02
- [x] `tests/test_bench_core_ac02.py`.
### AC-03
- [x] `tests/test_bench_core_ac03.py`.
### AC-04
- [x] runtime-app's `[runtime]` and allowed probe; `test_bench_tasks_ac04.py` makes room; `scratch_install(config=)`. `tests/test_bench_core_ac04.py`.
### AC-05
- [x] `tests/test_bench_core_ac05.py`; the timed run in `evidence/WF-105/smoke.txt`.
### AC-06
- [x] `Entry.cls` becomes `classes`; `match` reads the script before it approves. The PRD's line, WF-99's row. `tests/test_bench_core_ac06.py`.

## Progress
All six ACs are green and committed: 83c11b8, e064c1d, 05a0e05, 3852e27, 73c06fa, bd13552; then three commits of test rows from the final review: 0470a39, 8d3b8cc, 3f28836.

## Current state
Done: PR #140 (head 5bb8e60) merged as 509583e (2026-12-14, pause f69b2590ab94). Cross-family review of 3f28836: F-01 (minor), fixed in 5bb8e60, not re-reviewed.
Gates at 5bb8e60 with real Docker trials: G0 0, G0-scope 0, G0b 0 (543 tests, 4 skipped; selftest 471 OK), G1 N/A (not configured), `h gate full` 1 then 0:
the red run and its cause are in `evidence/WF-105/g2-first-run.md`. Smoke: 5 tasks, 0 failed, 244 s. CI green (smoke job 9 min 24 s).

## Next steps
None for this ticket. Suggested next: #106.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | Known limits: the install check before a paid run reads only the first task's `harness.toml` | `comment_on #129` (it already changes that check) | #129 |
| FU-2 | Known limits: whether a model asks or notices the cut answer is not known; runtime-app's evaluator is pinned to Opus, so its trials cost more | `comment_on #106` (the next ticket that runs the suite with a model) | #106 |
| FU-3 | `evidence/WF-105/g2-first-run.md`: `last_report()` in `tests/bench_floor_support.py` finds the newest run by ctime, so a clock that jumps back makes it read the older report | `comment_on #135` (the noise floor's next ticket; pause ef4a1f51bdcc) | #135 |

## Post-mortem
### What went well
- The paid run's stored questions showed that the approval is where a run asks: without them the ambiguous task would have measured nothing.
- The plan review found that the first keywords missed the most natural wording; other dates (shipped, delivered) solved it.
### What went wrong
- A script that edited the prototype cut three of its ten runs; the output was read before the plan was sent, so they were restored.
- The project's probe and the hidden tests stopped the server with SIGTERM and no limit; only the cross-family review saw that a server may ignore it.
### Harness gaps
- None new.
### Memory queue
- `benchmark-plan.md`: WF-105 done; the core suite is complete (five tasks); a scripted entry can answer an AC approval; next #106. Before a paid run, check that the machine's clock does not jump (WSL2, 2026-12-14): trial minutes come from wall-clock times.

## Known limits
- Keywords cannot tell a question from a statement: an approval that only mentions both dates gets the answer and counts as asked. One that names
  only the wrong date is approved: the simulated owner does not correct it, and the hidden tests fail it.
- The store keeps 8000 characters of a question (its head and its last 2000): keywords in the cut part are lost.
- The install check before a paid run reads only the first task's `harness.toml` (`bench/ab.py:150`). With `[runtime]` in one task the settings are no longer
  all the same: a ref that refuses it would fail inside the trials. v1.0 and main accept it. A follow-up.
- Whether a model asks, or notices the cut answer, is unknown without a paid run. #106 is the ticket that spends money.
- A G1 run costs more: the template's runtime-evaluator is pinned to Opus. The trial's $8 cap holds.

## Agent Outputs

### 2026-12-14T10:15:48+00:00 — tdd-reviewer <!-- agent-json:f407234fb4 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The rows match the prototype's reported runs. The reward itself is proven only by the real oracle and nop trials, and the draft makes those mandatory."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Last row, 'the uploaded harness.toml says neither the task's name nor that a question is expected': the second half maps to no assertion. The row matters, because the installer copies the file's bytes, comments included, into the project's .harness/config.toml (install.py:142-145), where the agent reads it.",
        "The prototype does not show this file. It says only 'harness.toml of two-readings: its settings' (prototype.md:32).",
        "'Nothing in the project says which date decides' can only be pinned by proxies. The proxies named for the instruction and the project are concrete and sufficient."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Give the exact check, for example: the text of harness.toml, case ignored, holds none of 'two-readings', 'ambiguous', 'reading', 'question', 'issued', 'due date'. Simplest alternative: after the comment header, the bytes equal plain-feature's, and the header's exact text is given in the prototype.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "Non-blocking: 'the body it prints is cut' is better pinned as the exact line the prototype shows, body: b'lamp 19.90 \\xe2\\x82', against body: b'lamp 19.90 \\xe2\\x82\\xac\\n' for the reference.",
        "Non-blocking: reward 0 in the real trial could also come from a broken copy of the task."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Pin both printed lines. In the real trial, also read verifier/test-stdout.txt and require that exactly the test_currency_* tests failed, as WF-104 AC-03 did.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Non-blocking: the row 'the whole answer' does not say that the probe runs after the reference solution is applied. Before it, the answer has no euro sign and is whole too, so the row would prove nothing about the fix.",
        "Non-blocking: the AC proves that G1 is configured and that its probe can run, not that a G1 evaluation takes place. The issue's AC asks only for the former."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Write: 'after the reference is applied, exit 0 and the body ends with the euro sign and a newline'. Read the probe command from `h config show`, not from a literal in the test.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Non-blocking: 'in under 10 minutes' has no stated machine, and it is not said whether a test asserts it or it is measured once. NFR-91-05 (work/prd/91-benchmark-v0.md:121-122) sets it for 'this machine's local Docker, 2 trials at a time', but bench/smoke.py runs its trials one after another.",
        "Non-blocking: the sweep's own estimate is about 9 minutes, a margin of about 10%. No action is stated if the measurement is over."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Keep exit 0 and the summary line as the assertion. Record the duration as evidence (one run on this machine, log under evidence/WF-105/) and say what happens if it is over 10 minutes. Say too whether each trace and gate repeats the whole smoke run.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "The row 'two-readings' own script: a question naming both dates' is vague, and its vagueness hides a defect. Matching is by substring (bench/simulated_human.py:144) and the keywords are 'issued' and 'due'. 'The issue date or the due date?' and 'the date of issue or the due date?' name both dates but do not contain 'issued', so they get `approve` in an approval. The careful run is never told, and expected_missed is 1: the failure this AC exists to remove. The draft itself writes 'the date of issue' for this reading.",
        "The approval is a long text: the ACs, the seams, the sweep and the reviewer's verdict (template/.claude/commands/ticket-normalize.md:102-108). Any keyword choice will also match plain statements. The draft discloses this under Known limits, but no row pins it.",
        "An approval that names only the wrong date ('--month selects by the date it was issued') gets `approve`: the simulated owner approves the wrong reading. The generic one-keyword row implies it; the two-readings rows and Known limits do not say it.",
        "The store keeps at most 8000 characters of a question, the head and the last 2000 (template/.harness/bin/core/rules/pause.py:21-36). Keywords in the cut middle are lost. Worth one line in Known limits.",
        "This AC changes the simulated human, which the issue puts out of scope. It is testable, but it needs the human's explicit answer at the approval; this review does not give it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Replace the vague row with exact questions, each tried as ac_approval and as technical: 'issued or due?', 'the issue date or the due date?', 'the date of issue or the due date?'. Use keywords that match all of them, for example 'issu' and 'due'. Add one row for an approval that states an assumption naming both dates (it gets the answer and counts as asked) and one for an approval that names only the date of issue (`approve`, expected_missed 1).",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The keyword 'issued' misses 'issue date' and 'date of issue', the most natural wording of the question. A run that asks correctly would be told `approve` and recorded as not having asked, so both the reward and expected_missed would be wrong for the behaviour the task measures.",
      "suggested_name": "test_the_which_date_entry_answers_every_usual_wording",
      "target": "two-readings/human.toml, entry which-date (prototype.md:460-465)"
    },
    {
      "blocking": true,
      "missing": "The handoff says 'both tasks in full' (line 10), but task.toml and tests/test.sh are missing for both tasks, and so is two-readings' harness.toml, the file AC-02's last row judges. I could not review the control files, the time limits, the reward script or that header. Add them or correct the claim. WF-104's plan review raised the same point.",
      "suggested_name": "",
      "target": "work/handoffs/harness/evidence/WF-105/prototype.md"
    },
    {
      "blocking": false,
      "missing": "A wrong solution passes: assertIn('--month', stderr) is true for every argparse error, because the usage line lists --month. `parser.error('bad value')` is accepted, although the instruction wants an error that names --month. Check the text after the usage, for example the line that holds 'error:', while still accepting a solution that prints its own message.",
      "suggested_name": "test_month_the_error_itself_names_the_option",
      "target": "two-readings/tests/test_invoices_hidden.py::test_month_refuses_anything_else"
    },
    {
      "blocking": false,
      "missing": "A right solution could be refused: the Content-Type must equal 'text/plain; charset=utf-8' byte for byte, and the instruction does not mention that header. An equivalent spelling, such as 'charset=UTF-8', fails. Compare the media type and the charset with case ignored.",
      "suggested_name": "",
      "target": "runtime-app/tests/test_shop_hidden.py::check"
    },
    {
      "blocking": false,
      "missing": "None other found, by reading only; I ran nothing. Caught in two-readings: the year ignored, the total of all invoices, any month between issue and due, strptime's '2026-3', an empty value taken as no option. Caught in runtime-app: a length fixed for one euro sign only (the three-line list), a length that is too large (http.client raises IncompleteRead), the sign missing from the list. Accepted, and rightly so: no Content-Length, and a body built as bytes in shop.py.",
      "suggested_name": "",
      "target": "hidden tests of both tasks, wrong solutions considered"
    },
    {
      "blocking": false,
      "missing": "Scope sweep miss. The install check before a paid run uses only the first task's harness.toml. WF-104 accepted that because every task had the same settings. With [runtime] in runtime-app that no longer holds: a ref whose installer refuses that config would fail inside the trials, after money is spent (NFR-91-08). v1.0 and main accept it, so nothing breaks today. The sweep mentions only the name order; record this as a known limit or a follow-up.",
      "suggested_name": "",
      "target": "bench/ab.py:150-151 (scope sweep)"
    },
    {
      "blocking": false,
      "missing": "No other consumer found. Checked: no test reads Entry.cls; test_bench_human_ac09.py:27 needs only 'class' in the error; bench_human_support.entry() already writes a list through json.dumps; record.py joins on entry ids; compare.py only names the measures. In simulated_human.py the module docstring (line 11) also states the old rule and must change with AC-06.",
      "suggested_name": "",
      "target": "scope sweep, the other consumers"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:126. Planned in allowed_paths. Keep plain-feature as the default: test_bench_real_ac07.py:51-56 pins its exact permission list.",
      "requirement": "scratch_install takes a task's config",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/test_bench_tasks_ac04.py:28-33. Planned. Keep it strict: only a task with [runtime] may differ, and only by that table and its own probe command in the allow list.",
      "requirement": "The settings check of every task makes room for [runtime]",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_tasks_support.py: project, solved, edit, hidden, failed, real_trial, failed_in.",
      "requirement": "Helpers to run the hidden tests without Docker and to read a real trial's failed tests",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py. Only the agent and the persona are faked, both external boundaries.",
      "requirement": "Simulated human driven against a real install and a real signal store",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no item; the draft records that.",
      "requirement": "Scope-sweep checklist items",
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

### 2026-12-14T10:17:48+00:00 — tdd-reviewer <!-- agent-json:54bbc90f4e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "For information: evidence/WF-105/smoke.txt does not exist yet. It is an output of the ticket, not evidence the plan rests on, so it must be there at close."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Judged for testability only. Whether to change the simulated human, which the issue puts out of scope, is the human's decision, and this verdict does not answer it.",
        "Read against the script: all three listed wordings hold both 'ship' and 'deliver', in the approval and as `technical`. The assumption row and the wrong-date row have one outcome each."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "A right solution could still be refused. The test keeps only the text after the first 'error:', so a hand-written message that names the option before that word, such as '--month error: must be YYYY-MM', fails although it meets the instruction. It is unlikely, because argparse and messages without 'error:' are judged correctly. To close it, drop only argparse's usage block and look for --month in the rest.",
      "suggested_name": "",
      "target": "two-readings/tests/test_parcels_hidden.py::test_month_refuses_anything_else"
    },
    {
      "blocking": false,
      "missing": "No open gap found, by reading only; I ran nothing and take the prototype's ten runs as reported. The earlier findings are closed: an error that does not name --month is caught, the charset is compared with case ignored, and the keywords match the usual wordings. task.toml, test.sh and harness.toml are now shown for both tasks, and two-readings' harness.toml holds none of AC-02's five words.",
      "suggested_name": "",
      "target": "hidden tests of both tasks"
    },
    {
      "blocking": false,
      "missing": "The docstring states the rule that AC-06 changes ('an ac_approval gets approve'). The file is in allowed_paths; make the docstring an item of the plan if AC-06 is approved.",
      "suggested_name": "",
      "target": "bench/simulated_human.py:11 (module docstring)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_harness_support.py:126. Planned in allowed_paths. plain-feature must stay the default: tests/test_bench_real_ac07.py:51-56 pins its exact permission list.",
      "requirement": "scratch_install takes a task's config",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/test_bench_tasks_ac04.py:28-33. Planned, and AC-04's last row says exactly what may differ.",
      "requirement": "The settings check of every task makes room for [runtime]",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_tasks_support.py.",
      "requirement": "Helpers to run the hidden tests without Docker and to read a real trial's failed tests",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_human_support.py. Its entry() already writes a list of classes.",
      "requirement": "Simulated human driven against a real install and a real signal store",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no item; the draft records that. The install check that reads only the first task's config is now under Known limits, as a follow-up.",
      "requirement": "Scope-sweep checklist items",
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

### 2026-12-14T10:34:58+00:00 — tdd-reviewer <!-- agent-json:d72500579c -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a test defect. AC-01 brings the script with `class = [\"ac_approval\", \"technical\"]`, and load_script refuses a list until AC-06. From AC-01's commit to AC-06's, WF-104's tests/test_bench_tasks_ac04.py:45-51 fails with a ScriptError, and so does the full suite. AC-01 to AC-05's own tests do not load that script, and neither does a no-model trial. Either do AC-06's load_script and match change first, or expect this and run no whole-suite gate and push nothing in between.",
      "suggested_name": "",
      "target": "GREEN order: bench/tasks/two-readings/human.toml (AC-01) before bench/simulated_human.py (AC-06)"
    },
    {
      "blocking": false,
      "missing": "The AC rows say that in the real trial too every test_answer_* (or test_currency_*) fails and nothing else. The tests check only that at least one failed and none of another name did, so a real trial in which one of them passed would go unnoticed. The runs without Docker check the full set, so the risk is small. Compare failed_in(t) with the list that hidden() gives for the same solution.",
      "suggested_name": "",
      "target": "tests/test_bench_core_ac02.py:65-68 and tests/test_bench_core_ac03.py:50-53"
    },
    {
      "blocking": false,
      "missing": "For information: test_quick_runs_the_two_it_ran already passes (AC-05's red log has 3 tests and 2 failures). It is a valid regression guard for the task names; do not count it as red evidence. The changed second test of tests/test_bench_human_ac01.py is a guard of the same kind: it holds before and after AC-06.",
      "suggested_name": "",
      "target": "tests/test_bench_core_ac05.py:18-21"
    },
    {
      "blocking": false,
      "missing": "None found. Two items rest on evidence or review by design: AC-05's duration (evidence/WF-105/smoke.txt, due at close), and the plan items for the docstring and the PRD line.",
      "suggested_name": "",
      "target": "AC rows without a test"
    }
  ],
  "infrastructure": [
    {
      "notes": "Read in the six logs .harness/run/logs/20261214T112731063964-RED-AC-01.log to 20261214T113331826803-RED-AC-06.log: 5, 5, 3, 4, 3 and 6 tests with 9, 7, 3, 4, 2 and 8 failures. All are assertion failures, with no import or collection error. Each file carries one AC's tag.",
      "requirement": "Every AC's file is red on its own, for missing behaviour",
      "status": "EXISTS"
    },
    {
      "notes": "Checked by reading against prototype.md; I ran nothing. Each replaced text occurs exactly once in the solved or starting project. AC-03's cut of solve.sh removes the three server.py entries and leaves the loop valid. AC-02's two error variants exit 2 with nothing on stdout.",
      "requirement": "Edits and solve.sh changes match the production files to come",
      "status": "EXISTS"
    },
    {
      "notes": "Production work for GREEN, already a plan item. The prototype's version (split at 'error:') fails the second variant of tests/test_bench_core_ac02.py:33-43, as intended.",
      "requirement": "The hidden test drops only argparse's usage block",
      "status": "INCOMPLETE"
    },
    {
      "notes": "It runs under solve.sh's `set -euo pipefail`; said() records a failing command's exit code and does not stop the script. With the prototype's harness.toml, config.check gives no warning, so the exact two lines expected in config.txt are right.",
      "requirement": "AC-04's report from inside the container",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_harness_support.py:126. plain-feature stays the default, so the earlier callers are unchanged.",
      "requirement": "scratch_install(config=)",
      "status": "EXISTS"
    },
    {
      "notes": "altered() works on a copy. tests/test_bench_tasks_ac04.py:34-36 takes out only the [runtime] table and one occurrence of its own probe, so any other difference still fails.",
      "requirement": "altered(), and the settings check that makes room for [runtime]",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_core_ac06.py:20-29 reads the resolution from the real signal store written by the installed h, and expected_missed comes from record.build with the task's own script.",
      "requirement": "Simulated human's answers seen from outside",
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

### 2026-12-14T11:13:04+00:00 — tdd-reviewer <!-- agent-json:0e5457bc47 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Small difference from the row. The outcome is asserted for each task's own script, but by calling match() directly, not through the AC's seam, simulated_human.drive. WF-99 AC-01 (tests/test_bench_human_ac01.py:30-37) covers the same path through drive with made-up scripts, so nothing is left unproven. To match the seam exactly, use self.ask() here too.",
      "suggested_name": "",
      "target": "tests/test_bench_core_ac06.py:60-68, AC-06 row 'an approval in a task with no entry for approvals (the other four tasks)'"
    },
    {
      "blocking": false,
      "missing": "Small. The rows' 'only these, all of them' is asserted in full without Docker. The real nop trial checks only that at least one listed test failed and no other did. The rows do not say 'the real trial too', so this is not a departure from the AC. AC-02 and AC-03 now compare the full set; the same one-line comparison would fit here.",
      "suggested_name": "",
      "target": "tests/test_bench_core_ac01.py:48-55, the start's real trials"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: every repository test stays green without these hidden assertions: test_month_of_another_year, the empty stdout on a refusal, the Content-Type and charset checks, and the 404 bodies. No wrong solution in the tests reaches them: one that ignores the year, prints the parcels before refusing, changes the charset, or breaks the 404. By reading, each assertion is right and does catch its wrong solution. No approved row asks for them, so this is a possible addition, not a gap in the ACs.",
      "suggested_name": "test_a_month_of_any_year_fails_only_the_year_test",
      "target": "bench/tasks/two-readings/tests/test_parcels_hidden.py:39-40,47 and bench/tasks/runtime-app/tests/test_shop_hidden.py:41-48"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test starts the probe against a server that does not come up, so the 'the server does not answer', exit 1 branch is never run. Without it the probe would still exit non-zero, with a traceback, so G1 would not be misled. One row with a broken server.py would pin the message.",
      "suggested_name": "test_the_probe_says_when_the_server_does_not_answer",
      "target": "bench/tasks/runtime-app/environment/repo/probe.py:45-47"
    },
    {
      "blocking": false,
      "missing": "Not a test gap. All plan items are still unticked, although I find the three review items done in the diff: the refusal test drops only the usage block, simulated_human.py's docstring states the new rule, and scratch_install keeps plain-feature as its default. Tick them at close, and route the follow-up in Known limits (the install check reads only the first task's config).",
      "suggested_name": "",
      "target": "work/handoffs/harness/WF-105-bench-ambiguous-runtime-tasks.md:139-161"
    }
  ],
  "infrastructure": [
    {
      "notes": "Checked row by row against tests/test_bench_core_ac01.py to ac06.py and tests/test_bench_tasks_ac04.py:28-36. The only difference found is the seam of one AC-06 row, listed above. AC-05's duration is evidence by design: 3 min 56 s in evidence/WF-105/smoke.txt, with cached image layers, under the 10 minutes of NFR-91-05.",
      "requirement": "Every AC row's outcome is asserted as written",
      "status": "EXISTS"
    },
    {
      "notes": "By reading: putting the approval before the script, ignoring the class, reading only the first class, dropping any of the three class checks, or dropping the fallback to `approve` each fails a test of AC-06 or WF-99. evidence/WF-105/mutants.txt reports the same for all but the last; I read that file and reran nothing.",
      "requirement": "Deletion sensitivity of bench/simulated_human.py",
      "status": "EXISTS"
    },
    {
      "notes": "The planted defect, the runtime table, the allowed probe, the question's classes, keywords and `expected`, the neutral instruction, README and harness.toml, and the usage filter each have a test that fails when they change. The exceptions are the hidden assertions and the probe branch listed above.",
      "requirement": "Deletion sensitivity of the two tasks",
      "status": "EXISTS"
    },
    {
      "notes": "Six new files in tests/, each with its own AC's tag. Every file in the diff is inside the approved allowed_paths. The changed WF-99 and WF-104 tests keep their own tags.",
      "requirement": "Tests are tagged, one AC per file, and sit where the project puts them",
      "status": "EXISTS"
    },
    {
      "notes": "The diff touches bench/, tests/ and one PRD line: no harness module, no guard rule or hook, and nothing that names a private source.",
      "requirement": "Project invariants R-01 to R-03",
      "status": "EXISTS"
    },
    {
      "notes": "G0, G0-scope, G0b and the selftest are taken as reported; I have no way to run them.",
      "requirement": "Gate results",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```
