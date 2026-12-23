# WF-165: Tools: save exact-text feedback, with checked images, into a run record

## Consumer Summary
- **Command:** `python3 tools/run_feedback.py --tag <liked|fault|request|test-idea|note> --run <name> --runs-dir <dir>
  [--json] [--img <file>]... -- <text>`. Everything after the first `--` is the text, exactly one argument (a text of
  `--` or one starting with `-` survives). `--run` is one folder name under `--runs-dir`, never a path.
- **Receipt** (`--json`, one line on stdout): `{"item_id": "FB-NN", "tag": ..., "run_folder": <abs path>, "images":
  [<abs path>, ...]}`. Without `--json`: `saved FB-NN (tag)[ with N image(s)] to <path>/feedback.md`.
- **Exit codes:** 0 saved; 2 refused (argv, tag, empty text, no run folder, no `meta.json`, missing or unsupported
  image, image failing its structure check, a copy that failed). On exit 2 stdout is empty and nothing is written.
- **Item format** in `<run>/feedback.md` (append only, never rewritten): `## FB-NN · <tag> · <UTC date>`, one
  `![FB-NN-k](images/FB-NN-k.<ext>)` line per image, a blank line, then the text byte for byte inside a backtick fence
  longer than any backtick run in it (min 3, as `tools/run_capture.py::fenced`). Items are separated by a blank line.
- **Numbering:** next id = highest `FB-NN` header outside a fence + 1 (`run_feedback.py::next_id`); a header-shaped line
  inside a text never counts.
- **Images:** `.png .jpg .jpeg .webp` (case-insensitive), checked structurally with the stdlib (PNG chunks + CRC + IDAT
  inflate; JPEG segments, SOF before SOS, EOI; WebP RIFF size and first chunk). Pixels are not decoded. Copied to
  `images/FB-NN-k.<ext lower>`, sources untouched.
- **Concurrency:** savers of one run take turns under `fcntl.flock(LOCK_EX)` on the run folder's fd, no timeout, from
  reading the id to the end of the append. POSIX only (no Windows).
- **Recovery:** a failed copy rolls back that save's copies (and `images/` if it created it). The next save removes
  regular files `FB-NN-k.<ext>` of the id it is about to use (orphans of a crashed save); folders and other names stay.
- **Gotchas:** the text is re-encoded with `surrogateescape`, so non-UTF-8 argv bytes round-trip; the date is UTC, so it
  can differ from the local date. Follow-up filed: WF-171 (`h ticket sync` target check).

## Context
A stdlib-only saver, `tools/run_feedback.py`, that the Home Repo's `/run-feedback` command calls with an exact run
folder: it appends one tagged item, the author's text byte for byte, to `<runs-dir>/<run>/feedback.md` and copies
structurally checked PNG, JPEG and WebP images into `<run>/images/` (FR-EXP-02, NFR-EXP-01, NFR-EXP-02).

## Acceptance criteria (approved, pause 08ff2381e1ee)

Command: `python3 tools/run_feedback.py --tag <tag> --run <name> --runs-dir <dir> [--json] [--img <file>]… -- <text>`.
Everything after the first `--` is the text: exactly one argument (argparse never sees it, so a text of `--` or one
starting with `-` survives). Tags: `liked`, `fault`, `request`, `test-idea`, `note`. Every refusal exits 2.

Item format (appended, never rewritten):
`````
## FB-01 · note · 2026-12-23
![FB-01-1](images/FB-01-1.png)        ← one line per image, in order; none without images

````
<text, byte for byte>
````
`````
The date is the UTC date of the save. The fence is a run of backticks longer than the longest run in the text
(at least 3), as `tools/run_capture.py::fenced` does, so a text line such as `## FB-09 · note` is never read as an
item. The text is everything between the opening fence line and the newline before the closing fence. The next id
is one more than the highest `FB-NN` header found outside a fence, written `FB-{n:02d}`.

### AC-01: A text item keeps the author's words exactly and the receipt says where it went
Given a run record (a folder with `meta.json`) with no `feedback.md`, and the text `-- keep   this\n\n  as written  `
(a leading dash, runs of spaces, a blank line, trailing spaces)
When the script runs with `--tag note --run <name> --runs-dir <dir> --json -- <text>`
Then it exits 0, `feedback.md` is exactly one item: the header `## FB-01 · note · <UTC date of the save>`, then the
text inside a fence, byte for byte; stdout is one JSON object `{"item_id": "FB-01", "tag": "note", "run_folder":
<absolute path of the run>, "images": []}` and nothing else; stderr is empty
Seam: `tools/run_feedback.py` command line
Proof: pin+mutant — the byte test passes, and fails when the text is stripped (`text.strip()` before encoding)

### AC-02: Numbering continues and earlier items stay as written
Given a record whose `feedback.md` holds `FB-01` and `FB-02`, where `FB-02`'s text contains a CRLF line, trailing
spaces and a line `## FB-09 · note · 2026-01-01` inside its fence
When the script adds a third item
Then it is `FB-03` (the fenced `FB-09` is not counted), and the file's bytes up to the new item are identical to the
bytes before
Seam: `tools/run_feedback.py` command line
Proof: pin+mutant — the identity test passes, and fails when the append becomes a text-mode rewrite
(`path.write_text(path.read_text() + item)`, which turns CRLF into LF)

### AC-03: Images are copied in order, named by item, and the originals stay
Given a valid PNG named `a.PNG`, a valid JPEG named `b.JPG` and a valid WebP named `c.webp`, supplied in that order
with `--img`
When the script runs with `--json`
Then the record holds `images/FB-01-1.png`, `images/FB-01-2.jpg` and `images/FB-01-3.webp` with the source bytes
(the extension in lower case), the item cites the three in that order, `images` in the receipt lists their absolute
paths in that order, and the three sources still exist with their bytes unchanged
Seam: `tools/run_feedback.py` command line
Proof: pin+mutant — the bytes, names and order test passes, and fails when the copy becomes a move (`os.replace`)

