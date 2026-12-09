"""Cross-family PR review for ``/ticket-pr-review``: the mechanical part, so judgement is never
trusted for what a script can do.

A model from another family reviews the PR head once; the implementer judges each finding.

* ``review``    check out the exact head SHA in a throwaway worktree and review it, then validate,
  scan for secrets and configured personal-data patterns, and publish ONE comment-only review.
  Never approves, never requests changes. Two modes (``[review] mode``):

  - ``lenses`` (default): build the vendored ``pr-review`` skill's evidence packets, stamp a
    random read receipt on the last line of each, and run **six independent lens sessions**
    concurrently (security, requirements, architecture, test-coverage, regression,
    performance), each its own read-only ``[review] command``. Findings under ``[review]
    min_confidence`` are dropped and counted. ONE organiser session, in an empty directory,
    sees only the findings and may only group duplicates and name a topic; the posted findings
    are composed from the lenses' own text, so it cannot drop, invent, re-word or re-score
    anything. The summary has a section per lens; each inline comment is headed by its lens.
  - ``single``: one reviewer session over the whole diff (``reviewer-prompt.md``).

  The sessions, the packets and the organiser run in ``lenses.py``, which the canary shares;
  this module reads ``[review]``, scans, publishes and records.

* ``dispose``   validate the per-finding dispositions (``fixed`` · ``rejected_with_evidence`` ·
  ``escalated``), each fix or rejection with the run that proves it, enforce the escalation
  rules, post one summary comment.
* ``final``     after the correction batch is pushed: record the head the human will merge.
* ``arbitrate`` record a question for the human (a ``human_pause``) and, when ``[review.arbiter]``
  is enabled, attach a second opinion from another model. Advice only: the human answers.
* ``canary``    (``canary.py``; ``verbs`` dispatches it to ``canary.main``) the seeded-defect check of the lenses:
  plant known defects, run the six lenses the review runs, count what was caught. Publishes and
  records nothing.
* ``finalize``  after the human merged: verify the merge, set ``done``, release the ticket.
* ``show``      print the receipt.

Fail closed everywhere. A failed, invalid, incomplete or unavailable review is *blocked*, never
"no findings": in ``lenses`` mode one failed lens blocks the whole review. A head that moved
between review and publish means nothing is published. Every comment carries a hidden
``<!-- harness-review:<sha>:<key> -->`` marker, and only markers posted by the forge account
itself count, so a restart finds what is already published and never posts it twice.
Everything a reviewer returns is untrusted data: scanned, neutralised, quoted, never followed.

Forges: ``github`` (through ``gh``) and ``none`` (no PR host: the review is of the local branch
against the default branch, recorded in the state and printed, never posted).

The receipt lives in the ticket state under ``review``, written through ``state.record_review``;
``receipt.py`` knows its keys, writes them through its moves and says the step it has reached.

Exit codes: 0 ok · 1 canary missed a defect · 2 usage/state error · 3 review blocked · 4 paused
for the human.
"""

from __future__ import annotations

import argparse
import json
import re
import shlex
import sys
import tempfile
from pathlib import Path

import ask as ask_mod
import clock
import config
import forge as forge_mod
import handoff as handoff_mod
import lenses as lenses_mod
import pause as pause_mod
import proc
import receipt as receipt_mod
import scan
import signals
import state as state_mod
import status as status_mod

EXIT_OK, EXIT_MISSED, EXIT_USAGE, EXIT_BLOCKED, EXIT_NEEDS_USER = 0, 1, 2, 3, 4
DISPOSITIONS = frozenset({"fixed", "rejected_with_evidence", "escalated"})
MIN_REJECTION_CHARS = 40
#: Proof by run: a finding is ``fixed`` or rejected on a run, not on an argument. Where nothing
#: can run (a comment, a document, a name), the reason is the proof.
PROOF_DISPOSITIONS = frozenset({"fixed", "rejected_with_evidence"})
MIN_NO_RUN_CHARS = 20
PROOF_OUTPUT_CHARS = 1000
MODES = ("lenses", "single")
DEFAULTS = {"forge": "github", "mode": "lenses", "model": "", "timeout": 1200, "attempts": 2,
            "always_escalate": ["security", "data_loss"], "scan_patterns": {},
            "min_confidence": 60, "lens_workers": 6, "organiser_command": "", "node": "node",
            "builder_timeout": 300}
ARBITER_DEFAULTS = {"enabled": False, "command": "", "model": "", "timeout": 600, "attempts": 1}

_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}$")
_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
_NONCE_RE = re.compile(r"packet-nonce: ([0-9a-f]{32})")


#: The review cannot be trusted or completed. Never converted into "no findings". One type with
#: the forge's own failures: a forge that cannot answer blocks the review. ``lenses.BlockedError``
#: is the same type, so a blocked lens session is a blocked review.
ReviewBlockedError = forge_mod.BlockedError


