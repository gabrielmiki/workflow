# WF-103: Benchmark: the noise floor, cached per base ref

## Consumer Summary
- **A run first needs the base's noise floor.** `python3 bench/ab.py <base> <head> --level quick|full [--floors DIR]`: without a stored
  floor the base runs against itself first (the same tasks, repeats, caps and run cap), so the first run against a base costs about
  twice. The floor is stored in `<results>/floors/` (or `--floors`) and reused while its key matches.
- **The key** (`bench/floor.py` `key`): base commit, model, Harbor version, machine label, the level's task hashes, repeats, trial cap, and
  `setup`, a hash of every `.py` of `bench/` but `ab.py` and `budget.py`. Any edit there, a comment too, needs a new floor.
- **Entry**: `{"key", "computed_at", "pairs", "floor": {measure: number | null}}`. A measure's floor is the largest absolute end of its
  interval over the floor run.
- **Verdicts**: `compare.compare(a, b, noise_floor)`: a null floor, or fewer than two values on a side (`Row.enough`), gives `inconclusive`;
  a measure absent from the dict still has floor 0. One task at quick never gives a verdict: today's suite has one.
- **Report**: `## Noise floor` after the comparison, one `- <measure>: <floor>` line each, and why a floor was not stored.
- **Gotchas**: an edit in `ab.py` to the call of a model trial needs the stored floors deleted by hand. A/B trials of another model or
  task hash than the key exit 2. In tests, `bench_ab_support.run` plants a floor of zeros; `w.plant = False` turns that off.

## Context
Issue #103. PRD `work/prd/91-benchmark-v0.md`: FR-91-11 (and FR-91-01's order, FR-91-13's verdicts, FR-91-15's caps).
Depends on WF-101 (merged, 87f9bd5); builds on WF-102 (9cb74de). One comment on the issue adds to it (WF-126 FU-2):
the cache key needs the price table and the trial's own setup, and one trial a side must give no verdict.

What the code does today: `compare.compare` takes `noise_floor` (measure → floor, absent = 0), but `ab.py` passes none, so
every floor is 0. The first real quick run compared two copies of one harness and reported "better" and "worse".

Measured first: `evidence/WF-103/task-hash.txt`: the free smoke trials report the same task hash as the paid trials, so the
whole key is known before anything is spent.

## Terms
- **Floor run**: the base against itself. The level's own tasks, repeats and schedule, both sides at the base's commit, through the
  same code as the A/B trials (caps, retry, errors). Folders `jobs/floor-<NN>-<a|b>-<task>-r<k>[-retry]`, records
  `floor/<a|b>/records.jsonl`. Its printed lines and its labels in the report start with `floor `.
