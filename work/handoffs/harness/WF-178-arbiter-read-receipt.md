# WF-178: Arbiter: an answer without a read receipt is recorded as unavailable, never as advice

## Consumer Summary
- Interface: `h review arbitrate <ID> --class <c>` (`review.py` `_consult_arbiter(cfg, ...)`) writes the question to a per-consultation packet `<tmp>/question.md` ending `packet-nonce: <32 hex>` (`secrets.token_hex(16)`, fresh per call), and the prompt names it on one line ``Your question packet: `<path>` ``. `arbiter-prompt.md` takes `{packet}` (no inline `{question}` any more); a custom `[review.arbiter] command` may use `{packet}` (the path) for a read grant.
- Schema: `arbiter-schema.json` requires `packet_nonce` (`^[0-9a-f]{32}$`). `_arbiter_problems(cfg, data, nonce)` puts the receipt problem first (`did not read its packet`), then the schema problems.
- Invariants: an answer without a receipt, with a wrong one, a replayed one, or not a JSON object is a `BlockedError` → `ask.ask` records `arbiter_status = "unavailable"` with `arbiter_reason`, no `arbiter` field, and prints `No arbiter answer (unavailable). Ask the human without one.` An answered record's `arbiter` holds neither `schema_version` nor `packet_nonce`, and carries no `arbiter_status`.
- Gotchas: the packet is written raw (never through `proc.fill`), so `{...}` in a question survives. It lives in a temp dir outside the session's cwd, the same reach as the lens packets.
- Tests: `template/.harness/tests/test_arbiter_receipt_ac0{1..5}.py`; the fake arbiter (`test_lenses.py`) takes `arbiter_receipt` = `echo|wrong|none|replay` and `arbiter_raw`; helpers in the `ArbiterHelpers` mixin.
- Follow-ups: WF-181 (allowed_path globs with `[`/`]`, and scope-sweep item S-01); ADR-0008 status draft for the human (`work/drafts/WF-178-adr-0008-status.md`). Routing pause 68d581682e37, answer A.

## Context
Defect #184 (finding F-005). In the pilot run of 2026-12-26 the arbiter session could not run any command, yet `h review arbitrate` exited 0 with a normal brief and the `human_pause` stored it as `arbiter` advice. The lenses already refuse an unread packet (`lenses.py` `_stamp_nonces`, `_lens_validator`); the arbiter has no receipt: its schema has no receipt field and `_arbiter_problems` checks only the schema (`template/.harness/bin/commands/review/review.py:653-656`). The question is inlined in the prompt (`review.py:614`), so a session that reads nothing can still answer it.

### Diagnosis (bug ticket)
Reproduction: `work/handoffs/harness/evidence/WF-178/repro_wf178.py` (copy into `template/.harness/tests/` and run with `PYTHONPATH="$PWD/../bin" python3 <file>`). It enables `[review.arbiter]` with the existing fake reviewer of `test_lenses.py`, whose arbiter branch opens no file and returns a schema-valid answer, and runs `h review arbitrate T-1 --class technical`. Output: `evidence/WF-178/repro-before-fix.txt`:
- `exit 0 | recorded keys: ['arbiter', 'asked_at', 'class', 'question'] | status: None`
- `printed: ['Arbiter (other-family-1, advice only): decide · confidence 80 · option A']`
- the test's assertion `assertNotIn("arbiter", detail)` fails (unittest exit 1).

Smallest failing input: any schema-valid arbiter answer, from a session that read nothing, for a non-human-only class.

Hypotheses:
- H1 the arbiter's output carries no read receipt, so schema validation accepts any well-formed answer. Rule-out: `arbiter-schema.json` has a receipt field or `_arbiter_problems` checks one. **Confirmed**: the schema's `required` list has no receipt and `additionalProperties: false` (`template/.harness/review/arbiter-schema.json`); `_arbiter_problems` calls only `lenses_mod.check`.
- H2 the question is inlined in the prompt, so nothing forces a read. Rule-out: the prompt points to a file holding the question. **Confirmed**: `prompt.replace("{question}", question)` (`review.py:614`).
- H3 `ask.ask` swallows a session failure as advice. Rule-out: a failing session is recorded `unavailable`. **Ruled out**: `test_human_only_classes_and_failures` (`arbiter_exit=3`) records `arbiter_status = "unavailable"`; `ask.py` maps `BlockedError` to `unavailable` with `arbiter_reason`.
- H4 a retry hides a first failure. Rule-out: arbiter `attempts` is 1. **Ruled out**: `ARBITER_DEFAULTS["attempts"] = 1` (`review.py:89`).

Cause: H1 + H2. Fix: the lenses' receipt for the arbiter: the question moves into a packet file written per consultation, ending with `packet-nonce: <32 hex>`; the prompt names the packet; the schema requires `packet_nonce`; the validator compares it. A mismatch or a missing receipt is a problem, so `run_session` raises `BlockedError`, which `ask.ask` already records as `unavailable` with the reason (`ask.py` unchanged).

### ACs (tdd-reviewer plan: READY, notes folded in; approved, pause 2d88de1d8d97, answer A)
Seams: `h review arbitrate` through `review.main` (the `Arbiter.ask` helper of `test_lenses.py`), with the fake reviewer's arbiter branch controlled by `lctrl.json` (`arbiter_receipt`: `echo` default, `wrong`, `none`, `replay`). No `[runtime]` is configured, so G1 is N/A; every AC is `pin+mutant`.

