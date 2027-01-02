# WF-183: Skills: write_view.py writes the board's Mermaid source unescaped

## Consumer Summary
- Interface (unchanged): `write_view.py <approved board.html> <out.md> <view-slug> <title> <lead sentence> [image]`
  in `template/.claude/skills/system-sketch/scripts/`.
- Invariant: the view's mermaid block is the board's `<pre class="mermaid">` text decoded **once**
  (`html.unescape` after slicing), as a browser's `textContent` reads it: `--&gt;` → `-->`,
  `&amp;gt;` → `&gt;`, and an escaped `&lt;/pre&gt;` inside a label does not end the block.
- Invariant (pinned, unchanged): with the image argument, the view holds `![<title>](<image>)` and
  no mermaid block.
- Gotcha: the slice takes the **last** `<pre class="mermaid">` (the template's header comment
  mentions one); a board with no such element at all would still yield the whole file as `mer`
  (the real template always has it; see Follow-ups).
- Tests: `tests/test_write_view_ac01..03.py`, helper `tests/write_view_support.py` (fills the real
  `assets/board-template.html`, runs the script as a subprocess).

## Context
`template/.claude/skills/system-sketch/scripts/write_view.py` copies the board's `<pre class="mermaid">`
block as HTML text, so `-->` lands in the view file as `--&gt;` and the diagram does not render.
The fix unescapes the block once, the way a browser's `textContent` reads it (issue #210, first part).

## Diagnosis (bug ticket)
1. **Reproduce:** `python3 template/.claude/skills/system-sketch/scripts/write_view.py <board> out.md context Context "Lead."`
   on `evidence/WF-183/repro-board.html` exits 0 and writes `A --&gt; B` and `C -- "x &amp; y" --&gt; D`
   (`evidence/WF-183/repro-before.txt`).
2. **Smallest failing input:** a board with the `id="data"` JSON `{"project": "Demo"}` and a Mermaid
   block of one edge `A --&gt; B`; the fixture above is that plus one `&amp;` label.
3. **Hypotheses:**
   - H1 the script slices the raw HTML and never unescapes it. Ruled out if the board bytes hold a
     literal `-->`. Observed: the board holds `--&gt;` (valid HTML, as the board author must escape
     `<` and `&`), the script copies it verbatim (`write_view.py:7`). **Confirmed.**
   - H2 the board author double-escapes. Ruled out if one `html.unescape` gives valid Mermaid:
     `html.unescape('A --&gt; B')` → `A --> B`. Ruled out.
   - H3 an encoding problem on read. Ruled out: entities are ASCII and the rest of the file is intact.
   - H4 the split picks the wrong `<pre>`. Ruled out: the output holds the board's own block.
4. AC-01 is the regression test for H1 and fails before the fix.

## Impact Analysis
- Touches: `write_view.py` (one line, plus `import html`); new `tests/test_write_view_ac0N.py` files and a
  `tests/write_view_support.py` helper. Riskiest: unescaping more than once (a label that means a
  literal `&gt;` would lose it): AC-03 pins exactly one pass. Blast radius: the system-sketch skill only;
  nothing in `.harness/bin` imports it. `tests/` is not listed by `tools/module_view.py`, so
  `docs/architecture-implementation.md` is untouched.
- Dependency manifest:
  | Dependency | Kind | Declared in | Present? | Action |
  |---|---|---|---|---|
  | `html` (stdlib) | External package | ticket Scope | yes (stdlib) | proceed |

## Plan (by AC)
Support: `tests/write_view_support.py` fills the real `assets/board-template.html` ({{DATA}} with
`{"project": "Demo"}`, {{MERMAID}} with the block), writes it to a temp dir, runs `write_view.py`
(found from `__file__`) with `sys.executable`, returns the exit code and the out.md text, and
extracts the fenced mermaid block.
- AC-01: fix `write_view.py`: `import html`; `mer=html.unescape(t.split(...)[-1].split('</pre>')[0]).strip()`
  (unescape after the slice). Test `tests/test_write_view_ac01.py`.
  - [x] mutant `mutants/WF-183-AC-01-no-unescape.diff`: the `mer=` line without `html.unescape(...)`.
- AC-02: no production change (regression pin). Test `tests/test_write_view_ac02.py`.
  - [x] mutant `mutants/WF-183-AC-02-no-image.diff`: `if img:` becomes `if False:`.
- AC-03: covered by the AC-01 fix (single unescape after slicing). Test `tests/test_write_view_ac03.py`.
  - [x] mutant `mutants/WF-183-AC-03-double-unescape.diff`: `html.unescape(html.unescape(...))`.
Not structural (one line in a skill script, tests in the existing `tests/` convention): no architecture-reviewer.

