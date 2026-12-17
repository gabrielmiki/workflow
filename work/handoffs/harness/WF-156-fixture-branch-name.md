# WF-156: Tests: the fixture's git branch is not named `head`, so the suite runs on macOS

## Consumer Summary
<!-- filled at /ticket-close -->

## Context
`make_repo` (tests/bench_ab_support.py:96) creates a branch `head`. On a case-insensitive filesystem (macOS APFS) git finds `refs/heads/head` when it looks for `HEAD`, so `git switch -qc badinstall` fails ("refname 'HEAD' is ambiguous", exit 128) and 344 tests error. `core.ignorecase=false` does not help (tested: same error). Found by WF-155's G0b; evidence in `work/handoffs/harness/evidence/WF-156/g0b-red-cause.md` and `git-head-ambiguous-repro.py`.

## Impact Analysis
- Touches: `tests/bench_ab_support.py` (branch name, a new constant `TIP`, the `head=` defaults of `argv` and `expected_report`), `tests/bench_{budget,floor,commit}_support.py` (`head="head"` defaults), 20 `tests/test_bench_*.py` files (the quoted `"head"` literals that name a git ref).
- Riskiest: a manifest key spelled `"head"` renamed by mistake (`good["head"]`, `head={"ref": ...}` in test_bench_commit_ac06/ac09: the key stays, the ref value changes). Blast radius: tests only; `bench/` unchanged; Linux behaviour unchanged.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | none | n/a | ticket | n/a | proceed |

### Scope sweep (`.harness/checklists/scope-sweep.md` has no items)
- [S-01] New public identifier `TIP`: grep of `tests/` for `TIP` found no hit (checked at plan time).
- No contract change: the ref name is a fixture detail.

## Progress
- [x] Ticket written, ACs revised (tdd-reviewer plan: 4 passes, READY on the 4th); approved A (pause 2e1a254ab0c9).
- [x] RED: 3 tests fail by assertion (`h trace --expect red`); tdd-reviewer RED: READY.
- [x] GREEN: AC-01 `9f95430`, AC-02 `a550610`, AC-03 `40a5299` and `a3c523d` (the PR-body line the scan cannot see). 24 test files renamed `"head"` -> `TIP`.
- [x] G0 `h trace` green, G0-scope green.
- [ ] G0b red on macOS: 683 tests, 9 failures (344 clash errors gone), three other causes: LICENSE x3 (WF-157), `/proc/self/fd/0` and `/var` vs `/private/var` x6 (WF-158). Evidence: evidence/WF-156/g0b-after-fix-causes.md.

## Current state
- MERGED in PR #155 (combined with WF-156, WF-157, WF-158; no separate PR; per-ticket G2 not run, the full gate ran on the combined tree on macOS: 687 tests OK). The ticket is `paused` in the state; the human sets it `done`.
- Blockers: STOPPED AT G2 (pause e254be53d6d1, option A): G0b is red on macOS for causes outside this ticket (WF-157, WF-158); `h gate full` refuses. Resume after those merge: rebase, `h gate g0b WF-156`, `/gate WF-156`, `/ticket-close`, `/ticket-pr-review`. No PR now. WF-155 is parked (`paused`, pause `a0c21c23f319`, option A) and resumes at G2 after WF-156 and WF-157 merge.
- Decisions: the plain rename, not the unproven start-point shortcut; proof routes pin+mutant (tdd-reviewer plan pass 1: NEEDS_REVISION on routes `none`, AC-02 split, `again` of bench_bad_support excluded, evidence copied to evidence/WF-156/).

## Plan (by AC; every file is inside allowed_paths; not structural: no architecture-reviewer)
- AC-01: `tests/bench_ab_support.py`: `TIP = "tip"`; `make_repo` switches to `TIP`, commit message `tip`; docstrings :6 and :84. Test `tests/test_bench_fixture_ac01.py` (getattr TIP first; casefold against HEAD; branches; `TIP^` is base, trees differ). Mutants: `switch -qc head`; `TIP = "head"`.
- AC-02: defaults `head=TIP` in `argv`, `expected_report` (bench_ab_support), `again` (bench_floor_support), `finished` (bench_commit_support), `Labels.refused` (test_bench_commit_ac07); `bench_budget_support.py:183` positional literal. Test `tests/test_bench_fixture_ac02.py` (inspect.signature against `bench_ab_support.TIP` by getattr; `import test_bench_commit_ac07 as ac07`). Mutant: `argv` default back to `head`.
- AC-03: rename every quoted git-ref `head` in tests/test_bench_*.py and tests/bench_*support.py (including the refspec at bench_commit_support.py:90, test_bench_commit_ac01.py:118, test_bench_commit_ac06.py:45 "ref" value, ac07:105-112 as a dict keyed by keyword name). Keep manifest keys (`good["head"]` in ac09:141). Test `tests/test_bench_fixture_ac03.py` (ast scan, allowlist that fails when stale, own file excluded). Mutant: `test_bench_ab_ac03.py:92` back to `head`.
- Order: RED all three (fail on any OS), GREEN AC-01, AC-02, AC-03. The macOS run of G0b is evidence in the handoff, not a proof.

