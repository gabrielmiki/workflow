# WF-177: Preflight: fail when the Codex reviewer is older than the first version that can read under an on-request policy

## Consumer Summary
- `h preflight` (`template/.harness/bin/commands/run/preflight.py::run`) now asks every installed program of `review.executables(cfg)` whose basename is `codex` for `--version`, and fails it below `CODEX_MIN_VERSION = (0, 180, 0)` (defect #184, ADR-0008).
- `_codex_version(program, purpose, lines) -> bool` appends one line and returns its verdict:
  - `  ok   codex X.Y.Z (>= 0.180.0, for <purpose>)`;
  - `  FAIL codex X.Y.Z is older than 0.180.0, ...: <purpose> will block; upgrade codex`;
  - `  FAIL could not read the codex version (rc=N): <first output line>: <purpose> need(s) codex >= 0.180.0` (non-zero exit, no X.Y.Z in the output, or a timeout).
- `CODEX_VERSION_TIMEOUT = 10` seconds bounds the call; it is read at call time, so tests patch it.
- Invariants: a review with no `codex` runs no version call (AC-04); a `codex` that is not installed keeps only the old `warn ... is not installed` line, never a FAIL (AC-05); versions compare as integer tuples (0.99.0 < 0.180.0).
- Covers the organiser (`organiser_command`) and a codex named by path, not only `[review] command`.
- Gotcha: the running copy's `.harness/` gets the check only after a tag and `install.py --upgrade`.
- Tests: `template/.harness/tests/test_verdict.py::CodexVersionPreflight`.
- Follow-ups: FU-1 (the `rc == 0` pin) fixed in this ticket, `00f2458`; none open.

## Context
Source: defect #184 (F-005). Under a managed Codex policy that forces `approval_policy = "on-request"`, Codex 0.165 refused every command of a `codex exec -s read-only` session, reads included, so every lens failed and the review blocked at the end of the ticket. Codex 0.180 reads under the same policy (live tests of 2026-12-31, comments on #184). The first fixed version in between is unknown, so 0.180.0 is the minimum. Today `preflight.py` only checks that each program of `review.executables(cfg)` is installed (`template/.harness/bin/commands/run/preflight.py:114-120`).

### Diagnosis (bug ticket)
Reproduction: `evidence/WF-177/repro_old_codex.py` (run from `template/.harness/tests` with `PYTHONPATH="$PWD:$PWD/../bin"`) builds a scratch repo through `GitRepoCase`, sets `[review] command = "codex exec -s read-only -"`, puts a fake `codex` printing `codex-cli 0.165.0` first on PATH and calls `preflight.run`. Before the fix: `ok = True`, and no line mentions a version (`evidence/WF-177/repro-old-codex-before-fix.log`, rc=1 from the assertion).

Smallest failing input: that config line plus a `codex` on PATH whose `--version` prints `codex-cli 0.165.0`.

Hypotheses:
- H1 preflight never asks the program its version. Rule-out: a version call in `preflight.py`. **Confirmed**: `grep -n version preflight.py` exits 1 (`evidence/WF-177/diag-hypotheses.log`); the repro passes.
- H2 `review.executables` does not list `codex`, so no check could see it. Rule-out: the program is listed. **Ruled out**: `test_verdict.py::test_preflight_warns_on_missing_optional_tools` shows the reviewer command's program named with its purpose; the fix reuses that list.
- H3 Codex prints its version on stderr, so a stdout-only parser would miss it. Rule-out: the version on stdout. **Ruled out** for 0.180.0: stdout holds `codex-cli 0.180.0`, stderr is empty (`diag-hypotheses.log`). The parser still reads both streams (`proc.Run.out`), which costs nothing.
- H4 a command naming Codex by path (`/opt/bin/codex exec`) would escape a check that compares the program to `"codex"`. Rule-out: none needed, it is a design input: match the basename. Pinned by AC-01's path example.
- H5 a plain string comparison of versions ranks `0.99.0` above `0.180.0`. Design input: compare integer tuples. Pinned by AC-01's `0.99.0` example.

### ACs (approved 2026-12-31, pause 0088db9e25e9, answer A; tdd-reviewer plan: NEEDS_REVISION, folded in (AC-01 organiser row and single-FAIL wording, AC-03 timeout case, AC-05 hermetic PATH, fixture cleanup); second pass READY, its non-blocking notes folded in)
Seam for every AC: `preflight.run(cfg, configcmd.section_errors(cfg))` (the `run_preflight` helper of `template/.harness/tests/test_verdict.py`) in a `GitRepoCase` repo, with fake programs (shell scripts) in a temp dir put first on `PATH`.

- **AC-01 (regression): an old Codex fails preflight.** Given a review command whose program is `codex` and a `codex` whose `--version` prints the version below, When preflight runs, Then `ok` is False, and exactly one line in `lines` starts with `  FAIL`, and it contains `codex`, the found version, `0.180.0` and the purpose. Examples (version · config · purpose in the FAIL):
  | `codex-cli 0.165.0` | `command = "codex exec -"` | `the reviewer sessions` |
  | `codex-cli 0.99.0` (integer, not string, comparison) | `command = "codex exec -"` | `the reviewer sessions` |
  | `codex-cli 0.165.0` | `command = "<tmp>/codex exec -"` (program named by path, written with `shlex.quote`) | `the reviewer sessions` |
  | `codex-cli 0.165.0` | `command = "claude -p"`, `organiser_command = "codex exec -"`, fake `claude` on PATH | `the organiser` |
  Proof: pin+mutant — `CODEX_MIN_VERSION = (0, 180, 0)` → `(0, 165, 0)` (row 1 passes); matching `program == "codex"` instead of the basename (row 3 passes); checking only `review.settings(cfg)["command"]` instead of `review.executables(cfg)` (row 4 passes).
- **AC-02 (happy path): a Codex at or above the minimum passes.** Given `command = "codex exec -"` and `--version` printing `codex-cli 0.180.0`, then `codex-cli 0.181.2`, When preflight runs, Then `ok` is True, one `  ok   ` line contains `codex` and the found version, and no line containing `codex` starts with `  FAIL`. Proof: pin+mutant — the comparison `version < CODEX_MIN_VERSION` → `version <= CODEX_MIN_VERSION` fails the 0.180.0 case.
- **AC-03 (error): an unreadable version fails, naming why.** Given `command = "codex exec -"` and a `codex` whose `--version` (a) exits 3 after printing `boom`, (b) exits 0 printing `codex-cli dev`, or (c) sleeps past the bound `CODEX_VERSION_TIMEOUT` (a module constant, 10 s; the test patches it to 1 s and the fake sleeps 5 s), When preflight runs, Then `ok` is False, and exactly one line starts with `  FAIL`, contains the literal `could not read the codex version` and holds (a) `rc=3` and `boom`, (b) `codex-cli dev`, (c) `timed out`. Proof: pin+mutant — the unreadable branch `continue`s instead of appending the FAIL.
- **AC-04 (edge): a review without Codex is not version-checked.** Given `[review] command = "claude -p"` and a fake `claude` on PATH whose `--version` prints `nothing parseable`, When preflight runs, Then `ok` is True (as before this ticket) and no line mentions `version` or `codex`. Proof: pin+mutant — the program filter `Path(program).name == "codex"` → `True` version-checks `claude` and fails.
- **AC-05 (edge): a missing Codex keeps today's warning only.** Given `[review] command = "codex exec -"` and a hermetic PATH (a fresh temp dir with symlinks to the resolved `git` and `python3`, plus `/bin`), with a precondition assertion that `shutil.which("codex", path=<that PATH>)` is None, When preflight runs, Then the line `  warn 'codex' is not installed: the reviewer sessions will block the cross-family review` is printed, `ok` is True, and no line contains `version`. Proof: pin+mutant — dropping the `shutil.which` guard runs a missing `codex` (rc 127) and adds a FAIL.

Test fixture (from the tdd-reviewer's infrastructure notes): a helper writes fake programs to a temp dir **outside** `self.root` (inside it, `_worktree` reports the repo dirty), removed by `addCleanup(shutil.rmtree, …)`, and sets PATH with `mock.patch.dict(os.environ, …)` so nothing leaks into later tests (the repro script did leak; it is evidence, not a test). It also sets `CLAUDE_CONFIG_DIR` to a temp dir (pattern of `test_verdict.py:231-234`) so the trust warning never reads the developer's config. Row 4 of AC-01 keeps the default `mode = "lenses"`. `CODEX_VERSION_TIMEOUT` is read inside the function at call time, so the test's `mock.patch.object` takes effect.

Routes: no `[runtime]` here, so G1 is `N/A (not configured)`; every AC is `pin+mutant` and its break is saved under `mutants/` and proven killed with `h mutant` before G1 (as WF-172 did).

### Scope (approved allowed_paths)
- `template/.harness/bin/commands/run/preflight.py`: the check and `CODEX_MIN_VERSION`.
- `template/.harness/tests/test_verdict.py`: home of the preflight tests (`SettingsAndPreflight`, `run_preflight`); a new class there keeps the module view's test-imports table unchanged.
- `template/.harness/bin/commands/run/README.md`: its `preflight.py` row lists what preflight checks.
- `template/.harness/config.toml`: the commented `[review] command` example gains a note on the minimum Codex version.

Scope sweep:
- `codex` in tests, tools, install.py, bin: no hit (only the commented examples in `template/.harness/config.toml:42-43`, in scope).
- preflight callers with a review command: `tests/bench_*` run `cycle --preflight-only` in scratch installs whose shipped config has `[review]` commented out: no codex, no new line. No hit.
- New identifier `CODEX_MIN_VERSION`: no hit in tests or tools.
- `.harness/checklists/scope-sweep.md`: no items (empty list).
- Not touched: `commands/review/` (the ticket's Out), the ADR (own PR; `docs/adr/0008-codex-reviewer-under-a-managed-policy.md` is already on main).

## Impact Analysis
- Touches: `commands/run/preflight.py` (Commands layer; it already imports `commands.review.review` and `core.tools.proc`, so no new edge) · its README row · a comment in the shipped `config.toml` · tests in `test_verdict.py`.
- Riskiest: (1) a preflight that now runs an outside program: bounded by `CODEX_VERSION_TIMEOUT`, and only for an installed `codex` the review is configured to run; (2) fake programs on PATH leaking into later tests: `mock.patch.dict` plus `addCleanup`; (3) the running copy's own `h preflight` (this repo's `.harness/`, codex 0.180.0 installed) is untouched until an upgrade.
- Blast radius: harness only. A project whose reviewer is Codex below 0.180.0 now fails preflight (intended: before, it blocked at the review, after the whole ticket). Projects without Codex: no change (AC-04).
- Dependency manifest:

| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| `review.executables` | Internal code | review.py:151 | yes, on main | proceed |
| `proc.run` (timeout, `Run.out`) | Internal code | proc.py:60 | yes | proceed |
| Codex CLI ≥ 0.180 | Infra / runtime | ticket | not needed by tests (fakes) | proceed + note |

- Tracker: `h ticket sync` skipped on purpose: `[tracker] kind = "github"` reads WF-177 as #177, which has no issue behind it, and WF-171 (the tracker check) has not landed. `h ticket validate WF-177`: 1/1 valid.

## Plan
Not structural (no new module, schema or edge): no architecture-reviewer. RED for all ACs first (`[ac] red = "all"`), in a new class `CodexVersionPreflight` in `template/.harness/tests/test_verdict.py`, with a helper `_fake(name, script)` and `_preflight(config_extra, path=None)`.

Production (`preflight.py`): `CODEX_MIN_VERSION = (0, 180, 0)`, `CODEX_VERSION_TIMEOUT = 10`, a `_VERSION_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")`, and `_codex_version(program, purpose, lines) -> bool` called from `run` for each installed program of `review.executables` whose `Path(program).name == "codex"`.

- AC-01: FAIL line `codex X.Y.Z is older than 0.180.0, the first that can read under an on-request approval policy: <purpose> will block; upgrade codex`.
  - [x] rows 0.165.0, 0.99.0, path-named, organiser-only.
  - [x] mutants: `mutants/WF-177-AC-01-min.diff` (`(0, 180, 0)` → `(0, 165, 0)`), `-basename.diff` (`Path(program).name == "codex"` → `program == "codex"`), `-command-only.diff` (loop over `review.executables(cfg)` → only the program of `review.settings(cfg)["command"]`).
- AC-02: ok line `ok   codex X.Y.Z (>= 0.180.0, for <purpose>)`.
  - [x] 0.180.0 and 0.181.2. Mutant `-AC-02-le.diff`: `version < CODEX_MIN_VERSION` → `<=`.
- AC-03: FAIL `could not read the codex version (rc=N): <first line>: <purpose> need(s) codex >= 0.180.0`; a timeout's line holds `timed out` from `Run.stderr`.
  - [x] cases (a) rc=3, (b) no X.Y.Z, (c) timeout with the constant patched to 1. Mutant `-AC-03-skip.diff`: the unreadable branch returns `True` without a line.
- AC-04: [x] `claude` fake, no version/codex line. Mutant `-AC-04-filter.diff`: the filter → `True`.
- AC-05: [x] hermetic PATH. Mutant `-AC-05-which.diff`: drop the `shutil.which` guard on the version check.
- Docs (no AC, promised by Scope): [x] README `preflight.py` row names the Codex version check; [x] `config.toml` comment `# codex: 0.180.0 or later (h preflight checks it)`.

## Progress
- [x] Normalize: approved (0088db9e25e9, A); guard armed, 4 paths, 5 ACs, all pin+mutant.
- [x] Load: branch `fix/WF-177-preflight-codex-version` from `origin/main` 3ef964d; no dependencies.
- [x] Diagnosis: repro red, H1 confirmed.
- [x] RED: class `CodexVersionPreflight` in `test_verdict.py`; `h trace --expect red` exit 0, 9 assertion failures (AC-01 ×4, AC-02 ×2, AC-03 ×3); AC-04/AC-05 are pins of today's behaviour (green, each with a killing mutant). tdd-reviewer RED: READY; its optional note folded in (AC-04 marker file proves `claude --version` never runs).
- [x] GREEN: `a864aea` (AC-01, the whole version check plus tests; `h commit --ac AC-01` rc=0, first attempt). AC-02..AC-05 have no code of their own: one shared test file and one function, so AC-01's commit carries them; `h trace --ac AC-02..05` each ok. `ee17d19` docs (README row, config.toml comment). clear-review: APPROVE.
- [x] G0 `h trace` ok · G0-scope `h scopecheck` ok, no violations · G0b `h gate g0b` GREEN (729 tests OK, 34 skipped; selftest 476 OK).
- [x] Mutants (`mutants/WF-177-*.diff`), each `h mutant --test template/.harness/tests/test_verdict.py` → killed: AC-01-min, AC-01-basename, AC-01-command-only, AC-02-le, AC-03-skip, AC-04-filter, AC-05-which; after FU-1, AC-03-rc (8 in all).
- [x] G1: N/A (not configured): no `[runtime]` in `.harness/config.toml`.
- [x] FU-1 (routing A): `00f2458` test-only, AC-03 case `rc with a version`; `h commit --ac AC-03` rc=0. Gates re-run: G0 ok, G0-scope ok, G0b GREEN (729 OK, 34 skipped; selftest 476 OK).
- [x] G2: tdd-reviewer final READY (`verdict require --phase g2` exit 0; deletion question answered per AC: AC-01..03 fail on deletion, AC-04/05 are by-design pins killed by their mutants). architecture-reviewer not run (not structural), security-reviewer not run (no sensitive surface). `h gate full WF-177`: G2 GREEN (unittest + selftest 471/476 OK + module_view --check).

## Current state
- Phase: done. PR #200 merged as `eb626bc` (merge pause `38c72a17849c` resolved `merged`); `h review finalize` set `done` and released the guard. Cross-family review 6577510838 at `00f2458`: 6 lenses, 0 findings; CI green. Memory queue applied (macos-test-suite-quirks.md).
- Decisions: AC-02..05 carried by AC-01's commit (one function, one test file); no ticket sync (WF-171 not landed); the tdd-reviewer's `rc == 0` gap (FU-1) fixed in this ticket on the human's routing answer A (pause 5c2d52c4fa34), gates re-run. The FU-1 `follow_up` signal e17f3d16ff0a names the pre-rebase commit `2b217db`; the merged commit is `00f2458`.

## Next steps
1. Chore PR `chore(WF-177): harness signals` (ticket, handoff, evidence, 8 mutants, signals); the human merges it. Nothing else open.

## Resume with
- `python3 .harness/bin/h state show WF-177`

## Environment & constraints
- allowed_paths: preflight.py, test_verdict.py, commands/run/README.md, template config.toml. Fleet worker: no AskUserQuestion; questions via `h review arbitrate`.
- Test: `cd template/.harness/tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_verdict`

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | tdd-reviewer G2 (agent-json:4d79ab62c4), non-blocking gap | drop: fixed in WF-177 (commit 00f2458, routing pause 5c2d52c4fa34, A) | — |

FU-1: the `rc == 0` guard of `_codex_version` (`preflight.py:50`) is not pinned: a codex that exits non-zero while printing a valid X.Y.Z would pass if the guard were dropped, and no test fails. Fixed: AC-03 case `rc with a version` (`echo "codex-cli 0.181.0"; exit 2`, expects `rc=2`), commit `00f2458`; mutant `mutants/WF-177-AC-03-rc.diff` (drop `if res.rc == 0 else None`) killed.

## Agent Outputs

### 2026-12-31T15:10:40+00:00 — tdd-reviewer <!-- agent-json:f13b9b9b46 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The ticket's Scope says the check covers every configured review command whose program is codex: lens, organiser and arbiter. Every example puts codex in `[review] command`. An implementation that version-checks only `settings(cfg)['command']`, without reusing `review.executables`, passes all five ACs. That part of the scope is not pinned.",
        "The Then-step 'exactly one line starts with `  FAIL` and contains `codex`' can be read two ways: one codex FAIL among several FAIL lines, or one FAIL line in total. Only the second shows that `ok is False` comes from the version check and not from some other FAIL in the fixture."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add an Examples row: `command = \"claude -p\"`, `organiser_command = \"codex exec -\"`, codex prints `codex-cli 0.165.0` -> ok False, and the one FAIL line names `codex`, `0.165.0`, `0.180.0` and `the organiser`. Rename the mutant list so this row is killed by 'check only conf[\"command\"]'. Reword the Then-step to: 'ok is False; exactly one line in `lines` starts with `  FAIL`, and it contains codex, the found version, 0.180.0 and the purpose'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Not blocking: the AC does not cover a `codex --version` that hangs. `proc.run` reports a timeout as `timed_out` (proc.py:76). If preflight calls it without a timeout, it stalls instead of reporting a FAIL."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Optionally state the bound (for example a 10 s timeout constant). Add example (c): a fake codex that sleeps past the bound gives one `  FAIL` line saying the version could not be read and holding `timed out`. Use a test-sized timeout so the test stays fast.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The Given-step 'PATH holding no codex (only the system dirs needed by git)' is not hermetic. On a machine where the real codex sits next to git (for example /opt/homebrew/bin, where the 2026-12-31 live tests on Codex 0.180 likely ran), the test PATH contains a real codex. The warning then never prints, and the test fails for a reason other than the behaviour. The Given-step also needs `python3` resolvable, because REQUIRED_TOOLS checks it and a missing one makes ok False (preflight.py:107-110)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Build the test PATH from a fresh temp dir holding symlinks to the resolved `git` and `python3` only, plus `/bin` for `/bin/sh`. Add a precondition assertion `shutil.which('codex', path=<test PATH>) is None` before calling preflight, so a non-hermetic environment fails loudly as a fixture error and not as a behaviour failure.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No AC puts codex only in `organiser_command` or `[review.arbiter] command`. The ticket Scope (work/tickets/WF-177.md:18) requires those commands to be checked, and a check that reads only `[review] command` escapes every declared mutant.",
      "suggested_name": "test_preflight_fails_an_old_codex_used_only_by_the_organiser",
      "target": "template/.harness/bin/commands/run/preflight.py::run (Codex version check over review.executables)"
    },
    {
      "blocking": false,
      "missing": "No case for a hanging `codex --version` (timed_out branch of proc.run).",
      "suggested_name": "test_preflight_fails_when_codex_version_times_out",
      "target": "template/.harness/bin/commands/run/preflight.py::run (codex --version call)"
    }
  ],
  "infrastructure": [
    {
      "notes": "GitRepoCase restores only its git env vars (support.py:127-133). The repro work/handoffs/harness/evidence/WF-177/repro_old_codex.py:14-21 sets os.environ['PATH'] without restoring it and never removes the sibling `-bin` dir. Copied into the suite, that would leak a fake codex into every later test. Use unittest.mock.patch.dict(os.environ, ...) plus addCleanup(shutil.rmtree, bindir). The dir must stay outside self.root, otherwise _worktree reports the repo dirty (preflight.py:50-58).",
      "requirement": "Fake-program helper for SettingsAndPreflight (or the new class in test_verdict.py): writes an executable shell script to a temp dir outside self.root, puts that dir first on PATH, and removes both the dir and the PATH change on cleanup",
      "status": "INCOMPLETE"
    },
    {
      "notes": "This is a recommendation, not a blocking prerequisite. Build the PATH from symlinks to git and python3, plus /bin, and assert that `shutil.which('codex')` is None on it (see AC-05 suggested_fix). It belongs in the same helper.",
      "requirement": "Hermetic PATH without codex for AC-05",
      "status": "MISSING"
    },
    {
      "notes": "This is expected at RED/GREEN, as in WF-172. It is listed so the AC-01 organiser row gets its own named mutant: 'check only conf[\"command\"]'.",
      "requirement": "Mutant files for each AC under mutants/, proven killed with `h mutant`",
      "status": "MISSING"
    }
  ],
  "mode": "plan",
  "notes": {
    "evidence": "Every citation opens: work/handoffs/harness/evidence/WF-177/repro_old_codex.py, repro-old-codex-before-fix.log and diag-hypotheses.log.",
    "routes": "There is no [runtime] in /Users/mikigabriel/Downloads/03_GitHub/01_Personal/jaboticahouse-repos/workflow/workflow/.harness/run/fleet/slots/WF-177/.harness/config.toml, so probe cannot be used and pin+mutant is the right route for all five ACs. Each named mutant would turn its test red: AC-01 (0,165,0) min and `program == 'codex'`; AC-02 `<=`; AC-03 `continue`; AC-04 filter -> True (ok becomes False from the fake claude's unparseable version); AC-05 no which-guard (proc.run gives missing/127 and a 'version' FAIL line). For AC-04, `headless_trust_warning` only calls shutil.which('claude') (sessions.py:121) and never runs the fake, so its warn line has neither 'codex' nor 'version' in it.",
    "scope_sweep": ".harness/checklists/scope-sweep.md has no items, so no item id can be missing. The extra sweeps recorded in the handoff are adequate."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-31T15:12:15+00:00 — tdd-reviewer <!-- agent-json:9f6fd59457 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Non-blocking: in row 3, write the path into the config with shlex.quote, so a temp dir with a space in it still splits to one word. Row 4 depends on the default mode staying 'lenses' (review.py:85, review.py:155-158). The test must not set mode = \"single\", or the organiser command drops out of executables and the row passes for the wrong reason.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Non-blocking: 'says the Codex version could not be read' is a paraphrase, not a literal string. Name the exact substring the test will assert (for example 'could not read the codex version'), so the RED test and GREEN agree on it."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Name the literal substring. Read CODEX_VERSION_TIMEOUT at call time (preflight.CODEX_VERSION_TIMEOUT inside the function, not as a default argument value). Otherwise mock.patch on the module constant has no effect, and case (c) takes 5 s and passes or fails depending on the implementation. On POSIX, subprocess.run kills /bin/sh and waits without reading the pipes again (proc.py:73-76), so the orphaned `sleep` does not stall the test.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Non-blocking: with a fake claude on PATH, headless_trust_warning (sessions.py:121-125) reads the developer's real Claude config and may add a warn line. That line holds neither 'codex' nor 'version', so the AC holds. Setting CLAUDE_CONFIG_DIR to a temp dir in the helper would make the test fully hermetic (the pattern is in test_verdict.py:231-234).",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Non-blocking: the GitRepoCase check `true` (support.py:93) is a shell builtin, and preflight only calls shutil.which on python3 (preflight.py:107-110), so a hermetic PATH of git and python3 symlinks plus /bin is enough. The which('codex') precondition catches a non-hermetic environment.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "Fully specified in the handoff's 'Test fixture' section and written at RED. GitRepoCase restores only the git env vars (support.py:130-133), so the PATH patch must be the helper's own job. The dir must stay outside self.root because of the dirty check (preflight.py:50-58).",
      "requirement": "Fake-program helper in test_verdict.py. It writes executable shell scripts to a temp dir outside self.root, puts that dir first on PATH with mock.patch.dict(os.environ, ...), and removes the dir with addCleanup(shutil.rmtree, ...)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Now specified in the AC-05 Given-step. It belongs in the same helper and is written at RED.",
      "requirement": "Hermetic PATH without codex for AC-05 (symlinks to git and python3, plus /bin, and a which('codex', path=...) is None precondition)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Expected at RED/GREEN, as in WF-172. Each named mutant turns its row red against the current code paths (review.py:151-169, preflight.py:114-120).",
      "requirement": "Mutant files under mutants/ for the named breaks, proven killed with h mutant before G1. The breaks are: AC-01 min (0,165,0), `program == \"codex\"`, and checking only settings()[\"command\"]; AC-02 `<=`; AC-03 `continue`; AC-04 filter -> True; AC-05 no which-guard",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "plan",
  "notes": {
    "evidence": "Every cited path opens: work/handoffs/harness/evidence/WF-177/repro_old_codex.py, repro-old-codex-before-fix.log and diag-hypotheses.log.",
    "previous_findings": "All folded in, in work/handoffs/harness/WF-177-preflight-codex-version.md. (1) AC-01 has the organiser row (claude in command, codex in organiser_command, purpose 'the organiser') and the 'only settings()[\"command\"]' mutant, which closes the blocking gap. (2) AC-01 says one FAIL line in total; test_verdict.py:182 shows the GitRepoCase baseline has no FAIL, so this is achievable. (3) AC-03 has case (c) with CODEX_VERSION_TIMEOUT (10 s, patched to 1 s, fake sleeps 5 s) asserting 'timed out', which proc.run reports at proc.py:75-76. (4) AC-05 has the hermetic PATH and the precondition. (5) The fixture now uses an outside temp dir, patch.dict and rmtree cleanup.",
    "routes": "There is no [runtime], so probe is unavailable and G1 is N/A. pin+mutant fits all five ACs, and each has a named break.",
    "scope_sweep": ".harness/checklists/scope-sweep.md has no items, so no item id can be missing."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T15:20:02+00:00 — tdd-reviewer <!-- agent-json:6d4721adf7 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Accepted deviation, not a defect. One file carries the tags of all five ACs, and `[ac] run` (.harness/config.toml:33) runs the whole file. So the AC-01 GREEN trace also runs the AC-02 and AC-03 tests, which are still red. The plan gate approved this: allowed_paths names only this test file, and a new file would change the module view's test-imports table. The mitigation (implement the whole version check in the AC-01 commit) holds up. The cost that remains: a wording slip in the AC-02 ok line or the AC-03 unreadable line uses up an AC-01 attempt. Before the first `h commit --ac AC-01`, run all three tests (test_verdict.py:284, :307, :319) once. Also decide now how the GREEN steps for AC-02 and AC-03 are recorded, because they will have no code change of their own.",
      "suggested_name": "n/a",
      "target": "template/.harness/tests/test_verdict.py:247-354 (CodexVersionPreflight, tags AC-01..AC-05 in one file)"
    },
    {
      "blocking": false,
      "missing": "Optional extra check, not a defect. The Then-step (no line mentions version or codex) is checked against the printed preflight lines, which are the outside observation for a claim about what is printed. The AC title also says claude is never version-checked, and that is only seen through preflight's own output. An implementation that ran `claude --version` and then dropped the result for non-codex programs would pass. A cheap outside check: make the fake claude write a marker file in self.bindir when called with --version, and assert the marker does not exist.",
      "suggested_name": "test_a_review_without_codex_is_not_version_checked (marker assertion added in place)",
      "target": "template/.harness/tests/test_verdict.py:337-342 (AC-04)"
    }
  ],
  "infrastructure": [
    {
      "notes": "test_verdict.py:258-259. mkdtemp sits outside the repo, so _worktree stays clean, and rmtree is registered.",
      "requirement": "fake-program dir outside self.root, cleaned up by addCleanup",
      "status": "EXISTS"
    },
    {
      "notes": "test_verdict.py:252-256 and :278. Both use mock.patch.dict and are restored in LIFO order before GitRepoCase puts back its GIT_* vars (support.py:130-133). Nothing leaks into later tests.",
      "requirement": "PATH and CLAUDE_CONFIG_DIR isolation",
      "status": "EXISTS"
    },
    {
      "notes": "test_verdict.py:274-276. AC-01 rows 1 and 2, both AC-02 subtests and all three AC-03 subtests reuse one config, so they skip commit_all. Configs that differ (AC-01 rows 3 and 4) commit.",
      "requirement": "re-commit guard for repeated subtest configs",
      "status": "EXISTS"
    },
    {
      "notes": "test_verdict.py:327 uses create=True, so the RED failure is an assertion. GREEN must define the constant in preflight.py and read it inside the function at call time. A default argument (`timeout=CODEX_VERSION_TIMEOUT`) would bind 10 s at import, the 1 s patch would have no effect, and the timeout case would pass only after sleeping 5 s, with no 'timed out' in its line. This is expected production work, not missing test infrastructure.",
      "requirement": "CODEX_VERSION_TIMEOUT patch point",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": [
    "I ran nothing; all of this comes from reading the code. The planned line formats satisfy every assertion. AC-01's FAIL line holds 'codex', the version, '0.180.0' and the purpose, and it starts with '  FAIL' as _fails (test_verdict.py:281-282) expects. AC-02's '  ok   codex X.Y.Z (>= 0.180.0, for ...)' matches exactly one line (:314-316), since no other ok line contains codex. For AC-03: (a) out is 'boom\\n', so the line has 'rc=3' and 'boom'. (b) has rc=0 and 'codex-cli dev'. (c) proc.run returns Run(124, stderr='timed out after 1s: ...') with empty stdout (proc.py:75-76), so the first line of Run.out contains 'timed out'.",
    "Exactly one FAIL holds in every AC-01 row. The DEFAULTS organiser_command is '' (review.py:87), so rows 1-3 list codex once. Row 3 names it by path, a separate key from any codex on PATH. In row 4 the claude program is not codex, so it is not version-checked. The other lines are warnings only (node missing, untrusted workspace, review.py:161 and sessions.py:121-125), and none of them contains 'version' or 'codex', which keeps AC-04 and AC-05 clean.",
    "Timeout case: on POSIX, subprocess.run kills /bin/sh and returns after about 1 s. The orphaned `sleep 5` holds only a closed pipe and does not block the run or later tests. Even so, GREEN should pass input='' to proc.run: input=None inherits stdin (proc.py:66), and a real codex could then wait on stdin until the timeout.",
    "AC-05's hermetic PATH (symlinks to the resolved git and python3 plus /bin) already passes in the RED trace, so git works through the symlink on this machine. With the 'missing codex' precondition, the dropped-which mutant gives rc 127 and a 'could not read the codex version' FAIL, which the `version` absence check catches."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T16:10:43+00:00 — tdd-reviewer <!-- agent-json:4d79ab62c4 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_verdict.py:319 test_an_unreadable_codex_version_fails_naming_why stays green without the `res.rc == 0` guard at preflight.py:50. None of the cases has a non-zero exit with valid X.Y.Z text: case (a) prints `boom`, which the regex never matches, and in the timeout case stdout is empty and the stderr `timed out after 1s: ...` has no X.Y.Z. So a codex that exits non-zero but prints `codex-cli 0.181.0` would pass preflight if the guard were removed, and no test would notice. The behaviour is not in any AC's Examples, so this does not block.",
      "suggested_name": "test_an_unreadable_codex_version_fails_naming_why, subtest 'rc with version': script `echo \"codex-cli 0.181.0\"; exit 2`, expecting one FAIL line holding `could not read the codex version` and `rc=2`",
      "target": "template/.harness/bin/commands/run/preflight.py:50 (`if res.rc == 0 else None`)"
    },
    {
      "blocking": false,
      "missing": "Not tested, cosmetic or defensive only. No test reaches the empty-output fallback: every case writes to stdout or stderr, and the timeout case always fills stderr. No test pins the `input=\"\"` stdin detach either, because the fakes never read stdin. Neither line is an AC claim.",
      "suggested_name": "test_an_unreadable_codex_version_fails_naming_why, subtest 'silent': script `exit 1`, expecting `no output` in the FAIL line (optional)",
      "target": "template/.harness/bin/commands/run/preflight.py:52 (`or [\"no output\"]`) and :49 (`input=\"\"`)"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_verdict.py:250-279: mkdtemp outside the repo, mock.patch.dict for both env vars, addCleanup(shutil.rmtree). Nothing leaks into later tests.",
      "requirement": "Fake-program dir outside self.root, PATH and CLAUDE_CONFIG_DIR isolation, cleanup",
      "status": "EXISTS"
    },
    {
      "notes": "test_verdict.py:348-351: symlinks to git and python3 plus /bin, and the `shutil.which('codex', path=...)` precondition.",
      "requirement": "Hermetic PATH without codex for AC-05",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-177-AC-0{1-min,1-basename,1-command-only,2-le,3-skip,4-filter,5-which}.diff. The caller reports `h mutant ... --test template/.harness/tests/test_verdict.py` gave `killed` for each. I read AC-03-skip.diff, which matches the planned break. I could not rerun the others.",
      "requirement": "Named mutants per AC, proven killed",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "deletion_per_ac": {
      "AC-01": "Yes, a test fails. If the `elif Path(program).name == \"codex\"` call (preflight.py:151-152) or `_codex_version` (preflight.py:46-63) is deleted, `ok` is True and there is no FAIL line, so test_verdict.py:301 and :303 fail on every row. If the minimum is lowered to (0,165,0), row 1 fails. If the filter becomes `program == \"codex\"`, row 3 (codex named by path) fails. If only `[review] command` is checked, row 4 (organiser) fails.",
      "AC-02": "Yes, a test fails. Deleting the check removes the `  ok   codex X.Y.Z` line, so test_verdict.py:316 sees len 0 and fails. Changing `<` to `<=` (preflight.py:58) turns the 0.180.0 subtest into a FAIL, so :313 fails.",
      "AC-03": "Yes, a test fails. If the unreadable branch (preflight.py:51-55) is deleted or skipped, `ok` stays True and there is no FAIL line, so :330 and :332 fail in all three cases. If the timeout stops being read at call time, the timeout case loses `timed out` (the patch to 1 s is applied at :327). Only the `rc == 0` guard on line 50 is deletion-insensitive (see coverage_gaps).",
      "AC-04": "Deleting the implementation leaves this test green, and that is by design: AC-04 pins today's behaviour so the change does not over-reach. What it is sensitive to is the filter. With `Path(program).name == \"codex\"` changed to `True`, `claude --version` runs, which creates the marker at :343, adds a version FAIL and sets ok False (:342, :344). So it is not vacuous for the line it guards (preflight.py:151).",
      "AC-05": "Deleting the implementation leaves this test green, and that is by design: AC-05 pins today's warning. What it is sensitive to is the `shutil.which` guard (preflight.py:149). Without that guard, the version check runs a missing codex (rc 127) and adds a `could not read the codex version` line, so :356 fails. The mutant's `killed` result is consistent with this."
    },
    "other_checks": "No new public function: `_codex_version` is private and reached through `preflight.run`, and every AC tests it through that seam. Each test carries exactly one `@ac(WF-177:AC-NN)` tag (test_verdict.py:285, :308, :320, :338, :345-347). Tests sit in template/.harness/tests/test_verdict.py, as the plan allows. Neither AGENTS.md nor `[gates] full` sets a coverage floor, so none can be lowered. The docs changes are in scope: the README preflight row and config.toml:45 `# codex: 0.180.0 or later (h preflight checks it)`. review-focus: R-01 holds, since preflight.py imports only `commands.review` and core modules it already used (preflight.py:32-38) and adds only stdlib `re`. R-02 holds, with no private references. R-03 does not apply, since the change does not touch the guard, Tier B or hooks.",
    "ran_nothing": "I read the files only, using the paths given. I ran no tests or mutants: the G0/G0b/mutant results are the caller's evidence."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- The first RED run errored instead of failing: `commit_all` raised "nothing to commit" when two subtests wrote the same config. Root cause: a fixture that committed unconditionally. Caught by reading the RED failures (errors, not assertions); fixed by committing only on a changed config.
- The tdd-reviewer at G2 found an unpinned guard (`rc == 0`) after G0..G2 were green: FU-1.
### Finding files
- None: `review.executables` and `run_preflight` were named in the ticket and an existing test.
### Missing automated checks
- `/ac-red`'s one-AC-per-file rule conflicts with an approved scope that names one test file, and nothing flags it at normalize. `h state init` could warn when several ACs share one test glob.
### Standards
- Each conjunct of a guard expression (`rc == 0 and ...`) gets its own mutant in the plan, not only the branch it guards.
### Expensive calls
- A full read of the handoff after compaction (37 KB, mostly agent JSON); a sectioned read is enough.
### Instructions that changed nothing
- None.
### Missing information
- The first Codex version that reads under an on-request policy is unknown (between 0.165 and 0.180): 0.180.0 is a safe minimum, not an exact one.
### Memory queue
- macos-test-suite-quirks.md: in GitRepoCase fixtures, `commit_all` fails on an unchanged tree; commit only when the written text changed.
