# WF-155: Benchmark: keep each trial's transcript, and treat a trial that stops early as its own outcome

## Consumer Summary
What the ticket produced (bench only; nothing in `template/`):
- `bench/harness_trial.py::run` writes `<logs_dir>/transcript.jsonl` for a model trial whose transcripts were read: the reader's texts in order, joined by newlines, `scrub.redact`ed with the trial's secrets, through `_write` (a link planted at the name is replaced). Not written when the read failed, read no text, or a setup `StepError` ended the trial. A failed write (a folder at the name) is caught: the record's usage, error and context totals stay.
- `bench/record.py`: `early_stop(trial_dir)` and the record key `"early_stop"` (bool). True only for the exact WF-107 shape: `human.reason == "stopped without a question"`, `human.rounds` the int 0, `human.completed` the bool false, no `capped`, `error` null, no result `exception_info`. For it `pass`, `completed`, `expected_missed` are None with `missing[name] == "stopped early"`; `tests_passed`, cost, tokens, minutes and the signal measures keep their values (so `bench/known_bad.py` is unchanged).
- `bench/compare.py`: `Comparison.early_stops` (`{"a": n, "b": m}`, from the records' `early_stop is True`); `render` adds `Stopped early: A n, B m` after the measure rows only when n or m is nonzero. A side left with fewer than 2 counted values of a measure is inconclusive.
- `bench/ab.py`: `WORDS` gained `early` and `stop` (the published-words check refused the new line and key otherwise).
Invariants: an early stop is never `pass` false; a record without the key or with a non-bool value is not early; the noise floor's own early stops are not counted (follow-up).
Gotchas: stored v1.0 noise floors no longer match (the floor key hashes `bench/`); the transcript stays under `bench/results/` (git-ignored) and is never committed; whether `TRANSCRIPTS` is the folder Claude Code really writes to is unproven until one real trial.

## Context
The WF-107 baseline run (`20261216T112218Z-81c0fc0-52731a5`) was not validated: about half the trials stopped
in 15 to 25 s with the feature not built, and no trial keeps a transcript to say why. This ticket keeps the
transcript and names an early stop as its own outcome in the record and the report.

## Impact Analysis
- Touches: `bench/harness_trial.py` (writes the transcript), `bench/record.py` (`early_stop`, outcome measures
  missing), `bench/compare.py` (`Comparison.early_stops`, `render`), `bench/ab.py` (report text),
  tests `tests/test_bench_early_stop_ac*.py` and, if a shared helper is needed, `tests/bench_ab_support.py`.
- Riskiest: the transcript can hold anything the agent printed, so it must be redacted with the trial's
  secrets before it is written and stay under the whole-run scrub; an edit to `bench/` changes the
  noise floor's key (stored v1.0 floors are no longer reusable, which the ticket already accepts).
- Blast radius: the benchmark only (`bench/`); nothing in `template/`, so nothing installed in a project.
- Scope sweep (`.harness/checklists/scope-sweep.md` has no entries): no S-NN ids to run. By hand:
  `Row`/`Comparison` consumers are `bench/ab.py`, `bench/floor.py`, `bench/known_bad.py` and
  `tests/test_bench_compare_ac05.py`, `_ac06.py`, `tests/bench_ab_support.py`: `Comparison` only gains a defaulted
  field and `render` adds a line only when a trial stopped early, so none needs a change. No test names
  `early_stop`, `transcript` or `MIN_TRIALS` today (grep: no hit).
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | WF-100 (`record.py`, `scrub.py`) | internal code | ticket | yes, `origin/main` | proceed |
  | WF-101 (`ab.py`, `compare.py`, `harness_trial.py`) | internal code | ticket | yes, `origin/main` | proceed |

## Draft acceptance criteria (for approval)
G1: N/A (`[runtime]` is not configured), so no proof routes are recorded; every AC is proven by its tests (G0).

### AC-01: A trial keeps the agent's transcript
Seam: `harness_trial.run(...)` with a scripted fake env (extend `RecordingEnv` inside `tests/test_bench_early_stop_ac01.py`), then `scrub.scrub(logs_dir, secrets)`.
Given a model trial whose transcripts were read (`usage_command` exec succeeded)
When the trial ends
Then `<logs_dir>/transcript.jsonl` holds the reader's texts in reader order, each whole, joined by a newline, skipped files left out (they stay listed in `harness.json` `usage.skipped_files`), after `scrub.redact` with the run's secrets
 And it is written through `_write` (a link planted at that name is replaced, never followed)
 And `scrub.scrub` of the folder alone (the second layer, `ab.main`'s `finally`) leaves no credential in a planted unredacted `transcript.jsonl`
 And a trial whose transcripts cannot be read has no such file, `usage.error` is `USAGE_FAILED`, `USAGE_TIMED_OUT` or `USAGE_LOST`, and (with `cycle_exit` 3 and "PREFLIGHT OK" in the cycle output, the WF-107 shape) harness.json's `error` is null
 And a read that succeeds with no texts writes no file
 And the unreadable and no-text rows run on a `logs_dir` with no `transcript.jsonl` beforehand
 And a setup `StepError` before the model part writes no transcript (no session exists)
Examples (the trial runs with `auth="api-key"` and an environ holding the credential, so `hidden` is filled; the ending; the file must exist after each, read from disk):
| ending | credential forms in the transcript text (each must be gone from the bytes) |
|---|---|
| finished | raw · JSON-escaped · `sk-ant-` format not in the environment (e.g. `sk-ant-` + 24 letters) |
| capped by cost | same |
| capped by time (`CYCLE_TIMED_OUT`) | same |
| cancelled (`CancelledError` re-raised) | same |
| the cycle exec raises | same |
The planted-file row is a regression pin: it is green at RED by design (`scrub.scrub` already redacts every regular file); the other rows keep AC-01 red.
Note on the ticket's "privacy scan covers it like the logs": the transcript stays under `bench/results/` (git-ignored, local only),
so the control is the redaction plus the whole-run `scrub`; `bench/scan.py` runs only on data that leaves the machine, which this file never does.
Check by a real trial only (recorded in the handoff at diagnosis): that `TRANSCRIPTS` is the folder Claude Code really writes to.

### AC-02: A trial that stopped early is its own outcome
Seam: `record.build(trial_dir, task_dir=, repeat=, harbor_version=, machine=)`.
Given a trial whose harness.json has `human.reason` equal to the literal "stopped without a question", `human.rounds` the integer 0
 (not a bool, float or string), `human.completed` the bool false, no `capped`, and `error` null, and whose result.json has no `exception_info`
When the record is built
Then the record has `"early_stop": true`, and `pass`, `completed` and `expected_missed` are None with `missing[name] == "stopped early"`
 (`pass` is never False for it)
 And `tests_passed` (the verifier did run), cost, tokens, minutes, `scripted`, `persona` and the signal measures keep what they read; so `bench/known_bad.py` (which reads `tests_passed`) needs no change
 And every other trial has `"early_stop": false` and today's measures
Examples (each gives `early_stop` false):
| harness.json |
|---|
| reason "stopped without a question", rounds 1 |
| rounds `false` · `0.0` · `"0"` |
| reason "stopped without a question: x" (trailing text) |
| reason "persona error: x", rounds 0 |
| `capped` {by: cost} |
| `human.completed` true |
| `error` "the provider failed" |
| no `human` key (no-model trial) · no harness.json |
| the exact early-stop harness.json, with result.json `exception_info` {exception_type: "AgentTimeoutError"} |

### AC-03: The report counts early stops per side
Seam: `compare.compare(a, b, floor)` then `compare.render(comparison)`; the report through `ab.main`.
Given records whose `early_stop` is true on some trials (from `record.build`)
When the comparison is rendered, and when `ab.main` writes the report
Then (the test builds its records with `record.build`, so AC-03 is ordered after AC-02) `Comparison.early_stops` is derived inside `compare.compare` from the records' `early_stop` field: `{"a": n, "b": m}`
 And the render's lines after the last measure row are exactly `''`, `Stopped early: A n, B m`, `''`, then the per-task header; with 0 and 0 there is no such line and the render is identical to today's
 And a record without the key, or with a non-bool value, counts as not early
 And a side whose early stops leave fewer than 2 counted values of a measure has the verdict inconclusive (`Row.enough` false, the early stops counted in `Row.missing`)
 And the count covers the run's A and B records only; the noise floor's own early stops stay in the floor's records and are a follow-up
Example: A has t1 x3 with 2 early stops: `pass` has 1 counted value on A, so inconclusive, `enough` false, missing 2.

## Evidence
- `evidence/WF-155/wf107-baseline-report.md`: the WF-107 run's report (noise floor 1.00 for pass; the run folder is git-ignored).
- `evidence/WF-155/wf107-trial-outcomes.md`: each trial's harness.json outcome. Correction to the ticket text: 5 of 12 trials ended with no round (3 of the run's 6: 01, 04, 06; 2 of the floor's 6: 02, 06); floor-03 stopped without a question after 2 rounds. All cycle_exit 3.

## Open decision (human, from the ticket's notes)
Whether an early stop is a harness *result* (this draft: counted separately, left out of the outcome measures) or an
infrastructure *error* (FR-91-16: retried once, left out). The cause is not known: no transcript exists yet. This
draft follows the first; if the transcripts of a later run show an infrastructure fault, AC-02 comes back for
approval before it is changed.

## Progress
- [x] Spec approved (human, `ac_approval` pause 7d6eb482d4a3, option A); guard armed.
- [x] AC-01 (c36d57f) · [x] AC-02 (b93a760) · [x] AC-03 (c99091b); RED review READY (second pass).
- [x] G0 `h trace` exit 0 · G0-scope exit 0 · G0b RED outside the ticket (human pause cbe70b4d69ad, option A: accepted; evidence/WF-155/g0b-red-cause.md) · G1: N/A (not configured)
- [x] Stopped at G2 on macOS (pauses 06b3885ea9dc, a0c21c23f319, option A); the macOS test failures were fixed by WF-156, WF-157 and WF-158, merged in one PR (#155, human merge).
- [x] Rebased on `origin/main` (`9d81874`) without conflicts. G0b on the rebase: RED, one failure outside the ACs: `test_bench_commit_ac07 ... every_fixed_word_is_refused_as_a_username` (`early`, `stop` missing from `bench/ab.py::WORDS`). Fixed in `51cd866` (AC-03 commit; `WORDS` is in `allowed_paths`).
- [x] G0, G0-scope, G0b GREEN after it (720 tests OK, skipped 34; selftest 471 OK). G1 N/A. G2: tdd-reviewer final READY and security-reviewer PASS (filed 2026-12-16 on the earlier head; `verdict require` exit 0 on this head), `h gate full` GREEN (exit 0).

## Current state
- Blockers: none. PR #156 open; cross-family review done (F-01 rejected with evidence); CI green; READY FOR THE HUMAN'S MERGE (merge pause 8e144dadb9e3). The first review run was blocked by the org-managed Codex approval policy; the re-run used a Codex home with a read-only command allowlist (evidence/WF-155/codex-approval-cause.md). `h ticket sync` exit 2: GitHub has no issue #155 (an ASSUMPTION; PR #155 now exists, so the local ID clashes with it: rename when issues are opened).
- Decisions: an early stop is a *result*, shown separately (option A); AC-02 returns to the human if a transcript shows an infrastructure fault. `tests_passed` is kept for an early stop, so `bench/known_bad.py` is untouched. The `WORDS` fix was committed under AC-03 (the report line) rather than a new AC.

## Plan (by AC; every file is inside allowed_paths)
1. AC-01. Test `tests/test_bench_early_stop_ac01.py` (own scripted env; one row per ending x credential form; layer-bypass pin; planted link; unreadable and no-text rows; setup StepError). Code `bench/harness_trial.py::run`, `finally` block: after `_read_transcripts`, when `texts` is non-empty write `transcript.jsonl` through `_write` of `scrub.redact("\n".join(texts).encode(), hidden-secrets)`; add the file name as a constant and to the module docstring.
2. AC-02. Test `tests/test_bench_early_stop_ac02.py` (`record_support.trial` with `harness=`; Examples rows). Code `bench/record.py`: `EARLY_STOP` reason constant (the literal of `simulated_human`), `early_stop(trial_dir)` (exact-type checks like `capped()`; also no `exception_info`, no `capped`, no `error`), `build` sets pass/completed/expected_missed to None with reason "stopped early" and adds the `"early_stop"` key; module docstring lists the new key.
3. AC-03. Test `tests/test_bench_early_stop_ac03.py` (records from `record.build`; `ab.main` report via `tests/bench_ab_support.py::expected_report`, adding an early-stop parameter). Code `bench/compare.py`: `Comparison.early_stops`, derived in `compare`, and `render`'s line; `bench/ab.py` only if the report text needs it (docstring step 7).
4. Docs: one line in `docs/architecture-implementation.md` if it describes the trial record (check at GREEN).
5. Diagnosis (after GREEN, with the human): run one real trial and read `transcript.jsonl`; this also checks that `TRANSCRIPTS` is the folder Claude Code writes to. Paid and outward-facing: ask first.
- RED note: AC-01's planted-file scrub row is a regression pin, green at RED by design.

## Do-NOT-redo
- Making the task more tempting: out of scope by the human's decision (WF-155 ticket).

- RED review: AC-03 is tested at `compare.compare`/`render` only, not through `ab.main`: `ab._report` appends `compare.render` unchanged (bench/ab.py:340), so an `expected_report` test would compare the code with itself. The test `test_a_side_left_with_one_value_has_no_verdict` goes green with AC-02 (via `record.build` and the existing `_row`); it is not AC-03 GREEN evidence.

## Next steps
1. The human merges PR #156 (merge pause 8e144dadb9e3).
2. After the merge: `/ticket-pr-review WF-155` again (sets `done`, finalize), then the chore PR with the tickets WF-155 to WF-158, handoffs, evidence, mutants and signals.
3. With the human: one paid real trial to read `transcript.jsonl` (ask first); this checks `bench/harness_trial.py::TRANSCRIPTS` and shows why trials stop early.

## Resume with
- `/ticket-pr-review WF-155`

## Environment & constraints
- Test: `python3 -m unittest discover -s tests -q` · allowed_paths: as in `work/tickets/WF-155.md`
- No `[runtime]`: G1 is N/A.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | tdd-reviewer final note; floor early stops | new_ticket | WF-159 |
| FU-2 | security-reviewer P3 x3 (empty `hidden`, partial or encoded keys, memory) | new_ticket | WF-160 |
| FU-3 | WF-156 to WF-158: scan blind spots, `h mutant` and test support, other /proc readers | new_ticket | WF-161 |
| FU-4 | branch `docs/WF-107-baseline-note` unpushed | comment_on WF-155 | WF-155 |
| FU-5 | one paid real trial after the merge (ask first) | comment_on WF-155 | WF-155 |
| FU-6 | `h ticket sync` fails; local IDs 155 to 158 clash with PR numbers | drop: the human opens the issues and renames the tickets | — |
| FU-7 | the `WORDS` gap found by G0b after the rebase | drop: the existing test caught it; fixed in `51cd866` | — |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-16T13:21:49+00:00 — tdd-reviewer <!-- agent-json:44f01ac9f9 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The contents of the transcript are not specified, so 'holds the session transcripts the trial read' cannot be asserted byte for byte. The reader caps each file at usage.PER_FILE and the total at usage.TOTAL (bench/usage.py:58-59), and files over the cap are 'skipped' (harness_trial._read_transcripts, bench/harness_trial.py:385-401). The AC does not say how the texts are joined (one JSONL line per transcript line? in reader order?) or whether skipped files are listed or left out.",
        "The ticket's Then says 'the run's privacy scan covers it like the logs'. The draft swaps that for scrub.scrub without saying so. bench/scan.py checks only committed data, and bench/results/ is gitignored (.gitignore:16-17), so the scrub is the right control. The AC should say this explicitly so the ticket and the AC do not disagree.",
        "There are two redaction layers (redaction inside the trial before _write, then the whole-folder scrub in ab.main's finally, bench/ab.py:559). The AC tests them together. A test that runs scrub.scrub on a file run() has already redacted stays green if the scrub is deleted. Each layer needs its own Examples row with the other layer bypassed: (a) run() with a fake env whose transcript holds the raw credential, the JSON-escaped credential and a sk-ant- token not in the environment, then read the file's bytes from disk without scrubbing; (b) an unredacted transcript.jsonl planted in a logs_dir, then scrub.scrub.",
        "'For any reason' is listed in parentheses but not as an Examples table. Each ending is its own row: finished, capped by cost, capped by time (cycle exit CYCLE_TIMED_OUT), cancelled (CancelledError re-raised, and the file must still exist), and the cycle exec raising. A setup StepError before the model part (bench/harness_trial.py:599-611) has no session at all; say that it writes no transcript.",
        "Edge row to add: a link the agent planted at <logs_dir>/transcript.jsonl is replaced, not followed (logs_dir is bind-mounted, bench/harness_trial.py:528-543).",
        "The unreadable case should name the exact sentences: usage.error is one of USAGE_FAILED, USAGE_TIMED_OUT or USAGE_LOST (bench/harness_trial.py:96-98), and harness.json's error stays null.",
        "Only a real trial can show that TRANSCRIPTS is the folder Claude Code really writes to. RecordingEnv cannot. The diagnosis step in the handoff (one real trial) covers this; record it as the check for that part."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then <logs_dir>/transcript.jsonl is the reader's texts in reader order, each kept whole and joined by a newline, with skipped files left out (listed only in usage.skipped_files), after scrub.redact with scrub.secrets(environ). Examples: endings {finished, cost cap, time cap, cancelled, cycle raised} x credential forms {raw, JSON-escaped, sk-ant- format}. A separate row: a planted unredacted transcript.jsonl has no credential after scrub.scrub(logs_dir). A separate row: a link planted at the name is replaced. A read failure: no file, usage.error is USAGE_FAILED/USAGE_TIMED_OUT/USAGE_LOST, error is null.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The ticket's notes say AC-02's wording follows the human's decision (result or infrastructure error) and 'do not guess it' (work/tickets/WF-155.md:54). The draft picks 'result' before any transcript exists ('Open decision' in the handoff). Record the human's answer through h review arbitrate before approval. Otherwise mark AC-02 conditional, and do not move it to RED until the AC-01 diagnosis is done.",
        "The measure set is incomplete. pass, tests_passed, completed and expected_missed are missing; cost, tokens, minutes and the signal measures are kept. The other HUMAN_MEASURES, scripted and persona (bench/record.py:50), are not named. Say whether they are kept or missing.",
        "'Has no error' is ambiguous. The record's error is Harbor's exception message (bench/record.py:372,385). harness.json's error is a failure() sentence (bench/record.py:231-246). Name both: harness.json error is null and result.json has no exception_info.",
        "The agent can write harness.json, and record.py treats it as untrusted (see capped(), bench/record.py:261-266). The match must be exact: reason == simulated_human's literal 'stopped without a question' (bench/simulated_human.py:200), rounds is the int 0 (not False, not 0.0, not '0'), completed is the bool False.",
        "There are no edge or negative rows for early_stop false. Add: rounds 1 with the same reason (stopped after one answer); rounds 0 with reason 'persona error: …'; a capped trial (reason STOPPED, bench/harness_trial.py:505-512); completed true; no human key (no-model trial, bench/record.py:211-212); no harness.json; a harness.json error set.",
        "'Never 0 and never a failed result' must be asserted as: measures[name] is None and missing[name] == 'stopped early' for each of the four names, and pass is not False."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples table on record.build with harness.json rows: {reason:'stopped without a question', rounds:0, completed:false, error:null} gives early_stop true, the four measures None with reason 'stopped early', and cost_usd/tokens/minutes/scripted/persona/signals kept. Rows {rounds:1}, {rounds:false}, {reason:'persona error: x'}, {capped:{by:'cost'}}, {completed:true}, {error:'the provider failed'}, no human, no harness.json each give early_stop false and today's measures.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The MIN_TRIALS clause describes behaviour that already exists. _row already gives 'inconclusive' when a side has fewer than 2 counted values (bench/compare.py:136-140), and _values already leaves out missing values (bench/compare.py:86-88). A RED test for it fails only with AttributeError on compare.MIN_TRIALS, which is a failure for a reason other than missing behaviour, and becomes deletion-insensitive once the name exists. Either drop the clause, or restate it as the new combined effect: a side whose early stops leave fewer than MIN_TRIALS counted pass values gets 'inconclusive', with Row.enough false and the early stops counted in Row.missing.",
        "'Each side' does not say whether the noise floor's trials count. The WF-107 evidence names 3 of the floor's 6 b trials. _report already folds noise.outcomes into the Capped and Errors sections (bench/ab.py:342-344), but render(comparison) sees only a and b (bench/ab.py:334-340). Say which trials are counted and where the line goes.",
        "'Under the table' is ambiguous because render prints two tables: measures, then per task (bench/compare.py:215-223). Name the exact position.",
        "There is no error or edge row for records without an early_stop key (records from before this ticket, or a hand-written records.jsonl), or with a non-bool value. Say that they count as not early, or that they are refused with InvalidRecords.",
        "The source of the count is not stated. Comparison.early_stops must be derived from the records' early_stop field inside compare.compare, not passed in by ab, so the compare.compare seam can observe it."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Examples on compare.compare + compare.render: A has 3 records for t1 and t2 (1 early stop), B has 3 (0 early stops). The line 'Stopped early: A 1, B 0' appears directly after the measures table and before the per-task table. With 0 and 0, no 'Stopped early' line, and render's output is unchanged from today's. Records without the key count as 0. A has t1 x3 with 2 early stops, so pass has 1 counted on A: verdict inconclusive, enough false, missing 2. State whether the noise floor's early stops get their own line in the ab report.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Cited evidence is not under evidence/WF-155/. The WF-107 run 20261216T112218Z-81c0fc0-52731a5 (the 6/12 and 3/6 early-stop counts, the 1.00 pass noise) exists only as gitignored local files (bench/results/20261216T112218Z-81c0fc0-52731a5/report.md, noise-floor.json, manifest.json). No evidence/WF-155/ folder exists. Copy a scrubbed extract there, or cite it as local-only and unverifiable.",
      "suggested_name": "evidence/WF-155/wf107-baseline-report.md",
      "target": "work/handoffs/harness/WF-155-bench-early-stop.md::Context"
    },
    {
      "blocking": true,
      "missing": "A test that the transcript is written when CancelledError propagates (Harbor's timeout), read from disk after the exception, not from the returned record (there is none).",
      "suggested_name": "test_cancelled_trial_still_writes_redacted_transcript",
      "target": "bench/harness_trial.py::run (finally, lines 651-663)"
    },
    {
      "blocking": true,
      "missing": "The layer-bypass test: an unredacted transcript.jsonl is redacted by the whole-folder scrub alone. Without it the second layer is unproven.",
      "suggested_name": "test_run_scrub_redacts_planted_transcript",
      "target": "bench/scrub.py::scrub on a trial logs_dir"
    },
    {
      "blocking": true,
      "missing": "Negative rows for early_stop with agent-forged harness.json values (rounds False / 0.0 / '0', reason with trailing text).",
      "suggested_name": "test_early_stop_requires_exact_reason_and_integer_zero_rounds",
      "target": "bench/record.py::build"
    },
    {
      "blocking": false,
      "missing": "Records without an early_stop key (records from before this ticket) are counted or refused as specified.",
      "suggested_name": "test_records_without_early_stop_key_count_as_not_early",
      "target": "bench/compare.py::compare"
    },
    {
      "blocking": false,
      "missing": "No gap. .harness/checklists/scope-sweep.md has no S-NN entries, so there are no ids to record. The handoff records the manual consumer sweep of Row/Comparison and the no-hit greps.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "RecordingEnv exists at tests/bench_harness_support.py:62. Check that it can script usage_command output, a raising exec and a CancelledError. Extend it in a new tests/test_bench_early_stop_ac01.py, because tests/bench_harness_support.py is outside allowed_paths.",
      "requirement": "Fake trial env whose usage_command exec returns chosen transcript texts and which can raise or cancel the cycle exec",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_record_support.py:137 trial(root, harness=...). Its default human has rounds 1 and completed true (line 48), so early-stop rows must override it.",
      "requirement": "Trial folder builder with a custom harness.json human block",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py:406 expected_report has capped/errors/unstarted parameters but no early-stop one. It is in allowed_paths.",
      "requirement": "ab report fixture that expects a 'Stopped early' line",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Follow tests/test_bench_compare_ac05.py. Plain dict records with an added early_stop key.",
      "requirement": "Records builder for compare (early_stop field)",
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

### 2026-12-16T13:24:28+00:00 — tdd-reviewer <!-- agent-json:0a63766b53 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "First-pass findings are folded in: there is an Examples row per ending, a layer-bypass row, a row for replacing a planted link, named unreadable sentences (bench/harness_trial.py:96-98), and the scrub-versus-scan rationale. The rationale holds: publish.ALWAYS takes only report, manifest, noise and records.jsonl (bench/publish.py:46), so a trial transcript never leaves the machine.",
        "'harness.json's error stays null' for an unreadable transcript is not true in every case. With no texts, usage.models is empty, so _error returns NOT_STARTED when cycle_exit is 2 and PREFLIGHT_FAILED when cycle_exit is 1 without PREFLIGHT OK (bench/harness_trial.py:521-524). The row must fix the cycle exit and output, for example cycle_exit 3 with 'PREFLIGHT OK' in the output, which is the WF-107 early-stop shape.",
        "The raw and JSON-escaped forms are redacted only with the secrets of `hidden`. `hidden` is filled only when mode is model and auth is not None (bench/harness_trial.py:574-580). The Examples must say that the trial runs with auth set (for example 'api-key') and an environ that holds the credential. With auth None only the sk-ant- format row would be redacted.",
        "The layer-bypass row (an unredacted transcript.jsonl planted, then scrub.scrub) already passes today, because scrub redacts every regular file (bench/scrub.py:110-135). It is a regression pin, so it will be green at RED. That is fine because the other AC-01 rows keep the file red, but say so in the plan so that a green test at `h trace --expect red` is not a surprise."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "In the unreadable row: 'with cycle_exit 3 and PREFLIGHT OK in the cycle output, harness.json error is null'. In the Examples header: 'run with auth=\"api-key\" and environ {ANTHROPIC_API_KEY: <credential>}'. Mark the planted-file scrub row as a pin that is expected green at RED.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The exact match fields, the kept measures and the negative rows are now specified and map to assertions (bench/record.py:204-228, bench/record.py:50).",
        "Whether an early stop is a result or an error is still an open human decision (work/tickets/WF-155.md:54). As you instructed, I treat it as such. AC-02 must not enter RED until the human's answer is recorded.",
        "Not stated: setting tests_passed to None for an early stop changes a consumer the sweep says needs no change. known_bad._is_caught returns None when trial['measures']['tests_passed'] is None (bench/known_bad.py:56), and why_not then refuses the validation with 'the hidden scope test cannot be read in N of its trials' (bench/known_bad.py:78-80). That is exactly the WF-107 variant-run path. bench/known_bad.py is not in allowed_paths."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Choose one and state it in the AC. (a) Keep tests_passed for an early stop: the verifier ran, and only pass/completed/expected_missed become 'stopped early'. Then known_bad is unchanged. (b) Keep tests_passed None, add bench/known_bad.py to allowed_paths, and add a Then-step with an Examples row: a variant run with one early stop gives why_not == <named sentence, for example 'N of its trials stopped early'>, not 'cannot be read'.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "'Directly after the measures table and before the per-task table' does not fix the blank lines. render puts '' between the two tables (bench/compare.py:221), and the ab report fixture compares text exactly. Name the exact lines inserted, for example after the last measure row: '', 'Stopped early: A n, B m', then the existing '' and the per-task header.",
        "The min-counted clause has no implementing line in AC-03. _row already gives enough false and missing = len(a)+len(b)-n (bench/compare.py:131-140). The clause holds as soon as AC-02 makes pass None. Its test is therefore red only when it builds records through record.build, as the Given says, and goes green with AC-02. State that the AC-03 test builds its records with record.build and that AC-03 is ordered after AC-02. A hand-written record with pass None would be green at RED and could not tell anything apart.",
        "The worked example checks out: A t1 x3 with 2 early stops and B t1 x3 gives n=4 and missing=2."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then the render's lines after the last measure row are exactly ['', 'Stopped early: A n, B m', '', '| task | ...']. The min-counted example builds its records with record.build (AC-02 lands first).",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The scope sweep misses a consumer. The handoff (WF-155-bench-early-stop.md:19-23) says no consumer of Row/Comparison/records needs a change. But known_bad reads measures['tests_passed'], and AC-02 sets it to None for early stops. That changes the known-bad validation reason for runs like WF-107, and the file is outside allowed_paths. No AC or test pins the new behaviour.",
      "suggested_name": "test_known_bad_names_early_stops_not_unreadable_scope_test",
      "target": "bench/known_bad.py::_is_caught / why_not (bench/known_bad.py:56, :78-80)"
    },
    {
      "blocking": false,
      "missing": "The cited evidence does not show what the handoff says it shows. work/handoffs/harness/evidence/WF-155/wf107-baseline-report.md holds the aggregate report and the noise floor (pass 1.00 at line 49). It does not show the '6 of 12 and 3 of 6 early stops' or the per-trial tests_passed 0.55 / cycle_exit 3 / 'stopped without a question'. Add a scrubbed per-trial extract (harness.json human/cycle_exit of each trial) under evidence/WF-155/, or narrow the citation to the noise-floor claim.",
      "suggested_name": "evidence/WF-155/wf107-trial-outcomes.md",
      "target": "work/handoffs/harness/WF-155-bench-early-stop.md::Evidence (line 87)"
    },
    {
      "blocking": false,
      "missing": "The unreadable-transcript row needs a fixed cycle exit and output, so that harness.json error null is deterministic (see AC-01).",
      "suggested_name": "test_unreadable_transcripts_write_no_file_and_no_error",
      "target": "bench/harness_trial.py::run (finally, lines 651-663)"
    }
  ],
  "infrastructure": [
    {
      "notes": "RecordingEnv (tests/bench_harness_support.py:62-77) answers by substring with (rc, stdout) and cannot raise or cancel. Extend it inside tests/test_bench_early_stop_ac01.py, because bench_harness_support.py is outside allowed_paths.",
      "requirement": "A fake trial env whose usage_command exec returns chosen texts, and which can make the cycle exec raise or cancel",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_record_support.py trial(root, harness=...). The default human must be overridden (rounds 1, completed true).",
      "requirement": "A trial folder builder with a custom harness.json human block",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py expected_report has no early-stop parameter. The file is in allowed_paths.",
      "requirement": "An ab report fixture that expects a 'Stopped early' line",
      "status": "INCOMPLETE"
    },
    {
      "notes": "This is needed only if tests_passed stays None. It belongs beside the existing tests/test_bench_bad_ac*.py helpers, and needs a scope amendment for bench/known_bad.py and the test file.",
      "requirement": "A known_bad fixture for a variant run with an early-stopped trial (only if option (b) of AC-02 is chosen)",
      "status": "MISSING"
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

### 2026-12-16T13:26:29+00:00 — tdd-reviewer <!-- agent-json:aac73c590e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "All second-pass findings are folded in. The unreadable row now fixes cycle_exit 3 and 'PREFLIGHT OK', so _error returns None for it (bench/harness_trial.py:521-525). The Examples run with auth='api-key', which fills `hidden` (bench/harness_trial.py:575-578). The planted-file scrub row is declared a regression pin that is green at RED.",
        "The placement fits: the finally at bench/harness_trial.py:651-663 calls _read_transcripts on every model-mode ending, cancellation included (bench/harness_trial.py:648-650). That makes the five ending rows deterministic. scrub.secrets adds the JSON-escaped form (bench/scrub.py:83) and TOKEN_FORMATS covers sk-ant- (bench/scrub.py:28), so all three credential forms map to assertions.",
        "Non-blocking: a read that succeeds with zero texts is not specified. Does it write an empty file or no file? \"\\n\".join([]) gives an empty file. State which.",
        "Non-blocking: the unreadable row says 'has no such file' but does not say what happens to a transcript.jsonl the agent planted earlier in the bind-mounted logs_dir. The scrub still covers it for privacy. For diagnosis, though, a forged transcript could mislead. Either test on a clean logs_dir only (say so), or require that a planted file be removed or overwritten.",
        "Non-blocking: the 'sk-ant- format' row needs at least 20 characters after the prefix to match TOKEN_FORMATS (bench/scrub.py:28). Name a concrete example value."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add: 'a read that succeeds with no texts writes an empty transcript.jsonl' (or 'writes none'). Add to the unreadable row: 'on a logs_dir with no transcript.jsonl beforehand'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The second-pass known_bad finding is resolved. tests_passed is kept, and known_bad reads only measures['tests_passed'] (bench/known_bad.py:56), so it needs no change. pass, completed and expected_missed each map to m.set(name, None, 'stopped early') in record.build (bench/record.py:366-386). The new top-level `early_stop` key breaks no exact-key assertion: the only set(record) check is on harness.json in no-model mode (tests/test_bench_budget_ac01.py:216).",
        "The Given names 'result.json has no exception_info', but no negative Examples row covers it. Deleting that clause from the implementation would leave every listed row green. Add a row: the same human block with result.json exception_info {exception_type: 'AgentTimeoutError'} gives early_stop false. This is non-blocking: such a trial is already an error or a timeout result, so the real-world impact is small.",
        "Whether an early stop is a result or an error is still an open human decision (work/tickets/WF-155.md:54). As instructed, it goes into the approval question. AC-02 enters RED only once that answer is recorded."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add the Examples row: reason 'stopped without a question', rounds 0, completed false, error null, plus result.json exception_info {exception_type: 'AgentTimeoutError'} gives early_stop false and today's measures.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The render lines are now exact. They go after the last measure row (bench/compare.py:217-220) and before the existing '' and per-task header (bench/compare.py:221). The 0/0 case is byte-identical to today's output, so the existing compare and ab fixtures stay valid.",
        "The minimum-trials clause now has a red-at-RED path: records come from record.build and AC-03 is ordered after AC-02. The worked example checks out against _row (bench/compare.py:130-136): A has 1 counted value and B has 3, so n=4, missing=2, enough is false and the verdict is inconclusive.",
        "Excluding the floor is consistent with ab._report: render sees only a and b (bench/ab.py:334-340), and the noise outcomes join only the later sections (bench/ab.py:342).",
        "Non-blocking: the Impact Analysis still lists `MIN_TRIALS` as a compare.py change (WF-155-bench-early-stop.md:13, :23), but AC-03 no longer introduces it. Drop it so that RED does not create an unused name."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Remove MIN_TRIALS from the Impact Analysis touch list.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "No negative row for the 'result.json has no exception_info' condition, so that clause of the guard is deletion-insensitive",
      "suggested_name": "test_early_stop_false_when_result_has_exception_info",
      "target": "bench/record.py::build (early_stop guard on exception_info)"
    },
    {
      "blocking": false,
      "missing": "The behaviour for a read that succeeds with zero texts (empty file or no file) is unspecified",
      "suggested_name": "test_transcript_for_successful_read_with_no_texts",
      "target": "bench/harness_trial.py::run (finally, lines 651-663)"
    },
    {
      "blocking": false,
      "missing": "The evidence files open, and wf107-trial-outcomes.md supports the corrected counts: rounds 0 in run trials 01, 04, 06 and floor trials 02, 06; floor-03 stopped after 2 rounds; all cycle_exit 3. The ticket's per-trial claims of 'tests_passed 0.55', '15 to 25 seconds' and 'about 5 model messages' (work/tickets/WF-155.md:18-19) are not in either evidence file. Add those columns to the outcomes table, or narrow the ticket text.",
      "suggested_name": "evidence/WF-155/wf107-trial-outcomes.md (add tests_passed, minutes columns)",
      "target": "work/handoffs/harness/WF-155-bench-early-stop.md::Evidence"
    },
    {
      "blocking": false,
      "missing": "No gap. .harness/checklists/scope-sweep.md has no S-NN ids. The manual consumer sweep (handoff lines 19-23) is now accurate, because tests_passed is kept for known_bad.",
      "suggested_name": "n/a",
      "target": "scope sweep"
    }
  ],
  "infrastructure": [
    {
      "notes": "RecordingEnv is at tests/bench_harness_support.py:62, which is outside allowed_paths. Extend it inside tests/test_bench_early_stop_ac01.py. The cost-cap row has to drive _Watch's poll (COST_POLL, bench/harness_trial.py:453), as the WF-102 tests do.",
      "requirement": "A fake trial env whose usage_command exec returns chosen texts, and which can make the cycle exec raise, raise CancelledError, return CYCLE_TIMED_OUT, or let the cost watch cap",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_record_support.py trial(root, harness=...). Override the default human (rounds 1, completed true).",
      "requirement": "A trial folder builder with a custom harness.json human block and result.json exception_info",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py expected_report has no early-stop parameter. The file is in allowed_paths.",
      "requirement": "An ab report fixture that expects the 'Stopped early' line, and fake Harbor trials that stop early",
      "status": "INCOMPLETE"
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

### 2026-12-16T13:41:06+00:00 — tdd-reviewer <!-- agent-json:446d47e85f -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the early-stop fixture is not shaped like a real early stop, so some wrong implementations pass every test. EARLY is {**HARNESS, cycle_exit: 3, human: STOPPED}, and HARNESS (tests/bench_record_support.py:46-50) has no 'capped' key and no 'error' key. A real model trial always writes both: record['capped'] at bench/harness_trial.py:653 and record['error'] at :659, both null for the WF-107 shape (evidence/WF-155/wf107-trial-outcomes.md:5, error None). So an implementation that checks key absence (`'capped' not in harness and 'error' not in harness`) passes the positive rows (ac02:30-46, every AC-03 row), and it also passes the negative rows ac02:87-90 and :96-98, because those add the key with a non-null value. Yet it would never flag a real trial. The AC says 'no capped, and error null'. The fixture has to carry the nulls so that only a value-based check (`harness.get('capped') is None`, `harness.get('error') is None`) passes. Fix: add \"capped\": None, \"error\": None to EARLY at ac02:10 and to the update at ac03:28. The cap row and the error row override them as they do today.",
      "suggested_name": "test_a_trial_that_stopped_early_says_so (EARLY carrying capped: null, error: null as harness_trial writes them)",
      "target": "tests/test_bench_early_stop_ac02.py:10 (EARLY) and tests/test_bench_early_stop_ac03.py:28 (side)"
    },
    {
      "blocking": false,
      "missing": "Weak negative check. The AC says every other trial keeps 'today's measures', but check asserts only early_stop is False and missing['pass'] != 'stopped early'. An implementation that sets completed or expected_missed to None with reason 'stopped early' on a near-miss row (for example rounds 1) would stay green. Assert that none of pass, completed or expected_missed has missing == 'stopped early'.",
      "suggested_name": "test_one_round (check covering all three outcome measures)",
      "target": "tests/test_bench_early_stop_ac02.py:60-67 (NotEarly.check)"
    },
    {
      "blocking": false,
      "missing": "Seam deviation is not recorded. Your reasoning holds: bench/ab.py:334 calls compare.compare(a, b, noise.floor.values, ...) on the run's A and B records only, and :340 appends compare.render(comparison) unchanged. An expected_report-based ab test would therefore compare the code with itself. But the approved AC-03 Then names 'when ab.main writes the report', and a final-mode reviewer will look for it. Either record the deviation and its reason in the handoff (Current state > Decisions), or add one ab.main test that asserts the literal line 'Stopped early: A n, B m' in report.md. A literal assertion is not circular, and it would catch a future ab change that filters early-stopped records or adds the floor's records before compare.",
      "suggested_name": "test_the_ab_report_carries_the_stopped_early_line",
      "target": "tests/test_bench_early_stop_ac03.py (no ab.main test); AC-03 seam line"
    },
    {
      "blocking": false,
      "missing": "Not a defect, noted for the GREEN trace. This test is decided entirely by AC-02's record.build change plus the existing _row (bench/compare.py:131-140). It will go green when AC-02 lands, before any AC-03 code, and nothing in AC-03's implementation is deletion-sensitive to it. The plan accepted this. Do not count it as AC-03 GREEN evidence. The sibling test at :86-92 stays red on early_stops.",
      "suggested_name": "n/a",
      "target": "tests/test_bench_early_stop_ac03.py:76-84 (test_a_side_left_with_one_value_has_no_verdict)"
    }
  ],
  "infrastructure": [
    {
      "notes": "UsageEnv and BudgetEnv (tests/bench_real_support.py:84, tests/bench_budget_support.py:37) plus Raising (tests/test_bench_early_stop_ac01.py:48). I checked these against bench/harness_trial.py:613-664. The cost cap fires at spent >= cap (:454), and 800k output tokens make $8.00. The time cap uses exit 124 (= CYCLE_TIMED_OUT, :90/:639). Cancellation still reaches the finally read (:651-657). The cycle raising still reaches it too. The expected text matches scrub.redact exactly: _forms adds json.dumps(s)[1:-1], which equals ESCAPED; REDACTED is b'[REDACTED]'; FORMAT matches TOKEN_FORMATS (bench/scrub.py:28-29,76-91). usage.read_output returns texts verbatim and in order (bench/usage.py:106-123), so \"\\n\".join(texts) gives expected(). I found no AC-01 helper defect that would cost a GREEN attempt. Negative claims are observed from outside: file bytes read from disk with walk_bytes (no scrub in run_trial, so layer 1 is tested alone), the outside link target's content, and a fresh logs_dir checked before the run in check_none.",
      "requirement": "Scripted fake env for every AC-01 ending (finished, cost cap, time cap, cancelled, cycle raises), with the usage read returning chosen texts",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_record_support.py:137 trial() is fine. The WF-155 fixture built on it (EARLY, side) lacks the capped and error nulls; see the blocking gap. The fix belongs in the test files, which are in allowed_paths. bench_record_support.py does not need a change.",
      "requirement": "Trial folder builder with harness.json and result.json overrides",
      "status": "INCOMPLETE"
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

### 2026-12-16T13:41:43+00:00 — tdd-reviewer <!-- agent-json:67678b70b3 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/test_bench_early_stop_ac02.py:11 (EARLY) and /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/test_bench_early_stop_ac03.py:28 (side). The NotEarly rows that change capped or error at ac02.py:91 and :100 now differ from the early-stop fixture in exactly that one key.",
      "requirement": "early-stop harness.json fixture shaped as harness_trial writes it (capped: null, error: null)",
      "status": "EXISTS"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/tests/test_bench_early_stop_ac02.py:65-68 checks pass, completed and expected_missed. A build that sets the flag right but still marks the measures 'stopped early' now fails these rows.",
      "requirement": "NotEarly rows assert both early_stop false and no 'stopped early' missing reason",
      "status": "EXISTS"
    },
    {
      "notes": "Each of the three files carries the tag of one AC only (AC-01, AC-02, AC-03). tmpdir (tests/bench_record_support.py:156-159) gives each call a fresh TemporaryDirectory, so the double check() call at ac02.py:106-107 and the repeated side() calls in ac03 do not share state.",
      "requirement": "per-file AC isolation and hermetic temp folders",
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

### 2026-12-16T14:20:40+00:00 — security-reviewer <!-- agent-json:370e77c66f -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "ANTHROPIC_AUTH_TOKEN (or any non sk-ant- credential) only if one ever reached the container without auth set",
      "dimension": "secret-hygiene",
      "evidence": "In model mode with auth=None, `hidden` stays [] (lines 578-584), so the transcript write at line 663 redacts only TOKEN_FORMATS (bench/scrub.py:28, `sk-ant-[A-Za-z0-9_-]{20,}`). A credential in a different format, such as a proxy ANTHROPIC_AUTH_TOKEN, would get through that step. It is not reachable in practice. With auth=None, `cred` is {} (line 578), so no credential gets into the container (lines 619 and 624) and the agent cannot write one. ab.main always passes --auth (bench/ab.py:494, default 'subscription') and checks scrub.secrets(environ) at line 236. Its final `scrub.scrub(run_dir, secrets)` (bench/ab.py:559) uses all three SECRET_VARS whatever the auth mode. The gap was already there for harness.json `usage` (line 664 calls _usage with the same `hidden`). WF-155 did not add it.",
      "location": "bench/harness_trial.py:578",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "Optional hardening: compute `hidden = scrub.secrets(source)` whenever mode == 'model', not only when auth is set, so the per-trial redaction does not depend on the run-level scrub.",
      "severity": "P3"
    },
    {
      "data_at_risk": "fragments of ANTHROPIC_API_KEY / CLAUDE_CODE_OAUTH_TOKEN the agent might write",
      "dimension": "secret-hygiene",
      "evidence": "Redaction catches whole values (raw and JSON-escaped) and full sk-ant- tokens of at least 20 characters after the prefix. A truncated or partial key the agent echoes (for example `sk-ant-api03-abc...`), a base64 or UTF-16 encoding, or a token split across lines would survive in transcript.jsonl. scrub.py:14-15 already documents this as a known limitation. The impact is low because the file stays under git-ignored bench/results/ (.gitignore:16-17) and nothing in known_bad.store, floor.store or scan.py reads transcripts.",
      "location": "bench/scrub.py:28",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "None required for WF-155. If transcripts ever leave the machine, route them through scan.py (NFR-91-09) first.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "The agent controls how big the transcripts are, up to usage.TOTAL = 256 MiB (bench/usage.py:59). `\"\\n\".join(texts).encode()` and then `scrub.redact` make several full copies in memory: the str list, the joined str, the bytes, one copy per replace form, and the regex sub. Peak use can be around 1 GiB or more per trial. The work also runs synchronously on Harbor's shared event loop inside the `finally`. This is not a confidentiality issue, but an agent can use it to drain resources when trials run concurrently.",
      "location": "bench/harness_trial.py:663",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Optional: write and redact text by text, or cap what is kept, and run it in asyncio.to_thread as already done for spent_at_least (line 470).",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-16T14:21:07+00:00 — tdd-reviewer <!-- agent-json:6f69df1f62 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Regression with no test. The new `_write(logs_dir, TRANSCRIPT, ...)` runs inside the `finally` before `record[\"usage\"]`, `record[\"error\"]`, the `context` totals and the last `_record` (bench/harness_trial.py:664-669). `_write` ends in `os.replace(tmp, logs_dir / name)` (bench/harness_trial.py:544), and that raises OSError when a directory sits at that name. The AC already treats the bind-mounted logs folder as writable by the agent (its planted-link row, tests/test_bench_early_stop_ac01.py:132). So an agent that runs `mkdir transcript.jsonl` makes the finally raise, and the trial loses its usage, cost and final harness.json. Before this change that could not happen: the code says 'however it ended: what was spent was spent'. A diagnostic file must not be able to drop the accounting. Fix by writing the transcript after the final `_record`, or by catching OSError around this one write and noting it, then add the test.",
      "suggested_name": "test_a_directory_planted_at_its_name_does_not_lose_the_usage",
      "target": "bench/harness_trial.py:662-663 (run, finally block)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_early_stop_ac02.py::NotEarly::test_a_trial_stopped_at_its_cap stays green without bench/record.py:283's capped clause (build's `by is None` at :403 already excludes it), and it also stays green without `by is None and` at :403 (early_stop's clause excludes it). Each guard covers for the other. Only early_stop's clause rejects a malformed `capped` (for example {\"by\": \"x\"}, for which `capped()` returns None), and no row has one. Add that row, or drop the redundant guard.",
      "suggested_name": "test_a_malformed_cap_is_not_an_early_stop",
      "target": "bench/record.py:283 (`harness.get(\"capped\") is not None`) and bench/record.py:403 (`by is None and`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no AC-02 row has the exact early-stop harness.json with no result.json. If the clause is deleted, `None.get` raises inside `build`, which its docstring says never raises on a trial's content (bench/record.py:391), and every selected test still passes.",
      "suggested_name": "test_an_early_stop_harness_with_no_result_json_is_not_early",
      "target": "bench/record.py:290 (`result is not None and`)"
    }
  ],
  "deletion_sensitivity_summary": {
    "AC-01": "Sensitive. If bench/harness_trial.py:663 (the write) is deleted, every TheTranscript ending row fails at check_kept (tests/test_bench_early_stop_ac01.py:88). If `scrub.redact` is dropped from :663, the raw, JSON-escaped and sk-ant- subtests fail (:93) and so does the exact-content check (:89). If the `if texts:` guard at :662 is deleted, an empty file appears and the NoTranscript rows fail (:166). Without the newline join the exact-content check fails (:89). Green by design and accepted: the planted-file scrub pin (:144) and the link row's no-follow part, which is `_write`'s existing behaviour.",
    "AC-02": "Sensitive except for the two non-blocking guards above. Each clause of bench/record.py:283-290 (not a dict, error, reason, int type, rounds != 0, completed is False, exception_info) has its own failing NotEarly row (tests/test_bench_early_stop_ac02.py:71-113). Deleting the `m.lack` at :405 or the `early_stop` key at :413 fails tests at :34-38 and :52-53. Widening the lack to tests_passed or cost fails test_what_was_read_is_kept (:40-47).",
    "AC-03": "Sensitive. Deleting `is True` at bench/compare.py:162 fails test_a_record_that_does_not_say_counts_as_not_early (tests/test_bench_early_stop_ac03.py:65-71). Deleting the guard at :232 fails test_without_early_stops_the_report_is_as_it_was (:60). Deleting the line or the early_stops wiring at :211 fails :44-46 and :52. Known and accepted: there is no ab.main test, because ab appends compare.render unchanged (handoff line 121). TheVerdict::test_a_side_left_with_one_value_has_no_verdict comes from AC-02 plus the existing _row logic, as the handoff records."
  },
  "infrastructure": [
    {
      "notes": "tests/test_bench_early_stop_ac01.py:48-82 (Raising, run_trial) on bench_real_support / bench_budget_support",
      "requirement": "scripted fake env for harness_trial.run with credential forms (AC-01)",
      "status": "EXISTS"
    },
    {
      "notes": "bench_record_support.trial, used at tests/test_bench_early_stop_ac02.py:28,63 and tests/test_bench_early_stop_ac03.py:28",
      "requirement": "trial folder factory with harness= and result= (AC-02, AC-03)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Every AC has tests carrying `@ac(WF-155:AC-NN)`, the tag format in .harness/config.toml:31, and each test file holds a single AC's tags.",
    "Tests are in tests/, named as the project names them. No coverage floor is configured, so none was lowered.",
    "No new public function is untested: record.early_stop is exercised through build, and compare._early_stops and Comparison.early_stops are asserted directly.",
    "Plan step 4: docs/architecture-implementation.md does not describe the trial record (grep for capped, harness.json and records.jsonl finds nothing), so leaving it unchanged is consistent.",
    "review-focus R-01 to R-03: no import across layers, nothing from private/, and the guard is not touched by bench/ changes."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-16T14:22:31+00:00 — tdd-reviewer <!-- agent-json:94d4060186 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Non-blocking. When the transcript write fails, the except OSError at bench/harness_trial.py:665 passes silently, so harness.json does not record that the transcript is missing for that reason. AC-01 does not require it to, and test_a_folder_planted_at_its_name_does_not_lose_the_accounting (tests/test_bench_early_stop_ac01.py:144) pins the accounting, which is what matters. A follow-up could record the failure as a fixed sentence (not the exception text) in usage or the record, so the diagnosis knows why the file is absent.",
      "suggested_name": "test_a_folder_planted_at_its_name_is_reported_not_hidden",
      "target": "bench/harness_trial.py::run (finally, lines 663-666)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_record_support.py:25,137; GONE removes the file, so test_the_exact_record_with_no_result_json really has no result.json",
      "requirement": "trial-folder and early-stop fixtures (trial(), GONE, HARNESS, RESULT)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_real_support.py, tests/bench_budget_support.py",
      "requirement": "model-trial fakes (UsageEnv, BudgetEnv, Ctx, short)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Scope of the re-check: I have no shell, so I could not run git diff origin/main...HEAD. I read the current files instead: bench/harness_trial.py, bench/record.py, tests/test_bench_early_stop_ac01.py and tests/test_bench_early_stop_ac02.py. I did not re-read compare.py (AC-03); the brief describes no AC-03 change in af9ec08 or 99e421a.",
    "First-pass blocking finding (1): resolved. bench/harness_trial.py:663-666 wraps the transcript _write in try/except OSError. The record's usage and error and the context totals (lines 667-672) still run after it. _write (lines 545-547) removes its temporary file before re-raising, so the folder is not littered.",
    "Deletion sensitivity of fix (1): test_a_folder_planted_at_its_name_does_not_lose_the_accounting (tests/test_bench_early_stop_ac01.py:144-158) plants a folder at transcript.jsonl and runs the trial with no exception handling around it. It then checks harness.json's usage cost_usd and the context's cost_usd. Without the try/except, os.replace raises IsADirectoryError in the finally and the test errors, which you confirmed. The test is not vacuous.",
    "Non-blocking finding (2): resolved. test_a_malformed_cap (tests/test_bench_early_stop_ac02.py:94-96) uses capped={'by':'x'}. capped() at bench/record.py:267-272 returns None for it, so build's 'by is None' at bench/record.py:403 does not exclude it. The only thing that rejects it is the harness.get('capped') is not None clause at bench/record.py:283. So deleting that clause makes this test fail, as you note. The guard is load-bearing for malformed caps, not only defence in depth.",
    "Non-blocking finding (3): resolved. test_the_exact_record_with_no_result_json (tests/test_bench_early_stop_ac02.py:98-100) pins the 'result is not None' condition at bench/record.py:290. Deleting it would make result.get raise AttributeError on None, so the test fails.",
    "AC tags: every test in both files carries @ac(WF-155:AC-01) or @ac(WF-155:AC-02), and each file holds one AC's tests only. Both new tests sit in the right per-AC file and are tagged."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
The branch could not pass G0b on macOS: the test fixture's `head` branch clashes with `HEAD` on a case-insensitive filesystem (344 errors), then `/proc` and `/private/var` assumptions and a missing `LICENSE` entry (9 failures). They were found one layer at a time as each fix uncovered the next, and were fixed in WF-156 to WF-158 (PR #155). After the rebase, G0b caught one real gap of this ticket: the new report line and the `early_stop` key use words that were not in `bench/ab.py::WORDS` (the run's published-words check), found by `test_bench_commit_ac07`.
### Finding files
The published-words list: `bench/ab.py::WORDS`, checked by `tests/test_bench_commit_ac07.py`. A new report word or record key must be added there.
### Missing automated checks
A macOS run of the suite in CI (the failures were invisible on Linux). `h mutant` refuses test-support mutants, so a `pin+mutant` AC whose code under test is a test helper cannot be proven by it.
### Standards
A new report line or record key goes into `WORDS` in the same commit. A test that reads `/proc`, or compares an unresolved temp path, does not run on macOS.
### Expensive calls
Three full G0b runs of about 50 minutes each, and two stopped gates. A combined local run of the three fixes (one hour) replaced three red per-ticket gates.
### Instructions that changed nothing
none
### Missing information
Whether `TRANSCRIPTS` is the folder Claude Code writes to, and why the trials stop early: only a real trial shows it.
### Memory queue
- macos-test-suite-quirks (new): on macOS the suite needs a branch not named like HEAD, no `/proc`, resolved temp paths; check these first when G0b is red on the dev machine only.
- gh-accounts (new, reference): `gabrielmiki` owns the repo (push and PR); `Miki-Gabriel_bcgprod` has read-only access; `gh auth switch` before a push.
- ticket-id-vs-pr-number (new, project): local ticket IDs WF-155 to WF-161 are guesses of GitHub numbers and clash with PR numbers; rename them when issues open.