### AC-04: Anything that cannot be saved writes nothing and prints no success
Given a record holding one item and no `images/`, and the rows:
| row | input | stderr names |
| bad tag | `--tag great` | `great` |
| empty text | `-- ''` | `text` |
| blank text | `-- ' \n\t '` | `text` |
| missing image | `--img nope.png` (absent) | `nope.png` |
| unsupported extension | `--img x.gif` (a real GIF) | `x.gif` |
| bad CRC | a PNG with one byte of its `tEXt` chunk's data flipped (length, type and CRC fields intact) | the file name |
| truncated PNG | a valid PNG cut in half | the file name |
| JPEG without EOI | a valid JPEG minus its last two bytes | the file name |
| WebP wrong size | a valid WebP whose RIFF size is off by 2 | the file name |
| text as PNG | a text file named `x.png` | `x.png` |
| absent run | `--run nope` | `nope` |
| not a record | a run folder with no `meta.json` (that folder gains no `feedback.md` or `images/` either) | the folder name |
| run is a path | `--run ../<basename of runs-dir>/<name>`, which resolves to the record itself | the `--run` value |
| corrupt then valid | `--img bad.png --img good.png` (first corrupt) | `bad.png` |
| no `--` | the text given without `--` | `--` |
| two texts | two arguments after `--` | `--` |
| no `--run` | `--run` omitted | `--run` |
When the script runs on each, with `--json`
Then it exits 2, stderr names the problem (the column), stdout is empty, `feedback.md` is byte-identical to before
and `images/` is still absent
Seam: `tools/run_feedback.py` command line
Proof: pin+mutant — the seventeen-row test passes, and fails when the chunk CRC check is removed (the bad-CRC row
flips a `tEXt` byte, which no other check sees)

### AC-05: Parallel savers get distinct, consecutive ids, under the run folder's lock
Given a record with no feedback, and the test holding an exclusive `flock` on the run folder
When eight copies of the script start, each with its own text, and the test holds the lock for a window W (polling
`feedback.md` every 50 ms), W = max(3 s, 10 × the time of one unlocked save measured in the same test), then releases it
Then `feedback.md` never appears while the test holds the lock, and afterwards every copy exits 0, the items are
`FB-01` to `FB-08` once each, every text is present whole, and every receipt's `item_id` is the id its text got
Seam: `tools/run_feedback.py` command line, eight processes; the lock is `fcntl.flock(LOCK_EX)` on the run folder,
waited for with no timeout, and held from reading the next id to the end of the append (orphan removal and copies
included)
Proof: pin+mutant — the eight-process test passes, and fails when the `flock` call is removed (the items appear while
the test holds the lock)

### AC-06: A failed copy leaves nothing, and a crash leaves a state the next save repairs
Given (a) a record where `images/FB-01-2.png` already exists as a folder, so the second copy of a two-image save
fails; and (b) a record with an empty `feedback.md` and `images/` holding orphans `FB-01-1.png` and `FB-01-3.png`
(a crash after the copies) and an unrelated `keep.txt`. Orphan removal deletes only regular files named
`FB-NN-k.<png|jpg|jpeg|webp>` for the id being saved; it leaves directories and other names alone
When the script runs on (a) with two valid PNGs, and on (b) with one valid PNG
Then (a) exits 2, stderr names `FB-01-2.png` as the copy that failed, stdout is empty, `feedback.md` is unchanged, `images/FB-01-1.png` does not exist and the folder `FB-01-2.png` is
still there; and (b) exits 0 with `FB-01`, `images/FB-01-1.png` holding the new bytes, `FB-01-3.png` gone and
`keep.txt` unchanged
Seam: `tools/run_feedback.py` command line
Proof: pin+mutant — the failure and recovery test passes, and fails when the orphan removal is skipped (copies are
exclusive-create, so a kept orphan makes the copy refuse)

### tdd-reviewer (plan) findings folded in
NEEDS_REVISION, all fixed in the wording above: AC-04 bad-CRC flips a *data* byte; run-is-a-path resolves to the real
record; not-a-record checks that folder too; three argv rows added (17 rows). AC-05 polls for a measured window W
instead of a fixed 1 s, and the seam states no lock timeout and the lock's extent. AC-06 states the orphan rule
(regular files only), and (a) must name `FB-01-2.png` on stderr with empty stdout, so it passes only through
copy-then-rollback. AC-01 test takes the UTC date before and after; tests use bytes I/O. AC-03 fixtures look real
(PNG with several IDATs and a `tEXt`; JPEG with APP0/DQT/SOF0/DHT, made by macOS `sips`, embedded as hex).

## Impact Analysis
- Touches: new `tools/run_feedback.py` (stdlib: argparse, fcntl, zlib, struct, json, datetime); new
  `tests/run_feedback_support.py` and `tests/test_run_feedback_ac01..06.py`. Nothing imports the module; the tests
  drive it as a subprocess, like WF-163.
- Riskiest: the byte-exact round trip of argv text (encoded back with `surrogateescape`); the lock (POSIX `flock` on
  a directory fd: macOS and Linux, not Windows); the image structure checks being strict enough to refuse the AC-04
  rows without refusing real files.
- Blast radius: none outside the new files (no shared module, no config, no template change).
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | WF-163 record layout (`<runs-dir>/<run>/meta.json`) | Internal code | ticket `dependencies` | yes, on `origin/main` (merge 619fc4e) | proceed |
  | Image decoding library | External package | ticket decision 1 | not used: stdlib structure checks | proceed + note (pixel decode is out of scope) |
  | `fcntl` (POSIX) | stdlib | plan | yes | proceed + note (no Windows) |

## Scope sweep
- `allowed_paths`: `tools/run_feedback.py` (the script), `tests/test_run_feedback_ac*.py` (one test file per AC),
  `tests/run_feedback_support.py` (shared fixtures: record folder, image builders, subprocess runner).
- Grep `run_feedback|run-feedback|feedback\.md` over `*.py *.md *.toml`: hits only in `work/tickets/WF-165.md`,
  `WF-166.md`, `WF-167.md` (later consumers, prose only). No test pins a `tools/` listing; `tools/module_view.py`
  describes `tools/` as one top-level entry and does not list its files.
- `.harness/checklists/scope-sweep.md`: no items (template comment only).

## Plan (by AC)
Shape of `tools/run_feedback.py`: `main(argv)` splits argv at the first `--` (options before, exactly one text after),
parses options with argparse (exit 2 on error), then `validate()` (tag, text, run name is one segment, folder and
`meta.json`, every image: exists, extension, structure) before anything is written; then `save()` under
`flock(LOCK_EX)` on an `os.open(run, O_RDONLY)` fd: `next_id()`, `remove_orphans()`, exclusive copies
(`open(dest, "xb")`), roll back the copies (and `images/` if created) on any failure, append the item (`"ab"`, fsync),
release. `Refused(Exception)` carries the stderr line; `main` maps it to exit 2 with nothing on stdout.

