Closes #103

## What was built
The benchmark now knows how much two runs of the same version differ by chance. Before comparing, it runs the base against itself, keeps that noise floor, and gives "better" or "worse" only for a difference beyond it. The floor is reused while everything that shapes a trial stays the same.

## Delivered, by AC
- **AC-01**: without a stored floor, the base runs against itself first, and the floor is stored.
- **AC-02**: a stored floor with the same key is reused, with no extra trial.
- **AC-03**: a change of model, Harbor version, machine, task, repeats, trial cap, base commit or benchmark code measures it again.
- **AC-04**: a stored file that cannot be read gives a warning, and the floor is measured again.
- **AC-05**: the comparison uses the floor, and the report shows it.
- **AC-06**: a measure without a floor gets no verdict.
- **AC-07**: fewer than two values on a side give no verdict.

## Interfaces
- New `bench/floor.py`: `key`, `setup`, `task_hash`, `measure`, `check`, `load`, `store`.
- `bench/ab.py`: `--floors DIR` (default `<results>/floors`); a `## Noise floor` section in the report.
- `compare.compare`: a null floor means no verdict; `Row` gains `enough`. A measure absent from the dict still has floor 0.

## Evidence
| AC | Test |
|---|---|
| AC-01 | `tests/test_bench_floor_ac01.py` |
| AC-02 | `tests/test_bench_floor_ac02.py` |
| AC-03 | `tests/test_bench_floor_ac03.py` |
| AC-04 | `tests/test_bench_floor_ac04.py` |
| AC-05 | `tests/test_bench_floor_ac05.py` |
| AC-06 | `tests/test_bench_floor_ac06.py` |
| AC-07 | `tests/test_bench_floor_ac07.py` |

- G0 and G0-scope: exit 0. G0b: exit 0, 469 tests, 17 skipped (the opt-in real checks); selftest 471 OK.
- G1: N/A (not configured).
- G2: `h gate full` exit 0. tdd-reviewer READY, architecture-reviewer APPROVE, security-reviewer PASS. No security scanner is configured, so none ran.
- The architecture and security reviews read 478d562. The four commits after it, which apply their suggestions, were read by the tdd-reviewer only.
- 46 deliberate breaks, all caught; one needed a new test.
- **No real Docker or paid run was made.** The tests use a stand-in for Harbor. The reading of a task's hash was checked on a saved real run.

## Merge danger
Two-way door: revert the commits. The blast radius is the benchmark only; `template/`, `install.py` and CI are untouched. **A run costs more the first time:** the first run against a base has twice the trials, within the same run cap. A quick run over one task, which is today's whole suite, no longer gives a verdict.

## Scope amendments
None.

## Known limits and follow-ups
- #135: a floor whose own trials do not match the key is still used for that run; a docs-only merge to the base measures the floor again.
- #110: keep the floor a run used with the run's data.
- #92: the cost of the first run; #107: when to measure v1.0's floor; #91: the requirement's wording.
- An edit in `ab.py` to the call of a model trial needs the stored floors deleted by hand.

## Signals
Pauses, reviewer verdicts and follow-ups ship with the chore PR after the merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_016ryALrpTF9vuK9GPcDkkLZ