## Do-NOT-redo
- `git config core.ignorecase false`: tested, the clash stays (the filesystem matches the names).

## Next steps
1. Run WF-157 and WF-158; merge them (human) and WF-156 waits on them for G2. Then rebase this branch, `h gate g0b WF-156`, `/gate WF-156` (the tdd-reviewer final verdict is still to be run), `/ticket-close WF-156`.

## Resume with
- `/ticket-run WF-156`

## Environment & constraints
- Test: `python3 -m unittest discover -s tests -q` · allowed_paths: see the ticket · the `"head"` manifest key in `bench/publish.py` and `bench/ab.py` must not change.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-16T17:23:30+00:00 — tdd-reviewer <!-- agent-json:5e8faae96c -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The check is binary and fails before the change on every OS. On Linux make_repo succeeds and creates refs/heads/head (tests/bench_ab_support.py:96), which equals HEAD ignoring case, so the assertion fails. On macOS make_repo raises CalledProcessError at :100, so the test errors. Either way the test is red before the fix.",
        "Your question (2): no Harbor or docker is needed. make_repo(root) (tests/bench_ab_support.py:83-110) uses only git. Importing bench_ab_support pulls in bench_smoke_support (tests/bench_smoke_support.py:20, `from bench import smoke`), which is stdlib-only. Docker is only touched inside require_docker, which the AC never calls.",
        "RED trap: a test file that does `from bench_ab_support import TIP` at module level fails with an ImportError before the change. That is a collection error, not the missing behaviour. Read TIP with getattr, or assert hasattr first, inside the test.",
        "Weak Then (not blocking): existing tests rely on the second branch being one commit ahead of base with a different tree (README.md, :97-99). The rename could quietly drop that, so add a Then: rev(TIP) != rev(base) and TIP's parent is base. That pins 'Linux behaviour unchanged' at the fixture."
      ],
      "route": "none",
      "route_issue": "'none' is refused when pin+mutant fits. The seam is a test-only fixture, and the stated reason ('the check is a test that fails on every OS before the change') describes pin+mutant itself. 'G1 is not configured' is no reason: pin+mutant does not use G1, and `h mutant` falls back to `[ac] run` when `[mutant]` is unset (.harness/config.toml:74-75). WF-157 in this same batch already uses pin+mutant (work/tickets/WF-157.md:31).",
      "route_plausible": false,
      "suggested_fix": "Proof: pin+mutant. Named mutant: TIP = \"tip\" but make_repo still runs `switch -qc head` (or TIP is set back to \"head\"); the test must fail on it. Add the Then: TIP's commit has base as its parent and differs from base.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Your question (1a): the inspect.signature check is not a tautology. It fails before the change on any OS: TIP is missing, and the defaults are \"head\" at tests/bench_ab_support.py:213 and :406, tests/bench_floor_support.py:31 and tests/bench_commit_support.py:120. But it is a static pin on defaults only. Most of the risk sits in roughly 50 call-site literals, which it does not cover.",
        "The helper list is wrong. Two support modules define `again`. tests/bench_bad_support.py:107 defaults head=VARIANT (\"variant:<NAME>\", :21), not \"head\". Read literally, the AC would force that default to TIP, which is wrong and changes what the bad-run tests mean. Name bench_floor_support.again explicitly and exclude bench_bad_support.again.",
        "Helper defaults the AC does not list: tests/test_bench_commit_ac07.py:32 (`refused(..., head=\"head\", ...)`), plus the positional literal in a support module at tests/bench_budget_support.py:183 (`argv(w, \"base\", \"head\", ...)`).",
        "Your question (1b): the claim 'each existing test fails on any OS if a ref still says head' does not hold. (a) macOS: once the branch is renamed, `git rev-parse head^{commit}` (rev, tests/bench_ab_support.py:122-124) finds .git/HEAD through the case-insensitive filesystem. That resolves to whatever is checked out (base after make_repo, :109), so a leftover rev(w.repo, \"head\") silently returns base's sha instead of failing. Examples: tests/test_bench_ab_ac12.py:21, tests/test_bench_floor_ac01.py:27, tests/test_bench_bad_ac04.py:144, tests/test_bench_commit_ac02.py:30. (b) Linux: a leftover fails only where the outcome depends on resolving the ref. Refusal tests can stay green for the wrong reason, e.g. tests/test_bench_ab_ac03.py:92 `argv(w, \"base\", \"head\", \"huge\")` expects only 'level' in the refusal. The existing suite is therefore not a reliable detector of leftovers, and the macOS G0b run cannot show the leftovers are gone either.",
        "Missing check: nothing proves that no quoted \"head\" used as a git ref is left in tests/test_bench_*.py and tests/bench_*support.py, while the manifest-key uses stay. Those uses are tests/test_bench_commit_ac09.py:141 (good[\"head\"]) and tests/test_bench_commit_ac06.py:45 (the key `head=`; its \"ref\": \"head\" value must change)."
      ],
      "route": "none",
      "route_issue": "'none' is refused when pin+mutant fits. An inspect.signature check is a static pin, and its broken variant is obvious (a default set back to \"head\"). The reason given ('same reason', i.e. no G1) does not rule out pin+mutant. Keeping the macOS G0b run as handoff evidence is fine, but it is not a proof of the call-site rename (see the macOS HEAD resolution above).",
      "route_plausible": false,
      "suggested_fix": "Split AC-02 in two. AC-02: the defaults of argv, expected_report (bench_ab_support), bench_floor_support.again, bench_commit_support.finished and the `refused` helper in test_bench_commit_ac07 equal TIP, and TIP.lower() != \"head\". Proof: pin+mutant, mutant = argv's default set back to \"head\". New AC-03 (the error case): a source scan of tests/test_bench_*.py and tests/bench_*support.py finds no \"head\" literal passed as a git ref. That means positional or keyword args of argv/rev/again/finished/refused/commit/check, `head=` keywords, and git switch/branch/tag/rev-parse argv, against a named allowlist of manifest-key uses (subscript or dict key `head`). Proof: pin+mutant, mutant = tests/test_bench_ab_ac03.py:92 set back to \"head\".",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "No test proves that leftover \"head\" git-ref literals are gone. On macOS rev() silently resolves \"head\" to HEAD (tests/bench_ab_support.py:122-124). On Linux refusal tests such as tests/test_bench_ab_ac03.py:92 can stay green with the leftover. The existing suite is not deletion-sensitive to a missed call site.",
      "suggested_name": "test_no_bench_test_names_head_as_a_git_ref",
      "target": "tests/test_bench_*.py, tests/bench_*support.py (git-ref literals)"
    },
    {
      "blocking": true,
      "missing": "`again` is ambiguous. tests/bench_bad_support.py:107 defaults to VARIANT and must not become TIP. Name tests/bench_floor_support.py:31 explicitly, and add the unlisted default at tests/test_bench_commit_ac07.py:32.",
      "suggested_name": "test_bench_helpers_default_second_ref_to_tip",
      "target": "work/tickets/WF-156.md:42 (AC-02 helper list)"
    },
    {
      "blocking": false,
      "missing": "No check that TIP's branch is still base plus one commit with a different tree, so the rename could change what the downstream tests compare.",
      "suggested_name": "test_make_repo_tip_is_one_commit_ahead_of_base",
      "target": "tests/bench_ab_support.py::make_repo"
    },
    {
      "blocking": false,
      "missing": "The cited evidence (work/handoffs/harness/evidence/WF-156/g0b-red-cause.md, git-head-ambiguous-repro.py) opens, but it sits in WF-155's folder, not work/handoffs/harness/evidence/WF-156/, and git status shows it untracked. WF-155 resumes only after WF-156 merges, so WF-156's PR would cite files it does not carry. Copy them under work/handoffs/harness/evidence/WF-156/ and cite that path.",
      "suggested_name": "n/a (evidence placement)",
      "target": "work/tickets/WF-156.md:15 and the Context section of the WF-156 handoff (evidence citation)"
    }
  ],
  "infrastructure": [
    {
      "notes": "make_repo(root) needs only git (tests/bench_ab_support.py:83-110). Call it on a tempfile.mkdtemp() Path with addCleanup; world() is not needed.",
      "requirement": "Fixture callable without Harbor or docker for the AC-01 test",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_*.py covers new files such as tests/test_bench_fixture_ac01.py and tests/test_bench_fixture_ac02.py. `[ac] run` runs whole files, so keep the AC-01, AC-02 and (new) AC-03 tags in separate files. Tag format: @ac(WF-156:AC-NN) (.harness/config.toml:31).",
      "requirement": "One test file per AC, inside allowed_paths",
      "status": "EXISTS"
    },
    {
      "notes": "`h mutant` defaults to `[ac] run` when `[mutant]` is unset (.harness/config.toml:74-75).",
      "requirement": "Mutant runner for the pin+mutant route",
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

### 2026-12-16T17:25:12+00:00 — tdd-reviewer <!-- agent-json:98d2d6e59b -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The test is red before the change on every OS. On Linux make_repo creates refs/heads/head (tests/bench_ab_support.py:96), which equals HEAD ignoring case, and the TIP branch is missing. On macOS make_repo raises CalledProcessError at tests/bench_ab_support.py:100. That second case is a test error, not an assertion failure. It is still the bug itself, but you can make RED an assertion on both OSes: read TIP with getattr and assert it exists and TIP.lower() != 'head' before calling make_repo. Not blocking.",
        "Both mutants work and both sit in tests/bench_ab_support.py, which is inside allowed_paths. Mutant 1 (make_repo switches to 'head' while TIP = 'tip'): on Linux the branch check fails and the TIP branch is missing; on macOS make_repo raises. Mutant 2 (TIP set back to 'head') fails the TIP.lower() check.",
        "The new Then ('TIP one commit ahead of base with a different tree') can be asserted as: rev-parse TIP^ == rev-parse base, and TIP^{tree} != base^{tree}. It is binary.",
        "The test file is not named. It must be a separate file from AC-02 and AC-03 (see the coverage gap below)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Name the file, e.g. tests/test_bench_fixture_ac01.py. Order the steps so the getattr check on TIP comes before make_repo.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The pin is red before the change on any OS: TIP is missing, and the defaults are 'head' at tests/bench_ab_support.py:213 and :406, tests/bench_floor_support.py:31, tests/bench_commit_support.py:120 and tests/test_bench_commit_ac07.py:32. Excluding bench_bad_support.again is correct.",
        "The mutant (argv's default set back to 'head', tests/bench_ab_support.py:213) works and is inside allowed_paths. It fails the pin as long as the pin compares against the module's TIP value, not a copied literal.",
        "Seam precision: `refused` is a method, Labels.refused (tests/test_bench_commit_ac07.py:32). The seam line should say inspect.signature(test_bench_commit_ac07.Labels.refused), and should name each module next to its helper (bench_floor_support.again, bench_commit_support.finished).",
        "The test file is not named. It must be its own file."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Seam: inspect.signature of bench_ab_support.argv, bench_ab_support.expected_report, bench_floor_support.again, bench_commit_support.finished and test_bench_commit_ac07.Labels.refused. File: tests/test_bench_fixture_ac02.py.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The scan is defined as a list of call shapes. That list misses real git-ref literals in the files it scans: tests/test_bench_floor_ac02.py:33 `commit(self.w, \"head\")` (bench_floor_support.commit(w, branch) switches to that branch, tests/bench_floor_support.py:90-93; `commit` is not in the list); tests/test_bench_bad_ac02.py:31 `self.check(..., base=\"head\")` (a `base=` keyword passed to `check`, which goes on to argv at :18); tests/test_bench_ab_ac08.py:53 `args = [\"base\", \"head\", ...]` (a list literal); tests/test_bench_commit_ac08.py:192 `subprocess.run([*GIT, ..., \"branch\", ref, \"head\"])` (git branch reached through subprocess.run, not git/_git); tests/test_bench_commit_ac09.py:155 `git(repo, \"branch\", ..., \"base\" if ... else \"head\")` (nested in an IfExp; the AC does not say whether nested expressions count).",
        "tests/test_bench_commit_ac07.py:105 `for place in (\"base\", \"head\")` uses the string both as a keyword name (`**{place: ...}`, :109-112) and as a git start point (`branch ... place`, :108). A rename alone cannot fix it. After the rename, on macOS `branch X head` quietly resolves to HEAD (base). The listed call shapes do not flag it.",
        "tests/test_bench_commit_ac06.py:45 `head={\"ref\": \"head\", ...}`: this 'head' is a dict value, so it is neither 'a head= keyword whose value is a quoted head' nor a dict key. The handoff says it must change (handoff Impact Analysis), but AC-03 places it in neither class.",
        "False positive: tests/bench_ab_support.py:99 `_git(repo, \"commit\", \"-qm\", \"head\")` is a commit message, but it counts as 'an argument of _git'. The AC must say whether to rename it (simplest) or allowlist it.",
        "Self-scan: the new scan file matches tests/test_bench_*.py, so it scans itself. AC-01 and AC-02's files will hold 'head' as a comparison operand (TIP.lower() != 'head'). The AC does not say how these are excluded.",
        "'Quoted' must cover both quote styles and f-string interiors, e.g. tests/test_bench_ab_ac05.py:117 `f\"t1:model:{rev(w.repo, 'head')}\"`. Use an ast-based scan, not a regex.",
        "The mutant (tests/test_bench_ab_ac03.py:92 set back to 'head', a positional argv argument) is plausible, inside allowed_paths, and red before the change. The route is right; only the scan definition fails."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Invert the definition so it can be written exactly. Parse each tests/test_bench_*.py and tests/bench_*support.py with ast, excluding the scan file itself. Every ast.Constant equal to 'head' (case-sensitive) is a finding unless (a) it is the slice of an ast.Subscript, (b) it is a key of an ast.Dict, or (c) it is an operand of an ast.Compare. A named allowlist of (file, enclosing function, reason) entries, not line numbers, covers the rest. The test also fails on an allowlist entry that no longer matches. Rename the commit message at bench_ab_support.py:99. Rework test_bench_commit_ac07.py:105-112 so the keyword name and the git ref are two values. This catches every site listed above, including the mutant at test_bench_ab_ac03.py:92. Name the file, e.g. tests/test_bench_fixture_ac03.py.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The scan definition misses git-ref literals at tests/test_bench_floor_ac02.py:33, tests/test_bench_bad_ac02.py:31, tests/test_bench_ab_ac08.py:53, tests/test_bench_commit_ac08.py:192, tests/test_bench_commit_ac09.py:155 and tests/test_bench_commit_ac07.py:105. It leaves tests/test_bench_commit_ac06.py:45 ('ref' value) unclassified and flags the commit message at tests/bench_ab_support.py:99. As written, a correct implementation can pass the scan with leftover refs, which on macOS resolve silently to HEAD.",
      "suggested_name": "test_no_bench_test_names_head_as_a_git_ref",
      "target": "work/tickets/WF-156.md:47-48 (AC-03 scan definition)"
    },
    {
      "blocking": true,
      "missing": "The ticket names no test file for AC-01 or AC-02, and only 'the new test file' for AC-03. `[ac] run` runs whole files, so pin one file per AC in the ticket, e.g. tests/test_bench_fixture_ac01.py, _ac02.py and _ac03.py (all match tests/test_bench_*.py in allowed_paths). Also state that the AC-03 scan excludes its own file.",
      "suggested_name": "n/a (plan: file per AC)",
      "target": "work/tickets/WF-156.md:35, :42, :49 (test file per AC)"
    },
    {
      "blocking": false,
      "missing": "One loop variable serves as both keyword name and git ref. The plan should say how it is split (e.g. pairs of (keyword, ref) such as ('head', TIP)). Otherwise GREEN may keep 'head' as the start point, which passes on Linux only by failing loudly, and on macOS resolves silently to base.",
      "suggested_name": "n/a (plan note for GREEN)",
      "target": "tests/test_bench_commit_ac07.py:105-112"
    }
  ],
  "infrastructure": [
    {
      "notes": "work/handoffs/harness/evidence/WF-156/g0b-red-cause.md and git-head-ambiguous-repro.py both exist (untracked; commit them with the ticket).",
      "requirement": "Evidence cited by the plan, under the handoff's evidence/WF-156/ folder",
      "status": "EXISTS"
    },
    {
      "notes": "make_repo(root) at tests/bench_ab_support.py:83-110 uses only git.",
      "requirement": "Fixture callable without docker for AC-01",
      "status": "EXISTS"
    },
    {
      "notes": "h mutant falls back to [ac] run when [mutant] is unset (.harness/config.toml, as checked in pass 1).",
      "requirement": "Mutant runner for pin+mutant",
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

### 2026-12-16T17:27:27+00:00 — tdd-reviewer <!-- agent-json:6794a46556 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Red before the change on every OS, and now red as an assertion: getattr(bench_ab_support, 'TIP', None) fails before make_repo runs. Both mutants are inside allowed_paths: make_repo switching to 'head' (tests/bench_ab_support.py:96), or TIP set back to 'head'.",
        "Collision with AC-03 (not blocking): the natural way to write this assertion is self.assertNotEqual(TIP.lower(), 'head') or assertNotIn('head', [b.lower() ...]). Both put 'head' in as a Call argument, which is not a Compare operand, so the AC-03 scan flags this file. Only the scan's own file is excluded. Assert against 'HEAD' with .upper() or .casefold() == 'HEAD'.casefold() (the case-sensitive scan ignores 'HEAD'), or use a bare Compare inside assertTrue/assertFalse. Say which in the ticket."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add to AC-01 (and AC-02): 'compares against \"HEAD\" (upper case), so the AC-03 scan needs no allowlist entry for this file'.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Red before the change. The defaults are 'head' at tests/bench_ab_support.py:213 and :406, tests/bench_floor_support.py:31, tests/bench_commit_support.py:120 and tests/test_bench_commit_ac07.py:32, and TIP is missing. bench_bad_support.again (tests/bench_bad_support.py:107, head=VARIANT) is correctly excluded. The seam names each module and Labels.refused. The mutant (argv default back to 'head') is caught as long as the comparison is against TIP, not a copied literal.",
        "RED/collection trap (not blocking): `from test_bench_commit_ac07 import Labels` at module level puts a TestCase class in the AC-02 module's namespace. unittest discovery then collects and runs every WF-110 Labels test a second time under test_bench_fixture_ac02, and `[ac] run` for AC-02 does too. Import the module instead (`import test_bench_commit_ac07 as ac07`, then ac07.Labels.refused).",
        "Precision (not blocking): 'equals the module's TIP' lets each support module define its own TIP. Comparing all five against bench_ab_support.TIP keeps a single source. Read with getattr so a missing TIP fails as an assertion, not an AttributeError."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Then: each default equals bench_ab_support.TIP (read with getattr). Import test_bench_commit_ac07 as a module, not by name.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Mostly exact now. Every quoted 'head' in the 52 equality hits classifies correctly. Positional args, keyword values, defaults (tests/bench_ab_support.py:213), list literals (tests/test_bench_ab_ac08.py:53), IfExp branches (tests/test_bench_commit_ac09.py:155) and subprocess argv (tests/test_bench_commit_ac08.py:192) are all findings. Keyword names such as head= are ast.keyword.arg, not Constants, so they are correctly ignored. The only current exclusions are tests/test_bench_commit_ac09.py:141 (dict key \"head\" and subscript good[\"head\"]): correct, they are manifest keys. Red before the change; the mutant at tests/test_bench_ab_ac03.py:92 is a positional Call arg, so it is caught.",
        "Your question on tests/test_bench_commit_ac06.py:45 `head={\"ref\": \"head\", ...}`: the outer head= is a keyword name (not a Constant, ignored). The inner \"head\" is a Dict *value*, not a key, so no exclusion applies and it is a finding. That is correct: once finished() defaults to TIP the manifest's ref is TIP. `rev(w.repo, \"head\")` on the same line is also a finding (Call arg). Classification is right.",
        "Your question on f-string interiors, e.g. tests/test_bench_ab_ac05.py:117 f\"t1:model:{rev(w.repo, 'head')}\": on Python 3.11+ the expression is parsed into JoinedStr > FormattedValue > Call, so ast.walk reaches Constant('head') as a Call arg and flags it. Same for test_bench_ab_ac01.py:101, test_bench_bad_ac03.py:74 and test_bench_ab_ac10.py:15. Correct.",
        "BLOCKING miss: tests/bench_commit_support.py:90 `git(w.repo, \"push\", \"-q\", \"origin\", ..., \"head:refs/heads/head\", ...)` names the branch as a git ref twice, inside a refspec constant that is not equal to 'head'. The scan passes with it left in. After the rename, on macOS the source 'head' resolves to .git/HEAD (base, checked out at the end of make_repo), so base gets pushed as origin's refs/heads/head and the same case clash is recreated in the origin repo. The AC's title claim ('no test names head as a git ref') would pass while false. tests/test_bench_commit_ac02.py:30 rev(w.origin, \"head\") depends on it.",
        "Also missed (loud, so not blocking, but list it in scope): tests/test_bench_commit_ac01.py:118, the expected PR body f-string part \"- Head: `head` (\". After the rename the tool prints the CLI ref (TIP), so this literal must change or the test fails.",
        "Mis-classification created by the AC's own instruction: splitting tests/test_bench_commit_ac07.py:105-112 into (keyword, ref) pairs such as ((\"base\",\"base\"),(\"head\",TIP)) leaves Constant 'head' inside a Tuple. That is a finding, not excluded. Either write it as a dict {\"base\": \"base\", \"head\": TIP}.items() (dict key, excluded) or add an allowlist entry (tests/test_bench_commit_ac07.py, test_a_ref_a_task_or_a_variant_that_gives_something_away, 'keyword name, not a ref'). The ticket should say which, so GREEN does not trip its own scan.",
        "Wording to pin (not blocking): 'operand of a comparison' should mean a direct operand (Compare.left or an element of Compare.comparators), not anything nested under a Compare. 'slice of a subscript' means Subscript.slice directly. Say what 'enclosing function' is for module-level constants (e.g. '<module>'), and whether one allowlist entry may match several constants.",
        "Non-ref prose that stays correctly unflagged: tests/bench_ab_support.py:97 README text \"head\\n\" (not equal), docstrings at tests/bench_ab_support.py:6 and :84 (they still say ``head``; update them for truth). The REVIEW_PROBE and shell strings at tests/bench_harness_support.py:170 and tests/test_bench_real_ac03.py:292 are unflagged, which is why a broad word-boundary regex is a worse fix than the refspec rule below."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Extend the rule: a str Constant (including f-string literal parts) is also a finding when any ':'-separated part of it equals 'head' or ends with '/heads/head'. That catches tests/bench_commit_support.py:90 and nothing else in the scanned files. Name tests/bench_commit_support.py:90 and tests/test_bench_commit_ac01.py:118 in the AC's rename list. State the ac07 form: dict keys, or the named allowlist entry. Say 'direct operand'.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The refspec \"head:refs/heads/head\" names the fixture branch as a git ref but is not equal to 'head', so the scan passes with it left in. On macOS, after the rename, it silently pushes base as origin's refs/heads/head.",
      "suggested_name": "test_no_bench_test_names_head_as_a_git_ref (add the refspec-part rule)",
      "target": "work/tickets/WF-156.md:46-48 (AC-03 rule) / tests/bench_commit_support.py:90"
    },
    {
      "blocking": false,
      "missing": "The mandated (keyword, ref) split leaves 'head' in a Tuple, which the scan flags. The ticket must choose between the dict-key form and a named allowlist entry.",
      "suggested_name": "n/a (plan note for GREEN)",
      "target": "tests/test_bench_commit_ac07.py:105-112"
    },
    {
      "blocking": false,
      "missing": "The AC-01/AC-02 assertions against 'head' as a call argument would be flagged by the AC-03 scan. Compare against 'HEAD' instead.",
      "suggested_name": "test_make_repo_has_no_branch_named_like_HEAD",
      "target": "tests/test_bench_fixture_ac01.py, tests/test_bench_fixture_ac02.py"
    },
    {
      "blocking": false,
      "missing": "Importing the Labels class by name re-collects the WF-110 AC-07 tests under the AC-02 file. Import the module.",
      "suggested_name": "test_bench_helpers_default_second_ref_to_tip",
      "target": "tests/test_bench_fixture_ac02.py (import of Labels)"
    },
    {
      "blocking": false,
      "missing": "The expected PR body hard-codes `head` as the head ref name. Not caught by the scan; must be renamed with TIP (loud failure otherwise).",
      "suggested_name": "n/a (scope list)",
      "target": "tests/test_bench_commit_ac01.py:118"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/test_bench_fixture_ac01.py, _ac02.py, _ac03.py all match tests/test_bench_*.py (work/tickets/WF-156.md:10).",
      "requirement": "One test file per AC inside allowed_paths",
      "status": "EXISTS"
    },
    {
      "notes": "make_repo uses only git (tests/bench_ab_support.py:83-110).",
      "requirement": "Fixture callable without docker for AC-01",
      "status": "EXISTS"
    },
    {
      "notes": "h mutant falls back to [ac] run (checked in pass 1).",
      "requirement": "Mutant runner for pin+mutant",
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

### 2026-12-16T17:28:32+00:00 — tdd-reviewer <!-- agent-json:fa9efdf34c -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "non-blocking: on macOS the 'make_repo switches to head' mutant makes make_repo exit 128 before any assertion runs, so the test errors instead of failing. It still goes red. On Linux the branch-list assertion catches it. The suggested_fix makes this explicit, which would help when reading GREEN traces."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Optional: wrap the make_repo call so that a CalledProcessError is reported as a failure that names the ambiguous ref.",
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
        "non-blocking: the scan does not catch a regression in three of the listed renames, so they rest on their own enforcement. (1) The PR-body part '- Head: `head` (' at tests/test_bench_commit_ac01.py:118 is not equal to 'head', and no ':'-part of it equals 'head'. It still enforces itself: once finished() defaults to TIP, the rendered body says `tip` and the test fails unless it is renamed. (2) The docstrings at tests/bench_ab_support.py:6 and :84 use ``head`` inside longer text, so only review checks them. (3) The README content 'head\\n' at tests/bench_ab_support.py:97 is not a ref and is correctly left alone.",
        "non-blocking: I checked the remaining sites. Each is either flagged and should be renamed, or excluded on purpose, and none is mis-flagged. Flagged git refs: tests/test_bench_floor_ac02.py:33 (commit() switches to that branch, bench_floor_support.py:93), tests/test_bench_commit_ac09.py:155 (IfExp operand), tests/test_bench_commit_ac09.py:173, tests/test_bench_commit_ac06.py:45 (the manifest's 'ref' value, which becomes TIP), tests/test_bench_bad_ac02.py:31 and :60, tests/test_bench_commit_ac08.py:192, the f-string inner 'head' args (test_bench_ab_ac10.py:15, test_bench_ab_ac05.py:117), and bench_commit_support.py:90 'head:refs/heads/head' (caught by the ':'-part rule; the f-string part 'base:refs/heads/' is not). Excluded on purpose: the manifest key at tests/test_bench_commit_ac09.py:141 (a dict key and a subscript slice). Not flagged, correctly: the 'variant:' parts of f-strings and 'variant:nope'."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "Not counted as blocking: creating it is the work this ticket's GREEN step does. AC-01 and AC-02 read it with getattr, so before it exists they fail with an assertion rather than erroring.",
      "requirement": "constant TIP in tests/bench_ab_support.py",
      "status": "MISSING"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-156/g0b-red-cause.md and git-head-ambiguous-repro.py are both present.",
      "requirement": "evidence cited by the ticket (work/tickets/WF-156.md:15)",
      "status": "EXISTS"
    },
    {
      "notes": "Recorded in work/handoffs/harness/WF-156-fixture-branch-name.md:18 as 'no hit' for TIP. Non-blocking: label the line with the id [S-01] so it can be matched mechanically.",
      "requirement": "scope sweep S-01 result",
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

### 2026-12-16T17:31:49+00:00 — tdd-reviewer <!-- agent-json:a814bc0544 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Does not match the AC's allowlist rule. AC-03 says one entry covers one constant, but here one (file, scope) entry hides every finding in that function. It also keys on the bare function name, so two methods with the same name in different classes of one file would share an entry. This does not affect the run today: ALLOWED is empty. I grepped every test_bench_*.py and bench_*support.py and found no `head` constant that needs an entry once the planned renames and the ac07:105 dict split are done. If GREEN ever adds an entry, it has to count findings per entry (for example a (file, scope) -> count map, or a key that includes the line) and fail when the count differs.",
      "suggested_name": "test_no_bench_test_names_head_as_a_git_ref (tighten the allowlist only if an entry is ever added)",
      "target": "tests/test_bench_fixture_ac03.py:18,59-60 (ALLOWED keyed by (file, enclosing function))"
    },
    {
      "blocking": false,
      "missing": "Robustness only, not a GREEN cost. `%(refname:short)` prints `heads/<name>` when a short name is ambiguous. On macOS, a branch called `head` would print `heads/head`, and that string escapes the casefold check at :28. The fixed fixture is not affected. The mutants still go red: on macOS make_repo raises CalledProcessError, the TIP=head mutant is caught at :23, and on Linux the name prints as `head`. Using `--format=%(refname)` and stripping `refs/heads/` would make :28 independent of the platform.",
      "suggested_name": "test_no_branch_is_named_like_HEAD",
      "target": "tests/test_bench_fixture_ac01.py:27"
    },
    {
      "blocking": false,
      "missing": "Two renames the AC lists are not checked by the scan. (1) The docstrings at tests/bench_ab_support.py:6 and :84 contain ``head`` inside prose, which neither the equality rule nor the `:`-part rule catches. (2) The PR-body part \"- Head: `head` (\" at tests/test_bench_commit_ac01.py:118 has `:`-parts `- Head` and ` `head` (`, and neither equals `head`. (2) is still checked indirectly: :116 `rev(w.repo, \"head\")` is a finding, and once the fixture says TIP the real body no longer matches :118, so test_bench_commit_ac01 fails. (1) is documentation only. Neither is a GREEN cost; the close-out should confirm both renames by reading the diff.",
      "suggested_name": null,
      "target": "tests/test_bench_fixture_ac03.py:26-27 vs AC-03 rename list"
    }
  ],
  "infrastructure": [
    {
      "notes": "Expected missing at RED. It is the behaviour under test, and all three tests read it through getattr (ac01:21, ac02:16), so its absence shows up as an assertion failure. This is not a test-infrastructure gap.",
      "requirement": "bench_ab_support.TIP",
      "status": "MISSING"
    },
    {
      "notes": "tests/test_bench_commit_ac07.py:32 (head=\"head\"). Importing the module under the alias `ac07` (test_bench_fixture_ac02.py:10) means the loader does not collect its tests twice.",
      "requirement": "test_bench_commit_ac07.Labels.refused with a `head` parameter",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_bad_support.py:21 and :107. The assertion at test_bench_fixture_ac02.py:29-30 passes now and should keep passing.",
      "requirement": "bench_bad_support.VARIANT and again(head=VARIANT)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_ab_support.py:213 and :406, tests/bench_floor_support.py:31, tests/bench_commit_support.py:120. The parameter name stays `head`; only its default changes, so the parameters[\"head\"] lookup at ac02:27 is safe.",
      "requirement": "second-ref `head` parameter on argv, expected_report, again, finished",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": [
    "No RED helper defect found. One AC per file: ac01, ac02 and ac03 are separate files, so `[ac] run` (.harness/config.toml:33) does not mix the per-AC traces.",
    "AC-03 scan checks (tests/test_bench_fixture_ac03.py). The `parent` map at :33 is keyed by node identity, which is correct. Subscript at :39 uses `node is up.slice`, correct on 3.9+ where the Index wrapper is gone. Dict at :41: `node in up.keys` falls back to identity because AST nodes define no __eq__, and the None key of a `**` entry compares unequal, so tests/test_bench_commit_ac09.py:141 (`{**good, \"head\": {**good[\"head\"], ...}}`) is excluded twice over, as a key and as a slice, and stays green. Compare at :43 excludes only direct left/comparators, which matches the AC. ast.walk reaches the Constant parts of a JoinedStr on 3.11 and on 3.12+. The function walk at :45-48 ends at Module, which has no parent, and a class body reports `<module>`.",
    "The scan cannot flag its own constants: OWN is excluded at :23, and its `\"/heads/head\"` at :27 would otherwise be a finding. The sibling files are clean: ac01 uses \"HEAD\".casefold() (:11), and ac02's `\"head\"` appears only as a Subscript slice (:27, :29).",
    "The scan cannot pass vacuously: :55 asserts sources are found, and the bench_*support.py glob also matches bench_support.py.",
    "The scan stays red until every ref site is renamed. tests/bench_commit_support.py:90 `\"head:refs/heads/head\"` is caught by the `:`-part rule. tests/test_bench_commit_ac07.py:105 `(\"base\", \"head\")` is caught as a Tuple element and clears only after the dict split, where the key is excluded. tests/test_bench_commit_ac06.py:45 `\"ref\": \"head\"` is a dict value, so it is flagged and must be renamed; that is consistent with argv defaulting to TIP. tests/test_bench_commit_ac09.py:155 (IfExp) and :173 are flagged; both are real refs.",
    "The planned mutant is caught: tests/test_bench_ab_ac03.py:92 `\"head\"` is a Call argument, so it is flagged.",
    "AC-01 after the fix. The TIP assertions run before make_repo (:21-23), so on macOS the test fails on the assertion and not on exit 128. The tree comparison `tip^{tree}` vs `base^{tree}` (:31, f-string `{{tree}}`) is correct, and `tip^` == base is checked by SHA (:30). It reads git with plain `git -C`, which needs no user config. The temp dir is removed by addCleanup(shutil.rmtree, root, True) at :25, registered before make_repo runs, so it is cleaned up even if make_repo raises.",
    "Nothing passes before the change: ac01 and ac02 fail on the missing TIP, and ac03 fails on the 60 findings. Nothing fails for a reason other than the missing behaviour: the imports resolve because the tests directory is the cwd/sys.path under both `[ac] run` and `discover -s tests`."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
<!-- TODO until /ticket-close -->