- AC-01: `split_argv`, `item_bytes(id, tag, date, images, text)` with `fenced()`, text encoded with
  `surrogateescape`; receipt via `json.dumps`. Test `tests/test_run_feedback_ac01.py`: bytes I/O, date taken before
  and after. Mutant `AC-01-strip`: in `item_bytes`, `text.encode(...)` → `text.strip().encode(...)`.
- AC-02: `next_id()` scans lines tracking fence state; append in binary. Test `tests/test_run_feedback_ac02.py`.
  Mutant `AC-02-rewrite`: the binary append → `path.write_text(path.read_text() + item.decode())`.
- AC-03: `EXTS = {.png, .jpg, .jpeg, .webp}`, dest `FB-NN-k<ext.lower()>`, image lines in the item. Test
  `tests/test_run_feedback_ac03.py`. Mutant `AC-03-move`: the copy → `os.replace(src, dest)`.
- AC-04: `check_png` (signature, IHDR first with 13 bytes and non-zero size, chunk walk within the file, CRC of every
  chunk, IDAT stream inflates to `eof`, IEND last and empty with nothing after), `check_jpeg` (SOI, segments with
  length ≥ 2 within the file, a SOFn with non-zero size before SOS, file ends with EOI), `check_webp` (RIFF, size + 8
  == file size, `WEBP`, first chunk VP8/VP8L/VP8X fitting the file). Test `tests/test_run_feedback_ac04.py`, 17
  subTests. Mutant `AC-04-nocrc`: the CRC comparison in `check_png` removed.
- AC-05: the `flock` in `save()`. Test `tests/test_run_feedback_ac05.py` (measured window W). Mutant `AC-05-nolock`:
  the `fcntl.flock(fd, fcntl.LOCK_EX)` line removed.
- AC-06: `remove_orphans(images, id)` (regular files matching `^FB-NN-\d+\.(png|jpg|jpeg|webp)$`), rollback naming the
  failed destination. Test `tests/test_run_feedback_ac06.py`. Mutant `AC-06-keep-orphans`: the `remove_orphans()` call
  removed.
- [ ] Support `tests/run_feedback_support.py`: record fixture, bytes-I/O runner, builders: PNG (two IDATs + `tEXt`),
  JPEG (the `sips` 2x2 file as hex), WebP (1x1 VP8L), GIF, and the corrupt variants.

## Progress
- [x] `/ticket-load` → branch `feat/WF-165-run-feedback` from `origin/main` d67abc9; manifest all `proceed`.
- [x] `/ticket-normalize` → ACs approved (pause 08ff2381e1ee, resolved `A`); ticket synced; guard armed with 6 ACs, all pin+mutant.
- [x] RED: `h trace WF-165 --expect red` exit 0, every failure an assertion (script absent); tdd-reviewer RED READY.
- [x] GREEN: AC-01 1047729, AC-02 8f309c7, AC-03 3aafd40, AC-04 1981203, AC-05 1c716bd, AC-06 0fb25d5 (one attempt each).
- [x] G0 `h trace` exit 0 · G0-scope exit 0 (8 files, no violations) · G0b GREEN (tests 749 OK, 34 skipped; selftest 471 OK).
- [x] G1: `[runtime]` not configured, so no probe (N/A for probes); runtime-evaluator PASS on the pin+mutant routes, all six
  planned mutants killed (`work/handoffs/harness/mutants/WF-165-AC-0N-*.diff`); `evaluator_verdict` signal 54a0058c3a20.
- [x] G2: tdd-reviewer final NEEDS_REVISION (blocking: AC-06(a) did not tell a failed copy from a failed orphan unlink)
  → fixed in 244bb6c (+ fence case 6b4e440), extra mutants `WF-165-AC-06-dir-orphan.diff` and `WF-165-AC-02-fixed-fence.diff`
  killed; re-review READY; `verdict require --phase g2` exit 0. `h gate full` G2: GREEN. No architecture or security
  review: one standalone `tools/` script, no layer, schema, ADR, auth, crypto or personal data.
- [x] Close: follow-ups routed (FU-1 drop, FU-2 → WF-171); `h scopecheck` exit 0; merge base = `origin/main` tip; `h audit`
  ok; pushed; PR #166 opened; status `in_review`.
- [x] Merged: PR #166 → e5850c7; finalize → `done`.
- [x] PR review: six lenses on 6b4e440 (review 6479920607), 4 findings, all reproduced, then fixed with a test that failed
  first: F-01 runner timeout 2ef8084; F-02 earlier items' images kept b18b6fd (mutant `WF-165-AC-06-any-id.diff`
  killed); F-03 failed append truncates feedback.md ff5cdb4; F-04 bounded PNG inflation 9f1e760 (peak 584 MB → 1 MiB).
  Mutants AC-02-rewrite, AC-03-move, AC-05-nolock, AC-06-keep-orphans saved again for the new context; all nine killed at
  9f1e760. Dispositions comment 7994068996; `h review final` head 9f1e760 (reviewed 6b4e440).
- Non-blocking gaps left as recorded (tdd-reviewer final): PNG/JPEG/WebP checks beyond the AC-04 rows, the blank-line
  separator, the no-final-newline branch, `images/` rmdir on rollback, the plain (non-JSON) output.

## Current state
- Status `done`: PR #166 merged as e5850c7 (merge pause ca5f7be10489 resolved `merged`); `h review finalize` released the
  guard. Memory queue applied (`ticket-id-vs-pr-number.md` updated).
- PR https://github.com/gabrielmiki/workflow/pull/166 (opened at head 6b4e440, base
  `origin/main` d67abc9, merge base is its tip). `h scopecheck` exit 0; `h audit` ok with no findings or exceptions.
- Follow-ups routed (pause d2042050c162, A): FU-1 dropped; FU-2 filed as `work/tickets/WF-171.md` (ships in the chore PR;
  `traces_to` is empty on purpose, so `h ticket validate` flags it until a requirement is named).
- Blockers: none.
- Decisions: stdlib structure checks for images (ticket decision 1); orphan cleanup for its own id only, regular files
  only (decision 2); lock is `flock` on the run folder's fd; copies exclusive-create; argv split by hand at the first
  `--`; UTC date like WF-163.

## Do-NOT-redo
- none

## Next steps
1. The chore PR `chore(WF-165): harness signals` (ticket, WF-171, this handoff, mutants, signals) is the last step; then
   nothing is left for WF-165. WF-171 needs a `traces_to` requirement before `/ticket-load`.

## Resume with
- `/ticket-run WF-165`

