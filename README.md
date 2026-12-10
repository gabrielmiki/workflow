# workflow: a portable agentic harness

A per-ticket loop for coding agents, backed by machinery that does not depend on the agent
following instructions. The loop runs: spec, then an armed scope, then test-first
implementation, then gates ordered cheapest first, then a PR, one cross-family review and a human
merge. A retro loop changes the harness from what each run recorded, and it can retire parts as
well as add them.

It is technology- and project-agnostic. Every project fact lives in `.harness/config.toml` and
`.harness/checklists/`. The machinery is stdlib Python 3.11+ behind one entry point,
`python3 .harness/bin/h <verb>`, so Claude Code, Codex, Cursor or CI can all call it. `.claude/`
holds the thin Claude Code bindings: commands, agents, skills and hooks.

## Install

```bash
python3 install.py /path/to/your/repo              # --dry-run first to see the plan
```

- **Never overwrites.** A file that already exists with other content is a conflict, and then
  nothing is written. `--skip-existing` keeps your files and installs the rest. Running it again
  over an install changes nothing.
- **Upgrade:** `--upgrade` updates an earlier install. It replaces the files the harness owns
  (`.harness/bin/`, `.harness/tests/`, `.claude/hooks/*.py`), deletes the flat modules
  `.harness/bin/*.py` from before ADR-0006, and keeps every project file (`config.toml`,
  `checklists/`, `AGENTS.md`, …). It refuses while those harness paths have uncommitted changes
  or a ticket is armed, then runs `h config` and `h selftest`. Use `--dry-run` first.
- **`.gitignore`:** it adds a marked block. Runtime state (`.harness/run/`) stays out of git, and
  the signal store stays in.
- **CI:** with `--ci github`, the default when the repo uses GitHub, it adds
  `.github/workflows/harness.yml`. That workflow runs `h config`, `h render --check` and
  `h selftest` on every PR. With `--ci none`, it prints those commands for your CI.
- **Config:** it fills `[project] name` and `default_branch` from the repo. `--config <file>`
  installs a filled config instead.
- It then validates the result with the installed `h config` and prints the next steps.

The next steps, in order:

1. **Fill `.harness/config.toml`:**
   - the ticket pattern;
   - the areas, with their paths and test dirs;
   - the gates (`[gates] full` is required);
   - `[review]`;
   - `[runtime]`. Without it, G1 is recorded as N/A and nothing catches a test escape.

   [`examples/stacks/reference-monorepo/config.toml`](examples/stacks/reference-monorepo/config.toml)
   is a fully filled example.
2. **Fill `.harness/checklists/`** with the scope sweep, the reviewer invariants and the
   elicitation prompts, and fill the *project* sections of `AGENTS.md`.
3. **Check the install:**
   ```bash
   python3 .harness/bin/h config
   python3 .harness/bin/h render
   python3 .harness/bin/h selftest
   python3 .harness/bin/h preflight
   ```
   `h render` regenerates `.claude/settings.json` from the config. Project-local extras go in
   `settings.local.json`.
4. Commit the install through a reviewed PR.

**Updating an install with tickets in flight.** Three rules came in on 2026-11-28/29, and a ticket
already under way meets them at its next step:
- moving to `in_review` needs a `h audit` that passed at the checked-out commit. An audit recorded
  before the audit recorded its commit does not count: run it again (ADR-0003);
- `h gate full` runs only on green, fresh G0, G0-scope and G0b records;
- G1 proves a `pin+mutant` AC only with the pin's own `test` evidence as well as `mutant`.

## The loop

| Step | Command | Mechanical exit check |
|---|---|---|
| Requirements | `prd-elicitation`, `ticket-generator` skills | `h ticket validate` |
| Load the ticket and its dependencies | `/ticket-load <ID>` | dependency manifest; ask-once gate |
| Spec: Gherkin ACs, `allowed_paths`, approval, armed guard | `/ticket-normalize <ID>` | `h verdict require` |
| RED, then GREEN one AC at a time | `/ac-red`, `/ac-green` | `h trace --expect red`; `h commit` |
| Gates, cheapest first | G0 `h trace` · G0-scope `h scopecheck` · G0b `h gate g0b` · G1 runtime-evaluator · G2 `/gate` | each must pass before the next |
| Close: handoff, post-mortem, PR | `/ticket-close <ID>` | `h scopecheck`; merge-base check |
| Cross-family review, one correction batch, human merge | `/ticket-pr-review <ID>` | `h review`: fails closed |
| Learn from the signals | `/harness-retro` (+ `/harness-triage`) | `h signal summary`; the human approves each change |

`/ticket-run <ID>` drives the per-ticket steps unattended and stops before the merge.
`h cycle <ID>` runs that headless, with wall-clock and turn caps.

**Headless runs and trust.** Until someone has run `claude` in the checkout and accepted the trust
dialog, `claude -p` ignores the project's `permissions.allow`, so every allowed command waits for an
approval nobody can give. `h cycle` passes `--settings .claude/settings.json` to avoid that, and
`h preflight` warns while the workspace is untrusted. A headless call you make yourself needs the
same flag. The template's `[permissions] allow` covers local git only; add `git push` and
`gh pr create` when an unattended run should open its own PR.

