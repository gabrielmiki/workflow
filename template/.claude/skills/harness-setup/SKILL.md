---
name: harness-setup
description: Use once after `install.py` has put the workflow harness in a repo, or to repair a half-set-up install. Detects the repo's facts, asks the author only the decisions it cannot detect, fills `.harness/config.toml`, the checklists, AGENTS.md (WHAT, WHY, HOW, pointer map) and README.md, then verifies with `h config`, `h render`, `h selftest` and `h preflight`.
disable-model-invocation: true
---

# /harness-setup

Finish the harness install so a fresh session can open the repo, find its rules and commands, and run the ticket loop without a question that the repo already answers.
The installer copies files and reads two git facts; every other project fact is empty until this skill fills it.

The files it writes are read by every later session, so each line must earn its place: **would an agent get this wrong without it?**
Facts an agent can read from the code (layout, languages, style a linter enforces) stay out; commands, rules no test enforces, and pointers go in.

The author owns every decision.
A fact is about the past or present (which command CI runs, whether `psql` is installed); a decision is about what the project should do (whether the runtime probe is required, which paths are verify-only).
Facts are your job: look them up, run them, and state them as findings.

## Step 0: check the install

1. `.harness/bin/h` and `.claude/commands/ticket-load.md` must exist, and `python3 .harness/bin/h config` must run.
   If not, tell the author to run `python3 <workflow repo>/install.py <this repo> --dry-run`, then without `--dry-run`, and stop.