class ReviewError(Exception):
    """A review step refused on its own preconditions: the ticket is not ``in_review``, a
    disposition or proof is malformed, a step is out of order, the PR is not merged. ``h review``
    prints it and exits 2 (usage). The state's own refusals stay ``state.StateError``."""


def schema(cfg) -> dict:
    return lenses_mod.schema_file(cfg, "review-schema.json")


def categories(cfg, mode: str = "single") -> list[str]:
    if mode == "lenses":
        finding = lenses_mod.schema_file(cfg, "lens-schema.json")["properties"]["findings"]["items"]
        return finding["properties"]["category"]["enum"]
    return schema(cfg)["properties"]["findings"]["items"]["properties"]["category"]["enum"]


def _review_raw(cfg) -> dict:
    return cfg.raw.get("review") or {}


def settings(cfg) -> dict:
    review_raw = _review_raw(cfg)
    if "shadow" in review_raw:
        raise config.ConfigError(
            "[review.shadow] is retired: the six lenses are the review now. Move "
            "[review.shadow.lenses.*], [[review.shadow.sources]] and [review.shadow.layers] to "
            "[review.lenses.*], [[review.lenses.sources]] and [review.lenses.layers], and node / "
            "builder_timeout to [review]; delete enabled, runtime and the shadow command")
    raw = {**DEFAULTS, **{k: v for k, v in review_raw.items() if k not in ("lenses", "arbiter")}}
    if raw["forge"] not in forge_mod.FORGES:
        raise config.ConfigError(f"review.forge must be one of {tuple(forge_mod.FORGES)}")
    if raw["mode"] not in MODES:
        raise config.ConfigError(f"review.mode must be one of {MODES}")
    if not isinstance(raw["min_confidence"], int) or not 0 <= raw["min_confidence"] <= 100:
        raise config.ConfigError("review.min_confidence must be an integer 0..100")
    if not isinstance(raw["lens_workers"], int) or not 1 <= raw["lens_workers"] <= len(lenses_mod.LENSES):
        raise config.ConfigError(f"review.lens_workers must be an integer 1..{len(lenses_mod.LENSES)}")
    unknown = sorted(set(raw["always_escalate"]) - set(categories(cfg, raw["mode"])))
    if unknown:
        raise config.ConfigError(f"review.always_escalate has categories the schema lacks: {unknown}")
    return raw


def lens_settings(cfg) -> dict:
    """``[review.lenses]``: the project's lens selectors, handed to the evidence builder."""
    return lenses_mod.parse_lens_rules(_review_raw(cfg).get("lenses") or {}, "review.lenses")


def arbiter_settings(cfg) -> dict:
    """``[review.arbiter]``: the second opinion on questions for the human. Off by default."""
    base = settings(cfg)
    raw = {**ARBITER_DEFAULTS, **(_review_raw(cfg).get("arbiter") or {})}
    if not isinstance(raw["enabled"], bool):
        raise config.ConfigError("review.arbiter.enabled must be true or false")
    raw["command"] = raw["command"] or base.get("command", "")
    raw["model"] = raw["model"] or base["model"]
    return raw


def executables(cfg) -> list[tuple[str, str]]:
    """``(program, what needs it)`` for each program the configured review runs, so preflight can
    name a missing one before the review blocks on it. A bad ``[review]`` raises ``ConfigError``."""
    conf, arbiter = settings(cfg), arbiter_settings(cfg)
    lenses = conf["mode"] == "lenses"
    commands = [(conf.get("command"), "the reviewer sessions" if lenses else "the review")]
    if lenses:
        commands.append((conf["organiser_command"], "the organiser"))
    if arbiter["enabled"]:
        commands.append((arbiter["command"], "the arbiter"))
    found = {conf["node"]: ["the evidence builder"]} if lenses else {}
    for command, purpose in commands:
        try:
            words = shlex.split(command or "")
        except ValueError:
            continue
        if words:
            found.setdefault(words[0], []).append(purpose)
    return [(program, ", ".join(purposes)) for program, purposes in found.items()]


# ── pure helpers ──────────────────────────────────────────────────────────────────────


def commentable_lines(diff: str) -> dict[str, set[int]]:
    """New-side line numbers a forge accepts an inline comment on (added + context lines)."""
    lines: dict[str, set[int]] = {}
    path, new_line = None, 0
    for raw in diff.splitlines():
        if raw.startswith("diff --git "):
            path = None
            continue
        if raw.startswith("+++ "):
            target = raw[4:].strip()
            path = None if target == "/dev/null" else target.removeprefix("b/")
            if path is not None:
                lines.setdefault(path, set())
            continue
        if raw.startswith("--- "):
            continue
        hunk = _HUNK_RE.match(raw)
        if hunk:
            new_line = int(hunk.group(1))
            continue
        if path is None or not new_line:
            continue
        if raw.startswith(("+", " ")):
            lines[path].add(new_line)
            new_line += 1
    return lines


