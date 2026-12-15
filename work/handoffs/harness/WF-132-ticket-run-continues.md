# WF-132: /ticket-run: a hands-off agent can stop right after /ticket-load

## Consumer Summary
- Under `/ticket-run`, the closing stop of `/ticket-load` ("Write no code. Stop after the summary."), `/ticket-normalize` ("Stop after Step 5.") and `/ac-red` ("Report the AC → test mapping and stop.") no longer ends the run: each command has an "Under `/ticket-run`" paragraph after it, and `/ticket-run` §1 and §2 say so. Started by hand, each still stops there.
- Pauses still stop the run: an ask-once gate still waiting (`/ticket-load`), the Step 1c approval (`/ticket-normalize`).
- In `template/` only: the running copy `.claude/` and v1.0 keep the old text, so a benchmark run with v1.0 as its base can still end early on that side.
- Pinned by `tests/test_run_continues_ac01..05.py` (literals, through `tests/run_continues_support.py`).
- Paid check: 3 capped trials at a28695e all reached `/ticket-normalize` (`evidence/WF-132/paid-check.md`).

## Context
Issue #132, routed from WF-102 (pause 436e43f01739). In the first real cap run (2026-12-12, plain-feature,
claude-sonnet-5-5) both trials ended about 18 s in: `h cycle` exit 3, no signal store, so `/ticket-normalize`
never started. Evidence: `work/handoffs/harness/evidence/WF-102/cap-run/first/diagnosis.md`. Cause likely, not
proven (transcripts not kept): `/ticket-load` ends "Write no code. Stop after the summary." and nothing in it
says `/ticket-run` goes on. `/ticket-normalize` ("Stop after Step 5.") and `/ac-red` ("Report the AC → test
mapping and stop.") end the same way. `/ac-green` already carries the exception ("Under `/ticket-run`, do not
stop here: continue with the next AC.").

The change is text in `template/.claude/commands/` only; the running copy `.claude/` moves by `install.py
--upgrade` after a tag (AGENTS.md). Benchmark runs against v1.0 keep the old text on the base side.

## Acceptance criteria (approved 2026-12-15, pause dc8bf6d21972, option B)
Terms: *closing stop* = the unconditional stop sentence a command ends with today (table in AC-05). *Exception
paragraph* = a paragraph after the closing stop, in the same section, that starts with "Under `/ticket-run`".
`section(file, heading)` returns the text from the heading to the next heading of the same or a higher level (or
EOF), skipping fenced code blocks, and fails loudly if the heading is missing or appears twice. `exception_paragraph(section)` splits on blank lines, joins a paragraph's lines with single spaces, returns the one paragraph that starts with "Under `/ticket-run`", and fails with a clear message if there is none. Every pin is asserted on that paragraph, never on the whole section. The exact text to add is under "Text to add".

### AC-01: /ticket-load goes on to /ticket-normalize under /ticket-run
Given `template/.claude/commands/ticket-load.md`
When `section(ticket-load.md, "## 5. Summary, then stop")` is read
Then an exception paragraph comes after "Write no code. Stop after the summary." and contains
"`/ticket-normalize <ID>`", "ask-once gate" and "still waiting".
Seam: the file's text, through `tests/run_continues_support.py`.

### AC-02: /ticket-normalize goes on to RED under /ticket-run
Given `template/.claude/commands/ticket-normalize.md`
When `section(ticket-normalize.md, "## Step 5: The handoff")` is read
Then an exception paragraph comes after "Stop after Step 5." and contains "`/ac-red <ID>`", "`verify-only`", "G0"
and "Step 1c"; the existing order pins of `template/.harness/tests/test_draft.py:77-81` still pass.
Seam: as AC-01.

### AC-03: /ac-red goes on to /ac-green under /ticket-run, in both RED orders
Given `template/.claude/commands/ac-red.md`
When `section(ac-red.md, "## 3. Review the tests (tdd-reviewer, RED mode)")` is read
| `[ac] red` | the paragraph contains |
| "all" | "all" (in double quotes, no backticks) and "`/ac-green <ID> AC-01`" |
| "per-ac" | "per-ac" (in double quotes) and "`/ac-green <ID> <AC>`" |
Then an exception paragraph comes after "Report the AC → test mapping and stop." and contains both rows.
Seam: as AC-01.

### AC-04: /ticket-run says the closing stops do not end the run
Given `template/.claude/commands/ticket-run.md`, where "closing stop" occurs nowhere today
When `section(ticket-run.md, "## 1. Load and normalize")` and `section(ticket-run.md, "## 2. RED and GREEN (`tdd` areas)")` are read
Then §1 has a sentence with "`/ticket-load`", "`/ticket-normalize`" and "closing stop", and §2 has "`/ac-red`" and
"closing stop" in the same paragraph as, and before, "Under this driver `/ac-green` continues to the next AC instead of stopping."
Seam: as AC-01.

### AC-05: Started by hand, each command still stops where it does today
Given the three commands
| file | closing stop, word for word | continuation target |
| ticket-load.md | "Write no code. Stop after the summary." | `/ticket-normalize <ID>` |
| ticket-normalize.md | "Stop after Step 5." | `/ac-red <ID>` |
| ac-red.md | "Report the AC → test mapping and stop. Write no production code." | `/ac-green <ID>` |
When each file is read
Then its closing stop occurs exactly once, before the exception paragraph, and its continuation target occurs only
inside that paragraph.
Seam: as AC-01. (The running copy `.claude/` staying unchanged is proven by G0-scope, `h scopecheck`, not a test.)

### Text to add
- `ticket-load.md`, after "Write no code. Stop after the summary.":
  > Under `/ticket-run`, the summary does not end the run. An ask-once gate still waiting for an answer stops it,
  > as above; otherwise continue with `/ticket-normalize <ID>`.
- `ticket-normalize.md`, after "Stop after Step 5.":
  > Under `/ticket-run`, do not stop here: continue with RED, `/ac-red <ID>`, in the order `/ticket-run` §2 gives.
  > A `verify-only` area has no RED: go on to the gates, G0 first. The approval of Step 1c still stops the run
  > until the human answers.
- `ac-red.md`, after "Report the AC → test mapping and stop. Write no production code.":
  > Under `/ticket-run`, do not stop here: continue with GREEN. With `[ac] red = "all"` that is
  > `/ac-green <ID> AC-01`, then each AC in order; with `"per-ac"` it is `/ac-green <ID> <AC>` for the same AC.
- `ticket-run.md` §1, after "Their pauses stand under this driver: …": "Their closing stop (`/ticket-load`'s
  "Stop after the summary", `/ticket-normalize`'s "Stop after Step 5") does not end the run: go on to the next
  command."; §2, as its own line directly above the `/ac-green` line (no blank line between): "Under this driver `/ac-red`'s closing stop does not end the run
  either: GREEN follows."

## allowed_paths (approved)
- `template/.claude/commands/ticket-load.md`: AC-01
- `template/.claude/commands/ticket-normalize.md`: AC-02
- `template/.claude/commands/ac-red.md`: AC-03
- `template/.claude/commands/ticket-run.md`: AC-04
- `tests/test_run_continues_ac*.py`, `tests/run_continues_support.py`: one test file per AC, shared helper

## Scope sweep
- Tests that read the touched files: `template/.harness/tests/test_draft.py:78-90` (`ticket-normalize.md` order of
  "h state draft" / "Run **Step 2**" / "Then ask the human once" / "h state init"; `ac-red.md` "negative claim
  names its outside observation"; `ticket-run.md` no `--type gate_failure`), `test_proof_routes.py:201-207`
  ("Proof: <route>", "--ac AC-01=probe", `ticket-run.md`). Added text keeps every pinned string and order: no hit.
- Other copies of the closing sentences: only the running copy `.claude/commands/` (out of scope, moves by
  upgrade) and `template/`. No doc quotes them.
- S-01 (new public identifier): `section` lives in the new support module only; no hit.
- Other commands `/ticket-run` invokes (tdd-reviewer's check): `gate.md` ends with "Done when", no stop; `ticket-close.md`'s stops are conditional (stale base, audit exit 2) and its step 6 hands on to `/ticket-pr-review`; `ticket-pr-review.md`'s stop is the intended end of the run; the continuation and clear-review skills have none. No hit.
- Front-matter descriptions: `ticket-load.md:2` ("stop at the ask-once gate", conditional) and `ac-green.md:2` (exception at line 47): reviewed, left unchanged.

## Dependency manifest
| Dependency | Kind | Declared in | Present? | Action |
|---|---|---|---|---|
| WF-102 (the diagnosis) | Internal code | issue #132 | yes, on main | proceed |

## Impact Analysis
- Touched: four prompt files under `template/.claude/commands/` (text added after existing sentences, nothing removed) and new tests in `tests/`. No code, no config, no schema: not structural, so no architecture-reviewer.
- Riskiest point: an agent started by hand reading the new paragraph as an order to go on. Guarded by AC-05 (every paragraph starts with "Under `/ticket-run`", the continue wording appears only there).
- Blast radius: projects that install the next harness version; the running copy here and v1.0 are unchanged. Existing prompt pins (`test_draft.py`, `test_proof_routes.py`) keep their strings and order.
- No new dependency; the manifest stands.

## Plan
RED: `tests/run_continues_support.py` (`TEMPLATE`, `section`, `exception_paragraph`, the AC-05 table) and one test file per AC, `tests/test_run_continues_ac01..05.py`, tagged `@ac(WF-132:AC-NN)`.
- [ ] AC-01: add the `ticket-load.md` paragraph (handoff "Text to add"); test AC-01.
- [ ] AC-02: add the `ticket-normalize.md` paragraph; test AC-02; `template/.harness/tests/test_draft.py` stays green.
- [ ] AC-03: add the `ac-red.md` paragraph; test AC-03.
- [ ] AC-04: add the two `ticket-run.md` sentences (§2 line directly above the `/ac-green` line); test AC-04.
- [ ] AC-05: green once AC-01..03 are in (no extra production change).
- [ ] Paid check (owner's option B): after GREEN, 3 model trials of `bench/tasks/plain-feature` at this branch's commit through `smoke.run_trial` with the harness agent, cost cap $0.30 each, claude-sonnet-5-5, subscription auth; clock checked first. A trial that reaches the cap went past `/ticket-load` (the early stop cost about $0.10). Script and results in `evidence/WF-132/`.
Gates: G0, G0-scope, G0b, G1 N/A, G2 (tdd-reviewer final; no security or architecture trigger).

## Progress
- 2026-12-15: loaded; branch `feat/132-ticket-run-continues` from main f2c8723; draft ACs; tdd-reviewer plan NEEDS_REVISION then READY; approved (pause dc8bf6d21972, option B).
- RED 020f5e0 (tdd-reviewer RED READY); GREEN 85590a4 AC-01, b6cae6a AC-02, 3f9f6e2 AC-03, a28695e AC-04; AC-05 green with no further change. One attempt each.
- Gates at a28695e: G0 0, G0-scope 0, G0b GREEN (672 tests OK, 34 skipped; selftest 471 OK), G1 N/A (not configured), G2 tdd-reviewer final READY, `h gate full` GREEN.
- Paid check: 3 trials, $1.13, all past `/ticket-load` (`evidence/WF-132/paid-check.md`).

## Current state
PR #147 open at a28695e; cross-family review 0 findings; CI green. Merge pause b19456092784. G1: N/A (not configured).

## Next steps
The PR and its cross-family review; the human merges.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| — | none: no leftover item (the running copy moves by `install.py --upgrade` after a tag, as for every template change) | — | — |

## Agent Outputs

### 2026-12-15T11:15:56+00:00 — tdd-reviewer <!-- agent-json:c3456d5089 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The Then-step says what the paragraph means ('says the summary does not end the run', 'an ask-once gate still waiting stops it', 'otherwise continue'), not which text it must contain. Two test authors would write different assertions, so the AC is not binary as written.",
        "The scoping is fine: '## 5. Summary, then stop' is the last section (template/.claude/commands/ticket-load.md:69-77), so section() reads to EOF. Ordering is testable: the paragraph's index must come after 'Write no code. Stop after the summary.' (line 77)."
      ],
      "route": "none recorded (G1 N/A, [runtime] not configured)",
      "route_plausible": true,
      "suggested_fix": "Pin literals. Within section('ticket-load.md', '## 5. Summary, then stop'), a paragraph that starts with 'Under `/ticket-run`' comes after the index of 'Write no code. Stop after the summary.' and contains '`/ticket-normalize <ID>`' and 'ask-once gate'. Also pin the condition word (for example 'still waiting'), so that deleting the pause clause fails the test.",
      "testable": false
    },
    {
      "ac": "AC-02",
      "issues": [
        "Same problem as AC-01: 'says to continue with RED as /ticket-run §2 orders it', the verify-only branch and the 'Step 1c approval still stops' clause have no literal strings to assert.",
        "Good: the AC covers the verify-only edge case, which is the one alternative branch."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "Within section('ticket-normalize.md', '## Step 5: The handoff'), after 'Stop after Step 5.', a paragraph that starts with 'Under `/ticket-run`' contains '`/ac-red <ID>`', '`verify-only`' together with a gate word (for example 'G0'), and 'Step 1c'. Also add one ordering assertion: the existing test_draft.py:77-81 order pins still hold. They do today, but name it.",
      "testable": false
    },
    {
      "ac": "AC-03",
      "issues": [
        "'in the order /ticket-run §2 gives' cannot be asserted. §2 (template/.claude/commands/ticket-run.md:72-74) has two orders. Under red='all', /ac-red covers every AC and is followed by /ac-green AC-01. Under red='per-ac', /ac-red <ID> AC-NN is followed by /ac-green for that same AC. The AC does not say which one the paragraph must name, so the per-ac edge case is uncovered.",
        "The closing sentence is 'Report the AC → test mapping and stop. Write no production code.' (ac-red.md:59). It shares a line with 'Done when:'. The test must locate it by substring, not by whole line."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "Within section('ac-red.md', '## 3. Review the tests (tdd-reviewer, RED mode)'), after 'Report the AC → test mapping and stop.', a paragraph that starts with 'Under `/ticket-run`' contains '`/ac-green <ID>`' and names both modes: '`[ac] red`' or 'per-ac', and for per-ac, the same AC ('`/ac-green <ID> <AC>`').",
      "testable": false
    },
    {
      "ac": "AC-04",
      "issues": [
        "'§1 says the closing stops … do not end the run (only their pauses do)' and '§2 says /ac-red's closing stop does not either' have no literal to assert.",
        "§1 already contains 'Their pauses stand under this driver' (ticket-run.md:54). An assertion on 'pauses' alone would be green before the change, so it could not show RED. The assertion must target the new words."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "In section('ticket-run.md', '## 1. Load and normalize'), assert a sentence containing both '`/ticket-load`' and '`/ticket-normalize`' plus a new pinned phrase that is absent from main today (for example 'closing stop'). In section('ticket-run.md', '## 2. RED and GREEN (`tdd` areas)'), assert '`/ac-red`' and that phrase on the line next to 'Under this driver `/ac-green` continues'. Confirm the RED trace: the phrase must not occur in the file today.",
      "testable": false
    },
    {
      "ac": "AC-05",
      "issues": [
        "Deletion sensitivity of the text part is acceptable. Deleting or rewording any closing stop fails the presence check. Dropping the 'Under `/ticket-run`' prefix fails the starts-with check. Moving the paragraph ahead of the stop fails the ordering check. The test is also red before the change, because no exception paragraph exists yet. Make sure 'before its exception paragraph' is a real index comparison, and that the exception lookup fails with a clear message when nothing is found, not with ValueError from str.index.",
        "Add one assertion so that the 'still stops' half is not vacuous: no new unconditional continue wording appears outside the 'Under `/ticket-run`' paragraph. For example, '/ticket-normalize <ID>' occurs in ticket-load.md only inside that paragraph. Without it, an edit that also changed the stop to 'Continue with /ticket-normalize' elsewhere in the section would stay green.",
        "'nothing under .claude/ (the running copy) changes', with the seam `git diff --name-only origin/main...HEAD`, is not hermetic. It depends on an origin/main ref, which may be missing in a shallow CI checkout. It also becomes vacuous once the branch is merged or rebased, since the diff is empty. G0-scope already proves it: `.claude/**` is outside allowed_paths, so `h scopecheck` and the write guard refuse it. A unit test on git state is the wrong layer."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "Keep the table rows as the test's data. Assert, for each file: the closing stop occurs exactly once (count == 1), its index is less than the index of the paragraph that starts with 'Under `/ticket-run`', and the continuation target ('/ticket-normalize <ID>', '/ac-red <ID>', '/ac-green <ID>') occurs only inside that paragraph. Move 'the running copy is unchanged' out of the Then-step to G0-scope (`h scopecheck <ID>` exit 0), or state it as a scopecheck check rather than a test.",
      "testable": false
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The sweep does not record the other commands /ticket-run invokes. I checked them. template/.claude/commands/gate.md ends with 'Done when' (line 45) and has no stop. ticket-close.md's stops are conditional ('Stop and say so' on a stale base, line 63; 'stop and ask' on audit exit 2, line 75), and its step 6 (line 90) hands on to /ticket-pr-review itself. ticket-pr-review.md's stop (line 179) is the intended end of the run. The skills it uses (continuation, clear-review) have no unconditional stop. So the result is no hit, but record it. Two existing frontmatter descriptions also carry stop wording that /ticket-run does not override: ticket-load.md:2 ('and stop at the ask-once gate', conditional) and ac-green.md:2 ('Stop for review before the next AC', existing, with its exception at line 47). Record them as reviewed and left unchanged, or decide whether ticket-load's description needs the qualifier.",
      "suggested_name": "n/a (sweep row)",
      "target": "work/handoffs/harness/WF-132-ticket-run-continues.md (Scope sweep)"
    },
    {
      "blocking": false,
      "missing": "The helper must fail loudly when the heading is missing or appears twice, not return ''. An empty section would make the negative checks pass vacuously ('continuation target occurs only inside the paragraph'). It must also end a section at the next heading of the same or a higher level only. Today the target sections in ticket-load and ac-red run to EOF, but the §1 and §2 sections in ticket-run.md do not.",
      "suggested_name": "test_section_raises_on_missing_heading (or an assertion inside each AC test)",
      "target": "tests/run_continues_support.py::section"
    },
    {
      "blocking": true,
      "missing": "No AC covers the [ac] red = 'per-ac' path, where /ac-red <ID> AC-NN goes on to /ac-green for that same AC (ticket-run.md:74).",
      "suggested_name": "test_ac_red_exception_names_per_ac_continuation",
      "target": "AC-03 per-ac order"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned at tests/run_continues_support.py and covered by allowed_paths. It should locate template/.claude/commands through Path(__file__).resolve().parents[1] / 'template', because [ac] run cd's into tests/ (.harness/config.toml:33). The repository already has this one-file-per-AC pattern, for example tests/test_bench_commit_ac01.py with tests/bench_commit_support.py. Planned in scope, not blocking.",
      "requirement": "Shared section(file, heading) helper",
      "status": "MISSING"
    },
    {
      "notes": "To be written in RED. The glob tests/test_run_continues_ac*.py fits [ac] run, which runs whole files. Existing prompt pins (template/.harness/tests/test_draft.py:77-90, test_proof_routes.py:201-207) must stay green: added text only, so no conflict.",
      "requirement": "One test file per AC (tests/test_run_continues_acNN.py)",
      "status": "MISSING"
    },
    {
      "notes": "It opens in the checkout. It is WF-102's evidence, cited as context only; no AC's proof rests on it.",
      "requirement": "Cited evidence: work/handoffs/harness/evidence/WF-102/cap-run/first/diagnosis.md",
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

### 2026-12-15T11:17:48+00:00 — tdd-reviewer <!-- agent-json:a7c8ea5a3f -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "Resolved: the literals are now pinned. Note for RED: 'ask-once gate' and 'still waiting' already occur in the same section, at template/.claude/commands/ticket-load.md:75, before the closing stop. If the assertion is scoped to the section and not to the exception paragraph, those two pins are green on main and do not notice deletion. '`/ticket-normalize <ID>`' does not occur in the file today; line 63 has only '`/ticket-normalize`'. So RED is real, provided the paragraph lookup is the thing that fails. All three literals appear in the Text to add."
      ],
      "route": "none recorded (G1 N/A, [runtime] not configured)",
      "route_plausible": true,
      "suggested_fix": "In the AC-01 test, assert on the paragraph text found by the 'Under `/ticket-run`' lookup, never on section().",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Resolved. '`/ac-red <ID>`' and '`verify-only`' are absent from ticket-normalize.md today. 'G0' and 'Step 1c' appear elsewhere in the file (lines 8, 139, 163) but not in '## Step 5: The handoff' (lines 190-195), so a paragraph-scoped test is RED. All four literals appear in the Text to add. 'Stop after Step 5.' occurs once (line 195). The Text to add comes at EOF and contains none of 'h state draft', 'Run **Step 2**', 'Then ask the human once' or 'h state init'. str.index takes the first occurrence, so the pins at template/.harness/tests/test_draft.py:77-81 and test_proof_routes.py:201-202 stay green."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [
        "Resolved: the per-ac row closes the earlier blocking gap. '`/ac-green <ID>`' and '\"per-ac\"' are absent from ac-red.md today. '\"all\"' occurs at ac-red.md:28 (section 1), outside section 3. All four literals appear in the Text to add. Notation risk, not blocking: the literal to pin is '\"all\"' with its double quotes but without backticks. The Text to add has `[ac] red = \"all\"`, so a test that pins '`\"all\"`' with backticks would never go green. '`\"per-ac\"`' with backticks does appear, but pin it without them for symmetry.",
        "The closing stop shares line 59 with the end of 'Done when:'. Find it by substring, which the AC already implies."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "Write the row literals as \"all\" and \"per-ac\" (quotes, no backticks) in the AC table.",
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [
        "Resolved. 'closing stop' occurs nowhere in ticket-run.md today, so RED is real. The §1 sentence in the Text to add contains '`/ticket-load`', '`/ticket-normalize`' and 'closing stop'. Its quoted fragments have no internal period, so a sentence split on '. ' holds. It will wrap across lines inside the §1 paragraph, so the helper must normalise whitespace before it splits sentences.",
        "Placement risk for GREEN: the Then-step needs the §2 sentence on the line immediately before 'Under this driver `/ac-green` continues…' (ticket-run.md:76). The Text to add says only 'before the `/ac-green` line'. A blank line between them, which is natural markdown for a new paragraph, makes the 'line before' blank, and the test stays red after a correct edit. That costs a GREEN attempt.",
        "Headings '## 1. Load and normalize' (line 53) and '## 2. RED and GREEN (`tdd` areas)' (line 69) each occur once and end at the next '## '. ticket-run.md:90 (`--type gate_failure`) and :208 (prepare before evaluator) are not affected."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": "In the Text to add, say: insert the §2 sentence as its own line directly above line 76, with no blank line between, so the two lines form one paragraph. Or relax the Then-step to 'in the same paragraph as, and before'.",
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [
        "Resolved. Each closing stop occurs exactly once today: ticket-load.md:77, ticket-normalize.md:195 and ac-red.md:59. None of the continuation targets occurs in its file today: '/ticket-normalize <ID>' in ticket-load.md, '/ac-red <ID>' in ticket-normalize.md, '/ac-green <ID>' in ac-red.md. So the 'only inside the paragraph' check prevents unconditional continue wording outside the paragraph and is RED before the change. The git-diff Then-step has moved to G0-scope, as the first round asked."
      ],
      "route": "none recorded (G1 N/A)",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The contract defines section() but not the paragraph lookup. Every paragraph in the Text to add spans two or more lines. The lookup must split on blank lines and join the lines inside one paragraph. A line-by-line search finds only the first line, so pins on the second line ('ask-once gate', 'G0', 'Step 1c', the per-ac target) stay red after a correct edit. It must also fail with a clear message when no paragraph starts with 'Under `/ticket-run`', not with ValueError from str.index.",
      "suggested_name": "exception_paragraph(section_text) in run_continues_support.py",
      "target": "tests/run_continues_support.py (exception-paragraph lookup)"
    },
    {
      "blocking": false,
      "missing": "The heading scan should skip lines inside fenced code blocks. A '#' comment line in a bash block would otherwise end a section early. None of the four target sections has one today, so this is a robustness note only.",
      "suggested_name": "n/a (helper note)",
      "target": "tests/run_continues_support.py::section"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned at tests/run_continues_support.py and covered by allowed_paths. It is written in RED; the contract is stated in the handoff. It should locate template/.claude/commands through Path(__file__).resolve().parents[1] / 'template', because [ac] run cd's into tests/ (.harness/config.toml:33).",
      "requirement": "Shared section()/paragraph helper",
      "status": "INCOMPLETE"
    },
    {
      "notes": "Written in RED. The glob in allowed_paths fits [ac] run, which runs whole files.",
      "requirement": "One test file per AC (tests/test_run_continues_acNN.py)",
      "status": "INCOMPLETE"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md defines no ids today (comment only). S-01 is recorded anyway. The first-round sweep gap (the other commands /ticket-run invokes, and the front-matter descriptions) is now recorded in the handoff.",
      "requirement": "Scope-sweep ids",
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

### 2026-12-15T11:25:56+00:00 — tdd-reviewer <!-- agent-json:fa59327ae3 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "GREEN-placement note, not a helper defect. I traced the Text to add through the helpers, assuming each paragraph is inserted as its own paragraph after the closing stop with a blank line before it. It passes in every case. Each paragraph is split on blank lines and flattened with ' '.join(split()), and the result is an exact substring of flat(section) and of flat(read(file)). So body.index(para) works and lands after body.index(stop). This holds for ticket-load.md:77, ticket-normalize.md:195 and ac-red.md:59, each of which is the end of the file. How the lines wrap does not matter, even inside a backtick span such as `/ac-green <ID> AC-01`. Two edits would make a correct change fail: (a) writing the text with the handoff's '> ' blockquote markers, because the paragraph then starts with '> Under' and not 'Under `/ticket-run`'; (b) adding it to the closing-stop paragraph with no blank line, which gives the same failure. The handoff should tell the GREEN author: plain text, blank line before it, no '>'.",
      "suggested_name": "n/a (GREEN note)",
      "target": "tests/run_continues_support.py:64-72 (paragraphs / exception_paragraph), applies to AC-01, AC-02, AC-03, AC-05"
    },
    {
      "blocking": false,
      "missing": "Checked and correct. If the §2 sentence goes on its own line directly above ticket-run.md:76 with no blank line between, the two lines form one paragraph. That paragraph is the only one that contains ACGREEN. The text before ACGREEN contains '`/ac-red`' (as a substring of '`/ac-red`'s') and 'closing stop'. The '`/ac-red <ID>`' list items at lines 73-74 sit in a separate paragraph and do not match '`/ac-red`' anyway. If a blank line is left between the two lines, the test stays red with today's message ''`/ac-red`' not found in '''. The handoff already says 'no blank line'. For §1: the sentence split (?<=[.!?])\\s+ keeps the new sentence whole, because its quoted fragments ('Stop after the summary', 'Stop after Step 5') have no internal period. It contains '`/ticket-load`' (inside '`/ticket-load`'s'), '`/ticket-normalize`' and 'closing stop'. Wherever the sentence lands in §1, the test passes. The bash fence at lines 59-61 holds no heading.",
      "suggested_name": "n/a (verified)",
      "target": "tests/test_run_continues_ac04.py:23-30"
    },
    {
      "blocking": false,
      "missing": "Checked and correct. The ac-red target is '`/ac-green <ID>' with no closing backtick, which is the right choice: it occurs twice in the added paragraph ('<ID> AC-01`', '<ID> <AC>`'), and a pin that ended in '<ID>`' would never match. Grep over template/.claude/commands finds none of the three targets in its own file today. ticket-load.md has only '`/ticket-normalize`' (line 63), with no <ID>. ticket-normalize.md has no '`/ac-red <ID>`'. ac-red.md has no '/ac-green'. So body.count(target) == para.count(target) holds after GREEN (1, 1 and 2), and each closing stop occurs exactly once. Residual weakness, not blocking: continue wording written without backticks outside the paragraph (for example '/ticket-normalize <ID>' with no backticks) would get past the count. That is acceptable for prompt text.",
      "suggested_name": "n/a (verified)",
      "target": "tests/run_continues_support.py:17-21 (STOPS) and tests/test_run_continues_ac05.py:14-19"
    },
    {
      "blocking": false,
      "missing": "None found. I checked each removal or change in turn. (1) Remove any one of the three added paragraphs: exception_paragraph raises TextError, so AC-01/02/03 fail and the matching AC-05 subTest fails. (2) Drop the 'Under `/ticket-run`' prefix: same failure. (3) Move a paragraph ahead of the stop: the assertLess at support.py:90 and at ac05.py:16 fails. (4) Remove any one pinned literal: assert_holds fails, because every pin is checked on the paragraph and not on the section. This matters because 'ask-once gate' and 'still waiting' already occur at ticket-load.md:75. (5) Remove the §1 sentence: no sentence matches, because 'closing stop' occurs nowhere else. (6) Remove the §2 line: 'before' is empty and the test fails. (7) Reword or duplicate a closing stop: the count == 1 check fails. One exception: test_run_continues_ac02.py:14-19 is a preservation pin and is green today. That is intended, and the file is still red overall through its first test.",
      "suggested_name": "n/a (verified)",
      "target": "deletion sensitivity, all five files"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/run_continues_support.py. TEMPLATE comes from Path(__file__).resolve().parents[1], so it works when run from tests/. It rejects a heading that is missing or duplicated, skips fenced code, and its TextError subclasses AssertionError, so a failure is an assertion and not a collection error.",
      "requirement": "Shared section()/exception_paragraph()/flat() helper",
      "status": "EXISTS"
    },
    {
      "notes": "tests/test_run_continues_ac01.py through ac05.py. Each carries the tag of exactly one AC (ac02 has two tests, both tagged AC-02). They only read files: hermetic and independent of file order.",
      "requirement": "One test file per AC",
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

### 2026-12-15T11:53:00+00:00 — tdd-reviewer <!-- agent-json:2517a8f5d8 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "None. Deletion-sensitive: removing the paragraph or its 'Under `/ticket-run`' prefix makes exception_paragraph raise TextError (tests/run_continues_support.py:68-72). That fails tests/test_run_continues_ac01.py:9 and the ticket-load subTest of tests/test_run_continues_ac05.py:9. Dropping any of '`/ticket-normalize <ID>`', 'ask-once gate' or 'still waiting' fails ac01.py:12. The pins are checked on the paragraph only, so the same words at ticket-load.md:75 do not hide a deletion. The text matches the handoff's Text to add word for word.",
      "suggested_name": "n/a (verified)",
      "target": "template/.claude/commands/ticket-load.md:79-80"
    },
    {
      "blocking": false,
      "missing": "None. Deletion-sensitive: removing the paragraph fails tests/test_run_continues_ac02.py:9 and the ac05 subTest. Removing any of '`/ac-red <ID>`', '`verify-only`', 'G0' or 'Step 1c' fails ac02.py:12. The text matches word for word. Note: ac02.py:14-19 checks that the existing test_draft.py order is unchanged. It passed before the change too, so it is not deletion-sensitive by design. That is acceptable because ac02.py:9 carries the AC.",
      "suggested_name": "n/a (verified)",
      "target": "template/.claude/commands/ticket-normalize.md:197-199"
    },
    {
      "blocking": false,
      "missing": "None. Deletion-sensitive: removing the paragraph fails tests/test_run_continues_ac03.py:12 and the ac05 subTest. Removing either RED order ('\"all\"' with '`/ac-green <ID> AC-01`', or '\"per-ac\"' with '`/ac-green <ID> <AC>`') fails its own subTest at ac03.py:16-17. The text matches word for word, including the backticks around `[ac] red = \"all\"` and `\"per-ac\"`.",
      "suggested_name": "n/a (verified)",
      "target": "template/.claude/commands/ac-red.md:61-62"
    },
    {
      "blocking": false,
      "missing": "None. Deletion-sensitive: 'closing stop' occurs nowhere else in §1, so removing the sentence leaves no match and tests/test_run_continues_ac04.py:16-21 fails. The sentence has no period inside it, so the split on (?<=[.!?])\\s+ keeps it whole, and it contains '`/ticket-load`', '`/ticket-normalize`' and 'closing stop'. It sits right after 'Their pauses stand under this driver: …', as approved. The text matches word for word.",
      "suggested_name": "n/a (verified)",
      "target": "template/.claude/commands/ticket-run.md:55-57"
    },
    {
      "blocking": false,
      "missing": "None. Deletion-sensitive: the line is directly above :78 (the ACGREEN line) with no blank line between, so the two lines form one paragraph. Removing it, or adding a blank line between them, leaves no '`/ac-red`' or 'closing stop' before ACGREEN, and ac04.py:29-30 fails. The text matches word for word.",
      "suggested_name": "n/a (verified)",
      "target": "template/.claude/commands/ticket-run.md:77"
    },
    {
      "blocking": false,
      "missing": "None. The three stops each appear once and in the same words: ticket-load.md:77 'Write no code. Stop after the summary.', ticket-normalize.md:195 'Stop after Step 5.' and ac-red.md:59 'Report the AC → test mapping and stop. Write no production code.'. Each comes before its exception paragraph. Each continuation target appears only inside that paragraph; the counts match. Rewording or repeating a stop, moving a paragraph above its stop, or adding the target outside the paragraph each fails a test. The front-matter descriptions (ticket-load.md:2, ac-green.md:2) were left unchanged, as the scope sweep recorded. Known limit, not blocking (the RED review accepted it): the pins are literals. A continue instruction written without backticks outside the paragraph, or a paragraph reworded to mean the opposite while keeping every pinned string, would stay green.",
      "suggested_name": "n/a (verified)",
      "target": "AC-05 by-hand stops (tests/test_run_continues_ac05.py:11-19)"
    }
  ],
  "infrastructure": [
    {
      "notes": "It finds files from Path(__file__).resolve().parents[1], fails loudly on a missing or repeated heading, and skips fenced code. TextError subclasses AssertionError, so a failure is an assertion and not a collection error. It follows the existing pattern of tests/bench_commit_support.py.",
      "requirement": "Shared helper tests/run_continues_support.py (section, paragraphs, exception_paragraph, flat, STOPS/SECTIONS)",
      "status": "EXISTS"
    },
    {
      "notes": "Each file carries tags of exactly one AC. The tests only read files, so they are hermetic and do not depend on order. No new public entry point needs a test: the change is prompt text, and the helper is test-only. Nothing lowers the coverage floor. No review-focus invariant (R-01..R-03) is touched: no imports, no private content, no guard or hook change.",
      "requirement": "One test file per AC (tests/test_run_continues_ac01..05.py)",
      "status": "EXISTS"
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

## Post-mortem
### What went well
- The approved "Text to add" was written into the handoff before RED, so GREEN took one attempt per AC.
- The paid check was cheap and direct: a $0.30 cap separates an early stop (about $0.10, no signal store) from a run that goes on.

### What went wrong
- The tdd-reviewer's G2 verdict was filed under phase `green`, because `h state set-phase --phase g2` ran after the agent; `h verdict require --phase g2` refused until the phase was set and the verdict filed again.
- The first draft ACs described meaning, not words; the plan review sent them back, and the per-ac RED order was missing.

### Lessons
- For a prompt change, pin the exact sentences in the ACs and write the text to add into the plan; check pins on the new paragraph, not the section, when the same words occur nearby.
- Set the phase before invoking a phase's reviewer.

### Memory queue
- `benchmark-plan.md`: WF-132 done: the step commands say `/ticket-run` goes on past their closing stop; 3 capped trials ($1.13) all reached `/ticket-normalize`; v1.0 keeps the old text, so a run with v1.0 as base can still stop early on that side. Next suggested: #107 (paid, about $24, not approved).
