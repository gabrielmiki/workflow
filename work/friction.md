Harness v1.0, installed 2026-12-10

<!-- One row per problem. On upgrade, add a new version line and start a new table below it.
     Severity: blocks (could not go on without bypassing the harness), slows (worked, at a cost),
     noise (no cost, just wrong or confusing). Record what happened; no fixes here.
     A ticket's cost (/cost at close) is a row with Step "close" and Severity "-".
     The rules: docs/evaluation.md in the harness repository. -->

| Date | Ticket | Step | What happened | Cost | Severity |
|---|---|---|---|---|---|
| 2026-12-10 | WF-93 | install | `install.py .` refuses a target inside the harness source repository; installed into a clone and copied the files back. `--upgrade` of this running copy will hit the same refusal. | - | slows |
| 2026-12-10 | WF-93 | install | Run from a feature branch, the installer took that branch as the default: `default_branch` in config.toml and the CI workflow's `push` trigger both named `chore/93-pilot-0`; fixed by hand to `main`. | - | noise |
| 2026-12-13 | WF-104 | red | `h trace <ID> --expect red` without `--ac` exited 0 with `ok` for seven ACs, but the `[ac] run` loop had stopped at the first red test file: only AC-01's tests had run. Another AC's file had an import error that it did not show; the tdd-reviewer found it by reading. Proved each AC again with `--ac`. | - | slows |
