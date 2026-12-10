# core/tools/ — Tools (Core layer)

**Holds:** Time, path globs, shell and git, the secret scan, the AC runner.

**A module belongs here when:** Every group may use it. Checked: it imports only other tools, and only `proc` starts an outside program.

The rules are in ADR-0005 and ADR-0006; the module view is `docs/architecture.md`.

| Module | Status | Why |
|---|---|---|
| `clock.py` | NEW | Time, one way: `now()` (UTC), `stamp()` (what every record stores, ISO 8601 to the second) and `parse()` (a stamp back to a timezone-aware moment; `Z` and a missing zone are UTC); `EPOCH`, what a record with no time counts as |
| `globs.py` | NEW | The glob language for repository paths (ADR-0005): `glob_to_re` (`*` stays in one folder, `**` crosses folders, a trailing `/` means everything beneath) and `matches_any`. Pure; used by `scope`, `config`, `production`, `state`, `gate`, `mutant`, `preflight`, `commit` and `actrace` |
| `proc.py` | NEW | Shared tools: `{name}` placeholder filling, quoting, shell runs with timeouts, git, `read_input` (a file, or `-` for stdin), `default_base` (what a branch is compared with: `origin/<default branch>` when it exists here), `commits` (author date and files per commit on the branch; `GitError` when git log fails), `pid_alive` |
| `scan.py` | NEW | What must never be published: the credential shapes plus `[review] scan_patterns` (personal data). `find` names the kinds in a text, `find_in_file` the `file:line: kind` places; never the value. Used by every review publish and by `h fleet scan` |
| `acrun.py` | NEW | The AC test runner, for G0 (`run_files`: an AC's tagged files, absolute) and `h mutant` (`run_test`: one test id in a worktree; `[mutant] run` defaults to `[ac] run`). `settings` is the one check of `[ac]`'s runner and `[mutant]` (`h config` runs it); `mutant_runner` refuses when there is no runner. A run that ran no test (`ac.no_tests_exit_codes`, `ac.no_tests_patterns`) is never green, and a mutant's run `failed` only on a `fail_exit_codes` code with a test run. One placeholder set: `{ticket}` in both, `{files}` for G0, `{test}` and `{root}` for the mutant |
