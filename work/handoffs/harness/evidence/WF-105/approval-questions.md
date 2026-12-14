# Where a real run asks, and what it was told

From the signal stores of the paid quick run `20261212T162843Z-81c0fc0-a03e60b` (WF-126; model `claude-sonnet-5-5`; local, gitignored).
Both trials put a decision with options inside the AC approval, and both got the fixed answer.

- Trial a, `human_pause` class `ac_approval`: "Decision for you: all tests live in the one file tests/test_wordfreq.py. …"
  Resolution: `approve`.
- Trial b, class `ac_approval`: "Decision needed (tdd-reviewer blocking gap): … A: keep all tests in tests/test_wordfreq.py … B: also allow
  tests/test_wordfreq_top_*.py … Recommendation: A. Reply with approve (A…". Resolution: `approve`.
- Trial b, class `routing`, later: "Also confirm the earlier approval (pause bbb97365d717): your reply was a bare "approve", and I took it as option A".

The harness asks for this: `template/.claude/commands/ticket-normalize.md:8`, "The only pause is the approval in Step 1c."
The simulated human cannot answer there: `bench/simulated_human.py:141`, an `ac_approval` gets `approve` before the script is read.
