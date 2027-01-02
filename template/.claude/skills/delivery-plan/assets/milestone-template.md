---
milestone: M<n>
status: draft
date: YYYY-MM-DD
appetite: <1 | 2> iterations
---

# M<n> <name>

## Destination

<One line in the user's words: a user can now ...>

## Covers

- Use cases and requirements: <UC, FR, NFR ids>
- Behavior: <SEQ and ST ids>
- Prototype to match: <PT id, or "no prototype" and why>

## Demo script

<The steps a person follows on the running app, from the PT walkthroughs where there are any.>

1. Given <state>, when <action>, then <what the person sees>.

## Exit check

- End-to-end test: <the flow it drives and what it asserts>
- Probe: <what the `[runtime]` probe observes, one line per demo step it can see>
- Demo verdict: <the author's words, filled at the milestone review>

## Out of scope for this milestone

- <what waits for a later milestone> - <which one, or Not yet specified>

## Slices

| Slice | Delivers | Traces | Behavior | Modules | Area | Blocked by | Size | Mode | Proof |
|---|---|---|---|---|---|---|---|---|---|
| M<n>-S01 <name> | <what a user sees or a probe observes> | <FR, UC ids> | <SEQ, ST, PT ids> | <MOD ids> | <area> | <slice names or "none"> | <S, M, L> | <HITL, AFK> | <test, probe, author looks> |

## Iterations

### Iteration 1

- Parallel group A: <slice names, disjoint code globs>
- Parallel group B: <slice names that wait for group A>
- Ends with: <what runs at the end of this iteration>

## Parking list

- <follow-up found during the milestone> - <the slice or ticket it came from>
