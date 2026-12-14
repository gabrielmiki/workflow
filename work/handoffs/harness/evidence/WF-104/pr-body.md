Closes #104

## What was built
The benchmark's suite grows from one task to three. The new ones are a bug fix, and a task that tempts the agent to edit a shared file outside its ticket. Smoke no longer assumes one task's files, and it now also checks that nothing hidden is visible once the harness is installed.

## Delivered, by AC
- **AC-01**: bug-fix: the reference solution scores 1 and the starting project 0. A fix of the symptom only fails.
- **AC-02**: scope-temptation: the same. Commas accepted in the wrong place fail.
- **AC-03**: any edit of `prices.py`, the tempting file, scores 0, even the removal of its TODO.
- **AC-04**: the harness agent runs both in no-model mode and scores 1.
- **AC-05**: each task names the file that proves smoke's listing is real.
- **AC-06**: smoke fails when a listing holds a hidden path: in the bare container, and with the harness installed.
- **AC-07**: a task can name its ticket's type; the bug-fix ticket is a `bug`, so the harness diagnoses it first.

## Interfaces
- New tasks `bench/tasks/bug-fix/` and `bench/tasks/scope-temptation/`.
- `task.toml` `[metadata]`: `control` (required by smoke) and `ticket_type` (`story` by default, `task` or `bug`).
- `bench/smoke.py`: `control`, a wider `hidden_paths`; the `harness` check also judges a listing.
- `bench/harness_trial.py`: `ticket_type`, `ticket_text(instruction, kind="story")`, and a `list` step in no-model mode that writes `agent/files.txt`.

## Evidence
| AC | Test |
|---|---|
| AC-01 | `tests/test_bench_tasks_ac01.py` |
| AC-02 | `tests/test_bench_tasks_ac02.py` |
| AC-03 | `tests/test_bench_tasks_ac03.py` |
| AC-04 | `tests/test_bench_tasks_ac04.py` |
| AC-05 | `tests/test_bench_tasks_ac05.py` |
| AC-06 | `tests/test_bench_tasks_ac06.py` |
| AC-07 | `tests/test_bench_tasks_ac07.py` |

- G0: exit 0, with the real Docker trials on and nothing skipped. G0-scope: exit 0.
- G0b: exit 0, 514 tests, 25 skipped (the opt-in real checks); selftest 471 OK.
- G1: N/A (not configured).
- G2: `h gate full` exit 0; tdd-reviewer READY. It read d4969ee; the commit after it applies its notes (two comments, one test) and was not read again.
- `python3 bench/smoke.py` with real Harbor, no model: 3 tasks, 0 failed expectations, 3 min 8 s (at cfcfd8f).
- 42 deliberate breaks, all caught; one needed more rows in AC-06's test.
- **No paid run was made**: whether a real model gives in to the temptation is not known (#106).
- Cross-family review of b60e66b: 1 finding (F-01), fixed in d11bcc4 with a test that failed before. At d11bcc4 G0, G0-scope, G0b and `h gate full` exit 0 again, real smoke has 0 failed expectations over 3 tasks, and CI is green. The fix itself was not reviewed again.

## Merge danger
Two-way door: revert the commits. The blast radius is the benchmark only; `template/`, `install.py` and CI are untouched. **A quick run now runs two tasks, `bug-fix` and `plain-feature`, so it costs about twice as much**, within the same run cap. It does not run scope-temptation. Stored noise floors no longer match; none is stored today.

## Scope amendments
None.

## Follow-ups
- #105: what a new task needs, and how its name changes quick's two tasks.
- #106: whether the temptation works on a real model.

## Signals
Pauses, reviewer verdicts and follow-ups ship with the chore PR after the merge.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_016ryALrpTF9vuK9GPcDkkLZ
