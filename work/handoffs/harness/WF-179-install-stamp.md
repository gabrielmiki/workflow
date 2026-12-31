# WF-179: Install: leave a stamp in the project naming the harness source it was installed from

## Consumer Summary
- **What it produces:** every `install.py` run that writes anything else (new, replaced or deleted files, or the `.gitignore`/`.gitattributes` block) also writes `<target>/.harness/install-stamp.toml`. It is never written by a dry run (that prints `  would write .harness/install-stamp.toml`), by a refused run or by a re-run with nothing to do. Output line: `  add` (no stamp before) or `  update`.
- **Format** (TOML, header comment `# Written by install.py; do not edit. ...`): `mode` (`"install"` | `"upgrade"`), `branch` (`""` on a detached HEAD or when not a checkout), `commit` (40 hex, `""` when the source is not its own git checkout), `dirty` (bool; omitted when unknown), `installed` (`YYYY-MM-DDTHH:MM:SSZ`, UTC).
- **Interfaces (install.py):** `STAMP = ".harness/install-stamp.toml"`; `STAMP_SOURCES = ("template", "ci", "install.py")`; `source_facts() -> dict` (`{"branch", "commit"[, "dirty"]}` of `HERE`); `stamp_text(mode: str, facts: dict, now: datetime) -> str`.
- **Invariants:** "a checkout" means `git rev-parse --show-toplevel` in the source resolves to the source folder itself, so an export nested in another repository stamps `commit = ""`. `dirty` looks only at `STAMP_SOURCES`, ignoring `__pycache__`/`*.pyc`. The stamp is outside `plan()` and `HARNESS_OWNED`: it is never a conflict and never an `upgrade_blockers` entry.
- **Gotchas:** the stamp is a tracked file of the target (`docs/architecture-allocation.md`: generated, tracked, denied (B)), so every install or upgrade that writes changes it. Nothing reads it yet. Test helpers: `tests/install_stamp_support.py::StampCase` (hermetic git env, scratch source copied from the working tree).
- **Follow-ups:** WF-180 hardens the stamp tests (FU-1, FU-2).

## Context
`install.py` leaves no trace of the harness source it copied, so a project installed from a feature branch looks the same as one installed from `main`, and a run captured later can only name whatever the source checkout holds then. This ticket makes every install or upgrade that writes files also write `.harness/install-stamp.toml` in the target. Source: issue #189. Trace: NFR-91-03 (ASSUMPTION, as WF-157/162/177).