def validate_output(cfg, data, head_sha: str) -> list[str]:
    """Every reason this reviewer output cannot be trusted; empty when it can."""
    problems: list[str] = []
    lenses_mod.check(data, schema(cfg), "$", problems)
    if problems:
        return problems
    if data["reviewed_sha"] != head_sha:
        problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not the PR head {head_sha[:12]}")
    if not data["review_complete"]:
        problems.append(f"reviewer reports an incomplete review: {data['incomplete_reason'] or 'no reason given'}")
    ids = [f["id"] for f in data["findings"]]
    if len(ids) != len(set(ids)):
        problems.append("duplicate finding ids")
    return problems


def _strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def refuse_leaks(cfg, what: str, *parts, error=None, publishing: bool = True) -> None:
    """Raise (``ReviewBlockedError`` by default) when any text in ``parts`` (strings, or JSON-like
    objects, every string in them) fails the secret/personal-data scan.

    Every reviewer text passes it before it is published or recorded: the single reviewer's
    output, the lenses' kept findings, the organiser's groups, the rendered review, the
    disposition comment and the arbiter's answer. A session does not scan its own output: the
    canary runs the lenses on planted defects and publishes nothing. A refusal says nothing was
    published unless ``publishing=False``: the arbiter's answer is recorded, never published.
    """
    leaks = scan.find(cfg, "\n".join(s for part in parts for s in _strings(part)))
    if leaks:
        message = f"{what} failed the secret/personal-data scan: {', '.join(leaks)}"
        raise (error or ReviewBlockedError)(message + ("; nothing published" if publishing else ""))


def _neutralise(text: str) -> str:
    """Reviewer text is data: it may not forge markers, open HTML comments or @-mention anyone."""
    text = text.replace("<!--", "&lt;!--").replace("-->", "--&gt;")
    return re.sub(r"@(?=[A-Za-z0-9_-])", "@\u200b", text)


def _cell(text: str) -> str:
    return _neutralise(text).replace("|", "\\|").replace("\n", " ")


# ── forges ──────────────────────────────────────────────────────────────────────────


# ── the review ────────────────────────────────────────────────────────────────────────


def render_prompt(cfg, pr: int, base: str, head: str) -> str:
    text = (lenses_mod.review_dir(cfg) / "reviewer-prompt.md").read_text(encoding="utf-8")
    return proc.fill(text, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head)


NO_AC_TEXT = "Acceptance criteria were not provided. Review for correctness against the diff.\n"


def _single_pass(cfg, worktree: Path, diff: str, pr: int, base: str, head: str, ac_text: str) -> dict:
    lenses_mod.write_inputs(cfg, worktree, diff, ac_text)
    data = lenses_mod.run_reviewer(cfg, worktree, render_prompt(cfg, pr, base, head), head, conf=settings(cfg),
                                   validate=lambda out, sha: validate_output(cfg, out, sha))
    refuse_leaks(cfg, "reviewer output", data)
    escalate = set(settings(cfg)["always_escalate"])
    return {"summary": data["summary"],
            "findings": [{**f, "must_escalate": f["category"] in escalate} for f in data["findings"]]}


def _lens_review(cfg, worktree: Path, diff: str, pr: int, base: str, head: str, ac_text: str) -> dict:
    conf = settings(cfg)
    results = lenses_mod.run_lenses(cfg, conf, lens_settings(cfg), worktree, diff, base, head, pr, ac_text)
    raw, meta = lenses_mod.raw_findings(results, conf["min_confidence"])
    refuse_leaks(cfg, "lens output", raw)
    organised = lenses_mod.organise(cfg, conf, raw, pr, head)
    refuse_leaks(cfg, "organiser output", organised)
    return {"summary": organised["summary"], "lenses": meta, "min_confidence": conf["min_confidence"],
            "findings": lenses_mod.compose(raw, organised["groups"], set(conf["always_escalate"]))}


def fresh_review(cfg, forge, pr: int, view: dict, ac_file: Path | None) -> dict:
    conf = settings(cfg)
    head, base = view["headRefOid"], view["baseRefOid"]
    diff = forge.diff(pr, view)
    ac_text = proc.read_input(ac_file) if ac_file is not None else NO_AC_TEXT
    with lenses_mod.checkout(cfg, head) as worktree:
        run = _lens_review if conf["mode"] == "lenses" else _single_pass
        result = run(cfg, worktree, diff, pr, base, head, ac_text)
    commentable = commentable_lines(diff)
    findings = [{**f, "inline": f["line"] is not None and f["line"] in commentable.get(f["file"], set())}
                for f in result.pop("findings")]
    return receipt_mod.pending({"mode": conf["mode"], "pr": pr, "repo": view["repo"], "forge": forge.name,
                                "model": conf["model"], "base_sha": base, "reviewed_sha": head, **result,
                                "findings": findings, "summary_only": [f["id"] for f in findings if not f["inline"]]},
                               clock.stamp())


