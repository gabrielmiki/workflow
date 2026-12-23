# WF-167 draft acceptance criteria (for approval)

Dependency gate: pause 1d8a28725045, answered "A: proceed now, treating merged WF-165 and WF-170 as the contract;
unknowable identity fields null, never guessed".

Command: `python3 tools/run_backfill.py notes <file> --project <name> [--runs-dir private/runs] [--img <file>]...`
and `python3 tools/run_backfill.py log <file> --project <name> [--runs-dir private/runs]`.
Exit 0 prints one record folder per line; exit 2 prints `run_backfill: <file>: <reason>` on stderr and writes nothing.

Feedback items are written by `tools/run_feedback.py` itself (a subprocess per item, `--json`), so there is one
writer (issue #161: "Avoid creating a second competing writer", quoted in `issue-161-excerpt.md`). Records are built in a staging folder under
`--runs-dir` and renamed into place at the end, so a refusal at any point leaves nothing behind.

## AC-01: A notes file becomes a record with its feedback and the original text
Given a made-up `demo-run-notes.md` whose header (the lines before the first `## `) holds
  `Session id of the original run: <id>` and a date `YYYY-MM-DD` (the first one in the header is the run's date),
  a `## 0. My feedback on the run` section followed by numbered sections, a line with a trailing space and a file
  ending in a blank line (so a trimmed copy differs)
When `run_backfill.py notes <file> --project pilot` runs on it
Then it exits 0 and the folder `<runs-dir>/<date>-demo-pilot/` holds:
  - `meta.json` with `session_id` = that id, `skill` = `demo`, `project` = `pilot`, `date` = that date, `what` = null, `source` = `notes`,
    and `repository_root`, `repository_key`, `skill_owner_root`, `commit`, `dirty`, `skill_hash`, `input_tokens`,
    `output_tokens`, `variant_branch`, `variant_commit` all `null`;
  - `notes.md` byte-identical to the input;
  - `feedback.md` with exactly one item, `FB-01` tagged `note`, whose text is the body of the feedback section (the
    lines after its heading up to the next `## ` heading, blank lines at both ends removed).
Seam: `run_backfill.import_notes`
Proof: pin+mutant: the three checks pass, and fail when `notes.md` is trimmed

## AC-02: Each section of the feedback log becomes a run record
Given a made-up log with two sections `## alpha, first try (2026-03-01)` and `## beta, second try (2026-03-02)`
When `run_backfill.py log <file> --project pilot` runs on it
Then it exits 0 and two folders exist, `2026-03-01-alpha-pilot` and `2026-03-02-beta-pilot`, each `meta.json` holding
  its own `skill`, `date` and `what` (`first try`, `second try`), `source` = `log`, `session_id` null, and the ten identity fields of AC-01 null.
  A heading splits on its first `, `: the skill before it, the what up to the final ` (YYYY-MM-DD)`. Text before the
  first `## ` heading is not imported.
Seam: `run_backfill.import_log`
Proof: pin+mutant: the two-folder test passes, and fails when the sections are merged into one

## AC-03: Paragraphs map to tags
Given a log section whose paragraphs (blocks separated by blank lines) start as in the table (case-sensitive
  `str.startswith`, so `Requested ...` is a `request` too)
When it is imported
Then each paragraph is one feedback item, in order, its text the paragraph verbatim, tagged as below
  | paragraph starts with | tag       |
  | `Liked:`              | liked     |
  | `Found by the skill:` | liked     |
  | `Rough spots`         | fault     |
  | `Faults seen`         | fault     |
  | `Test ideas:`         | test-idea |
  | `Request`             | request   |
  | anything else         | note      |
Seam: `run_backfill.tag_for` (each row), and `run_backfill.import_log` (the items in `feedback.md`)
Proof: pin+mutant: the mapping test passes, and fails when `Test ideas:` maps to `note`

## AC-04: An image that no longer exists is skipped with a warning
Given `--img` naming one existing PNG and one missing file
When the notes are imported
Then the existing image (a valid PNG: `run_feedback.py` checks its structure) is copied byte for byte to
  `images/FB-01-1.png` and cited by `FB-01`, stderr holds the missing path as given on the command line,
  and the exit status is 0
Seam: `run_backfill.import_notes`
Proof: pin+mutant: the copy and warning test passes, and fails when a missing image aborts the import

## AC-05: An input the import cannot place is refused and nothing is written
Given an input from the table
When the import runs
Then it exits 2, stderr is `run_backfill: <file>: <reason>` naming the cause, and `--runs-dir` is unchanged
  (a recursive listing of names and bytes, dot-entries included, is the same before and after)
  | command | input                                                        | reason names            |
  | notes   | no `Session id of the original run` line                     | session id              |
  | notes   | no `YYYY-MM-DD` date in the header (before the first `## `)  | date                    |
  | notes   | file name not `<skill>-run-notes.md`                         | file name               |
  | notes   | `--img` given and the `## 0. My feedback` section absent or empty | feedback section   |
  | notes   | session id already in a record under `--runs-dir`            | already                 |
  | notes   | the `<date>-<skill>-<project>` folder holds another session (its meta.json has a different session id) | already |
  | log     | a `## ` heading not shaped `<skill>, <what> (YYYY-MM-DD)`    | the heading line        |
  | log     | a heading whose skill is not one safe name (`../x, y (...)`) | the heading line        |
  | log     | the second section's folder already holds a record           | already                 |
  | both    | `--project` that is not one safe name (`a/b`)                | project                 |
Seam: `run_backfill.import_notes`, `run_backfill.import_log` (through the command)
Proof: pin+mutant: the table passes, and fails when the session-id check is removed (the notes import writes a record
  with a null session id)

## AC-06: Two log sections with the same skill and date get distinct folders
Given a log with two sections `## alpha, morning (2026-03-01)` and `## alpha, afternoon (2026-03-01)`
When `run_backfill.py log` runs on it
Then it exits 0 and two folders exist, `2026-03-01-alpha-pilot` with `what` = `morning` and `2026-03-01-alpha-pilot-2`
  with `what` = `afternoon`
Seam: `run_backfill.import_log`
Proof: pin+mutant: the test passes, and fails when the folder name ignores the clash (always the base name)

## AC-07: A run with no feedback text gets a record and no feedback.md
Given a notes file whose `## 0. My feedback` section is empty (or absent), and a log section with no paragraph
When each is imported (without `--img`)
Then it exits 0, the record holds `meta.json` (and `notes.md` for the notes), and no `feedback.md`
Seam: `run_backfill.import_notes`, `run_backfill.import_log`
Proof: pin+mutant: the test passes, and fails when an empty section is sent to the writer as an item (the writer refuses
  empty text, so the import exits 2)
