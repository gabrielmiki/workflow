# The first cap run did not reach a cap (2026-12-12, head 2383e26)

`python3 bench/ab.py v1.0 HEAD --level quick --trial-cap 0.50 --run-cap 0.90`: exit 0, $0.21 in all.

| trial | cost | agent time | cycle exit | capped | signal store |
|---|---|---|---|---|---|
| 01 a (v1.0) | $0.105 | 17.6 s | 3 | null | none |
| 02 b (head, the same harness tree) | $0.104 | 18.1 s | 3 | null | none |

Exit 3 is `h cycle`'s "the agent exited 0 without reaching in_review", so nothing killed it. There is no signal store, so
`/ticket-normalize` never started: the agent ended its session after loading the ticket. Their transcripts were not
kept, so its last message is not known. `/ticket-load` ends with "Summary, then stop", which `/ticket-run` overrides;
the likely reading is that the agent followed the first. The classification is right: a result, not completed.

One more trial, outside Harbor: the same `harness_trial.run` and image, v1.0, in a throwaway container with the
transcript kept, cost cap $0.30. The agent went on past `/ticket-load` to `/ticket-normalize` and a tdd-reviewer, and
the cap fired:

    reads at 16.7, 31.8, 47.0, 62.1 and 77.3 s; at 77.4 s `h cycle` ended with 137; the stop returned at 79.4 s
    capped: {"by": "cost", "limit": 0.3}; cost $0.337; then the store copy and the closing read
    processes left in the container: sleep infinity (its PID 1)

So the stop works on a real agent. What is not yet shown is the same through Harbor and `ab.py`, with the second trial
never starting. Spent so far on this ticket: $0.55.