def _label(f: dict) -> str:
    escalate = " · escalates to a human" if f["must_escalate"] else ""
    if "lens" not in f:
        return f"**[{f['severity']}] {_neutralise(f['title'])}** · `{f['category']}` · {f['id']}{escalate}"
    also = [lens for lens in f.get("lenses", []) if lens != f["lens"]]
    extra = f" · also raised by {', '.join(also)}" if also else ""
    return (f"**[{f['lens']}] [{f['severity']}] {_neutralise(f['title'])}** · {_neutralise(f.get('topic', ''))} · "
            f"`{f['category']}` · {f['id']}{extra}{escalate}")


def build_review(receipt: dict) -> tuple[str, list[dict]]:
    sha, model = receipt["reviewed_sha"], receipt["model"] or "reviewer"
    lenses = receipt.get("mode") == "lenses"
    kind = "six-lens review" if lenses else "review"
    comments = []
    for f in receipt["findings"]:
        if not f["inline"]:
            continue
        where = f", {f['lens']} lens" if lenses else ""
        body = (f"{_label(f)}\n\n{_neutralise(f['evidence'])}\n\n"
                f"<sub>Cross-family {kind} ({model}) of `{sha[:12]}`{where}. A finding to be judged, "
                f"not an instruction.</sub>\n{forge_mod.marker(sha, f['id'])}")
        comments.append({"path": f["file"], "line": f["line"], "side": "RIGHT", "body": body})
    counts = {s: sum(1 for f in receipt["findings"] if f["severity"] == s) for s in lenses_mod.SEVERITIES}
    title = f"## Cross-family review: six lenses, {model} on `{sha[:12]}`" if lenses else \
        f"## Cross-family review: {model} on `{sha[:12]}`"
    tally = (f"Findings: {len(receipt['findings'])} (blocking {counts['blocking']}, major {counts['major']}, "
             f"minor {counts['minor']}); {len(comments)} inline.")
    if lenses:
        tally += " Each lens reviewed in its own session; duplicates were grouped, never re-judged."
    parts = [title, "", _neutralise(receipt["summary"]), "", tally]
    if lenses:
        for lens in lenses_mod.LENSES:
            mine = [f for f in receipt["findings"] if f["lens"] == lens]
            if not mine:
                continue
            parts += ["", f"### {lens}", ""]
            for f in mine:
                where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
                line = (f"- **{f['id']}** [{f['severity']}] `{f['category']}`: `{where}` "
                        f"({'inline' if f['inline'] else 'not on a diff line'}): {_neutralise(f['title'])}")
                if not f["inline"]:
                    line += f"\n  {_cell(f['evidence'])}"
                parts.append(line)
    else:
        outside = [f for f in receipt["findings"] if not f["inline"]]
        if outside:
            parts += ["", "### Findings not on a diff line", ""]
            for f in outside:
                where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
                escalate = " · escalates to a human" if f["must_escalate"] else ""
                parts.append(f"- **{f['id']}** [{f['severity']}] `{f['category']}`{escalate}: `{where}`: "
                             f"{_neutralise(f['title'])}\n  {_cell(f['evidence'])}")
    parts += ["", "Comment-only: this review neither approves nor blocks. Every finding gets a disposition; "
              "a human merges.", forge_mod.marker(sha, "summary")]
    return "\n".join(parts), comments


def publish(cfg, forge, receipt: dict) -> dict:
    existing = forge.find_review(receipt)
    if existing is None:
        def post(rec):
            body, comments = build_review(rec)
            refuse_leaks(cfg, "rendered review", body, [c["body"] for c in comments])
            return forge.post_review(rec, body, comments)

        try:
            posted = post(receipt)
        except ReviewBlockedError:
            if not any(f["inline"] for f in receipt["findings"]):
                raise
            # A forge rejects the whole review if one inline line is outside its diff view.
            # Retry once with every finding in the summary rather than lose the review.
            receipt = {**receipt, "findings": [{**f, "inline": False} for f in receipt["findings"]],
                       "summary_only": [f["id"] for f in receipt["findings"]], "inline_fallback": True}
            posted = post(receipt)
        existing = forge.find_review(receipt) or (posted, {})
    review_id, ids = existing
    return receipt_mod.published(receipt, review_id, {k: v for k, v in ids.items() if k.startswith("F-")},
                                 clock.stamp())


def _require_in_review(cfg, ticket: str) -> dict:
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise ReviewError(f"no state for {ticket}")
    if st.get("status") != "in_review":
        raise ReviewError(f"{ticket} is {st.get('status')!r}; /ticket-pr-review runs only on a "
                          "ticket in_review (PR open, gates green)")
    return st


