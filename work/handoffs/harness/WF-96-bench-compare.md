# WF-96: Benchmark: compare two result sets into a report

## Consumer Summary
`bench/compare.py` (stdlib, Python 3.11+, runs as a script and as `bench.compare`) compares two
sets of trial records and owns the **record format**: JSON Lines, one trial per line,
`{"task", "repeat", "fingerprint": {"model", "harness_tree", "task_hash", "harbor_version",
"machine"}, "measures": {name: number | bool}}`; a measure absent or `null` is missing, never zero.
- `compare(a, b, noise_floor=None) -> Comparison`: per measure a `Row(measure, diff, ci, verdict,
  n, missing)`; `diff` is the mean over tasks of mean(B) − mean(A); `ci` a 95% bootstrap interval
  (tasks, then each side's repeats; 2000 draws, seeded per measure, so deterministic). Raises
  `FingerprintMismatch(field)`: harness_tree must be constant within a set; model,
  harbor_version, machine equal across sets; same task set (`tasks`); same task_hash per task.
- Verdicts: `better`/`worse` when the interval lies beyond ± floor, `no difference` within it
  (inclusive), else `inconclusive`. `HIGHER_IS_BETTER = {pass, tests_passed, completed}`; every
  other measure is lower-is-better. A task with no value on one side is dropped for that measure.
- `Comparison.tasks`: `TaskPass(task, a_pass1, a_pass3, b_pass1, b_pass3)`; pass^3 is `"n/a"`
  unless a task has exactly 3 `pass` values.
- `render(comparison) -> str`: Markdown; measures table rows start `| <measure> |`.
- `main(argv) -> int`: `python3 bench/compare.py A.jsonl B.jsonl [--noise-floor F.json] --out R.md`;
  F.json maps measure → floor (absent: 0). Exit 0 writes the report; exit 2 refuses a mismatch
  (stderr names the field) and writes nothing. Bad input files raise (FU-3).
- Gotchas: the "not validated" line is WF-106's; the noise-floor cache is WF-103's (FU-2: WF-100
  builds records to this format).

## Context
The statistics of the benchmark (#91, FR-91-12, FR-91-13), runnable on their own: two files of
trial records in, a Markdown report out, with a verdict per measure against a noise floor.

## Acceptance criteria (approved)
Records are JSON Lines, one trial per line: `{"task", "repeat", "fingerprint": {"model",
"harness_tree", "task_hash", "harbor_version", "machine"}, "measures": {...}}`; a measure absent
or `null` is missing. `compare` is `bench/compare.py::compare(a, b, noise_floor=None) ->
Comparison`, `render(comparison) -> str` gives the Markdown, and the command is
`python3 bench/compare.py A.jsonl B.jsonl [--noise-floor F.json] --out REPORT.md`
(`main(argv) -> int`). Unless an AC says otherwise: 5 tasks t1..t5 × 3 repeats per set, A's
records carry harness_tree "tree-A" and B's "tree-B", all other fingerprint fields equal.
Rules the ACs rely on: a measure is lower-is-better except `pass`, `tests_passed` and
`completed`; the verdict bounds are inclusive; a task with no value of a measure on one side is
dropped from that measure and its trials count as missing; pass^3 is "n/a" for a task with other
than 3 values of `pass`.

### AC-01: Cost better than the noise floor is reported better
Given A's cost_usd is 2.00 and B's is 1.00 on every trial, and a cost_usd noise floor of 0.20
When `compare` runs
Then the cost_usd row has diff -1.00, ci (-1.00, -1.00), verdict "better", n 30 and missing 0
Seam: `bench.compare.compare`

### AC-02: Identical results have no difference
Given every trial of both sets has pass true, tests_passed 1.0, completed true, cost_usd 1.00, tokens 1000 and minutes 5.0, and no noise floor
When `compare` runs
Then each of the six rows has diff 0, ci (0, 0) and verdict "no difference"
Seam: `bench.compare.compare`

### AC-03: A difference on one noisy task is inconclusive
Given A's cost_usd is 1.00 on every trial, B equals A on t1..t4, B's t5 repeats cost 0.00, 1.00 and 8.00, and a cost_usd noise floor of 0.20
When `compare` runs
Then the cost_usd row has diff 0.40, ci lo <= 0.20 < ci hi, and verdict "inconclusive"
Seam: `bench.compare.compare`

### AC-04: Different fingerprints are refused, naming the field
Given two record files that differ as <difference>
When `main` runs with `--out REPORT.md` in an empty directory
Then it returns 2, its stderr contains "<field>", and REPORT.md does not exist
Examples:
| field          | difference                                  |
| model          | B's model differs                           |
| harbor_version | B's harbor_version differs                  |
| machine        | B's machine differs                         |
| task_hash      | B's task_hash for t3 differs                |
| tasks          | B has no records for t5                     |
| harness_tree   | A's harness_tree differs between two trials |
Seam: `bench.compare.main`

### AC-05: A missing measure is not zero
Given tokens is 1000 in every A trial and 900 in every B trial, except B's t1 repeat 1 has no tokens key and B's t2 repeat 2 has tokens null
When `compare` runs and the report is rendered
Then the tokens row has diff -100, n 28 and missing 2, and the report contains "2 missing"
Seam: `bench.compare.compare`, `bench.compare.render`

### AC-06: pass@1 and pass^3
Given on t1 A passes all 3 repeats and B passes repeats 1 and 3 but not 2
When `compare` runs and the report is rendered
Then the report's table with header "| task | A pass@1 | A pass^3 | B pass@1 | B pass^3 |" contains the line "| t1 | 1.00 | 1 | 0.67 | 0 |"
Seam: `bench.compare.compare`, `bench.compare.render`

### AC-07: The direction of a measure decides better or worse
Given A and B differ on every trial in <measure>: A <a>, B <b>, with no noise floor
When `compare` runs
Then the <measure> row has verdict "<verdict>"
Examples:
| measure      | a     | b     | verdict |
| pass         | true  | false | worse   |
| tests_passed | 0.50  | 1.00  | better  |
| cost_usd     | 1.00  | 3.00  | worse   |
Seam: `bench.compare.compare`

### AC-08: The command writes the same report twice
Given AC-03's records as two files and a noise-floor file {"cost_usd": 0.20}
When `python3 bench/compare.py A.jsonl B.jsonl --noise-floor F.json --out R1.md` and again with `--out R2.md` run as subprocesses
Then both exit 0, and R1.md and R2.md are byte-identical with the cost_usd verdict "inconclusive"
Seam: the command line, run with `subprocess`

## Impact Analysis
- Touches: new package `bench/` (`__init__.py`, `compare.py`), new `tests/test_bench_compare.py`,
  one REPO_TREE row in `tools/module_view.py`, regenerated `docs/architecture-implementation.md`.
- Riskiest: the bootstrap's determinism (a string seed per measure, so the result does not depend
  on measure order or on `PYTHONHASHSEED`); float equality in AC-01/02 (constant inputs give exact
  means); the direction table (AC-07); script mode, `python3 bench/compare.py`, which must not
  import through the `bench` package (AC-08).
- Blast radius: none outside the benchmark. Nothing imports `bench/`; the installed template is
  untouched (NFR-91-04). The only shared file is REPO_TREE, guarded by `test_module_view`.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | Python stdlib (`argparse`, `json`, `random`, `dataclasses`) | External package | stdlib | yes | proceed |
  | REPO_TREE in `tools/module_view.py` | Internal code | main | yes | proceed |

## Plan (by AC)
`bench/compare.py` is one self-contained module (stdlib only, no import of `template/` or
`tools/`), so it runs as a script and as `bench.compare`. Public: `compare`, `render`, `main`,
`Comparison` (`rows`, `tasks`, `row(name)`), `Row` (`measure, diff, ci, verdict, n, missing`),
`TaskPass` (`task, a_pass1, a_pass3, b_pass1, b_pass3`), `FingerprintMismatch(field)`.
Tests: `tests/test_bench_compare.py`, unittest, a `record(task, repeat, side, **measures)` helper
that can omit a key or set it to `None`, repo root inserted on `sys.path`.

- AC-01: `compare` builds per-task values per measure (bool → 0/1), diff = mean over tasks of
  mean(B) − mean(A); bootstrap 2000 draws, `random.Random(f"91:{measure}")`, tasks resampled
  then each side's repeats; 95% percentile interval; `_verdict(lo, hi, floor, higher)`.
  Test: cost_usd row diff −1.00, ci (−1, −1), better, n 30, missing 0.
- AC-02: inclusive bounds in `_verdict`. Test: six rows, diff 0, ci (0, 0), no difference.
- AC-03: same code. Test: cost_usd diff 0.40 (assertAlmostEqual), lo ≤ 0.20 < hi, inconclusive.
- AC-04: `_check_fingerprints(a, b)` in order: harness_tree constant within each set; model,
  harbor_version, machine equal across both; task sets equal ("tasks"); task_hash equal per task.
  `main` catches `FingerprintMismatch`, prints `compare: refused: fingerprints differ in <field>`
  to stderr, returns 2, writes nothing. Test: one subTest per Examples row, plus a positive check
  that tree-A vs tree-B is accepted (AC-01's data already covers it).
- AC-05: a value absent or `None` is skipped; a task with no value on one side is dropped for
  that measure; `n` = values used, `missing` = trials − n; `render` writes "<m> missing".
  Test: tokens diff −100, n 28, missing 2, "2 missing" in the report.
- AC-06: `TaskPass` per task from `pass` values; pass@1 = mean, pass^3 = 1/0 with exactly 3
  values, else "n/a"; `render` writes the table under the AC's header. Test: the exact line.
- AC-07: `HIGHER_IS_BETTER = {"pass", "tests_passed", "completed"}`. Test: three subTests.
- Report format (pinned by AC-05/06/08 tests): measures table header `| measure | B − A | 95% CI | verdict | trials | missing |`, one row per measure starting `| <measure> |` (bare name), verdict in its own cell; missing cell `<m> missing` or `none`; then the per-task table with AC-06's header.
- AC-08: `main(argv)`: positional A, B, `--noise-floor` (JSON object, measure → floor), `--out`
  (required); `if __name__ == "__main__": sys.exit(main())`. Test: two subprocess runs, exit 0,
  byte-equal files, cost_usd row says inconclusive.
- [x] REPO_TREE row `bench/` in `tools/module_view.py`, `docs/architecture-implementation.md`
  regenerated (with AC-01's GREEN commit, when `bench/` first becomes tracked); `module_view --check` exit 0.
- [x] REPO_TREE row `tests/` widened to name the benchmark's tests (architecture-reviewer, MINOR), same commit.
- [x] `bench/compare.py` stays Python 3.11-compatible: it runs in the repo gate (architecture-reviewer, uncertain).

## Progress
- [x] /ticket-load → branch `feat/96-bench-compare` from 2e70a6e; no dependencies
- [x] /ticket-normalize → ACs approved (A), guard armed, ticket synced to #96
- [x] RED → `h trace --expect red` exit 0, every failure an AssertionError; tdd-reviewer RED READY (3 non-blocking suggestions applied)
- [x] GREEN AC-01..AC-08 → commits 8166d94..HEAD, each one attempt
- [x] G0 `h trace WF-96` exit 0 · G0-scope `h scopecheck` exit 0 · G0b `h gate g0b` GREEN (80 + 471 tests OK)
- [x] G1: N/A (not configured)
- [x] G2: architecture-reviewer APPROVE (no findings); tdd-reviewer final NEEDS_REVISION (noise floor deletion-insensitive) → 5 test commits pin it, plus completed's direction, the dropped task, the no-pairs row and pass^3 n/a → re-run READY; `h gate full WF-96` G2: GREEN

## Current state
- Blockers: none. PR #113 waits for the human merge: merge pause `d5c37db8fac5` (resolve with `merged` after `h review finalize WF-96`). Reviewed 8ec2fd0, final head 68d2acf; review F-01 fixed 1d7d7ff, F-02 fixed 68d2acf; CI green.
- Decisions: G1 N/A (not configured), no proof routes: [runtime] is not configured; the unit tests at the seams are the proof (approved, pause 351a9ec5e93e).
- Decisions: `bench/compare.py` owns the trial-record format (schema, measure names, direction table); WF-100 builds records to it and imports from it rather than redefining it.
- Decisions: the "not validated" line of the report belongs to WF-106 (FR-91-14), not here.
- Decisions: README.md's layout table gets its `bench/` row as a follow-up (README is outside allowed_paths); recorded at /ticket-close.

## Do-NOT-redo

## Next steps
1. `/ticket-pr-review WF-96` on the open PR; after the merge, the chore PR with the ticket file, this handoff and the signals.

## Resume with
- `/ticket-run WF-96`

## Environment & constraints
- Test: `python3 -m unittest discover -s tests -q` · allowed_paths: `bench/**`, `tests/test_bench_compare.py`, `tools/module_view.py`, `docs/architecture-implementation.md` · stdlib only

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | architecture-reviewer plan MINOR 2: README.md's layout table, and AGENTS.md's WHAT section, do not name `bench/` | comment_on WF-107 | WF-107 |
| FU-2 | architecture-reviewer G2 uncertain: `bench/compare.py` owns the record format; WF-100 imports it, splitting a schema module out if it needs only the format | comment_on WF-100 | WF-100 |
| FU-3 | self-review: `main` gives a traceback on a missing file or bad JSON, not a message and an exit code | comment_on WF-101 | WF-101 |
| FU-4 | tdd-reviewer final, non-blocking: no golden bootstrap interval, the report's fingerprint line and the no-`pass` n/a are unpinned | drop: no AC requires them; the interval is pinned through AC-03 and AC-08's byte-identical runs | — |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-11T11:38:44+00:00 — tdd-reviewer <!-- agent-json:f0bb12428e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "B is $1.00 lower on every trial, so every per-task diff is -1.00 and the bootstrap interval is the single point [-1.00, -1.00]. The AC passes without ever exercising resampling. It is still a valid check of the 'better' rule.",
        "The Given says 'matching fingerprints' but does not say that harness_tree differs between A and B. If both sets share one harness_tree, an implementation that wrongly requires harness_tree to be equal across sets still passes."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Add to the Given: 'A's records carry harness_tree \"tree-A\" and B's carry \"tree-B\"'. Make the Then concrete: cost row diff == -1.00, ci == (-1.00, -1.00), verdict == \"better\", n == 30, missing == 0.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "It depends on the inclusive bound [-f, f] with f = 0. The plan states this rule, so the AC is deterministic. Name the concrete record values (for example pass true, cost_usd 1.00, tokens 1000, minutes 5.0 in every trial) so the measures listed are known."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Then: for each of pass, tests_passed, completed, cost_usd, tokens, minutes, the row has diff == 0, ci == (0, 0) and verdict == \"no difference\".",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "'Its 3 repeats spread over $8.00' has no concrete values to map to assertions.",
        "The verdict is decided by task resampling alone: the fifth task is absent from about 33% of resamples ((4/5)^5), so lo is about 0 whatever the repeat noise. The AC therefore does not show that repeats are resampled, and the title's 'noisy' is not what produces the outcome.",
        "Asserting only the verdict does not show which branch fired."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Given: A cost_usd = 1.00 on every trial; B equals A on t1..t4; B's t5 repeats are 0.00, 1.00, 8.00 (mean 3.00, diff +2.00, range 8.00); floor cost_usd = 0.20. Then: diff == 0.40, ci lo <= 0.20 < ci hi, verdict == \"inconclusive\".",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "'Non-zero' is weaker than the plan, which says main returns 2.",
        "'Its error names the field' does not name the channel. The plan says stderr.",
        "Only one of the plan's five fingerprint rules is exercised: model. Nothing tests harbor_version, machine, a per-task task_hash mismatch, mismatched task sets, a harness_tree that varies within one set, or the positive case where harness_tree differs between A and B and the comparison is accepted. Deleting any of those checks leaves every AC green."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Make it a Scenario Outline. Examples rows: model, harbor_version, machine, task_hash (one task), task set (B lacks t5), and harness_tree varying inside A. Then: main returns 2, stderr contains the field name, and REPORT.md does not exist in a fresh temp dir (absent before the call).",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The oracle 'equals the one computed without those 2 trials' is a differential check through compare itself. A concrete expected number is stronger.",
        "Which tasks the 2 missing trials fall in is not specified.",
        "Nothing defines the case where every repeat of a task on one side lacks the measure. The per-task mean is then undefined; say whether that task is dropped and how it is counted.",
        "The plan says absent or null is missing, but only absent is tested."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Given: tokens = 1000 in every A trial and 900 in every B trial, except t1 repeat 0 has no 'tokens' key and t2 repeat 1 has 'tokens': null. Then: the tokens row has diff == -100, n == 28, missing == 2, and render(comparison) contains '2 missing'. Add a spec line for the case where a task has no value on one side.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "It does not say which version (A or B) passes 2 of 3, or what the other version's values are. The per-task row carries both, so 'the row gives pass@1 = 0.67' cannot be mapped to one cell.",
        "The Markdown row format is not specified, which invites fragile '|'-splitting in RED. Pin either the exact rendered line or a structured field on Comparison.",
        "pass^3 is not defined when a task has fewer than 3 repeats (PRD FR-91-10 quick mode: 1 repeat) or when 'pass' is missing in a repeat."
      ],
      "route": "none",
      "route_plausible": true,
      "suggested_fix": "Given: task t1, where A passes 3/3 and B passes 2/3 (repeat 2 false). Then: comparison's per-task entry for t1 has B pass@1 == 2/3 and B pass^3 == 0, A 1.0 and 1. render() contains the exact line '| t1 | 1.00 | 1 | 0.67 | 0 |' (header order stated in the AC). Add one rule for repeats != 3 (for example pass^3 rendered 'n/a').",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No AC produces the 'worse' verdict, and none exercises a higher-is-better measure (pass, tests_passed, completed) with a non-zero difference. A sign flip in the direction table, or a verdict rule that ignores direction, passes all six ACs. Yet a known-bad run being 'worse' is the benchmark's validation criterion (FR-91-14).",
      "suggested_name": "test_lower_pass_rate_in_b_is_reported_worse (Given A passes 3/3 and B 0/3 on every task, floor 0: pass row verdict == \"worse\", ci hi < 0); plus test_higher_tests_passed_in_b_is_reported_better",
      "target": "bench/compare.py::compare (measure direction and the 'worse' verdict)"
    },
    {
      "blocking": true,
      "missing": "Only the model field is covered. The checks on harbor_version, machine, per-task task_hash, task-set equality and harness_tree constancy within a set, plus accepting a harness_tree that differs between A and B, are deletion-insensitive. See the AC-04 fix.",
      "suggested_name": "test_fingerprint_mismatch_names_field (one subTest per field); test_harness_tree_differing_between_sets_is_accepted",
      "target": "bench/compare.py fingerprint check (FingerprintMismatch)"
    },
    {
      "blocking": false,
      "missing": "The ticket assumes 'same records give the same report', but no AC asserts it.",
      "suggested_name": "test_same_records_render_identical_report (render(compare(a,b)) called twice is byte-equal, on AC-03's noisy data)",
      "target": "bench/compare.py::compare (fixed seed)"
    },
    {
      "blocking": false,
      "missing": "AC-04 calls main(argv) in-process. Nothing runs the documented command line, so a script-mode import failure (for example 'from bench import ...' with no repo root on sys.path) would go unnoticed. Note also that [ac] run sets PYTHONPATH=tests/../bin, which does not exist, so the test file must insert the repo root itself, as planned.",
      "suggested_name": "test_cli_writes_report_for_matching_sets (subprocess run of python3 bench/compare.py A B --out tmp/REPORT.md: exit 0, file exists)",
      "target": "python3 bench/compare.py (script entry)"
    },
    {
      "blocking": false,
      "missing": "The noise-floor file format and its parsing through main have no AC. AC-01 and AC-03 pass the floor to compare() directly.",
      "suggested_name": "test_cli_reads_noise_floor_file",
      "target": "bench/compare.py --noise-floor F.json"
    }
  ],
  "infrastructure": [
    {
      "notes": "Not required at plan. It belongs in tests/test_bench_compare.py itself, and it must be able to omit a key and set it to null separately (AC-05).",
      "requirement": "Record builder helper (task, repeat, fingerprint, measures) for building JSONL fixtures in tests/test_bench_compare.py",
      "status": "MISSING"
    },
    {
      "notes": "Scope-sweep hit confirmed. Both paths must be in allowed_paths. The project checklist /home/gmiki/GitHub/workflow/.harness/checklists/scope-sweep.md has no S-ids, so no item results are owed.",
      "requirement": "REPO_TREE row for bench/ in /home/gmiki/GitHub/workflow/tools/module_view.py:44 and a regenerated docs/architecture-implementation.md (checked by tests/test_module_view.py:308 and module_view --check at :771)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "[runtime] and [mutant] are commented out in /home/gmiki/GitHub/workflow/.harness/config.toml:68-77, so G1 is N/A. No AC declares a Proof line, which is consistent. The unittest tests against the public seams (compare, render, main) are the proof. No mocks are planned. Correctly, none are needed: stdlib only, no external boundary.",
      "requirement": "Proof routes",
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

### 2026-12-11T11:57:06+00:00 — architecture-reviewer <!-- agent-json:b7c51efd83 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005, next-layer imports): cannot be reached. bench/compare.py imports only the stdlib and nothing imports bench/. ADR-0005 (Decision, line 31) and ADR-0006 (Decision, lines 23-25) govern only `template/.harness/bin/`, so bench/ is outside both. Placing it as a top-level folder next to `tools/` does not deviate from either ADR.",
    "R-02 (nothing from private/): the plan's fixtures use generic labels (tree-A, tree-B, t1..t5). The machine field in test records should also stay a generic label, never a hostname, in line with FR-91-22 and NFR-91-09.",
    "R-03 (the guard never weakens silently): not touched. No change to Tier B, the scope rules or the hooks.",
    "ADR-0007 / NFR-91-04: aligned. The benchmark lives outside `template/` and the installed harness is unmodified (handoff Impact Analysis, lines 91-92). The verdict rule (inclusive ± floor, better/worse only when the interval excludes zero and goes beyond the floor) and the fingerprint fields checked match ADR-0007 lines 27-33 and FR-91-12/13."
  ],
  "findings": [
    {
      "dimension": "requirements-traceability",
      "evidence": "The REPO_TREE row for `tests/` says it holds the tests for 'the installer and `module_view`'. The plan adds tests/test_bench_compare.py, so this row becomes inaccurate. It is also rendered into docs/architecture-implementation.md, which makes the generated implementation view inaccurate too. The plan only adds a `bench/` row.",
      "location": "/home/gmiki/GitHub/workflow/tools/module_view.py:52",
      "remediation": "In the same commit that adds the `bench/` row, widen the `tests/` description so it covers the benchmark's tests. Both files are already in allowed_paths.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "README.md has a repository layout table (lines 112-119) that lists every top-level folder, and REPO_TREE calls it 'the repository layout' (module_view.py:58). The plan adds a new top-level `bench/` but does not update this table. README.md is not in allowed_paths, so the hand-written layout table will stop matching the generated implementation view.",
      "location": "/home/gmiki/GitHub/workflow/README.md:112",
      "remediation": "Do one of two things: amend allowed_paths to include README.md and add a `bench/` row to the layout table, or record a follow-up in the handoff's Follow-ups table so the drift is tracked.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "allowed_paths was not handed in at invocation. I read it from /home/gmiki/GitHub/workflow/work/tickets/WF-96.md:11 (bench/**, tests/test_bench_compare.py, tools/module_view.py, docs/architecture-implementation.md). Every file the plan touches is inside it.",
    "Python version: NFR-91-07 sets Python 3.12+ for the benchmark host, but tests/test_bench_compare.py runs in this repository's full local gate (AGENTS.md: stdlib Python 3.11+). bench/compare.py therefore has to stay 3.11-compatible, or the repo gate fails on a 3.11 interpreter. The plan does not say which version it targets.",
    "FR-91-14 requires every report to say 'not validated' until the known-bad separation holds. WF-96 traces only FR-91-12/13, and its Scope 'Out' list (WF-96.md:38-39) does not name which ticket owns this statement in the report that render() produces. Confirm that a later ticket owns it, so that render() does not need a second structural change without an owner.",
    "Nothing governs the internal structure of bench/: no ADR, and module_view does not check it. That is fine while it is one self-contained module. Once the driver, the simulated human and the fake reviewer (NFR-91-04) join bench/, an import rule or an ADR amendment may be needed. ADR-0007 decides the method, not the code layout.",
    "compare.py becomes the de facto owner of the trial-record format (JSON Lines schema, measure names, the direction table). WF-100 will produce these records. The plan does not say whether the format is defined once (in compare.py or a schema) and shared, or duplicated in WF-100. That needs a decision before WF-100."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T11:59:49+00:00 — tdd-reviewer <!-- agent-json:b81d4bab42 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Weak observation, not a helper defect. `assertIn(field, err.getvalue())` also passes when stderr names every fingerprint key. For example, a refusal that dumps both fingerprint dicts on any mismatch would pass the model, harbor_version, machine, task_hash and harness_tree rows without identifying the field that differs. Only the `tasks` row would catch it. Suggest also checking that the other fingerprint field names do not appear in stderr, so the test proves the named field is the one that differs.",
      "suggested_name": "test_a_fingerprint_difference_is_refused_naming_the_field (strengthen: assertNotIn for the other example fields)",
      "target": "/home/gmiki/GitHub/workflow/tests/test_bench_compare_ac04.py:66"
    },
    {
      "blocking": false,
      "missing": "The test fixes a report format that no AC states. It looks for one line starting with `| cost_usd |` and containing the cell `| inconclusive |`. The approved Gherkin fixes only the AC-06 per-task header. A GREEN render that formats the measure cell differently (for example `| `cost_usd` |`) would fail AC-08 even though its behaviour is right. That costs an attempt. Either record the measures-table row format (`| <measure> | ... | <verdict> |`) in the handoff plan before GREEN, or let the render conform to it deliberately. AC-05's `\"2 missing\"` check is free-text and fine.",
      "suggested_name": "test_two_runs_of_the_command_write_byte_identical_reports (document the row format it assumes)",
      "target": "/home/gmiki/GitHub/workflow/tests/test_bench_compare_ac08.py:34-36"
    },
    {
      "blocking": false,
      "missing": "AC-02 says 'each of the six rows'. The test loops over the six expected measures and does not check that exactly these six rows exist. This is acceptable under the Gherkin and is only noted. An optional `assertEqual({r.measure for r in comparison.rows}, set(MEASURES))` would pin it.",
      "suggested_name": "test_every_measure_of_identical_sets_has_no_difference",
      "target": "/home/gmiki/GitHub/workflow/tests/test_bench_compare_ac02.py:16"
    }
  ],
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_support.py:19-26. `record` builds a new fingerprint dict for each record, so the AC-04 mutations do not leak between records or subtests. `write_jsonl` uses json.dumps, a structured format.",
      "requirement": "record builder that can omit a key (OMIT) and set it to null separately (AC-05)",
      "status": "EXISTS"
    },
    {
      "notes": "test_bench_compare_ac01..ac08.py each carry exactly one tag, @ac(WF-96:AC-NN). This matches the [ac] tag pattern in /home/gmiki/GitHub/workflow/.harness/config.toml:31. Tests run from tests/ through the [ac] run cd, and the bench_support sys.path insert (tests/bench_support.py:10-14) makes `bench` importable without relying on PYTHONPATH.",
      "requirement": "one AC per test file ([ac] run runs whole files)",
      "status": "EXISTS"
    },
    {
      "notes": "Two per-ac-files scope amendments are recorded (/home/gmiki/GitHub/workflow/work/signals/signals.jsonl:11-12; handoff /home/gmiki/GitHub/workflow/work/handoffs/harness/WF-96-bench-compare.md:333-334). However, the ticket frontmatter /home/gmiki/GitHub/workflow/work/tickets/WF-96.md:11 still lists only tests/test_bench_compare.py, and the handoff plan (lines 85, 104, 146, 152) still names the single file. Before close, check that h scopecheck reads the amended globs. This does not block RED.",
      "requirement": "scope for the split test files",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": [
    "I checked each fixture against its AC's Given and found them consistent. AC-03: the t5 mean of B is 3.00 against A's 1.00, so the task diff is 2.00 and the mean over 5 tasks is 0.40, as the test asserts. AC-05: B's t1 and t2 keep 2 values each, so neither task is dropped; n = 30 - 2 = 28 and the diff is -100. AC-06: B fails only t1 repeat 2. AC-04 harness_tree: A's a[4] (t2 repeat 2) gets tree-A2, while B's expected tree-B difference is kept, so the test separates a difference within one side from the A/B variable.",
    "Exact-equality assertions on ci and diff for constant inputs (AC-01 (-1.0, -1.0), AC-02 (0, 0), AC-05 -100) are safe: means and percentiles of identical floats are exact. AC-03 uses assertAlmostEqual, as it should.",
    "Every Then is observed from outside the mechanism: report absence through the filesystem (ac04:59,67), stderr captured, and byte identity across two separate subprocesses, which exposes nondeterminism from a hash seed or an unfixed bootstrap seed (ac08:25-33).",
    "The interface the tests expect matches the skeleton /home/gmiki/GitHub/workflow/bench/compare.py: compare(a, b, noise_floor=None), render, main(argv), and Row fields measure/diff/ci/verdict/n/missing. The tests construct no TaskPass directly. GREEN caveat, not a test defect: AC-08 runs bench/compare.py as a script, so sys.path[0] is bench/, and any `from bench import ...` inside compare.py will fail there.",
    "Nothing in the tests needs more than Python 3.11."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-11T12:03:41+00:00 — architecture-reviewer <!-- agent-json:f3b5931d72 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005, next-layer imports) cannot be reached by this change. /home/gmiki/GitHub/workflow/bench/compare.py:13-18 imports only the stdlib, and bench/ sits outside template/.harness/bin/, the only code that ADR-0005 and ADR-0006 govern. The one importer is tests/bench_support.py:10-14, which puts the repo root on sys.path and then imports `bench.compare`. The direction is test to code.",
    "R-02 (nothing from private/, nothing naming the source project): the fixtures use generic labels only (/home/gmiki/GitHub/workflow/tests/bench_support.py:18: model-x, 0.0-test, bench-label-1; tree-A/tree-B; t1..t5). The machine label is not a hostname, consistent with ADR-0007's rule that committed data is scanned for personal paths.",
    "R-03 (guard never weakens silently): not touched. The diff changes no Tier B entry, scope rule or hook.",
    "ADR-0007 alignment. Verdict rule: /home/gmiki/GitHub/workflow/bench/compare.py:91-97 says better or worse only when the interval lies beyond the floor (with floor 0, the interval must exclude zero) and gives no difference within ± the floor, inclusive. Interval: a paired per-task bootstrap that resamples tasks and then repeats (:75-88), with a seed per measure for determinism. Fingerprint refusal covers model, harbor_version and machine across the sets, harness_tree constant within each set, the task set, and task_hash per task (:126-141). The benchmark lives outside template/, so the installed harness is unmodified. NFR-91-04 holds.",
    "Plan-phase MINOR findings. (1) The tests/ row is widened in /home/gmiki/GitHub/workflow/tools/module_view.py:52-53, and the generated /home/gmiki/GitHub/workflow/docs/architecture-implementation.md:19-20 shows the change, so this one is resolved. (2) The README.md layout row for bench/ is still open. The handoff says it will be recorded at /ticket-close (/home/gmiki/GitHub/workflow/work/handoffs/harness/WF-96-bench-compare.md:146), but the Follow-ups table (:159-161) is still empty."
  ],
  "findings": [],
  "uncertain": [
    "allowed_paths: the ticket frontmatter at /home/gmiki/GitHub/workflow/work/tickets/WF-96.md:11 still lists only tests/test_bench_compare.py. The per-AC test files and tests/bench_support.py are allowed only through the amendments recorded in the handoff (:395-397). Every changed file named in the invocation falls inside the amended list. I could not run git, so I did not check the actual changed-file list against it; `h scopecheck` passing at G0-scope (handoff :138) is the stronger evidence.",
    "Record-format ownership: the handoff decision (:144) makes bench/compare.py the owner of the trial-record schema, the measure names and the direction table (compare.py:20-24), and WF-100 is to import from it. That is coherent for now. If WF-100 imports a module that also holds the statistics, rendering and CLI (compare.py:61-199) just to get the schema, split the schema into its own bench/ module at that point. Otherwise compare.py starts to accrete responsibilities.",
    "Structure inside bench/: no ADR or module_view rule governs bench/. That is fine while it is a single self-contained module. Once the driver, the simulated human and the fake reviewer (ADR-0007) are added, an import rule or an ADR amendment will likely be needed.",
    "FR-91-14 ('not validated' in every report): the handoff assigns it to WF-106 (:145). render() (compare.py:162-178) will need a second structural change when that ticket lands. The owner is recorded, so this is not a finding.",
    "Untracked bench/__pycache__/*.pyc files exist in the working tree. I did not check whether .gitignore covers them in bench/. If it does not, module_view's tracked-entry check and the commit are still unaffected as long as they stay uncommitted."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-11T12:04:55+00:00 — tdd-reviewer <!-- agent-json:748ba51d6f -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: test_bench_compare_ac01, test_bench_compare_ac03 and test_bench_compare_ac08 all stay green if the noise floor is ignored, i.e. :154 replaced with 0.0 or :193 replaced with floor = None. AC-01 has ci (-1.00, -1.00), and with that ci the verdict is 'better' at floor 0 as well as at 0.20. In AC-03, every iteration that draws no t5 gives exactly 0, and those iterations are about 33% of the draws. So ci lo <= 0 < hi, and the verdict is 'inconclusive' at floor 0 as well as at 0.20. No test has a ci that sits inside a non-zero floor, so the noise-floor input to compare() and the --noise-floor flag of the command have no effect on any test.",
      "suggested_name": "test_a_difference_within_the_floor_is_no_difference_and_beyond_it_better (A cost 1.00, B 0.90 on every trial: floor {cost_usd: 0.20} gives 'no difference', no floor gives 'better'), plus test_the_command_applies_the_noise_floor_file (the same data through main with and without --noise-floor). The command test goes in the AC-08 file and the in-process test in the AC-01 or AC-03 file, so both carry an existing tag.",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:154 (floors.get(m, 0.0)) and :193 (--noise-floor load in main)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test fails if \"completed\" is removed from HIGHER_IS_BETTER, which turns it into a lower-is-better measure. AC-07 only exercises pass, tests_passed and cost_usd. AC-02's completed row is identical on both sides, so its verdict is 'no difference' in either direction.",
      "suggested_name": "test_completed_dropping_is_worse (an extra AC-07 example row: completed true -> false gives 'worse')",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:23 (\"completed\" in HIGHER_IS_BETTER)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test has a task that has no value of a measure on one side. A union in place of the intersection passes every test. Deleting the `if not pairs` guard also passes every test, even though without it a measure that is null on every trial of one side raises ZeroDivisionError. The Description rule 'a task with no value on one side is dropped and its trials count as missing' is pinned by no test. The 'n/a' rendering of diff and ci at :159 and :172 is not pinned either.",
      "suggested_name": "test_a_task_missing_on_one_side_is_dropped_and_counted (B has no tokens for any t1 repeat: n 24, missing 6), test_a_measure_missing_on_one_side_is_inconclusive_with_na",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:102 (tasks = set(va) & set(vb)) and :106-107 (no-pairs row)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: replacing :117 with int(all(values)) for every length passes every test, and so does making :116 return (0.0, 0). AC-06 only has 3 repeats per task and only checks the t1 line. The Description rule 'pass^3 is n/a for a task with other than 3 values of pass' is pinned by no test. The :115 guard is pinned only incidentally: the measures in AC-01 have no pass, so _mean(None) would raise.",
      "suggested_name": "test_pass_cubed_is_na_for_a_task_with_two_pass_values",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:117 (len(values) == 3 -> else \"n/a\") and :115-116 (no pass values)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: by reasoning on AC-03's data, both of these variants still give lo <= 0.20 < hi and the verdict 'inconclusive'. Dropping the repeat resampling (using the means of the task's values) gives about [0.00, 1.20]. Dropping the task resampling (using every task once) gives about [-0.20, 1.40]. So the 'tasks, then repeats' bootstrap the Description asks for is not pinned. Collapsing the interval to (diff, diff) is caught by AC-03, and swapping the sign of B - A is caught by AC-01.",
      "suggested_name": "test_bootstrap_interval_for_ac03_data_is_pinned (golden ci at 2 decimals under the fixed seed)",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:84 (two-level resampling: tasks, then each side's repeats)"
    },
    {
      "blocking": false,
      "missing": "probably sensitive, not proven (I did not run anything): an unseeded RNG should change ci hi in the AC-03 report at 2 decimals between the two subprocess runs, because the 97.5% quantile falls among many small atoms. The AC-08 test would then fail. If that tail lands on the same atom by chance, the test stays green. A golden ci (see the previous entry) would make this certain.",
      "suggested_name": "test_bootstrap_interval_for_ac03_data_is_pinned",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:77 (seeded random.Random)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test reads the report's 'A `tree-A` · B `tree-B` · model …' line, so deleting it, or the Comparison.fingerprint field, passes every test. The same is true of the 'none' text at :173 and the sort orders at :64, :123 and :151. None of these is required by an AC.",
      "suggested_name": "test_report_names_both_trees_and_the_shared_fingerprint",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:152-153, :166-168 (fingerprint summary line of the report)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: `from bench import compare` still resolves as a namespace package without __init__.py, so deleting the file passes every test. It only holds a docstring; recorded for completeness.",
      "suggested_name": null,
      "target": "/home/gmiki/GitHub/workflow/bench/__init__.py"
    }
  ],
  "deletion_map": {
    "pinned": [
      "compare.py:66-67 null/absent skipped (AC-05: n 28, missing 2, diff -100; deleting the None check raises on null)",
      "compare.py:93-94 better/worse in all four direction x sign cases (AC-01 lower cost better, AC-07 pass worse, tests_passed better, cost worse)",
      "compare.py:93 strict '>' and :95 inclusive '<=' at floor 0 (AC-02: lo = hi = 0 must give 'no difference')",
      "compare.py:97 inconclusive fallthrough (AC-03)",
      "compare.py:104-105 n and missing (AC-01 30/0, AC-05 28/2)",
      "compare.py:108 diff B - A (AC-01 -1.00, AC-03 0.40). Mean of per-task differences versus a pooled mean is not distinguished, because all tasks have equal counts",
      "compare.py:109 interval comes from the bootstrap, not the point estimate (AC-03 lo <= 0.20)",
      "compare.py:117 pass@1 0.67 and pass^3 1/0 (AC-06)",
      "compare.py:128-141 every fingerprint branch, each naming only its own field (AC-04, six examples, with assertNotIn on the other names)",
      "compare.py:150 noise_floor None accepted (AC-02, AC-07)",
      "compare.py:173 'N missing' text (AC-05)",
      "compare.py:175 pass table header (AC-06)",
      "compare.py:195-197 exit 2 with no report written (AC-04)",
      "compare.py:198-199 report written, exit 0 (AC-08)",
      "compare.py:202-203 script entry (AC-08 subprocess)",
      "tools/module_view.py:52-54 REPO_TREE rows (checked by `module_view.py --check` in the gate)"
    ],
    "unpinned": [
      "compare.py:154 and :193 noise floor (blocking, see coverage_gaps)",
      "compare.py:23 completed direction",
      "compare.py:102 and :106-107 task drop and no-pairs row",
      "compare.py:115-117 pass^3 n/a and no-pass n/a values",
      "compare.py:84 two-level resampling structure",
      "compare.py:152-153 and :166-168 fingerprint summary line; 'none' text; sort orders",
      "bench/__init__.py"
    ]
  },
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_support.py. It is not collected by unittest, and row() fails the test with an assertion when a row is missing. Each AC has its own file (test_bench_compare_ac01..08.py), each with one @ac(WF-96:AC-NN) tag that matches [ac] tag in .harness/config.toml.",
      "requirement": "trial-record fixtures (record, record_set, noisy_cost_sets, write_jsonl, row)",
      "status": "EXISTS"
    },
    {
      "notes": "No numeric floor is declared in AGENTS.md or the gate command, so this change cannot lower one.",
      "requirement": "coverage floor",
      "status": "EXISTS"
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

### 2026-12-11T12:06:03+00:00 — tdd-reviewer <!-- agent-json:f91505aa08 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive (carried over, deliberately not addressed): no golden interval. Dropping either resampling level still gives 'inconclusive' on AC-03's data. The seed is only probably pinned, through AC-08's byte-identical reports.",
      "suggested_name": "test_bootstrap_interval_for_ac03_data_is_pinned",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:84 (two-level resampling: tasks, then each side's repeats) and :77 (seeded RNG)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive (carried over, deliberately not addressed): no test reads the report's 'A `tree-A` · B `tree-B` · model …' line. No AC requires it.",
      "suggested_name": "test_report_names_both_trees_and_the_shared_fingerprint",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:152-153, :166-168 (fingerprint summary line), :173 'none' text"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: if :116 returns (0.0, 0) for a side with no pass values, every test stays green. No test renders a task that has no pass value on one side. The new AC-06 test covers the length-2 case only, which pins :117.",
      "suggested_name": "test_pass_rates_are_na_for_a_task_with_no_pass_values",
      "target": "/home/gmiki/GitHub/workflow/bench/compare.py:115-116 (no pass values -> (None, 'n/a'))"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive (carried over, deliberately not addressed): the file holds only a docstring, and the import resolves as a namespace package without it.",
      "suggested_name": null,
      "target": "/home/gmiki/GitHub/workflow/bench/__init__.py"
    }
  ],
  "deletion_answer_for_previous_blocking_gap": {
    "compare.py:154 floors.get(m, 0.0) replaced with 0.0": "test_bench_compare_ac01.py:20-28 fails. On every trial A is 1.00 and B is 0.90, so ci is about (-0.10, -0.10). With floor 0.20, :95 gives 'no difference'. If the floor is ignored (floor 0), :93 hi < 0 gives 'better', and the assertion at :28 expects ('no difference', 'better').",
    "compare.py:193 floor = None (the --noise-floor file ignored)": "test_bench_compare_ac08.py:38-53 fails. The RF.md run would also say 'better', and :53 expects ['better', 'no difference']. The verdict is parsed at :51 with split('|')[4], which is safe because no field of the cost_usd row (measure, diff, '[lo, hi]' ci, verdict) can contain '|'.",
    "result": "resolved, now pinned"
  },
  "infrastructure": [
    {
      "notes": "/home/gmiki/GitHub/workflow/tests/bench_support.py. The new tests use the same helpers, the AC-08 test runs in a TemporaryDirectory (hermetic), and each test file carries the tag of one AC only.",
      "requirement": "trial-record fixtures (record, record_set, noisy_cost_sets, write_jsonl, row)",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "Verified by reading /home/gmiki/GitHub/workflow/bench/compare.py and the test files; I had no shell, so I did not run anything myself. The caller reports that `h trace WF-96` exits 0.",
  "previously_non_blocking_now_pinned": [
    "compare.py:23 'completed' in HIGHER_IS_BETTER: test_bench_compare_ac07.py:9 (true->false must be 'worse'; without the entry it would be 'better')",
    "compare.py:102 intersection: test_bench_compare_ac05.py:29-36 (a union raises KeyError on t1; n 24, missing 6)",
    "compare.py:106-107 no-pairs guard: test_bench_compare_ac05.py:38-45 (deleting it raises ZeroDivisionError; diff/ci None, inconclusive, 0, 30)",
    "compare.py:117 len == 3 check: test_bench_compare_ac06.py:22-29 (int(all(...)) would render 1 instead of n/a)"
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## allowed_paths amendments
- `tests/test_bench_compare_ac*.py` [break per-ac-files] — ac-red requires at most one AC per test file ([ac] run runs whole files); the approved single test file becomes one file per AC plus a shared fixture module _(requested by main session at 2026-12-11T11:57:37+00:00)_
- `tests/bench_support.py` [break per-ac-files] — ac-red requires at most one AC per test file ([ac] run runs whole files); the approved single test file becomes one file per AC plus a shared fixture module _(requested by main session at 2026-12-11T11:57:37+00:00)_

## Post-mortem
### What went wrong
- The ticket's scope named one test file, but `/ac-red` requires one AC per file: one amendment (break `per-ac-files`) before RED.
- The draft ACs needed a full revision round (tdd-reviewer NEEDS_REVISION): vague Givens, a missing "worse" case, one fingerprint field of six.
- At G2 the noise floor was deletion-insensitive: AC-01's interval was a point and AC-03 was inconclusive with or without a floor. 5 test commits fixed it.
- The first GREEN commit (8166d94) lacks the session's co-author lines.
### Finding files
- Nothing hard: a new package. The one non-obvious reach was REPO_TREE in `tools/module_view.py`, which must list every new top-level entry.
### Missing automated checks
- Nothing checks that a noise-floor (or any optional) input changes some test's outcome; only the reviewer's deletion question caught it.
### Standards
- `h ticket validate` accepts Scenario-Outline-style ACs with an Examples table; used in AC-04 and AC-07.
### Expensive calls
- G0b and the full gate rerun the repo suite (~45 s) and the selftest (~17 s) each; acceptable.
### Instructions that changed nothing
- None noted.
### Missing information
- `ticket-generator` writes scope as prose, then `/ticket-normalize` writes a single test file glob; the per-AC file rule of `/ac-red` is not visible at normalize time.
### Memory queue
- benchmark-plan.md: WF-96 done (PR pending); `bench/compare.py` owns the trial-record format, WF-100 builds to it.

