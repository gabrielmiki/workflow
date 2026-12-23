# WF-163 revised ACs (after tdd-reviewer plan verdict NEEDS_REVISION)

Rules fixed by the ACs (they were open in the draft):
- **Author message**: a `user` line whose `message.content` is a string, that is not a `<command-name>` line and not wrapped in `<local-command-…>`; shown in `run.md` in a fenced block, exactly as typed. List content is tool output, never an author message.
- **Skill**: the first `<command-name>/<name>` whose `<project>/.claude/skills/<name>/` exists. `/model`, `/clear`, `/compact` are never skills. The command line is shown once, as the header of `run.md`, and is not in the message list.
- **project** = basename of `--project`. **date** = first 10 characters of the first `timestamp` in the file (UTC). Malformed lines are skipped.
- **Written paths** = `Write` `file_path` values, in first-write order, once each; relative to `--project` when under it, otherwise home-redacted.
- **Redaction** is by pattern, independent of the running machine: `/Users/<name>` and `/home/<name>` become `[PRIVATE]` (the prefix only; `[PRIVATE]/x`). A bare name outside a path is not redacted.
- **`dirty`** = `git status --porcelain -- .claude/skills/<skill>` is not empty (staged, unstaged or untracked); `null` outside a repository. **`skill_hash`** = sha256 over the files under `.claude/skills/<skill>/` sorted by relative path, each as `path NUL bytes NUL`.

### AC-01: `meta.json` holds the run's identity and token counts   (Seam: `run_capture.write_record`)
Examples (one test row each):
- session `s-1`, first timestamp `2026-03-04T23:30:00Z`, `/model` typed before `/project-vision`, `--project <tmp>/pdemo` → `session_id` `s-1`, `skill` `project-vision`, `project` `pdemo`, `date` `2026-03-04`
- assistant usage 100/20 and 50/5, plus one assistant line with no `usage` → `input_tokens` 150, `output_tokens` 25
The test sets `TZ=Pacific/Kiritimati` (UTC+14, restored in tearDown) so the local date of the first row is `2026-03-05` on every host.
Proof: pin+mutant: the rows pass; fail when `date` uses the local date, when the skill is the first command whatever its name, and when a line without `usage` raises.

### AC-02: `run.md` keeps the author's words and the files written   (Seam: `run_capture.render_run`)
Given three author messages (one multi-line, with leading spaces) and `Write` calls for `<project>/VISION.md`, `<project>/GLOSSARY.md` and `VISION.md` again
The fixture also holds a `tool_result` list line, a `<local-command-stdout>` line and the `<command-name>` line.
Then the first line of `run.md` contains `/project-vision`, the message blocks hold only the three author messages (none of those excluded lines), `run.md` holds each message byte-exact, in order, and after the last one lists `VISION.md` then `GLOSSARY.md`, once each
Proof: pin+mutant: passes; fails when a message is shortened, when two messages are swapped, and when a repeated path is listed twice.

### AC-03: The home directory never reaches a record   (Seam: `run_capture.redact`, seen through the folder)
Security invariant. Examples, one row per channel and form: a written path `/Users/alice/p/X.md` · `/home/alice/p/X.md` · an author message `owner: /Users/alice/p` · a written path outside the project.
Then an `os.walk` of the record folder, reading the raw bytes of every file and every file and folder name, finds no `alice`; each such path reads `[PRIVATE]/…`; the test runs the same on a machine whose home is not `/Users/alice`.
Proof: pin+mutant: the scan passes; fails when `redact` is skipped for the paths in `run.md`, and when it is skipped for the author messages.

### AC-04: One record per session, one folder per session   (Seam: `run_capture.write_record`)
The folder is `<date>-<skill>-<project>`; a second session with the same three parts gets the suffix `-<first 8 characters of its session id>`, and a repeat of a session keeps the name it already has.
Examples: (a) the same transcript captured twice → one folder in the runs dir, `meta.json` and `run.md` byte-identical to the first run · (b) the same session captured again after lines are appended → still one folder, with the later content · (c) another `sessionId` with the same date, skill and project → two folders, the first unchanged.
Proof: pin+mutant: passes; fails when a suffix is added on a repeat (a), and when a different session overwrites the first (c).

### AC-05: A transcript that cannot give a record writes nothing   (Seam: the command line, run as a subprocess)
Examples: no command line at all · only `/model` and `/clear` · a skill name with no folder under `--project` · a transcript file that does not exist, each with `--runs-dir` absent and, as its own row, existing and empty · a transcript with one malformed line among valid ones is read, the line skipped.
Then it exits 2, stderr holds the transcript path as given on the command line, and `--runs-dir` is still absent (or still empty if it existed before).
Proof: pin+mutant: passes; fails when a record is written with skill `unknown`.

### AC-06: `meta.json` says which skill version ran   (Seam: `run_capture.write_record`)
In a temporary git repository (local `user.name`/`email`, empty `GIT_CONFIG_GLOBAL`, `GIT_CEILING_DIRECTORIES` set to the temp folder's parent) with the skill committed: `commit` = `git rev-parse HEAD`, `dirty` false · after a skill file is edited: `dirty` true and `skill_hash` changed · after an untracked file is added under the skill folder: `dirty` true · `skill_hash` equal on two runs of the same files · a project outside any repository: `commit` null, `dirty` null, `skill_hash` still set.
Proof: pin+mutant: passes; fails when `commit` is hardcoded null, and when `dirty` is always false.

### AC-07: `--variant-from` stamps the workflow checkout   (Seam: the command line)
Given `--variant-from <a git checkout made with `git init -b <name>`>`, `meta.json` also holds `variant_branch` and `variant_commit` (its current branch and HEAD); without the flag both are null.
Proof: pin+mutant: passes; fails when the values are always null.