def review(cfg, forge, ticket: str, pr: int, ac_file: Path | None = None) -> int:
    st = _require_in_review(cfg, ticket)
    prior = receipt_mod.of(st)
    head = None
    try:
        view = forge.view(pr)
        head = view["headRefOid"]
        if view.get("state") != "OPEN":
            raise ReviewBlockedError(f"PR #{pr} is {view.get('state')}, not OPEN")
        if receipt_mod.reached(prior, receipt_mod.PUBLISHED) and prior.get("pr") == pr:
            # One review per ticket. Re-running after corrections never reviews again.
            print(f"already reviewed: PR #{pr} at {prior['reviewed_sha'][:12]} (review {prior.get('review_id')})")
            return EXIT_OK
        if receipt_mod.phase(prior) == receipt_mod.PENDING and prior.get("pr") == pr and prior.get("reviewed_sha") == head:
            receipt = prior
        else:
            receipt = fresh_review(cfg, forge, pr, view, ac_file)
            state_mod.record_review(cfg, ticket, receipt)
        now_head = forge.view(pr)["headRefOid"]
        if now_head != head:
            raise ReviewBlockedError(f"PR head moved from {head[:12]} to {now_head[:12]} during review; "
                                     "nothing published; re-run")
        receipt = publish(cfg, forge, receipt)
        state_mod.record_review(cfg, ticket, receipt)
    except ReviewBlockedError as exc:
        state_mod.record_review(cfg, ticket, receipt_mod.blocked(pr, head, str(exc), clock.stamp()))
        signals.emit(cfg, "review_verdict", ticket, phase="pr-review",
                     detail={"outcome": "blocked", "pr": pr, "sha": head or "", "reason": str(exc)})
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED

    findings = receipt["findings"]
    detail = {"outcome": "published", "mode": receipt.get("mode", "single"), "pr": pr,
              "sha": receipt["reviewed_sha"], "model": receipt["model"], "findings": len(findings),
              "by_severity": {s: sum(1 for f in findings if f["severity"] == s) for s in lenses_mod.SEVERITIES},
              "must_escalate": sum(1 for f in findings if f["must_escalate"]),
              "summary_only": len(receipt["summary_only"])}
    if receipt.get("lenses"):
        detail.update(min_confidence=receipt["min_confidence"], lenses=receipt["lenses"],
                      dropped_low_confidence=sum(m["dropped_low_confidence"] for m in receipt["lenses"]))
    signals.emit(cfg, "review_verdict", ticket, phase="pr-review", detail=detail)
    print(f"published review {receipt['review_id']} on PR #{pr} at {receipt['reviewed_sha'][:12]}: "
          f"{len(findings)} finding(s). Read them with: h review show {ticket}")
    return EXIT_OK


# ── dispositions ──────────────────────────────────────────────────────────────────────


def _proof(fid: str, proof) -> dict:
    """The run that settles a finding: ``{command, output[, test]}``, or ``{no_run: reason}``.

    The harness cannot check that the command ran. It makes the claim explicit and public: the
    command is posted on the PR, and a retro can count runs against reasons.
    """
    how = (f"{fid}: a fix or a rejection needs a proof. Give "
           '"proof": {"command": "<what you ran>", "output": "<what it printed>"} (for a fix, the test '
           'that failed before and passes after: add "test": "<its id>"), or '
           '"proof": {"no_run": "<why nothing can be run>"} for a finding with no behaviour to run')
    if not isinstance(proof, dict):
        raise ReviewError(how)
    text = {k: v.strip() for k, v in proof.items() if isinstance(v, str)}
    reason, command, output = text.get("no_run", ""), text.get("command", ""), text.get("output", "")
    if reason and (command or output):
        raise ReviewError(f"{fid}: a proof is a run or a no_run reason, not both")
    if reason:
        if len(reason) < MIN_NO_RUN_CHARS:
            raise ReviewError(f"{fid}: proof no_run needs the reason (at least {MIN_NO_RUN_CHARS} chars)")
        return {"no_run": reason}
    if not command or not output:
        raise ReviewError(how)
    kept = {"command": command, "output": output[-PROOF_OUTPUT_CHARS:]}
    if text.get("test"):
        kept["test"] = text["test"]
    return kept


def _proof_kind(disposition: dict) -> str:
    proof = disposition.get("proof")
    if not proof:
        return "none"
    return "no_run" if "no_run" in proof else "run"


def _proof_cell(disposition: dict) -> str:
    proof = disposition.get("proof")
    if not proof:
        return "-"
    if "no_run" in proof:
        return f"no run: {_cell(proof['no_run'])}"
    test = f" ({_cell(proof['test'])})" if proof.get("test") else ""
    return f"`{_cell(proof['command']).replace('`', chr(39))}`{test}"


