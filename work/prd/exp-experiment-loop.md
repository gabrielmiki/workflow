# PRD: Experiment loop, run records and skill feedback

- Issue: none yet (local tickets WF-163 to WF-167) · Related: docs/evaluation.md, the `/skill-eval` skill from `experiments/`
- Status: draft 2026-12-23 (decided in conversation; not yet approved) · Scope: feature (author tooling, not installed in pilots except one command)

## Goals
- Refine workflow ideas on real pilot projects, with the data of each run captured without a person writing it up.
- Give feedback on a run (text and screenshots) that stays tied to the exact version of the skill that ran.
- Turn that feedback into `/skill-eval` cases, so a problem seen in use becomes a permanent check.

## Non-goals
- The benchmark (`bench/`). It is being separated and is not touched here.
- Changing the friction log. It stays for problems of the harness machinery; skill feedback lives in run records.
- Writing the experiment branch (`exp/upstream-chain`) itself. It starts after these tickets.
- A model-written analysis made automatically at the end of a session. It is made only on request.

## Requirements register

### Functional
- **FR-EXP-01** A script reads one session transcript and writes a run record under `private/runs/`: `meta.json`
  (project, session id, skill, date, a hash of the skill's files, tokens) and `run.md` (the author's messages
  verbatim and the files the run wrote), with no model call.
- **FR-EXP-02** A command adds feedback to a run record: text, a tag (`liked`, `fault`, `request`, `test-idea`,
  `note`) and optional image files, which are copied into the record.
- **FR-EXP-03** The skill-eval tool and its lessons live in `tools/`, and run from there.
- **FR-EXP-04** Feedback tagged `test-idea` that has not been used is listed per skill, and one command turns an
  item into a draft `/skill-eval` case that cites its run and item.
- **FR-EXP-05** The run notes and the feedback log already collected are converted into run records, so earlier
  experiments are not lost.

### Non-functional
- **NFR-EXP-01** Nothing from a run record is committed: records, transcripts, images and the converted notes stay
  in `private/`, and tests use made-up transcripts.
- **NFR-EXP-02** The scripts use the standard library only, Python 3.11+, as the rest of `tools/`.
- **NFR-EXP-03** Capture is idempotent: running it twice on one transcript leaves one record.