- **A measure's floor**: the largest absolute end of the interval `compare.compare` gives for it over the floor run:
  `max(|lo|, |hi|)`. A verdict then needs a difference beyond what the same version showed against itself. `null` when there is no pair
  to compare, or fewer than two values on a side (AC-07's rule).
- **Key**: base commit, model, Harbor version, machine label, `{task: hash}` of the level's tasks, repeats, trial cap, and `setup`: one
  sha256 over the names and bytes of every `.py` of this checkout's `bench/` and `bench/harbor_agents/`, except `ab.py` and `budget.py`
  (they decide which trials run, not what happens in one). A new file counts by itself. The price table is in `usage.py`. The auth mode
  is not in the key: the same model answers.
- **A task's hash**: `task_checksum` of its smoke trials' `result.json`, read by `floor.py` from the run's own `jobs/smoke/`. It is known
  only when all four are there and agree.
- **Cache**: `<floors>/<base sha7>-<first 12 of the key's sha256>.json`, with `--floors DIR` (default `<results>/floors`):
  `{"key": {…}, "computed_at": "<UTC, YYYY-MM-DDTHH:MM:SSZ>", "pairs": <int>, "floor": {<every name of record.MEASURES>: number | null}}`.
  `pairs` is the number of (task, repeat) pairs it rests on.
- **Complete floor run**: every trial started, no retry was refused by the run cap, and every task kept at least one pair.

## Acceptance criteria (approved 2026-12-13, pause fa0495de582c, option A; revision 3)
Seam: `bench.ab.main` in-process with the fake Harbor; also `bench.compare.compare` and `compare.main` (AC-06, AC-07) and `bench.floor.setup`
(AC-03; it takes the folder to hash, by default this checkout's `bench/`). No AC needs Docker, a model or money. Proof routes: none, `[runtime]` is not configured. "Calls" are model calls; smoke's go on.

### AC-01: No cache: the floor is computed and stored
Given no cached floor for base v1.0
When the command runs at level quick or full
Then the base runs against itself before the first A/B trial, and the floor is stored under its key
| case | outcome |
|---|---|
| quick, tasks t1 and t2; the first four calls cost 0.50, 0.90, 0.30, 0.50 (t1 a, t1 b, t2 b, t2 a) | 4 floor calls, all at the base's commit with the run's model, auth and trial cap, then 4 A/B calls; the stored `cost_usd` floor is 0.40 (interval [-0.20, 0.40]) and `pairs` is 2 |
| the stored key | equals the eight fields of Terms, each recomputed by the test; `setup` is `floor.setup()` of this checkout, not of `root` |
| full, 2 tasks | 12 floor calls, then 12 A/B calls; `pairs` is 6 |
| smoke | no floor call, no cache file |
| an interrupt during the first A/B call | the cache file is there |
| an interrupt during the floor run | no cache file |
| `<floors>` is a regular file | one warning on stderr (the write's; the read says nothing); the floor is used; exit 0 |
| a token value, or a known token format, in the machine label or in a task's hash | nothing is stored (the scrub would change the entry); one warning that does not repeat it; the floor is used; the report says `not stored: it holds a credential`; exit 0 |
| a known token format in the base's ref name | stored, no warning; it is in no file under `<floors>` |
| no `--floors` | the file is under `<results>/floors` |

### AC-02: A matching cache is reused
Given a cached floor for the base with a matching key
When the command runs
Then no floor call is made and the cached floor is used
| case | outcome |
|---|---|
| the same command twice | the second makes 4 calls, all A/B, and prints nothing about the floor on stdout; the file's bytes are unchanged; the report says `cached` and the date it was computed |
| another head; another auth mode; another run cap; quick, with a changed hash of t3 (outside the level) | reused |
| another name for the same base commit | reused; the report prints the name given now |

### AC-03: A changed key recomputes the floor
Given a cached floor whose key differs in one field
When the command runs
Then the floor is recomputed and stored beside the old one, whose bytes are unchanged
| changed | how the test changes it |
|---|---|
| model; machine; trial cap | the flag |
| Harbor version; the hash of a task of the level | the fake Harbor's answer |
| repeats; tasks | quick then full over the same two tasks; full, with t3 added to t1 and t2 |
| the base's commit | a new commit on the same branch name |
| `setup` | a copy of `bench/`: one byte in each of its files in turn changes it, a new file changes it, `ab.py` and `budget.py` do not |
| a task's hash is not known (missing, or smoke's trials disagree) | no entry is read; the floor is computed, used and not stored |
| the floor run's records carry another model or task hash than the key | used, not stored |

### AC-04: A corrupted cache is ignored
Given a cache file that cannot be read
When the command runs
Then it warns on stderr, naming the file and why but never its content, recomputes the floor and replaces the file
Examples: truncated JSON; not UTF-8; not an object; nested 100,000 deep; a floor that is negative, NaN, infinite, 10**400, a bool or a
string; a measure left out; `computed_at` missing or not in its format; `pairs` missing, negative or a bool; another key inside; a folder in its
place (then the write fails too: a second warning). A planted link is never followed: a warning, the link's target keeps its bytes, and the
path is a regular file afterwards.

### AC-05: The comparison uses the floor
Given a cached cost floor of $0.50 and a cost difference whose interval is -$0.40 to -$0.10
When the report is written
Then the cost verdict is "no difference"
With a cached floor of 0.05 the same trials say "better". Trials: t1 0.50/0.10, t2 0.50/0.40.

The report has this section after the comparison (or after the header when there is no pair to compare), before `## Capped trials`:

    ## Noise floor
    v1.0 (81c0fc0) against itself: 2 pairs, cached, computed 2026-12-13T10:28:33Z.

    - pass: 0.00
    - cost_usd: 0.50
    - minutes_g1: n/a

One line per measure, in `record.MEASURES` order, two decimals. The other forms of the first line: `0 pairs`, `1 pair`; `computed in this run` instead of
`cached, computed <date>`; and after `computed in this run`, `, not stored: <reason>`, the first that applies of five
fixed reasons: `the floor run is incomplete`, `a task's hash is not known`, `it holds a credential`, `its trials do not match the key`,
`it could not be written`.

### AC-06: Without a floor there is no verdict
Given a measure whose floor is null
When the report is written
Then its verdict is "inconclusive", and its difference and interval are still given
| case | outcome |
|---|---|
| `pass` missing in every floor trial (no verifier reward), present in the A/B trials | `pass` inconclusive; the others keep their verdicts; stored |
| full: a floor trial is an error twice, its task has other pairs | the pair is left out, `pairs` is one less; listed under `## Errors` as `floor t1 r1 a: …`; stored |
| quick: the same, so the task has no pair left | used, not stored |
| a floor trial never starts, or its retry is refused: the run cap | not stored; no A/B call; no comparison table; `## Not started` lists the floor's trials, then the A/B's; exit 0 |
| every floor trial ends and no A/B trial fits (quick, four floor trials at $5) | **stored**; no A/B call; exit 0; the same command again goes straight to the A/B trials |
| the floor run's spend | counts in the run cap |
| a floor trial stopped at its cap | a result, kept; listed under `## Capped trials` as `floor t1 r1 a: cost` |
| the floor run's two sides cannot be compared (two models) | exit 2, `ab: refused: the noise floor: …`; nothing stored, no A/B call, no report |
| `compare.compare(…, noise_floor={"cost_usd": None})`, and the command with a null in the file | inconclusive; a measure absent from the dict still has floor 0 (WF-96) |

### AC-07: One trial a side gives no verdict
Given a measure with fewer than two values on a side, counting only the tasks both sides have
When the two sets are compared
Then its verdict is "inconclusive", whatever the difference and the floor; its difference and interval are still given when both sides have a value
| values | verdict |
|---|---|
| one task, 1 against 1 | inconclusive |
| one task, 1 against 2 | inconclusive |
| two tasks, 1 each, one of the four missing | inconclusive |
| one task, 2 against 2; two tasks, 1 each | as before |
Today's suite has one task, so a quick run gives no verdict until #104 and #105 add tasks.

## allowed_paths (approved)
- `bench/floor.py` (new): the key, the cache file, the floor from a comparison, its section
- `bench/ab.py`: `--floors`, the floor run, the report
- `bench/compare.py`: a null floor, fewer than two values on a side
- `tests/test_bench_floor_ac*.py`, `tests/bench_floor_support.py` (new)
- `tests/fake_harbor.py`: `task_checksum` (by default from the task's name; a plan entry can replace it), the version it prints
- `tests/bench_ab_support.py`: `argv` passes `--floors` to a folder outside the results; `run` plants a floor of zeros there (and nothing for a command line it can build no key from); `expected_report` gains
  the section
- `tests/test_bench_ab_ac*.py`, `tests/test_bench_budget_ac0[1-8].py`, `tests/bench_budget_support.py`: only where a pin breaks
- `tools/module_view.py`, `docs/architecture-implementation.md`: name `floor.py`

## Scope sweep
- `noise_floor`: `bench/compare.py`, `tests/test_bench_compare_ac01/03/08.py`: absent = 0 stays. Those tests use 5 tasks by 3 repeats: AC-07 breaks none.
- Pins on the number or order of trials, the stdout lines and the report's bytes: every `ab.main` test (WF-101, WF-102). They stay as they are: `run`
  plants a floor of zeros (every measure) whose key is built from the command line, so no floor run starts.
- Tests that list the results folder (`test_bench_ab_ac03.py`, `ac08.py`, `the_run`): unaffected, the tests' floors are elsewhere (`--floors`).
- `test_bench_ab_ac08.py`: `StaysLocal` runs in the real `bench/results/`, and `CwdIndependent` builds its own command line: both get `--floors`. No test writes or removes a file of the real `floors/`.
- `test_bench_real_ac07.py` wants one `| cost_usd |` line in a report: the section uses `- ` lines.
- `test_bench_budget_ac09.py` reads a saved run and calls nothing: no change.
- `bench/smoke.py`, `bench/record.py`: no change; `floor.py` reads smoke's `result.json` itself.
- Consumers of `bench/results/`: none in `bench/`; #110 will commit the floor entry.
- `.harness/checklists/scope-sweep.md`: no item.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-101 | internal code | ticket | 87f9bd5 on origin/main | proceed |
| WF-102 (caps, errors, retry) | internal code | code | 9cb74de on origin/main | proceed |
| `task_checksum` in smoke's result.json | external (Harbor 0.28.0, pinned) | evidence/WF-103/task-hash.txt | yes | proceed |

## Impact Analysis
- Touched: `bench/ab.py` (a floor run before the A/B trials, the report), `bench/compare.py` (two lines of the verdict), the new `bench/floor.py`.
- Riskiest: money. A key that never matches would pay for a floor on every run; a key that misses something would reuse a wrong one.
  Hence AC-02's reuse rows and AC-03's row per field.
- The shared test world: about 20 test files count trials. It plants a ready floor, so a wrong key there shows as extra trials in them.
- Blast radius: the benchmark only. `template/`, `install.py` and CI are untouched. Today's one-task quick run loses its (meaningless) verdicts.

## Plan
Data flow in `ab.main`, after smoke and before the A/B trials:
`key = floor.key(…)` → `floor.load(folder, key)` → on a miss `_trials` with both sides at the base → `record.write` per side →
`floor.measure(a, b)` → `floor.store(…)` when complete → `_trials` for the A/B with the same `Budget` → the report.

`bench/floor.py` imports `compare`, `record`, `scrub` (stdlib otherwise); only `ab.py` imports it:
- `setup(folder=<bench>) -> str`; `task_hash(smoke_folder) -> str | None`
- `key(*, base, model, harbor_version, machine, tasks, repeats, trial_cap) -> dict`; `path(folder, key) -> Path`
- `Floor(values, pairs, computed_at)`; `measure(a, b, computed_at) -> Floor` (raises what `compare.compare` raises)
- `load(folder, key) -> (Floor | None, reason | None)`: a missing file is `(None, None)`
- `store(folder, key, floor, secrets) -> reason | None`: a new file renamed over the name

### AC-01
- [ ] `floor.py`: `setup`, `task_hash`, `key`, `path`, `measure`, `store`; `ab.py`: `--floors`, `_floor`, `_trials(…, sides, prefix)`
- [ ] the fake Harbor reports `task_checksum`; the world plants a floor of zeros outside the results
- [ ] `tools/module_view.py` and the implementation view name `floor.py`
### AC-02
- [ ] `load` of a matching entry; no call and no stdout line
### AC-03
- [ ] a row per field; not stored when a hash is unknown or the records differ from the key
### AC-04
- [ ] `load` checks the whole entry; no link followed; a bounded read
### AC-05
- [ ] the floor goes to `compare.compare`; `section` in `_report`
### AC-06
- [ ] `compare._row`: a null floor is inconclusive; completeness; exit 2 when the two sides cannot be compared
### AC-07
- [ ] `compare._row`: fewer than two values on a side is inconclusive

### Taken from the architecture review (APPROVE, 2026-12-13)
- `compare.Row` gains `enough` (two values on each side): `compare.py` alone owns that rule, and `floor.measure` reads it.
- A floor is applied only to trials of its own key: A/B records with another model or task hash than the key are refused like any
  fingerprint mismatch (exit 2, FR-91-12). `setup` is computed again before storing; a difference is `its trials do not match the key`.
- The report's section is built in `ab.py`, beside the others: a wording change must not make stored floors stale.
- `task_hash` reads every `result.json` under the task's smoke folder (at least one, all agreeing) and does not count the checks.
- `ab.py`'s docstring says that an edit to the call of a model trial needs the floors recomputed by hand.
- Follow-ups at close: FR-91-11's wording and ADR-0007; #110 commits the floor a run used and refuses unlabelled machines; #107 waits for
  settled benchmark code.

## Progress
All seven ACs done at 42ce2ec; G0, G0-scope, G0b green; reviews READY, APPROVE, PASS. G1: N/A (not configured). No paid run.

## Current state
Done: PR #136 merged on 2026-12-13 as c4c3d16. Cross-family review: 2 findings, one cause, fixed in 3bed6d1.

## Next steps
None. Follow-ups are below; the suggested next ticket is #104.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | architecture minor | comment_on #110: commit the floor a run used, with its key; refuse an unlabelled machine | #110 |
| FU-2 | architecture minor | comment_on #91: FR-91-11 and ADR-0007 name the whole key, and the two-values rule | #91 |
| FU-3 | architecture, point 3 | comment_on #107: compute the v1.0 floor once the benchmark's code has settled | #107 |
| FU-4 | points 1 and 2 | comment_on #92: the first run against a base costs twice; a quick run can spend its cap on an incomplete floor | #92 |
| FU-5 | architecture minor and uncertain | new_ticket: no verdict from a floor whose trials do not match the key; key on the installed harness, not the base's commit | #135 |

## Post-mortem
### What went well
- The plan review asked what happens when the floor's two sides cannot be compared, and kept the tests out of the real results folder.
- The shared test world plants a floor, so 337 older tests stayed as they were.
### What went wrong
- The first set of breaks had "lower end only" and not the reverse: the one blocking gap of G2 was the definition of the floor.
- The plan left a try around the paid trials, so a defect would have been printed as a refusal.
### Harness gaps
- `h state init` takes globs from the shell, which expands them: `set -f` is needed, and the error names only the extra words.
- `h gate full` and G0b run the same suite twice, about 5 minutes each time.
### Memory queue
- benchmark-plan.md: WF-103 done; the first run against a base costs twice; one task at quick gives no verdict; next #104.

## Points settled at the approval
1. The floor run spends from the same run cap. The first run against a base costs about twice as much; later ones with the same key do not.
2. A quick run whose trials are expensive can spend its whole cap on an incomplete floor, which is not stored.
3. Any edit to the benchmark's code that can act in a trial recomputes the floors.
4. No paid run is planned.

## Agent Outputs

### 2026-12-13T11:21:18+00:00 — tdd-reviewer <!-- agent-json:f0c5007851 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "BLOCKING. The row 'every file of the run | no credential value in the cache file' names no route by which a credential could reach the cache, so a test is vacuous. tests/fake_harbor.py's FAKE_HARBOR_ECHO writes tokens only to echo.txt, stderr and the exception message, and none of these feeds the cache. The cache also sits outside run_dir, so the closing scrub.scrub(run_dir, secrets) (bench/ab.py:343) does not cover it. The outcome is undefined too: a key redacted on write no longer equals the computed key, so the next run would see AC-04's 'another key inside' and recompute every time.",
        "Worked number checked, 0.40 is right. Per-task differences are +0.40 and -0.20. With two tasks and one repeat the bootstrap means are 0.40, 0.10 and -0.20, with probabilities 1/4, 1/2 and 1/4, so the interval is [-0.20, 0.40] and max(|lo|,|hi|) = 0.40. The call order is t1 a, t1 b, t2 b, t2 a, so the fake's '*:model' list is 0.50, 0.90, 0.30, 0.50, not the order the row reads in.",
        "Not blocking. No row pins the stored key's fields. Without one, a key that omits `setup` passes every ab.main test.",
        "Not blocking. No row for an interrupt during the floor run (expected: no cache file). 'The cache cannot be written' should name its setup: a regular file at <results>/floors works whatever the user, a permission bit does not.",
        "Not blocking. The floor trials and the A/B 'a' trials have the same ref, so a plan keyed '<task>:model:<ref>' cannot tell them apart. Tests must script by position with '*:model'. For the interrupt row, index 4 is the first A/B trial at level quick with two tasks."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Make the credential row one example per route: a machine label, a ref name and a task_checksum that each hold a token value or an sk-ant-… string. State the outcome, for example: 'the floor is used, nothing is stored, one warning that does not repeat the value'. Add: 'the stored key equals {base commit, model, harbor version, machine, task hashes, repeats, trial cap, setup = floor.setup(<checkout>)}'. Add: 'an interrupt during the floor run leaves no cache file'.",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [
        "Not blocking. 'Makes only the 4 A/B calls' should say model calls: smoke's 4 calls per task still run.",
        "Not blocking. 'Another name for the same base commit' does not say which name the report prints: the cached `base` or the one given now.",
        "Not blocking. Missing negative row: at level quick, a changed hash of a task outside the level (t3) must still reuse the floor, because the key holds only the level's tasks.",
        "Not blocking. tests/test_bench_ab_ac12.py:35-36 allows only trial lines and 'report: ' on stdout. A 'floor: cached' line there would break it."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Say '4 model calls, all of them A/B'. State the printed base name. Add the t3 row. Say that a reused floor prints nothing on stdout.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Not blocking. 'A task added to the suite' is ambiguous at quick: the level takes the first two tasks in name order, so adding t3 to t1 and t2 changes nothing. It changes the key only at full, or when the new name sorts into the first two.",
        "Not blocking. `setup` is tested only as a unit (floor.setup(root)), which does not prove that the key contains it or which root ab.main passes. The `root` argument of ab.main is the test repository, which has no bench/ folder, so setup must hash the checkout (bench's ROOT). The stored-key row proposed for AC-01 closes this.",
        "Not blocking, but decide it: the floor is computed by compare.py (SEED, ITERATIONS, LEVEL, _bootstrap at bench/compare.py:21-23 and 99-112), and compare.py is not in `setup`. A changed method would silently reuse a floor from the old one. bench/smoke.py's TRIAL_TIMEOUT also acts in a trial and is not listed.",
        "Not blocking. 'A task whose hash smoke did not report' does not say what happens when smoke's four trials disagree, or when the floor trials record another hash than smoke's."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Write 'full: t3 added to t1 and t2'. Add compare.py to the setup list, or state why not. Name the smoke trial whose hash is used and treat any disagreement as 'not reported'.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Not blocking. The examples check only `floor` and `key`. `computed_at` and `base` are printed in the report, and a missing or non-string value has no outcome.",
        "Not blocking. Missing hostile numbers and nesting: an integer such as 10**400 makes math.isfinite raise OverflowError, and deep nesting raises RecursionError. Both would be a traceback instead of a warning.",
        "Not blocking. 'Naming the file and why' should say that the warning never repeats the file's content.",
        "Not blocking. 'A planted link is replaced' needs its observation from outside: the link's target is byte-identical after the run, and the cache path is a regular file. A link at floors/ itself is not covered."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Add rows: computed_at or base missing or not a string; a floor of 10**400; deep nesting. Each gives a warning and a recompute. State 'the target of the link is unchanged'.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "BLOCKING. The report must give 'the pairs it rests on', also for a cached floor, but the cache schema is only {key, base, computed_at, floor}. AC-06 stores a floor with a pair left out (full, one error twice), so the pairs cannot be derived from the key's tasks and repeats. A cached report would be wrong or could not print them.",
        "BLOCKING. The section's text is not specified: the wording, the date format, the number format, the row order. The existing tests compare the whole report byte for byte through expected_report (tests/bench_ab_support.py:315), which must gain this section.",
        "BLOCKING. 'After the comparison' gives no outcome when there is no comparison: no complete A/B pair (tests/test_bench_ab_ac12.py:55, tests/test_bench_budget_ac02.py:49) or the cap reached in the floor run.",
        "Worked number checked, right. Quick with t1 0.50/0.10 and t2 0.50/0.40 gives the interval [-0.40, -0.10]: inside ±0.50 it is 'no difference', and with floor 0.05 it is 'better', since -0.10 < -0.05. Two tasks with one repeat also satisfy AC-07."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Add the pairs to the cache schema (for example `\"pairs\": [[task, repeat], …]`) and to AC-04's validation. Give the literal section for one cached and one computed example. State whether the section is written when there is no comparison. Write the per-measure rows as `- cost_usd: 0.40`, not as `| cost_usd | … |` (see the coverage gap on test_bench_real_ac07.py).",
      "testable": false
    },
    {
      "ac": "AC-06",
      "issues": [
        "BLOCKING. 'The run cap reached in the floor run | not stored' has two readings when every floor trial finished but no room is left for an A/B trial. Example: quick, floor costs 5, 5, 5, 5 is $20, and 20 + 8 > 25. That floor is complete and should be stored, or the next run pays for it again. The row reads as 'not stored'.",
        "BLOCKING. A floor run whose two sides cannot be compared has no outcome. compare.compare raises FingerprintMismatch or InvalidMeasure (bench/compare.py:150, 88) when a floor trial reports another model or harness tree. The A/B path exits 2 with no report; the floor path happens before the A/B money is spent and is not specified.",
        "Not blocking, but a test written naively fails: 'a measure missing in every floor trial' cannot use cost_usd at the quick defaults. A missing cost counts the trial cap (bench/budget.py:36), so three trials make $24, the fourth does not start, and the case becomes the cap row. Name a measure the A/B trials do have, for example `pass` with a null reward in the floor trials.",
        "Not blocking. In the cap row, say that the not-started list holds both the 'floor …' labels and the A/B labels, and in which order.",
        "Not blocking, a consequence to accept knowingly: with an incomplete floor never stored and its spend counted in the $25 cap, a quick run with expensive trials can spend its whole cap on every run and never reach a verdict."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Split the cap row. (a) A floor trial did not start, or its retry was refused: not stored. (b) All floor trials finished and no room is left: stored, no A/B trial starts. Add a row: 'the floor's two sides have different fingerprints', with exit code, message, stored or not, and whether A/B trials run. Name the measure in the first row.",
      "testable": false
    },
    {
      "ac": "AC-07",
      "issues": [
        "Not blocking. 'One trial on each side' is not settled for uneven data: one value against two, or two tasks where one task's value is missing on one side (one shared pair left). compare counts only tasks present on both sides (bench/compare.py:126-128).",
        "Checked: no existing compare test pins a verdict from one trial a side. They use 5 tasks by 3 repeats, so this rule breaks none of them. Reports of one-task runs change, and expected_report recomputes them through compare."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Define it on the values used: 'inconclusive when the shared tasks hold exactly one value on each side'. Add both examples: two tasks with one missing on one side gives inconclusive; one task with 1 against 2 values gives a stated outcome.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The claim holds for trial counts, trial order and verdicts, provided the ready floor lists every name of record.MEASURES as 0 (AC-04 rejects a floor with a measure left out) and its key matches each run's flags. It is false for three tests that list the results folder directly, not through run_dirs: tests/test_bench_ab_ac03.py:19 (results must be empty after a refusal), tests/test_bench_ab_ac08.py:25 (exactly one new entry) and :58 (exactly one entry). These files are in allowed_paths, but the plan must say how they stay true: skip floors/ there, or plant the floor only when a run needs it.",
      "suggested_name": "keep the existing names; change how they list the results folder",
      "target": "work/handoffs/harness/WF-103-bench-noise-floor.md (scope sweep: 'Kept as they are by a ready floor of zeros in the shared world')"
    },
    {
      "blocking": true,
      "missing": "This test runs the fake Harbor against the real bench/results/. With this ticket it would plant or write a fake floor in the owner's bench/results/floors/. Its cleanup removes only new top-level entries: a floors/ that already existed keeps the fake file, and a floors/ the test created is deleted whole. State the rule that no test leaves or removes a file in the real floors/, and how this test obeys it.",
      "suggested_name": "test_a_run_in_the_default_results_folder_leaves_the_real_floors_as_they_were",
      "target": "tests/test_bench_ab_ac08.py:12 (StaysLocal, no --results, root = the real checkout)"
    },
    {
      "blocking": true,
      "missing": "It requires exactly one report line starting '| cost_usd |' and one starting '| tokens |', ending '| none |'. A Markdown table with a row per measure in '## Noise floor' adds a second line and breaks it on any new quick run. The test is opt-in (a model run), so the gate would not show it. Use bullet lines in the section, or add this file to allowed_paths.",
      "suggested_name": "test_the_noise_floor_section_adds_no_second_table_row_for_a_measure",
      "target": "tests/test_bench_real_ac07.py:177-179 (not in allowed_paths)"
    },
    {
      "blocking": true,
      "missing": "Outcome and test for a floor run whose sides have different fingerprints (see AC-06).",
      "suggested_name": "test_a_floor_run_with_two_models_is_refused_and_not_stored",
      "target": "bench/ab.py::main, the floor run"
    },
    {
      "blocking": true,
      "missing": "A credential reaching the cache through a field the cache really holds (see AC-01).",
      "suggested_name": "test_a_token_in_the_machine_label_or_a_task_hash_never_reaches_the_cache",
      "target": "bench/floor.py, writing the cache"
    },
    {
      "blocking": false,
      "missing": "tests/test_bench_budget_ac01.py (one ab.main run) and tests/test_bench_budget_ac08.py (ab.main interrupted) are outside the glob ac0[2-7]. From reading them, both pass unchanged if the ready floor is planted in the shared world()/run(). Widen the glob to ac0[1-8] if the planting is anywhere else.",
      "suggested_name": "none",
      "target": "allowed_paths"
    },
    {
      "blocking": false,
      "missing": "bench/smoke.py and bench/record.py are not listed. That works only if floor.py or ab.py reads task_checksum from <run>/jobs/smoke/<task>/<check>/*/*/result.json itself: smoke.check returns failure lines only, and record's safe reader (_json) is private. State that choice, or add the file to change.",
      "suggested_name": "none",
      "target": "allowed_paths"
    },
    {
      "blocking": false,
      "missing": "--noise-floor with a null value goes through the same path as noise_floor={'cost_usd': None}. Worth one case in AC-06's compare test.",
      "suggested_name": "test_the_command_accepts_a_null_floor",
      "target": "bench/compare.py::main"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned for tests/fake_harbor.py; today it writes none. make_suite copies one task under several names, so derive the value from the task's name or tests cannot tell tasks apart. A plan entry replaces the agent's defaults, so the default checksum must also apply when an entry is given.",
      "requirement": "fake Harbor: a task_checksum in result.json, the same for smoke and model trials of a task, and changeable per test",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/fake_harbor.py; '0.28.0' is hard-coded at line 123.",
      "requirement": "fake Harbor: a version it prints that a test can change",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_ab_support.py. The key depends on the run's base, model, machine (flag or BENCH_MACHINE), trial cap, level and tasks, so it must be built in run() from the argv, not in world(). Runs without --results use <root>/bench/results.",
      "requirement": "a ready floor of zeros for the WF-101 and WF-102 tests",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_ab_support.py; it cannot be written until AC-05 gives the literal text.",
      "requirement": "expected_report with the '## Noise floor' section",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Named in the scope sweep; tests/bench_ab_support.py:292-299.",
      "requirement": "run_dirs and the_run skip floors/",
      "status": "INCOMPLETE"
    },
    {
      "notes": "The checklist has no items, so 'no item' is correct. The cited evidence file evidence/WF-103/task-hash.txt opens and supports the claim for the one task and one paid trial it lists.",
      "requirement": "scope-sweep.md item ids recorded",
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

### 2026-12-13T11:23:10+00:00 — tdd-reviewer <!-- agent-json:6f087db9f3 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "BLOCKING (the only one left, a wording fix). The credential row contradicts the revised schema. The cache no longer holds `base`, so a token in the base's ref name never enters the entry. By the row's own rule ('an entry the scrub would change is not stored') that entry is stored with no warning, yet the row gives 'not stored, one warning' for all three routes.",
        "BLOCKING, same row. When the entry is refused for a credential (machine label, task hash), the report's first line has no text: AC-05 fixes four 'not stored' reasons and none is this one. The whole report is compared byte for byte, so the test cannot be written.",
        "Not blocking. No row covers the default of `--floors` (`<results>/floors`). If every test passes the flag, changing the default would turn no test red.",
        "Checked: the call order, the 0.40, `pairs` 2 and 6, and both interrupt rows are right and can be scripted by position with '*:model'."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Split the row. Machine label or task hash: not stored, one warning, and a fifth fixed reason, for example `it holds a credential`. Base's ref name: stored as usual, no warning, and the value is in no file under `<floors>`. Add a row: 'without `--floors`, the file is under `<results>/floors`', run with a temporary results folder.",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Not blocking. In 'the floor run's records carry another model, Harbor version or task hash than the key', the Harbor version case cannot happen: record.write gets the same ready.harbor_version the key uses (bench/ab.py:333). Drop it, or the test needs a mock inside the benchmark.",
        "Not blocking. The task-hash case needs the fake's model trials to report another checksum than its smoke trials. allowed_paths says the checksum comes 'from the task's name, whatever the plan entry'. Say that this is the default and that a plan entry can override it.",
        "Not blocking. AC-01 writes `floor.setup()` and this row hashes a copy of bench/, so the function needs an optional folder argument. Say so once."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Name only model and task hash in the last row. Describe the fake's checksum as a default that a plan entry can replace.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Not blocking here; the missing fifth reason is counted under AC-01.",
        "Not blocking. No rule for two reasons at once, for example an incomplete floor run and an unknown task hash. Say that the first in the listed order is given.",
        "Not blocking. '0 pairs' (every pair of the floor run left out) is not shown among the forms of the first line.",
        "Checked: the interval [-0.40, -0.10] and both verdicts (floor 0.50 and 0.05) are right."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Add 'the first that applies, in this order' to the reasons, and `0 pairs` to the forms.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Not blocking. In the row 'a floor trial never starts, or its retry is refused', 'every verdict inconclusive' has nothing to observe: no A/B call means no pair, so there is no verdict table. Say 'no comparison table'.",
        "Not blocking. 'A measure that is not a number' is not reachable with today's fake Harbor: bench/record.py turns such values into missing ones. 'Two models' proves the row. Drop the other example, or name how it is produced.",
        "Checked: four floor trials at $5 fit (15 + 8 = 23) and leave no room (20 + 8 > 25). `pass` with no verifier reward is a result, not an error, so that row works."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Replace 'every verdict inconclusive' with 'no comparison table'. Keep only 'two models' as the example of sides that cannot be compared.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Not blocking. 'Its difference and interval are still given' does not hold with no shared task, where both stay n/a (tests/test_bench_compare_ac05.py:45). Say 'when there is at least one value on each side'."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Add that condition to the Then-step.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "An outcome per route that agrees with the cache schema, and the report's text when an entry is refused for a credential.",
      "suggested_name": "test_a_token_in_the_machine_label_or_a_task_hash_is_never_stored; test_a_token_in_the_base_name_is_in_no_floor_file",
      "target": "AC-01 credential row and AC-05's list of reasons"
    },
    {
      "blocking": false,
      "missing": "A test without the flag, in a temporary results folder.",
      "suggested_name": "test_without_floors_the_entry_is_under_the_results_folder",
      "target": "bench/ab.py::main, the default of --floors"
    },
    {
      "blocking": false,
      "missing": "The scope sweep gives `--floors` only to StaysLocal. This second test also builds its own command line. Without the flag, a floor run starts and floors/ becomes a second entry in <repo>/bench/results, so line 58 fails. The file is in allowed_paths; name this test in the sweep too.",
      "suggested_name": "keep the existing name",
      "target": "tests/test_bench_ab_ac08.py:46 (CwdIndependent)"
    },
    {
      "blocking": false,
      "missing": "`run` also serves command lines that are refused: a missing ref, level 'huge', a cap of 'nan', an empty suite. The planting must skip a command line it cannot build a key from, or those tests fail in the helper and not in the command.",
      "suggested_name": "none",
      "target": "tests/bench_ab_support.py::run, planting the floor"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned for tests/fake_harbor.py, in allowed_paths.",
      "requirement": "fake Harbor: a default task_checksum per task that a plan entry can override, and a version that can change",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_ab_support.py. With every name of record.MEASURES at 0 and the key built from the command line, the claim that the WF-101 and WF-102 tests keep their counts, order and verdicts holds.",
      "requirement": "a ready floor of zeros outside the results folder",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_ab_support.py. AC-05's literal text is enough for the planted (cached) form.",
      "requirement": "expected_report with the '## Noise floor' section",
      "status": "INCOMPLETE"
    },
    {
      "notes": "No missing file found. The bullet lines keep tests/test_bench_real_ac07.py true, and bench/smoke.py and bench/record.py need no change.",
      "requirement": "allowed_paths covers what the change reaches",
      "status": "EXISTS"
    },
    {
      "notes": "The checklist has no items.",
      "requirement": "scope-sweep.md item ids recorded",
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

### 2026-12-13T11:23:40+00:00 — tdd-reviewer <!-- agent-json:eeb6af941f -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The earlier blocking finding is closed: each credential route has an outcome that agrees with the cache schema, and the report has a text for it.",
        "Not blocking, but fix it before RED. With a token in a task's hash, two of the five reasons can apply, and the order decides which is printed. record.write redacts the records before it writes them (bench/record.py:401), so a floor run read back through compare.load carries `[REDACTED]` as task_hash. That differs from the key, so `its trials do not match the key` applies first, while this AC requires `it holds a credential`. The machine-label route is not affected: AC-03 compares only model and task hash.",
        "Not blocking. With `<floors>` a regular file, the read fails too (not a directory). 'One warning' holds only if that read counts as 'no cached floor' and stays silent."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "In AC-05's list, put `it holds a credential` before `its trials do not match the key`. In the `<floors>` row, add 'the read says nothing; the warning is the write's'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Not blocking. The order of the five reasons, see AC-01."
      ],
      "route": null,
      "route_plausible": true,
      "suggested_fix": "Order: the floor run is incomplete; a task's hash is not known; it holds a credential; its trials do not match the key; it could not be written.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [],
      "route": null,
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "One test that pins the printed reason when the records were redacted and so differ from the key.",
      "suggested_name": "test_a_token_in_a_task_hash_is_reported_as_a_credential_not_as_a_mismatch",
      "target": "AC-01 (a token in a task's hash) with AC-05's order of reasons"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned for tests/fake_harbor.py, in allowed_paths.",
      "requirement": "fake Harbor: a default task_checksum that a plan entry can replace, and a version that can change",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/bench_ab_support.py, in allowed_paths. A command line no key can be built from is skipped, so the refusal tests still test the command.",
      "requirement": "a ready floor of zeros outside the results folder, and expected_report with the new section",
      "status": "INCOMPLETE"
    },
    {
      "notes": "No missing file found.",
      "requirement": "allowed_paths covers what the change reaches",
      "status": "EXISTS"
    },
    {
      "notes": "The checklist has no items.",
      "requirement": "scope-sweep.md item ids recorded",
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

### 2026-12-13T11:37:17+00:00 — architecture-reviewer <!-- agent-json:86f2543599 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "No regulated data (PRD, Compliance and safety).",
    "NFR-91-02: the cache is outside run_dir, so main's final scrub (bench/ab.py:343) does not cover it. The plan closes this in floor.store, which refuses an entry the redaction would change. The floor run's folders and records are inside run_dir and are scrubbed on every exit, including the exit-2 refusal, provided that refusal returns from inside main's existing try/finally.",
    "The refusal message 'ab: refused: the noise floor: ...' repeats fingerprint values. Build it from the records read back from disk, which record.write has already redacted (bench/record.py:401), as the A/B path does.",
    "R-01 is not reached: template/.harness/bin is untouched. R-03 is not reached: no guard change. R-02: nothing in the plan names private material."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "The plan makes a floor null when a measure has fewer than two values on a side (handoff lines 21-22), and floor.measure(a, b) derives floors from compare.compare's result (handoff line 182). Row does not expose that fact. Row.n is the total over both sides (compare.py:128): n=4 is 2+2 or 1+3, and 1 against 2 gives n=3. AC-07 keeps diff and ci, and 'inconclusive' also has other causes. The plan limits the compare.py change to the verdict in _row (handoff lines 168, 200, 202). So floor.py must either repeat the rule on the raw records or call the private compare._values. Two copies of one statistical rule can drift.",
      "location": "bench/compare.py:56",
      "remediation": "Keep the rule in compare.py only. Publish its result on Row (for example, whether the row has enough values per side, or the count per side), and let floor.measure read that. Add it to the plan's interface list; compare.py is already in allowed_paths.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "ADR-0007 (docs/adr/0007-benchmark-method.md:32-33) never compares results with different fingerprints, and FR-91-11 reuses a floor only while the fingerprint matches. The plan checks the floor run's records against the key, but nothing checks the A/B records against the floor. The key's task hashes come from smoke and `setup` is computed once, while each trial's Harbor process loads bench/ and the task folder from the live checkout (bench/smoke.py:56-62). A full run lasts hours. If a task is edited after smoke or after the floor run, the A/B trials can agree with each other, pass compare._check_fingerprints, and be judged against a floor for another task hash. If bench/ is edited during the floor run, the floor is stored under a `setup` that did not produce all of it, and later runs reuse it.",
      "location": "work/handoffs/harness/WF-103-bench-noise-floor.md:78",
      "remediation": "Before applying a floor, cached or fresh, check that the A/B records carry the same model and task hashes as the floor; otherwise treat every floor as null. Before storing, compute `setup` again and do not store on a difference (the existing reason 'its trials do not match the key' fits). If the first check needs new report text, ask the human, because the AC-05 wording is approved.",
      "severity": "MINOR"
    },
    {
      "dimension": "single-responsibility",
      "evidence": "floor.py would hold the key, the cache and also the report text (`section`). floor.py is itself hashed into `setup` (handoff lines 24-26), so a wording change in the section invalidates every stored floor and pays for new ones, up to the $200 full cap. The report's other sections are built in ab.py (bench/ab.py:164-182), which `setup` excludes.",
      "location": "work/handoffs/harness/WF-103-bench-noise-floor.md:185",
      "remediation": "Build the section's text in ab.py beside the other sections. Let floor.py return data only: values, pairs, computed_at, and the reason it was not stored.",
      "severity": "MINOR"
    },
    {
      "dimension": "configuration",
      "evidence": "`setup` excludes ab.py because it 'decides which trials run, not what happens in one' (handoff lines 25-26). That is not fully true: ab.py builds the call that shapes each model trial, namely the agent, its kwargs (mode, auth, cost_cap, task_dir), the environment and the use of the default timeout (bench/ab.py:229, 240-244). An edit there changes a trial and leaves the key unchanged, so a stale floor would be reused.",
      "location": "bench/ab.py:240",
      "remediation": "The exclusion itself is approved in AC-03, so keep it. Move the assembly of a model trial's call into a module that `setup` hashes, or state in ab.py's docstring and in Terms that any edit to that call needs the floors recomputed.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "floor.task_hash relies on two facts owned elsewhere: smoke's folder layout and its number of checks (bench/smoke.py:195-219), and the result.json field `task_checksum` (bench/record.py:156). The dependency map shows no floor-to-smoke edge, so the coupling is invisible. If smoke gains, loses or renames a check, a fixed 'all four' makes the hash 'not known'. By AC-03 the floor is then recomputed and never stored, so every run pays for it. The report's reason line would be the only sign.",
      "location": "work/handoffs/harness/WF-103-bench-noise-floor.md:28",
      "remediation": "Take the set of checks from one definition that smoke.py owns, or have ab.py pass the smoke trial folders to floor.py. If smoke.py stays out of scope, add a test that ties floor.py's expectation to what smoke.check really writes, and name the coupling in floor.py's docstring.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "NFR-91-03 and ADR-0007 (docs/adr/0007-benchmark-method.md:37-38) commit, per run, the noise-floor entry that run used. The planned entry lives outside the run folder and nothing in the run folder identifies it: the approved section prints the base, the pairs and the date, with floors rounded to two decimals. The entry does not name the run that computed it either. #110 would have to rebuild the key, and it cannot do that once bench/ has changed, because `setup` is then different. When the floor is 'not stored', no exact values survive as a floor entry at all.",
      "location": "work/handoffs/harness/WF-103-bench-noise-floor.md:30",
      "remediation": "Write the floor the run used (key, computed_at, pairs, values) as a file in the run folder, for cached, computed and not-stored floors alike, before the final scrub. #110 can then commit it with the run. Otherwise, record this need on #110 at close.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "Documentation drift. FR-91-11 says the floor is computed once per base ref and reused while the model, task hashes, Harbor version and machine label match. The approved key adds the base commit, repeats, trial cap and `setup`. AC-07 also adds an 'inconclusive' case. ADR-0007 line 29 says only 'cached per base ref'. No document is wrong enough to block, but the requirement no longer describes the key.",
      "location": "work/prd/91-benchmark-v0.md:69",
      "remediation": "Record a follow-up to amend FR-91-11, with a one-line note in ADR-0007, through a reviewed PR. Both files are outside this ticket's allowed_paths.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Checked and sound: the planned imports are acyclic (ab to floor; floor to compare, record, scrub). One Budget shared by both runs gives the approved cap behaviour: spend only grows, so an incomplete floor run caused by the cap leaves no room for an A/B trial. The interrupt rows follow from storing before the first A/B trial. The Claude Code version is pinned in the task's Dockerfile and the persona model is in bench code, so the task hash and `setup` cover them.",
    "Needless recomputes, by approved design: the key holds the base commit, but a trial installs only install.py, template and ci (bench/harness_trial.py:230). When the base is `main`, every merge that touches only docs, tests or work/ makes a new floor necessary although the harness is identical. A key on the installed trees would avoid this. AC-03 pins the commit, so this is a possible follow-up for the human.",
    "#107: any edit to a hashed bench/*.py file, even a comment, invalidates the v1.0 baseline floor. This was accepted at approval (point 3). It suggests computing the baseline only after the benchmark's code has settled.",
    "The default machine label is 'unlabelled' (bench/ab.py:303), so two unlabelled machines share a key. This is harmless while floors are local. Once #110 commits and pools them, unlabelled entries must be refused, in line with FR-91-22.",
    "The default folder <results>/floors is ignored by git (.gitignore:17). `--floors DIR` lets #110 and #107 point to a committed folder, so the location is not an obstacle, but deleting bench/results/ also deletes floors that were paid for.",
    "floor.load needs a no-follow, bounded read, and floor.store a rename-over write. Both exist only as private helpers (record._read, scrub._replace, harness_trial._write). With record.py and scrub.py out of scope, floor.py will add another copy. A shared public helper would be a reasonable follow-up.",
    "Whether Harbor's task_checksum covers harness.toml and human.toml was not verified; the evidence file only shows that smoke and paid trials report the same value. If it does not cover them, a change to either file would not invalidate a floor."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-13T11:42:59+00:00 — tdd-reviewer <!-- agent-json:26c0ba0608 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not blocking, cheap to fix before GREEN. floor_module catches every ImportError. If floor.py exists but one of its own imports fails, the tests say 'bench.floor does not exist', and the planting and the --floors flag are dropped silently in the WF-101/WF-102 tests. Return None only for ModuleNotFoundError with name 'bench.floor', and let any other error through.",
      "suggested_name": "none",
      "target": "tests/bench_ab_support.py::floor_module and tests/bench_floor_support.py:23"
    },
    {
      "blocking": false,
      "missing": "Not blocking. When floor.store returns a reason, plant ignores it. About 20 test files would then show extra trials and no cause. Raise an AssertionError with the reason.",
      "suggested_name": "none",
      "target": "tests/bench_ab_support.py::plant (last two lines)"
    },
    {
      "blocking": false,
      "missing": "Not blocking. side_effect=['before', 'after'] allows exactly two calls of setup in a run. A third call raises StopIteration, even in a correct implementation. Return 'before' on the first call and 'after' on every later one. setup must also be called through the module (floor.setup, or the global inside floor.py), or the patch has no effect.",
      "suggested_name": "keep test_the_benchmark_edited_during_the_floor_run",
      "target": "tests/test_bench_floor_ac03.py:89"
    },
    {
      "blocking": false,
      "missing": "Not a test defect: a trap to know before GREEN. record.write redacts the hash in the A/B records (bench/record.py:401), so a plain comparison with the key refuses the run with exit 2, while this test requires exit 0 and 8 calls. The key must be redacted in the same way before it is compared. In the same way, tests/test_bench_floor_ac03.py:77-78 needs an unknown hash (missing, or smoke's trials disagree) to be skipped in that comparison.",
      "suggested_name": "none",
      "target": "tests/test_bench_floor_ac01.py:132 with the rule 'A/B records of another task hash than the key are refused'"
    },
    {
      "blocking": false,
      "missing": "Not blocking. The not-stored tests check the report's section but no verdict that depends on the floor. tests/test_bench_floor_ac06.py:19 proves a fresh null floor reaches the comparison, and AC-05 proves a cached number does. No test proves a fresh number does. In test_a_folder_that_cannot_be_written, A/B costs of 0.50, 0.40, 0.40, 0.50 (interval -0.10) would be 'no difference' under the 0.40 floor and 'better' without it.",
      "suggested_name": "test_a_floor_computed_in_this_run_decides_the_verdict",
      "target": "AC-01 and AC-03, 'the floor is used' when it is not stored"
    },
    {
      "blocking": false,
      "missing": "Not blocking. The tests show that nothing is stored, but no entry is there to be read. Store one under a key with a null hash, then check that the floor is still computed.",
      "suggested_name": "test_an_entry_with_an_unknown_hash_is_never_read",
      "target": "AC-03, 'no entry is read' when a task's hash is not known"
    },
    {
      "blocking": false,
      "missing": "Not blocking. tests/test_bench_floor_ac03.py:92 covers only a floor computed in the same run. Add the case of a cached floor, then A/B trials of another model.",
      "suggested_name": "test_ab_trials_of_another_key_than_a_cached_floor_are_refused",
      "target": "architecture rule: A/B records are checked against the key of a cached floor"
    }
  ],
  "infrastructure": [
    {
      "notes": "Read, not run. The fake counts every model call in the world's argv log, and `again` pads by that same count, so later runs line up. Retries take a place of their own, as the tests assume.",
      "requirement": "positions in the fake's '*:model' list across runs of one world",
      "status": "EXISTS"
    },
    {
      "notes": "Checked by hand. AC-01: floor 0.40. AC-05: interval [-0.40, -0.10], mean -0.25; 8 calls for the run with no pair. AC-06: 8+8+8 = 24 stops before the 4th trial; 5+5+5+8 = 23 refuses the retry; 11 trials at $1 plus $8 is 19 of 20, refuses the retry, and the lost trial is t2 r3 a, so 5 pairs; four at $5 leave no room; five at $4 is 20 and stops. Full with one double error: 13 + 12 = 25 calls.",
      "requirement": "worked numbers",
      "status": "EXISTS"
    },
    {
      "notes": "Command lines with a missing ref, level 'huge', an empty suite, refs after '--', or '--trial-cap=0' either plant nothing or plant a harmless file outside the results folder. rev does not go through the PATH shim, so tool_records stays empty in the refusal tests.",
      "requirement": "a ready floor for the WF-101 and WF-102 tests",
      "status": "EXISTS"
    },
    {
      "notes": "Each file carries one AC's tags. Every world has its own temporary folder, and no test writes to the real bench/results/floors.",
      "requirement": "one AC per test file, one tag per test, hermetic worlds",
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

### 2026-12-13T11:57:44+00:00 — architecture-reviewer <!-- agent-json:9e67b51603 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "No regulated data.",
    "NFR-91-02: floor.store refuses an entry that the redaction would change before it writes anything (bench/floor.py:171-172). The floor run's folders and records are inside run_dir, and the scrub in main's `finally` reaches them on every exit, the exit-2 refusal included (bench/ab.py:406-407). Refusal messages are built from records read back after redaction, and floor.check redacts the key's values.",
    "R-01 and R-03 are not reached: nothing under template/ and no guard or hook changes. R-02: nothing in the reviewed code names private material."
  ],
  "findings": [
    {
      "dimension": "adr-alignment",
      "evidence": "A freshly computed floor is still used for verdicts when its own trials do not match the key. `_noise` calls floor.store, gets MISMATCH, and returns the floor anyway (ab.py:323-327). floor.check at ab.py:399 compares only the A/B records with the key, never with the floor's records. tests/test_bench_floor_ac03.py `test_trials_that_do_not_match_the_key` pins the result: floor trials on another model, A/B trials on the asked model, exit 0 and a report. ADR-0007 (docs/adr/0007-benchmark-method.md:32-33) never compares results with different fingerprints. A task hash that is not known has the same gap: floor.check skips it (bench/floor.py:111), so the floor's hash and the A/B hash may differ unseen. This is not MAJOR because the human approved 'used, not stored' (AC-03), the report says 'its trials do not match the key', nothing wrong is stored, and the case needs an edit during the run.",
      "location": "bench/ab.py:323",
      "remediation": "Ask the human whether a floor whose trials do not match the key should give null floors (every verdict inconclusive) or stop the run before the A/B trials are paid for. For a hash that is not known, compare the A/B records' hash with the floor run's records. This can be a follow-up; it does not need to hold the merge.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "Known and deferred. NFR-91-03 and ADR-0007 commit the noise-floor entry of each run. The run folder holds only the report's two-decimal values, and neither the key nor the entry's file name. After an edit to bench/ the key cannot be rebuilt, because `setup` differs. Runs made before #110 lands cannot be linked to their floor exactly.",
      "location": "bench/ab.py:188",
      "remediation": "Record the follow-up on #110 at close, as the handoff plans (line 210): the floor a run used, with its key, becomes a file of the run.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "Known and deferred. FR-91-11 lists the model, task hashes, Harbor version and machine label as the reuse conditions. bench/floor.py:80-84 also keys on the base commit, repeats, trial cap and `setup`. ADR-0007 line 29 says only 'cached per base ref'. The requirement and the ADR are stale; the code follows the approved ACs.",
      "location": "work/prd/91-benchmark-v0.md:69",
      "remediation": "Record the follow-up to amend both documents through a reviewed PR. They are outside this ticket's allowed_paths.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Scope: every file in the diff is inside allowed_paths.",
    "Boundaries checked by reading: floor.py imports only compare, record and scrub, and only ab.py imports it. It uses public names only. The import graph stays acyclic and stdlib-only.",
    "Plan findings closed in the code: compare.Row.enough is the one owner of the two-values rule (bench/compare.py:63, 136; used at bench/floor.py:95). The section's text is in ab.py. `setup` is computed again before storing (bench/floor.py:177). The smoke folder coupling is named in floor.py's docstring and no number of checks is fixed. ab.py's docstring states the rule for edits to a trial's call, which rests on a person remembering it.",
    "The data flow matches the plan: one Budget for both runs, the floor stored before the first A/B trial, and an incomplete run never stored.",
    "The `except ValueError` at bench/ab.py:401 now also covers both _trials calls and record.write, which were outside it before. An unexpected ValueError there, a programming error included, would now print as 'ab: refused: ...' with exit 2 and no traceback, after money was spent. I found no concrete path that raises one.",
    "floor.setup is called in store outside the `try` for OSError (bench/floor.py:177, 180). A bench/*.py entry that cannot be read at that moment, such as an editor's dangling lock link, would end the run with a traceback after the floor trials were paid for and before the floor is stored. Not reproduced.",
    "I read the source files, the diff's supporting test changes and the tests of AC-01 to AC-03. I did not read the tests of AC-04 to AC-07, and I ran no test: I have no tool to run them."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-13T11:58:04+00:00 — tdd-reviewer <!-- agent-json:003faa274d -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "BLOCKING. deletion-insensitive: every selected test stays green when the floor is taken from the upper end only, as `abs(ci[1])`, or without the absolute value, as `max(ci)`. Found by reading; I ran nothing. Every floor run whose value is checked has an upper end at least as large as the lower: [-0.20, 0.40] in AC-01 and AC-02 (tests/test_bench_floor_ac01.py:35, :116; ac02.py:25), [0.004, 0.004] in AC-05 (ac05.py:66), or zeros. mutants.txt has 'floor from lo only' but not the reverse. This is the definition of the floor: with the break, a base run with interval [-0.40, -0.10] gives 0.10 or -0.10 in place of 0.40, and a later comparison reports a false 'better' or 'worse'. Production code is right; one test is missing. Floor costs 0.50, 0.10, 0.40, 0.50 (t1 a, t1 b, t2 b, t2 a) must store `cost_usd` 0.40.",
      "suggested_name": "test_the_floor_is_the_largest_end_also_when_it_is_the_lower_one",
      "target": "bench/floor.py:95 (measure: max(map(abs, ci)))"
    },
    {
      "blocking": false,
      "missing": "Not blocking. deletion-insensitive: no test has a task_checksum that is a number, a list or an empty string, so dropping this check, or the TypeError in line 74, leaves the tests green. Without it, a number would reach value.encode() in check (line 105) and end a paid run in a traceback.",
      "suggested_name": "test_a_hash_that_is_not_text_is_not_known",
      "target": "bench/floor.py:77 (task_hash: isinstance(value, str) and value)"
    },
    {
      "blocking": false,
      "missing": "Not blocking. Only a missing measure is tested. An entry with an extra name stays accepted unnoticed if `!=` becomes 'some measure is missing'. The extra name would be dropped by line 156, so the effect is small.",
      "suggested_name": "test_an_entry_with_an_unknown_measure_is_ignored",
      "target": "bench/floor.py:147 (set(values) != set(record.MEASURES))"
    },
    {
      "blocking": false,
      "missing": "Not blocking. deletion-insensitive: the bad dates tested are text with no date and a number, and strptime alone refuses both. A date such as 2026-1-2T3:4:5Z, which strptime accepts and AC-04 calls 'not in its format', is not tested.",
      "suggested_name": "test_a_date_without_its_zeros_is_ignored",
      "target": "bench/floor.py:152 (strftime(DATE) != date)"
    },
    {
      "blocking": false,
      "missing": "Not blocking, a behaviour change to confirm. Before this ticket only the report was inside this try. Now a ValueError raised by the trials or by record.write (scrub.ScrubError is one) is printed as 'ab: refused: …' with exit 2, where it used to end in a traceback. No test covers it: tests/test_bench_ab_ac05.py:140 raises a RuntimeError. Either narrow the try to the calls that raise the named errors, or pin the new behaviour.",
      "suggested_name": "test_a_value_error_in_the_records_is_not_called_a_refusal",
      "target": "bench/ab.py:395-403 (the try that now holds the trials and the records)"
    },
    {
      "blocking": false,
      "missing": "Not blocking. deletion-insensitive: no test reads the file's mode; without the line the file is 0600.",
      "suggested_name": "test_the_stored_file_is_readable_by_others",
      "target": "bench/floor.py:186 (fchmod 0o644)"
    },
    {
      "blocking": false,
      "missing": "Not blocking. AC-05 fixes the order of the five reasons. Only 'credential' before 'mismatch' is pinned. No test has an incomplete floor run together with an unknown hash, which must say 'the floor run is incomplete'.",
      "suggested_name": "test_an_incomplete_floor_run_is_the_first_reason_given",
      "target": "bench/ab.py:320-323 (the order of the reasons)"
    }
  ],
  "infrastructure": [
    {
      "notes": "setup, key, path, measure, check, load and store of bench/floor.py are reached through bench.ab.main or directly; task_hash through ab.main with missing and disagreeing hashes. compare.Row.enough and the null floor are reached by AC-06 and AC-07.",
      "requirement": "every new public function has a test",
      "status": "EXISTS"
    },
    {
      "notes": "Read against the tests, and consistent with mutants.txt: the null floor, two values on each side, the incomplete run's two conditions, the refusal of sides that cannot be compared, the shared budget, the key check on A/B trials (fresh and cached floor), the credential check, the second setup check, the link, the size limit, and the half-written file. The regular-file check (bench/floor.py:128) can go with no visible change, because a folder and a pipe are refused by the steps after it; that is an equivalent break, not a gap.",
      "requirement": "deletion sensitivity of the other new branches",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_floor_ac01.py to ac07.py, each with one AC's tags. The reading of smoke's hashes follows the architecture note ('at least one, all agreeing') and not the Terms line 'all four are there'; smoke has already failed the run if one of the four is missing.",
      "requirement": "conventions: one AC per test file, tags, location",
      "status": "EXISTS"
    },
    {
      "notes": "No coverage floor is stated in AGENTS.md or in [gates] full, so there is none to lower. I did not run the gate; G0b was still running when I was called.",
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

### 2026-12-13T11:58:18+00:00 — security-reviewer <!-- agent-json:970982ee1e -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": null,
      "dimension": "isolation",
      "evidence": "Content written by a trial's agent can fix a floor that outlives the run. measure() takes max(|lo|,|hi|) with no finiteness or plausibility check. Some measures come straight from agent-written files: review_findings sums any finite number from the signal store (bench/record.py:331-334), and scripted/persona come from harness.json (bench/record.py:210-212), which the agent can write (bench/record.py:229). One floor trial reporting 1e300 gives a finite floor. store() writes it (floor.py:169-187), _is_floor accepts it (floor.py:160), and every later run with the same key says 'no difference' for that measure (bench/compare.py:120). Values near 1e308 of opposite sign overflow to inf. That floor is used in the same run (also 'no difference') and is written as the non-standard JSON token Infinity; the next load rejects it and pays for a new floor. Before this change a hostile or broken trial could only distort its own run. This is P3 because the report prints the floor values, the key limits the reach to one configuration, spending stays capped and no sensitive data is involved.",
      "location": "bench/floor.py:95",
      "owasp": "A08:2021-Software and Data Integrity Failures",
      "remediation": "Make a non-finite floor None in measure() (no verdict), and write the entry with json.dumps(..., allow_nan=False). State in the floor.py docstring that a floor rests on agent-reported measures and that an implausible one is removed by deleting its file. Optionally, refuse to store a floor above a per-measure sanity bound.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "task_hash reads each smoke result.json with path.read_text(). That follows links, would block on a FIFO and has no size limit, unlike load() (floor.py:121-132) and record._read (bench/record.py:102-120). I found no way for a container to reach it. The glob '*/*/*/result.json' matches only the trial folder's own file, not the mounted agent/ and verifier/ folders below it. Only smoke trials, which run no model, have finished by then. smoke.run_trial has already read the same file the same way (bench/smoke.py:86). A link's content could not leak either: only a string task_checksum is kept, and store() refuses one that holds a credential. This is defence in depth only.",
      "location": "bench/floor.py:73",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Read the file with the bounded, no-follow, non-blocking open that load() already uses, through one shared helper in floor.py, and return None on any refusal.",
      "severity": "P3"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN, ANTHROPIC_API_KEY, ANTHROPIC_AUTH_TOKEN",
      "dimension": "invariant-tests",
      "evidence": "run() plants a ready floor, so the WF-101/WF-102 tests that use it never execute a floor run. The new WF-103 tests check credentials only in the cache entry and on stderr (tests/test_bench_floor_ac01.py, NotStored). No test makes a floor trial echo its token and then checks jobs/floor-* and floor/<a|b>/, nor the environment a floor call receives. The code is right by reading: floor trials go through the same _trials, with the same without_secrets(keep=the auth mode's variable) environment (bench/ab.py:254, 314), and their folders are under run_dir, which the finally block scrubs on every exit, including the floor's exit 2 (bench/ab.py:401-407). A later move of either folder out of run_dir would turn no test red.",
      "location": "tests/bench_ab_support.py:275",
      "owasp": "A09:2021-Security Logging and Monitoring Failures",
      "remediation": "Add one test with no planted floor, with the fake Harbor's token echo on. Assert that each floor call's environment holds only the auth mode's variable, and that no token is left in any file or name under the run folder or the floors folder, both for exit 0 and for the exit-2 'the noise floor' refusal.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-13T12:21:23+00:00 — tdd-reviewer <!-- agent-json:e7865e6001 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not blocking, nothing to do. deletion-insensitive, because it cannot be reached: measure keeps only finite values (line 98) and the caps are finite (bench/budget.py, amount). It is a second guard behind the tested one. If it were ever reached, the ValueError would leave store and end a paid run in a traceback, not in a 'not stored' reason.",
      "suggested_name": "none",
      "target": "bench/floor.py:178 (allow_nan=False)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Closed. tests/test_bench_floor_ac01.py, test_the_floor_is_the_larger_end_also_when_it_is_the_lower_one: costs 0.50, 0.10, 0.40, 0.50 give [-0.40, -0.10] and a stored floor of 0.40. `abs(ci[1])` would give 0.10 and `max(ci)` -0.10, so both breaks fail.",
      "requirement": "the blocking gap of the last review: the lower end of the interval",
      "status": "EXISTS"
    },
    {
      "notes": "Each has a test that fails without its line: a hash that is a number or empty (AC-03), a list, a non-object, bad JSON, deep nesting and a link in a smoke result (AC-03), one measure more and a date without its zeros (AC-04), the file mode (AC-01), 'incomplete' given before 'hash not known' (AC-06), and a ValueError of record.write that is not called a refusal, in the floor's records and in the comparison's (AC-06).",
      "requirement": "the six other points of the last review",
      "status": "EXISTS"
    },
    {
      "notes": "Read line by line. The finite check in measure is pinned by a floor whose interval end is infinite. _json keeps every refusal load had; the folder, pipe, link and size tests still reach it. Code that cannot be read after the floor run gives 'its trials do not match the key', and the run goes on (AC-03). The narrowed try still turns a fingerprint mismatch into exit 2: the tests for the floor's sides, for A/B trials of another key with a fresh and with a cached floor, and WF-101 AC-10 all reach it.",
      "requirement": "the production changes since 478d562",
      "status": "EXISTS"
    },
    {
      "notes": "Not vacuous: they require two echo.txt files under the floor's job folders, and they check the variables given to each model call, stdout and stderr, and every file and name under the results and the floors folder, for exit 0 and exit 2.",
      "requirement": "the new Credential tests",
      "status": "EXISTS"
    },
    {
      "notes": "Reading only. I ran no test, no gate and no break; the results in evidence/WF-103/mutants.txt are the coordinator's. I have not seen a G0b or G2 result for this head.",
      "requirement": "what this verdict rests on",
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