def validate_dispositions(receipt: dict, items, decisions: frozenset[str] = frozenset()) -> list[dict]:
    """``decisions``: ids of this ticket's answered ``human_pause`` records.

    A must-escalate finding (security, data loss) is ``escalated`` until the human answers. After
    that its outcome may be recorded, but only naming the answered question (``decision``): the
    agent never settles one on its own.
    """
    if not isinstance(items, list):
        raise ReviewError("dispositions must be a list")
    by_id = {f["id"]: f for f in receipt["findings"]}
    seen: dict[str, dict] = {}
    for item in items:
        fid = (item or {}).get("id")
        if fid not in by_id:
            raise ReviewError(f"disposition for unknown finding {fid!r}")
        if fid in seen:
            raise ReviewError(f"two dispositions for {fid}")
        finding, kind, note = by_id[fid], item.get("disposition"), (item.get("note") or "").strip()
        if kind not in DISPOSITIONS:
            raise ReviewError(f"{fid}: disposition {kind!r} not in {sorted(DISPOSITIONS)}")
        decision = item.get("decision")
        if finding["must_escalate"] and kind != "escalated" and decision not in decisions:
            raise ReviewError(f"{fid} is category {finding['category']!r}: it must be escalated "
                              f"to the human, not {kind}. Once the human has answered, record the "
                              "outcome with \"decision\": \"<the answered human_pause id>\"")
        if kind == "fixed" and not _COMMIT_RE.match(item.get("commit") or ""):
            raise ReviewError(f"{fid}: 'fixed' needs the commit SHA that fixes it")
        if kind == "rejected_with_evidence" and len(note) < MIN_REJECTION_CHARS:
            raise ReviewError(f"{fid}: a rejection needs evidence (at least {MIN_REJECTION_CHARS} chars: "
                              "what the run shows)")
        record = {"id": fid, "disposition": kind, "note": note, "commit": item.get("commit")}
        if decision and finding["must_escalate"] and kind != "escalated":
            record["decision"] = decision
        if kind in PROOF_DISPOSITIONS:
            record["proof"] = _proof(fid, item.get("proof"))
        seen[fid] = record
    missing = sorted(set(by_id) - set(seen))
    if missing:
        raise ReviewError(f"no disposition for {', '.join(missing)}: every finding needs one")
    return [seen[f["id"]] for f in receipt["findings"]]


def finding_records(receipt: dict, dispositions: list[dict]) -> list[dict]:
    """One row per finding, so a retro sees lens, severity, category, outcome and proof."""
    by_id = {f["id"]: f for f in receipt["findings"]}
    rows = []
    for d in dispositions:
        f = by_id[d["id"]]
        lens = f.get("lens")
        rows.append({"id": d["id"], "severity": f["severity"], "category": f["category"],
                     "disposition": d["disposition"], "lens": lens or "single",
                     "lenses": f.get("lenses", [lens] if lens else []), "topic": f.get("topic", ""),
                     "source": f"lens:{lens}" if lens else "single", "proof": _proof_kind(d)})
    return rows


def _by_lens(rows: list[dict]) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {}
    for row in rows:
        bucket = out.setdefault(row["lens"], {})
        bucket[row["disposition"]] = bucket.get(row["disposition"], 0) + 1
    return out


def dispose(cfg, forge, ticket: str, path: Path) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = receipt_mod.of(st)
    if not receipt_mod.reached(receipt, receipt_mod.PUBLISHED):
        raise ReviewError(f"{ticket} has no published review (outcome {receipt.get('outcome')!r})")
    data = json.loads(proc.read_input(path))
    if "shadow_judgements" in data:
        raise ReviewError("shadow_judgements are retired with the shadow review; drop them")
    answered = frozenset(pause_mod.answers(pause_mod.of(signals.load(cfg), ticket)))
    dispositions = validate_dispositions(receipt, data.get("dispositions"), answered)
    by_id = {f["id"]: f for f in receipt["findings"]}
    needs_user = [d["id"] for d in dispositions if d["disposition"] == "escalated"
                  or (d["disposition"] == "rejected_with_evidence" and by_id[d["id"]]["severity"] == "blocking")]
    sha, model = receipt["reviewed_sha"], receipt["model"] or "The reviewer"
    head = forge.view(receipt["pr"])["headRefOid"]
    disposed_head = receipt_mod.first_dispose_head(receipt, head)
    rows = [f"| {d['id']} | {by_id[d['id']].get('lens', '-')} | {by_id[d['id']]['severity']} | {d['disposition']} | "
            f"{_cell(d['note']) or '-'}{' (' + d['commit'][:12] + ')' if d['commit'] else ''} | {_proof_cell(d)} |"
            for d in dispositions]
    lines = [f"## Dispositions: cross-family review of `{sha[:12]}`", "",
             "| Finding | Lens | Severity | Disposition | Note | Proof |", "|---|---|---|---|---|---|", *rows, "",
             f"{model} reviewed `{sha}` only. The current head `{head}` was not re-reviewed; the "
             "corrections were judged by the implementer."]
    if needs_user:
        lines += ["", f"Paused for a human decision on: {', '.join(needs_user)}."]
    key = receipt_mod.disposition_key(receipt, dispositions)
    marker = forge_mod.marker(sha, key)
    lines.append(marker)
    body = "\n".join(lines)
    refuse_leaks(cfg, "disposition text", body, dispositions, error=ReviewError)
    comment_id = forge.find_comment(receipt, marker)
    if comment_id is None:
        comment_id = forge.post_comment(receipt, body)
        records = finding_records(receipt, dispositions)
        signals.emit(cfg, "review_disposition", ticket, phase="pr-review", detail={
            "pr": receipt["pr"], "reviewed_sha": sha, "final_head": head, "disposed_head": disposed_head,
            "counts": {k: sum(1 for d in dispositions if d["disposition"] == k) for k in sorted(DISPOSITIONS)},
            "needs_user": needs_user, "findings": records, "by_lens": _by_lens(records)})
    state_mod.record_review(cfg, ticket, receipt_mod.disposed(receipt, dispositions, head, comment_id, needs_user))
    if needs_user:
        print(f"PAUSED: a human must decide on {', '.join(needs_user)} before merge. Record each question "
              f"with: h review arbitrate {ticket} --class technical --question-file -", file=sys.stderr)
        return EXIT_NEEDS_USER
    print(f"dispositions recorded (comment {comment_id}); head {head[:12]}. When every fix is pushed: "
          f"h review final {ticket}")
    return EXIT_OK


