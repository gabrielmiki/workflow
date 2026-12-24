# WF-168: Tools: harden run_capture (containment, digits, redaction forms, pins)

## Consumer Summary
- `tools/run_capture.py` (CLI unchanged: `run_capture.py <transcript> --runs-dir <dir> [--project <dir>]`); exits 0
  with the record folder on stdout, 2 with `run_capture: <transcript> <reason>` on stderr and nothing written.
- Dates: `DATE` matches ASCII digits only; a transcript whose only timestamps use other digits is refused (exit 2).
- Containment: the record folder must be a real, direct child of the resolved runs dir with its own name; a folder
  that is a symlink (outside, nested, sibling, dangling) is refused. `run.md`/`meta.json` that are symlinks are
  refused before writing, and `write_file(path, text)` opens the folder and the file with `O_NOFOLLOW` (dir_fd). A symlinked runs dir itself is fine.
- Writes: `run.md` first, `meta.json` last (meta marks the session captured); any `OSError` while writing becomes
  exit 2 with only the error type (`cannot write the record: <Type>`), and the run stays capturable.
- Redaction: `HOME` covers `/Users/`, `/home/`, `/root`, `C:\Users\` (single or doubled backslashes), any case,
  folder names with spaces; `HOME_FOLDER` makes `public_name` of a home folder (POSIX or Windows) read "home".
  Gotchas: `see /Users/bob and src/x` over-redacts (chosen); a trailing `/Users/bob smith` at the end of text keeps
  ` smith` (accepted). Pasted secrets are not scrubbed (D1, documented in `redact`).
- `tools/module_view.py` `tools/` line names `module_view.py`, `run_capture.py`, `run_feedback.py`, `slow_tests.py`.
- Follow-ups: WF-175 (Git-ignored runs dir; a git failure worded as one), WF-171 comment (sync to PR #168). Routing pause 458c12b042ee.

## Context
Close the P3 findings WF-163's reviews left (FU-1 to FU-4, FU-6 of `work/handoffs/harness/WF-163-run-capture.md`):
ASCII-only `DATE`, a containment check on the record folder, more home-directory forms redacted, pins for the rows
WF-163 left unpinned, and a `tools/` line of `tools/module_view.py` that names every script.

## Acceptance criteria (approved)

### AC-01: A date written with non-ASCII digits is refused
Given a transcript whose only timestamp is `٢٠٢٦-٠٣-٠٤T23:30:00Z` (Arabic-Indic digits, an ASCII time)
When the script runs
Then it exits 2, names the transcript and writes nothing (the runs dir is not created); and `run_capture.DATE.fullmatch('٢٠٢٦-٠٣-٠٤')` is None and `run_capture.DATE.fullmatch('2026-03-04')` is not None
Seam: `tools/run_capture.py` command line; the module constant `run_capture.DATE`, loaded from its file (the pin)
Proof: pin+mutant: the pin passes, and fails when `DATE` goes back to `\d{4}-\d{2}-\d{2}`. The command-line row is
green before any change: since WF-170, `datetime.fromisoformat` already rejects such a stamp, so only the pin can see
the mutant (the ASCII `DATE` is defence in depth).

### AC-02: A record folder that is not a direct child of runs-dir is never written
Given a runs dir in which the record's folder name `<date>-<skill>-<project>` is, per row:
  | row | the entry at `<runs-dir>/<folder name>`                        |
  | 1   | a symlink to an empty folder `<scratch>/outside/`              |
  | 2   | a symlink to an empty folder nested inside the runs dir (`<runs-dir>/sub/inner`) |
  | 3   | a dangling symlink to `<scratch>/nowhere` (today an uncaught FileExistsError, exit 1) |
When the script runs
Then it exits 2 through the refusal path (stderr names the transcript), the runs dir's tree (relative path → bytes,
a symlink as its link text) is unchanged, the target folder of row 1 or 2 stays empty, `<scratch>/nowhere` does not
exist, and no new top-level entry appears in the scratch folder (the project's `.git/` is not observed: `git status`
refreshes its index); and (edge) a runs dir that is itself a symlink to another folder is captured as before, into a direct child of
the folder it points to
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the rows pass, and rows 1 and 2 fail when the containment check is removed (the record is written
through the symlink)

### AC-03: Further home-directory forms are redacted (security invariant)
Given author messages and Write-tool paths holding each form, and a `--project` at `<scratch>/users/bob` (lower case):
  | form                          | written as                | reads as                |
  | `/root`                       | `/root/x`                 | `[PRIVATE]/x`           |
  | lower-case `/users`           | `/users/bob/x`            | `[PRIVATE]/x`           |
  | upper-case `/HOME`            | `/HOME/bob/x`             | `[PRIVATE]/x`           |
  | Windows                       | `C:\Users\bob\x`          | `[PRIVATE]\x`           |
  | a name with a space           | `/Users/bob smith/x`      | `[PRIVATE]/x`           |
  | Windows, a name with a space  | `C:\Users\bob smith\x`    | `[PRIVATE]\x`           |
When the script runs
Then no file name, folder name, `run.md` byte, `meta.json` field other than `repository_root` and
`skill_owner_root` (kept verbatim by WF-170), stdout or stderr holds `bob` or `smith`, and each form reads as its row
says; and (edge, words kept) `see /Users/bob and /home/bob/notes` reads `see [PRIVATE] and [PRIVATE]/notes`, and
`/rootfs/x`, `/homework/x` and `/users2/x` are left as written; and (edge, over-redaction chosen) `see /Users/bob and src/x` reads `see [PRIVATE]/x`: a name may hold spaces, so the
words up to the next `/` are taken as the name; losing words is the safe side of the trade
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the scan passes, and fails when the case-insensitive flag is removed from `HOME` (the `/users`
and `/HOME` rows leak); a second named variant drops it from `HOME_FOLDER` (the folder name and `meta.project` leak)

### AC-04: The rows WF-163 left unpinned are pinned
Given, per row:
  | row | input                                                                                                      |
  | a   | a committed `README.md` (committed before T), then an uncommitted edit to it and an untracked file beside it |
  | b   | an author message naming the owner bare, outside any path (`ask alice about it`)                           |
  | c   | a relative transcript path that does not exist (`missing.jsonl`, run from the scratch folder) and an existing, empty runs dir |
  | d   | sessions `abcdefgh-1` and `abcdefgh-2`, captured once each, then `abcdefgh-2` again |
When the script runs
Then a: `dirty` is false (and true when the edit is in the skill folder, as WF-163 pinned); b: the message reads
`ask alice about it` in `run.md`; c: it exits 2, stderr names `missing.jsonl` exactly as typed, and the runs dir
stays empty; d: the folders are `2026-03-04-project-vision-pdemo` and `2026-03-04-project-vision-pdemo-abcdefgh`, the
repeat exits 2 with stderr holding `already captured` and the suffixed name, and both records keep their bytes
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the rows pass, and row a fails when `git status --porcelain -- <skill dir>` becomes
`git status --porcelain` (both the `--` and the path dropped).
Every row is green before any change (they pin today's behaviour); the RED of this AC is the killed mutant.
Row d replaces the ticket's "the second capture replaces the suffixed record": WF-170 AC-06 made a run captured once.

### AC-05: The module view describes tools/ correctly
Given the repository
When `python3 tools/module_view.py --check` runs
Then it exits 0, and the `tools/` line of `REPO_TREE` names every file of `git ls-files 'tools/*.py'` (today
`module_view.py`, `run_capture.py`, `run_feedback.py`), and `docs/architecture-implementation.md` carries that line
Seam: `tools/module_view.py --check`; `module_view.REPO_TREE` (the asserting pin: `--check` regenerates the doc
from `REPO_TREE`, so it cannot see a consistent omission)
Proof: pin+mutant: the pin passes, and fails when `run_capture.py` is left out of the line

### Decisions (approved: A, D1 document only, D2 decline streaming)
1. Secrets typed by the author: document only (the docstring says `run.md` copies typed text verbatim apart from
   home paths, so a pasted secret stays in the record), no scrub. Scrubbing is out of the ticket's scope.
2. F-05 (the whole transcript in memory): not streamed. No measure shows a transcript too big to read; streaming
   with one pass would rewrite every reader of `lines`. Recorded as a decline with that reason.

## Impact Analysis
- Touches: `tools/run_capture.py` (`DATE`, `HOME`, `HOME_FOLDER`, `write_record` containment, docstring),
  `tools/module_view.py` (`REPO_TREE` `tools/` line), the generated `docs/architecture-implementation.md`, new tests
  `tests/test_run_capture_wf168_ac0{1..4}.py` and `tests/test_module_view_wf168_ac05.py`.
- Riskiest: the redaction pattern (over-redaction of author words; a name with a space). WF-163 AC-03 and WF-170
  AC-02 tests keep the earlier forms.
- Blast radius: `tools/` only; nothing imports `run_capture`; `module_view --check` is part of the full gate.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | WF-163 | Internal code | ticket `dependencies` | yes, 619fc4e on origin/main | proceed |
  | WF-170 | Internal code | ticket `dependencies` | yes, 0d47eac on origin/main | proceed + note (capture once changes AC-04 row d) |

### Scope sweep
- New identifiers: none public; `DATE`, `HOME`, `HOME_FOLDER` are grepped in `tests/`: no test names them.
- `REPO_TREE` change → `docs/architecture-implementation.md` is generated from it and `--check` compares it: hit,
  added to `allowed_paths`. `docs/architecture.md` is generated from `bin/` only: no hit.
- `tests/test_module_view*.py` pin `REPO_TREE` entries (`LICENSE`) but not the `tools/` text: no hit.
- `.harness/checklists/scope-sweep.md`: no items.
- Test helpers: `Case.capture` gains a `cwd` (AC-04 row c) and a tree-snapshot helper (AC-02), both in
  `tests/run_capture_support.py` (already in scope).

### allowed_paths (proposed)
- `tools/run_capture.py`: the change.
- `tools/module_view.py`: the `tools/` line of `REPO_TREE`.
- `docs/architecture-implementation.md`: generated from `REPO_TREE`; `--check` fails until regenerated.
- `tests/test_run_capture_*.py`, `tests/run_capture_support.py`: AC-01 to AC-04 tests and helpers.
- `tests/test_module_view_wf168_*.py`: the AC-05 pin.

### Changes from the tdd-reviewer (plan, NEEDS_REVISION)
- AC-01: the pin uses `DATE.fullmatch`, as `first_time` does.
- AC-02: observation scoped to the runs-dir tree, the symlink targets and the scratch top level (not `.git/index`,
  which `git status` rewrites); row targets named inside the scratch folder; row 3's exit-2 path stated.
- AC-03: named mutant is the dropped case-insensitive flag (on `HOME`; second on `HOME_FOLDER`); stdout and stderr
  scanned; the over-redaction case decided and pinned.
- AC-04: mutant drops both `--` and the path; `README.md` committed first; row d's folder names concrete.
- AC-05: the script list comes from `git ls-files`; the REPO_TREE pin is the asserting test; scope widened.

## Plan (by AC)
Not structural (no new module, schema or setting): no architecture-reviewer.

### AC-01
- [x] Test `tests/test_run_capture_wf168_ac01.py`: CLI row (Arabic-Indic date, exit 2, runs dir absent) and the pin
  (load `tools/run_capture.py` with `importlib.util.spec_from_file_location`, `DATE.fullmatch`).
- [x] Change `tools/run_capture.py::DATE` to `[0-9]{4}-[0-9]{2}-[0-9]{2}`.
- Mutant `mutants/WF-168-AC-01-date-unicode-digits.diff`: `DATE` back to `\d{4}-\d{2}-\d{2}`.

### AC-02
- [x] Helper `run_capture_support.tree(path)` (relative path → bytes, a symlink as `-> <link text>`).
- [x] Test `tests/test_run_capture_wf168_ac02.py`: rows 1 to 3 and the symlinked runs-dir edge.
- [x] `write_record`: after `record_folder`, before any git call is not possible (the folder needs the identity
  only), so check right after `record_folder` and before `mkdir`: refuse (ValueError) unless
  `folder.resolve().parent == runs_dir.resolve()` and `folder.resolve().name == folder.name`.
- Mutant `mutants/WF-168-AC-02-no-containment.diff`: the check removed.

### AC-03
- [x] Test `tests/test_run_capture_wf168_ac03.py`: every form, `--project <scratch>/users/bob`, scan of names, run.md,
  meta.json minus the two roots, stdout, stderr; the edge rows (`/rootfs`, `/homework`, `/users2`, words kept,
  over-redaction).
- [x] `HOME` becomes, with `re.IGNORECASE`: `/(?:users|home)/<name>` | `/root(?![^/\\\s"'`<>])` |
  `[a-z]:\\{1,2}users\\{1,2}<name>`, where `<name>` is a run of non-separator, non-newline, non-quote characters not
  ending in whitespace and followed by the separator, else a run without whitespace.
- [x] `HOME_FOLDER` gets `re.IGNORECASE`.
- [x] Docstring (D1): typed text is copied verbatim apart from home paths, so a pasted secret stays in the record.
- Mutants `mutants/WF-168-AC-03-home-case-sensitive.diff` (flag dropped from `HOME`) and
  `mutants/WF-168-AC-03-home-folder-case-sensitive.diff` (from `HOME_FOLDER`).

### AC-04
- [x] `Case.capture(..., cwd=None)` in `run_capture_support.py`.
- [x] Test `tests/test_run_capture_wf168_ac04.py`: rows a to d (green before code).
- Mutant `mutants/WF-168-AC-04-dirty-whole-repo.diff`: `git status --porcelain -- <skill dir>` → `git status --porcelain`.

### AC-05
- [x] Test `tests/test_module_view_wf168_ac05.py`: `--check` exits 0; the `tools/` entry of `REPO_TREE` names every
  `git ls-files 'tools/*.py'`; `docs/architecture-implementation.md` holds the line.
- [x] `tools/module_view.py::REPO_TREE` `tools/` line: `module_view.py`, `run_capture.py` (a transcript into a run
  record), `run_feedback.py` (feedback into a run record); regenerate the docs with `python3 tools/module_view.py`.
- Mutant `mutants/WF-168-AC-05-tools-line-omits-run-capture.diff`: `run_capture.py` dropped from the line.

## Progress
- [x] `/ticket-load` → branch `feat/WF-168-run-capture-hardening` at 0d47eac; no ask-once gate.
- [x] `/ticket-normalize` → tdd-reviewer plan NEEDS_REVISION folded in; approval pause 7ff2a7588d88 resolved
  `A: approve as drafted, D1 document only, D2 decline streaming`; guard armed (6 paths, 5 ACs, all pin+mutant).
- [x] RED: `h trace WF-168 --expect red` exit 0 (run_exit 1), every failure an assertion; tdd-reviewer RED
  NEEDS_REVISION (AC-03 rows shared one expected text; stdout scan not hermetic; ls-files split) fixed, then READY;
  `h verdict require WF-168 tdd-reviewer --phase red` exit 0.
- [x] GREEN, one gated commit each, no red attempt: AC-01 9ba78cf, AC-02 4156ca0, AC-03 30cf01a, AC-04 411be33 (tests
  only), AC-05 b7a05a4. clear-review APPROVE (one judgement call: check-then-mkdir is not atomic against a racing
  local writer).
- [x] Mutants, each `h mutant … "result": "killed"`: `mutants/WF-168-AC-01-date-unicode-digits.diff`,
  `WF-168-AC-02-no-containment.diff`, `WF-168-AC-03-home-case-sensitive.diff`,
  `WF-168-AC-03-home-folder-case-sensitive.diff`, `WF-168-AC-04-dirty-whole-repo.diff`,
  `WF-168-AC-05-tools-line-omits-run-capture.diff`.
- [x] G0 `h trace WF-168` exit 0; G0-scope `h scopecheck WF-168` exit 0 (9 files, no violation); G0b
  `h gate g0b WF-168` GREEN (797 tests OK, skipped 34; selftest 471 OK).
- [x] G1: N/A (not configured). Every AC is pin+mutant; the mutants above are the proof.
- [x] Rebased onto origin/main 9da6979 (WF-169 merged, relayed by the lead): the five commits replayed cleanly, now
  3d2e6ef 82d413b c200f34 ef49dc2 510b09c. WF-169 added `tools/slow_tests.py`, so AC-05 went red on the new base;
  6be4104 names it in the `tools/` line (one gated AC-05 commit, green on the first call). All six mutants re-saved
  on 6be4104 and killed again. G0 and G0-scope exit 0 on the new head; G0b re-run on it.

- [x] G2 round 1: tdd-reviewer final READY (one non-blocking gap: the `.name` clause of the containment check had
  no row); security-reviewer CHANGES_REQUIRED (P2: a `run.md` or `meta.json` symlink inside a real record folder
  redirected the write; P3: Windows home folder named its owner; P3: check-then-use; P3: trailing surname).
  Fixed: f7a3ce6 (AC-02: refuse a symlinked record file before writing, write with O_NOFOLLOW; rows for a sibling
  folder link, a run.md link to an outside file, a dangling meta.json link), e342a80 (AC-03: `HOME_FOLDER` covers
  `C:\Users\<name>`, module pin on `public_name`). Each new guard was removed by hand and its row went red.
  Mutants re-saved on e342a80, all killed; G0 and G0-scope exit 0; G0b re-run; both reviewers re-run.

- [x] G2 round 2: security PASS (P3 robustness: OSError not caught; meta.json written first). tdd-reviewer final
  NEEDS_REVISION: `O_NOFOLLOW` in `write_file` had no test (the pre-check refuses first). Fixed in 0e51214: a module
  pin calls `write_file` on a symlink to an outside file and on a dangling one (OSError, nothing written or
  created); `main` turns an OSError into the exit-2 refusal without the error's text (it may name a home path);
  `run.md` is written before `meta.json`, so a failed write leaves the run capturable. New mutant
  `mutants/WF-168-AC-02-write-file-follows-symlink.diff`; all seven mutants killed on 0e51214.

- [x] G2 round 3: security PASS at 0e51214 (no new finding; note: a git OSError inside the capture now also reads
  "cannot write the record", right exit, loose wording: follow-up). tdd-reviewer final NEEDS_REVISION: the OSError
  refusal and the write order had no command-line test. Fixed in e617d6b (test only); nine mutants killed there.

- [x] G2: `h verdict require WF-168 tdd-reviewer security-reviewer --phase g2` exit 0 (tdd-reviewer final READY at
  e617d6b; security-reviewer PASS at 0e51214, e617d6b is test only). G0b GREEN on e617d6b (808 tests OK, skipped 34;
  selftest 471 OK). `h gate full WF-168` exit 0: `G2: GREEN` (full[0] rc=0: unittest, selftest, module_view --check).


- [x] Close, rebased twice more: onto 16ae66e (WF-169's chore PR, signals and handoffs only), then, relayed by the
  lead, onto 395d4c0 (WF-166 and WF-167 merged: `tools/run_drafts.py`, `tools/run_backfill.py`). AC-05 names both in
  6d2e336 (one gated AC-05 commit, green on the first call); the AC-05 mutant re-saved and killed; the other eight
  still apply. G0 and G0-scope exit 0 on 6d2e336; G2 verdicts still present; G0b and the full gate re-run.
- [x] Follow-ups routed (pause 458c12b042ee, A, by the lead under the human's delegation): WF-175 filed
  (`work/tickets/WF-175.md`, FU-1 + FU-2), comment on WF-171 (`work/tickets/comments/WF-171.md`), FU-3 dropped;
  four `follow_up` signals.
- [x] Rebased onto a459e3d (WF-167's chore PR, `work/` only); `h audit WF-168` exit 0 at e986af7; pushed, PR #176
  opened; `in_review`.

- [x] PR review (lenses, gpt-6.1-sol, `CODEX_HOME=/Users/mikigabriel/.codex-review`, pause d8dc000e607d A): review
  6488433632 on e986af7, one finding. F-01 (security, major): the record folder swapped for a symlink after the check
  redirected both writes (reproduced: `evidence/WF-168/f01-race-repro.txt`); escalated, pause f3c0f25447fc, answer A
  (fix; FU-3's accepted race no longer holds). Fixed 8fc3d8c: `write_file` opens the folder with
  O_DIRECTORY|O_NOFOLLOW and the file relative to it (dir_fd). Pin failed before (3 failures, both files written
  outside), green after; new mutant `WF-168-AC-02-folder-follows-symlink` killed, `write-file-follows-symlink` re-saved
  and killed. `dispose` exit 0 (comment 8012914108); `final` recorded 8fc3d8c. The reviewers saw e986af7 only; the
  correction was judged by the implementer, not re-reviewed.
- [x] CI selftest pass on 8fc3d8c; G0b GREEN (830 OK, skipped 34; selftest 471 OK) and `h gate full` G2: GREEN on
  8fc3d8c. PR #176 merged as 5f85d86 (2026-12-23T23:31:20Z) before the merge question was asked: merge pause
  7125037d55d2 recorded after the fact and resolved `merged`. `h review finalize WF-168`: done, guard released.
  Memory queue applied (ticket-id-vs-pr-number: the WF-168 case; the G0b-in-background lesson was already there).
### AC amendments found at G2 (rows added beyond the approved Gherkin, for the human to confirm at the merge)
- AC-02: a symlink to a sibling folder directly under the runs dir is refused; a `run.md` symlinked to an outside
  file and a dangling `meta.json` symlink inside a real record folder are refused before anything is written; a
  record file symlinked after that check is not followed (module pin on `write_file`), and the run exits 2.
- AC-02: a record write that fails (a folder where `run.md` goes) exits 2, stderr names only the error type, nothing is
  written, and the run can be captured once the cause is gone (e617d6b; mutants `WF-168-AC-02-meta-written-first`,
  `WF-168-AC-02-no-oserror-refusal`).
- AC-03: a Windows home folder (`C:\Users\<name>`, any case) names no owner: module pin on `public_name`.
- AC-02 (review F-01): a record folder swapped for a symlink after the check is not followed: module pin on
  `write_file`, both files refused, nothing written outside.

## Current state
- Phase: done. PR #176 merged as 5f85d86 (reviewed e986af7, final head 8fc3d8c). Guard released.
- Pauses: 7ff2a7588d88, 458c12b042ee, d8dc000e607d, f3c0f25447fc, 7125037d55d2 (merge, `merged`): all resolved.
- For the human on return: confirm the AC amendments (list above, decided at G2 and in review); delete the stray
  comment on PR #168 (8001623801).
- Decisions: D1 secrets documented in the docstring, not scrubbed; D2 transcript not streamed (no measure);
  AC-04 row d is "refused" (WF-170 capture once); over-redaction of `see /Users/bob and src/x` is chosen.

## Do-NOT-redo
- RED, GREEN, G0 to G2: all done; re-save a mutant only if its file changes again, and re-run G0b and G2 after any
  production change.

## Next steps
1. None for WF-168 after the chore PR (`chore(WF-168): harness signals`). Follow-ups: WF-175, the comment on WF-171.

## Resume with
- nothing: the ticket is done

## Environment & constraints
- Test: `cd tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_run_capture_wf168_ac01` · constraints:
  stdlib-only; made-up names only (`alice`, `bob`); nothing under `private/`.

## Follow-ups
- Wording (security note, G2): an OSError from a git call inside the capture (git not installed) is reported as
  "cannot write the record"; the exit (2) is right, the words are loose. Small follow-up, not done here.
- Known gaps (security P3, G2): (1) the record folder is checked, then created: a folder swapped for a symlink
  between the two redirected it. Accepted at first, then fixed in this PR (review F-01, 8fc3d8c). (2) Still accepted:
  `my home is /Users/bob smith` with no separator after the name keeps
  ` smith`: the cost of keeping `see [PRIVATE] and [PRIVATE]/notes` (AC-03 edge, approved design).
- A comment on WF-168 arrived from WF-170 (routing pause d2d6b2db4b6d, FU-2, `work/tickets/comments/WF-168.md`):
  require the runs dir to be Git-ignored when it is inside a work tree. It came after the approval and no approved
  AC carries it: raised with the lead at the merge question, not done in this run.
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | `work/tickets/comments/WF-168.md` (WF-170 routing pause d2d6b2db4b6d, its FU-2): runs dir must be Git-ignored inside a work tree | new_ticket | WF-175 |
| FU-2 | security-reviewer G2 round 3 note: a git OSError inside the capture reads "cannot write the record" | bundle_into FU-1 | WF-175 |
| FU-3 | security-reviewer G2 P3: folder check-then-mkdir race; trailing surname at end of text | drop: accepted gaps (local single-user tool; approved AC-03 redaction design). The race was then fixed in this PR (review F-01, pause f3c0f25447fc); only the trailing surname stays accepted | — |
| FU-4 | Current state incident: `h ticket sync WF-168` posted to PR #168 | comment_on WF-171 (`work/tickets/comments/WF-171.md`) | WF-171 |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-23T17:05:21+00:00 — tdd-reviewer <!-- agent-json:2edcfd17f2 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The pin must use DATE.fullmatch, as first_time does (tools/run_capture.py:67). Otherwise an implementation that anchors only one end can pass with `search`.",
        "The CLI row is green before any change, so only the pin can see the mutant. That is stated and acceptable. The claim that `fromisoformat` rejects the stamp gets checked at RED, where the row must actually pass on the gate's Python (3.11+ floor)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Then: `run_capture.DATE.fullmatch('٢٠٢٦-٠٣-٠٤')` is None and `run_capture.DATE.fullmatch('2026-03-04')` is not None.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Not deterministic: 'no file is added or changed under the scratch folder' includes the project's `.git/index`. The fixture sets the skill files' mtimes back after the commit (run_capture_support.py:98-99). So `git status` in skill_stamp (tools/run_capture.py:196) refreshes and rewrites the index on every capture that reaches it. If the containment check sits just before `folder.mkdir` (tools/run_capture.py:271-272), the check is correct, git has already run, and a whole-scratch byte snapshot fails anyway. The test would then fail for a reason other than the behaviour.",
        "Row 1's target 'outside the runs dir' must be named inside the scratch folder (e.g. `<scratch>/outside/`), so the absence of a write can be seen from outside the script.",
        "Row 3 (dangling symlink) is red today for a different reason: mkdir raises FileExistsError, which is uncaught, so the exit code is 1, not 2. Fine as a RED row, but the AC should say the refusal is the ValueError path (exit 2, the transcript named)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Then: it exits 2, stderr names the transcript, the runs dir's tree (relative path -> bytes, symlinks as their link text) is unchanged, the tree of `<scratch>/outside/` (row 1) or `<scratch>/runs/sub/inner` (row 2) is unchanged and empty, and no new top-level entry appears in the scratch folder. The project's `.git/` is not part of the observation.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "The named mutant does not exist in the proposed design. A case-insensitive `users|home` has no separate 'lower-case /users alternative'. Name a concrete broken variant of the planned regex: dropping `re.IGNORECASE` (or `(?i)`) from HOME kills the `/users` and `/HOME` rows; dropping it from HOME_FOLDER leaks `bob` into the folder name and `meta.project` through `--project <scratch>/users/bob`.",
        "Security invariant (personal data), channel coverage: the scan covers file and folder names, run.md and meta.json, but not stdout and stderr. stdout prints the record path (tools/run_capture.py:301). Add both streams to the scan.",
        "Over-redaction is not decided. With the 'followed by /' name form, `see /Users/bob and src/x` reads `see [PRIVATE]/x` and drops the author's words `and src`. The edge row only shows a case that passes. Add one row that pins what happens when a bare home path is followed by words and a later `/`, so the behaviour is chosen rather than accidental (non-blocking)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Proof: the scan fails when `re.IGNORECASE` is removed from HOME. Then also: stdout and stderr of the run hold neither `bob` nor `smith`. Add an edge row: `/Users/bob and src/x` reads <decided text>.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The mutant must drop both `--` and `str(skill_dir)` from `git status` (tools/run_capture.py:196). Dropping only `--`, as the invocation phrased it, leaves the skill folder as a pathspec. Row a would stay green and the mutant would survive.",
        "Row a: `README.md` must be tracked and committed before the edit (the Case fixture commits only `.claude/skills/`). Its edit does not trip changed_after, which looks only at the skill folder. The 'true when the edit is in the skill folder' half is already pinned (tests/test_run_capture_ac06.py:24-38, tests/test_run_capture_wf170_ac05.py:69-73).",
        "Row d: name the expected folders concretely, e.g. `2026-03-04-project-vision-pdemo` and `2026-03-04-project-vision-pdemo-<first 8 chars>` for ids such as `abcdefgh-1` and `abcdefgh-2`, and require stderr to hold the suffixed name and `already captured`.",
        "Rows b, c and d have no mutant. They pin today's behaviour, which is acceptable because row a carries the AC's named mutant."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Proof: row a fails when `git status --porcelain -- <skill dir>` becomes `git status --porcelain`.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "`--check` alone cannot kill the mutant. It regenerates the doc from REPO_TREE (tools/module_view.py:832, 895-900), so a consistent edit to REPO_TREE and the doc passes. Only the REPO_TREE pin sees it. That is consistent with the Proof line, but the pin must be the asserting test.",
        "Derive the script list from `git ls-files 'tools/*.py'` (or from globbing tracked files), not from a fixed list, so 'every tracked tools/*.py' stays true when a script is added (non-blocking).",
        "Scope: the planned test file `tests/test_module_view_wf168_ac05.py` and the generated `docs/architecture-implementation.md` are not in the ticket's `allowed_paths` (work/tickets/WF-168.md:10). The glob covers only `tests/test_run_capture_*.py`. The handoff says they were added, but the ticket front matter must carry them before the guard is armed, or RED and GREEN writes are refused."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "allowed_paths += [\"docs/architecture-implementation.md\", \"tests/test_module_view_wf168_ac05.py\"]",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "The AC-02 observation must be scoped to the runs dir, the symlink targets and the scratch top level, not the project's .git (git status rewrites .git/index, tools/run_capture.py:196)",
      "suggested_name": "test_row_1_symlink_outside_is_refused_and_target_untouched",
      "target": "tools/run_capture.py::write_record (containment check)"
    },
    {
      "blocking": false,
      "missing": "AC-03 scan of stdout and stderr for `bob` and `smith`",
      "suggested_name": "test_no_stream_names_the_owner",
      "target": "tools/run_capture.py::main (stdout)"
    },
    {
      "blocking": false,
      "missing": "A row deciding how `/Users/bob and src/x` reads",
      "suggested_name": "test_words_between_a_home_and_a_later_path_are_kept_or_decided",
      "target": "tools/run_capture.py::HOME (over-redaction)"
    }
  ],
  "infrastructure": [
    {
      "notes": "Case.repo_at, tests/run_capture_support.py:147",
      "requirement": "Scratch repo at a chosen path (`<scratch>/users/bob`) for AC-03",
      "status": "EXISTS"
    },
    {
      "notes": "Case.capture (tests/run_capture_support.py:106-112) takes no cwd. Add a `cwd` parameter in run_capture_support.py, which is in allowed_paths.",
      "requirement": "Run the script with cwd = scratch folder (AC-04 row c, relative `missing.jsonl`)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Only the top-level name listing exists (ChangedAfter.outside, tests/test_run_capture_wf170_ac05.py:23). Add it to run_capture_support.py.",
      "requirement": "Tree snapshot helper (relative path -> bytes, symlink text) for AC-02",
      "status": "INCOMPLETE"
    },
    {
      "notes": "importlib.util.spec_from_file_location. The module has a __main__ guard (tools/run_capture.py:305).",
      "requirement": "Load tools/run_capture.py by path for the AC-01 pin",
      "status": "EXISTS"
    },
    {
      "notes": "work/tickets/WF-168.md:10 lacks docs/architecture-implementation.md and tests/test_module_view_wf168_ac05.py",
      "requirement": "allowed_paths for the AC-05 test and the generated doc",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no S-NN items. The hits are recorded in the handoff's Scope sweep section.",
      "requirement": "Scope sweep results",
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

### 2026-12-23T17:17:22+00:00 — tdd-reviewer <!-- agent-json:09d1483221 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: the per-row 'reads as' assertions are aliased. Four rows (/root/x, /users/bob/x, /HOME/bob/x, /Users/bob smith/x) all expect the same text '[PRIVATE]/x', and both Windows rows expect '[PRIVATE]\\x'. assertIn(f\"\\n{reads}\\n\", text) and assertIn(f\"\\n- {reads}\", text) therefore pass for one row as long as any other row with the same output is redacted. The /root row contains no owner name, so test_no_name_byte_or_output_holds_the_owner cannot see it either. A GREEN that never redacts /root (run.md keeps '/root/x' as written) passes all three AC-03 tests, because KEPT only checks that '/rootfs/x' stays as written. For the other rows the owner scan finds a leak, but it cannot tell the expected '[PRIVATE]/x' from wrong output such as the whole path dropped or '[PRIVATE]x'. Fix: give each row its own tail (for example /root/x1 -> [PRIVATE]/x1, /users/bob/x2 -> [PRIVATE]/x2, ..., C:\\Users\\bob smith\\x6 -> [PRIVATE]\\x6), or assert the exact ordered list of fenced messages and '- ' lines in run.md, so each row can be deleted on its own and be seen.",
      "suggested_name": "test_each_form_reads_as_its_own_row_with_a_distinct_tail",
      "target": "tests/test_run_capture_wf168_ac03.py:190-192, :228-234 (FORMS / test_each_form_reads_as_its_row_in_messages_and_in_written_paths)"
    },
    {
      "blocking": false,
      "missing": "Not hermetic (non-blocking): on success stdout is the record folder path, and that path includes the random mkdtemp suffix and TMPDIR. If the random characters happen to spell 'bob' (about 1e-4 per run), the owner scan fails for a reason other than the behaviour. Remove str(self.tmp) from stdout before scanning, or check that stdout equals str(self.folder) and scan only the part after self.runs.",
      "suggested_name": "test_no_name_byte_or_output_holds_the_owner (scan stdout with the scratch prefix removed)",
      "target": "tests/test_run_capture_wf168_ac03.py:225 (stdout scan) with tests/run_capture_support.py:85 (mkdtemp)"
    },
    {
      "blocking": false,
      "missing": "RED helper defect (non-blocking): the git ls-files output is split on whitespace (listed.stdout.split()), and a separator like that can occur in a tracked file name. Use git ls-files -z and split on '\\0', dropping the empty last element.",
      "suggested_name": "test_the_tools_line_names_every_tracked_tool_and_the_check_passes (ls-files -z)",
      "target": "tests/test_module_view_wf168_ac05.py:340-342"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:160-169. os.walk does not follow links by default; a symlinked folder is recorded by its link text and not walked; a dangling link is in files and is read with readlink. It is correct for rows 1-3.",
      "requirement": "tree() helper: runs-dir snapshot that never follows symlinks (AC-02 outside observation)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_capture_support.py:106-113",
      "requirement": "Case.capture cwd parameter (AC-04 row c)",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-168-AC-04-dirty-whole-repo.diff exists. The kill is not proven until h mutant runs on a HEAD that includes the committed test. By reading the test it should die: the README edit and untracked.md make the whole-repo porcelain output non-empty, and tools/run_capture.py:196 is the line it mutates.",
      "requirement": "Named mutant for AC-04 (git status --porcelain of the whole repo)",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": "Checked and sound. One AC per file. Every negative claim is seen from outside the code under test. AC-01: the runs dir is not created, and the pin on DATE loaded from its file catches the \\d mutant (tools/run_capture.py:22). AC-02: the tree() snapshot of the runs dir, an empty target folder, a non-existent nowhere and an unchanged scratch listing; the stderr prefix 'run_capture: {t} ' matches only the ValueError refusal path (tools/run_capture.py:296), not 'cannot read' (:290); removing the containment check makes rows 1 and 2 exit 0, so the named mutant dies. AC-03: raw bytes of run.md, meta.json fields other than the two verbatim roots, names from os.walk, stdout and stderr. Mutant 1 (HOME without the case-insensitive flag) leaks bob through /users/bob/x and /HOME/bob/x. Mutant 2 (HOME_FOLDER without it) leaks bob through the folder name and meta.project, because public_name at tools/run_capture.py:144 is not redacted. The blocking defect is the reads-as aliasing above. AC-04: the row c message matches tools/run_capture.py:290 as typed. In row d, a third folder written by the repeat would change the keys of the 'before' dict, so it would be caught. AC-05: the REPO_TREE pin and the doc row match the formats at tools/module_view.py:44-51 and :832.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T17:17:55+00:00 — tdd-reviewer <!-- agent-json:3ee7eefd5a -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-168/tests/run_capture_support.py:160-169",
      "requirement": "tree() helper: snapshot of the runs dir that never follows symlinks (AC-02 outside observation)",
      "status": "EXISTS"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-168/tests/run_capture_support.py:106-113",
      "requirement": "Case.capture cwd parameter (AC-04 row c)",
      "status": "EXISTS"
    },
    {
      "notes": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-168/work/handoffs/harness/mutants/WF-168-AC-04-dirty-whole-repo.diff exists. The kill is still unproven: h mutant runs on HEAD, so run it after the AC-04 test is committed. From reading the test, row a should kill it (it mutates tools/run_capture.py:196). This is not a blocker at RED.",
      "requirement": "Named mutant for AC-04: git status --porcelain over the whole repository",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "RED",
  "notes": "Re-review after fixes. I read the working-tree files directly. All three findings are resolved. (1) Blocking finding: in tests/test_run_capture_wf168_ac03.py:17-19 each row of FORMS now has its own tail (x1 to x6). The fenced check (:62) and the '- ' check (:63) now match one row each. None of the expected lines is a prefix of another or matches a KEPT or EDGES line. So a row left unredacted, including /root/x1 which names no owner, fails on its own. (2) tests/test_run_capture_wf168_ac03.py:53-54 asserts that stdout equals str(self.folder). This holds: the script prints runs_dir/name with the runs dir exactly as passed, and only_record builds the folder from the same self.runs. The test then scans only what follows str(self.runs), so the random mkdtemp suffix is no longer scanned. One cosmetic point: these two asserts sit inside the per-owner subTest loop and run twice. That is harmless. (3) tests/test_module_view_wf168_ac05.py:21-23 now calls git ls-files -z, splits on NUL and drops empty items. Nothing else changed: one AC per file, negative claims are still seen from outside the mechanism, and each named mutant (AC-01 DATE back to \\d, AC-02 containment check removed, AC-03 case-insensitive flag removed from HOME and from HOME_FOLDER, AC-05 run_capture.py left out of the tools/ line) still makes a selected test fail.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T19:07:15+00:00 — tdd-reviewer <!-- agent-json:55cbf8179e -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_run_capture_wf168_ac02.py rows 1-3 and the symlinked-runs-dir edge all stay green without the `or folder.resolve().name != folder.name` clause at tools/run_capture.py:279. Row 1 resolves to <scratch>/outside, row 2 to <runs>/sub/inner and row 3 to <scratch>/nowhere, and the first disjunct (parent != runs_dir) catches all three. The second clause only fires for a link to a sibling folder directly under the runs dir (<runs>/<BASE> -> <runs>/other), where the record would land in another folder. No test covers that case.",
      "suggested_name": "test_row_4_a_symlink_to_a_sibling_folder_in_the_runs_dir_is_refused (tagged @ac(WF-168:AC-02), in tests/test_run_capture_wf168_ac02.py, using the existing `refused` helper with target self.runs / 'other')",
      "target": "tools/run_capture.py:279 (write_record containment guard, second disjunct `folder.resolve().name != folder.name`)"
    }
  ],
  "deletion_answers": {
    "AC-01": "Yes. Putting DATE back to \\d{4}-\\d{2}-\\d{2} (tools/run_capture.py:22) fails tests/test_run_capture_wf168_ac01.py::test_date_matches_only_ascii_digits, because the Arabic-Indic date matches \\d and assertIsNone fails. The command-line test stays green under that mutant because datetime.fromisoformat (line 75) already rejects the stamp. The AC states this, so it is not a gap.",
    "AC-02": "Yes for the clause that matters. Deleting the guard at tools/run_capture.py:279-280 makes rows 1 and 2 write meta.json and run.md through the link (mkdir exist_ok goes through it). The link target is then not empty and assertEqual(tree) fails. Row 3 hits FileExistsError from mkdir and exits 1, so the exit-2 check fails. Dropping .resolve() on runs_dir fails the symlinked-runs-dir edge test. The one exception is the `.name` disjunct, reported above as a non-blocking gap.",
    "AC-03": "Yes for every part of HOME. Without re.IGNORECASE the /users, /HOME and C:\\Users rows (x2, x3, x4, x6) leak. Without the /root alternative x1 fails. Without the words-with-spaces branch, ' smith/x5' leaks and the owner scan fails. Without the (?!...) lookahead on /root, '/rootfs/x' is rewritten and the KEPT check fails. Without re.IGNORECASE on HOME_FOLDER (line 406), the lower-case <scratch>/users/bob project puts 'bob' in the folder name or meta.project, and test_no_name_byte_or_output_holds_the_owner fails. The redact() change is a docstring only (decision D1) and needs no test.",
    "AC-04": "Row a: narrowing `git status --porcelain -- <skill dir>` back to the whole repository (tools/run_capture.py:202) makes dirty true, and test_row_a fails. Rows b, c and d pin behaviour that existed before this ticket, with no new implementing line, as the AC states. Each one asserts its own outside observation: run.md text, stderr as typed plus an empty runs dir, and the bytes of both records.",
    "AC-05": "Yes. Leaving `run_capture.py` (or any tracked tools/*.py, including slow_tests.py from WF-169) out of the REPO_TREE tools/ line (tools/module_view.py:50-53) fails the per-file subTest in tests/test_module_view_wf168_ac05.py. The doc-line assertIn and the `--check` exit-0 assertion pin docs/architecture-implementation.md:10."
  },
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:160-170",
      "requirement": "tree() snapshot helper that reads symlinks as their link text and does not follow them (AC-02 outside observation)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_capture_support.py:106-113",
      "requirement": "capture(..., cwd=) so a relative transcript path can be typed (AC-04 row c)",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-168-AC-0{1..5}-*.diff (six files, AC-03 has two). The caller reports each as killed on 6be4104. I did not rerun them; the verdicts below come from reading the code.",
      "requirement": "named mutants, one per AC Proof line",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Each AC's tags are in their own test file (tests/test_run_capture_wf168_ac0{1..4}.py, tests/test_module_view_wf168_ac05.py), so the per-AC [ac] run traces stay separate.",
    "AGENTS.md and the full gate declare no coverage floor, so the change cannot lower one.",
    "All new tests sit under tests/, inside allowed_paths, and run as unittest subprocess black-box tests, the convention set by tests/run_capture_support.py."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T19:07:34+00:00 — security-reviewer <!-- agent-json:4de6c8a768 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "the record's location; run.md and meta.json contents (redacted transcript text, session id, repository_root) written to, and overwriting, files outside the runs dir",
      "dimension": "data-protection",
      "evidence": "The containment check at tools/run_capture.py:279 only looks at the record folder. It does not check the two files written inside it. Lines 282-283 write with Path.write_text, which follows symlinks. This case gets past the check. <runs>/<date>-<skill>-<project>/ is a real folder with no regular meta.json: record_folder (lines 231-233) picks it when meta.json is absent or a dangling symlink, already_captured (lines 217-222) passes over an unreadable meta.json, and folder.resolve().parent equals runs_dir.resolve(). Inside that folder, a run.md symlinked to any file outside overwrites that file with the record. A dangling meta.json symlink creates its target outside the runs dir. The stated invariant says a symlink in the runs dir must not redirect the write, and here it does at file level. AC-02 tests only the folder-level symlink (tests/test_run_capture_wf168_ac02.py:177-207).",
      "location": "tools/run_capture.py:282",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Refuse a folder that already holds an entry named meta.json or run.md that is not a regular file (check Path.is_symlink() / lstat before writing). Or open each file with os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW) and turn the resulting OSError into the ValueError refusal path. Add AC-02 rows for a run.md symlink to an outside file and a dangling meta.json symlink, each asserting exit 2 and an unchanged outside target.",
      "severity": "P2"
    },
    {
      "data_at_risk": "the record's location",
      "dimension": "data-protection",
      "evidence": "Check-then-use: the folder is resolved and compared at line 279, then created at line 281 and written at lines 282-283 by path. A symlink planted between the check and the mkdir/write still redirects the write. The tool is local and single-user, so this is hard to exploit. It is defence in depth only.",
      "location": "tools/run_capture.py:279",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "After mkdir, re-check folder.lstat() is a directory and not a symlink. Better, open the folder with os.open(..., O_DIRECTORY | O_NOFOLLOW) and create the files relative to that descriptor (dir_fd), with O_EXCL | O_NOFOLLOW.",
      "severity": "P3"
    },
    {
      "data_at_risk": "home-directory owner name in the record folder name and meta.json `project`",
      "dimension": "data-protection",
      "evidence": "HOME_FOLDER (line 30, used by public_name at line 150) matches only POSIX `/Users/<name>` and `/home/<name>`. HOME (line 28) now also covers `C:\\Users\\<name>`. On Windows, a resolved --project of `C:\\Users\\bob` makes public_name return `bob`. That name goes into the record folder name (line 277) and into meta.project (line 270). redact() does not catch it there, because a bare `bob` has no `/Users/` prefix. No AC row covers a Windows --project, and the tool's Windows support is not stated, so this is P3.",
      "location": "tools/run_capture.py:30",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Extend HOME_FOLDER to `(?:/(?:users|home)/[^/]+|[a-z]:\\\\users\\\\[^\\\\]+)$` with re.IGNORECASE, or state that the script is POSIX-only. Add a pin row either way.",
      "severity": "P3"
    },
    {
      "data_at_risk": "part of the home-directory owner name in run.md",
      "dimension": "data-protection",
      "evidence": "As the comment at lines 25-27 says, a home path with a space in the name and no separator after it ends at the first space. `my home is /Users/bob smith` therefore reads `my home is [PRIVATE] smith`, and the surname stays in run.md. This is the documented cost of keeping `see [PRIVATE] and [PRIVATE]/notes` (an AC-03 edge). It is noted here so the gap is on record. It is not a defect in the approved design.",
      "location": "tools/run_capture.py:28",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Accept and document this in the handoff as a known gap of pattern-based redaction. Or also redact the basename of the capturing user's own home folder, and the basenames of --project and its root, wherever they appear as words.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "CHANGES_REQUIRED"
}
```

### 2026-12-23T19:10:12+00:00 — security-reviewer <!-- agent-json:ccab50bc68 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "The P2 is fixed. Before anything is written, write_record refuses a meta.json or run.md symlink (lines 285-287). write_file then opens each file with O_NOFOLLOW (line 296), so a symlink is never followed. Two smaller problems remain. (a) If a symlink is planted after the check, os.open raises OSError (ELOOP). main catches only ValueError and TimeoutExpired (lines 318-323), so the user gets an uncaught traceback and exit 1, not the exit 2 refusal path. (b) If the second write fails, meta.json from line 289 is already on disk. already_captured would then treat the session as captured, with no run.md beside it. getattr(os, 'O_NOFOLLOW', 0) also silently drops the protection on platforms without that flag (Windows). Nothing leaks in any of these cases; they are about robustness.",
      "location": "tools/run_capture.py:296",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "In main, catch OSError from write_record and print it through the same 'run_capture: <transcript> ...' refusal message with exit 2. Optionally write run.md first and meta.json last, so a half-written record is never marked as captured.",
      "severity": "P3"
    },
    {
      "data_at_risk": "the record's location",
      "dimension": "data-protection",
      "evidence": "The check-then-use gap at folder level is accepted. The folder is resolved at line 282 and created and written by path at lines 288-290, so a folder swapped for a symlink in between still redirects the write. O_NOFOLLOW protects only the last path part, not the folder. This is accepted as a known gap for a local single-user tool and recorded in the handoff.",
      "location": "tools/run_capture.py:282",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Accepted. If it is ever revisited: open the folder with O_DIRECTORY|O_NOFOLLOW and create the files through dir_fd.",
      "severity": "P3"
    },
    {
      "data_at_risk": "part of the home-directory owner name in run.md",
      "dimension": "data-protection",
      "evidence": "The trailing-surname gap is accepted. A home path whose name holds a space and has no separator after it keeps the part after the first space: `/Users/bob smith` at the end of a message reads `[PRIVATE] smith`. This is the approved design trade-off and is recorded in the handoff.",
      "location": "tools/run_capture.py:28",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Accepted as documented.",
      "severity": "P3"
    }
  ],
  "notes": "Re-review at head e342a80. Previous P2 (a file-level symlink redirects the write): fixed and tested; the new AC-02 rows cover a run.md symlinked to an outside file, a dangling meta.json symlink and a sibling-folder symlink (pr.diff test lines 209-240). Previous P3 (Windows HOME_FOLDER): fixed at tools/run_capture.py:32, with a module pin at test_a_windows_home_folder_is_named_home. Scope: every changed file is inside allowed_paths. Scanner: none configured, so there was nothing to triage. The review-focus invariants R-01 to R-03 are not affected.",
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-23T19:10:36+00:00 — tdd-reviewer <!-- agent-json:a928b2d3e0 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: every test in tests/test_run_capture_wf168_ac02.py stays green if write_file goes back to Path.write_text, or if `| getattr(os, 'O_NOFOLLOW', 0)` is dropped from tools/run_capture.py:501. The is_symlink pre-check at tools/run_capture.py:488-490 refuses both new symlink rows before write_file runs, so nothing exercises O_NOFOLLOW. It only fires on a symlink planted after the check, which is the race its own docstring names. This is a security guard from the P2 finding, and a refactor could drop it silently. A test with the pre-check bypassed can see it: load the module from SCRIPT (as tests/test_run_capture_wf168_ac03.py:294-298 already does), call write_file on a symlink to an outside file and on a dangling symlink, and assert OSError is raised, the outside file keeps its bytes and the dangling target is not created. Removing O_NOFOLLOW must fail that test; save it as a named mutant. A related point: when it fires, write_file raises OSError, but main (tools/run_capture.py:302-309) catches only ValueError and TimeoutExpired, so the race ends in a traceback and exit 1, with meta.json possibly already written. Decide whether that is the intended refusal and record the decision.",
      "suggested_name": "test_write_file_does_not_follow_a_symlink_planted_after_the_check (tagged @ac(WF-168:AC-02), in tests/test_run_capture_wf168_ac02.py)",
      "target": "tools/run_capture.py:499-503 (write_file, the O_NOFOLLOW flag)"
    },
    {
      "blocking": false,
      "missing": "The approved AC text no longer matches its tests. Nothing in the ticket's AC-02 mentions the sibling-folder row, the run.md symlink row or the dangling meta.json row (tests/test_run_capture_wf168_ac02.py:209-239). Nothing in AC-03 mentions the C:\\Users\\<name> home folder or the public_name pin (tests/test_run_capture_wf168_ac03.py:301-308). The tags are valid, so these are not orphans, but G0 traces against Gherkin that does not state them. Record the added rows in the ACs, or as an amendment note in the handoff, so the next reader can tell which behaviour was approved.",
      "suggested_name": "n/a (spec amendment, no new test)",
      "target": "work/tickets/WF-168.md:39-53 (AC-02) and :55-72 (AC-03)"
    }
  ],
  "deletion_answers": {
    "AC-01": "Unchanged. Putting DATE back to \\d (tools/run_capture.py:22) fails test_date_matches_only_ascii_digits.",
    "AC-02 O_NOFOLLOW in write_file (tools/run_capture.py:501)": "No. Every test stays green without it, because the pre-check refuses each symlink first. This is the blocking gap above.",
    "AC-02 containment, `.name` disjunct (tools/run_capture.py:485)": "Yes, now covered. test_a_symlink_to_a_sibling_folder_in_the_runs_dir_is_refused (tests/test_run_capture_wf168_ac02.py:209-215) resolves to <runs>/other, whose parent is the runs dir, so only the `.name` clause refuses it. Without that clause the record lands in `other` and the test fails. My earlier gap is closed.",
    "AC-02 containment, parent disjunct (tools/run_capture.py:485)": "Yes. Without it, rows 1 and 2 write through the link, so the target is no longer empty and the tree changes. Row 3 raises FileExistsError from mkdir and exits 1 instead of 2.",
    "AC-02 is_symlink pre-check (tools/run_capture.py:488-490)": "Yes. Without it, O_NOFOLLOW makes write_file raise ELOOP, an OSError that main does not catch, so the run exits 1 instead of the asserted 2. In the run.md row meta.json is also written first, so the tree changes as well. Both rows fail.",
    "AC-03 HOME (tools/run_capture.py:462-463)": "Unchanged. Removing IGNORECASE, the /root branch, the Windows branch, the spaces branch or the /root lookahead each fails a FORMS, owner-scan or KEPT assertion.",
    "AC-03 HOME_FOLDER Windows branch (tools/run_capture.py:465)": "Yes. test_a_windows_home_folder_is_named_home (tests/test_run_capture_wf168_ac03.py:302-308) fails without the `[a-z]:\\\\users\\\\[^\\\\]+` alternative. Dropping IGNORECASE fails both the 'C:\\Users\\bob' subtest and the POSIX lower-case /users project scan.",
    "AC-04": "Unchanged. Row a fails when git status --porcelain loses the `--` and the skill dir (tools/run_capture.py:202). Rows b, c and d pin behaviour that existed before this ticket.",
    "AC-05": "Unchanged. Leaving any tracked tools/*.py out of the REPO_TREE tools/ line (tools/module_view.py:50-53) fails the per-file subTest."
  },
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:160-170",
      "requirement": "tree() snapshot that does not follow symlinks (outside observation for AC-02)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_run_capture_wf168_ac01.py:127-131 and tests/test_run_capture_wf168_ac03.py:294-298 each define one; the write_file pin can reuse it.",
      "requirement": "module loader from SCRIPT, for module-level pins (DATE, public_name, and write_file once added)",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-168-AC-02-write-file-follows-symlink.diff (suggested name), proven with `h mutant` on the new head",
      "requirement": "named mutant for the O_NOFOLLOW flag in write_file",
      "status": "MISSING"
    }
  ],
  "mode": "final",
  "notes": [
    "I did not rerun the tests or the mutants. The deletion answers come from reading tools/run_capture.py at e342a80 in the diff. The caller reports G0 and G0-scope exit 0 and all six mutants killed on e342a80.",
    "Each AC's tags are still in their own test file, so the per-AC [ac] run traces stay separate."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T19:12:29+00:00 — security-reviewer <!-- agent-json:83c5c9cdbc -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "the record's location",
      "dimension": "data-protection",
      "evidence": "Known gap, accepted and recorded in the handoff. The folder is resolved and checked at line 282, then created and written by path at lines 288-291. A folder swapped for a symlink in that window would still redirect the write. O_NOFOLLOW (line 297) protects only the last path component, not the folder. The exposure is low because this is a local single-user tool.",
      "location": "tools/run_capture.py:282",
      "owasp": "A01:2021-Broken Access Control",
      "remediation": "Accepted. If revisited: open the folder with O_DIRECTORY|O_NOFOLLOW and create the files through dir_fd.",
      "severity": "P3"
    },
    {
      "data_at_risk": "part of the home-directory owner name in run.md",
      "dimension": "data-protection",
      "evidence": "Known gap, accepted as the approved design trade-off and recorded in the handoff. A home path whose name holds a space, with no separator after it, keeps the part after the first space: `/Users/bob smith` at the end of a message reads `[PRIVATE] smith`.",
      "location": "tools/run_capture.py:28",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Accepted as documented.",
      "severity": "P3"
    }
  ],
  "notes": "Re-check at head 0e51214, from the code in tools/run_capture.py. The previous P3 robustness note is fixed, and nothing new was found. (1) Lines 322-324: main now catches OSError from write_record and exits 2 with only the exception type, so no home path from the error text reaches stderr. TimeoutExpired is not a subclass of OSError, so the separate handler at lines 325-327 still applies. (2) Lines 289-291: run.md is written before meta.json, so a failed write cannot leave a meta.json that marks the session captured. (3) The meta.json/run.md symlink refusal (lines 285-287) and the O_NOFOLLOW write_file (lines 295-299) are unchanged. The new write_file pin was not opened in this pass. One small point, not a finding: an OSError from a git call inside write_record, such as git not installed, now also exits 2 with the 'cannot write the record' message, which is accurate in outcome but slightly misleading in wording. Earlier review: every changed file was inside allowed_paths and R-01 to R-03 were not affected; scope was not re-checked against this diff. No scanner is configured.",
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-23T19:12:54+00:00 — tdd-reviewer <!-- agent-json:2ef7cdf8c7 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: no test in tests/test_run_capture_wf168_ac0{1..4}.py stays red if the `except OSError` branch in main is deleted or if the two write_file calls in write_record are swapped. Every symlink case the command line can reach is refused earlier, by the containment check or by the is_symlink pre-check, both of which raise ValueError. The new write_file pin calls the function directly and never goes through main. Three claims of this change are therefore unpinned: (a) a write that fails exits 2 through the refusal path instead of exit 1 with a traceback; (b) stderr gives only the error type and no path text, which is the redaction rationale in the comment and a negative claim; (c) a failed write leaves the run capturable, which is a survival claim. All three are reachable from the command line without a race or chmod. Before capturing, create `<runs>/<BASE>/` with a directory named `run.md` inside it. That is not a symlink, so the pre-check lets it through, and os.open(O_WRONLY) on it raises IsADirectoryError. Then assert: exit 2; stderr is exactly `run_capture: <t> cannot write the record: IsADirectoryError`, holding no scratch path; tree(self.runs) is unchanged, with no meta.json; and after removing the `run.md` directory, a second capture of the same transcript exits 0. Deleting `except OSError` fails the exit-2 assertion. Swapping the writes puts meta.json in place before the failure, so the tree changes and the retry exits 2 with `already captured`. Save the order swap as a named mutant.",
      "suggested_name": "test_a_write_that_fails_exits_2_names_only_the_error_type_and_leaves_the_run_capturable (tagged @ac(WF-168:AC-02), in tests/test_run_capture_wf168_ac02.py; mutant work/handoffs/harness/mutants/WF-168-AC-02-meta-written-first.diff)",
      "target": "tools/run_capture.py, main: `except OSError` refusal (pr.diff lines 533-535) and write_record ordering, run.md before meta.json (pr.diff lines 513-515)"
    },
    {
      "blocking": false,
      "missing": "Not a defect: the added rows (sibling folder, run.md and meta.json symlinks, the write_file pin, the Windows home folder pin, and once added the failed-write row above) are listed in the handoff under 'AC amendments found at G2' for the human to confirm at the merge question. Add the failed-write row to that list too.",
      "suggested_name": "n/a",
      "target": "work/tickets/WF-168.md AC-02 and AC-03, against the added rows"
    }
  ],
  "deletion_answers": {
    "AC-01": "Yes. Putting DATE back to \\d fails test_date_matches_only_ascii_digits.",
    "AC-02 O_NOFOLLOW (write_file)": "Yes. test_a_record_file_symlinked_after_the_check_is_not_followed fails: the outside file is overwritten and the dangling target is created. The earlier blocking gap is closed.",
    "AC-02 `except OSError` in main": "No, every test stays green. This is the blocking gap.",
    "AC-02 containment, `.name` disjunct": "Yes. The sibling-folder row fails.",
    "AC-02 containment, parent disjunct": "Yes. Rows 1-3 fail: the record is written through the link, or FileExistsError exits 1.",
    "AC-02 is_symlink pre-check": "Yes, and with one change from my last review: without the pre-check, main's new `except OSError` turns the ELOOP into exit 2, so the exit-code assertion no longer fails. Both refused_file rows still fail on the outside observation, though. In the run.md row, run.md is written first and fails, and meta.json is never reached, so the tree stays the same... but the exact stderr assertion `run_capture: {t} ` still passes. On a closer reading, then, the meta.json row is what fails: run.md is written as a real file before meta.json raises ELOOP, so tree(self.runs) changes. In the run.md row, without the pre-check, write_file(run.md) raises at once, nothing changes, the exit is 2 and stderr starts with `run_capture: {t} `, so that row may stay green. The run.md row depends on the pre-check alone only through the stderr wording. Please confirm by hand that removing the pre-check still fails both rows (the caller checked this before the OSError catch existed). If the run.md row stays green, assert the pre-check's message (`run.md in the runs dir is a symlink`) in refused_file.",
    "AC-02 write order (run.md before meta.json)": "No, every test stays green. This is the blocking gap.",
    "AC-03 HOME and HOME_FOLDER (including the Windows branch)": "Yes. Each branch and each IGNORECASE flag fails a FORMS, owner-scan, KEPT or public_name assertion.",
    "AC-04": "Row a fails when git status runs on the whole repository. Rows b, c and d pin behaviour that existed before this ticket.",
    "AC-05": "Yes. Leaving any tracked tools/*.py out of the REPO_TREE tools/ line fails the per-file subTest."
  },
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:160-170",
      "requirement": "tree() snapshot that does not follow symlinks",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_run_capture_wf168_ac02.py:245-247",
      "requirement": "module loaded from SCRIPT for the write_file pin",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-168-AC-02-write-file-follows-symlink.diff; the caller reports it killed",
      "requirement": "named mutant for the O_NOFOLLOW flag",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/mutants/WF-168-AC-02-meta-written-first.diff, killed by the suggested test",
      "requirement": "named mutant for the write order (meta.json written first)",
      "status": "MISSING"
    }
  ],
  "mode": "final",
  "notes": [
    "I did not run any test or mutant. Everything here comes from reading the diff at 0e51214. The main-loop exit paths come from tools/run_capture.py as shown in pr.diff lines 499-538.",
    "Each AC's tags are still in their own test file."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T19:15:14+00:00 — tdd-reviewer <!-- agent-json:715d6bc821 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "deletion_answers": {
    "AC-01": "Yes. Putting DATE back to \\d fails test_date_matches_only_ascii_digits. The command-line row cannot see that mutant because fromisoformat already rejects the stamp; the AC states this.",
    "AC-02 O_NOFOLLOW in write_file": "Yes. test_a_record_file_symlinked_after_the_check_is_not_followed fails: the outside file is overwritten and the dangling target is created.",
    "AC-02 `except OSError` in main": "Yes. Without it, the directory named run.md raises an uncaught IsADirectoryError, so the exit is 1 with a traceback. The returncode and exact-stderr assertions fail (pr.diff lines 238-239).",
    "AC-02 containment, `.name` disjunct": "Yes. test_a_symlink_to_a_sibling_folder_in_the_runs_dir_is_refused fails.",
    "AC-02 containment, parent disjunct": "Yes. Rows 1 to 3 fail: either the record is written through the link and the tree changes, or the dangling link raises FileExistsError.",
    "AC-02 failed-write stderr is redacted (negative claim)": "Yes. It is observed from outside as the exact full stderr string. Printing the error text instead of type(error).__name__ breaks the equality.",
    "AC-02 is_symlink pre-check": "Yes. refused_file now asserts the exact pre-check message `run_capture: <t> <BASE>/<name> in the runs dir is a symlink` (tests/test_run_capture_wf168_ac02.py, pr.diff line 226). Without the check, the run.md row would be refused through the OSError path with other text, and the meta.json row would also change the tree. Both rows fail. This closes the worry I raised last round.",
    "AC-02 write order (run.md before meta.json)": "Yes. With the writes swapped, meta.json is written before run.md fails, so tree(self.runs) changes (line 240). The retry is then refused as already captured, so the exit-0 assertion fails too (line 242).",
    "AC-03 HOME and HOME_FOLDER": "Yes. Each branch (/root, Windows, names with spaces, the /root lookahead, the HOME_FOLDER Windows branch) and each IGNORECASE flag fails a FORMS, owner-scan, KEPT or public_name assertion.",
    "AC-04": "Row a fails when git status runs on the whole repository. Rows b, c and d pin behaviour that existed before this ticket, as the AC states.",
    "AC-05": "Yes. Leaving any tracked tools/*.py out of the REPO_TREE tools/ line fails the per-file subTest."
  },
  "infrastructure": [
    {
      "notes": "tests/run_capture_support.py:160-170",
      "requirement": "tree() snapshot that does not follow symlinks (outside observation for AC-02)",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_run_capture_wf168_ac01.py, tests/test_run_capture_wf168_ac02.py, tests/test_run_capture_wf168_ac03.py",
      "requirement": "module loaded from SCRIPT for the module-level pins (DATE, public_name, write_file)",
      "status": "EXISTS"
    },
    {
      "notes": "Nine diffs under work/handoffs/harness/mutants/WF-168-AC-0N-*.diff, including WF-168-AC-02-write-file-follows-symlink.diff, WF-168-AC-02-meta-written-first.diff and WF-168-AC-02-no-oserror-refusal.diff. The caller reports all nine killed on e617d6b; I did not rerun them.",
      "requirement": "named mutants, one per guarded line",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "My verdict comes from reading the diff at e617d6b; I did not run any test or mutant. The caller reports G0 and G0-scope exit 0 and all nine mutants killed.",
    "The approved Gherkin for AC-02 and AC-03 does not state the rows added at G2 (sibling folder, symlinked run.md and meta.json, the write_file pin, the failed-write refusal, the Windows home folder pin). The caller says they are listed in the handoff under 'AC amendments found at G2' for the human to confirm at the merge question. That is the right channel. It is not a blocking gap.",
    "Each AC's tags are in their own test file, so the per-AC GREEN traces stay separate. No coverage floor is declared, and every new test sits under tests/ inside allowed_paths."
  ],
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## Post-mortem
### What went wrong
- `h ticket sync WF-168` at normalize posted the spec as a comment on PR #168 (WF-170's merged PR): the tracker
  maps a local id onto a GitHub number (WF-171). Caught by reading the command's output; left for the human.
- The first `h mutant` calls ran before the test commit and got `baseline_red`: it runs on HEAD.
- The security review (G2 round 1) found a file-level symlink redirect the approved AC-02 rows never named: the
  ticket specified folder containment only. Three G2 rounds followed, each adding rows beyond the approved Gherkin.
- Main moved twice under the run (WF-169 and its chore PR): two rebases, mutants re-saved, gates re-run.
### Finding files
- none: the ticket pointed at WF-163's handoff FU ids, which named the lines.
### Missing automated checks
- `h ticket sync` should refuse a local-tracker id that resolves to a GitHub PR (WF-171).
- `h mutant` could say "test not committed at HEAD" instead of a plain `baseline_red`.
### Standards
- A containment AC should name every path component that is written (folder and each file), not only the folder.
- Each new guard needs its own outside-observed row; the tdd-reviewer asked for this twice at G2.
### Expensive calls
- G0b on this machine takes over ten minutes; the full gate as long. Chaining both in one foreground call hit the
  600 s limit.
### Instructions that changed nothing
- none
### Missing information
- none
### Memory queue
- ticket-id-vs-pr-number.md: add the WF-168 case (comment 8001623801 on PR #168) as a second observed instance.
- macos-test-suite-quirks.md: run G0b alone in the background; it does not fit the 600 s foreground limit.
