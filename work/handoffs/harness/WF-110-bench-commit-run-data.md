# WF-110: Benchmark: commit a run's relevant data through its own PR

## Consumer Summary
- **A run needs a label**: `git config bench.machine <label>` once, or `$BENCH_MACHINE`, or `--machine`. One that holds the username, the host name, the home path or a token is refused, at every level.
- **A quick or full run ends with its own PR**: branch `bench/results-<run id>` on `origin`, files in `docs/benchmarks/<run id>/`. `--local` keeps the run here; `python3 bench/publish.py <run folder>` commits it later. Without a PR the branch stays and the command is printed.
- **`bench/publish.py`**: `send(run_dir, root=, environ=, gh=, pr=None, commit=True) -> 0 | 1 | 2`, the one way out of a run's data, the `--pr` comment too. `ab` writes with its file names (`REPORT`, `MANIFEST`, `NOISE`, `VALIDATION`) and `manifest(…)`.
- **`bench/scan.py`**: `of(environ).find(bytes)` → the kinds of hit. Any new file that leaves the machine goes through it.
- **Shared helpers**: `floor.read_bytes`, `floor.as_object`, `floor.entry`; `known_bad.entry`, `known_bad.RUN`. Tests: `bench_commit_support.py`; every test's run is `--local` by default (`argv(…, local=False)` to commit), on a faked account and host.
- **Gotchas**: a new fixed word of the report or the records goes in `ab.WORDS` (a test finds one that is missing), so that a user called like it is refused before the trials are paid for. The stored floors' key changed with `floor.py`.

## Context
Issue #110 (label `security`). PRD `work/prd/91-benchmark-v0.md`: FR-91-21, FR-91-22, NFR-91-03, NFR-91-09. ADR-0007, "Relevant data is committed".
Depends on WF-100 and WF-101 (merged). Comments on the issue: the scan must see base64, UTF-16 and a token split over lines (WF-100 FU-4); `bench/results/` is ignored as a whole (WF-101 FU-4);
the run should keep its whole floor entry (WF-103 FU-1); a validation is committed with the run that showed it (WF-106 FU-2).
Evidence: `evidence/WF-110/prototype.md`, `prototype-git.sh`, `prototype-scan.py`.

## Terms
- **The run**: a run of `bench/ab.py` at quick or full that wrote its report. **The run id** is its folder's name. A smoke run, and a run that was refused or ended without a report, has no data to commit.
- **The run's data**, under `docs/benchmarks/<run id>/` in the commit. Each is the file of the same name in the run folder:

| file | when | content |
|---|---|---|
| `report.md` | always | the report |
| `manifest.json` | always | see AC-06 |
| `a/records.jsonl`, `b/records.jsonl` | always | the trial records of the base and the head |
| `noise-floor.json` | always | the whole floor entry the run used, in the store's format: `key`, `computed_at`, `pairs`, `floor`; cached or computed, stored or not |
| `floor/a/records.jsonl`, `floor/b/records.jsonl` | the floor was computed in this run | the records of its trials |
| `validation.json` | this run validated the benchmark (WF-106) | its whole entry, stored or not |

- **The results branch**: `bench/results-<run id>`, one commit on the tip of the default branch of `origin`, fetched then. When `origin` cannot be reached, on the last known tip (`refs/remotes/origin/HEAD`, else `origin/main`), without a word: an older base changes nothing in the PR.
- **The PR**: title `bench: results of <run id>`; `gh pr create` without a repository or a base, so it goes to gh's default repository and its default branch; the head is `<owner of origin>:<branch>`, so from a fork it is the fork's.
  When `origin`'s configured address is not a GitHub URL (an owner's own shorthand such as `gh:me/x` is none), the head is the branch alone. Its text is exactly:
  ```
  The data of the benchmark run `<run id>` (NFR-91-03), scanned for credentials, the home path, the username and the host name (NFR-91-09).

  - Base: `<ref>` (<sha7>)
  - Head: `<ref>` (<sha7>)
  - Level <level>, model <model>, machine <label>

  <the report's first line>
  ```