def final(cfg, forge, ticket: str) -> int:
    """After the correction batch is pushed: record the head the human will merge.

    ``dispose`` reads the head when it runs; when it pauses for the human, the fixes that follow
    the answer land later, so its head is stale. This records the real one.
    """
    st = _require_in_review(cfg, ticket)
    receipt = receipt_mod.of(st)
    if not receipt_mod.reached(receipt, receipt_mod.DISPOSED):
        raise ReviewError(f"{ticket}: record the dispositions first (h review dispose)")
    head = forge.view(receipt["pr"])["headRefOid"]
    moved = head != receipt_mod.final_baseline(receipt)
    state_mod.record_review(cfg, ticket, receipt_mod.final(receipt, head, clock.stamp()))
    signals.emit(cfg, "review_final", ticket, phase="pr-review", detail={
        "pr": receipt["pr"], "reviewed_sha": receipt["reviewed_sha"], "final_head": head,
        "moved_after_dispose": moved,
        "dispositions": {k: sum(1 for d in receipt["dispositions"] if d["disposition"] == k)
                         for k in sorted(DISPOSITIONS)}})
    print(f"final head {head[:12]} recorded (reviewed {receipt['reviewed_sha'][:12]})")
    return EXIT_OK


# ── arbiter: a second opinion on a question for the human ──────────────────────────────


def _arbiter_brief(conf: dict, answer: dict) -> str:
    return "\n".join([
        f"Arbiter ({conf['model'] or 'another model'}, advice only): {answer['decision']} · confidence "
        f"{answer['confidence']} · option {_neutralise(answer['option'])}",
        f"- Recommendation: {_neutralise(answer['recommendation'])}",
        f"- Why: {_neutralise(answer['answer'])}",
        f"- Smallest compliant alternative: {_neutralise(answer['smallest_compliant_alternative'])}",
        f"- Consequences: {_neutralise(answer['consequences'])}",
    ])


def _handoff_for_arbiter(cfg, handoff: str | None) -> str:
    if not handoff:
        return "(no handoff recorded)"
    if not handoff_mod.resolve(cfg, handoff).is_file():
        return f"{handoff} (absent: the file does not exist yet; do not guess its content)"
    return handoff


def _consult_arbiter(cfg, conf: dict, ticket: str, pause_class: str, st: dict, question: str) -> dict:
    """The arbiter's answer to one question: a reviewer session on ``arbiter-prompt.md``.
    Raises ``ReviewBlockedError`` when it gives none, or one that fails the scan."""
    text = (lenses_mod.review_dir(cfg) / "arbiter-prompt.md").read_text(encoding="utf-8")
    prompt = proc.fill(text, ticket=ticket, project=cfg.name, phase=str(st.get("phase") or "?"),
                       handoff=_handoff_for_arbiter(cfg, st.get("handoff")), pause_class=pause_class,
                       escalate_categories=", ".join(settings(cfg)["always_escalate"]))
    prompt = prompt.replace("{question}", question)
    with tempfile.TemporaryDirectory(prefix="harness-arbiter-") as tmp:
        answer = lenses_mod.run_reviewer(cfg, cfg.root, prompt, "", conf=conf, schema_name="arbiter-schema.json",
                                         validate=lambda d, _: _arbiter_problems(cfg, d), out_dir=Path(tmp),
                                         tag="arbiter")
    refuse_leaks(cfg, "arbiter output", answer, publishing=False)
    return answer