## Progress
- [x] Load: branch `fix/WF-183-write-view-unescape` from `66ce47b`; no dependencies.
- [x] Diagnosis: H1 confirmed (above).
- [x] Normalize: tdd-reviewer READY (plan); ACs, routes and allowed_paths approved (pause a8a59edeeeaa, `A`); guard armed. Ticket file updated; `h ticket sync` not run (fleet worker).
- [x] RED: `h trace WF-183 --expect red` exit 0; AC-01 and AC-03 fail on assertions (escaped text), AC-02 green pin. tdd-reviewer RED: READY (one non-blocking note, applied: the helper reads and writes the board as UTF-8).
- [x] GREEN: AC-01 `a26c3ab` (fix + helper + test), AC-02 `88acfaa`, AC-03 `d0929d9`; each `h commit --ac` on its first attempt. Inline clear-review: no findings (one line, in scope, a single decode after the slice, same terse style as the script).
- [x] G0 `h trace WF-183` exit 0; G0-scope `h scopecheck WF-183` exit 0, no violations.
- [x] G0b `h gate g0b WF-183`: GREEN (discover 752 tests OK, skipped=34; selftest 483 OK).
- [x] Mutants: `h mutant` prints `"result": "killed"` for AC-01 (no-unescape), AC-02 (no-image), AC-03 (double-unescape), each by the AC's assertion; `git status` clean for write_view.py after each.
- G1: N/A (not configured)
- [x] G2: tdd-reviewer final READY (deletion-sensitive for all three ACs, no findings); `h verdict require WF-183 tdd-reviewer --phase g2` exit 0; `h gate full WF-183`: G2 GREEN (full[0] rc=0: discover, selftest 483 OK, module_view --check).

## Current state
- Merged: PR #216 as 3c7d029dee58; `h review finalize` set `done` and released the guard; merge pause resolved `merged`; Memory queue applied.
- PR review: 6 lenses, 0 findings (review 6591271700 at d0929d948cb1); `h review final` recorded d0929d948cb1; CI green (selftest, smoke). Merge pause `cf6da8d9479f` open: waiting for the human's merge.
- Close: follow-ups routed (pause e871082649b5: A, all dropped); `h scopecheck` exit 0; base is the tip of origin/main; `h audit` exit 0 (no findings); PR #216 open; status `in_review`.
- Blockers: none. C3 reached (G2 green, before /ticket-close). Commits on the branch: `a26c3ab`, `88acfaa`, `d0929d9`.
- Decisions: unescape once with `html.unescape`, after slicing: a browser's `textContent`, which Mermaid reads, decodes once; unescaping the whole file would let an escaped `&lt;/pre&gt;` end the slice early.
- Off the branch (chore PR after merge): ticket file, this handoff, `evidence/WF-183/`, `mutants/WF-183-AC-0*.diff`, `work/signals/`.

## Do-NOT-redo
- none

## Next steps
1. none: the chore PR ships this handoff.

## Resume with
- `/ticket-run WF-183`

## Environment & constraints
- Test: `cd tests && PYTHONPATH="$PWD/../bin" python3 -m unittest -q test_write_view_ac01`
- allowed_paths: `template/.claude/skills/system-sketch/scripts/write_view.py`, `tests/test_write_view_ac*.py`, `tests/write_view_support.py`

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | tdd-reviewer plan verdict: no `<pre class="mermaid">` at all yields the whole file (`write_view.py:7`) | drop: boards come only from the template, which always has the element (pause e871082649b5) | — |
| FU-2 | tdd-reviewer RED note: default encoding in `write_view.py` open calls | drop: out of scope; UTF-8 default on Linux/macOS with Python 3.11+ (pause e871082649b5) | — |
| FU-3 | post-mortem: `h mutant` reports killed for an unparseable mutant with a subprocess seam | drop: in the post-mortem for /harness-retro (pause e871082649b5) | — |

## Agent Outputs
<!-- appended by the SubagentStop hook -->

