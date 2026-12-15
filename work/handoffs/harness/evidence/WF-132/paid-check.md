# WF-132 paid check (owner's option B, pause dc8bf6d21972)

2026-12-15, commit a28695e (all four text changes in), task `bench/tasks/plain-feature`, claude-sonnet-5-5,
subscription auth, cost cap $0.30 a trial, through `smoke.run_trial` with the harness agent (`paid-check.py`).
Clock checked first: 22-23 s behind an HTTP Date header, steady over a minute.

| trial | furthest phase in the signal store | stopped by | cost |
|---|---|---|---|
| 1 | normalize | cost cap $0.30 | $0.367 |
| 2 | normalize | cost cap $0.30 | $0.384 |
| 3 | normalize | cost cap $0.30 | $0.380 |

All three went past `/ticket-load` into `/ticket-normalize` and ran until the cap; none ended early. The two early
stops of WF-102 cost about $0.10 each and wrote no signal store (`../WF-102/cap-run/first/diagnosis.md`). Spent:
$1.13. Limit: the early stop was intermittent, so 3 trials show the new text does not stop the run there; they
cannot prove the old stop is gone for good. Reward 0 is expected: the cap stops each trial long before the code.