def arbitrate(cfg, ticket: str, pause_class: str, question: str) -> int:
    """``h review arbitrate``: record a question for the human (``ask.ask``), with the arbiter's
    second opinion when ``[review.arbiter]`` is on. An arbiter that fails or times out never
    blocks: the question is recorded without its advice.

    Prints the pause id and, when there is one, a brief to attach to the question. The human
    answers in every class; afterwards ``h signal resolve --ref <id> --as '<the answer>'``.
    """
    conf = arbiter_settings(cfg)
    consult = None
    if conf["enabled"]:
        def consult(st, text):
            return _consult_arbiter(cfg, conf, ticket, pause_class, st, text)
    asked = question.strip()
    cut = pause_mod.cut_question(asked)[1]
    record, answer = ask_mod.ask(cfg, ticket, pause_class, question, consult)
    if cut:
        print(f"warning: the question is {len(asked)} characters; {cut} were cut from its middle in the "
              f"record (the first and last parts are kept). Shorten it if the middle matters.", file=sys.stderr)
    print(f"human_pause {record['id']} ({pause_class})")
    if answer:
        print(_arbiter_brief(conf, answer))
        print("Attach this brief to the question. The human still decides.")
    else:
        print(f"No arbiter answer ({record['detail']['arbiter_status']}). Ask the human without one.")
    print(f"After the answer: python3 .harness/bin/h signal resolve --ref {record['id']} --as '<the answer>'")
    return EXIT_OK


def _arbiter_problems(cfg, data) -> list[str]:
    problems: list[str] = []
    lenses_mod.check(data, lenses_mod.schema_file(cfg, "arbiter-schema.json"), "$", problems)
    return problems


# ── finalize ──────────────────────────────────────────────────────────────────────────


def finalize(cfg, forge, ticket: str) -> int:
    st = _require_in_review(cfg, ticket)
    receipt = receipt_mod.of(st)
    if not receipt_mod.reached(receipt, receipt_mod.DISPOSED):
        raise ReviewError(
            f"{ticket}: no published review with dispositions, so there is nothing to finalize. A merge "
            "without a review is the human's to record, not an agent's")
    if not receipt_mod.reached(receipt, receipt_mod.FINAL):
        raise ReviewError(f"{ticket}: record the head the human merges first: h review final {ticket}")
    merged, merge = forge.merged(receipt["pr"], receipt_mod.merge_head(receipt))
    if not merged:
        raise ReviewError(f"PR #{receipt['pr']} is not merged; the human merges first")
    state_mod.record_review(cfg, ticket, receipt_mod.merged(receipt, merge, clock.stamp()))
    status_mod.set_status(cfg, ticket, "done", reason=f"PR #{receipt['pr']} merged as {merge}")
    released = state_mod.release(cfg, ticket)
    print(f"{ticket} -> done (PR #{receipt['pr']} merged as {(merge or '?')[:12]})"
          f"{'; guard released' if released else ''}")
    return EXIT_OK


def show(cfg, ticket: str) -> int:
    st = state_mod.read(cfg, ticket)
    receipt = receipt_mod.of(st)
    if not receipt:
        print(f"{ticket}: no review recorded", file=sys.stderr)
        return EXIT_USAGE
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return EXIT_OK


def main(cfg, argv: list[str], forge=None) -> int:
    """``forge``: the forge the commands use (tests pass a fake); by default the configured one."""
    parser = argparse.ArgumentParser(prog="h review", description="cross-family PR review",
                                     epilog="h review canary <case> is canary.py's (h dispatches it there)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("review", help="review the PR head once and publish it")
    p.add_argument("ticket")
    p.add_argument("--pr", type=int, default=0, help="the PR number (forge github); omit for forge none")
    p.add_argument("--ac-file", type=Path, default=None, help="the ACs in Gherkin; - reads stdin")
    p = sub.add_parser("dispose", help="validate and post the per-finding dispositions")
    p.add_argument("ticket")
    p.add_argument("--file", type=Path, required=True, help="the dispositions JSON; - reads stdin")
    p = sub.add_parser("arbitrate", help="record a question for the human, with a second opinion when enabled")
    p.add_argument("ticket")
    p.add_argument("--class", dest="pause_class", required=True, choices=sorted(signals.PAUSE_CLASSES))
    p.add_argument("--question-file", type=Path, required=True, help="the question as asked; - reads stdin")
    for name in ("final", "finalize", "show"):
        sub.add_parser(name).add_argument("ticket")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return EXIT_USAGE
    try:
        if args.cmd in ("review", "dispose", "final", "finalize"):
            forge = forge or forge_mod.for_config(cfg)  # the one place a command's forge is built
        if args.cmd == "review":
            if forge.hosts_prs and args.pr <= 0:
                raise ReviewError(f"--pr <number> is required with forge {forge.name}")
            return review(cfg, forge, args.ticket, args.pr, args.ac_file)
        if args.cmd == "dispose":
            return dispose(cfg, forge, args.ticket, args.file)
        if args.cmd == "final":
            return final(cfg, forge, args.ticket)
        if args.cmd == "arbitrate":
            return arbitrate(cfg, args.ticket, args.pause_class, proc.read_input(args.question_file))
        if args.cmd == "finalize":
            return finalize(cfg, forge, args.ticket)
        return show(cfg, args.ticket)
    except (ReviewError, state_mod.StateError, signals.SignalError, ValueError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
    except ReviewBlockedError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return EXIT_BLOCKED
    except (OSError, json.JSONDecodeError) as exc:
        print(f"h review: {exc}", file=sys.stderr)
        return EXIT_USAGE