2. Read `.harness/config.toml`, `.harness/checklists/`, `AGENTS.md`, `CLAUDE.md`, `README.md` (each may be missing or filled in already), `.harness/README.md`.
3. Note which parts are already filled. A part with real content (not the installer's placeholder or comment) is **kept**: you propose a diff for it in Step 3 and never overwrite it.

Done when you can list, for each file, whether it is missing, a placeholder, or filled.

## Step 1: detect

Read what exists: `VISION.md`, `GLOSSARY.md`, `docs/` (`prd/`, `architecture/`, `plan/`, `adr/`, tickets), manifests and lockfiles (`pyproject.toml`, `package.json`, `go.mod`, `Cargo.toml`), `justfile`, `Makefile`, `scripts/`, `.github/workflows/`, `.env*` templates, `docker-compose*`, and `git remote`/`gh` for the default branch.

Write a findings table in the chat, one row per fact, never asked later:

| Fact | Value | Source |
|---|---|---|
| Default branch | `main` | `git symbolic-ref refs/remotes/origin/HEAD`, never the current branch |
| CI authority | the workflow and the commands it runs | `.github/workflows/*` |
| Full gate | the one command that equals CI | CI file, `justfile` |
| Light gate | CI's lint, type and secret checks, one entry each with its `cause` | CI file |
| One-test command | the runner with a path or tag filter | manifest, CI |
| AC runner | how `@ac(<ID>:AC-NN)` tags are found and run, and its "no tests" exit code or output | runner docs |
| Ticket pattern and tracker dir | from existing tickets, else the project key | tickets folder |
| Areas | top-level directories with code, each with its test dirs, proposed from `docs/architecture/modules/` when it exists | tree, architecture |
| Run the app | the start command, or "none yet" | `justfile`, README |
| Environment | tools and files a fresh checkout needs (env templates, database client, Docker, node, `gh auth`, a CLI from another model family) | templates, CI |
| CI time | how long a green PR run took, from `gh run list` | `gh` (skip when there is no remote) |
| Docs present | which of vision, sketch, PRD, architecture, plan, tickets, ADRs exist, and each one's `status` | `docs/` |

Run every command you are about to write down, except the full gate: run the one-test command and the light gate on a tiny input, and take the full gate's duration from CI.
A command that fails is a finding, not a value to write.
When two candidates fit one fact (two CI workflows, two test runners), put both in the table and ask in Step 2; never choose silently.

Done when every row has a value, "none", or "ask" with the candidates.

## Step 2: ask

Ask one round in the chat, numbered from G1 like every other round.
Count the questions before sending; at most 8, and the rest go in a second round.
Ask only what Step 1 could not settle, from this list:

- **Verify-only areas**: which areas have no test runner (infra, docs, mobile without one), and what verifies each.
- **Runtime (G1)**: can the app start locally; its start command, the step that migrates its data to this branch, and the probe that observes behaviour. G1 is skipped, and recorded as skipped with a reason, when the author says there is no runtime yet.
- **Tracker and signals**: `local`, `github` or `linear-mcp`; signals ship inside the ticket's PR, never as a PR of their own.
- **Review**: the model family and command for the cross-family review, which categories always go to the human, and which personal-data patterns must never reach a comment. The arbiter stays off.
- **Non-negotiables**: the rules no test enforces (isolation, no personal data in logs, an ORM-only rule), each with its ADR when there is one.
- **Never do**: commands or edits that must be refused outright; each becomes a `[permissions] deny` entry or a hook, never a line of prose.
- **Done and human-only**: what "done" means beyond green gates, and which decisions only the human takes.
- **Other agent tools**: whether Codex, Cursor or Copilot also work in this repo. The default is `AGENTS.md` alone, which all of them read.

Each question carries your recommended answer, worded so "yes" accepts it:

```
❓ **G1** - **<title>**: <question, with options when there are any>

➡️ <recommended answer>
```

The ➡️ line is your proposal, never the author's answer.
Then stop and wait for the author's answers.

Done when every "ask" row of the table has an answer.

## Step 3: write

The author's go-ahead on the answers is the go-ahead to write these files; do not ask again.
A file that already has real content gets a proposed diff, shown in the chat, and is written only after the author approves it.

**`.harness/config.toml`**: edit the template's sections in place; leave the sections you have no answer for as the template's comments.
- `[project]` name, `ticket_pattern`, `default_branch`, `language`, `task_runner` when `just` or `make` is the runner.
- `[tracker]`, `[areas.*]`, `[paths]`, `[ac]`, `[gates]`, `[review]`, `[runtime]`, `[permissions]`, and `[preflight]`, `[worktree]` entries for the environment findings.
- `[gates] full` is the command CI runs, and each `light` entry is one of CI's cheap checks with its `cause`.
- Every area glob contains a `/`, and no two areas overlap.
- `[ac] run` treats "no tests collected" as red, by exit code or output.
- Put `docs/plan/**` in `extra_harness_paths` when the repo has a plan, so a ticket cannot edit it.

**`.harness/checklists/`**: replace each placeholder comment with real lines, using [`assets/checklist-seeds.md`](assets/checklist-seeds.md) for the shape.
- `review-focus.md`: one line per non-negotiable, each citing its ADR.
- `scope-sweep.md`: the seeds that apply to this stack, each with what to grep and why.
- `elicitation.md`: the project's PRD questions, only when the author named any.

**`AGENTS.md`**: fill the sections marked *(project)* and leave the shipped sections as they are.
- WHAT: two to four lines, from VISION.md's one-sentence summary and the stack. No directory tree.
- WHY: one line per ADR or non-negotiable that changes how code is written, `<path>: <the rule>`.
- HOW: the detected commands, exactly as `[gates]` and `[runtime]` hold them: full gate, one test, run the app, and the environment a fresh checkout needs. End with the line "These steps are verified; search only when one fails."
- Pointer map: add the project's docs from [`assets/pointer-map.md`](assets/pointer-map.md), one row per doc that exists, each with "Read when". Add the precedence line. Keep the harness rows.
- The whole file stays under 150 lines, and never over 200. Count the lines before writing, and shorten the project sections first.

**`CLAUDE.md`**: the one line `Read @AGENTS.md`, plus Claude-only notes only if the author gave some. Never copy `AGENTS.md` into it.

**`README.md`**: for a human, from [`assets/readme-template.md`](assets/readme-template.md): what the project is, how to run it, how to run the gate, where the docs are, and a link to `AGENTS.md`. A command appears in the README or in `AGENTS.md`, never in both: the README links to the `AGENTS.md` HOW section.

Mark maintainer-only notes as HTML comments; they are stripped before the file reaches an agent.
End `AGENTS.md` with `<!-- Last verified: YYYY-MM-DD by /harness-setup -->`.

Done when every file in this step is on disk, or its diff is waiting for the author.

## Step 4: verify

Run, in order, and read each exit code:

```bash
python3 .harness/bin/h config
python3 .harness/bin/h render
python3 .harness/bin/h selftest
python3 .harness/bin/h preflight
python3 .harness/bin/h ticket validate <tracker dir>
```

Then check by hand:
- every command in `AGENTS.md` HOW equals the one in `config.toml`;
- every path in the pointer map exists;
- `AGENTS.md` is under the line cap.

Then run a fresh-session test: start a subagent that is given only `AGENTS.md` and `README.md`, and ask it where the vision is, which command runs one test, which command is the full gate, and what to read to find the next ticket.
A wrong or missing answer means the file is unclear; fix the file, not the question.

A red check is reported with its first error line and its cause, and fixed in the file this skill wrote; the harness files (`.harness/bin`, `.claude/`) are never edited.

Done when the five commands exit 0, or each failure is named with its cause and the author has seen it.

## Step 5: hand off

Tell the author, in the conversation:
- the files written and the files with a diff still waiting;
- the lines the plan's "For the harness" section lists (`docs/plan/README.md`) that are not yet in the config, to go in one harness PR that merges before the first ticket PR;
- the settings you left as comments, each with the question that would settle it;
- the next step: `/ticket-load` on the first slice in the plan's Frontier.

Leave committing to the author.

## Writing rules

- Point instead of copying: cite paths and ids, and keep each fact in the file that owns it.
- One sentence per line in the files you write; declarative, present tense.
- A rule that must hold is a hook or a `[permissions]` entry, not an `AGENTS.md` line.
- When the agent repeats a mistake, the fix is one line in a checklist or `AGENTS.md`, and an old line goes when it stops earning its place.
- G numbers and the Q&A transcript stay in the conversation; the files record outcomes.