### 2027-01-02T14:56:20+00:00 — tdd-reviewer <!-- agent-json:e439676c18 -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [
        "The Then-step says the block contains no `&lt;`, but the fixture has no `&lt;`, so that part of the assertion can never fail. This is minor.",
        "The mutant is named by line 7, but the fix adds `import html` and may move lines. Name the mutant by its content (`mer=` without `html.unescape`), not by the line number."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add a third fixture line `E &lt;--&gt; F` and expect `E <--> F`, so each of the three banned entities is decoded from a real input. This is optional.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "The planned fixture has no `<pre class=\"mermaid\">` element at all. The real board never looks like that: template/.claude/skills/system-sketch/assets/board-template.html:91 always has `<pre class=\"mermaid\">{{MERMAID}}</pre>`, and leaves it empty for image, use-case and quality views (lines 10-12). So today's pin only covers a board shape that does not occur. The route does reach the AC: with no `<pre>`, write_view.py:7 returns the whole file, so the `if False:` mutant writes a ```mermaid block and drops the image link, and the pin fails.",
        "Ticket Scope (work/tickets/WF-183.md:18) puts the script's other output out of scope, and this AC pins only existing behaviour. That is fine as a regression guard."
      ],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Make the Given match the real shape: a board whose `<pre class=\"mermaid\"></pre>` is empty, or keep the current row and add that one. Expect `![Context](context.svg)` and no ```mermaid line.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": null,
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "There is no error-case AC. The stated reason (failure paths are the script's other output, out of scope per work/tickets/WF-183.md:18) is accepted. Not blocking.",
      "suggested_name": null,
      "target": "template/.claude/skills/system-sketch/scripts/write_view.py:7"
    },
    {
      "blocking": false,
      "missing": "Edge case: the unescape must run after the block is sliced out, not on the whole file. A label holding an escaped `&lt;/pre&gt;` would otherwise end the slice early. No AC pins that order. The planned mutant implies the right order but does not prove it.",
      "suggested_name": "test_write_view_unescapes_after_slicing_escaped_pre_close",
      "target": "template/.claude/skills/system-sketch/scripts/write_view.py:7"
    },
    {
      "blocking": false,
      "missing": "The fixture is a minimal hand-written board, not the real template. The real template has a literal `<pre class=\"mermaid\">` inside its header comment (board-template.html:10), and write_view.py:7 only works because `split(...)[-1]` takes the last match. Building the fixture from board-template.html (substituting {{DATA}} and {{MERMAID}}) would test the shape the skill actually produces.",
      "suggested_name": "test_write_view_on_filled_board_template",
      "target": "tests/write_view_support.py"
    }
  ],
  "infrastructure": [
    {
      "notes": "Planned and inside allowed_paths. It follows the existing tests/*_support.py convention and is not picked up by discover because it does not match test_*. It must find write_view.py from `__file__`, not from the current directory: `[ac] run` runs from tests/, while the full gate runs `discover -s tests` from the repository root. Run it with sys.executable and a temp dir. Creating it is RED-phase work, not a plan blocker.",
      "requirement": "Shared fixture builder and subprocess runner (tests/write_view_support.py)",
      "status": "MISSING"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-183/repro-board.html and repro-before.txt both exist. The second shows `A --&gt; B` and `C -- \"x &amp; y\" --&gt; D` written verbatim, with exit 0.",
      "requirement": "Reproduction evidence cited by the handoff",
      "status": "EXISTS"
    },
    {
      "notes": ".harness/checklists/scope-sweep.md has no item ids, so none is missing. The only other mentions of write_view are docs (system-sketch SKILL.md:96 and README.md:22), and no test pins it.",
      "requirement": "Scope sweep",
      "status": "EXISTS"
    },
    {
      "notes": "work/tickets/WF-183.md:18 names a single tests/test_write_view.py, and the file has no AC-03. AC-02 there says `Proof: pin`, not pin+mutant. Update the ticket to match the one-file-per-AC plan and the three ACs when normalizing.",
      "requirement": "Ticket text in step with the normalized plan",
      "status": "INCOMPLETE"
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

### 2027-01-02T15:02:26+00:00 — tdd-reviewer <!-- agent-json:9fe920b601 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "Not a RED helper defect, just a note: TEMPLATE.read_text() and board.write_text() use the platform default encoding. The template holds a non-ASCII character (board-template.html:136), so a Windows cp1252 locale would fail to read it. write_view.py:5 has the same limit, and on Linux and macOS Python 3.11 reads and writes UTF-8 under C/POSIX locales too (PEP 538/540), so this does not affect this project's gate.",
      "suggested_name": "(none needed; optionally pass encoding='utf-8' to read_text/write_text)",
      "target": "tests/write_view_support.py:32"
    }
  ],
  "infrastructure": [
    {
      "notes": "tests/write_view_support.py:26-36. It creates a fresh mkdtemp per call, removes it with addCleanup, and returns the exit code and the out.md text. It returns an empty string when no file was written, and the exit-code assertion runs first in every test. It is hermetic, does not depend on test order, and is not collected as a test (its name does not start with test).",
      "requirement": "helper that fills the real board template and runs write_view.py as a subprocess",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": "Checked: (1) The header comment in board-template.html:11 contains the literal text <pre class=\"mermaid\">. The script's split(...)[-1] takes the last one, which is the real slot at :91, so the fixture shape is correct. The comment writes MERMAID/DATA without braces, so str.replace fills only the slots at :80 and :91. (2) mermaid_block (write_view_support.py:38-41) uses a non-greedy multiline fence regex and returns None when there is no block, separate from an empty block. Every AC-01 and AC-03 test asserts IsNotNone before using the result, so a missing block shows up as a clear failure. (3) Negative claims (AC-01 'none of &gt;/&lt;/&amp;' at test_write_view_ac01.py:20-21; AC-02 'no mermaid block' at test_write_view_ac02.py:15) are checked in the out.md text the subprocess writes, not through the code under test. (4) There is one test file per AC, each with a single @ac tag, so the per-AC [ac] run traces do not overlap. (5) Each test fails for the intended reason: ac01 fails on the escaped '--&gt;'. ac03 fails on the still-escaped block and also separates the right fix from the plausible wrong ones: unescaping before the slice cuts the line at the decoded '</pre>', and the double-unescape mutant turns 'a &gt; b' into 'a > b'. Both make the exact list assertion at test_write_view_ac03.py:16 fail. ac02 passes at RED, as planned: it is a regression pin, and the 'if False:' mutant removes the image line asserted at :14, so the test can fail. (6) Nothing asserts on the date or other variable output.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2027-01-02T16:02:09+00:00 — tdd-reviewer <!-- agent-json:8f1a44fe25 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [],
  "deletion_sensitivity": {
    "AC-01": "Sensitive. Deleting html.unescape from write_view.py:7 (diff line 14) writes `A --&gt; B` to the view. The test then fails at tests/test_write_view_ac01.py:17 (assertIn \"A --> B\") and at :20-21 (entity absent). Matches the recorded killed mutant WF-183-AC-01-no-unescape.diff.",
    "AC-02": "Sensitive. This AC pins the existing `if img:` branch at write_view.py:9 (diff line 16); it is not new code. Replacing it with `if False:` leaves an empty mer, so the view has neither a link nor a block. The test fails at tests/test_write_view_ac02.py:13 (assertIn of the image link). Matches the killed mutant WF-183-AC-02-no-image.diff.",
    "AC-03": "Sensitive to both wrong placements. A double decode turns `a &amp;gt; b` into `a > b` and fails the exact assertEqual at tests/test_write_view_ac03.py:20 (the recorded killed mutant). Decoding before the slice (html.unescape(t).split...) turns `&lt;/pre&gt;` into a real `</pre>`, so the block is cut early and the same assertEqual fails. Either error in the new line's placement is caught."
  },
  "infrastructure": [
    {
      "notes": "tests/write_view_support.py:129-147. It fills {{DATA}} and {{MERMAID}} (template lines 80 and 91). The `<pre class=\"mermaid\">` mentioned in the header comment at template line 10 is harmless because the script keeps only the last split ([-1]). Each case writes to a fresh tempdir that cleanup removes, so the tests are hermetic.",
      "requirement": "board fixture built from the real assets/board-template.html, with the script run as a subprocess",
      "status": "EXISTS"
    }
  ],
  "mode": "final",
  "notes": [
    "Criterion 1 (new public entry point tested): no new entry point. The one changed line sits on the existing script seam, and all three tests call it as a subprocess.",
    "Criterion 2 (traceability): each AC has exactly one file with one tagged test. The tags `@ac(WF-183:AC-01..03)` match the [ac] tag format in .harness/config.toml:31, and there are no orphan tests.",
    "Criterion 3 (coverage floor): the project declares no coverage floor in AGENTS.md or [gates], and the change lowers none.",
    "Criterion 4 (placement): tests sit under tests/ as test_*.py, one file per AC. The helper is not collected by discover. The [ac] run command (cd tests; python3 -m unittest <module>) can import write_view_support from the working directory.",
    "review-focus R-01..R-03: not affected. This is a skill script; there are no layer imports, no private content and no guard or hook changes."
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
- The first AC-03 mutant diff had unbalanced parentheses, so it would have been "killed" by a
  syntax error, not the assertion. Caught by reading the diff and `ast.parse` before `h mutant`;
  regenerated. No AC attempt lost.
### Finding files
- none: the ticket named the script and line.
### Missing automated checks
- With a subprocess seam, a mutant that does not parse makes the script exit 1, the test's
  exit-code assertion fails, and `h mutant` reports `killed` (`commands/gates/mutant.py:147`). A
  syntax check of the mutated Python file before the run would catch it mechanically.
### Standards
- Decode markup once, after slicing out the fragment, never the whole document (AC-03 pins it).
### Expensive calls
- G0b `discover` took about 56 minutes under fleet load (752 tests); selftest ran twice (G0b, G2).
### Instructions that changed nothing
- none.
### Missing information
- none.
### Memory queue
- macos-test-suite-quirks.md: with a subprocess seam, a mutant that does not parse is still reported `killed`; check the mutated file with `ast.parse` first.
