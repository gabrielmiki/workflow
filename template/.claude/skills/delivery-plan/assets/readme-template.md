---
status: draft
date: YYYY-MM-DD
prd: <path to the PRD>
architecture: docs/architecture/
current_milestone: M1
---

# Delivery plan: <project>

<One sentence: what this plan is and who reads it.>

## Destination

<The release this plan reaches: the driver use cases a user can complete at the end, by name and id.>

## How to read it

- Start here, then open the current milestone's file.
- A milestone is a runnable increment with a destination, a demo script and an exit check; an iteration is one week of slices; a slice is one vertical tracer bullet, the future ticket.
- Milestones and slices are named, with ids inside the name (`M1 Walking skeleton`, `M1-S03 Sign in with the dev login`).

## Cadence

| Parameter | Value | Source |
|---|---|---|
| Iteration length | <1 week> | <measured weeks, or default> |
| Parallel sessions | <n> | |
| Slices per iteration | <n> | |
| Follow-up reserve | <n%> | |
| Size bands | <S, M, L, split line> | |
| Milestone appetite | <1-2 iterations> | |

## Milestones

| Milestone | Destination | Appetite | Status | File |
|---|---|---|---|---|
| M1 Walking skeleton | <a user can now ...> | <1 iteration> | <planned, current, done YYYY-MM-DD, closed short YYYY-MM-DD> | `M1-<slug>.md` |

## Frontier

- <slice name> - <area> - <HITL|AFK>

## Decisions so far

- P1 - <what was chosen, over what> - <file that shows it>

## Not yet specified

- <later milestone or open item, as loosely as the view allows> - resolves at <the milestone review after Mn | a G question | a task the author does>

## Out of scope

- <what this plan does not deliver> - <why>

## For the harness

Branching and CI:
- One short-lived branch per slice, cut from the default branch and merged the same day; at most as many open slice PRs as parallel sessions.
- Work a milestone has not finished hides behind a fake or a flag, so the default branch always starts and passes its probe.
- Before merge, the PR and the merge queue run only the fast checks (lint, types, unit and area tests), under 10 minutes, so a slice merges minutes after its PR is ready.
- The merge queue, when kept, tests queued PRs together in one group run.
- The local gate before a PR runs the same fast checks; the full gate leaves the slice loop.
- A nightly scheduled job runs the full suite, the end-to-end tests and the demo script on the default branch; the same job runs at each milestone's exit.
- A red nightly run is the first work of the next day: revert the change that broke it or fix it, before any new slice starts.
- Harness signals ship with the slice PR, or once per iteration, instead of one chore PR per slice.
- <each line the author changed, and the repo's current setup it replaces>

Config and paths:
- .harness/config.toml: <[runtime] up, prepare, probe; [areas.*] the plan needs; docs/plan/** in extra_harness_paths>
- .github/workflows: <the fast required checks, the nightly scheduled job, the merge queue's group size, the deploy job and its secrets>
- Run kit: <one-command start, demo data, local dev login: the M1 slices that build them>