- **The commit**: message `bench: results of <run id>`, author and committer always `workflow-bench <bench@localhost>`, so neither the machine's git identity nor the name git derives from the username and the host gets in, and none needs to be set. Its dates are in UTC: they do not say where the machine is.
- **The scan** (NFR-91-09) reads each file once, and the same bytes are what is committed. It comes before any git command that writes, and before the `--pr` comment: nothing with a hit leaves the machine. A hit is:
  - the value of a credential variable of the run's environment (`scrub.SECRET_VARS`);
  - a known token format: `sk-ant-` and 20 or more of `[A-Za-z0-9_-]` (`scrub.TOKEN_FORMATS`); `sk-proj-`, `sk-svcacct-` or `sk-admin-` and 20 or more of the same; `sk-` and 40 or more letters and digits; `ghp_`, `gho_`, `ghu_`, `ghs_` or `ghr_` and 36 or more
    letters and digits; `github_pat_` and 22 or more of `[A-Za-z0-9_]`; `AKIA` or `ASIA` and 16 of `[A-Z0-9]`; `-----BEGIN … PRIVATE KEY-----`. All but `sk-ant-` and the key's header only where no letter or digit stands before;
  - the home path (of `$HOME` and of the user's account entry);
  - the OS username (of the account entry, `$USER` and `$LOGNAME`), as a whole word in any case;
  - the host name, as a whole word in any case, with and without its domain (`localhost` is not one): added by this ticket, FR-91-22 says the label is never the host name.

  A whole word has no ASCII letter or digit on either side; `_`, `-`, `.` and `/` end a word. The home path ends the same way, so `/home/al` is not in `/home/alice`.
  **Split text**: any spaces, line breaks and their JSON escapes may stand between two characters of what is looked for, but for the username and the host name, which are looked for unsplit. They are not taken out first, so what stands before and after is judged on the text as it is: `key`, a line break, `AKIA…` split in two is a hit, and so is `/home/`, a line break, `al is`. One function reads all of these, `scan.identity(environ)`, from
  `environ`, `pwd.getpwuid` and `socket.gethostname`; every test fakes the last two.
  **Limits**: a token changed since the run is found only by its format. One that a hostile agent writes in another form (hex, reversed) is not found; its container could send it out directly anyway. A short `sk-ant-` followed by plain words, or `/home/al`, a line break and `ice`, is a hit: a false alarm, accepted.
  The `--pr` comment is posted from the scanned bytes too (review F-01; the plan had accepted that gh read the file again).
  Each is looked for in the bytes as they are, JSON-unescaped, as UTF-16, split, with percent-encoding and a terminal's colours undone, and (but for the username and the host name) in base64. JSON's escapes are undone up to six times. The PR's text is scanned too.
- **The label**: `--machine`, else `$BENCH_MACHINE`, else `git config --local bench.machine` (in `.git/config`, so not tracked; a global setting does not count).

## Acceptance criteria (approved 2026-12-14, pause 0fa7690445fd, option A)
Proof routes: none, `[runtime]` is not configured here. No AC needs a model, money or the network: `origin` is a bare repository on disk and gh is a fake. Seams: `ab.main(argv, root=, environ=)` and `publish.main(argv, root=, environ=)`.

### AC-01: A run's data arrives on its own branch and PR
Given a finished run
When its data is committed
Then the branch `bench/results-<run id>` on `origin` is the remote's default branch plus one commit that adds exactly the run's data, and a PR is open for it

Seam: `ab.main`, without any extra flag. After the scrub: the report's path is printed, the data is scanned, the `--pr` comment is posted, the data is committed. Rows:
| run | files of the commit |
|---|---|
| cached floor | `report.md`, `manifest.json`, `a/…`, `b/…`, `noise-floor.json` |
| floor computed in the run | those and `floor/a/…`, `floor/b/…` |
| a variant run that validates | those and `validation.json`, equal to the stored entry |
| a run the cap cut short, or with no comparable pair (its records files are empty) | as the first |
- The bytes of each committed file are the run folder's, and `noise-floor.json` loads as a stored floor under its key when it was stored.
- `origin`'s default branch has moved since the last fetch: the parent is the new tip. `origin`'s default branch is not called `main`: it is still the parent.
- gh gets one `pr create`, with the title, the text and the head above, and neither `--repo` nor `--base`. `origin` `https://github.com/me/x.git`, `git@github.com:me/x.git`, `ssh://git@github.com/me/x`: the head is `me:<branch>`; a path on disk: `<branch>`. `https://user:secret@github.com/me/x`: `me:<branch>`, and the secret is in no output.
- The commit's message, author and committer (`git log` on `origin`), also with a git identity configured that holds the username, and with none.
- The committed bytes are the scanned ones: a git that rewrites `report.md` at the step's first git call changes nothing in the commit.
- The PR's address, as gh prints it, is printed, and the exit code is 0.
- No process of this step gets a credential variable, its stdin is closed, and git never asks for a password (`GIT_TERMINAL_PROMPT=0`).

### AC-02: The measured PR's branch is untouched
Given a run with `--pr` from a checkout on the measured branch, with a staged, an unstaged and an untracked change
When its data is committed
Then that branch, every other branch here and on `origin`, HEAD, the index and the working tree are as before

Seam: `ab.main`. Compared from outside, with real git: every ref but the results branch and `refs/remotes/**`, `git status --porcelain`, the bytes of the index file (read first, since `git status` may refresh it), of `.git/config`, of `FETCH_HEAD` and of the changed files.

### AC-03: A token value stops the commit
Given a file of the run's data that contains a token value of the run
When the commit is attempted
Then nothing is committed and the file is named

Seam: `publish.main([run folder])`, on a finished run's folder with the value planted after its scrub. One row per form: raw, JSON-escaped, base64 (its three alignments, the URL alphabet, no padding), UTF-16 in both orders, split over lines, split inside a JSON string.
One row per file of the run's data (raw), and one per variable of `SECRET_VARS`.
**Nothing is committed** means: no branch and no ref here or on `origin`, no object added here (the object count is the same), no push and no `gh pr create`. The exit code is 2, the message names the file and the kind of hit and never repeats the value, and the run folder is unchanged.
Also through `ab.main --pr`: the value in base64 in the message of an `AgentTimeoutError` (that trial is a result, so it is recorded), which the scrub does not see; and one in `report.md`, through a base ref named so with `--local`. No comment is posted in either. The exit code stays 0, since the report is written, and the reason is on stderr.
With `--local` and `--pr` only the report is scanned, since nothing else leaves.
A `publish.main` without the credential of the run's auth mode in its environment is refused: the scan would not know what to look for.

### AC-04: A known token format stops the commit
Given a file with a string in a known token format
When the commit is attempted
Then nothing is committed and the file is named

Seam and *Then* as AC-03. One row per format of the terms; an Anthropic one also in base64 and in UTF-16; an Anthropic, an OpenAI and an AWS one split over lines right after a word. No hit: `"sk-ant-abc"` closed by its quote in a JSON string, a 64-digit hash, a commit's hash, `task-` followed by 40 letters.

### AC-05: A home path, the username or the host name stops the commit
Given a file containing the home path, the OS username or the host name
When the commit is attempted
Then nothing is committed and the file is named

Seam and *Then* as AC-03. Rows: the home path raw, with `\/`, in UTF-16, in base64, and split over lines with a word after it; the username alone, as a folder of another path, in another case, in UTF-16, right after `\n` inside a JSON string; the host name, right after such a `\n`, alone, with its domain, in another case, in UTF-16.
No hit: the username or the host name inside a longer word, or spread over two words (`run cap` for `runcap`); a longer name that starts with the home path; a home of `/`; a host called `localhost`. Clean data of the same kind is committed, as AC-01 shows.

### AC-06: The manifest names the machine by its label
Given a run
When its manifest is written
Then it holds the machine label and no host name

Seam: `ab.main`. The whole object is compared (full commit hashes, the caps as numbers, the dates in `floor.DATE`'s format and not equal in the test):
`{"run", "base": {"ref", "commit"}, "head": {"ref", "commit", "variant", "patch"}, "level", "model", "trial_cap", "run_cap", "auth", "harbor_version", "machine", "noise_floor", "started", "ended"}`.
`variant` and `patch` are null for a ref. `noise_floor` is the report's words on where the floor comes from. `started` and `ended` are UTC, taken when the run folder is made and after the last trial. The host name, faked to a word of its own, is in none of the committed files.

### AC-07: No label, no run
Given a machine with no label set
When a run starts
Then it is refused, naming the missing label

Seam: `ab.main`. Exit 2 before Docker or Harbor is asked; no run folder. The message gives the command that sets one. At every level, smoke too (FR-91-22: "every run").
| label | result |
|---|---|
| none of the three; each of them empty or blank | refused |
| from the flag, the variable, git config; two or three set | runs; the flag wins, then the variable |
| set only in git's global configuration | refused |
| any hit of the scan: it is or holds the host name, the username, the home path, a token value or a token format | refused, naming the kind and not repeating the label |
| more than 40 characters, or a line break or another character that does not print | refused |

The other words a run is known to commit are scanned there too: the refs, the variant, the task names, the model, and the fixed words of the manifest, the records, the report and the PR's text. A hit is refused (a branch named after the user, or a username such as `base`), since the data could not be
committed after the trials are paid for; the message says that `--local` runs anyway. Not checked at smoke or with `--local`, which commit nothing.
The list is proved by a derived test: each whole word that the committed files and the PR's text of two runs share, for a pair of clean runs and a pair that is capped, has an error and validates (the two of a pair differ in refs, label, numbers, task hashes, Harbor version and harness tree), faked as the username, is refused before Docker is asked. Limit: words that only a trial brings, such as Harbor's error messages, are not known then.

### AC-08: A PR that cannot be opened keeps the branch
Given that the PR cannot be opened
When the commit step ends
Then the branch is kept locally and the command to push it and open the PR is printed

Seam: both. Rows: `origin` cannot be reached (then also the fallback base); the push is refused; gh fails; gh is missing; gh or git does not answer in `publish.TIMEOUT` (120 s; a test shortens it).
The printed command, run by a shell from the repository's root once the cause is gone, does what the step left out (checked by running it). The exit code is 0 from `ab.main` and 1 from `publish.main`. What gh or git wrote is not repeated, only its exit code. The checkout's own `pre-push` hook runs as for any push, and one that fails is a refused push.
A row where the commit itself cannot be made (a git command fails before the branch exists): no branch, the reason on stderr, and the printed command is `python3 bench/publish.py <run folder>`; the test compares its text and calls `publish.main` with its arguments, since a shell would run it in this checkout. Exit 0 and 1 as above.
A row with a ref name that holds a quote, `;` and `$(…)`: the printed command, run by a shell, gives gh the exact text and runs nothing else (the `$(…)` would leave a file).

### AC-09: A run can stay local, and be committed later
Given a run with `--local`
When it ends
Then nothing is committed, and `python3 bench/publish.py <run folder>` does it later

Seams: `ab.main --local`, then `publish.main([run folder, "--gh", …])`: the same commit and PR as AC-01. Rows that commit nothing: `--local`; smoke; a run that exits 1 or 2; Ctrl-C during a trial; a scrub that raises.
`publish.main` refuses, with exit 2 and the reason: a folder whose name is not a run's (`known_bad`'s pattern), or that misses one of the files that are always there, or has one side of `floor/` and not the other; a manifest that is not one (its `run` is not the folder's name, its `auth` is no mode); a file of the data that is a link or not a regular file; a results branch that exists here or on `origin`; no base to build on.

## allowed_paths (approved)
- `bench/scan.py` (new): what a hit is. `bench/publish.py` (new): the files, the commit, the push and the PR
- `bench/ab.py`: the manifest, the floor and validation files in the run folder, the label, `--local`, the last step
- `bench/floor.py`: its entry as a function; the two new modules act in no trial, so they are not in the floor's key. `bench/known_bad.py`: its entry as a function
- `tests/test_bench_commit_ac*.py`, `tests/bench_commit_support.py` (new)
- `tests/bench_ab_support.py`: the test world has a label and its runs are `--local`; its `run` fakes the account and the host name, so no test of any ticket reads the real ones
- `tests/test_bench_floor_ac01.py`, `tests/test_bench_bad_ac05.py`: a token in the machine label was only kept out of the store; now the run is refused. The store's own check is tested through a task's hash
- `tests/test_bench_floor_ac03.py`: pins which modules are outside the floor's key
- `tests/test_bench_budget_ac09.py`, `tests/test_bench_real_ac07.py`: their first lines give the command a person runs by hand: it gets `--local`
- `tests/test_bench_ab_ac08.py`: it builds its own command line, once with this repository as `root`: it needs `--local` and a label
- `work/prd/91-benchmark-v0.md`: NFR-91-03 (the floor's trial records, the validation), NFR-91-09 (the host name), where the label is set
- `tools/module_view.py`, `docs/architecture-implementation.md`: the `bench/` row names the new modules (the second is generated)

## Scope sweep
- `unlabelled`, the default label: pinned in 4 files under `tests/`. The test world sets `BENCH_MACHINE=unlabelled`, so they stay as they are.
- `tool_records(w, "gh")` counted by `test_bench_ab_ac05.py` and `_ac06.py`: unchanged, since those runs are `--local`.
- `NOT_SETUP` and `floor.setup`: `test_bench_floor_ac03.py`.
- The run folder's content: `run_dirs` and `the_run` list the results folder, not what is in a run. `test_bench_ab_ac05.py` walks it for credentials: the new files are written before the scrub.
- `test_bench_ab_ac08.py`'s first test is the only one that runs the command with this repository as `root`. It must never push: `--local`, checked by a test that no gh and no `git push` ran, with a fake gh on its command line, since the world's PATH has fakes of git and tar only.
- `plant()` in `bench_ab_support.py` reads the command line as pairs of a flag and a value: a bare `--local` would shift them, so it learns flags without a value.
- `test_bench_floor_ac01.py`'s token as the base's name runs because the shared command line is `--local`.
- An edit of `floor.py` or `known_bad.py` changes the key of every stored floor, which costs a new one per base. None is stored today.
- `.gitignore` ignores `bench/results/`; `docs/benchmarks/` is not ignored.
- `.harness/checklists/scope-sweep.md`: no item.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-100 (records, scrub), WF-101 (ab) | internal code | ticket | on origin/main | proceed |
| git ≥ 2.29 (`--no-write-fetch-head`), gh | host tools | — | 2.43.0, 2.94.0 | proceed |
| `bench.machine` in this checkout's git config | config | AC-07 | not set | proceed + note: the owner chooses the label before the next run |

## Impact Analysis
- Touched: two new modules, `bench/scan.py` and `bench/publish.py`; `ab.py` (files of the run folder, the label, the last step); one function out of `floor.store` and one out of `known_bad.store`.
- Riskiest: something private is pushed. The scan reads each file once and the same bytes go into the commit; a hit, or anything it cannot read, stops before any git command that writes. Next: a test or an agent that opens a real PR by running the command; every test's command line is `--local` or has its own `origin` and gh.
- A push cannot be taken back. Once a results branch is pushed, deleting it does not remove it from GitHub's caches: so the scan comes first and the owner is named nowhere.
- Blast radius: the benchmark only. `template/`, `install.py` and CI are untouched. Who runs the benchmark must now set a label once, and gets a PR per run.
- No dependency was found that the ticket does not declare.

## Plan
Structural: two new modules. Imports, downwards and without a cycle: `ab` → `publish` → `scan` → `scrub`; `publish` → `known_bad` (the run folder's name pattern) → `floor`. Neither new module acts in a trial, so both join `floor.NOT_SETUP`.
`publish` knows git, gh and which files are a run's data, and nothing of how a run is made; `ab` writes the files and the manifest. `scan` knows what a hit is, and nothing of files, git or the run.

### Before AC-01 (no change of behaviour)
- [x] `floor.entry(key, floor) -> bytes` out of `floor.store`; `known_bad.entry(key, validation) -> bytes` out of `known_bad.store`; `known_bad._RUN` becomes `RUN`.
- [x] `tests/bench_ab_support.py`: the world's label, `--local`, `plant()` with flags that have no value, the fakes of the account and the host in `run`.
### AC-01
- [x] `ab`: writes `manifest.json`, `noise-floor.json` and `validation.json` in the run folder before the scrub (so a credential in them is redacted as everywhere). `_status` and `_noise` hand back what they know.
- [x] `publish.files(run folder) -> {name: bytes}`: the files that are there, read without following a link. `publish.commit(...)`: fetch the remote's default branch with no FETCH_HEAD and into no lasting ref, `hash-object -w --stdin` of the scanned bytes, a temporary index, `commit-tree` with the fixed identity,
  `update-ref` that refuses an existing branch. `publish.open_pr(...)`: the push and gh. All through one `_call` with `scrub.without_secrets`, a closed stdin, `GIT_TERMINAL_PROMPT=0` and `TIMEOUT`.
- [x] A git that rewrites `report.md` changes nothing in the commit. `tests/test_bench_commit_ac01.py`, `tests/bench_commit_support.py` (a bare `origin`, isolated git configuration, a gh that answers, fails or hangs, a git shim).
### AC-02
- [x] Nothing beyond AC-01's plumbing; the test compares refs, index, config, FETCH_HEAD and files from outside. The temporary base ref is gone at the end, also after a failure.
### AC-03, AC-04, AC-05
- [x] `scan.identity(environ) -> Identity(homes, users, hosts)`; `scan.Scanner(secrets, identity).find(data) -> tuple of kinds`. Needles are regular expressions that let spaces, line breaks and their JSON escapes stand between two characters, with the boundary on the text as it is.
  Views: the bytes, JSON-unescaped, without NUL bytes (UTF-16), and every base64 run decoded at its four offsets, its tail padded (the prototype missed that).
- [x] `publish` scans all files and the PR's text before the first git command that writes; `ab` scans before the `--pr` comment. The message has the file and the kind. One test file per AC.
### AC-06
- [x] `publish.manifest(...)`'s keys in one place, written by `ab`, checked by `publish.main`. `started` is the run folder's time.
### AC-07
- [x] `ab._label(args, root, environ)`: the flag, the variable, `git config --local`; then the scan. First in the preflight, before the caps' and the suite's checks cost anything.
- [x] `ab`: the words a run is known to commit, scanned in the preflight unless smoke or `--local`; the fixed ones are one constant, proved by the derived test.
### AC-08
- [x] The branch stays; the commands are printed with `shlex.quote`. Each failure's message has the exit code and nothing of the output.
### AC-09
- [x] `--local`; `publish.main([run folder, --gh])`, its refusals, and the credential it asks for.
- [x] PRD NFR-91-03, NFR-91-09, FR-91-22 as the terms say; `tools/module_view.py`'s `bench/` row and its generated page; the two docstrings that give a command get `--local`.

### After the architecture review (APPROVE, ten minor notes, all taken but as said)
- `publish.send(run folder, …)` is the one entry: it reads the files once, scans them, checks the manifest and the credential, scans the PR's text, comments (`--pr`), commits, pushes, opens the PR. `ab.main` and `publish.main` both call only it. The comment moves there from `ab._post`, so every outward call has one wrapper, with stdin closed.
- `floor.read_bytes(path, limit)` out of `floor.read_object`: the bounded read that follows no link. `publish` reads up to 8 MiB a file; a larger one is refused.
- `scan` applies `scrub.TOKEN_FORMATS` itself and adds the split form; a test holds that both agree.
- The preflight's fixed words come from their owners where these expose them (`record.MEASURES`, `record.ERRORS`, `publish`'s manifest keys and PR text); a literal holds the rest.
- The files' names are constants of `publish`, which `ab` writes with. The import of `known_bad` is for the run folder's name pattern alone.
- `publish` drops the git variables that name a repository, an index or an object store (`GIT_DIR` and the like), with a row. The push names one refspec, without tags. No temporary ref: `ls-remote` names the tip, then it is fetched.
- The run folder's new files are written after the report; when one cannot be, the report stays and the commit is refused for the missing file.
- PRD NFR-91-07 gains git 2.29 and gh; `tools/module_view.py`'s `docs/` row gains `docs/benchmarks/`.
- ADR-0007's list of what is committed and scanned is behind: a foundation path, so a follow-up.

## Progress
All nine ACs are green and committed: 4feb11c (failing tests), 4603291 (AC-01, which also holds the scan and what AC-02 to AC-06, AC-08 and AC-09 needed), 86b3149 (AC-07), f5e9eb4 (PRD and module view), 629091d (three rows from the deliberate breaks), abe5fcd (the corrections of the three G2 reviews) and e49bd98 (the printed command, `GH_REPO`).

## Current state
Done. PR #144 merged as 975c030 at e49bd98, before the review corrections were pushed; follow-up PR #145 merged as ed9888e with them (e407891 F-02, 194f26a F-01, the owner's option A, pause 0f61b0a795b9). Gates at 194f26a with real Docker trials: G0 0, G0-scope 0, G0b GREEN (665 tests, 4 skipped; selftest 471 OK; a first run lost the network, the rerun was green), G2 GREEN; CI on #145: selftest and smoke pass. Merge pause f9fb0fd478b7 resolved (merged); `h review finalize` set done.
The reviewers saw e49bd98 only; the corrections were judged by the implementer, not re-reviewed.

## Next steps
None for this ticket. Before the next benchmark run, set `git config bench.machine <name>`. Follow-ups FU-1..4 are filed (#107, #129, #124).

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | Architecture review, plan and G2: ADR-0007's list of what is committed and scanned is behind the PRD (the validation, the floor's records, the username, the host name); a foundation path | `comment_on #107` | #107 |
| FU-2 | Security review, G2: `record.py` takes any text as `harness_tree`, and Harbor's whole message as `error`; both are committed now | `comment_on #129` | #129 |
| FU-3 | Architecture review, G2: `harness_trial.resolve` follows an inherited `GIT_DIR` to another repository | `comment_on #129` | #129 |
| FU-4 | This run: the guard refused a write to the session's own scratchpad. It expects `<base>/<project>/<session>/scratchpad`; Claude Code 2.1.345 gave `<base>/s/<number>/scratchpad` | `comment_on #124` | #124 |

## Agent Outputs

### 2026-12-14T17:10:46+00:00 — tdd-reviewer <!-- agent-json:21bb62c851 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "'gh gets one pr create with the title, the text and the head above': the Terms define the title and the head, but never the text. The commit message is not defined either. Neither can be asserted.",
        "The commit's author and committer name and email are a published channel that the draft neither specifies nor scans. With no user.email configured, git may derive <OS username>@<host name>; a configured user.name may contain the username. This goes against the purpose of NFR-91-09 and FR-91-22. It also decides whether the test passes on a CI machine with no git identity.",
        "'The same bytes are what is committed' (Terms, The scan) is a security claim with no row. An implementation that scans and then reads the file again for hash-object would pass every row as written."
      ],
      "suggested_fix": "State the exact PR body and commit message. State the identity, for example a fixed neutral name and email for author and committer, or the configured one after a scan with a defined refusal. Assert it with `git log --format='%an %ae %cn %ce %B'` on origin, with a row for no git identity configured. Add a row where a git shim rewrites report.md at the step's first git call: the committed bytes are the scanned ones. Optional rows: origin as https://user:secret@github.com/me/x (head is me:<branch>, the secret is never printed); a run with no comparable pair (empty records files are still committed).",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [
        "`git status --porcelain` may itself rewrite the index, so a test that runs it before reading the index bytes compares its own side effect.",
        "The comparison omits .git/config (an upstream set by `push -u`) and FETCH_HEAD, which the prototype protects on purpose with --no-write-fetch-head.",
        "The fetch into refs/bench/base in evidence/WF-110/prototype-git.sh leaves a ref that this AC forbids. The AC catches it; the plan should say the ref is removed or never made."
      ],
      "suggested_fix": "Read the index bytes first, or run status with GIT_OPTIONAL_LOCKS=0. Add the bytes of .git/config and the presence and content of FETCH_HEAD to what is compared.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "publish.main is called later, with whatever credential is then in the environment. If the token was rotated since the run, the run's own value is not looked for. 'A token value of the run' is stronger than what can be checked.",
        "The ab.main row is reachable only with an exception that still counts as a result. record.failure turns the fake's default FakeError into an error, and that trial is left out of the records (bench/record.py:238-241). The row needs exception_type AgentTimeoutError or VerifierTimeoutError.",
        "The object-count assertion holds only if the scan comes before the fetch. The order should be stated."
      ],
      "suggested_fix": "State the limit: the scan knows the current values and the known formats, not a rotated value. State 'the scan comes before any git command that writes'. Name the exception type in the ab.main row.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "The no-hit row '`sk-ant-` followed by less than 20 characters' conflicts with the view that removes line breaks and spaces. In running text, 'sk-ant-abc' followed by ordinary words becomes a match of 20 or more characters once joined. The expected outcome depends on the surrounding text, which the row does not give.",
        "The formats are named by vendor only. No prefix or minimum length is given for OpenAI, GitHub or AWS, so the rows have no concrete values."
      ],
      "suggested_fix": "List each format's pattern in the Terms (prefixes and minimum lengths; evidence/WF-110/prototype-scan.py line 4 has candidates). Give the no-hit row its exact context, for example the short string closed by a quote inside a JSON string, and say whether a short prefix followed by prose is an accepted false alarm.",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "No source or seam is named for the OS username and the host name. `environ=` carries only HOME. Without a seam, the tests use the real account and machine, so their outcome depends on where they run.",
        "No behaviour is defined for a username or host name that is an ordinary word of the data. A machine whose user or host is called 'base', 'head', 'model' or 'bench' hits in every report or manifest, so no run could be committed, and this shows only after the trials are paid for.",
        "'As a whole word' has no boundary rule: is `_`, `-` or `.` next to the name a boundary?",
        "The Terms promise UTF-16 and JSON-unescaped views for the username and the host name, and any case for the host name. No row covers these, so deleting that code would leave the tests green.",
        "It is not stated whether a longer sibling of the home path (/home/al in /home/alice) is a hit."
      ],
      "suggested_fix": "Name the sources as patchable seams (for example one function in bench/scan.py returning the home paths, username and host names, or pwd.getpwuid and socket.gethostname) and require every test to fake them. Define the boundary characters. Decide the ordinary-word case, for example a preflight refusal when the run's fixed vocabulary already hits, and give it a row. Add rows: username in UTF-16, host name in another case and in UTF-16, the sibling home path.",
      "testable": false
    },
    {
      "ac": "AC-06",
      "issues": [
        "'The host name, faked to a word of its own' needs the seam that AC-05 lacks.",
        "The values' formats are not given: is `commit` the full hash, are the caps numbers, what is the date format?"
      ],
      "suggested_fix": "Use the AC-05 seam. Say: full commit hashes, caps as numbers, dates in floor.DATE's format, and distinct clock values for `started` and `ended` so that swapping them fails.",
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "The label table contradicts the scan. The label is refused when it IS the host name, but the scan hits the host name as a whole word anywhere. A label such as 'lab <host>' passes here, all trials are paid for, and the commit is then always refused because the label is in manifest.json and every record.",
        "`git config bench.machine` also reads the global and system configuration, while the Terms say '(local, not tracked)'. The expected result for a label set only globally is undefined, and the 'none of the three' row depends on the developer's own global configuration.",
        "The refusal of a ref whose name hits is 'unless the run is --local'. Smoke commits nothing either, and its result is not stated.",
        "Other text the caller chooses reaches the committed files and is not checked before the trials: task names from --tasks (in the records and the manifest's run data) and a variant's name."
      ],
      "suggested_fix": "One rule: a label is refused when the scan has a hit in it, including the host name as a word inside it, with a row for that. Say `git config --local` and add the row 'set only in the global configuration'. State smoke's result for a ref with a hit. Extend the early check to task names and the variant name, or state the accepted cost.",
      "testable": false
    },
    {
      "ac": "AC-08",
      "issues": [
        "`git push` runs the checkout's pre-push hook. Whether it runs is not stated; it can refuse, be slow or write to the working tree.",
        "The time-limit row needs a limit that a test can shorten.",
        "A commit that cannot be made at all (no git identity, a failing git command before the branch exists) is in no row, and there 'the branch is kept' cannot hold."
      ],
      "suggested_fix": "State whether hooks run on the push. Name the module constant for the time limit, as CHECK_TIMEOUT is in bench/ab.py:83. Add the row 'the commit itself fails': the report stays, the reason is on stderr, the exit codes are given, and the printed command is `python3 bench/publish.py <run folder>`.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "The seam `publish.main([run folder])` does not say how a test supplies gh. ab.main takes --gh; if publish.main has no such option and no stated PATH lookup in `environ`, a test calls the real gh.",
        "Rows that commit nothing omit a run ended by an exception or Ctrl-C, and a scrub that raises. The scrub one is a security guard: publishing after a failed scrub must not happen.",
        "A partial set of optional files is undefined: floor/a without floor/b.",
        "'No run folder' gives no name pattern, though the name becomes a branch name and a path in the commit."
      ],
      "suggested_fix": "Name `--gh` for publish.main. Add the rows: KeyboardInterrupt during a trial, scrub.scrub raising. Say one floor side without the other is refused. Require the run-folder name pattern (known_bad._RUN has it).",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "the commit's author, committer and message as a channel for the username and host name",
      "suggested_name": "test_the_commit_names_no_username_and_no_host",
      "target": "bench/publish.py: commit metadata (AC-01, AC-05)"
    },
    {
      "blocking": true,
      "missing": "a label that holds the host name as one word of several is refused before any trial",
      "suggested_name": "test_a_label_holding_the_host_name_is_refused",
      "target": "bench/ab.py: label check (AC-07)"
    },
    {
      "blocking": true,
      "missing": "a file changed between the scan and the commit",
      "suggested_name": "test_the_committed_bytes_are_the_scanned_bytes",
      "target": "bench/publish.py: scan then commit (AC-01, AC-03)"
    },
    {
      "blocking": true,
      "missing": "a username or host name that is an ordinary word of every report",
      "suggested_name": "test_a_username_that_is_a_word_of_the_report",
      "target": "bench/scan.py (AC-05)"
    },
    {
      "blocking": true,
      "missing": "a scrub that raises, and an interrupted run, commit nothing",
      "suggested_name": "test_a_failed_scrub_commits_nothing",
      "target": "bench/ab.py: last step (AC-09)"
    },
    {
      "blocking": false,
      "missing": "breakage the sweep does not name: plant() reads the command line as strict flag/value pairs from index 2. A bare --local placed before the extra arguments shifts every later pair, so --trial-cap, --model and --machine are lost, the planted floor gets another key, and runs that expect a cached floor compute one (test_bench_ab_ac01.py:75, test_bench_budget_ac02.py and _ac05.py through bench_budget_support.go). --local must come last, or plant() must parse flags. The file is already in allowed_paths.",
      "suggested_name": "none: a fixture change, to be listed in the sweep",
      "target": "tests/bench_ab_support.py:228 (plant)"
    },
    {
      "blocking": false,
      "missing": "both docstrings tell a person to run `bench/ab.py v1.0 ... --level quick` by hand. After this ticket that command needs a label and opens a PR. Neither file is in allowed_paths. The sweep lists them as tests that run against this repository, but they only read a finished run's folder and never call ab.main; test_bench_ab_ac08.py's first test is the only one that does.",
      "suggested_name": "none: add --local to the documented commands, or accept it in writing",
      "target": "tests/test_bench_budget_ac09.py:4 and tests/test_bench_real_ac07.py:3"
    },
    {
      "blocking": false,
      "missing": "both files are hashed by floor.setup() (NOT_SETUP at bench/floor.py:40 holds only ab.py and budget.py). Moving their entry into a function changes the key of every stored floor, so each paid floor is computed again. The draft does not state this cost.",
      "suggested_name": "none: state it in the ticket",
      "target": "bench/floor.py and bench/known_bad.py (allowed_paths)"
    },
    {
      "blocking": false,
      "missing": "the report is posted publicly before the scan, so a hit in report.md stops the commit when the same text is already in the PR comment. No AC says whether this is accepted.",
      "suggested_name": "test_a_report_with_a_hit_and_the_pr_comment",
      "target": "bench/ab.py: --pr comment before the scan (AC-01, AC-03)"
    },
    {
      "blocking": false,
      "missing": "a search finds 4 under tests/: bench_ab_support.py, bench_bad_support.py, test_bench_ab_ac01.py, test_bench_bad_ac03.py. The conclusion (the test world sets the label) holds. The other sweep lines checked out: the gh counts, NOT_SETUP in test_bench_floor_ac03.py:60, and the machine-label tokens in test_bench_floor_ac01.py:176 and test_bench_bad_ac05.py:104. test_bench_floor_ac01.py:186 (a token as the base's name) also depends on --local and should be listed.",
      "suggested_name": "none",
      "target": "Scope sweep: 'unlabelled' pinned in 5 test files"
    }
  ],
  "infrastructure": [
    {
      "notes": "No test or bench module reads them today. The production seam must be named in AC-05; the fake belongs in tests/bench_commit_support.py.",
      "requirement": "a fake for the username, home path and host name, used by every WF-110 test",
      "status": "MISSING"
    },
    {
      "notes": "make_repo in tests/bench_ab_support.py:75 has no remote and passes its identity per command only. Planned file: tests/bench_commit_support.py; isolate with GIT_CONFIG_GLOBAL and GIT_CONFIG_NOSYSTEM.",
      "requirement": "a world whose repository has a bare origin, a git identity, and git configuration isolated from the developer's global one",
      "status": "MISSING"
    },
    {
      "notes": "The fake at tests/bench_ab_support.py:176 logs argv and credential variables and copies --body-file, but prints nothing and has one exit code for every subcommand.",
      "requirement": "a fake gh that prints a PR address, records title, body and head, can fail or hang on `pr create` only, and shows whether stdin is closed",
      "status": "INCOMPLETE"
    },
    {
      "notes": "The PATH shim at tests/bench_ab_support.py:183 only logs and passes through.",
      "requirement": "a git shim that can fail, hang or change a file at a chosen subcommand",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_floor_support.py, tests/bench_bad_support.py (MEETS), tests/bench_budget_support.py",
      "requirement": "fake Harbor outcomes for a computed floor, a validating variant run and a run cut short by the cap",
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

### 2026-12-14T17:12:56+00:00 — tdd-reviewer <!-- agent-json:dd4d1621dc -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "First report closed: PR text, commit message, fixed identity and scanned bytes are all stated and have rows."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "First report closed: index read first, .git/config and FETCH_HEAD compared."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "First report closed: the scan order, the rotated-token limit and AgentTimeoutError are stated.",
        "Non-blocking: 'the same bytes are what is committed' covers the commit but not the comment. ab._post passes the report's path to gh (bench/ab.py:399), so gh reads the file again after the scan. 'Nothing with a hit leaves the machine' is not proven for that channel."
      ],
      "suggested_fix": "Say whether the comment is also made from the scanned bytes (for example from a private copy). If so, add a row where report.md changes after the scan.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "First report closed: exact patterns and the accepted false alarm are stated.",
        "New contradiction in the Terms. The `sk-` and AWS formats count only where no letter or digit stands before, and every format is also looked for with line breaks and spaces removed. With a token split over lines after a word ('key', newline, 'AKIA' and half the id, newline, the rest), the raw view misses the split and the joined view puts 'y' before 'AKIA', so nothing hits. The only split row is for the Anthropic format, so the tests would stay green.",
        "It is unclear whether 'the `sk-` ones' includes `sk-ant-`. scrub.TOKEN_FORMATS has no such limit (bench/scrub.py:28)."
      ],
      "suggested_fix": "State that the boundary is judged on the text before spaces and line breaks are removed. Add rows: an OpenAI and an AWS token split over lines after a word. Say that `sk-ant-` has no boundary.",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "First report closed: the seam, the boundary rule, the UTF-16 and case rows and the longer sibling path are stated.",
        "The same contradiction applies to the home path's new end rule: a home path split over lines and followed by a word ('/home/', newline, 'al is') joins to '/home/alis', which is no hit.",
        "Non-blocking: no row has the username or host name right after an escaped newline in a JSON string. In records.jsonl the raw byte before the name is then the letter 'n', so only the JSON-unescaped view finds it. Deleting that view for names leaves every listed row green."
      ],
      "suggested_fix": "Apply the AC-04 boundary rule here too, with a split home path row followed by a word. Add a row: the username, and the host name, right after `\\n` inside a JSON string.",
      "testable": false
    },
    {
      "ac": "AC-06",
      "issues": [
        "First report closed."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "First report closed for the label rule, the global setting, smoke, the task names and the variant.",
        "The words scanned before the trials are 'the fixed words of the manifest, the records and the report'. The PR's text is scanned as well (Terms) and is not in that list. It has fixed words of its own: 'data', 'home', 'host', 'path', 'credentials', 'scanned'. A username `data` or a host called `home` can pass the preflight and then stop every commit after the trials are paid for, which is the case this paragraph exists to prevent."
      ],
      "suggested_fix": "Add the PR's text to the list. Prove the list by a derived test, not by examples: take each whole word of a clean run's committed files and PR text that does not vary between runs, fake it as the username, and expect a refusal. State the words that cannot be known before the trials, such as Harbor's error messages, as a limit.",
      "testable": false
    },
    {
      "ac": "AC-08",
      "issues": [
        "First report closed: the hook, publish.TIMEOUT and the commit that cannot be made are stated.",
        "Non-blocking: 'run by a shell from the repository's root' cannot apply to the last row. The test repository has no bench/publish.py, the script takes its root from its own location, and a real process cannot have pwd and gethostname faked. Run from this checkout, it would act on the real origin.",
        "Non-blocking: the printed `gh pr create` carries a body with backticks and a ref name, and git allows `$(`, `;` and quotes in ref names. No row proves the quoting."
      ],
      "suggested_fix": "For the last row, compare the printed text and then call publish.main with its arguments; never run it in a shell. Add a row with a ref name holding a quote and `$(...)`: the printed command, run by a shell, gives gh the exact body and runs nothing else.",
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [
        "First report closed: --gh, Ctrl-C, the failed scrub, half a floor and the name pattern are stated."
      ],
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "an OpenAI token, an AWS token and a home path, each split over lines and next to a word, are missed by the scan as the Terms define it",
      "suggested_name": "test_a_split_token_after_a_word_is_a_hit",
      "target": "bench/scan.py: boundary in the joined view (Terms, AC-04, AC-05)"
    },
    {
      "blocking": true,
      "missing": "the PR text's fixed words are not in the preflight's list",
      "suggested_name": "test_every_fixed_word_of_a_clean_run_is_refused_as_a_username",
      "target": "bench/ab.py: preflight scan of known words (AC-07)"
    },
    {
      "blocking": false,
      "missing": "a name right after an escaped newline in a JSON string",
      "suggested_name": "test_a_username_after_an_escaped_newline",
      "target": "bench/scan.py: JSON-unescaped view for names (AC-05)"
    },
    {
      "blocking": false,
      "missing": "shell quoting of a hostile ref name and of the body's backticks",
      "suggested_name": "test_the_printed_command_quotes_a_hostile_ref",
      "target": "bench/publish.py: printed command (AC-08)"
    },
    {
      "blocking": false,
      "missing": "the report changed between the scan and the comment",
      "suggested_name": "test_the_posted_report_is_the_scanned_one",
      "target": "bench/ab.py: --pr comment (AC-03)"
    },
    {
      "blocking": false,
      "missing": "the label is now scanned in every run, and the report in every --pr run, so the older tests also read the real account and host unless the shared `run` fakes them. The Terms say every test fakes them, but the allowed_paths line and the sweep name only the label and --local for this file. `$USER`, `$LOGNAME` and `$HOME` come from os.environ there too (line 188).",
      "suggested_name": "none: a fixture change, to be listed in the sweep",
      "target": "tests/bench_ab_support.py: run (allowed_paths, sweep)"
    },
    {
      "blocking": false,
      "missing": "its command lines pass no --gh, and the world's PATH shim covers only git and tar (tests/bench_ab_support.py:183). A call of the real gh would not be logged, so the check would pass without proving anything. It needs a gh on the shim's PATH or --gh.",
      "suggested_name": "none: part of the planned test",
      "target": "tests/test_bench_ab_ac08.py: the planned check that no gh ran"
    }
  ],
  "infrastructure": [
    {
      "notes": "Not built yet, as expected at plan. The seam is now named (scan.identity). It belongs in the shared run of tests/bench_ab_support.py, so the older tests are covered, and is reused by tests/bench_commit_support.py.",
      "requirement": "a fake for pwd.getpwuid, socket.gethostname, $USER, $LOGNAME and $HOME",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Planned in tests/bench_commit_support.py, which is in allowed_paths. Isolate with GIT_CONFIG_GLOBAL and GIT_CONFIG_NOSYSTEM.",
      "requirement": "a world with a bare origin and isolated git configuration",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Extends the fakes at tests/bench_ab_support.py:176 and :183. Planned files are in allowed_paths.",
      "requirement": "a fake gh that prints an address, records its arguments and can fail or hang on `pr create`; a git shim that can fail, hang or rewrite a file at a chosen subcommand",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_floor_support.py, tests/bench_bad_support.py, tests/bench_budget_support.py. The sweep's claim that no floor is stored today is true for the default folder bench/results/floors.",
      "requirement": "fake Harbor outcomes for a computed floor, a validating variant run and a run cut short by the cap",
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

### 2026-12-14T17:13:52+00:00 — tdd-reviewer <!-- agent-json:abddeac6e8 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "The --pr comment's second read is now a written limit, and the Terms say the commit has no such gap. That is consistent with the rows. Whether to accept it is the owner's decision at the approval."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Closed: boundaries are judged on the text as it is, `sk-ant-` has none, and three split rows prove it."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Closed: the split home path and the name after an escaped newline have rows.",
        "Non-blocking: the Terms let spaces stand between the characters of anything looked for, names included. A username such as `runcap` then hits 'run cap', and a two-letter one hits two single letters side by side. The limits list this false alarm only for `sk-ant-` and the home path, and no row covers a split name."
      ],
      "suggested_fix": "Say whether the username and the host name are looked for split. If not, add a no-hit row ('run cap' for `runcap`). If so, add it to the accepted false alarms and make the preflight scan the fixed text in its context, not word by word.",
      "testable": true
    },
    {
      "ac": "AC-06",
      "issues": [],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-07",
      "issues": [
        "Closed: the PR's fixed words are in the list and a derived test proves it.",
        "Non-blocking: two clean runs share only the words of a clean run. Fixed words that appear only in other outcomes escape the proof: the sections 'Capped trials', 'Errors' and 'Not started', the validated first line, and the keys of validation.json.",
        "Non-blocking: the two runs also share values that are not fixed words unless the test varies them: the fake Harbor's task hashes, its version, and the harness tree it reads from this checkout (tests/fake_harbor.py:85). The test would then demand a refusal for words the preflight cannot know."
      ],
      "suggested_fix": "Derive the words from two pairs of runs: a clean pair, and a pair that is capped, has an error and validates. Give the two runs of a pair different task hashes, Harbor versions and harness trees.",
      "testable": true
    },
    {
      "ac": "AC-08",
      "issues": [
        "Closed: the last row compares text and calls publish.main, and the hostile ref row proves the quoting. For 'runs nothing else' to be observable, the ref's `$(...)` must have a visible effect. A ref name cannot hold a space, so the command needs `${IFS}` or similar."
      ],
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-09",
      "issues": [],
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "the result for a username whose letters appear with spaces between them",
      "suggested_name": "test_a_username_spread_over_two_words",
      "target": "bench/scan.py: names and split text (Terms, AC-05)"
    },
    {
      "blocking": false,
      "missing": "words that only a capped, failed or validated run writes",
      "suggested_name": "test_the_fixed_words_of_a_capped_and_a_validated_run",
      "target": "bench/ab.py: the preflight's fixed words (AC-07)"
    }
  ],
  "infrastructure": [
    {
      "notes": "To be built at RED; now named in allowed_paths for tests/bench_ab_support.py. The three variables come from os.environ at line 188, so the world's environment must set them too.",
      "requirement": "a fake for the account, the host name, $USER, $LOGNAME and $HOME in the shared `run`",
      "status": "INCOMPLETE"
    },
    {
      "notes": "To be built at RED in tests/bench_commit_support.py. Isolate with GIT_CONFIG_GLOBAL and GIT_CONFIG_NOSYSTEM.",
      "requirement": "a world with a bare origin and isolated git configuration",
      "status": "INCOMPLETE"
    },
    {
      "notes": "To be built at RED from the fakes at tests/bench_ab_support.py:176 and :183.",
      "requirement": "a fake gh that prints an address, records its arguments and can fail or hang on `pr create`; a git shim that can fail, hang or rewrite a file at a chosen subcommand",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/bench_floor_support.py, tests/bench_bad_support.py, tests/bench_budget_support.py",
      "requirement": "fake Harbor outcomes for a computed floor, a validating variant run and a run cut short by the cap",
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

### 2026-12-14T17:18:40+00:00 — architecture-reviewer <!-- agent-json:f3fd67cbdd -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "review-focus R-01 (ADR-0005 layers) is not reached: the plan touches nothing under template/.harness/bin.",
    "review-focus R-03 is not reached: no hook, guard tier or scope rule changes.",
    "review-focus R-02: the scan covers credentials, the home path, the username and the host name. It does not look for names that R-02 protects. The PR text and the manifest carry the refs the owner types, so a ref that names such a project would be committed.",
    "The scan before any writing git command, one read for scan and commit, and the fixed commit identity fit NFR-91-02 and NFR-91-09. The second read of the report by gh for the `--pr` comment is a written limit.",
    "Scope: every file the plan names is in the ticket's allowed_paths."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "The plan lists `publish.files`, `publish.commit` and `publish.open_pr` as separate functions. Two callers need the full sequence: `ab.main` as its last step and `publish.main`. Line 212 says `publish` scans before the first writing git command, but no single function is named that owns read, scan, commit, push and PR. As written, the rule 'nothing with a hit leaves the machine' could depend on each caller using the right order, and `commit` would accept unscanned bytes.",
      "location": "work/handoffs/harness/WF-110-bench-commit-run-data.md:204",
      "remediation": "Name one entry in `publish` that takes the run folder and runs the whole sequence on one set of bytes, reading the manifest for the PR text from those same bytes. `ab.main` and `publish.main` both call only that entry and differ only in exit codes and refusals. Keep the steps private to the module.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The plan's `publish.files` 'read without following a link' (handoff line 204) would be a fourth link-safe reader in `bench/`. The existing ones are `floor.read_object` (bench/floor.py:121-144), `record._read` (bench/record.py:102-120) and the open inside `scrub._scrub` (bench/scrub.py:137-142). None returns raw bytes, so none can be reused as it is, and the plan does not mention them. `publish.main` also needs a checked JSON-object read for the manifest, which `floor.read_object` already does, but from a path and not from bytes already read.",
      "location": "bench/floor.py:121",
      "remediation": "`floor.py` is already in allowed_paths and its key changes in this ticket anyway. Split `floor.read_object` into a bounded, no-follow, regular-file byte read and the JSON check on top of it. `publish` uses the first for every file and the second on the manifest's scanned bytes. State the size limit for `records.jsonl`, because `floor.MAX_READ` is 1 MiB, and refuse a larger file instead of truncating it.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "`scrub` is the declared owner of the credential definitions, and its docstring (bench/scrub.py:13) says the pre-commit scan reuses them. `TOKEN_FORMATS` is one compiled pattern. The plan's needles need optional gaps between every two characters (handoff line 210), which cannot be derived from a compiled pattern, so `scan` will restate the `sk-ant-` format. `bench/scrub.py` is not in allowed_paths. A format later added or changed in `scrub` would then not reach the scan, or not in its split form.",
      "location": "bench/scrub.py:28",
      "remediation": "Choose one and write it in the plan. Either `scan` always applies `scrub.TOKEN_FORMATS` itself on its unsplit views and adds its own split form, with a test that both agree on the Anthropic format. Or `scrub` exposes the format's parts (prefix, characters, minimum length) and both modules build from them, which needs a scope amendment for `bench/scrub.py`.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The preflight's fixed words are planned as one constant in `ab`. Those words belong to other modules: `record.MEASURES` and `record.ERRORS` (bench/record.py:51, :64), the table text of `compare.render` (bench/compare.py:208-224), `known_bad.status` (bench/known_bad.py:145-156), and the manifest keys and PR text, which the plan gives to `publish`. A hand-kept copy in `ab` has to follow edits in four other modules. The derived test limits the risk, but only for the outcomes its two pairs of runs produce.",
      "location": "work/handoffs/harness/WF-110-bench-commit-run-data.md:217",
      "remediation": "Build the list from its owners where they expose it: the measure names and error sentences from `record`, the manifest keys and PR text from `publish`. Keep a literal constant only for the words no module exposes.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The run folder's name is produced by `ab._run_folder` (bench/ab.py:189-201), while its pattern is private to `known_bad`, whose concept is validation. The plan makes the pattern public and has `publish` import `known_bad` for it alone. That edge brings in `floor`, `compare` and `record` and says nothing about what `publish` does. The fixed file names have the same problem: `ab` writes `report.md`, `manifest.json`, `noise-floor.json`, `validation.json` and `floor/<side>/records.jsonl`, `publish` reads them, and only the manifest's keys are planned in one place.",
      "location": "bench/known_bad.py:35",
      "remediation": "Accept the `known_bad` edge if moving the pattern costs more than it gives, but record it in the plan as the reason for the import. Put the names of the run's data files in `publish` as constants that `ab` writes with, using `record.RECORDS` for the records files.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The plan says `publish` knows gh (handoff line 197) and gives it a `_call` with a closed stdin, a timeout and `scrub.without_secrets`. `ab._post` (bench/ab.py:397-406) already wraps gh for the comment with nearly the same environment, timeout and error handling, and `ab._call` (bench/ab.py:117-126) is a third wrapper. After this ticket two modules own outward gh calls with different guarantees: `_post` does not close stdin.",
      "location": "bench/ab.py:397",
      "remediation": "Move the `--pr` comment into `publish`, behind the same process wrapper and after the same scan, so that every outward action of a run is in one module. If `_post` stays in `ab`, say so in the plan and have it use `publish`'s wrapper.",
      "severity": "MINOR"
    },
    {
      "dimension": "configuration",
      "evidence": "`harness_trial._apply` removes every `GIT_*` variable before its git call because an inherited one redirects git. The plan's `publish._call` removes only credential variables (handoff line 205). With `GIT_DIR`, `GIT_WORK_TREE` or `GIT_OBJECT_DIRECTORY` inherited, for example when the command is started from a git hook, the new commit, ref and push would act on another repository than `root`. This is the first module of the benchmark that writes refs and pushes.",
      "location": "bench/harness_trial.py:284",
      "remediation": "State which inherited git variables `publish` drops (at least the ones that locate the repository, the index and the objects) and which it keeps. The tests isolate themselves with `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_NOSYSTEM`, so those must survive. Add a row with `GIT_DIR` pointing elsewhere.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "ADR-0007 lists what is committed: 'the report, the trial records, the noise-floor entry and a manifest', after a scan 'for credentials and personal paths'. The plan also commits `validation.json` and the floor's own trial records, and scans for the username and the host name. The PRD is amended for this (handoff line 166), the ADR is not. The same ADR line was already amended once for this subject (line 4). Nothing in the plan contradicts the decision: the data arrives through its own PR, after a scan, with transcripts and logs kept local.",
      "location": "docs/adr/0007-benchmark-method.md:37",
      "remediation": "Report it as drift. `docs/adr/**` is a foundation path, so amend ADR-0007 through its own reviewed PR and record that as a follow-up of this ticket.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "NFR-91-07 lists the host requirements as Harbor, Docker and Python. After this ticket every quick or full run without `--local` also needs git 2.29 or newer (handoff line 185), an authenticated gh and a reachable `origin`. The planned PRD edit names NFR-91-03, NFR-91-09 and FR-91-22 only.",
      "location": "work/prd/91-benchmark-v0.md:127",
      "remediation": "Add git 2.29 or newer and gh to NFR-91-07 in the same PRD edit, noting that `--local` needs no gh.",
      "severity": "MINOR"
    },
    {
      "dimension": "requirements-traceability",
      "evidence": "The `docs/` row of `REPO_TREE` lists the architecture views, the ADRs, the evaluation rules and the version notes. The plan adds a permanent `docs/benchmarks/` folder with one subfolder per run, but updates only the `bench/` row (handoff line 222). The generated implementation view would omit where committed runs live.",
      "location": "tools/module_view.py:67",
      "remediation": "Extend the `docs/` row with the benchmark runs in the same edit. The file and its generated page are already in allowed_paths.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "The dependency map handed in is incomplete against the imports. It leaves out harness_trial -> record, scrub, simulated_human, usage (bench/harness_trial.py:69-72) and smoke -> harness_trial, scrub (bench/smoke.py:34). The edges it does give match the code. `compare`, `budget`, `usage` and `simulated_human` import nothing from `bench`.",
    "The planned chain `ab -> publish -> scan -> scrub` leaves out a direct edge: `ab` itself scans the label, the known words and the report before the comment (handoff lines 212, 216, 217), so it imports `scan` too. No cycle follows. State the edge in the plan, or let `publish` offer these checks.",
    "The overall split is sound: `scan` holds no knowledge of files or git, `publish` none of trials, and adding both to `floor.NOT_SETUP` is right because neither acts in a trial.",
    "`bench/ab.py` is 488 lines and gains the label, the known words, the manifest and two more files. It stays the orchestrator, so this is not a finding, but the label and known-word checks are the natural part to move out if it grows again.",
    "The content of `validation.json` is not defined for a run that validates but whose entry is not stored (`known_bad.store` can return a reason, bench/ab.py:251-252). The Terms call it 'the stored entry', while `noise-floor.json` is explicitly written 'stored or not'.",
    "The plan does not say what happens when writing `manifest.json`, `noise-floor.json` or `validation.json` fails after the trials are paid for. `floor.write` returns a reason and `report.write_text` raises. The report should survive either way.",
    "The temporary base ref: the prototype uses the fixed name `refs/bench/base`. Two runs that end together in one repository would share it. A name per run would avoid that.",
    "User git configuration can widen a push, for example `push.followTags`. The plan should push one explicit refspec with tag following off, so that AC-02's 'every other ref on origin' holds on any machine. Not verified by running git.",
    "CI was checked: `.github/workflows/bench-smoke.yml:28` runs `bench/smoke.py`, not `bench/ab.py`, so the new label refusal does not break it. Its path filter covers `bench/**`, which supports placing the data under `docs/benchmarks/`."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-14T17:31:10+00:00 — tdd-reviewer <!-- agent-json:e05512491b -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: this test can never pass. The plan has \"t1:checksum\": None and w.plant stays True, so run() calls plant(). Its key then has a None task hash, floor.store returns NO_HASH (bench/floor.py:182), and plant raises AssertionError \"the noise floor could not be planted\" (tests/bench_ab_support.py:262-263) before ab.main starts. Set w.plant = False, as line 39 does.",
      "suggested_name": "test_a_run_whose_floor_is_not_stored",
      "target": "tests/test_bench_commit_ac01.py:50 (test_a_run_whose_floor_is_not_stored)"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: this row can never pass. plant() puts --machine in the floor's key (tests/bench_ab_support.py:256), and floor.store refuses any entry that matches scrub.TOKEN_FORMATS (bench/floor.py:186, CREDENTIAL). plant then raises AssertionError before ab.main runs. Labels.world needs w.plant = False, at least for the refusal rows.",
      "suggested_name": "test_a_label_that_gives_something_away",
      "target": "tests/test_bench_commit_ac07.py:70 (the label ANT, 'a token format')"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: the derived word set holds words no preflight can be expected to know, so `missed` is never empty. (1) noise-floor.json's key.setup (bench/floor.py:89) is the same 64-hex sha256 in every run, but the filter at line 155 drops only 40-hex words. (2) In runs 3 and 4 the patch is identical, so its sha256 (manifest and validation) and its first 7 characters (in the run folder's name) are shared. (3) clock() moves by whole minutes from a start with 0 seconds, so every date ends in ':00Z' and '00z' is shared. (4) shared() joins gh's whole argv (line 115), not the PR's text, so 'create', 'title', 'body' and the origin's owner 'me' are demanded. (5) 'temptation' comes from the task name of the variant pair, but the check runs in a world whose only task is t1. Fixes: drop 7-, 40- and 64-hex words or vary the patch and setup; give each run its own seconds; take only the values after --title and --body plus the branch name; subtract the variant pair's own task and variant names, or check those words in a variant world.",
      "suggested_name": "test_every_fixed_word_is_refused_as_a_username",
      "target": "tests/test_bench_commit_ac07.py:150-175 (test_every_fixed_word_is_refused_as_a_username)"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: the loop replaces ab.preflight with a mock that raises AssertionError, but the approved plan puts the label check and the known-words scan in the preflight (handoff lines 216-217 and 228). An implementation that follows the plan never runs its check here, and every word counts as missed. Observe at the boundary instead: exit code 2, 'the username' in stderr, and no docker or Harbor call, as Labels.refused does. To keep it fast, patch ab._call (the docker and harbor check) to raise.",
      "suggested_name": "test_every_fixed_word_is_refused_as_a_username",
      "target": "tests/test_bench_commit_ac07.py:167"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: the fake cannot produce the row. harness={\"capped\": \"cost\"} is no cap: record.capped reads harness.json's capped.by (bench/record.py:265), so a string gives None and the run has no 'Capped trials' section. The right form is {\"capped\": {\"by\": \"cost\", \"limit\": 8.0}} (tests/test_bench_bad_ac04.py:91). Nothing asserts that the run has the section, an error or validation.json, and the 'capped' check at line 158 passes anyway because every record has a 'capped' key. Assert the sections and validation.json before deriving words. The docstring also claims trials that were not started, but run caps of 300 and 400 never stop one, so the words of 'Not started: the run cap' are never derived. Such a run cannot validate, so it needs its own pair.",
      "suggested_name": "test_the_fixed_words_of_a_capped_a_failed_and_an_unfinished_run",
      "target": "tests/test_bench_commit_ac07.py:129 (a_run_of_everything)"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: MANIFEST = 'no-such-folder/manifest.json' is writable for a natural implementation. floor.write creates the missing parent folder (bench/floor.py:202), so the manifest is written, publish reads it under the same patched name, and the run is committed. Use a path whose parent is a file, such as 'report.md/manifest.json' (the report is written first): it fails for write_text and for floor.write.",
      "suggested_name": "test_a_file_that_cannot_be_written",
      "target": "tests/test_bench_commit_ac06.py:70 (test_a_file_that_cannot_be_written)"
    },
    {
      "blocking": true,
      "missing": "RED negative claim without an outside observation: stopped() gets the whole row ('it said <token>, and', the split text, the base64) as the secret. A message that repeats only the matched token passes assertNotIn(text, err). Pass the token itself (and for the split rows its two parts).",
      "suggested_name": "test_every_format",
      "target": "tests/test_bench_commit_ac04.py:43"
    },
    {
      "blocking": true,
      "missing": "A row of the AC has no test: 'The checkout's own pre-push hook runs as for any push, and one that fails is a refused push.' No WF-110 test installs a hook, so `git push --no-verify` passes everything. Put a real .git/hooks/pre-push in w.repo that logs and exits 1: the branch is kept, nothing is on origin, and the printed command works once the hook passes.",
      "suggested_name": "test_a_pre_push_hook_that_refuses",
      "target": "tests/test_bench_commit_ac08.py (AC-08: the checkout's own pre-push hook)"
    },
    {
      "blocking": true,
      "missing": "No test fails if the scan of the PR's text is left out: every planted value is in a file. A finished --local run committed by publish.main with USER set to a word that only the PR's text has (for example 'credentials') must exit 2 with nothing committed.",
      "suggested_name": "test_a_hit_only_in_the_pr_text",
      "target": "tests/test_bench_commit_ac05.py (Terms: 'The PR's text is scanned too')"
    },
    {
      "blocking": true,
      "missing": "RED negative claim without an outside observation: 'its stdin is closed' is checked as realpath(fd 0) == /dev/null, but captured() closes only the Python object sys.stdin and leaves fd 0 as the test runner's (tests/bench_ab_support.py:307-310). Where the runner itself has /dev/null as stdin (agent shells, many CI runners), an implementation that inherits stdin passes. Put a pipe or a file on fd 0 for the call.",
      "suggested_name": "test_no_credential_no_question_and_no_input",
      "target": "tests/test_bench_commit_ac01.py:164"
    },
    {
      "blocking": true,
      "missing": "RED helper defect: only the first of the three hosts is really tested. After it commits, the branch exists, so 'localhost.localdomain' and '' expect exit 2 and only check that the file is not named. If publish looks for an existing branch before it scans (that is a read, so the Terms allow it), these rows pass whatever the scan does. An empty host name that matches everywhere would go unseen. Use a new finished run per host and expect `committed`.",
      "suggested_name": "test_a_home_of_the_root_folder_and_localhost",
      "target": "tests/test_bench_commit_ac05.py:77-82"
    },
    {
      "blocking": false,
      "missing": "RED helper defect: depends on the git version. From git 2.48 on, `git fetch` creates refs/remotes/origin/HEAD when it is missing (from knowledge of git, not run here; this machine has 2.43). There, test_no_base_to_build_on (test_bench_commit_ac09.py:165) finds a base and exits 1 instead of 2, and the 'main' row of test_origin_cannot_be_reached no longer tests the origin/main fallback. Delete refs/remotes/origin/HEAD after the fetch when head_ref is False.",
      "suggested_name": "none: a fixture change",
      "target": "tests/bench_commit_support.py:82-84 (with_origin, head_ref=False)"
    },
    {
      "blocking": false,
      "missing": "Trap for GREEN: `git remote get-url origin` and `git ls-remote --get-url` apply insteadOf, so in this world they return the disk path. The PR head would then be the branch alone and test_what_gh_is_asked fails. Only `git config --get remote.origin.url` gives the GitHub address. Say so in the fixture's docstring, and accept in writing that an owner's own shorthand (gh:me/x) is then not seen as GitHub.",
      "suggested_name": "none: a note in the fixture",
      "target": "tests/bench_commit_support.py:77 (url.<disk>.insteadOf)"
    },
    {
      "blocking": false,
      "missing": "The token is appended after the JSON object, so the manifest no longer parses. An implementation that reads the manifest first (it needs `auth` to check the credential) refuses with 'not a manifest' and no kind, and the row fails. This forces the scan before any parse, which no AC states. Plant the value inside a valid manifest (for example as base.ref), or state the order in the plan.",
      "suggested_name": "test_every_file",
      "target": "tests/test_bench_commit_ac03.py:57-60 (the manifest.json row)"
    },
    {
      "blocking": false,
      "missing": "The check that nothing reached the real origin comes after the fact: the world's git shim logs and then runs the real git, with this repository as root. An implementation that ignores --local would really push before the assertion fails, and a push cannot be taken back. For this test use a shim that exits non-zero on push, fetch and ls-remote.",
      "suggested_name": "test_a_run_in_the_default_results_folder_is_ignored_by_git",
      "target": "tests/test_bench_ab_ac08.py:33-35"
    },
    {
      "blocking": false,
      "missing": "The '+0000' offset of the commit's date is asserted but is in no term of the ticket, and on a machine in UTC the check passes without any code. Add it to the Terms and set TZ to another zone in w.environ.",
      "suggested_name": "test_the_commits_message_and_its_author",
      "target": "tests/test_bench_commit_ac01.py:136-137"
    },
    {
      "blocking": false,
      "missing": "'A task that quick does not run' asserts only exit code 0, which ab.main also returns when the scan stops the commit. Also assert an empty stderr and the results branch on origin.",
      "suggested_name": "test_a_task_that_quick_does_not_run_is_committed",
      "target": "tests/test_bench_commit_ac07.py:99-101"
    },
    {
      "blocking": false,
      "missing": "AC-08 says 'Seam: both', but an unreachable origin, a missing gh and a tool that does not answer are run only through publish.main, so ab.main's exit 0 is unproved for them. A git that hangs at ls-remote or fetch (an unreachable host, the likeliest hang) has no row either.",
      "suggested_name": "test_origin_does_not_answer",
      "target": "tests/test_bench_commit_ac08.py:54-92"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_ab_support.py machine() and captured(). It does not control fd 0 (see the stdin gap).",
      "requirement": "a fake for the account, the host name, $USER, $LOGNAME and $HOME",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_commit_support.py with_origin(): refs/remotes/origin/HEAD depends on the git version.",
      "requirement": "a world with a bare origin and isolated git configuration",
      "status": "INCOMPLETE"
    },
    {
      "notes": "TOLD in tests/bench_commit_support.py. Read through, not run: it parses -C and -c, and its sleeping child holds the output open as the timeout row needs.",
      "requirement": "a fake gh and a git shim that fail, hang or write at a subcommand",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_commit_ac07.py:119-148: no capped trial is produced, and hashes, dates and gh flags are shared between the runs.",
      "requirement": "pairs of runs for the derived word test: clean, and capped with an error and a validation",
      "status": "INCOMPLETE"
    },
    {
      "notes": "belongs in tests/test_bench_commit_ac08.py",
      "requirement": "a pre-push hook in the test repository",
      "status": "MISSING"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-14T17:33:56+00:00 — tdd-reviewer <!-- agent-json:e6149b494c -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "RED helper defect: this run can never pass, so test_every_fixed_word_is_refused_as_a_username cannot either. The run caps are 1.3 and 1.4 with a trial cap of 1. After the floor's first trial (cost 0.5), 0.5 + 1 is over the cap (bench/budget.py:34), so the floor's second trial does not start. The floor is then incomplete, and ab prints 'the noise floor is not stored: the floor run is incomplete' to stderr (bench/ab.py:387-393). varied() asserts an empty stderr at line 139 and fails. The docstring wants both floor trials and no room for the next, so the cap must be at least 1.5 and under 2: f\"1.5{n}\" gives 1.53 and 1.54.",
      "suggested_name": "test_every_fixed_word_is_refused_as_a_username",
      "target": "tests/test_bench_commit_ac07.py:152 (a_run_cut_short)"
    },
    {
      "blocking": false,
      "missing": "The new row with a valid manifest is right. The loop still has the row where the token makes the manifest invalid JSON, so it still requires the scan to come before the manifest is parsed or its auth checked. The plan's `publish.send` (reads, then scans) allows that order. Write it in the plan so GREEN does not lose an attempt on it: scan the files, then check the manifest, then scan the PR's text.",
      "suggested_name": "test_every_file",
      "target": "tests/test_bench_commit_ac03.py:57-59 (manifest.json in the loop)"
    },
    {
      "blocking": false,
      "missing": "When ls-remote or fetch does not answer but the push works, the test requires an empty stderr. The PR is then built on an older base without a word to the owner, and no term says the fallback is silent. Either add that to the Terms, or allow a note on stderr and assert only the branch, its parent and the PR.",
      "suggested_name": "test_the_same_from_a_run",
      "target": "tests/test_bench_commit_ac08.py:107-109"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_commit_support.py with_origin() now removes refs/remotes/origin/HEAD. Read, not run. commit_world stops at publish_mod while bench.publish does not exist, so RED does not exercise this fixture: call with_origin once on its own before GREEN.",
      "requirement": "a world with a bare origin and isolated git configuration",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_commit_support.py stdin_of_its_own(), used by commit()",
      "requirement": "a file descriptor 0 that tells an inherited stdin from /dev/null",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_commit_ac07.py: the clean pair and the pair with a cap, an error and a validation read correctly; the cut-short pair has the wrong run cap.",
      "requirement": "pairs of runs for the derived word test",
      "status": "INCOMPLETE"
    },
    {
      "notes": "tests/test_bench_commit_ac08.py:114",
      "requirement": "a pre-push hook in the test repository",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_bench_ab_ac08.py:16-20",
      "requirement": "a git that cannot reach this repository's real origin",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-14T17:35:17+00:00 — tdd-reviewer <!-- agent-json:c10dc9a139 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "infrastructure": [
    {
      "notes": "tests/test_bench_commit_ac07.py:150-153: with run caps of 1.53 and 1.54 and a trial cap of 1, both floor trials start (0 + 1 and 0.5 + 1 fit), the floor is complete and stored, and no later trial fits (1.0 + 1). That gives the empty stderr and the 'Not started' section the test asserts.",
      "requirement": "pairs of runs for the derived word test",
      "status": "EXISTS"
    },
    {
      "notes": "tests/bench_commit_support.py. Read, not run: this review has no way to execute tests, and commit_world stops at publish_mod while bench.publish does not exist, so RED does not exercise with_origin. Call with_origin once on its own before GREEN, so that a fault in the fixture does not count as a GREEN attempt.",
      "requirement": "a world with a bare origin, isolated git configuration, and a fake gh and git that fail, hang or write",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/WF-110-bench-commit-run-data.md:225 (files scanned, then manifest and credential checked, then the PR's text scanned) and :25 (an older known base is used without a word). Both agree with test_bench_commit_ac03.py:57-64 and test_bench_commit_ac08.py:107-112.",
      "requirement": "the order of the checks and the silent fallback, in writing",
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

### 2026-12-14T18:08:12+00:00 — architecture-reviewer <!-- agent-json:7ad63d0b79 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005 layers): not reached. Nothing under template/.harness/bin changes.",
    "R-02: no reference to private/ was seen in the diff. The scan has no check for names that R-02 protects, while a run now pushes by default, and the refs and the label that the owner types go into the manifest, the report and the PR's text. This limit was already noted at the plan review and is still open for the owner.",
    "R-03: not reached. No hook, guard tier or scope rule changes.",
    "NFR-91-02 and NFR-91-09: `publish.send` reads each file once, scans those bytes before any git command, and commits the same bytes. The PR's text is scanned too. gh's second read of the report for the comment is a documented limit.",
    "FR-91-21, FR-91-22, NFR-91-03 and NFR-91-09 each map to code in this diff, and no new component lacks a requirement. The PRD edits, including NFR-91-07 (git 2.29 and gh), match the plan.",
    "Scope: every file in the diff is inside the ticket's allowed_paths."
  ],
  "findings": [
    {
      "dimension": "boundaries",
      "evidence": "`_send` posts the `--pr` comment (lines 235-239) before it checks that the results branch is free (lines 244-245) and that there is a base to build on (`_base`, lines 181-191). Those checks raise `Refused`, whose contract is 'Nothing went out' (line 59), and `send` documents 2 as 'when nothing went out' (line 256). With `--pr` and a missing base or an existing branch, the comment is already public when 2 is returned. `ab.main` ignores the return value today, so only the interface that the handoff publishes to later tickets is wrong. No private data leaks: the scans come before the comment.",
      "location": "bench/publish.py:235",
      "remediation": "Either resolve the free-branch and base checks before the comment, or raise the post-comment stops as the 'a step after the checks failed' kind (1). Otherwise narrow the contract of `Refused` and of 2 to 'nothing was committed'.",
      "severity": "MINOR"
    },
    {
      "dimension": "configuration",
      "evidence": "`_label` reads `git -C <root> config --local` with only the credentials removed from the environment. `publish._call` drops `GIT_PLACES` (bench/publish.py:51, :77) because an inherited `GIT_DIR` sends git to another repository. From such an environment (a git hook, the case the publish test names), the label comes from the other repository's configuration or is reported as missing, while the commit goes to `root`. The two new git callers of this diff therefore disagree on which repository they act on. The label is in every fingerprint and in the floor's key.",
      "location": "bench/ab.py:169",
      "remediation": "Give the label's git call the same treatment of the repository-locating variables as `publish`, from one shared definition instead of a second list. `harness_trial.resolve` (bench/harness_trial.py:169) has the same older gap: note it as a follow-up, since that file is outside allowed_paths.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "The plan (AC-06) puts the manifest's keys 'in one place'. They are in one module but stated twice: the `KEYS` literal (lines 53-54) and the dict that `manifest()` builds (lines 69-71). The keys of `base` and `head` are stated again in the check (lines 136-137) and by the callers in `ab` (bench/ab.py:195, :349-350). If a key is added to the builder and not to `KEYS`, every run is refused at the commit step, after its trials are paid for. The AC-01 and AC-06 tests would catch it, so the risk is upkeep.",
      "location": "bench/publish.py:53",
      "remediation": "Derive the accepted key set and the builder from one definition in `publish`, the two sides' keys included.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "`_check_words` works out again which tasks a run will use: the variant's single task (lines 191-192) and the level's first N (lines 193-194). The same two rules are in `preflight` (lines 227-228) and `main` (lines 537-538). If the selection changes in one place only, the pre-trial scan checks other task names than those committed, which is the late refusal this function exists to prevent.",
      "location": "bench/ab.py:191",
      "remediation": "Keep the rule 'which tasks this level and head run' in one function of `ab`, used by the word check, the preflight and the run.",
      "severity": "MINOR"
    },
    {
      "dimension": "boundaries",
      "evidence": "`ab._scanner` (lines 157-161) and `publish._scan` (bench/publish.py:157-160) both build the scanner from `scrub.secrets(environ)` and `scan.identity(environ)` and translate `ScrubError` the same way. The preflight is only useful if it looks for exactly what the final scan looks for. Today that depends on two copies staying equal.",
      "location": "bench/ab.py:157",
      "remediation": "Build the scanner of an environment in one place, for example in `scan`, which already reads the identity from `environ` and already depends on `scrub`. Each caller keeps only its own translation of the error.",
      "severity": "MINOR"
    },
    {
      "dimension": "adr-alignment",
      "evidence": "Known drift, already planned as a follow-up. ADR-0007 lists the report, the trial records, the noise-floor entry and a manifest, after a scan for 'credentials and personal paths'. The diff also commits `validation.json` and the floor's trial records (bench/publish.py:44-46), and scans for the username and the host name (bench/scan.py). The decision itself is respected: the data goes through its own PR, after a scan, and transcripts and logs stay local.",
      "location": "docs/adr/0007-benchmark-method.md:37",
      "remediation": "Amend ADR-0007 through its own reviewed PR. Record it in the handoff's Follow-ups section, which still says 'TODO at close'.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Plan conformance: the decisions listed under 'After the architecture review' are in the diff: one `send` entry, the comment moved out of `ab`, `floor.read_bytes` and `floor.as_object`, `scrub.TOKEN_FORMATS` applied directly with an agreement test, file names as constants of `publish`, the git variables dropped, one refspec without tags, no temporary ref, data files written after the report, and the PRD and module-view rows. The exceptions are the split manifest keys (a finding above) and the ADR amendment, which is deferred.",
    "Dependency map: the new imports are exactly the declared edges, and there is no cycle. `scan` knows nothing of files, git or the run. `publish` knows nothing of how trials are made. Adding both to `floor.NOT_SETUP` is right, since neither acts in a trial.",
    "`publish` -> `known_bad` only for the run folder's name pattern is an accepted and recorded compromise. The name is still produced in `ab._run_folder` (bench/ab.py:258) and described in `known_bad.RUN`.",
    "`bench/ab.py` is now 567 lines and holds the label rule, the word check and the `WORDS` list besides the orchestration. The plan accepted this. If it grows again, the label and word checks are the part to move out.",
    "The retry command printed when the commit cannot be made (bench/publish.py:248) leaves out a custom `--gh`, while the command printed for a failed push or PR keeps it. The approved AC-08 fixes that text, so this is not a finding.",
    "Nothing was executed for this review. Tests, gates and git's behaviour were read, not run."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-14T18:09:24+00:00 — security-reviewer <!-- agent-json:d0d00bf4e7 -->
```json
{
  "blocked_reason": null,
  "findings": [
    {
      "data_at_risk": "OS username, host name, home path (percent-encoded only)",
      "dimension": "data-protection",
      "evidence": "Found by reading the code, not by running it. The username and the host name must not touch an ASCII letter or digit on the left, in the text as it is or with JSON escapes undone at most twice (scan.py:91). Three ordinary encodings put such a character right before the name, so the name is not a hit. (1) An ANSI colour code: `\\u001b[32mjdoe` leaves `m` before the name. (2) A percent-encoded path: `%2Fhome%2Fjdoe` leaves `F` before the name, and the encoded slashes also hide the home path from the pattern at scan.py:119. (3) A name after a line break that is JSON-escaped three times: the record's own json.dumps plus a JSON string inside JSON in the error text. After two passes the text is still backslash, `n`, `jdoe`. The boundary rule is the approved term and two levels are documented, so this is a residual gap and not a break of the contract. Exposure is small: only AgentTimeoutError and VerifierTimeoutError messages are recorded (record.py:66, :241), and a plain home path is still found because its pattern has no left boundary. No test row covers any of the three.",
      "location": "bench/scan.py:113",
      "owasp": "A02:2021-Cryptographic Failures",
      "remediation": "In `_texts`, add views with ANSI escape sequences (`\\x1b\\[[0-9;?]*[A-Za-z]`) replaced by a space and with percent-encoding undone. Repeat `_unescape` until the text stops changing, with a small bound. Add one AC-05 row for each. Otherwise write the three cases in the docstring's limits.",
      "severity": "P3"
    },
    {
      "data_at_risk": "CLAUDE_CODE_OAUTH_TOKEN or ANTHROPIC_API_KEY, deliberately encoded",
      "dimension": "data-protection",
      "evidence": "`harness_tree` is copied from the trial's agent/harness.json as any string. record.py:233 and :262 say the agent can write that file. From there it goes to records.jsonl and, through compare.py:213, into report.md, so into the `--pr` comment as well. The exception message (record.py:168-169) is free text too. The scan knows raw, JSON-escaped, UTF-16, split and base64 forms. A hostile agent, which holds the run's credential, could write the token in hex, base32 or reversed, or put Markdown such as a mention or a remote image in `harness_tree`, and it would be published. The field normally holds a 40-digit hash, so hex would not stand out. Two things limit the risk. The host rewrites harness.json after it has stopped the agent's processes (harness_trial.py:652-663), so the agent needs a process that survives the stop. The container's network is open (harness_trial.py:22-23), so a hostile agent can already send the token out directly. No scan for known forms can stop a deliberate encoding, and the approved terms do not name this limit.",
      "location": "bench/record.py:209",
      "owasp": "A04:2021-Insecure Design",
      "remediation": "Accept only known shapes for fields that are not free text: `harness_tree` matches `[0-9a-f]{40}([0-9a-f]{24})?` or is null. Check it in `publish` before the commit and the comment, or in `record` in a follow-up, since record.py is outside this ticket's allowed_paths. Consider publishing a fixed sentence for `error` instead of the message. Add to scan.py's limits that a deliberate encoding other than those listed is not found.",
      "severity": "P3"
    },
    {
      "data_at_risk": "local content of the replacement tree, which the scan never read",
      "dimension": "data-protection",
      "evidence": "`read-tree <base>` follows replacement refs (`refs/replace/*`). If this checkout has one for the base commit or its tree, the temporary index is filled from the local replacement. `write-tree` and `commit-tree` then make a commit that holds that local, unscanned content beside the scanned files, and the push publishes it. GIT_PLACES (publish.py:51-52) also leaves GIT_REPLACE_REF_BASE, GIT_GRAFT_FILE and GIT_SHALLOW_FILE inherited. This needs an owner who used `git replace` on the tip of origin's default branch, so it is unlikely. It is the one path I found by which something other than the base and the scanned bytes can be committed. This is from knowledge of git, not from a run. The run's own files are safe: `hash-object --stdin` without a path applies no filter and gets the scanned bytes.",
      "location": "bench/publish.py:199",
      "owasp": "A08:2021-Software and Data Integrity Failures",
      "remediation": "Set `GIT_NO_REPLACE_OBJECTS=1` in `_call`'s environment and drop GIT_REPLACE_REF_BASE, GIT_GRAFT_FILE and GIT_SHALLOW_FILE with the others. Add a row with a replaced base: the commit adds exactly the run's files to the real base.",
      "severity": "P3"
    },
    {
      "data_at_risk": null,
      "dimension": "data-protection",
      "evidence": "`_call` drops the GIT_* variables that would send the commit to another repository, but passes GH_REPO and GH_HOST on to gh. Both `gh pr comment <N>` (publish.py:237) and `gh pr create` (publish.py:214) follow GH_REPO, so a value left in the shell for another project sends the report to PR N of that project, or opens the results PR there. The content has passed the scan, so no credential or identity leaks. The destination is wrong without a word, and a post cannot be taken back. The terms say 'gh's default repository' and do not mention this variable.",
      "location": "bench/publish.py:77",
      "owasp": "A05:2021-Security Misconfiguration",
      "remediation": "Drop GH_REPO, and GH_HOST unless it is needed, in `_call` as is done for GIT_PLACES, with a test row. Or state in the module's text that GH_REPO is honoured on purpose.",
      "severity": "P3"
    }
  ],
  "sast_triage": [],
  "verdict": "PASS"
}
```

### 2026-12-14T18:09:30+00:00 — tdd-reviewer <!-- agent-json:8556d23557 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": true,
      "missing": "AC-05 (home path in base64) and AC-03 (token value in base64): a short needle is missed, and no test shows it. A base64 run counts only from 12 characters, and '=' is not counted. '/home/al' is 'L2hvbWUvYWw=' (11 characters and '=') and '/root' is 'L3Jvb3Q=' (7 and '='). Inside quotes or brackets neither is decoded, so the file is committed. After a plain word and a space it is found, because the pattern joins runs over spaces. A token value of 8 characters, which scrub.MIN_SECRET accepts, is missed the same way. The Terms say each is looked for in base64, and this is not in their limits. The rows pass because OTHER is 15 bytes (tests/test_bench_commit_ac05.py:13) and the fixture tokens are 20 or more. Deletion-insensitive: no listed row pins the minimum, so from reading, raising it by a few characters would leave the tests green. Fix: take the minimum from the shortest needle, or lower it. Add rows with a quoted base64 of '/root', of '/home/al' and of an 8-character token value. Found by reading, not by running.",
      "suggested_name": "test_a_short_home_path_in_base64",
      "target": "bench/scan.py:51 (_BASE64, at least 12 characters)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_ab_ac07.py test_gh_exiting_1 and test_gh_missing stay green if the 'except Failed' re-raises. Those runs are --local, and send() would still print 'gh: exit 1' while ab.main returns 0. No test has a run that commits while its comment fails, so a paid run's commit could be lost unseen. Expected: the failure is on stderr, and the branch and the PR are still made. No AC states this, so it does not block; recommended in the same batch.",
      "suggested_name": "test_a_comment_that_fails_does_not_stop_the_commit",
      "target": "bench/publish.py:236-239 (the --pr comment fails)"
    },
    {
      "blocking": false,
      "missing": "The code differs from the Terms. 'Split text' exempts only the username and the host name, and the docstring (scan.py:9-10) says the same, but the header is matched unsplit: '-----BEGIN RSA', a line break, 'PRIVATE KEY-----' is no hit. AC-04 asks for split rows only for Anthropic, OpenAI and AWS, so no AC row fails. Either split it and add a row, or name the exception in the Terms and the docstring. Also untested: that the header needs no boundary before it ('key-----BEGIN ...').",
      "suggested_name": "test_a_private_key_header_over_lines",
      "target": "bench/scan.py:44 (the private key's header)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_commit_ac01.py test_another_repository_in_the_environment sets only GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE and GIT_OBJECT_DIRECTORY. GIT_AUTHOR_DATE, GIT_COMMITTER_DATE, GIT_NAMESPACE, GIT_COMMON_DIR, GIT_ALTERNATE_OBJECT_DIRECTORIES and GIT_PREFIX can be removed with every test green. The two dates matter: an inherited date with an offset such as +0900 would break the Terms' 'Its dates are in UTC'. test_the_commits_message_and_its_author checks only the author's date (%ad), never the committer's (%cd).",
      "suggested_name": "test_an_inherited_commit_date_is_not_used",
      "target": "bench/publish.py:51-52 (GIT_PLACES)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no AC-07 test fails without it. Only the quick slice has a row ('a task that quick does not run'). A variant run in a suite that also has a task named after the user should start, since that task does not run.",
      "suggested_name": "test_a_variant_run_ignores_the_names_of_other_tasks",
      "target": "bench/ab.py:191-192 (_check_words, the task filter of a variant run)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: the derived test only makes the error 'the trial could not run', whose words are all in WORDS, so *record.ERRORS can be removed with the test green ('provider', 'preflight' and 'cycle' would then be unknown). Fixed words of outcomes the pairs do not produce are missing from the list: 'time' of a trial capped by time (record.BY_TIME), and the sentences of known_bad.why_not ('fewer', 'two', 'each', 'both'). The accepted limit covers only words that a trial brings. The failure is safe: the commit is refused after the trials are paid for, and nothing leaks. Add these words and a check per sentence, or widen the written limit.",
      "suggested_name": "test_the_words_of_every_error_and_reason_are_known",
      "target": "bench/ab.py:198 (*record.ERRORS) and :89-96 (WORDS)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: publish.main with a credential variable shorter than 8 characters should exit 2 with the reason. Without the except it ends in a traceback. Nothing is committed either way.",
      "suggested_name": "test_a_credential_too_short_to_look_for",
      "target": "bench/publish.py:159-160 (a credential too short to be scanned)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: with 'except subprocess.TimeoutExpired' instead of 'except BaseException' every test stays green. No test sends Ctrl-C during a push or a gh call, so nothing proves that its process group, started in a session of its own, ends too.",
      "suggested_name": "test_an_interrupt_during_the_push_leaves_no_process",
      "target": "bench/publish.py:88-96 (_call, interrupted)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: tests/test_bench_commit_ac09.py test_what_is_no_manifest has no row for a 'level', 'model' or 'machine' that is no text, a 'ref' that is no text, or a commit that is text but no full hash. The type check of 'auth', the keys and a commit that is a number have rows.",
      "suggested_name": "test_what_is_no_manifest (more rows)",
      "target": "bench/publish.py:133-137 (_manifest)"
    },
    {
      "blocking": false,
      "missing": "Two small branches without a test: origin answers but has no HEAD (tips.get('HEAD') is None, so the last known base is used), and gh succeeds without printing anything ('results: the PR is open').",
      "suggested_name": "test_an_origin_without_a_head; test_a_gh_that_prints_nothing",
      "target": "bench/publish.py:184 and :251"
    },
    {
      "blocking": false,
      "missing": "Yes for every listed row of AC-01 to AC-09, by reading, with one exception: the base64 rows of AC-05 and AC-03 hold only for long needles (the blocking gap). Absence is observed from outside: refs, object counts, the index, config and FETCH_HEAD, the bare origin, and the logged git and gh calls. The committed bytes are read from origin. I could not run anything. The trace, the gate and the deliberate-break results are as you reported them.",
      "suggested_name": "none",
      "target": "Answer 1: is every row of every AC covered by a test that fails without the code?"
    },
    {
      "blocking": false,
      "missing": "No. (1) tests/test_bench_floor_ac01.py: the label route to floor.store no longer exists, because the run is refused first, and the test now asserts that refusal, no trial and no entry. The store's own check is still proved through a task's hash, now for a token value and a token format (only the format before). (2) tests/test_bench_bad_ac05.py: same reason text and same empty store, with the token in the task's hash, which is in the validation's key. (3) tests/test_bench_floor_ac03.py: still an exact list, and every other file must still change the key. Two exclusions are added, right because neither module acts in a trial. (4) tests/test_bench_ab_ac08.py: stronger. Its git cannot push, fetch or ls-remote, and it asserts that no gh and no such git call ran. In tests/bench_ab_support.py all older runs are now --local; the default path is covered by the WF-110 tests, except the failing comment above.",
      "suggested_name": "none",
      "target": "Answer 3: are the changes to other tickets' tests weaker?"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_commit_support.py and tests/bench_ab_support.py",
      "requirement": "world with a bare origin, isolated git configuration, faked account and host, and a git and gh that fail, hang or write",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-110/mutate.py lines 51-52 replace the old gap pattern, which 629091d removed from bench/scan.py, so both print SKIPPED at the head. Point them at _GAP = rb\"\\s*\". The folder has the script but no output of a run, so the 63 / 59 / 3 / 1 result cannot be opened: file its log.",
      "requirement": "the deliberate breaks can be repeated at the head",
      "status": "INCOMPLETE"
    },
    {
      "notes": "g0b was green at f5e9eb4. 629091d changed bench/scan.py after it, and only its AC tests were reported green. Run the gate again after the correction. AGENTS.md names no coverage floor, so none is lowered.",
      "requirement": "a full gate at the head the PR carries",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "NEEDS_REVISION"
}
```

### 2026-12-14T18:18:04+00:00 — tdd-reviewer <!-- agent-json:0c87993568 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "All are closed, by reading; I cannot run tests. The blocking one: _BASE64 now starts at 2 characters (bench/scan.py:53), and quoted rows for '/root', '/home/al' and an 8-character token value would fail with the old minimum (tests/test_bench_commit_ac05.py:39, tests/test_bench_commit_ac03.py:99). Also covered now: a failing comment, the split key header after a word, both inherited commit dates, the tasks a variant run leaves out, the words of every error and reason, a credential too short, Ctrl-C during the push with its child process, the manifest's types, an origin without HEAD and a silent gh. mutate.py matches the current code where I compared it.",
      "suggested_name": "none",
      "target": "Findings of the previous report"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: GIT_ALTERNATE_OBJECT_DIRECTORIES, GIT_COMMON_DIR, GIT_NAMESPACE, GIT_PREFIX, GIT_REPLACE_REF_BASE, GIT_GRAFT_FILE and GIT_SHALLOW_FILE can each be removed with every test green. The last three are new in this commit. One row can hold them all: set each one, and check in the fake git's log that no process of the step gets it, as the GH_REPO row does.",
      "suggested_name": "test_no_process_gets_a_variable_that_sends_it_elsewhere",
      "target": "bench/publish.py:52-55 (ELSEWHERE)"
    },
    {
      "blocking": false,
      "missing": "GH_REPO and GH_HOST are dropped for the step's own gh, but the command printed after a failed push or PR runs in the owner's shell, where they still apply. With GH_REPO set there, the printed 'gh pr create' goes to that other repository, which is the case the new row closes for the direct call. No test runs the printed command with GH_REPO set. Either print it with 'env -u GH_REPO -u GH_HOST', or write it down as a limit.",
      "suggested_name": "test_the_printed_command_ignores_gh_repo",
      "target": "bench/publish.py:223-229 (the printed command)"
    },
    {
      "blocking": false,
      "missing": "The row has four levels of escapes, so a depth of 4 or 5 would pass as well as 6. The docstring says the escapes are undone 'until none is left', but the code stops after six, and the module's limits do not say so. Add a row at six levels, or correct the two texts.",
      "suggested_name": "test_the_username_after_an_escaped_newline (a row at six levels)",
      "target": "bench/scan.py:55 and :93-97 (_DEPTH)"
    },
    {
      "blocking": false,
      "missing": "The GIT_DIR row calls the private ab._label with a made-up args object, not the AC's seam ab.main. It does fail without publish.here, so it is not vacuous, but it breaks on a rename and does not show what a whole run does with GIT_DIR set. A run through ab.main that is refused when only the other repository has a label would prove the same at the seam.",
      "suggested_name": "test_the_label_of_another_repository_is_not_used",
      "target": "tests/test_bench_commit_ac07.py:70-79"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: no test passes wrong keys, so the TypeError can be removed with every test green. It guards against a programming mistake only. The correct manifest is compared whole in AC-06.",
      "suggested_name": "test_a_manifest_with_wrong_keys",
      "target": "bench/publish.py:74-75 (manifest, wrong keys)"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/bench_commit_support.py:30-54 and :101",
      "requirement": "a fake git and gh that log GH_REPO and GH_HOST, and report their process ids",
      "status": "EXISTS"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-110/mutants.txt did not exist when I read the folder. This verdict does not rest on it. A SURVIVED or SKIPPED line there needs a look before the close.",
      "requirement": "output of the deliberate breaks at abe5fcd",
      "status": "INCOMPLETE"
    },
    {
      "notes": "You said the gates run after this verdict. READY covers the specification and the tests as read, and does not replace a green gate at this head.",
      "requirement": "the full gate at abe5fcd",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/WF-110-bench-commit-run-data.md:7 still names Scanner(secrets, identity(environ)) and not scan.of(environ). Lines 54-56 do not mention percent-encoding, colours, the depth of escapes or the forms that are not looked for. Update them at the close.",
      "requirement": "the handoff's Terms and Consumer Summary match the code",
      "status": "INCOMPLETE"
    }
  ],
  "mode": "final",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

## allowed_paths amendments
- `tests/test_bench_ab_ac06.py` — review F-01: the comment is posted from the scanned bytes; this test pins how gh is called (owner, pause 0f61b0a795b9, option A) _(requested by main session at 2026-12-14T19:48:40+00:00)_

## Post-mortem
### What went well
- The prototype of the scan missed two base64 forms before any code was written, and the one of git showed that the checkout stays as it is.
- The reviews of the tests, before any code, found rows that could not pass and checks that passed wrong code: each would have cost attempts. Every AC was green at its first attempt.
- 63 deliberate breaks showed four gaps that nobody had read; 75 at abe5fcd are all caught.
### What went wrong
- The final review found that a short home path in base64 (`/root`) passed the scan: the minimum length of a run was a guess, and every test value was longer.
- The first commit holds the code of seven ACs: the scan, the commit and the PR are one sequence, and were drafted together.
### Harness gaps
- The guard refuses the Write tool in the session's own scratchpad (its path is not the one the guard derives), while a shell write there goes through (FU-4).
### Memory queue
- `benchmark-plan.md`: WF-110 done; a run opens its own PR unless `--local`; the machine needs `git config bench.machine` first; what the scan looks for; next #132, then #107.
- `benchmark-plan.md`: lesson: in a scan, test the shortest value it must find, not a typical one.
