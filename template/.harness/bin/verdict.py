"""Review-agent verdicts: filed by the SubagentStop hook, required by the gates.

Three entry points, one filing path (:func:`file_verdict`):

* **hook** (primary in Claude Code): the SubagentStop shim calls :func:`hook_main`. It locates
  the agent that just stopped, extracts its JSON verdict from its own transcript and files it.
* **file** (agents without a SubagentStop hook, or a manual fallback):
  ``h verdict file <ID> <agent> < verdict.json``.
* **require** (the gate): ``h verdict require <ID> <agent>… [--phase P]`` exits 1 when an agent
  has no verdict filed in the phase. This replaces the prose "verify it landed".

Filing records the verdict in the ticket state (agent, phase, content hash, top-level
``verdict`` value) and inserts the full JSON under ``## Agent Outputs`` in the handoff, just
before ``## Post-mortem``.

Extraction (ported from the original hook, behaviour kept):

* The selection signal is a JSON object carrying a review-verdict key. Preference: the whole
  message, then a fenced ```json block, then the largest verdict-bearing top-level object,
  decoded with ``raw_decode`` (never by counting braces: a brace inside a JSON string broke
  that once).
* When the agent handed back, only its NEWEST handback is judged, so a re-run never files its
  predecessor. Otherwise assistant text is scanned newest-first.
* The stop can fire before the final line is flushed: the transcript is re-read for up to
  ``RETRY_WINDOW`` seconds until a verdict not already filed appears.
* Routing comes from the payload alone. No agent transcript on disk, or an agent type that is
  not a review agent, is a no-op, never "the newest sibling".
* Idempotent: dedupe on normalised verdict content, via a marker and by re-normalising every
  JSON object already in the handoff.

The hook always exits 0 and never raises into the session. Every invocation logs why it filed
or no-op'd to ``.harness/run/subagent-hook.log``; the last raw payload is mirrored beside it.
A review agent whose verdict could not be extracted emits a ``hook_noop`` signal. A verdict that
is filed for the first time emits an ``agent_verdict`` signal (agent, verdict, hash, the running
phase), and so does an agent that answered ``BLOCKED — missing: […]``: a refusal for missing
input is a verdict, not a dropped one, and it is counted, never filed.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_AGENTS = ("tdd-reviewer", "architecture-reviewer", "security-reviewer", "runtime-evaluator")
VERDICT_KEYS = frozenset(
    {"verdict", "ac_validation", "findings", "coverage_gaps", "sast_triage", "traceability",
     "out_of_scope_files", "uncertain"}
)
HANDBACK_TOOL = "SubagentHandback"
POSTMORTEM_ANCHOR = "\n## Post-mortem\n"
RETRY_WINDOW = 2.0  # tests shrink these
RETRY_DELAY = 0.1
_DECODER = json.JSONDecoder()


class VerdictError(ValueError):
    pass


def review_agents(cfg) -> frozenset[str]:
    agents = (cfg.raw.get("verdicts") or {}).get("agents")
    return frozenset(agents) if isinstance(agents, list) and agents else frozenset(DEFAULT_AGENTS)


# ── extraction ───────────────────────────────────────────────────────────────────────────


def try_load(text: str):
    try:
        obj = json.loads(text)
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def is_verdict(obj) -> bool:
    return isinstance(obj, dict) and bool({k.lower() for k in obj} & VERDICT_KEYS)


def norm(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)


def verdict_hash(obj) -> str:
    return hashlib.sha1(norm(obj).encode(), usedforsecurity=False).hexdigest()[:10]


def fenced_blocks(text: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"```(?:json)?[ \t]*\r?\n?(.*?)```", text, re.DOTALL)]


def objects_in(text: str) -> list[dict]:
    """Top-level JSON objects that parse, in order. ``raw_decode`` at each ``{``."""
    out, i, n = [], 0, len(text)
    while i < n:
        i = text.find("{", i)
        if i < 0:
            break
        try:
            obj, end = _DECODER.raw_decode(text, i)
        except ValueError:
            i += 1
            continue
        if isinstance(obj, dict):
            out.append(obj)
            i = end
        else:  # pragma: no cover
            i += 1
    return out


def extract_verdict(text: str | None):
    if not text:
        return None
    whole = try_load(text.strip())
    if is_verdict(whole):
        return whole
    for block in fenced_blocks(text):
        for obj in objects_in(block):
            if is_verdict(obj):
                return obj
    best = None
    for obj in objects_in(text):
        if is_verdict(obj):
            size = len(norm(obj))
            if best is None or size > best[1]:
                best = (obj, size)
    return best[0] if best else None


def iter_jsonl(path):
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        yield json.loads(line)
                    except Exception:
                        continue
    except Exception:
        return


def text_of(entry: dict) -> str | None:
    if entry.get("type") != "assistant":
        return None
    msg = entry.get("message")
    if not isinstance(msg, dict):
        return None
    content = msg.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and isinstance(block.get("text"), str):
                parts.append(block["text"])
            elif block.get("type") == "tool_use" and block.get("name") == HANDBACK_TOOL:
                message = (block.get("input") or {}).get("message")
                if isinstance(message, str):
                    parts.append(message)
        return "\n".join(parts) if parts else None
    return None


def handback_of(entry: dict) -> str | None:
    if entry.get("type") != "assistant":
        return None
    content = (entry.get("message") or {}).get("content")
    if not isinstance(content, list):
        return None
    for block in reversed(content):
        if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == HANDBACK_TOOL:
            message = (block.get("input") or {}).get("message")
            if isinstance(message, str):
                return message
    return None


def verdict_from_transcript(path):
    entries = list(iter_jsonl(path))
    handbacks = [m for m in (handback_of(e) for e in entries) if m is not None]
    if handbacks:
        return extract_verdict(handbacks[-1])
    for text in reversed([t for t in (text_of(e) for e in entries) if t]):
        obj = extract_verdict(text)
        if obj is not None:
            return obj
    return None


def final_text(path) -> str:
    """The agent's last word: its newest handback, else its newest assistant text."""
    entries = list(iter_jsonl(path))
    handbacks = [m for m in (handback_of(e) for e in entries) if m is not None]
    if handbacks:
        return handbacks[-1]
    texts = [t for t in (text_of(e) for e in entries) if t]
    return texts[-1] if texts else ""


_BLOCKED_RE = re.compile(r"^\s*\**BLOCKED\b")


def has_handback(path) -> bool:
    return any(handback_of(e) is not None for e in iter_jsonl(path))


def verdict_with_retry(path, already=frozenset()):
    deadline = time.monotonic() + RETRY_WINDOW
    while True:
        obj = verdict_from_transcript(path)
        if (obj is not None and verdict_hash(obj) not in already) or time.monotonic() >= deadline:
            return obj
        time.sleep(RETRY_DELAY)


def read_meta(transcript: str) -> dict | None:
    meta = re.sub(r"\.jsonl$", "", transcript) + ".meta.json"
    try:
        with open(meta, encoding="utf-8") as fh:
            obj = json.load(fh)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


# ── filing ───────────────────────────────────────────────────────────────────────────────


def existing_hashes(text: str) -> set[str]:
    return {verdict_hash(o) for o in objects_in(text) if is_verdict(o)}


def _handoff_path(cfg, st: dict) -> Path | None:
    handoff = st.get("handoff")
    if not handoff:
        return None
    path = Path(handoff)
    path = path if path.is_absolute() else cfg.root / path
    return path if path.is_file() else None


def append_to_handoff(handoff: Path, obj: dict, agent: str) -> str:
    """Insert the verdict before ``## Post-mortem`` (or at EOF). Returns what happened."""
    blob, digest = norm(obj), verdict_hash(obj)
    existing = handoff.read_text(encoding="utf-8")
    if f"agent-json:{digest}" in existing or digest in existing_hashes(existing):
        return "duplicate"
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    section = "" if "## Agent Outputs" in existing else "\n## Agent Outputs\n"
    entry = f"\n### {ts} — {agent} <!-- agent-json:{digest} -->\n```json\n{blob}\n```\n"
    at = existing.find(POSTMORTEM_ANCHOR)
    updated = existing + section + entry if at < 0 else existing[:at] + section + entry + existing[at:]
    fd, tmp = tempfile.mkstemp(dir=handoff.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(updated)
        os.replace(tmp, handoff)  # atomic: a crash never truncates the handoff
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return "inserted"


def file_verdict(cfg, ticket: str, agent: str, obj: dict, via: str = "file") -> dict:
    """Record ``obj`` in state and the handoff. Idempotent on content."""
    import state as state_mod

    if not is_verdict(obj):
        raise VerdictError(f"not a verdict: a JSON object needs one of {sorted(VERDICT_KEYS)}")
    st = state_mod.read(cfg, ticket)
    if st is None:
        raise VerdictError(f"no state for {ticket}")
    digest = verdict_hash(obj)
    handoff = _handoff_path(cfg, st)
    handoff_result = append_to_handoff(handoff, obj, agent) if handoff else "no handoff"
    recorded = state_mod.record_verdict(cfg, ticket, agent, digest, obj.get("verdict"), via=via)
    return {"hash": digest, "handoff": handoff_result, "state": recorded}


def missing(cfg, ticket: str, agents: list[str], phase: str | None = None) -> tuple[str, list[str]]:
    import state as state_mod

    st = state_mod.read(cfg, ticket)
    if st is None:
        raise VerdictError(f"no state for {ticket}")
    phase = phase or st.get("phase")
    have = {v["agent"] for v in st.get("verdicts", []) if v.get("phase") == phase}
    return phase, [a for a in agents if a not in have]


# ── hook ─────────────────────────────────────────────────────────────────────────────────


class _HookLog:
    def __init__(self, cfg):
        self.path = cfg.run_dir / "subagent-hook.log" if cfg else None

    def __call__(self, message: str) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.datetime.now().isoformat(timespec='milliseconds')} {message}\n")
        except Exception:
            pass


def _noop_signal(cfg, ticket, reason, agent_type, agent_id, session_id="") -> None:
    try:
        import signals

        signals.emit(cfg, "hook_noop", ticket or "-", phase="subagent-stop",
                     detail={"reason": reason, "agent_type": agent_type or "", "agent_id": agent_id or ""},
                     session_id=session_id or None)
    except Exception:
        pass


EVALUATOR = "runtime-evaluator"


def evaluator_summary(obj: dict) -> dict:
    """What the run audit needs of G1's verdict: each AC's status, the evidence sources, and per
    AC the route it was judged by with its own sources. An AC result with no ``route`` gets no
    ``ac_routes`` entry: the record never invents one."""
    results = obj.get("ac_results")
    results = [r for r in results if isinstance(r, dict)] if isinstance(results, list) else []
    sources, routes = set(), {}
    for result in results:
        evidence = result.get("evidence")
        own = {str(e["source"]) for e in (evidence if isinstance(evidence, list) else [])
               if isinstance(e, dict) and e.get("source")}
        sources |= own
        if result.get("ac") and result.get("route"):
            routes[str(result["ac"])] = {"route": str(result["route"]), "sources": sorted(own)}
    return {"evidence_sources": sorted(sources),
            "ac_status": {str(r["ac"]): str(r.get("status")) for r in results if r.get("ac")},
            "ac_routes": routes}


def _verdict_signal(cfg, ticket, phase, agent_type, agent_id, verdict, extra=None, session_id="") -> None:
    try:
        import signals

        detail = {"agent_type": agent_type, "agent_id": agent_id or "", "verdict": verdict, **(extra or {})}
        signals.emit(cfg, "agent_verdict", ticket, phase=phase, detail=detail, session_id=session_id or None)
    except Exception:
        pass


def hook(cfg, raw: str) -> str:
    """One SubagentStop firing. Returns the outcome (for tests); never raises."""
    import state as state_mod

    log = _HookLog(cfg)
    try:
        (cfg.run_dir).mkdir(parents=True, exist_ok=True)
        (cfg.run_dir / "subagent-hook.rawstdin").write_text(raw, encoding="utf-8")
    except Exception:
        pass
    payload = try_load(raw) or {}
    agent_id = payload.get("agent_id") or ""
    session_id = str(payload.get("session_id") or "")
    transcript = payload.get("agent_transcript_path")
    if not transcript or not os.path.exists(transcript):
        log(f"stop agent_id={agent_id!r}: no agent transcript on disk ({transcript!r}); noop")
        return "noop:no-transcript"
    agent_type = (read_meta(transcript) or {}).get("agentType") or payload.get("agent_type") or ""
    if agent_type not in review_agents(cfg):
        log(f"non-review or untyped subagent ({agent_type or '?'}); noop")
        return "noop:not-review"
    ticket = state_mod.active_ticket(cfg)
    st = state_mod.read(cfg, ticket) if ticket else None
    if st is None:
        log(f"{agent_type} stopped with no armed ticket; noop")
        return "noop:no-ticket"

    handoff = _handoff_path(cfg, st)
    already = set(existing_hashes(handoff.read_text(encoding="utf-8"))) if handoff else set()
    obj = verdict_with_retry(transcript, frozenset(already))
    if obj is None and _BLOCKED_RE.match(final_text(transcript)):
        missing_ = final_text(transcript).strip()[:300]
        log(f"{agent_type} answered BLOCKED; counted, not filed")
        _verdict_signal(cfg, ticket, st.get("phase"), agent_type, agent_id, "BLOCKED",
                        {"missing": missing_}, session_id)
        return "blocked"
    if obj is None:
        what = "newest handback carries no parseable verdict" if has_handback(transcript) else "no verdict object"
        reason = f"{what} in {agent_type} output ({os.path.basename(transcript)}) after {RETRY_WINDOW}s; noop"
        log(reason)
        _noop_signal(cfg, ticket, reason, agent_type, agent_id, session_id)
        return "noop:no-verdict"
    result = file_verdict(cfg, ticket, agent_type, obj, via="hook")
    log(f"filed {agent_type} {result['hash']} -> state; handoff: {result['handoff']}")
    if result["state"]:
        extra = {"hash": result["hash"]}
        if agent_type == EVALUATOR:
            extra.update(evaluator_summary(obj))
        _verdict_signal(cfg, ticket, st.get("phase"), agent_type, agent_id, str(obj.get("verdict") or ""),
                        extra, session_id)
    return "filed"


def hook_main(stdin=None) -> int:
    try:
        raw = (stdin or sys.stdin).read()
    except Exception:
        raw = ""
    try:
        import config

        payload = try_load(raw) or {}
        start = Path(payload.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
        cfg = config.load(config.find_root(start))
    except Exception:
        return 0  # no config: nowhere to file, and the hook never blocks the session
    try:
        hook(cfg, raw)
    except Exception as exc:
        _HookLog(cfg)(f"unhandled: {exc}")
    return 0


# ── CLI ──────────────────────────────────────────────────────────────────────────────────


def main(cfg, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="h verdict", description="file and require review verdicts")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("file", help="file a verdict JSON read from stdin")
    p.add_argument("ticket")
    p.add_argument("agent")
    p = sub.add_parser("require", help="exit 1 unless every agent filed a verdict in the phase")
    p.add_argument("ticket")
    p.add_argument("agents", nargs="+")
    p.add_argument("--phase", default=None)
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cmd == "file":
            text = sys.stdin.read()
            obj = try_load(text.strip()) or extract_verdict(text)
            if obj is None:
                raise VerdictError("stdin carries no verdict JSON")
            result = file_verdict(cfg, args.ticket, args.agent, obj)
            print(f"filed {args.agent} {result['hash']} (handoff: {result['handoff']})")
            return 0
        phase, absent = missing(cfg, args.ticket, args.agents, args.phase)
        if absent:
            print(f"h verdict: BLOCKED. No verdict in phase {phase!r} from: {', '.join(absent)}.\n"
                  "The SubagentStop hook did not file it (see .harness/run/subagent-hook.log). "
                  f"File it by hand:  h verdict file {args.ticket} <agent> < verdict.json", file=sys.stderr)
            return 1
        print(f"verdicts present for phase {phase!r}: {', '.join(args.agents)}")
        return 0
    except Exception as exc:
        print(f"h verdict: {exc}", file=sys.stderr)
        return 2