## Environment & constraints
- Test: `cd tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_run_feedback_ac01` · stdlib only.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | tdd-reviewer final (non-blocking gaps), `## Progress` | drop: non-blocking per tdd-reviewer final; each one is listed in the PR body as untested | — |
| FU-2 | Post-mortem "What went wrong" (ticket sync to PR #165) | new_ticket (id from the lead): `h ticket sync` must refuse a number that is not an issue for this ticket | WF-171 |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2026-12-23T10:24:59+00:00 — tdd-reviewer <!-- agent-json:cfcba251a0 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The header date is 'the UTC date of the save'. A test that computes the date once can fail if the run crosses UTC midnight (rare, but not deterministic)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Have the test take the UTC date before and after the subprocess runs and accept either one in the header. Read feedback.md as bytes and run the subprocess with bytes I/O, not text=True as in run_capture_support.py, so the byte comparison is real. The mutant (text.strip()) removes the two trailing spaces and so changes the bytes: the kill is deterministic.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "The test should write the starting feedback.md as raw bytes, with the CRLF line, the trailing spaces and the fenced '## FB-09 · note · 2026-01-01' line, then compare a byte prefix. The mutant path.write_text(path.read_text() + item) turns CRLF into LF when it reads back in universal-newline mode, so the prefix changes on every run: the kill is deterministic.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The valid JPEG and WebP inputs have to be built with the stdlib by the test support. If the only valid inputs are the test's own minimal builders, the checker may accept those and refuse real camera or screenshot files. This is not an AC defect, but it is a risk."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Keep the AC. In the support builders, give the PNG more than one IDAT chunk plus an ancillary chunk, and give the JPEG an APP0/JFIF segment and a DQT before SOF, so the 'valid' fixtures look like real files. The mutant (os.replace) removes the sources, so the 'sources unchanged' assertion fails deterministically.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Bad-CRC row: 'one byte of a tEXt chunk flipped' must say the byte is in the chunk's DATA. A flip in the length or type field is caught by the chunk walk too, so the mutant that removes the CRC check would survive.",
        "Run-is-a-path row: unless '--run ../<x>' resolves to a real, valid record, the row is refused for the absent-run reason. Its stderr then names the same --run value, so the row cannot tell 'refused as a path' from 'not found'.",
        "Not-a-record row: the Then-step checks only the main record. It should also say the folder with no meta.json gains no feedback.md and no images/.",
        "Missing rows (argv contract stated in the draft but not tested): no '--' at all; two arguments after '--'; '--run' or '--runs-dir' omitted (the ticket says both are required)."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Bad CRC: 'a PNG with one byte of its tEXt chunk's data flipped (length, type and CRC fields intact)'. Run is a path: '--run ../<basename of runs-dir>/<name>', which resolves to the record itself, so only the path check can refuse it. Not a record: add 'and that folder gains no feedback.md or images/'. Add rows 'no --', 'two text arguments' and 'no --run' (exit 2, stdout empty). With the data-byte wording, removing the CRC check turns only the bad-CRC row green, and the subTest fails deterministically.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "The kill depends on timing. Under the mutant (no flock), feedback.md must appear within the 1-second hold. Eight Python processes starting together on a loaded machine (fleet slots running gates in parallel) can take longer than that, so the mutant can survive. That is a false 'survived' in G1, not a red pin.",
        "The passing case assumes the script blocks on LOCK_EX with no timeout (or a timeout longer than the hold). The AC does not say so. A script with a short lock timeout or LOCK_NB-and-retry-then-give-up would make the 'every copy exits 0' check flaky.",
        "The lock must cover reading the next id, the orphan removal, the copies and the append, not only reading the id. Otherwise a second saver can remove or overwrite the first saver's images."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "1) In the Seam line, add 'the script waits for the lock with no timeout' and 'the lock is held from reading the next id to the end of the append, orphan removal and copies included'. 2) Replace the fixed 1-second sleep with polling: while it holds the lock, the test checks feedback.md every 50 ms for a window W, where W = max(3 s, 10 x the time of one unlocked save measured in the same test), and fails as soon as the file appears. The passing case stays deterministic, and the mutant is killed whenever any process writes within W.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [
        "Scenario (a) can pass without any rollback code. The obstacle images/FB-01-2.png matches the orphan pattern FB-01-k.* that decision 2 says the save removes for its own id before it copies. If orphan removal calls unlink on it, unlink fails (it is a directory), and if the script maps that failure to exit 2, then (a) exits 2 before any copy. FB-01-1.png never exists and the folder survives, so every Then-step of (a) holds while the rollback of a partial copy is never exercised.",
        "Scenario (a) does not assert an empty stdout, unlike AC-04."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "State the orphan rule exactly: 'orphan removal deletes only regular files named FB-NN-k.<png|jpg|webp> for the id being saved; it leaves directories and other names alone'. Add to (a)'s Then-step: 'stderr names FB-01-2.png as the copy that failed, and stdout is empty'. Then (a) can only pass through the copy-then-rollback path. Scenario (b) and its mutant (orphan removal skipped, so the exclusive-create copy of FB-01-1.png refuses and the run exits 2) are deterministic as written.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "Scenario (a) as written cannot tell a rollback from a refusal before the first copy (see AC-06). There is no test that proves image 1 was copied and then removed.",
      "suggested_name": "test_failed_second_copy_removes_first_copy_and_keeps_obstacle",
      "target": "tools/run_feedback.py::rollback of a partial copy"
    },
    {
      "blocking": false,
      "missing": "No row for a missing '--', two text arguments, or an omitted --run/--runs-dir.",
      "suggested_name": "test_refuses_malformed_argv_without_writing",
      "target": "tools/run_feedback.py command line (argv contract)"
    },
    {
      "blocking": false,
      "missing": "The run-is-a-path row must target a path that resolves to the real record, or it duplicates the absent-run row.",
      "suggested_name": "test_run_given_as_path_to_real_record_is_refused",
      "target": "tools/run_feedback.py::--run path check"
    }
  ],
  "infrastructure": [
    {
      "notes": "Not written yet. It is planned inside allowed_paths (tests/run_feedback_support.py) and modelled on /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-165/tests/run_capture_support.py. Use bytes rather than text=True so the byte-exact checks hold.",
      "requirement": "tests/run_feedback_support.py: a record fixture (runs-dir/<name>/meta.json) and a subprocess runner with bytes I/O that passes text after '--'",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned for tests/run_feedback_support.py. The PNG builder must include a tEXt chunk, or the AC-04 mutant has nothing to flip.",
      "requirement": "Stdlib image builders: a valid PNG (zlib, with a tEXt chunk and several IDATs), JPEG (SOI/APP0/DQT/SOF0/SOS/EOI), WebP (RIFF + VP8L), a real GIF, and the corrupt variants (tEXt data-byte flip, half-length PNG, JPEG minus EOI, RIFF size +2)",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Six diffs are named in the Proof lines (strip, write_text rewrite, os.replace, CRC check removed, flock removed, orphan removal skipped). They are written after GREEN, for h mutant.",
      "requirement": "A mutant diff per AC under the handoff's mutants/ folder",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no item ids, so nothing is missing. The handoff records the grep results.",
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

### 2026-12-23T10:33:42+00:00 — tdd-reviewer <!-- agent-json:7ecee8d300 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Stricter than the AC (not a RED helper defect). `done.stdout.strip().count(b\"\\n\") == 0` rejects a pretty-printed receipt (json.dumps(indent=...)), which AC-01's 'one JSON object and nothing else' allows. json.loads at :19 already fails on any extra content. The plan says 'receipt via json.dumps' (one line by default), so the risk is low, but GREEN must print the receipt on one line.",
      "suggested_name": "test_text_is_saved_byte_for_byte_and_the_receipt_is_the_only_output (keep it; add a comment, or drop line 21)",
      "target": "tests/test_run_feedback_ac01.py:21"
    },
    {
      "blocking": false,
      "missing": "Weak stderr checks that come from the AC's own column, so they are not defects. The 'no --', 'two texts' and 'no --run' rows look for the substrings '--' and '--run', and an argparse usage line always contains both. The 'empty text' and 'blank text' rows look for 'text', which a custom usage line would also contain. So a refusal for the wrong reason that exits 2 passes the name check. Exit 2 with nothing written still holds, and the AC-04 mutant (CRC check removed) is still killed by the bad-CRC row at :36. Optional: also assert that the stderr does not start with 'usage:' for the text rows.",
      "suggested_name": "test_each_row_exits_2_names_the_problem_and_writes_nothing",
      "target": "tests/test_run_feedback_ac04.py:45-47,32-33"
    },
    {
      "blocking": false,
      "missing": "The 17 subTests share one record. If one row wrongly writes feedback.md or images/, every later row also fails its 'nothing written' assertions. The result is still correct (no false pass), but one fault shows up as many failures during GREEN. Optional: restore feedback.md and remove images/ after each row, or compare against a snapshot taken per row.",
      "suggested_name": "test_each_row_exits_2_names_the_problem_and_writes_nothing",
      "target": "tests/test_run_feedback_ac04.py:60-68"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_feedback_support.py:138-184. tmp is resolve()d at :143, so run_folder and images paths match on macOS (/private/var).",
      "requirement": "Scratch run record (folder with meta.json), source folder outside runs dir, bytes-I/O subprocess runner",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py:61-76. The flip lands on the third data byte ('m' of 'Comment'), so only the CRC check sees it. Length, type and CRC fields are untouched, so the AC-04-nocrc mutant is killed at test_run_feedback_ac04.py:36.",
      "requirement": "Valid PNG with two IDATs plus tEXt; bad-CRC variant flipping a tEXt data byte",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py:29-45. Walked by hand: SOI, APP0(16), APP1(76), APP13(56), SOF0(17, 2x2), DHT x4, DQT x2, DRI(4), SOS(12), scan data, then FFD9 at the end. Every marker lines up with its declared length. jpeg_without_eoi (:84) drops the FFD9.",
      "requirement": "Valid JPEG that passes the planned check_jpeg",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py:48,88-91. 34 bytes, RIFF size 26 = file-8, VP8L chunk of 13 bytes plus a pad byte, signature 0x2f. The variant adds 2 to the RIFF size.",
      "requirement": "Valid WebP; wrong-size variant",
      "status": "EXISTS"
    },
    {
      "notes": "tests/run_feedback_support.py:94-131. item() matches the ticket's item format and the fenced() rule in tools/run_capture.py:114-118. items() treats a header inside a fence as text and stops at a closing fence of exactly the opening's length. The AC-02 fixture's fenced FB-09 is consumed as body.",
      "requirement": "Expected-item builder and fence-aware item parser",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_run_feedback_ac04.py:54-57 saves the same three formats to a control record and requires exit 0. In RED it fails on that assertion, not by import error.",
      "requirement": "Positive control so AC-04's exit-2 rows cannot pass while the script is absent or broken",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes_for_caller": "Read in full: /Users/mikigabriel/Downloads/03_GitHub/01_Personal/workflow/.harness/run/fleet/slots/WF-165/tests/run_feedback_support.py and tests/test_run_feedback_ac01.py..ac06.py. No blocking RED helper defects. (1) Output is never split on a separator that can occur in the data: the receipt is parsed with json.loads, and the file is compared as raw bytes or parsed with the fence-aware items(). (2) Every assertion is on the test's own scratch record, so the tests are hermetic and do not depend on order. (3) Each AC is in its own file with its own @ac tag; AC-06 has two tests, both tagged AC-06. (4) Negative claims are checked from outside the script: AC-04 and AC-06 read the record's bytes and folder listings from the test process; AC-05 holds a real fcntl.flock on the run folder's fd and polls for feedback.md every 50 ms for W = max(3 s, 10x one measured save). (5) Each named mutant is killed. AC-01-strip: TEXT has a leading '-- ' and two trailing spaces, compared as bytes (ac01:23). AC-02-rewrite: read_text turns the CRLF into LF, so the byte prefix check fails (ac02:20). AC-03-move: the sources must still exist with their bytes (ac03:25-27). AC-04-nocrc: the bad-CRC row (ac04:36). AC-05-nolock: the polling assertion (ac05:35). AC-06-keep-orphans: with exclusive-create copies the save refuses, so save_ok fails, and FB-01-3.png is still present (ac06:33,36). (6) Every test is red for the right reason: AC-06(a) expects exit 2, which the missing script also gives, but it then fails on 'FB-01-2.png' missing from stderr (ac06:17), which is an assertion and not a collection error.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-23T11:21:49+00:00 — runtime-evaluator <!-- agent-json:bd43f38a70 -->
```json
{
  "ac_results": [
    {
      "ac": "AC-01",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac01",
          "observed": "exit 0; Ran 1 test; OK (also green in h trace WF-165: ok=true, run_exit 0, AC-01 mapped to tests/test_run_feedback_ac01.py:13)",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-01 --diff work/handoffs/harness/mutants/WF-165-AC-01-strip.diff --test tests/test_run_feedback_ac01.py",
          "observed": "result: killed; head 0fb25d517b65262b2c99ad81ec665ab8cef58f81; mutant.tail: AssertionError: b'...  as written\\n```\\n' not found in {b'...  as written  \\n```\\n'}; FAILED (failures=1); baseline rc 0",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "text.strip() before encoding",
        "cmd": "h mutant WF-165 --ac AC-01 --diff .../WF-165-AC-01-strip.diff --test tests/test_run_feedback_ac01.py",
        "observed": "killed: the trailing spaces were stripped and the byte test failed"
      },
      "note": "The diff changes only item_bytes: text.encode -> text.strip().encode. That is exactly the break the Proof line names.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-02",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac02",
          "observed": "exit 0; Ran 1 test; OK",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-02 --diff work/handoffs/harness/mutants/WF-165-AC-02-rewrite.diff --test tests/test_run_feedback_ac02.py",
          "observed": "result: killed; head 0fb25d51...; mutant.tail: AssertionError: b'... one\\ntrailing   \\n## FB-09 ...' != b'... one\\r\\ntrailing   \\n## FB-09 ...' : the bytes before the new item changed",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "text-mode rewrite instead of an append",
        "cmd": "h mutant WF-165 --ac AC-02 --diff .../WF-165-AC-02-rewrite.diff --test tests/test_run_feedback_ac02.py",
        "observed": "killed: rewriting the file in text mode turned CRLF into LF and the identity check failed"
      },
      "note": "The diff replaces the 'ab' append with feedback.write_text(read_text() + item), as the Proof line names.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-03",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac03",
          "observed": "exit 0; Ran 1 test; OK",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-03 --diff work/handoffs/harness/mutants/WF-165-AC-03-move.diff --test tests/test_run_feedback_ac03.py",
          "observed": "result: killed; head 0fb25d51...; mutant.tail: AssertionError: False is not true : a.PNG is gone",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "copy replaced by a move (os.replace)",
        "cmd": "h mutant WF-165 --ac AC-03 --diff .../WF-165-AC-03-move.diff --test tests/test_run_feedback_ac03.py",
        "observed": "killed: the source file was gone after the save"
      },
      "note": "The diff replaces the block-copy loop with os.replace(src, dest), as the Proof line names.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-04",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac04",
          "observed": "exit 0; Ran 1 test; OK. The test asserts len(rows) == 17 and has a control save that must succeed; each row checks exit 2, the named text in stderr, empty stdout, feedback.md byte-identical, images/ absent and the bare folder unchanged",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-04 --diff work/handoffs/harness/mutants/WF-165-AC-04-nocrc.diff --test tests/test_run_feedback_ac04.py",
          "observed": "result: killed; head 0fb25d51...; mutant.tail: AssertionError: 0 != 2; FAILED (failures=2)",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "chunk CRC check removed",
        "cmd": "h mutant WF-165 --ac AC-04 --diff .../WF-165-AC-04-nocrc.diff --test tests/test_run_feedback_ac04.py",
        "observed": "killed: without the CRC check the save exited 0 where 2 was expected"
      },
      "note": "The diff removes only the zlib.crc32 comparison in check_png. Two subtests fail, which is expected: the 'bad CRC' row and the 'corrupt then valid' row both use png_bad_crc() (bad.png).",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-05",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac05",
          "observed": "exit 0; Ran 1 test in 3.118s; OK",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-05 --diff work/handoffs/harness/mutants/WF-165-AC-05-nolock.diff --test tests/test_run_feedback_ac05.py",
          "observed": "result: killed; head 0fb25d51...; mutant.tail: AssertionError: True is not false : feedback.md appeared while the lock was held",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "flock call removed",
        "cmd": "h mutant WF-165 --ac AC-05 --diff .../WF-165-AC-05-nolock.diff --test tests/test_run_feedback_ac05.py",
        "observed": "killed: without the lock, items were written while the test held the lock"
      },
      "note": "The diff removes only fcntl.flock(fd, fcntl.LOCK_EX) in save(), as the Proof line names.",
      "route": "pin+mutant",
      "status": "pass"
    },
    {
      "ac": "AC-06",
      "evidence": [
        {
          "cmd": "cd tests && PYTHONPATH=\"$PWD/../bin\" python3 -m unittest -q test_run_feedback_ac06",
          "observed": "exit 0; Ran 2 tests; OK. Case (a) is a failed second copy with the obstacle kept; case (b) is orphan recovery with keep.txt kept",
          "source": "test"
        },
        {
          "cmd": "python3 .harness/bin/h mutant WF-165 --ac AC-06 --diff work/handoffs/harness/mutants/WF-165-AC-06-keep-orphans.diff --test tests/test_run_feedback_ac06.py",
          "observed": "result: killed; head 0fb25d51...; mutant.tail: AssertionError: 2 != 0 : run_feedback: could not copy n.png to images/FB-01-1.png: File exists; FAILED (failures=1)",
          "source": "mutant"
        }
      ],
      "negative_probe": {
        "branch": "orphan removal skipped",
        "cmd": "h mutant WF-165 --ac AC-06 --diff .../WF-165-AC-06-keep-orphans.diff --test tests/test_run_feedback_ac06.py",
        "observed": "killed: a kept orphan made the exclusive-create copy refuse"
      },
      "note": "The diff removes only the remove_orphans(images, item_id) call, as the Proof line names. Case (a) still passes under this mutant; that is expected, because the mutant targets the recovery half.",
      "route": "pin+mutant",
      "status": "pass"
    }
  ],
  "findings": [],
  "probes_run": [],
  "ticket": "WF-165",
  "uncertain": [
    "[runtime] is not configured (commented out in .harness/config.toml), so no probe ran. This tool is a CLI script, and the pins already drive it as a subprocess through its command line, so they exercise the real entry point.",
    "AC-05 depends on timing (a window of at least 3 s). It passed here, both alone and as the mutant baseline, but its stability on slow CI machines was not measured.",
    "Each mutant was run once, on this macOS host only."
  ],
  "verdict": "PASS"
}
```

### 2026-12-23T11:23:23+00:00 — tdd-reviewer <!-- agent-json:3bbcac6c66 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "deletion-insensitive: tests/test_run_feedback_ac06.py::Recovery::test_a_failed_second_copy_removes_the_first_and_keeps_the_obstacle stays green without tools/run_feedback.py:209 (S_ISREG). If the conjunct is removed, remove_orphans calls unlink() on the directory images/FB-01-2.png. That raises OSError (EPERM on macOS, EISDIR on Linux), and main() catches it at tools/run_feedback.py:267-269 and prints `run_feedback: [Errno N] ...: '.../images/FB-01-2.png'` with exit 2. Every assertion at tests/test_run_feedback_ac06.py:16-22 still holds: exit 2, 'FB-01-2.png' is in stderr, stdout is empty, feedback.md is unchanged, FB-01-1.png is absent and the obstacle directory and its file are still there. AC-06 says stderr names FB-01-2.png *as the copy that failed*, and that orphan removal leaves directories alone. The test checks only that the name appears, so it cannot tell a failed copy from a failed orphan unlink. Fix: assert the copy wording too (the refusal at tools/run_feedback.py:232 is 'could not copy p2.png to images/FB-01-2.png'), e.g. assertIn('copy', stderr) and assertNotIn('Errno', stderr). Alternatively add an orphan-shaped directory (e.g. images/FB-01-3.png/) to case (b), which must exit 0 and keep that directory.",
      "suggested_name": "test_a_failed_second_copy_removes_the_first_and_keeps_the_obstacle (tighten) / test_orphan_removal_leaves_a_directory_named_like_an_orphan",
      "target": "tools/run_feedback.py::remove_orphans (line 209, the `stat.S_ISREG(path.lstat().st_mode)` conjunct)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test text contains a backtick, so all six AC tests stay green if fenced() returns a fixed b'```'. The item format requires a fence longer than the longest backtick run in the text. That rule stops a saved text from closing its own fence and exposing an '## FB-NN' header to next_id.",
      "suggested_name": "test_text_with_a_triple_backtick_run_gets_a_longer_fence_and_does_not_shift_numbering",
      "target": "tools/run_feedback.py::fenced (lines 67-70) via item_bytes (line 89)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the only corrupt PNGs are the bad-CRC fixture (caught at line 109) and a PNG cut in half (caught by the chunk-bounds check at lines 102-107). Deleting any of these checks leaves tests/test_run_feedback_ac04.py green. Approval decision 1 names them ('IHDR', 'the IDAT stream inflates completely', 'IEND last'), but no AC row covers them, so this gap does not block.",
      "suggested_name": "test_png_with_valid_crcs_but_truncated_idat_stream_is_refused",
      "target": "tools/run_feedback.py::check_png (lines 112-113 IHDR, 114-118 IDAT inflate, 100-101 bytes after IEND, 124-127 no IEND / incomplete stream)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: only the missing-EOI check (line 136) and the RIFF size check (line 165) are exercised. The segment walk, the zero-size frame check, the WEBP fourcc check, the first-chunk type check and the first-chunk bounds check can each be deleted with every test green. Decision 1 names them; no AC row covers them.",
      "suggested_name": "test_jpeg_with_zero_size_frame_header_is_refused / test_webp_with_unknown_first_chunk_is_refused",
      "target": "tools/run_feedback.py::check_jpeg (lines 139-158 segment walk, SOF size) and check_webp (lines 163, 167, 169)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive but the visible behaviour is the same. Without line 184, the meta.json check at line 186 still refuses 'nope' with exit 2. Without line 191, read_bytes raises FileNotFoundError, which main() turns into exit 2 with the path in stderr. Both rows stay green. Recorded for completeness only.",
      "suggested_name": "n/a",
      "target": "tools/run_feedback.py::validate (lines 184-185 is_dir; 191-192 is_file)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/run_feedback_support.py::items does not require a blank line between items, so lead=b'' passes AC-02 and AC-05. No test has a feedback.md that lacks a final newline (the b'\\n\\n' branch). No test fails a copy after this save created images/, so the rmdir cleanup is never exercised.",
      "suggested_name": "test_append_to_a_file_without_a_final_newline_starts_the_header_on_its_own_line",
      "target": "tools/run_feedback.py::save (line 237 separator `lead`; lines 246-250 rmdir of a freshly made images/)"
    },
    {
      "blocking": false,
      "missing": "every test passes --json, so the plain-text receipt is untested. The description specifies it; no AC does.",
      "suggested_name": "test_without_json_prints_one_human_line_naming_the_item",
      "target": "tools/run_feedback.py::main (lines 272-274, output without --json)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_feedback_support.py. It is not collected by discovery (no test* prefix) and is importable when [ac] run cd's into tests/.",
      "requirement": "scratch run record, image fixtures (PNG/JPEG/WebP/GIF and corrupt variants), bytes-I/O subprocess runner",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "ac_to_test_match": "AC-01 tests/test_run_feedback_ac01.py:12 (exact bytes, exact receipt, empty stderr, single stdout line, UTC date bracketed): matches. AC-02 tests/test_run_feedback_ac02.py:14 (CRLF, trailing spaces and fenced FB-09 in FB-02; byte-identical prefix; FB-03): matches. AC-03 tests/test_run_feedback_ac03.py:9 (a.PNG/b.JPG/c.webp, lower-case names, bytes, order in item and receipt, sources intact): matches. AC-04 tests/test_run_feedback_ac04.py:51 (all 17 rows with the stated stderr tokens, plus a positive control and reset between rows): matches. AC-05 tests/test_run_feedback_ac05.py:17 (W = max(3 s, 10 x unlocked save), 50 ms polling, 8 processes, FB-01..08 once each, text matched to receipt id): matches. AC-06 tests/test_run_feedback_ac06.py:9 and :24: case (b) matches; case (a) checks a weaker stderr condition than the AC (see the blocking gap).",
    "coverage_floor": "AGENTS.md and [gates] declare no coverage floor; the change adds only new files and lowers nothing.",
    "deletion_question": "Most of the implementation is deletion-sensitive. Deleting the CRC check (line 109), the flock (line 216), remove_orphans (line 221), the fence tracking in next_id (lines 77-81), the text-mode append guard, copy-vs-move, the empty-text check (line 178), the run-path check (line 181), the meta.json check (line 186), the extension check (line 193), the cleanup of copies on failure (lines 244-245) or split_argv's '--' checks (lines 48-53) makes a selected test fail. G1 confirmed the AC-01..AC-06 mutants were killed. The one blocking exception is the S_ISREG guard at line 209: tests/test_run_feedback_ac06.py:16-22 would pass with it removed.",
    "review_focus": "R-01..R-03 not affected: a standalone stdlib tool under tools/, no private/ content, no guard, scope or hook change.",
    "tags": "One @ac(WF-165:AC-NN) tag per test, matching [ac] tag in .harness/config.toml:31. One AC per test file, as [ac] run requires."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-23T11:24:35+00:00 — tdd-reviewer <!-- agent-json:8839f4e8b9 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: no corrupt PNG fixture reaches these checks. The bad-CRC fixture is refused at line 109, and the PNG cut in half fails the chunk-bounds check at lines 102-107 first. Approval decision 1 names these checks, but no AC row covers them. Left as recorded.",
      "suggested_name": "test_png_with_valid_crcs_but_truncated_idat_stream_is_refused",
      "target": "tools/run_feedback.py::check_png (lines 112-113 IHDR, 114-118 IDAT inflate, 100-101 bytes after IEND, 124-127 no IEND / incomplete stream)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the tests exercise only the missing-EOI check (line 136) and the RIFF size check (line 165). The other checks are outside the AC rows. Left as recorded.",
      "suggested_name": "test_jpeg_with_zero_size_frame_header_is_refused / test_webp_with_unknown_first_chunk_is_refused",
      "target": "tools/run_feedback.py::check_jpeg (lines 139-158) and check_webp (lines 163, 167, 169)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive, but deleting either check leaves the same visible behaviour: the next check, or main()'s OSError handler, still exits 2 and names the input. Recorded for completeness.",
      "suggested_name": "n/a",
      "target": "tools/run_feedback.py::validate (lines 184-185 is_dir; 191-192 is_file)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test requires a blank line between items, feeds a feedback.md without a final newline, or fails a copy after this save created images/. Left as recorded.",
      "suggested_name": "test_append_to_a_file_without_a_final_newline_starts_the_header_on_its_own_line",
      "target": "tools/run_feedback.py::save (line 237 separator `lead`; lines 246-250 rmdir of a freshly made images/)"
    },
    {
      "blocking": false,
      "missing": "the plain-text receipt is untested; the description specifies it, no AC does. Left as recorded.",
      "suggested_name": "test_without_json_prints_one_human_line_naming_the_item",
      "target": "tools/run_feedback.py::main (lines 272-274, output without --json)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_feedback_support.py",
      "requirement": "scratch run record, image fixtures (PNG/JPEG/WebP/GIF and corrupt variants), bytes-I/O subprocess runner",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": {
    "coverage_floor": "No coverage floor is declared; nothing is lowered.",
    "deletion_question": "Every guard named in an AC's Then-steps now makes a selected test fail when deleted: CRC check line 109, flock line 216, remove_orphans line 221, S_ISREG line 209, fenced() lines 67-70, fence tracking in next_id lines 77-81, the binary append, copy-not-move, cleanup of copies on failure lines 244-245, and the argument and record checks at lines 48-53, 178, 181, 186 and 193. The remaining deletion-insensitive lines are image structure checks beyond the AC rows, the item separator and the plain-text output. They are non-blocking and recorded above.",
    "resolved_blocking_gap": "The S_ISREG guard at tools/run_feedback.py:209 is now deletion-sensitive, in two independent ways. (1) tests/test_run_feedback_ac06.py:19-20 asserts 'copy p2.png to images/FB-01-2.png' in stderr and no 'Errno'. Without S_ISREG, the save fails while unlinking the folder, and the stderr text comes from the OSError handler with an Errno message, so both assertions fail. (2) tests/test_run_feedback_ac06.py:35,42 adds an orphan-named folder images/FB-01-2.png to case (b). Without S_ISREG, unlinking it raises, the save exits 2, and save_ok fails. With the real code, the one-image save writes only FB-01-1.png, so the folder does not collide and survives. This agrees with the reported kill of work/handoffs/harness/mutants/WF-165-AC-06-dir-orphan.diff. Case (a) now also matches AC-06's 'as the copy that failed' wording.",
    "resolved_fence_gap": "tests/test_run_feedback_ac02.py:26-33 saves a text containing a ``` line, an '## FB-09 · note' line and a ```` line, then a second save. With fenced() returning b'```' (work/handoffs/harness/mutants/WF-165-AC-02-fixed-fence.diff), the ``` line inside the text closes the fence early. The FB-09 header then sits outside any fence, next_id returns FB-10, and the assertion at line 30 fails. With the real code, the fence is 5 backticks, the second save is FB-02, and the text round-trips byte for byte (line 33). The test is tagged AC-02 and sits in the AC-02 file, so it fits AC-02's numbering claim.",
    "review_focus": "R-01..R-03 not affected.",
    "tags": "Each test carries exactly one @ac(WF-165:AC-NN) tag, which matches .harness/config.toml:31. Every file still holds tests for one AC only."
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
- AC-06(a) passed for the wrong reason: the first test asserted only the failed file's name, which an orphan-unlink
  failure prints too. Root cause: the test checked a name instead of the copy wording. tdd-reviewer final caught it at
  G2 (NEEDS_REVISION); fixed in 244bb6c with the mutant `WF-165-AC-06-dir-orphan.diff`.
- `h ticket sync WF-165` (at normalize) posted the ticket as a comment on GitHub PR #165, which is the WF-170 chore PR.
  Root cause: `[tracker] kind = "github"` maps `WF-NNN` to GitHub number NNN, but fleet ids are reserved locally and
  have no issue behind them. Seen by reading the command's output; nothing guards against it.
- The first G0b run was piped into `tail`, against the quiet-output rule. Nothing was hidden (pipestatus was checked),
  but `h gate g0b` already prints quietly.
### Finding files
- none: `tools/run_capture.py` and `tests/run_capture_support.py` (WF-163) were the right models and the ticket named them.
### Missing automated checks
- `h ticket sync` does not check that the GitHub number is an issue whose title matches the ticket before posting.
- `h mutant` refuses a diff outside `<handoff folder>/mutants/` only when it runs; saving the diff elsewhere first costs
  a retry. The message is clear, so this is noise.
- `h audit` reads every table row that starts with an AC id and holds code spans as part of the AC → test table, so a G1
  table of mutant diffs gave an `evidence_mismatch`. The G1 results went into a list instead. Noise, but the rule is not
  written in `/ticket-close`.
### Standards
- A rollback test must prove the rollback path itself: assert the wording of the failing step, and keep an obstacle
  that the cleanup step would wrongly remove.
### Expensive calls
- G0b took about 45 minutes (the unittest discover took 2577 s) because the fleet slots share the machine. It was run once.
### Instructions that changed nothing
- none
### Missing information
- none
### Memory queue
- `ticket-id-vs-pr-number.md` (existing): fleet-reserved ids are not GitHub issues either; `h ticket sync` on one posts
  to whatever PR has that number (WF-165 → PR #165), so do not run it under `/fleet` until it checks the target.