- **AC-01 (regression, the pilot's case): a session that read nothing never yields advice.** Given `[review.arbiter]` enabled, a ticket state, and an arbiter session that opens no file and returns an otherwise schema-valid answer with no `packet_nonce`. When `h review arbitrate T-1 --class technical` runs. Then it exits 0; the `human_pause` record has no `arbiter` field, `arbiter_status = "unavailable"`, and an `arbiter_reason` containing `did not read its packet`; stdout has no `advice only` brief and has `No arbiter answer (unavailable). Ask the human without one.` Seam: `h review arbitrate`. Proof: pin+mutant — the missing-receipt check in `_arbiter_problems` deleted (the schema alone then refuses with a message that does not say the packet was unread).
- **AC-02 (error): a wrong receipt is unavailable.** Given the same, but the session reads its packet and echoes a different 32-hex value. When `h review arbitrate` runs. Then exit 0, no `arbiter` field, `arbiter_status = "unavailable"`, `arbiter_reason` containing `did not read its packet`; stdout has no `advice only` brief and has `No arbiter answer (unavailable). Ask the human without one.` Seam: `h review arbitrate`. Proof: pin+mutant — the comparison `data["packet_nonce"] != nonce` becomes `False`.
- **AC-03 (happy path): an answer that echoes the receipt is advice, as today.** Given the same, and a session that echoes its packet's nonce. When `h review arbitrate` runs. Then exit 0, the record's `arbiter` holds the answer (`option == "A"`) with neither `schema_version` nor `packet_nonce`, and stdout has the `advice only` brief and `The human still decides`. Seam: `h review arbitrate`. Proof: pin+mutant — the line dropping `packet_nonce` from the answer in `_consult_arbiter` removed.
- **AC-04 (edge): each consultation gets a fresh nonce.** Given two consultations in a row. When each writes its packet. Then the two packets' nonces differ; and when a third consultation's session echoes the first packet's nonce (`replay`), its record is `unavailable`. Seam: `h review arbitrate` twice, then once more. Proof: pin+mutant — `secrets.token_hex(16)` in `_consult_arbiter` becomes a constant `"0" * 32`.
- **AC-05 (edge): the nonce is the last line of the packet the prompt names, and the question lives there.** Given one consultation with the question `Take {lens} A or B?`. When its packet is written. Then the prompt has exactly one marker line ``Your question packet: `<path>` `` naming an existing file, that file holds the question verbatim and ends with the line `packet-nonce: <32 hex>`, the prompt does not contain the question, no `{placeholder}` is left unfilled in the prompt, and the prompt tells the arbiter to read the packet to the end and copy the value into `packet_nonce`. Seam: `h review arbitrate` (the fake saves the prompt and the packet it read). Proof: pin+mutant — the packet written with the nonce line first (`f"packet-nonce: {nonce}\n\n{question}\n"`).

Folded from the tdd-reviewer (plan, READY):
- AC-01: the receipt check in `_arbiter_problems` runs before, and independently of, the schema check, and its problem comes first in the list, so the 300-character `arbiter_reason` (`ask.py:65`, `run_session` joins `problems[:3]`) always keeps `did not read its packet`. Not the lens pattern of returning on the first schema failure.
- AC-02: also asserts the positive `No arbiter answer (unavailable)` line.
- AC-05: a fixed backquoted marker line in the prompt (as the lenses' `Your evidence packet:`), and the test asserts exactly one match.
- Tests: the per-AC files subclass `LensCase` with the arbiter helpers (`enable`, `ask`, `pause`) moved into a mixin in `test_lenses.py`, never the test-bearing `Arbiter` class, so its six tests are not collected again per file. The fake copies each packet it reads to the control side and keeps the first nonce for `replay` (packets live in a temp dir removed after the session).
- Sandbox: the packet sits in the consultation's temp dir, outside the session's cwd (the checkout). The lenses already read their packets outside their cwd (`lenses.py:162`, packets under `worktree.parent`), so this is the same reach; as the lenses get `{evidence}`, the arbiter command template gets a `{packet}` placeholder (the packet's path) for a CLI that needs a read grant.
- Numbering: on approval the ticket's draft ACs are replaced by these (AC-01 is the regression, per the bug rule); `work/tickets/` is always allowed.

### allowed_paths (approved)
| Glob | Reason |
|---|---|
| `template/.harness/bin/commands/review/review.py` | `_consult_arbiter` (packet, nonce, strip), `_arbiter_problems` (receipt check) |
| `template/.harness/review/arbiter-prompt.md` | names the packet, asks for the receipt; question no longer inline |
| `template/.harness/review/arbiter-schema.json` | required `packet_nonce` (pattern `^[0-9a-f]{32}$`, as `lens-schema.json`) |
| `template/.harness/tests/test_lenses.py` | the fake reviewer's arbiter branch reads its packet and echoes per `arbiter_receipt`; `test_a_second_opinion_is_attached_as_advice` asserts the question in the packet, not the prompt |
| `template/.harness/tests/test_arbiter_receipt_ac0[1-5].py` | one test file per AC |
| `template/.harness/review/README.md` | the arbiter row: echoes its packet's nonce |
| `template/.harness/bin/commands/review/README.md` | the `review.py` row: arbitrate's receipt |

### Scope sweep
- `S-*`: `.harness/checklists/scope-sweep.md` has no items (template only): no hit.
- Contract change (a new required field in the arbiter's answer; the question moves out of the prompt): consumers grepped. `review.py` (`_consult_arbiter`, `_arbiter_problems`, `_arbiter_brief`): in scope. `test_lenses.py` fake arbiter and `Arbiter` tests: in scope. `ask.py` stores the answer minus `schema_version`: unchanged, because `_consult_arbiter` drops `packet_nonce` before returning. `core/rules/pause.py` `arbiter_view`, `commands/run/retro.py`, `test_fleet.py:272` read `arbiter.option/decision/confidence` only: no hit. `test_pause.py` builds records directly: no hit.
- New identifiers (`packet_nonce` in the arbiter schema, `{packet}` placeholder, `arbiter_receipt` fake control): `packet_nonce` already exists for lenses (`lens-schema.json`, `lenses.py`); no name-based static check on it. `test_prompts_name_no_project` and the unfilled-placeholder assertion read `arbiter-prompt.md`: covered by AC-05.
- Docs naming the arbiter (`ticket-run.md`, `fleet.md`, `harness-analyst.md`): describe advice and the printed brief, unchanged behaviour: no hit.

## Plan
Order: RED for all ACs (`[ac] red = "all"`), then GREEN AC-01 → AC-05. Implements ADR-0008 decision 2.

Test support (RED, `template/.harness/tests/test_lenses.py`):
- [ ] FAKE arbiter branch: find the packet by the marker regex ``Your question packet: `([^`]+)` `` (absent marker: read nothing); `arbiter_receipt` control: `echo` (default: read the packet, echo its last-line nonce), `wrong` (read, echo `"f" * 32`), `none` (open no file, omit `packet_nonce`), `replay` (echo the nonce saved at `ctl + ".arbiter.first"`). Every packet read is appended to `ctl + ".arbiter.packets"` (one JSON line `{path, text}`) and the first nonce saved, since the temp dir is removed after the session.
- [ ] `ArbiterHelpers` mixin (`enable`, `ask`, `pause`) moved out of `Arbiter`; `Arbiter(ArbiterHelpers, LensCase)` keeps its tests; per-AC files use `class X(test_lenses.ArbiterHelpers, test_lenses.LensCase)` through `import test_lenses`, never importing `Arbiter`.
- [ ] `test_a_second_opinion_is_attached_as_advice`: the question asserted in the packet, not the prompt (it moves there by AC-05).

AC-01 (`test_arbiter_receipt_ac01.py`): `arbiter_receipt = "none"` → assertions of the AC. Production: `_arbiter_problems(cfg, data, nonce)` checks first `if not isinstance(data, dict) or "packet_nonce" not in data: problems.append("no packet_nonce: the arbiter did not read its packet")`, then the schema check (no early return). Schema: `packet_nonce` required, `^[0-9a-f]{32}$`. Mutant `mutants/WF-178-AC-01-no-missing-check.diff`: the missing-receipt `if` and its append deleted (schema still refuses, the reason loses the phrase).
AC-02 (`_ac02.py`): `arbiter_receipt = "wrong"`. Production: `elif data["packet_nonce"] != nonce: problems.append("packet_nonce does not match the end of the question packet: the arbiter did not read its packet")`. Mutant `WF-178-AC-02-no-compare.diff`: that condition becomes `elif False:`.
AC-03 (`_ac03.py`): `echo`. Production: `_consult_arbiter` returns `{k: v for k, v in answer.items() if k != "packet_nonce"}`. Mutant `WF-178-AC-03-no-strip.diff`: returns `answer` unchanged.
AC-04 (`_ac04.py`): two asks (`echo`) → the two saved packets' last-line nonces differ; third ask `replay` → `unavailable`. Production: `nonce = secrets.token_hex(16)` per call in `_consult_arbiter`. Mutant `WF-178-AC-04-constant.diff`: `nonce = "0" * 32`.
AC-05 (`_ac05.py`): question `Take {lens} A or B?` → exactly one marker match in the saved prompt; the packet file named was read (in `.arbiter.packets`, path equal) and its text contains the question verbatim and its last line matches `^packet-nonce: [0-9a-f]{32}$`; the prompt does not contain the question; no `\{[a-z_]+\}` left in the prompt; the prompt contains `to the end` and `packet_nonce`. Production: `_consult_arbiter` writes `<tmp>/question.md` = `question.rstrip("\n") + "\n\npacket-nonce: <nonce>\n"` (raw, never through `proc.fill`), fills `{packet}` in the prompt with its path, passes `extra={"packet": proc.quote([packet])}` to `run_session`; `arbiter-prompt.md` replaces the inline question with the marker line and a `packet_nonce` instruction. Mutant `WF-178-AC-05-nonce-first.diff`: the packet written as `f"packet-nonce: {nonce}\n\n{question}\n"`.
- [ ] READMEs: `template/.harness/review/README.md` arbiter row ("its question packet's nonce echoed"), `commands/review/README.md` `review.py`/arbitrate mention of the receipt.

## Impact Analysis
- Touched: `commands/review/review.py` (`_consult_arbiter`, `_arbiter_problems`; new stdlib import `secrets`), `review/arbiter-prompt.md`, `review/arbiter-schema.json`, `tests/test_lenses.py`, five new test files, two README rows. `ask.py` unchanged.
- Riskiest: (1) a validator that refuses every real answer would make the arbiter always `unavailable`: AC-03 guards it. (2) A real CLI sandbox that cannot read the temp packet: same reach as the lens packets (outside their cwd, `lenses.py:162`); `{packet}` lets a command template grant it. (3) `proc.fill` over the packet would mangle `{...}` in questions: the packet is written raw (AC-05 asserts `{lens}` verbatim).
- Blast radius: only `h review arbitrate` with `[review.arbiter] enabled` (off by default). A failure is never blocking: the question is recorded without advice. Installed copies get it at the next `install.py --upgrade`; a custom arbiter command keeps working (the placeholder is optional).
- Manifest re-check: no new package (stdlib `secrets`), no infra, no setting. All `proceed`.

## Progress
- Normalize: diagnosis (repro, H1+H2 confirmed), ACs approved (pause 2d88de1d8d97, A), guard armed (7 paths, 5 ACs, all pin+mutant).
- tdd-reviewer plan READY; architecture-reviewer plan APPROVE (no findings).
- RED: five per-AC files + test support in `test_lenses.py`; `h trace --expect red` exit 0, each file fails by assertion; tdd-reviewer RED READY. Amendment 1/3: the approved glob `ac0[1-5].py` matched nothing (the glob language has no character classes; `h state init` accepted it: follow-up candidate), widened to `ac0?.py`.
- GREEN order changed to AC-05 → AC-01 → AC-02 → AC-03 → AC-04 (AC-02/03/04 need the packet). RED review notes: AC-05's commit adds `packet_nonce` to the schema (required, 32 hex; no strip yet); `_arbiter_problems` reads the receipt with `.get` after an `isinstance` check; AC-01 mutant is `if False:` on the missing check (keeps the `elif` chain valid); `{packet}` filled with the raw path; AC-04 turns green at AC-02 (no production change of its own; pin rests on its mutant).
- GREEN: AC-05 5b8ed1f, AC-01 da7f284, AC-02 6c7f2d3, AC-03 0c4d1ea, AC-04 0989838 (test only), each in 1 attempt; READMEs 787e894. AC-03 test fixed before its commit (an answered record carries no `arbiter_status`).
- G0 `h trace` ok; G0-scope ok; G0b first red: `docs/architecture-implementation.md` is generated and lists test files (missed by the sweep). Amendment 2/3, regenerated (fb05d86); G0b exit 0.
- G1: N/A (not configured). pin+mutant proofs: `h mutant` killed for all five (`work/handoffs/harness/mutants/WF-178-AC-0{1..5}-*.diff`).
- `h ticket sync WF-178` was run by mistake and posted on unrelated merged PR #178; the comment was deleted at once (404 confirmed). The ticket validates locally (`h ticket validate WF-178`: 1/1 valid). Do not sync again until WF-171 lands.

## Current state
Done. PR #201 merged as 448042f (merge pause 830027df33f2 resolved `merged`); `h review finalize` set `done` and released the guard. Cross-family review 6577565009 on 0926555: 0 findings; CI green. Memory queue applied. Chore PR: `chore(WF-178): harness signals`.

## Do-NOT-redo
- Diagnosis, AC approval, guard arming, both plan reviews, RED, GREEN, G0–G2 and the mutants. Do not run `h ticket sync`.

## Next steps
- WF-181 (glob brackets + scope-sweep S-01). The human applies `work/drafts/WF-178-adr-0008-status.md` (ADR-0008 accepted) in its own PR.

## Environment & constraints
Fleet worker slot WF-178; branch `fix/WF-178-arbiter-read-receipt` from `origin/main` 3ef964d. No `[runtime]`: G1 N/A.

## Follow-ups
| id | source | decision | tracker_id |
|---|---|---|---|
| FU-1 | Post-mortem "Missing automated checks"; amendment 1 | `new_ticket`: `h state init`/`amend` refuse (or warn on) an `allowed_path` with `[`/`]`, which the glob language matches literally | WF-181 |
| FU-2 | architecture-reviewer G2 MINOR (ADR-0008 still `proposed`) | `drop`: foundation path, the human applies `work/drafts/WF-178-adr-0008-status.md` after WF-177 and WF-178 merge | — |
| FU-3 | Post-mortem "Missing automated checks"; amendment 2 | `bundle_into FU-1`: a scope-sweep item `S-01` in `.harness/checklists/scope-sweep.md` (a new test file → `docs/architecture-implementation.md`, generated by `tools/module_view.py`) | WF-181 |

## Agent Outputs

### 2026-12-31T15:13:22+00:00 — tdd-reviewer <!-- agent-json:de681107fd -->
```json
{
  "ac_validation": [
    {
      "ac": "AC-01",
      "issues": [],
      "notes": "The seam can be reached: Arbiter.ask in test_lenses.py:423 goes through review.main, and the fake's arbiter branch (test_lenses.py:86-94) is a real external boundary. The named mutant is killed. With the receipt check deleted, the schema still refuses (required packet_nonce), so the record stays 'unavailable'. But the reason no longer contains 'did not read its packet', so the assertion on the reason fails. This only holds if the receipt check runs whether or not the schema passes. Do not copy the lens pattern of returning as soon as the schema fails (lenses.py:299-300); the AC requires this.",
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Optional hardening. ask.py:65 keeps only the first 300 characters of the reason, and run_session (lenses.py:216) joins only problems[:3] behind a prefix of about 75 characters. The 'did not read its packet' problem should therefore come first in _arbiter_problems' list, ahead of the schema's '$.packet_nonce: missing'. Otherwise a longer schema message can push the phrase out of the recorded reason.",
      "testable": true
    },
    {
      "ac": "AC-02",
      "issues": [
        "Then lists 'no brief printed' but not the positive line. Also assert stdout has 'No arbiter answer (unavailable). Ask the human without one.' (review.py:648), as AC-01 does."
      ],
      "notes": "The mutant (comparison forced to False) accepts the wrong nonce. The answer is then recorded under 'arbiter' and the brief is printed, which fails the 'no arbiter field' and 'unavailable' assertions. Killed.",
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "Add the 'No arbiter answer (unavailable)' stdout assertion.",
      "testable": true
    },
    {
      "ac": "AC-03",
      "issues": [],
      "notes": "The mutant (packet_nonce no longer stripped in _consult_arbiter) lets the field reach detail['arbiter']: ask.py:61 strips only schema_version. The 'neither schema_version nor packet_nonce' assertion fails. Killed. This AC also guards against a validator that refuses every answer, and the default 'echo' fake mode keeps the existing Arbiter tests on the happy path.",
      "route": "pin+mutant",
      "route_plausible": true,
      "testable": true
    },
    {
      "ac": "AC-04",
      "issues": [],
      "notes": "Packets live in a TemporaryDirectory (review.py:616) and are gone once the session ends. So the fake must copy each packet it reads to a control-side file, and the 'replay' mode must keep the first nonce across sessions in a control-side file (lctrl.json or a sidecar). If a constant nonce is substituted, the two packets match and the replayed nonce is accepted, so both Then clauses fail. Killed.",
      "route": "pin+mutant",
      "route_plausible": true,
      "testable": true
    },
    {
      "ac": "AC-05",
      "issues": [],
      "notes": "If the nonce line is written first, the packet no longer ends with 'packet-nonce: <32 hex>', so the ends-with assertion fails. Killed. The negative claim 'the prompt does not contain the question' is checked from outside the code under test: the fake saves its stdin (test_lenses.py:88). The question 'Take {lens} A or B?' also checks that proc.fill is not run over the packet text.",
      "route": "pin+mutant",
      "route_plausible": true,
      "suggested_fix": "The fake finds the packet by parsing the prompt. Give the prompt a fixed, backquoted marker line like the lens one ('Your evidence packet: `<path>`', test_lenses.py:55), so the regex cannot match question text. Also have the AC-05 test assert that exactly one such match exists.",
      "testable": true
    }
  ],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "The ticket and the draft number the ACs differently. Ticket AC-01 is the happy path and AC-05 the pilot case; in the draft, AC-01 is the pilot case and AC-03 the happy path. The ticket also folds 'wrong' and 'missing' into one AC-02. Once approved, the ticket's ACs must be replaced with the draft's numbering. Otherwise @ac(WF-178:AC-NN) tags and the audit's AC table will point at the wrong criteria. work/tickets/WF-178.md is not in the draft allowed_paths; confirm that normalize writes it through the harness, or add it.",
      "suggested_name": "n/a (traceability)",
      "target": "work/tickets/WF-178.md vs handoff 'ACs (draft)'"
    },
    {
      "blocking": false,
      "missing": "The helpers the new files need (enable, ask, pause) live on the Arbiter class in test_lenses.py:418, and that class carries six tests. If a per-AC file subclasses Arbiter, or imports it by name at module level, unittest collects those six tests again in every AC file. That multiplies run time and puts unrelated tests into each per-AC trace. Subclass LensCase and import the helpers as a mixin or a module attribute (import test_lenses), never the test-bearing class by name.",
      "suggested_name": "n/a (RED hygiene)",
      "target": "template/.harness/tests/test_arbiter_receipt_ac0[1-5].py"
    },
    {
      "blocking": false,
      "missing": "Not a test gap, but it shapes the fix. The arbiter session runs with cwd=cfg.root and no `extra` (review.py:617), and the packet will sit in a temp dir outside the repository. If a real reviewer CLI sandbox cannot read outside its working directory, every real consultation becomes 'unavailable'. Lenses pass their packet dir as {evidence} (lenses.py:322). Consider giving the arbiter the same option, and point the architecture-reviewer at it.",
      "suggested_name": "n/a",
      "target": "template/.harness/bin/commands/review/review.py::_consult_arbiter"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_lenses.py:86-94 (FAKE). Planned and in allowed_paths. The default 'echo' keeps test_a_second_opinion_is_attached_as_advice, test_human_only_classes_and_failures and test_agreement_is_counted_from_the_answer green.",
      "requirement": "Fake reviewer arbiter branch: read the packet the prompt names, copy it to the control dir, echo per lctrl 'arbiter_receipt' (echo default | wrong | none | replay) and keep the first nonce for replay",
      "status": "INCOMPLETE"
    },
    {
      "notes": "template/.harness/tests/test_lenses.py:418-428. Move them into a mixin or a module-level helper in test_lenses.py (in scope).",
      "requirement": "Shared Arbiter helpers usable from per-AC files without re-collecting the Arbiter tests",
      "status": "INCOMPLETE"
    },
    {
      "notes": "work/handoffs/harness/evidence/WF-178/repro_wf178.py and repro-before-fix.txt both open.",
      "requirement": "Reproduction evidence cited by the Diagnosis",
      "status": "EXISTS"
    }
  ],
  "mode": "plan",
  "plan_checks": {
    "binary_deterministic": "All five ACs have concrete values that map to assertions (statuses, reason substring, stdout lines, 32-hex pattern, option == 'A').",
    "full_system_only": "None. No [runtime] is configured, so G1 is N/A and pin+mutant is the right route for every AC.",
    "scope_sweep": "/Users/mikigabriel/Downloads/03_GitHub/01_Personal/jaboticahouse-repos/workflow/workflow/.harness/run/fleet/slots/WF-178/.harness/checklists/scope-sweep.md declares no ids, so 'no hit' is complete. The consumer grep matches what I found: test_fleet.py:272 builds the arbiter dict directly, test_verdict.py:206 checks preflight config only, test_pause.py builds records.",
    "seams": "Public: review.main 'arbitrate' through Arbiter.ask (test_lenses.py:423).",
    "security_invariant_entry_points": "The only entry point for the arbiter's advice is h review arbitrate -> ask.ask; .harness/checklists/scope-sweep.md has no items, and there is no second channel to list.",
    "set_coverage": "Happy path AC-03; errors AC-01 and AC-02; edges AC-04 and AC-05.",
    "test_doubles": "Only the reviewer session (an external process boundary) is faked; the signal store is real (signals.load)."
  },
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T15:19:51+00:00 — architecture-reviewer <!-- agent-json:6f69754d02 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005): the only new dependency of template/.harness/bin/commands/review/review.py is stdlib `secrets`. Its existing imports (review.py:62-74) stay Commands -> Commands-sibling (lenses, ask) and Commands -> Core. Layering is unchanged.",
    "R-02: the plan adds no private/ content and does not name the source project. AC-05 keeps `test_prompts_name_no_project` covering arbiter-prompt.md.",
    "R-03: the plan touches no Tier B path, scope rule or hook. Every path is in allowed_paths (ticket WF-178.md:10), and the guard is not weakened."
  ],
  "findings": [],
  "uncertain": [
    "The scope check was run against the plan's allowed_paths (WF-178.md:10, handoff:46-55). There is no diff yet, so it needs repeating at the diff/G0-scope stage.",
    "adr-alignment: ADR-0008 is 'Status: proposed' (docs/adr/0008-codex-reviewer-under-a-managed-policy.md:3), not accepted. The plan matches decision 2 exactly: the arbiter echoes a nonce, and a missing or wrong nonce is recorded as `unavailable`, never as advice. The plan does not change the ADR's status, but the ADR should be accepted before or together with this merge so the code does not carry out an unratified decision.",
    "requirements-traceability: traces_to = NFR-91-03 is labelled an ASSUMPTION in the ticket (WF-178.md:13). No PRD requirement covers the cross-family review. Every structural change maps to defect #184 / ADR-0008 decision 2, so nothing is orphaned, but the FR/NFR link is borrowed.",
    "configuration: arbiter_settings falls back to [review].command (review.py:146). If an installed project's lens command uses `{evidence}`, that placeholder stays unfilled in the arbiter session, because the plan passes only `extra={'packet': ...}`. This is not introduced by this ticket: today the arbiter passes no extra at review.py:617. The shipped example command (template/.harness/config.toml:42) uses neither placeholder. With the packet now outside cwd, think about documenting the fallback interaction in the review README row this ticket already touches.",
    "Sandbox reach: the packet lives in a temp dir outside the session cwd. This matches the lens precedent (lenses.py:190, packets under out_dir/worktree.parent), and ADR-0008 records that Codex 0.180 read-only sessions read outside cwd. A real CLI that cannot read there is not verified, but the failure mode is `unavailable`, never false advice, which is what the ADR intends.",
    "single-responsibility: _consult_arbiter (review.py:608-621) gains packet writing, nonce creation and stripping. All of it is the one consultation's job, mirroring _stamp_nonces/_run_lens in lenses.py:275-323, so this is acceptable. Extracting a small packet-writing helper next to it would keep the function readable, but this is not a structural defect."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-31T15:26:33+00:00 — tdd-reviewer <!-- agent-json:1b42206da6 -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "GREEN order note, not a RED helper defect. Once AC-05 adds the marker, the FAKE echoes packet_nonce by default (template/.harness/tests/test_lenses.py:94-107, default 'echo'). The schema forbids unknown properties, so every default ask comes back 'unavailable'. That turns test_lenses.Arbiter.test_a_second_opinion_is_attached_as_advice (:491) and test_agreement_is_counted_from_the_answer (:526, answered == 3) red. AC-05's commit therefore has to add the packet_nonce property to arbiter-schema.json. The Plan puts the schema change under AC-01. The safe form is the property required with ^[0-9a-f]{32}$: AC-01 stays red, because the reason only carries the schema's '$.packet_nonce' message and lacks 'did not read its packet' (test_lenses.py:457). An optional property also keeps AC-01 red, through assertNotIn('arbiter') at :455. Do not strip packet_nonce in AC-05, or AC-03 goes green early.",
      "suggested_name": "test_a_second_opinion_is_attached_as_advice (existing; run it with the AC-05 commit)",
      "target": "template/.harness/review/arbiter-schema.json:5 (additionalProperties false) vs the AC-05 GREEN commit"
    },
    {
      "blocking": false,
      "missing": "Mutant-design note. The Plan writes the AC-02 comparison as `elif data[\"packet_nonce\"] != nonce`, chained to the AC-01 missing-receipt `if`. Deleting that `if` and its append as described has two bad outcomes. Either the dangling `elif` is a SyntaxError, which kills the mutant at import. Or, if it is rewritten as `if`, a missing key raises KeyError inside validate, which run_session (lenses.py:214) does not catch, so the session crashes rather than giving an assertion failure. In both cases the mutant dies for the wrong reason. Fixes: keep the chain valid in the mutant (replace the condition with `if False:`), and read the receipt with data.get('packet_nonce') after an isinstance(data, dict) check. The kill then comes from test_arbiter_receipt_ac01.py:98 -> test_lenses.py:457 ('did not read its packet' absent).",
      "suggested_name": "test_a_session_that_opened_no_file_is_unavailable (existing)",
      "target": "template/.harness/bin/commands/review/review.py::_arbiter_problems (planned) / mutant WF-178-AC-01-no-missing-check.diff"
    },
    {
      "blocking": false,
      "missing": "Order note. Under AC-05 -> AC-01 -> AC-02 -> AC-03 -> AC-04, the AC-04 test goes green at AC-02's commit: the fresh token_hex nonce arrives with AC-05 and the comparison with AC-02. Before AC-02 it stays red, because a replay is still advice. AC-04 has no production change of its own, so its pin rests entirely on the mutant. `\"0\"*32` is killed at :19 (assertNotEqual of the two last lines), and a replay would also be advice. Check that `h commit --ac AC-04` and the per-AC trace accept a test that is already green. Record this in the handoff.",
      "suggested_name": "test_two_packets_differ_and_a_replay_is_unavailable (existing)",
      "target": "template/.harness/tests/test_arbiter_receipt_ac04.py:10-21"
    },
    {
      "blocking": false,
      "missing": "Optional hardening, not a gap. The claim that packet_nonce is absent from the record is observed through signals.load. That reads the store, so it is acceptable as outside the code under test. A stronger outside check would assert that the echoed nonce value (packets()[0] last line) appears nowhere in the raw work/signals text.",
      "suggested_name": "test_an_echoed_receipt_is_recorded_as_advice_without_it (extend)",
      "target": "template/.harness/tests/test_arbiter_receipt_ac03.py:149-153"
    }
  ],
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_lenses.py:86-109. The packet log is JSON lines parsed with json.loads (:450), so it is structured. The nonce parse takes only the last line, like the lens fake. The files sit beside lctrl.json in the per-test root, so the setup is hermetic. len(packets) == 1 relies on the arbiter's attempts = 1 (review.py:89), which the ticket keeps.",
      "requirement": "FAKE arbiter branch with arbiter_receipt control (echo/wrong/none/replay), packet log and first-nonce file",
      "status": "EXISTS"
    },
    {
      "notes": "test_lenses.py:433-459. The per-AC files use `import test_lenses` and do not pull Arbiter into their namespace, and each file carries exactly one WF-178 AC tag, so [ac] run per file is isolated.",
      "requirement": "ArbiterHelpers mixin (enable, ask, pause, packets, assert_unavailable)",
      "status": "EXISTS"
    }
  ],
  "mode": "RED",
  "notes": "Verified with no production code: every file fails by assertion (import, fixture and collection are all fine). For each AC under the planned order, the test stays red until its own change, except AC-04, which turns green with AC-02. The mutants: AC-01 is killed at test_lenses.py:457 (see the syntax/KeyError caveat); AC-02 (`elif False`) at :455, because the answer is recorded as advice; AC-03 (no strip) at ac03.py:153; AC-04 (`\"0\"*32`) at ac04.py:19; AC-05 (nonce line first) at ac05.py:221, because the last line is the question. Reason length is fine: the run_session prefix (~75 characters) plus the planned messages stays under the 300-character cut in ask.py:65, provided the missing-receipt problem comes first. The FAKE regex (:95) is not line-anchored, but AC-05's ^...$ with re.M (ac05.py:215) enforces a marker line, so a marker embedded in a longer line fails AC-05 for the right reason. Fill the prompt's {packet} with the raw path and not proc.quote, or the FAKE's open() fails on a quoted path.",
  "traceability": {
    "orphan_tests": [],
    "uncovered_acs": []
  },
  "verdict": "READY"
}
```

### 2026-12-31T17:00:13+00:00 — architecture-reviewer <!-- agent-json:a62dcabdc4 -->
```json
{
  "blocked_reason": null,
  "compliance": [
    "R-01 (ADR-0005): review.py (Commands) adds only the stdlib import 'secrets'. It goes on calling lenses_mod (same commands/review package, existing dependency) and proc (Core, next layer down). No new cross-layer import, and module_view --check passes per invocation.",
    "R-02: no private/ content and no reference to the source project in the changed prompt, schema, READMEs or tests.",
    "R-03: no change to Tier B, the scope rules or the hooks. The guard is untouched."
  ],
  "findings": [
    {
      "dimension": "adr-alignment",
      "evidence": "The diff puts ADR-0008 decision 2 into code: the arbiter echoes a read receipt, and an answer with a missing or wrong one is recorded 'unavailable' (template/.harness/bin/commands/review/review.py:56-70 and :82-86 of the diff hunks). The ADR's status is still 'proposed', so merged code would carry out a decision nobody has ratified. This is drift in the ADR, not a defect in the code. It was already raised at the plan review.",
      "location": "docs/adr/0008-codex-reviewer-under-a-managed-policy.md:3",
      "remediation": "Accept ADR-0008 (at least decision 2) before or together with this merge, through its own reviewed change. The ADR is not edited in this ticket.",
      "severity": "MINOR"
    }
  ],
  "uncertain": [
    "Every changed file is inside allowed_paths (ticket front-matter plus the amendments for docs/architecture-implementation.md and test_arbiter_receipt_ac0?.py). The scope check passes.",
    "Single responsibility: _consult_arbiter now also writes the packet, creates the nonce and strips the receipt (review.py diff :56-70). That matches the lenses' _stamp_nonces/_run_lens pattern and stays within one consultation's job. It is acceptable; a small packet helper is optional.",
    "The packet lives in a tempfile.TemporaryDirectory outside cfg.root while the session runs with cwd=cfg.root. Whether a sandboxed arbiter command can read a path outside the worktree depends on the configured reviewer command. The lens evidence packets presumably use the same pattern (lenses.py:322), but I did not verify this against a real managed-policy session.",
    "The commands/review/README.md row now documents that, without an arbiter 'command', '[review] command' runs with '{evidence}' left unfilled. This describes existing behaviour this diff does not change. If a project's [review] command needs {evidence}, the arbiter would get a literal placeholder. That was a pre-existing coupling, out of scope here.",
    "Requirements traceability: the ticket traces to NFR-91-03 by an ASSUMPTION it states itself (no PRD id covers the cross-family review). Every structural change maps to an AC from AC-01 to AC-05.",
    "The generated rows in docs/architecture-implementation.md for the new test files show '–' for area and modules, because the tests import test_lenses rather than production modules. This is consistent with what the generator produces, not a structural issue."
  ],
  "verdict": "APPROVE"
}
```

### 2026-12-31T17:00:39+00:00 — tdd-reviewer <!-- agent-json:e84e0e762f -->
```json
{
  "ac_validation": [],
  "blocked_reason": null,
  "coverage_gaps": [
    {
      "blocking": false,
      "missing": "deletion-insensitive: no selected test notices if this line goes. The fake session command (template/.harness/tests/test_lenses.py:124) is `python3 \"$LENS_TOOL\" {output}`, which has no `{packet}` placeholder. If the `extra` argument is deleted, every test stays green, yet both READMEs now document the packet as 'passed as `{packet}`'. This is not one of the ACs (they all go through the prompt marker, which is tested), so it does not block",
      "suggested_name": "test_an_arbiter_command_with_a_packet_placeholder_gets_the_quoted_packet_path",
      "target": "template/.harness/bin/commands/review/review.py::_consult_arbiter (extra={\"packet\": proc.quote([packet])}, diff line 67)"
    },
    {
      "blocking": false,
      "missing": "deletion-insensitive: test_arbiter_receipt_ac01..05 all stay green if `not isinstance(data, dict) or` is removed from review.py:_arbiter_problems. Without it, a session that prints valid JSON that is not an object (for example `[]`) gets to `data.get` and raises AttributeError instead of BlockedError, so the arbitrate run crashes instead of recording `unavailable`. lenses.run_session (template/.harness/bin/commands/review/lenses.py:210-214) passes any parsed JSON value to validate. This is a fail-closed guard outside the five ACs, so it does not block",
      "suggested_name": "test_a_non_object_arbiter_answer_is_unavailable",
      "target": "template/.harness/bin/commands/review/review.py::_arbiter_problems (`not isinstance(data, dict) or`, diff line 82)"
    }
  ],
  "deletion_analysis": {
    "other_checks": "Final-mode item 1: the changed entry point (h review arbitrate via review.main) is tested by all five files, and the private _arbiter_problems signature change is covered through it. Item 2: one @ac(WF-178:AC-NN) tag per file, one file per AC, and every tag maps to a declared AC. Item 3: the change does not touch the coverage floor or the gate command. Item 4: the tests sit in template/.harness/tests next to test_lenses.py and use the repo's tag format. The existing test_lenses.Arbiter happy-path test was updated so it reads the question from the packet (test_lenses.py:495-496). Review-focus R-01..R-03: no new imports across layers (only stdlib secrets), nothing from private/, and no change to the guard, scope rules or hooks.",
    "per_ac": [
      {
        "ac": "AC-01",
        "killed_by": "template/.harness/tests/test_arbiter_receipt_ac01.py:16 (assert_unavailable)",
        "line": "review.py _arbiter_problems missing-receipt branch (diff line 82-83)",
        "why": "with the branch gone, the schema check alone rejects the answer (packet_nonce is required), but the recorded reason no longer contains 'did not read its packet', so the assertIn on arbiter_reason in assert_unavailable fails"
      },
      {
        "ac": "AC-02",
        "killed_by": "template/.harness/tests/test_arbiter_receipt_ac02.py:16",
        "line": "review.py nonce comparison (diff line 84-86)",
        "why": "the fake echoes 'f'*32, which passes the schema pattern ^[0-9a-f]{32}$, so without the comparison the answer is recorded as advice and assertNotIn('arbiter', detail) fails"
      },
      {
        "ac": "AC-03",
        "killed_by": "template/.harness/tests/test_arbiter_receipt_ac03.py:16",
        "line": "review.py return without packet_nonce (diff line 70)",
        "why": "assertNotIn('packet_nonce', detail['arbiter'])"
      },
      {
        "ac": "AC-04",
        "killed_by": "template/.harness/tests/test_arbiter_receipt_ac04.py:19",
        "line": "review.py secrets.token_hex(16) (diff line 56)",
        "why": "with a constant nonce the two packets end with the same nonce line, so assertNotEqual(first, second) fails. If the comparison were deleted instead, the replay step at :21 would fail as well"
      },
      {
        "ac": "AC-05",
        "killed_by": "template/.harness/tests/test_arbiter_receipt_ac05.py:24",
        "line": "review.py packet.write_text with the nonce as the last line (diff line 59)",
        "why": "a packet with the nonce line first fails assertRegex on splitlines()[-1]. The fake also reads the last line for its echo, so the AC-03 and AC-04 tests would go red too"
      }
    ],
    "summary": "Yes, for every AC. Deleting or inverting each implementing line fails at least one tagged test. This matches the five mutants reported killed."
  },
  "infrastructure": [
    {
      "notes": "template/.harness/tests/test_lenses.py:88-108 (arbiter_receipt = echo | none | wrong | replay, appends to <ctl>.arbiter.packets); ArbiterHelpers.packets/assert_unavailable at test_lenses.py:433-459, mixed into each per-AC file",
      "requirement": "fake arbiter session that can read the packet and echo, omit, change or replay the nonce, and log the packets it opened",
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

## allowed_paths amendments
- `template/.harness/tests/test_arbiter_receipt_ac0?.py` — the approved glob test_arbiter_receipt_ac0[1-5].py is matched literally: the glob language has no character classes, so the five approved per-AC test files fell outside scope; ac0? is the same set _(requested by main session at 2026-12-31T15:22:58+00:00)_
- `docs/architecture-implementation.md` — generated by tools/module_view.py, which lists every test file; the five new per-AC test files make it stale (G0b: test_module_view, module_view --check). The scope sweep missed the generated doc _(requested by main session at 2026-12-31T16:14:26+00:00)_

## Post-mortem
### What went wrong
- The approved test glob `test_arbiter_receipt_ac0[1-5].py` matched none of the five files: the harness glob language (`core/tools/globs.py`) has `*`, `**`, `?` only, so `[1-5]` is literal. Root cause: I wrote a shell-style glob; `h state init` accepted it; the files were written through the shell, so the guard never refused them. Caught at G0 ("no tests collected"). Amendment 1.
- `docs/architecture-implementation.md` is generated by `tools/module_view.py` and lists every test file; the scope sweep did not name it. Caught at G0b. Amendment 2.
- `h ticket sync WF-178` ran in normalize and posted on unrelated merged PR #178 (deleted at once). Root cause: normalize 1c says to sync; the memory note says never under `/fleet`; I read only its index line. Already recorded in the memory note (fifth case).
- Two RED failures were errors, not assertions (an unpack ValueError, an IndexError): fixed by asserting the packet counts first. One `h commit` was piped into `| tail` (it succeeded).
### Finding files
- none beyond the start: `lenses.py` `_stamp_nonces`/`_lens_validator` gave the receipt pattern to copy.
### Missing automated checks
- `h state init` / `h state amend` could refuse an `allowed_path` with `[` or `]`, or warn when a glob matches no existing file and no plausible new one (FU-1).
- The scope sweep has no item for generated docs that list files (`docs/architecture-implementation.md` lists every test file) (FU-3).
### Standards
- A test-support helper used by several per-AC files lives in a mixin without tests, so importing it does not collect the parent's tests again.
### Expensive calls
- `h gate g0b` and `h gate full` each take about 4–5 minutes under fleet load; run once each, in the background.
### Instructions that changed nothing
- none.
### Missing information
- none.
### Memory queue
- `harness-glob-language.md` (new): `allowed_paths` globs are `*`, `**`, `?` only; `[1-5]` is literal; write `ac0?.py`.
- `macos-test-suite-quirks.md` (existing): a new test file makes `docs/architecture-implementation.md` stale (G0b); declare it in `allowed_paths` up front.
