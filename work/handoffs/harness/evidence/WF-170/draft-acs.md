# WF-170 draft ACs (for approval), revised after the tdd-reviewer plan review

Source contract: `work/handoffs/harness/evidence/WF-170/issue-161-capture-contract.md` (issue #161, "Required capture/storage contract").

Every AC: Seam `tools/run_capture.py` command line (subprocess, as WF-163). No `[runtime]` is configured, so every route is `pin+mutant`. One test file per AC: `tests/test_run_capture_wf170_ac0N.py`, tagged `@ac(WF-170:AC-0N)`.

Definitions used below:
- **T** = the first transcript line whose `timestamp` parses as an ISO 8601 date-time; a value without a zone is read as UTC. `date` stays the first 10 characters of that same value (WF-163).
- **A skill call** = a typed `<command-name>/<name></command-name>` whose `<name>` has a folder under `<project>/.claude/skills/` (WF-163's rule). A Skill tool call made by the model inside the session is not a second call: a skill that calls other skills is one execution of the typed skill.
- **Nothing written** = the runs dir stays absent (or empty if it existed) and the scratch folder listing is unchanged.
- Paths named on stderr are relative to `--project`.

### AC-01: The record names the execution repository and a key that tells clones apart
Given two repositories both named `pilot` (the second a `git clone` of the first) at different made-up paths, each holding `.claude/skills/project-vision/` at its top level and under `sub/`, every skill file and folder time set back before T, and a transcript of one session per clone
When the script captures each, once with `--project` at the clone's top level and once (into a second runs dir) with `--project` its `sub/`
Then each `meta.json` holds `repository_root` equal to that clone's canonical top level (`Path.resolve()` of `git rev-parse --show-toplevel`) and `repository_key` equal to `pilot-` plus the first 16 lowercase hex characters of SHA-256 of that root as UTF-8; the two clones' keys differ; the `sub/` run gives the same root and key as the top-level run; and a repository whose basename is `my pilot+x` gives the key `my-pilot-x-<16 hex>`; and a `--project` outside any Git repository exits 2, stderr names the transcript and says it is not in a Git repository, and nothing is written
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the test passes, and fails when the key hashes the basename instead of the root

### AC-02: The identity stays private to meta.json (security invariant)
Given an execution repository at `<scratch>/Users/alice/pilot`, a skill owner repository at `<scratch>/home/bob/skills`, and a transcript whose typed messages hold `see /Users/alice/notes` and `ask /home/bob/inbox`, and whose Write paths are `<root>/VISION.md`, `/Users/alice/notes/Y.md` and `/home/bob/q/Z.md`
When the script captures it with `--skill-owner <scratch>/home/bob/skills`
Then, one row per channel:
| channel | expected |
|---|---|
| `meta.json` `repository_root` | the verbatim canonical root (holds `alice`) |
| `meta.json` `skill_owner_root` | the verbatim canonical owner root (holds `bob`) |
| every other `meta.json` key and value | neither `alice` nor `bob` |
| every byte of `run.md` | neither `alice` nor `bob`; it holds `see [PRIVATE]/notes`, `ask [PRIVATE]/inbox`, `- VISION.md`, `[PRIVATE]/notes/Y.md`, `[PRIVATE]/q/Z.md` |
| every file and folder name of the record (its own name included) | neither `alice` nor `bob` |
| stdout (the record folder, under the caller's own `--runs-dir`) and stderr of a refusal (paths relative to `--project`) | not scanned: they go to the caller's terminal and are not part of the record |
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the scan passes, and fails when `run.md` is written without redaction (the WF-163 mutant) or when a second field (`project`) is given the verbatim root after redaction

### AC-03: The skill owner is recorded apart from the execution repository
Given a transcript, an execution repository, and a second repository that owns the skill
When the script runs with `--skill-owner <a subfolder of the second repository>`, and again (new runs dir) without the flag
Then the first `meta.json` holds `skill_owner_root` equal to the second repository's canonical top level and `repository_root` equal to the execution repository's; the second holds the key `skill_owner_root` with value null and the same `repository_root`; and a `--skill-owner` outside any Git repository exits 2, stderr names the transcript, and nothing is written
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the three-row test passes, and fails when `skill_owner_root` is filled from `--project`

### AC-04: A session with more than one skill call is refused
Given, in separate rows:
| row | commands typed | expected |
|---|---|---|
| 1 | `/model`, `/project-vision`, `/project-vision` | exit 2, stderr names the transcript and `project-vision, project-vision` |
| 2 | `/project-vision`, `/second-skill` (both skills of the project) | exit 2, stderr names the transcript and `project-vision, second-skill` |
| 3 | `/project-vision`, `/model`, `/clear` | captured, `skill` = `project-vision` |
| 4 | `/project-vision`, `/no-such-skill` (no folder) | captured, `skill` = `project-vision` |
When the script runs on each
Then each row gives its expected result, and the refused rows write nothing
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the four-row test passes, and fails when the first call is taken and the rest are ignored

### AC-05: A skill that changed after the run is refused, not stamped
Given a session whose first timestamp is T, and a committed skill folder whose files, folders and commit are dated before T, and in separate rows:
| row | change | expected |
|---|---|---|
| 1 | nothing changed after T | captured, `dirty` false |
| 2 | one skill file's modification time after T | exit 2, names `.claude/skills/project-vision/SKILL.md` |
| 3 | a file added to the skill folder after T, its own time set back before T (as `cp -p` does) | exit 2, names the skill folder (its modification time moved) |
| 4 | a skill file deleted after T | exit 2, names the skill folder |
| 5 | a commit touching the skill folder, committer date after T, file times set back | exit 2, names the commit |
| 6 | a skill file edited before T (time set back), not committed | captured, `dirty` true |
| 7 | a commit after T touching only `README.md` outside the skill folder | captured, `dirty` false |
| 8 | a file outside the skill folder modified after T | captured |
| 9 | T written `2026-03-05T13:30:00+14:00` (the instant `2026-03-04T23:30:00Z`), one skill file's time one minute after that instant | exit 2, names the file |
| 10 | T written without a zone (`2026-03-04T23:30:00`, read as UTC), one skill file's time one minute after | exit 2, names the file |
When the script runs on each
Then each row gives its expected result; each refused row's stderr names the transcript, the path or commit, and "changed after the run", and writes nothing
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the ten-row test passes, and fails when the commit-date check is removed

### AC-06: A session already captured is never captured again
Given a session already captured under a runs dir
When the script runs again with the same runs dir, in separate rows: on the same transcript; on the same transcript with more lines; on the same transcript after a skill file was edited; and with `--project` a subfolder that holds a skill folder set back before T (another folder name)
Then each exits 2, stderr names the transcript and says the session is already captured, there is still one record folder, and its `meta.json` and `run.md` are byte-identical to before; and another session of the same day and skill is still captured, in its own folder; and the already-captured check runs before the AC-05 change check, so an edited skill gives "already captured"
Seam: `tools/run_capture.py` command line
Proof: pin+mutant: the test passes, and fails when a repeat replaces the record

## WF-163 tests changed by this ticket
- `tests/run_capture_support.py`: every `Case` project is a Git repository whose first commit has author and committer date 2026-03-01T00:00:00Z (passed explicitly: `ELSEWHERE` strips them from the env); a `set_back(path)` helper (recursive `os.utime` to that time, folders included); `init_repo` takes a date and is used for second repositories; a helper for a second repository at a given path.
- `tests/test_run_capture_ac04.py` (WF-163 AC-04): "same transcript twice" and "same session with more lines" are replaced by WF-170 AC-06 (they now refuse); the other-session and shared-prefix tests stay.
- `tests/test_run_capture_ac05.py` (WF-163 AC-05): each refusal row also asserts its stderr does not say "changed after the run", so a row fails for its own reason.
- `tests/test_run_capture_ac06.py` (WF-163 AC-06): the repository comes from `Case` (no `init_repo` calls); an edit or added file is set back before T; a second capture uses a new runs dir; "outside a repository" moves to WF-170 AC-01 as a refusal.