### Stamp format
```toml
# Written by install.py; do not edit. Names the harness source of the last install or upgrade.
mode      = "install"            # or "upgrade"
branch    = "main"               # "" on a detached HEAD or when the source is not a git checkout
commit    = "<40 hex>"           # "" when the source is not a git checkout
dirty     = false                # uncommitted (or untracked) changes under template/, ci/ or install.py; omitted when unknown
installed = "2026-12-31T15:00:00Z"
```
"The source is a git checkout" means `git -C <source> rev-parse --show-toplevel` succeeds and resolves to the source folder itself: an export nested inside some other repository is not a checkout (else it would stamp that repository's commit).

### ACs (DRAFT; tdd-reviewer plan NEEDS_REVISION, revised, re-review READY)
Test seam for every AC: `tests/install_stamp_support.py` builds a scratch harness source by copying this checkout's **working-tree** `install.py`, `ci/` and `template/` (skipping `__pycache__/` and `*.pyc`, so a mutant applied to the working tree reaches it; never `git archive`) into a temp folder, optionally `git init -b main` + commit, then runs `python3 <source>/install.py <target> --ci none …` as a subprocess against a fresh `git init` target. Every git call and the install subprocess run with `GIT_CONFIG_NOSYSTEM=1`, an empty `GIT_CONFIG_GLOBAL` and a fixed author/committer (as `tests/test_install.py:21-33`), and `GIT_CEILING_DIRECTORIES` set to the temp root. Each AC file makes its own temp folders. Seam: the `install.py` command line.

Rules every AC relies on:
- **When the stamp is written**: iff the run writes anything else: `new`, `replace` or `delete` is non-empty, or the `.gitignore` or `.gitattributes` block is added. Never in a dry run, never when the run is refused (conflicts without `--skip-existing`, or `upgrade_blockers`).
- **Its output line**: `  add .harness/install-stamp.toml` when the target had no stamp, `  update .harness/install-stamp.toml` when it had one, `  would write .harness/install-stamp.toml` in a dry run that would write anything.
- **`installed`** is a TOML string `YYYY-MM-DDTHH:MM:SSZ` (UTC, one-second resolution), checked to lie in `[floor(start), ceil(end)]` of the test's own clock around the run.

- **AC-01 (happy path): an install writes the stamp.** Given a source that is a clean git checkout on `main` at commit C, and an empty git repository · When `install.py <target>` runs · Then it exits 0, `<target>/.harness/install-stamp.toml` starts with the `# Written by install.py; do not edit.` comment and parses (tomllib) to exactly the keys `mode = "install"`, `branch = "main"`, `commit = C`, `dirty = false`, `installed` (per the rule above), and the output has `  add .harness/install-stamp.toml`. Case (b), `--skip-existing`: a target holding its own `AGENTS.md` → exit 0, `keep AGENTS.md`, the stamp written with `mode = "install"`. Seam: CLI. Proof: pin+mutant — the stamp write in `install()` is dropped.
- **AC-02 (upgrade): an upgrade rewrites the stamp.** Given (a) a target installed from C1 and committed, its stamp then edited by hand and left uncommitted, and the source moved to C2 with a changed harness-owned file (`template/.claude/hooks/pretooluse.py` gains a comment line); (b) the same but the stamp deleted and the deletion committed (an install from before this ticket) · When `install.py <target> --upgrade` runs · Then it is not refused (no `upgrade is refused` line; exit 0, or 3 only if the installed selftest fails, never 1), `replace .claude/hooks/pretooluse.py` is listed, the stamp holds `mode = "upgrade"`, `commit = C2`, and the output has `  update .harness/install-stamp.toml` in (a), `  add .harness/install-stamp.toml` in (b). Case (c): an upgrade refused because a ticket is armed (exit 1) leaves the stamp's bytes unchanged. Seam: CLI. Proof: pin+mutant — `mode` is always `"install"`. (The "uncommitted stamp is not a blocker" clause is a regression pin: `upgrade_blockers` already ignores it, so that mutant is not expected.)
- **AC-03 (edge): a re-run with nothing to do leaves the stamp alone.** Given a target just installed from the same source, and committed, whose stamp is then replaced by a sentinel (an older stamp, `installed = "2000-01-01T00:00:00Z"`) and committed, so a same-second rewrite is still visible · When `install.py <target>` runs again; (b) `--upgrade`; (c) `--skip-existing` · Then each exits 0, the stamp's bytes equal the sentinel, the output says `Nothing to do` and has no `install-stamp` line. Seam: CLI. Proof: pin+mutant — the write condition on the stamp becomes `True`.
- **AC-04 (edge): a dry run writes no stamp.** Given (a) an empty git repository; (b) an installed target, committed, whose stamp is replaced by the sentinel and committed, with a harness-owned file changed in the source · When `install.py <target> --dry-run` (a), `--upgrade --dry-run` (b) runs · Then exit 0, no `upgrade is refused` line, the output has `  would write .harness/install-stamp.toml`, and (a) the target still holds only `.git`; (b) the stamp's bytes equal the sentinel and `git status --porcelain` is empty. Seam: CLI. Proof: pin+mutant — the `dry_run` guard on the stamp write is removed.
- **AC-05 (edge): a source with uncommitted changes is marked dirty.** Given a clean source checkout (which also tracks a `notes.md` at its root), then (a) an uncommitted edit to a tracked file under `template/`, (b) an untracked new file under `template/`, (c) only an untracked `template/.harness/bin/__pycache__/x.pyc`, (d) only an uncommitted edit to `notes.md` · When `install.py <target>` runs into a fresh target each time · Then `dirty` is `true` for (a) and (b), `false` for (c) and (d). Seam: CLI. Proof: pin+mutant — the pathspec `-- template ci install.py` is dropped from the source's `git status`, so (d) reads dirty.
- **AC-06 (error/edge): a source that is not a git checkout still installs.** Given (a) a source exported without `.git` in a temp folder outside any repository (asserted: `git -C <source> rev-parse` fails); (b) the same export nested in a subfolder of an unrelated git repository (below the ceiling) with its own commit (asserted: `git -C <source> rev-parse --show-toplevel` resolves to that outer repository); (c) a git source on a detached HEAD at commit C · When `install.py <target>` runs · Then it exits 0 with `h config: ok`; the stamp holds `commit = ""`, `branch = ""` and no `dirty` key in (a) and (b), and `commit = C`, `branch = ""`, `dirty = false` in (c). Seam: CLI. Proof: pin+mutant — the "toplevel is the source itself" check is removed, so (b) stamps the outer repository's commit.

Proof routes: `[runtime]` is not configured, so G1 is N/A; every AC is `pin+mutant` (the pin passing, and killed by the named break in `install.py`). No `none` routes.

## Impact Analysis
- Touches: `install.py` (new `STAMP`, `STAMP_SOURCES`, `source_facts()`, `stamp_text()`; `install()` writes the stamp; module docstring) · `tests/install_stamp_support.py` + `tests/test_install_stamp_ac01..06.py` (new) · `tests/test_install.py::InstallTable` (installed list gains the stamp) · `docs/architecture-allocation.md` (one install-table row).
- Riskiest: (1) the "something was written" condition: a stamp written on a no-op re-run would make every re-run dirty the target (AC-03); (2) the source's git calls run in `HERE`, which may be an export inside another repository (bench) or not a repo at all: `rev-parse --show-toplevel` must resolve to `HERE` itself, both sides resolved (macOS `/var` → `/private/var`) (AC-06); (3) the stamp must never trip `upgrade_blockers` (it sits outside `HARNESS_OWNED` and `.claude/hooks/`) and must not enter `plan()`, where an upgrade would keep it as a conflict (AC-02); (4) cost: each non-dry `--upgrade` in a test runs the installed `h selftest` (~2 min alone): three in AC-02/03, no subprocess timeout.
- Blast radius: every project installed or upgraded after this merges gains one tracked file under `.harness/`; nothing reads it yet. Bench `scratch_install` commits it with `git add -A` (`commit = ""`, the export has no `.git`). No template change, so `h selftest` and the running copy are untouched.
- Dependency manifest (re-checked against the code; unchanged):

  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | `git` CLI (source branch, commit, status) | External tool | ticket Scope | yes, already used by `install._git` | proceed |
  | `tomllib` (tests parse the stamp) | stdlib | — | yes | proceed |

## Plan
Not structural: two helpers and one block inside the existing `install()`; no new module, layer, schema or ADR, so no architecture-reviewer. `[ac] red = "all"`: RED for all six ACs, then GREEN in order. One test file per AC, `tests/test_install_stamp_ac0N.py`, tagged `@ac(WF-179:AC-0N)`; shared `tests/install_stamp_support.py` (scratch source copied from the working tree without `__pycache__`/`*.pyc`; hermetic git env incl. `GIT_CEILING_DIRECTORIES`; `run_install(src, target, *args)` → `CompletedProcess`; `stamp(target)` → parsed dict; `SENTINEL` stamp text).

Production shape (install.py):
```python
STAMP = ".harness/install-stamp.toml"
STAMP_SOURCES = ("template", "ci", "install.py")   # what an install copies: a change here makes the source dirty

def source_facts() -> dict:      # {"branch", "commit"[, "dirty"]}; "" / no dirty when HERE is not its own checkout
def stamp_text(mode: str, facts: dict, now: datetime) -> str
# in install(), after the .gitattributes block:
writes = bool(new or replace or delete) or ignore is not None or attributes is not None
if writes:
    stamp = target / STAMP
    out(f"  {'would write' if dry_run else 'update' if stamp.is_file() else 'add'} {STAMP}")
    if not dry_run:
        stamp.write_text(stamp_text("upgrade" if upgrade else "install", source_facts(), now))
```

- [x] AC-01: `source_facts`, `stamp_text`, the write block. Tests: clean source on `main`; parse keys exactly; `installed` in `[floor(start), ceil(end)]`; first line comment; `  add` line; `--skip-existing` with own `AGENTS.md`. Mutant `AC-01-no-write`: the `stamp.write_text(...)` line → `pass`.
- [x] AC-02: mode from `upgrade`. Tests: (a) committed install, stamp hand-edited uncommitted, source C2 with `template/.claude/hooks/pretooluse.py` + comment → not refused, `replace .claude/hooks/pretooluse.py`, `mode = "upgrade"`, `commit = C2`, `  update`; (b) stamp deleted + committed → `  add`; (c) armed ticket → exit 1, bytes unchanged. Mutant `AC-02-mode-always-install`: `"upgrade" if upgrade else "install"` → `"install"`.
- [x] AC-03: the `writes` condition. Tests: install, commit, sentinel committed; re-run plain, `--upgrade`, `--skip-existing` → exit 0, bytes == sentinel, `Nothing to do`, no `install-stamp` line. Mutant `AC-03-always-write`: `if writes:` → `if True:`.
- [x] AC-04: the `dry_run` guard. Tests: (a) empty repo `--dry-run` → only `.git`, `  would write`; (b) committed install + committed sentinel, hook changed in source, `--upgrade --dry-run` → bytes == sentinel, `git status --porcelain` empty, `  would write`. Mutant `AC-04-dry-run-writes`: `if not dry_run:` before `stamp.write_text` → removed (the write unconditional).
- [x] AC-05: `git status --porcelain --untracked-files=all -- *STAMP_SOURCES`, ignoring `__pycache__`/`*.pyc`. Tests (a)-(d). Mutant `AC-05-whole-repo`: the `"--", *STAMP_SOURCES` pathspec dropped.
- [x] AC-06: `rev-parse --show-toplevel` must resolve to `HERE`. Tests: (a) export outside any repo (precondition: `rev-parse` fails); (b) export nested in an outer repo (precondition: toplevel resolves to the outer repo); (c) detached HEAD. Mutant `AC-06-any-toplevel`: `or Path(top).resolve() != HERE` dropped.
- [x] Sweep promise (carried by AC-01): `tests/test_install.py::InstallTable` installed list gains `install.STAMP`; `docs/architecture-allocation.md` gains the row `| \`.harness/install-stamp.toml\` | generated by \`install.py\` at each install or upgrade that writes files: the harness source's branch, commit and state | generated | tracked | denied (B) |`.
- [x] Docstring promise (carried by AC-01): the module docstring's "It also:" list names the stamp.

## Progress
- [x] Load: branch `feat/WF-179-install-stamp` from `origin/main` `d88713f`; no declared dependencies; no ask-once gate.
- [x] Normalize: tdd-reviewer plan NEEDS_REVISION → revised → READY; ACs, routes and scope approved (pause c4a65367bb10, answer A, resolved `150c4c28f03b`); ticket file updated; guard armed (5 allowed_paths, 6 ACs, all pin+mutant).
- [x] `h ticket sync WF-179` posted the spec to unrelated merged PR #179 (the known WF-171 defect); the comment (8258301814) was deleted right away. Do not run the sync again.
- [x] Impact analysis and plan written (not structural: no architecture-reviewer).
- [x] C1 checkpoint.
- [x] RED: 17 tests in `tests/test_install_stamp_ac01..06.py` + `tests/install_stamp_support.py`; `h trace --expect red` exit 0, every failure an assertion (no stamp / no `would write` line); tdd-reviewer RED READY (advisory taken: drop every inherited `GIT_*`).
- [x] GREEN: AC-01 `33dc534` (install.py `STAMP`, `source_facts`, `stamp_text`, write block; InstallTable list; doc row; docstring), AC-02 `e8c16f2`, AC-03 `4780f85`, AC-04 `69c5f72`, AC-05 `da45151`, AC-06 `7f6e09a`: each `h commit --ac` first attempt, rc=0. AC-02..06 were already green on the AC-01 code (as the RED review predicted); their proof is the named mutants.
- [x] Mutants: all six named diffs under `work/handoffs/harness/mutants/` killed (baseline rc 0, mutant rc 1); evidence `work/handoffs/harness/evidence/WF-179/mutants-killed.txt`.
- [x] G0 `h trace WF-179` exit 0 · G0-scope exit 0, no violations · G0b GREEN (746 tests OK, 34 skipped; template selftest 471 OK).
- [x] G1: N/A (not configured).
- [x] Close: Consumer Summary and Post-mortem filled; follow-ups routed (pause 13f724505b16, A: WF-180); scopecheck exit 0; merge base = origin/main `d88713f`; `h audit` ok, no findings; pushed; PR #199 opened; status `in_review`.
- [x] Merged: PR #199 as `50faa6f` (merge pause 815d6e9d628b resolved `merged`); `h review finalize` set `done` and released the guard; memory queue applied.
- [x] PR review: review 6577327137 of `f4819c6`, 4 findings. F-03 fixed `a571f68`, F-04 fixed `a233a33`, F-01 fixed `895bdb3` and F-02 dropped (human, pause bca92c6eb685: A+D). Dispositions recorded (PR comment 8262009728 supersedes 8262004461, whose F-02 proof quoted a wrong line); `h review final` head `895bdb3`. Mutants AC-01/02/04 re-saved; all 7 killed at `895bdb3` (`evidence/WF-179/mutants-killed-895bdb3.txt`). G0, G0-scope, G0b (749 OK), G2 GREEN at `895bdb3`; CI green.
- [x] G2 tdd-reviewer final READY; deletion question answered yes for every AC-named behaviour. Gap 1 (the `.gitignore`/`.gitattributes` terms of `writes` were deletion-insensitive) closed: `f4819c6` adds an AC-03 test, killing the extra mutant `WF-179-AC-03-blocks-only-no-stamp.diff`. Gaps 2-3 are follow-ups (below).

## Current state
- Status `done`: PR #199 merged as `50faa6f`; guard released. Every human_pause of WF-179 resolved (c4a65367bb10, 13f724505b16, bca92c6eb685, 815d6e9d628b).
- Chore PR `chore(WF-179): harness signals` carries the ticket files WF-179 and WF-180, this handoff, `mutants/WF-179-*.diff`, `evidence/WF-179/` and `work/signals/signals.jsonl`.

## Do-NOT-redo
- `h ticket sync WF-179`: it posts to PR #179 (WF-171 not landed). Already run once; comment deleted.

## Next steps
1. The human merges the chore PR. Next ticket for this area: WF-180 (harden the stamp tests).

## Resume with
- `/ticket-run WF-179` from phase `g2` (next: `/ticket-close WF-179`)
- `git log --oneline origin/main..HEAD`; `python3 .harness/bin/h state show WF-179`

## Environment & constraints
- One AC test: `cd tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_install_stamp_ac01`. Full gate: see AGENTS.md HOW.
- allowed_paths: `install.py*`, `tests/install_stamp_support.py`, `tests/test_install_stamp_ac0*.py`, `tests/test_install.py`, `docs/architecture-allocation.md`.
- Commits only through `h commit` (`--ac AC-NN` in GREEN). Every non-dry `--upgrade` in a test runs the installed `h selftest` (~2 min): no subprocess timeout on it.

## Follow-ups
Routed at close (pause 13f724505b16, answer A).

| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | F1: G2 tdd-reviewer gap 2 (bytecode filter's redundant halves, one fixture; HOME/XDG not isolated) | new_ticket | WF-180 |
| FU-2 | F2: G2 tdd-reviewer gap 3 (rc fallbacks of `source_facts` untested) | bundle_into FU-1 | WF-180 |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-31T15:30:10+00:00 — tdd-reviewer <!-- agent-json:c2da47584e -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "timing flake: the stamp's `installed` value is cut to the second, so checking it against a raw time.time() start can fail when the run starts at x.9 s and the stamp says x. The time window needs a defined rounding rule",
        "the output verb is 'add' here, 'update' in AC-02 and 'would write' in AC-04 (including a dry run into an empty repo, where the matching verb would be 'would add'). The AC should state the rule: add when the stamp is absent, update when it is present, 'would write' for any dry run"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "The `installed` value lies in [floor(start_utc), ceil(end_utc)] at one-second resolution and is a TOML string, not a TOML datetime. State the verb rule once in the seam paragraph.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "edge case not covered: upgrading a target installed before this ticket, which has no stamp yet. This is how every existing project will first get a stamp. The output line ('add' or 'update') and mode=\"upgrade\" are not pinned for that path",
        "the clause 'an uncommitted stamp never counts as a change in a harness-owned path' is pinned, but the named mutant (mode is always \"install\") does not test it. That is acceptable for a regression pin; say so, so G0b does not expect a kill there",
        "the stamp must be rewritten under --upgrade even though owned() is false for it. If the implementation adds the stamp to plan(), the stamp becomes a 'keep' conflict on upgrade. The 'commit = C2' check catches this, which is good"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add case (b): a target installed and committed with no stamp (delete it, then commit), source at C2 → the output has '  add .harness/install-stamp.toml' and the stamp holds mode=\"upgrade\", commit=C2. Optionally add case (c): an upgrade refused by an armed ticket leaves the stamp's bytes unchanged (exit 1, 'nothing was written').",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "the trigger for writing the stamp ('something was written') is not defined for --skip-existing, which is in the ticket's scope. Example: when conflicts are kept and new files are added, is the stamp written? When only conflicts exist and nothing is new, 'Nothing to do' is not printed (the conflicts list is non-empty) and nothing is written: is the stamp written then? Name the condition: the stamp is written iff new, replace, delete, the .gitignore block or the .gitattributes block is non-empty"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "State the write condition explicitly and add a --skip-existing case: one existing AGENTS.md, other files new → stamp written, exit 0. Second run with --skip-existing, nothing new → stamp bytes unchanged.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "case 2 (`--upgrade --dry-run` on an installed target) does not say the target is committed. upgrade_blockers() runs before the dry_run branch (install.py:244-250). On an uncommitted install, every .harness/bin/ file is untracked, so the upgrade is refused with exit 1 and no 'would write' line. The test would then fail for a reason other than the missing behaviour, and the mutant would not be distinguishable"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Case 2 Given: 'an installed target, committed (git add -A && commit), whose stamp is then replaced by the sentinel and committed, with a harness-owned file changed in the source'. Then add: exit 0, no 'upgrade is refused' line, and `git status --porcelain` empty in the target.",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "hermeticity: the developer's global git config (core.excludesFile listing __pycache__/ or *.pyc, commit.gpgsign, hooks) can make case (c) pass without the __pycache__ filter, or make the commit of the scratch source fail. The scratch source and its git calls, including the ones install.py makes as a child process, must run under GIT_CONFIG_NOSYSTEM=1 and an empty GIT_CONFIG_GLOBAL, as tests/test_install.py:21-33 does",
        "the scratch source has no .gitignore (INSTALLER_PATHS has none and template/ has none), so case (c) really depends on the implementation filtering __pycache__. That is the intended pin; keep it that way"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "The helper sets GIT_CONFIG_NOSYSTEM=1, GIT_CONFIG_GLOBAL=<empty file> and an author/committer identity in the env of both git and the install.py subprocess.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "case (a) assumes the temp folder lies outside any repository. Assert that as a precondition (git -C <src> rev-parse fails), or set GIT_CEILING_DIRECTORIES to the temp parent, so that a TMPDIR inside a checkout does not silently turn (a) into (b)",
        "macOS: /var is a symlink to /private/var. The 'toplevel is the source itself' comparison must resolve both sides. AC-01 run on macOS catches a version that does not resolve them (commit would be \"\"), so no new case is needed, but the implementation note belongs in the plan"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add the precondition assertion for (a). Optionally add case (d): the source is a git worktree (.git is a file); the stamp still holds commit and branch.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "error path: an upgrade refused by upgrade_blockers (exit 1, 'nothing was written') must leave an existing stamp unchanged. No AC pins this. The conflict-refusal path is already pinned indirectly by tests/test_install.py:150 (test_a_conflict_writes_nothing asserts .harness/ does not exist), but that test carries no WF-179 tag",
      "suggested_name": "test_refused_upgrade_leaves_the_stamp_unchanged",
      "target": "install.py::install (upgrade refused)"
    },
    {
      "blocking": false,
      "missing": "an upgrade of a target that has no stamp yet writes one with mode=\"upgrade\" and prints the 'add' line",
      "suggested_name": "test_upgrade_of_an_install_without_a_stamp_adds_one",
      "target": "install.py::install (upgrade of a pre-stamp install)"
    },
    {
      "blocking": false,
      "missing": "the ticket's scope names --skip-existing, but no AC exercises it: when is the stamp written with kept conflicts",
      "suggested_name": "test_skip_existing_writes_the_stamp_when_it_installs_the_rest",
      "target": "install.py::install (--skip-existing)"
    },
    {
      "blocking": true,
      "missing": "the scratch source must copy the WORKING-TREE install.py, template/ and ci/ (skipping __pycache__ and *.pyc), not `git archive HEAD` as tests/bench_harness_support.py:138 does. h mutant applies the named break to the working tree; an archive of HEAD would not contain it, so every mutant would survive",
      "suggested_name": "n/a (helper requirement)",
      "target": "tests/install_stamp_support.py (mutant reach)"
    },
    {
      "blocking": false,
      "missing": "cost and timing: every --upgrade run that is not a dry run runs `h selftest -q` in the target (install.py:308). AC-02 and AC-03 case 2 (plus any added upgrade cases) each pay for it, and under fleet load the bench-timeout quirk applies. Use no subprocess timeout or a generous one, and keep each upgrade case to one non-dry-run upgrade",
      "suggested_name": "n/a",
      "target": "tests/test_install_stamp_ac02.py, ac03.py"
    }
  ],
  "infrastructure": [
    {
      "notes": "planned, and inside the draft allowed_paths. It must copy the working tree (for mutant reach) and set GIT_CONFIG_NOSYSTEM, an empty GIT_CONFIG_GLOBAL and an author/committer identity, as tests/test_install.py:21-33 does. Each AC file should create its own temp dirs (no state shared across files)",
      "requirement": "tests/install_stamp_support.py: scratch harness source (working-tree copy of install.py, ci/, template/ without __pycache__/.pyc), optional git init -b main + commit, fresh git-init target, runs `python3 <src>/install.py <target> --ci none` as a subprocess, hermetic git env",
      "status": "MISSING"
    },
    {
      "notes": "a confirmed scope-sweep hit. InstallTable.rows() only reads 5-cell rows that start with '| `', so the new row must follow that format (docs/architecture-allocation.md:35-58). Both files are in allowed_paths",
      "requirement": "docs/architecture-allocation.md install-table row for .harness/install-stamp.toml (owner 'generated', not 'harness') and the path added to the installed list in tests/test_install.py:359-360",
      "status": "MISSING"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md defines no S-NN items, so none are missing. The installer-path hits are recorded",
      "requirement": "scope sweep",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-31T15:32:07+00:00 — tdd-reviewer <!-- agent-json:509d3e83cc -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Timing rule fixed: [floor(start), ceil(end)], string, one-second resolution. Verb rule stated once (add / update / would write). --skip-existing case (b) added; install.py:292 prints 'keep AGENTS.md (exists; not overwritten)', so the substring check holds. Seam: the install.py CLI run on a working-tree copy. If the stamp write in install() is dropped, the file-exists and 'add' assertions fail, so the break is caught.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Case (b), a target installed before this ticket, now gets 'add'. Case (c), an upgrade refused for an armed ticket, follows the pattern of tests/test_install.py:303-310. The stamp path is outside every upgrade_blockers pathspec (install.py:170-171), so the uncommitted-stamp clause is a regression pin, as the AC now says. The existing upgrade tests (tests/test_install.py:269,279) assert exit 0 and 'h selftest: ok', so allowing exit 3 is lenient but harmless. If mode is always \"install\", the mode=\"upgrade\" check fails in (a) and (b), so the break is caught.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "The write condition is now explicit and includes --skip-existing (c). The committed sentinel with installed=2000-01-01 makes a same-second rewrite visible. The 'Nothing to do' line (install.py:301-302) needs no conflicts, which holds on a re-run over an unchanged install. Case (b), --upgrade, runs selftest once, and the existing tests show it exits 0. If the write condition becomes True, the stamp's bytes stop matching the sentinel and an install-stamp line appears, so the break is caught.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Resolved: the target in (b) is now committed, with the sentinel committed too, so upgrade_blockers (install.py:244-250) returns nothing and the dry-run branch is reached. This mirrors tests/test_install.py:287-293. If the dry_run guard is removed, then in (a) the target holds more than .git, and in (b) the bytes differ from the sentinel and git status is non-empty, so the break is caught.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Hermetic git env stated (GIT_CONFIG_NOSYSTEM, empty GIT_CONFIG_GLOBAL, fixed identity, GIT_CEILING_DIRECTORIES), and it is passed to the install subprocess as well. Case (c) still depends on the implementation filtering __pycache__, because the scratch source has no .gitignore. If the pathspec is dropped, the edit to the tracked notes.md in (d) reads dirty=true, so the break is caught.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "advisory: GIT_CEILING_DIRECTORIES is set to the temp root. If the outer repository in (b) sits AT that root rather than below it, git never finds it, (b) quietly becomes (a), and the named break survives. Assert the opposite precondition for (b): `git -C <source> rev-parse --show-toplevel` succeeds and resolves to the outer repository"
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Case (a) has its precondition assertion now. Add the matching positive precondition for (b), as above. If the toplevel==source check is removed, (b) stamps the outer repository's commit and branch where the AC expects \"\", so the break is caught. The resolve() on both sides for macOS /var vs /private/var stays an implementation note; AC-01 on macOS catches it.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "positive precondition that the nested export really resolves to the outer repository under the GIT_CEILING_DIRECTORIES setting; without it the mutant can survive",
      "suggested_name": "test_nested_export_precondition_outer_repo_is_found",
      "target": "tests/test_install_stamp_ac06.py (case b)"
    },
    {
      "blocking": false,
      "missing": "the ticket file still holds the pre-revision ACs: AC-04's Given has no 'committed', AC-02 lacks cases (b) and (c), the dirty comment omits untracked files, and the branch comment omits the non-checkout case. Sync it with the handoff's revised ACs at approval so G0 traces the approved text",
      "suggested_name": "n/a",
      "target": "work/tickets/WF-179.md:49-62 and :25"
    },
    {
      "blocking": false,
      "missing": "cost: every non-dry-run --upgrade runs `h selftest -q` (install.py:308). Keep one non-dry upgrade per case and set a generous subprocess timeout or none (bench-timeout quirk under fleet load)",
      "suggested_name": "n/a",
      "target": "tests/test_install_stamp_ac02.py, ac03.py"
    }
  ],
  "infrastructure": [
    {
      "notes": "Fully specified in the plan (handoff line 21) and inside the draft allowed_paths; it is built at RED. Model the env on tests/test_install.py:21-33. This resolves the earlier working-tree-copy blocker.",
      "requirement": "tests/install_stamp_support.py: scratch source as a working-tree copy of install.py, ci/ and template/ without __pycache__/*.pyc (never git archive), optional git init -b main + commit, fresh git-init target, `python3 <src>/install.py <target> --ci none` as a subprocess, hermetic git env including GIT_CEILING_DIRECTORIES, per-file temp folders",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned and in allowed_paths. The row must be a 5-cell line starting with '| `' (tests/test_install.py:336-343). install.owned() is False for the stamp, so an owner other than 'harness' passes the check at tests/test_install.py:366.",
      "requirement": "docs/architecture-allocation.md install-table row for .harness/install-stamp.toml (owner 'generated') plus the path added to the installed list at tests/test_install.py:359-360",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has only a commented example (S-01 inside <!-- -->), so it has no live ids. The recorded hit (InstallTable test + doc row) covers the installer paths.",
      "requirement": "scope sweep",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T15:40:40+00:00 — tdd-reviewer <!-- agent-json:8f2735d505 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a defect, just a precondition for proof: the helper has to go into the same RED commit as the six test files. `h mutant` runs the committed tests in a worktree of HEAD. If the helper is still untracked there, every test errors with ImportError, and each mutant would count as killed when nothing actually killed it. ROOT = Path(__file__).resolve().parents[1] (tests/install_stamp_support.py:20) copies install.py from the worktree root, so the mutated install.py does reach the scratch source. The six named mutants are each killed by an assertion: AC-01 no-write by read_stamp's is_file check (support:97 via ac01:16). AC-02 mode-always-install by ac02:28 in cases (a) and (b). AC-03 if True by the bytes==sentinel check at ac03:19 plus ac03:21. AC-04 dry_run guard removed: case (a) at ac04:14/16 (exit 1 from FileNotFoundError because .harness/ does not exist, or extra entries if GREEN calls mkdir), case (b) at ac04:32/33. AC-05 pathspec dropped by case (d) at ac05:40. AC-06 toplevel check removed by case (b) at ac06:37, where the outer repo's commit is not \"\".",
      "suggested_name": "n/a (commit tests/install_stamp_support.py with the RED tests)",
      "target": "tests/install_stamp_support.py (mutant reach)"
    },
    {
      "blocking": false,
      "missing": "The check assertNotIn(\"install-stamp\", out) scans the whole output, including the `h config` report and _next_steps (install.py:317). That is right for the AC. But in GREEN, if the stamp gets mentioned in _next_steps or in a summary line, AC-03 turns red for a reason the AC does not intend. Keep the stamp out of every line except the one add/update/would-write line.",
      "suggested_name": "n/a (GREEN guidance)",
      "target": "tests/test_install_stamp_ac03.py:21"
    },
    {
      "blocking": false,
      "missing": "_DROP strips GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE and the GIT_CONFIG* variables, but not GIT_COMMON_DIR, GIT_OBJECT_DIRECTORY, GIT_ALTERNATE_OBJECT_DIRECTORIES or GIT_NAMESPACE. Today it is still hermetic, because only git hooks export those and the gate does not run under one. Dropping every inherited GIT_* key before setting the fixed ones would make it robust. Advisory.",
      "suggested_name": "n/a (helper hardening)",
      "target": "tests/install_stamp_support.py:27"
    },
    {
      "blocking": false,
      "missing": "Expect these to go green before their own GREEN step. AC-02(c) needs nothing beyond a stamp from AC-01, which is a regression pin, as the plan declares. AC-03 and AC-04 also go green once the full `writes`/`dry_run` block from the Plan lands under AC-01. That is not a test defect. It means the per-AC GREEN trace may find them already green, and their proof rests on the named mutants, all killed as above.",
      "suggested_name": "n/a",
      "target": "tests/test_install_stamp_ac02.py:48, ac03.py, ac04.py"
    }
  ],
  "infrastructure": [
    {
      "notes": "Copies the working tree (install.py, ci/, template/) and skips __pycache__ and *.pyc. The git env is hermetic: NOSYSTEM, an empty GLOBAL (which also covers the XDG config), a fixed identity, and GIT_CEILING_DIRECTORIES at the resolved temp root. That env goes to the install subprocess as well; install._git (install.py:94) and _validate (install.py:323) inherit it. PYTHONDONTWRITEBYTECODE keeps the scratch source clean, so AC-01 dirty=false is safe. self.tmp is resolved, which handles macOS /var vs /private/var. Each test gets its own TemporaryDirectory, so the tests are hermetic and independent of order. There is one AC per file. read_stamp tells a missing stamp from an empty one: it asserts is_file, and in AC-05 .get('dirty') is checked with assertIs True/False, so a missing key is caught. Output lines are matched against splitlines() exactly, and the stamp is parsed with tomllib, so nothing is split ad hoc. Each absence or survival claim is checked from outside install.py: AC-03 and AC-04(b) compare the file bytes to a committed sentinel and AC-04(b) runs git status in the target; AC-02(c) compares the stamp's raw bytes to their value before the run; AC-04(a) lists the directory. 'upgrade is refused' matches the message 'The upgrade is refused' (install.py:247). The armed-ticket fixture .harness/run/state/WF-1.json with status in_progress matches upgrade_blockers (install.py:180-186). The hand-edited stamp sits outside the blocker pathspec (install.py:170-171). 'replace .claude/hooks/pretooluse.py' matches install.py:280. 'Nothing to do' needs no conflicts (install.py:301), which holds on all three re-runs. The AC-06(a) and (b) preconditions are asserted (ac06:20, ac06:34-35). The template has no .gitignore, so AC-05(c) really depends on the __pycache__ filter.",
      "requirement": "tests/install_stamp_support.py",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T17:04:37+00:00 — tdd-reviewer <!-- agent-json:aa4bb758cb -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: no selected test reaches a run where only the .gitignore or .gitattributes block (or only `delete`) is written. Deleting `or ignore is not None or attributes is not None` from line 89 leaves every WF-179 test green, yet the ticket's AC preamble requires the stamp in that case (work/tickets/WF-179.md:33).",
      "suggested_name": "test_rerun_that_only_restores_the_gitignore_block_writes_the_stamp",
      "target": "install.py:89 (install: `writes = ... or ignore is not None or attributes is not None`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_install_stamp_ac05.py:69 test_bytecode_alone_is_clean stays green without either half of install.py:214, because its only fixture is a .pyc inside __pycache__/ and each clause alone filters it. Also, tests/install_stamp_support.py:147-151 does not isolate HOME/XDG_CONFIG_HOME, so a developer's ~/.config/git/ignore that lists *.pyc stops the filter from being exercised at all.",
      "suggested_name": "test_non_pyc_file_in_pycache_is_clean / test_pyc_outside_pycache_is_clean",
      "target": "install.py:214 (source_facts: `\"__pycache__\" not in line and not line.endswith(\".pyc\")`)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test uses a source checkout with an unborn HEAD, where `git rev-parse HEAD` exits non-zero and prints `HEAD` to stdout, or a failing `git status`. Deleting either fallback leaves every test green.",
      "suggested_name": "test_source_checkout_without_commits_stamps_empty_commit",
      "target": "install.py:61 (source_facts: `commit if rc == 0 else \"\"`) and install.py:65 (`if rc == 0:` around dirty)"
    }
  ],
  "deletion_answer": "Yes, for every behaviour the ACs name. Deleting the stamp write (install.py:93-95) fails AC-01, test_install_stamp_ac01.py:16 read_stamp. Forcing `if writes:` (install.py:90) to True fails all three AC-03 tests (test_install_stamp_ac03.py:372-374, sentinel bytes / 'Nothing to do' / no stamp line). Removing the `dry_run` guard (install.py:93) fails AC-04 (test_install_stamp_ac04.py:412 and :428). Fixing mode to 'install' (install.py:94) fails AC-02 (test_install_stamp_ac02.py:311). Swapping the add/update label (install.py:92) fails AC-02:321 or AC-02:329. Dropping the pathspec (install.py:64) fails AC-05 test_edit_outside_what_is_copied_is_clean. Dropping the 'toplevel is HERE' check (install.py:58) fails AC-06 test_export_nested_in_another_repository. Removing the symbolic-ref fallback (install.py:63) fails AC-06 test_detached_head. Always emitting `dirty` (install.py:75) fails AC-06 assertNotIn('dirty'). The six recorded mutants match the Proof lines (work/handoffs/harness/mutants/WF-179-AC-0{1..6}-*.diff), and all six are killed (work/handoffs/harness/evidence/WF-179/mutants-killed.txt: baseline rc 0, mutant rc 1). Three secondary lines are deletion-insensitive and none is an AC's Proof target: the gitignore/attributes/delete terms of `writes`, the redundant halves of the bytecode filter, and the rc fallbacks for an unborn HEAD or a failed status. They are reported above as non-blocking.",
  "infrastructure": [
    {
      "notes": "tests/install_stamp_support.py:138 StampCase. It sets GIT_CONFIG_NOSYSTEM, an empty GIT_CONFIG_GLOBAL and GIT_CEILING_DIRECTORIES at the temp root. It does not isolate HOME/XDG_CONFIG_HOME (default core.excludesFile); see the gap above.",
      "requirement": "hermetic scratch harness source, target and CLI runner",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_install.py:360 adds install.STAMP to the installed list; docs/architecture-allocation.md:42 has the matching row with owner 'generated'. The install.py docstring names the stamp at install.py:27-29. Both non-Gherkin promises are met.",
      "requirement": "InstallTable coverage of the generated stamp path",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": "Every AC-01..AC-06 has at least one test carrying `@ac(WF-179:AC-NN)`, one file per AC (tests/test_install_stamp_ac0N.py), so `[ac] run` traces stay per-AC. The new public names STAMP, source_facts and stamp_text are each exercised through the CLI seam the ticket approved. No coverage floor is lowered: the change only adds tests and adds one entry to an existing assertion list (tests/test_install.py:360). No review-focus invariant (R-01..R-03) is touched: install.py is entry-level and imports only stdlib (datetime), and there is no guard or hook change.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- `h ticket sync WF-179` (run as `/ticket-normalize` 1c says) posted the spec as a comment on unrelated merged GitHub PR #179: local and fleet ticket ids are read as GitHub numbers (the WF-171 defect, not landed). Caught by reading the command's output; the comment was deleted at once. Root cause: the normalize step runs the sync unconditionally under `/fleet`.
- `h mutant` refused a diff saved in the session scratch folder; it accepts only `work/handoffs/<area>/mutants/`. Caught by its error; the diff was moved.
- The tdd-reviewer's plan review returned NEEDS_REVISION (the stamp's `installed` window and the nested-export case were not pinned); revised before the approval.
### Finding files
- none: `install.py::install` and `tests/test_install.py` were found straight away.
### Missing automated checks
- `h ticket sync` should refuse a ticket id that is not a GitHub issue number of this repo (or refuse under `/fleet`).
- G2's deletion question caught that the `.gitignore`/`.gitattributes` terms of the write condition had no test; a per-term mutant sweep of a boolean condition could catch that mechanically at G1.
### Standards
- A boolean write condition with several terms gets one test per term, each killed by its own mutant.
### Expensive calls
- The full `tests/` discovery took ~49 min under fleet load (G0b), and each non-dry `--upgrade` in a test runs the installed selftest (~2 min); the AC-02 commit alone took 244 s.
### Instructions that changed nothing
- none.
### Missing information
- none.
### Memory queue
- ticket-id-vs-pr-number.md: one more occurrence (WF-179, normalize 1c sync under /fleet posted to PR #179); bump the count.
- macos-test-suite-quirks.md: `h mutant --diff` accepts only paths under `work/handoffs/<area>/mutants/`, never the scratch folder.