What makes it hold:
- **Mechanism over prose.** A rule that has to hold is code:
  - the guard refuses out-of-scope writes and raw `git commit`;
  - the gates record their outcome in the ticket state;
  - the reviewer adapter fails closed.
- **Scope is armed.** After the human approves the ACs and `allowed_paths`, a PreToolUse guard
  denies writes outside them. Widening the scope needs a recorded reason and has a budget.
- **The harness can't change mid-run.** `.harness/**`, `.claude/**`, CI workflows and the signal
  store are denied to write tools while a ticket is armed.
- **Evidence.** Every gate failure, scope change, verdict and abort is appended to
  `work/signals/signals.jsonl`. That store is the retro's input.
- **The human merges.** `gh pr merge` is denied, and no agent sets a ticket `done`: `h state` refuses `done`
  without a merged review, unless the human records why with `--human-override` (ADR-0003).
- **The harness tests itself.** G2 runs `h selftest` before `gates.full`, and so does CI.

## Layout

| Path | What it is |
|---|---|
| `install.py` | installs `template/` into a repo |
| `template/` | what gets installed. Its README explains each folder |
| `template/.harness/` | the agent-neutral machinery: `bin/` (scripts: `h`, and the `commands/` and `core/` packages with one folder per group, ADR-0006), `review/`, `schemas/`, `tests/`, and the two project-fact places, `config.toml` and `checklists/` |
| `template/.claude/` | Claude Code bindings: commands, read-only reviewer agents, skills, hooks |
| `template/work/` | what the loop produces, tracked: tickets, handoffs, retros, signals |
| `ci/` | the CI workflow `install.py` adds |
| `examples/stacks/` | filled configs, one per stack (not installed) |
| `examples/extras/` | optional, domain-specific add-ons (not installed) |
| `tests/` | this repo's own tests (`python3 -m unittest discover -s tests`) |
| `tools/` | this repo's own tools: `module_view.py` checks the layers of `template/.harness/bin/` (ADR-0005) and generates `docs/architecture.md` and `docs/architecture-implementation.md` |
| `docs/` | the ADRs, the architecture views (below), the evaluation rules and the version notes |
| `.github/` | the PR template with the harness-change checklist |

The installed harness's tests live in `template/.harness/tests/` and run with
`h selftest`.

### Architecture views

| View | File | Shows |
|---|---|---|
| Module | [docs/architecture.md](docs/architecture.md) (generated) | the layers and groups, and which module imports which |
| Runtime | [docs/architecture-runtime.md](docs/architecture-runtime.md) | the processes, stores and outside services when the harness runs |
| Implementation | [docs/architecture-implementation.md](docs/architecture-implementation.md) (generated) | this repository's tree, `bin/` as layer and group folders, what each test imports |
| Allocation | [docs/architecture-allocation.md](docs/architecture-allocation.md) | what an install puts where and who owns it; where each process runs |

## Optional parts

- **Review mode** (`[review] mode`): the cross-family review is six independent lens sessions
  plus an organiser that may only group their findings (`lenses`, the default, needs node), or
  one reviewer session (`single`). `h review canary` measures the lenses on planted defects.
- **Arbiter** (`[review.arbiter]`, off by default): a second opinion from another model,
  attached to each question for the human. Advice only: the human always answers.
- **Parallel harness work** (`[worktree]`): retro work runs in its own worktree beside an armed
  ticket. treehouse is supported, with `git worktree` as the fallback.
- **Fleet** (`/fleet`, `[fleet]`, needs tmux): several `/ticket-run` workers at once, one per
  worktree and tmux window, under one lead session that relays their questions to the human and
  compacts them at the safe checkpoints. Workers run Opus 5.5 at medium effort by default, in
  slots inside the main checkout (so Claude Code already trusts them). It never merges.

## Trial and measures

The harness is tried on real projects before it changes again. `v1.0` is the version measured
first; pilots move to a new version only together, after a batch of changes and a new tag. The
measures come mostly from the signal store (`h signal summary --since`), plus cost, escaped
defects and wrong refusals kept by hand in each pilot's `work/friction.md`
([examples/friction.md](examples/friction.md)). Details: [docs/evaluation.md](docs/evaluation.md).

## Changing the harness

A change to `template/`, `install.py` or `tools/` is a **correction** or a **change**. It cites a
friction entry, a measure or a defect; comes with an ADR when it changes the structure; passes
`module_view --check` and the tests; and states which measure it should move. A change also gets
a full benchmark run. The rules: [docs/evaluation.md](docs/evaluation.md), sections 4–5; the
checklist: [.github/pull_request_template.md](.github/pull_request_template.md). Version notes:
`docs/versions/`.

## Status

| Part | State |
|---|---|
| Per-ticket loop and gates | done |
| Cross-family review | done |
| Six-lens review, canary, arbiter | done |
| Fleet | done |
| Installer | done |
| `/harness-retro` and `/harness-triage` | done |

**Third-party code.** `template/.claude/skills/pr-review/` is a third-party skill. It was
supplied by the maintainer, vendored and generalised as the six-lens review. It carries no
upstream licence file.

`private/` is gitignored and must never be committed or published.
