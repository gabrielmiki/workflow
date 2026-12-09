# workflow

A portable harness that drives coding agents through one ticket at a time, with the rules that
must hold enforced by machinery rather than by instructions.

## Tickets and scope

**Ticket**:
One unit of work (story, task or bug) with Gherkin acceptance criteria and its dependencies.
_Avoid_: issue, task (as a generic word)

**Ticket status**:
Where a ticket stands: draft, in_progress, paused, aborted, in_review or done. Only the human
makes a ticket done.

**AC** (acceptance criterion):
One Given/When/Then scenario of a ticket, with exactly one Then; the unit of RED and GREEN.

**Area**:
A named part of the target project, with its own paths, test dirs and loop.
_Avoid_: module, package, component

**Loop**:
How an area's work is proven: `tdd` (test first) or `verify-only` (verify commands only).

**Scope**:
The approved `allowed_paths` of a ticket; the only places its run may write.

**Armed**:
A ticket whose scope is enforced by the guard (status in_progress or in_review).
_Avoid_: active, locked

**Live**:
A ticket not yet done or aborted, armed or not; its scope still holds back colliding parallel work.
_Avoid_: open, active

**Amendment**:
A recorded, reasoned and budgeted widening of an armed scope.
_Avoid_: scope change, override

**Tier A**:
The project's foundation paths, denied to write tools in every session.

**Tier B**:
The harness's own machinery and the signal store, denied to write tools while a ticket is armed.

**Evidence file**:
A file a run may write but never commits on the feature branch; it ships in the chore PR.
_Avoid_: always-allow file

**Guard**:
The pre-write check that refuses writes outside the scope, Tier A/B writes and raw commits.

## Proof and gates

**Gate**:
A mechanical check a ticket must pass before the next step, run cheapest first
(G0, G0-scope, G0b, G1, G2).
_Avoid_: check (for these specifically), stage

**Proof route**:
How an AC is shown to matter at runtime: `probe`, `pin+mutant`, or `none` with a reason.

**Mutant**:
A saved deliberate break; it is killed when the AC's test fails on it.

**Verdict**:
The structured judgement a reviewer agent files on a ticket for a phase.
_Avoid_: review result, approval

**Handoff**:
The per-ticket document that carries the plan, agent outputs and evidence between sessions
and to the human.
_Avoid_: notes, report

**Follow-up**:
Work found during a ticket that belongs elsewhere, routed as a new ticket, a comment on another,
a bundle, or a drop.

## Review

**Forge**:
Where PRs live for the review: `github`, or `none` for local branches only.

**Lens**:
One independent review session with one concern: security, requirements, architecture,
test-coverage, regression or performance.
_Avoid_: reviewer (for a lens), pass

**Organiser**:
The step that may only group the lenses' findings, never add or reword them.

**Review receipt**:
The record of a ticket's one cross-family review and the step it has reached: pending, blocked,
published, disposed, final or merged.
_Avoid_: review state, review result

**Finding**:
One defect a lens reports, with a severity and a confidence.
_Avoid_: comment, issue

**Disposition**:
The implementer's recorded answer to a finding: fixed, rejected with evidence, or escalated.

**Must-escalate**:
A finding category (security, data loss) that only the human may settle.

**Arbiter**:
An optional second model whose opinion is attached to a question for the human; advice only.

**Canary**:
A measurement of the lenses against planted defects and their clean twins.

## Signals and learning

**Signal**:
One append-only record of something that happened in a run (gate failure, amendment,
verdict, pause, phase change).
_Avoid_: event, log entry

**Signal store**:
The per-checkout file of signals; the retro's only input.

**Human pause**:
A signal recording a question only the human can answer, and later its answer.
_Avoid_: question, escalation (for the record)

**Answered**:
A human pause with a non-blank answer recorded; a later answer replaces an earlier one.
_Avoid_: resolved (for a pause)

**Relayed**:
A human pause whose answer the fleet lead holds but the worker has not recorded yet: no longer
waiting on the human, not yet answered.

**Retro**:
The loop that proposes harness changes from the signals; the human approves each one.

**Chore PR**:
The post-merge PR that ships a ticket's signals and handoff, never on the feature branch.

## Fleet

**Fleet**:
Several ticket runs at once under one lead session.

**Lead**:
The session that watches the workers, relays their questions and compacts them.
_Avoid_: orchestrator, manager

**Worker**:
One ticket run inside a slot and its own tmux window.

**Slot**:
The isolated checkout one worker runs in, with its own signal store and inbox. A slot is made by
the `[worktree] tool`; not every worktree is a slot.
_Avoid_: sandbox

**Checkpoint**:
A point in a run where compaction is safe (C1 before RED, C3 before close).

**Scorecard**:
A per-ticket account of wall-clock time: the whole run, the human's waits on pauses, and the
unexplained gaps listed for a human to label. Time by phase is the retro's summary, not the scorecard.

## Harness code

**Layer**:
One of the three levels the modules of `.harness/bin/` sit in: Core, Commands, Entry. A module
imports only from the layer directly below its own, or from its own without closing a cycle; no
import skips a layer. Inside a layer, modules sit in groups (for example Rules, which must stay
pure) that are for reading only (ADR-0005).

**Port**:
The one module that stands for an outside tool that differs between projects: the forge, the
tracker or the agent sessions. A project swaps the tool behind it without changing the rest.

## Reference project

**refproj**:
The fully filled example target project used as the acceptance fixture; ticket prefix `REF`.
