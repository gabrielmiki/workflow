"""The review's sessions, one call per caller: ``review`` for ``h review``, ``run_lenses`` for the canary.

* **Entry points.** :func:`review` runs the whole review in ``[review] mode``: one reviewer
  (``single``), or the six lenses and the organiser (``lenses``), and returns the composed
  findings; the caller's ``refuse`` sees every session's output before it is used.
  :func:`run_lenses` runs only the six lens sessions and returns their raw results, for the
  canary to score: what the canary measures is what a review runs.
* **Sessions.** :func:`checkout` gives a clean, detached worktree at exactly the PR head;
  :func:`run_session` runs one session (lens, organiser, single reviewer or arbiter) in it, with the
  prompt on stdin and without credentials, and accepts its output only once ``validate`` finds no problem (the review's
  single pass, each lens, the organiser and the arbiter all run through it). :func:`check` is the
  schema check every output passes.
* **Lenses.** :func:`run_lenses` writes the inputs, builds the evidence packets from this
  checkout's guarded ``pr-review`` skill, stamps a read-receipt nonce on each packet and runs the
  six lens sessions; one failed lens blocks. ``_raw_findings`` keeps the findings over the
  confidence bar, ``_organise`` lets one session group duplicates (it may only partition), and
  ``_compose`` builds the posted findings from the lenses' own text.

It publishes nothing and records nothing: ``review`` scans, publishes and records; ``canary``
counts what the lenses caught. Both pass in ``[review]`` (``review.settings``), so this module
does not read the config itself (ADR-0005: ``review`` imports it, never the other way).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import secrets
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from core.records import config
from core.ports import forge as forge_mod
from core.tools import proc
from core.tools import scan

#: The review cannot be trusted or completed. Never converted into "no findings". One type with
#: the forge's own failures: a forge that cannot answer blocks the review (``review.ReviewBlockedError``).
BlockedError = forge_mod.BlockedError

SEVERITIES = ("blocking", "major", "minor")


_SEVERITY_RANK = {s: i for i, s in enumerate(SEVERITIES)}


LENSES = ("security", "requirements", "architecture", "test-coverage", "regression", "performance")


#: Environment never handed to a reviewer: no paid-API fallback, no forge write credential.
_ENV_DENY = re.compile(
    r"(TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|API_KEY|_KEY$|^GH_|^GITHUB_|^OPENAI_|^ANTHROPIC_)", re.I
)


def review_dir(cfg) -> Path:
    return cfg.root / ".harness" / "review"


def schema_file(cfg, name: str) -> dict:
    return json.loads((review_dir(cfg) / name).read_text(encoding="utf-8"))


def categories(cfg, mode: str = "single") -> list[str]:
    """The finding categories the review's schema allows: the lens schema in lenses mode, else the single reviewer's."""
    name = "lens-schema.json" if mode == "lenses" else "review-schema.json"
    return schema_file(cfg, name)["properties"]["findings"]["items"]["properties"]["category"]["enum"]


def parse_lens_rules(raw, where: str) -> dict:
    """Check lens selectors (``[review.lenses]``, or a canary case's ``lenses.toml``)."""
    if not isinstance(raw, dict):
        raise config.ConfigError(f"[{where}] must be a table")
    sources, layers = raw.get("sources") or [], raw.get("layers") or {}
    lenses = {k: v for k, v in raw.items() if k not in ("sources", "layers")}
    unknown = sorted(set(lenses) - set(LENSES))
    if unknown:
        raise config.ConfigError(f"{where}: unknown lens {unknown}; lenses are {list(LENSES)}")
    rules = [(f"{lens}.{kind}.{rid}", rx) for lens, extra in lenses.items()
             for kind in ("paths", "hunks") for rid, rx in ((extra or {}).get(kind) or {}).items()]
    rules += [(f"layers.{name}", rx) for name, rx in layers.items()]
    for i, src in enumerate(sources):
        if src.get("lens") not in (*LENSES, "all") or not src.get("source"):
            raise config.ConfigError(f"{where}.sources[{i}] needs a lens (or 'all'), paths and source")
        rules.append((f"sources[{i}].paths", src.get("paths")))
    for rule_at, rx in rules:
        try:
            re.compile(rx)
        except (re.error, TypeError) as exc:
            raise config.ConfigError(f"{where}.{rule_at}: invalid regex: {exc}") from None
    return {"lenses": lenses, "sources": sources, "layers": layers}


def lens_config(conf: dict) -> dict:
    """The builder's ``--lens-config`` document, from ``[review.lenses]``."""
    return {"lenses": {lens: {k: extra[k] for k in ("notes", "contract_sources", "paths", "hunks") if k in extra}
                       for lens, extra in conf["lenses"].items()},
            "sources": [{"lens": s["lens"], "paths": s["paths"], "source": s["source"]} for s in conf["sources"]],
            "layers": dict(conf["layers"])}


_TYPES = {"null": lambda v: v is None, "string": lambda v: isinstance(v, str),
          "boolean": lambda v: isinstance(v, bool), "object": lambda v: isinstance(v, dict),
          "array": lambda v: isinstance(v, list),
          "integer": lambda v: isinstance(v, int) and not isinstance(v, bool)}


def check(value, spec: dict, where: str, problems: list[str]) -> None:
    """The subset of JSON Schema that the review schemas use. Stdlib only, by design."""
    if "type" in spec:
        kinds = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
        if not any(_TYPES[k](value) for k in kinds):
            problems.append(f"{where}: expected {spec['type']}")
            return
    if "enum" in spec and value not in spec["enum"]:
        problems.append(f"{where}: {value!r} not in {spec['enum']}")
    if isinstance(value, str):
        if "pattern" in spec and not re.search(spec["pattern"], value):
            problems.append(f"{where}: does not match {spec['pattern']}")
        if len(value) < spec.get("minLength", 0):
            problems.append(f"{where}: too short")
        if "maxLength" in spec and len(value) > spec["maxLength"]:
            problems.append(f"{where}: too long")
    if _TYPES["integer"](value) and value < spec.get("minimum", value):
        problems.append(f"{where}: below minimum")
    if _TYPES["integer"](value) and value > spec.get("maximum", value):
        problems.append(f"{where}: above maximum")
    if isinstance(value, list):
        if "maxItems" in spec and len(value) > spec["maxItems"]:
            problems.append(f"{where}: too many items")
        if len(value) < spec.get("minItems", 0):
            problems.append(f"{where}: too few items")
        for idx, item in enumerate(value):
            check(item, spec.get("items", {}), f"{where}[{idx}]", problems)
    if isinstance(value, dict):
        props = spec.get("properties", {})
        problems += [f"{where}.{k}: missing" for k in spec.get("required", []) if k not in value]
        if spec.get("additionalProperties") is False:
            problems += [f"{where}.{k}: not allowed" for k in value if k not in props]
        for key, sub in props.items():
            if key in value:
                check(value[key], sub, f"{where}.{key}", problems)


@contextlib.contextmanager
def checkout(cfg, sha: str):
    """``with checkout(cfg, sha) as worktree:`` a clean, detached worktree at exactly ``sha``,
    outside the repository, removed afterwards. The review and the canary run in one."""
    worktree = _checkout(cfg, sha)
    try:
        yield worktree
    finally:
        _cleanup(cfg, worktree)


def _checkout(cfg, sha: str) -> Path:
    """A clean, detached worktree at exactly ``sha``, outside the repository."""
    worktree = Path(tempfile.mkdtemp(prefix="harness-review-")) / "head"
    proc.git(cfg.root, "fetch", "--quiet", "origin", sha)  # best effort: the sha may be local already
    rc, out = proc.git(cfg.root, "worktree", "add", "--detach", str(worktree), sha)
    if rc != 0:
        shutil.rmtree(worktree.parent, ignore_errors=True)
        raise BlockedError(f"cannot check out {sha[:12]}: {out.strip()[:300]}")
    return worktree


def _cleanup(cfg, worktree: Path) -> None:
    proc.git(cfg.root, "worktree", "remove", "--force", str(worktree))
    shutil.rmtree(worktree.parent, ignore_errors=True)


def _reviewer_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if not _ENV_DENY.search(k)}


def run_session(cfg, cwd: Path, prompt: str, head_sha: str, *, conf: dict, validate,
                schema_name: str = "review-schema.json", extra: dict | None = None,
                command: str | None = None, out_dir: Path | None = None, tag: str = "review") -> dict:
    """One session (a lens, the organiser, the single reviewer or the arbiter): ``command``
    (default ``conf["command"]``) with the prompt on stdin, in ``cwd``, without credentials. Up to
    ``attempts`` tries; every failure is named. ``conf`` is ``[review]`` (``review.settings``);
    ``validate(data, head_sha)`` lists the problems of one output."""
    template = command if command is not None else conf.get("command")
    if not template:
        raise BlockedError(f"{tag}: the session command is not configured: the review cannot run")
    out_dir = out_dir or cwd.parent
    errors: list[str] = []
    for attempt in range(1, int(conf["attempts"]) + 1):
        out = out_dir / f"{tag}-out-{attempt}.json"
        filled = proc.fill(template, model=conf["model"], schema=proc.quote([review_dir(cfg) / schema_name]),
                           output=proc.quote([out]), worktree=proc.quote([cwd]), **(extra or {}))
        res = proc.run(["/bin/sh", "-c", filled], input=prompt, timeout=conf["timeout"], cwd=cwd,
                       clean_env=_reviewer_env())
        if res.timed_out:
            errors.append(f"attempt {attempt}: timed out after {conf['timeout']}s")
            continue
        if res.rc != 0:
            errors.append(f"attempt {attempt}: session exited {res.rc}{_stderr_tail(cfg, res.stderr)}")
            continue
        raw = out.read_text(encoding="utf-8") if "{output}" in template and out.is_file() else (
            res.stdout if "{output}" not in template else None)
        if raw is None:
            errors.append(f"attempt {attempt}: session wrote no output")
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            errors.append(f"attempt {attempt}: output is not JSON")
            continue
        problems = validate(data, head_sha)
        if problems:
            errors.append(f"attempt {attempt}: invalid output ({'; '.join(problems[:3])})")
            continue
        return data
    raise BlockedError(f"{tag}: session unavailable or untrustworthy: " + " | ".join(errors))


def _stderr_tail(cfg, stderr: str | None) -> str:
    """The end of a failed session's stderr, so a block names its cause; withheld if it leaks."""
    tail = " ".join((stderr or "").split())[-400:]
    if not tail:
        return ""
    hits = scan.find(cfg, tail)
    return f" (stderr withheld: {', '.join(hits)})" if hits else f" (stderr: {tail})"


NO_FOCUS_TEXT = "No project invariants are declared.\n"


def _write_inputs(cfg, worktree: Path, diff: str, ac_text: str) -> None:
    inputs = worktree / ".review"
    inputs.mkdir(exist_ok=True)
    (inputs / "diff.patch").write_text(diff, encoding="utf-8")
    (inputs / "ac.md").write_text(ac_text, encoding="utf-8")
    focus = cfg.root / ".harness" / "checklists" / "review-focus.md"
    (inputs / "focus.md").write_text(focus.read_text(encoding="utf-8") if focus.is_file() else NO_FOCUS_TEXT,
                                     encoding="utf-8")


def skill_dir(cfg) -> Path:
    return cfg.root / ".claude" / "skills" / "pr-review"


def _build_packets(cfg, conf: dict, lens_conf: dict, workdir: Path, diff: str, base: str, head: str) -> Path:
    """Run the builder from this checkout's guarded skill copy, never the PR head's, on the diff."""
    evidence = workdir / "evidence"
    raw, lens_file = workdir / "pr.diff", workdir / "lens-config.json"
    raw.write_text(diff, encoding="utf-8")
    raw.chmod(0o600)
    lens_file.write_text(json.dumps(lens_config(lens_conf), sort_keys=True), encoding="utf-8")
    argv = [conf["node"], str(skill_dir(cfg) / "scripts" / "build-evidence-packets.mjs"),
            "--diff", str(raw), "--output", str(evidence), "--branch", "pr-head", "--base", base,
            "--head", head, "--pr-body-sha256", "0" * 64, "--base-label", proc.default_base(cfg),
            "--lens-config", str(lens_file)]
    focus = ".harness/checklists/review-focus.md"
    if proc.git(cfg.root, "cat-file", "-e", f"{base}:{focus}")[0] == 0:
        argv += ["--contract-source", f"all={focus}"]
    try:
        res = proc.run(argv, cwd=cfg.root, timeout=conf["builder_timeout"], clean_env=_reviewer_env())
    finally:
        raw.unlink(missing_ok=True)
    if res.missing:
        raise BlockedError(f"evidence builder needs node ({conf['node']!r} not found)")
    if res.timed_out:
        raise BlockedError("evidence builder timed out")
    if res.rc != 0:
        raise BlockedError(f"evidence builder failed: {(res.stderr or res.stdout or '').strip()[-300:]}")
    return evidence


def _stamp_nonces(evidence: Path) -> dict[str, str]:
    """Append a fresh random nonce as the last line of every lens packet: the read receipt.

    A lens that does not echo it never read its packet to the end, so its output, even an
    empty ``findings`` list, is not trusted. A missing packet blocks the review.
    """
    nonces: dict[str, str] = {}
    for lens in LENSES:
        packet = evidence / "packets" / f"{lens}.md"
        if not packet.is_file():
            raise BlockedError(f"evidence builder wrote no packet for lens {lens}")
        nonce = secrets.token_hex(16)
        body = packet.read_text(encoding="utf-8").rstrip("\n")
        packet.write_text(f"{body}\n\npacket-nonce: {nonce}\n", encoding="utf-8")
        nonces[lens] = nonce
    return nonces


def _lens_validator(cfg, lens: str, packet_nonce: str | None):
    """The checks one lens's output must pass before any of it is used."""

    def validate(data, head_sha: str) -> list[str]:
        problems: list[str] = []
        check(data, schema_file(cfg, "lens-schema.json"), "$", problems)
        if problems:
            return problems
        if packet_nonce is not None and data["packet_nonce"] != packet_nonce:
            problems.append(f"packet_nonce does not match the end of packets/{lens}.md: lens {lens} "
                            "did not read its packet")
        if data["lens"] != lens:
            problems.append(f"answered as lens {data['lens']!r}, asked for {lens!r}")
        if data["reviewed_sha"] != head_sha:
            problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not the PR head {head_sha[:12]}")
        if not data["complete"]:
            problems.append(f"lens {lens} reports an incomplete review: {data['incomplete_reason'] or 'no reason given'}")
        return problems

    return validate


def _run_lens(cfg, conf: dict, lens: str, worktree: Path, evidence: Path, nonce: str, *,
              pr: int, base: str, head: str) -> dict:
    text = (review_dir(cfg) / "lens-prompt.md").read_text(encoding="utf-8")
    prompt = proc.fill(text, lens=lens, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head,
                       evidence_root=str(evidence), skill_dir=str(skill_dir(cfg)),
                       min_confidence=str(conf["min_confidence"]))
    return run_session(cfg, worktree, prompt, head, conf=conf, schema_name="lens-schema.json",
                       validate=_lens_validator(cfg, lens, nonce), extra={"evidence": proc.quote([evidence])},
                       out_dir=evidence.parent, tag=f"lens {lens}")


def run_lenses(cfg, conf: dict, lens_conf: dict, worktree: Path, diff: str, *, base: str, head: str, pr: int,
               ac_text: str) -> dict[str, dict]:
    """The one way the lenses run: inputs in a checkout of ``head``, packets, six sessions.

    The review calls it, and so does the canary, so what the canary measures is what a review
    does. It publishes nothing and records nothing. Any failed lens blocks. ``conf`` is
    ``[review]`` and ``lens_conf`` the lens selectors (``review.settings``, ``review.lens_settings``,
    or a canary case's own).
    """
    _write_inputs(cfg, worktree, diff, ac_text)
    evidence = _build_packets(cfg, conf, lens_conf, worktree.parent, diff, base, head)
    nonces = _stamp_nonces(evidence)
    results: dict[str, dict] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=conf["lens_workers"]) as pool:
        futures = {pool.submit(_run_lens, cfg, conf, lens, worktree, evidence, nonces[lens],
                               pr=pr, base=base, head=head): lens
                   for lens in LENSES}
        for future in as_completed(futures):
            try:
                results[futures[future]] = future.result()
            except BlockedError as exc:
                errors.append(str(exc))
    if errors:
        raise BlockedError(" | ".join(sorted(errors)))
    return results


def _raw_findings(results: dict[str, dict], min_confidence: int) -> tuple[list[dict], list[dict]]:
    """Every lens finding with a ``raw_id``, the ones under the bar dropped; per-lens counts."""
    raw: list[dict] = []
    meta: list[dict] = []
    for lens in LENSES:
        kept = [f for f in results[lens]["findings"] if f["confidence"] >= min_confidence]
        meta.append({"lens": lens, "findings": len(kept),
                     "dropped_low_confidence": len(results[lens]["findings"]) - len(kept)})
        raw += [{"raw_id": f"{lens}:{n:02d}", "lens": lens, **f} for n, f in enumerate(kept, 1)]
    return raw, meta


def _organiser_validator(cfg, raw_ids: list[str]):
    """The organiser may only partition the raw findings: each id in exactly one group."""

    def validate(data, head_sha: str) -> list[str]:
        problems: list[str] = []
        check(data, schema_file(cfg, "organiser-schema.json"), "$", problems)
        if problems:
            return problems
        if data["reviewed_sha"] != head_sha:
            problems.append(f"reviewed_sha {data['reviewed_sha'][:12]} is not {head_sha[:12]}")
        seen = [rid for g in data["groups"] for rid in g["sources"]]
        unknown = sorted(set(seen) - set(raw_ids))
        twice = sorted({rid for rid in seen if seen.count(rid) > 1})
        missing = sorted(set(raw_ids) - set(seen))
        if unknown:
            problems.append(f"organiser invented findings: {', '.join(unknown)}")
        if twice:
            problems.append(f"organiser placed findings in two groups: {', '.join(twice)}")
        if missing:
            problems.append(f"organiser dropped findings: {', '.join(missing)}")
        return problems

    return validate


def _organise(cfg, conf: dict, raw: list[dict], *, pr: int, head: str) -> dict:
    """Group duplicates and name topics, from the findings alone, in an empty directory."""
    if not raw:
        return {"summary": "None of the six lenses reported a finding.", "groups": []}
    keys = ("raw_id", "lens", "severity", "category", "file", "line", "title", "evidence")
    listing = json.dumps([{k: f[k] for k in keys} for f in raw], indent=1, ensure_ascii=False)
    text = (review_dir(cfg) / "organiser-prompt.md").read_text(encoding="utf-8")
    # The findings go in last, so text inside them cannot fill a placeholder of the prompt.
    prompt = proc.fill(text, pr_number=str(pr), head_sha=head).replace("{raw_findings}", listing)
    with tempfile.TemporaryDirectory(prefix="harness-organiser-") as tmp:
        empty = Path(tmp) / "empty"
        empty.mkdir()
        return run_session(cfg, empty, prompt, head, conf=conf, schema_name="organiser-schema.json",
                           validate=_organiser_validator(cfg, [f["raw_id"] for f in raw]),
                           command=conf["organiser_command"] or conf.get("command"),
                           out_dir=Path(tmp), tag="organiser")


def _compose(raw: list[dict], groups: list[dict], escalate: set[str]) -> list[dict]:
    """The posted findings, built from the lenses' own text: one ``F-NN`` per organiser group."""
    by_id = {f["raw_id"]: f for f in raw}
    order = {f["raw_id"]: i for i, f in enumerate(raw)}

    def rank(f: dict) -> tuple[int, int, int]:
        return _SEVERITY_RANK[f["severity"]], LENSES.index(f["lens"]), order[f["raw_id"]]

    built = []
    for group in groups:
        sources = sorted((by_id[rid] for rid in group["sources"]), key=rank)
        lead = sources[0]
        built.append((rank(lead), {
            **{k: lead[k] for k in ("severity", "category", "rule_id", "file", "line", "title", "evidence",
                                    "confidence", "lens")},
            "lenses": sorted({f["lens"] for f in sources}, key=LENSES.index),
            "topic": group["topic"],
            "sources": [f["raw_id"] for f in sources],
            "must_escalate": any(f["category"] in escalate for f in sources),
        }))
    built.sort(key=lambda pair: pair[0])
    return [{"id": f"F-{n:02d}", **finding} for n, (_, finding) in enumerate(built, 1)]


# ── the review: one call ───────────────────────────────────────────────────────────


def _render_prompt(cfg, *, pr: int, base: str, head: str) -> str:
    text = (review_dir(cfg) / "reviewer-prompt.md").read_text(encoding="utf-8")
    return proc.fill(text, project=cfg.name, pr_number=str(pr), base_sha=base, head_sha=head)


def _validate_single(cfg, data, head_sha: str) -> list[str]:
    """Every reason the single reviewer's output cannot be trusted; empty when it can."""
    problems: list[str] = []
    check(data, schema_file(cfg, "review-schema.json"), "$", problems)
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


def _single(cfg, conf: dict, worktree: Path, diff: str, *, base: str, head: str, pr: int, ac_text: str,
            refuse) -> dict:
    _write_inputs(cfg, worktree, diff, ac_text)
    data = run_session(cfg, worktree, _render_prompt(cfg, pr=pr, base=base, head=head), head, conf=conf,
                       validate=lambda out, sha: _validate_single(cfg, out, sha))
    refuse("reviewer output", data)
    escalate = set(conf["always_escalate"])
    return {"summary": data["summary"],
            "findings": [{**f, "must_escalate": f["category"] in escalate} for f in data["findings"]]}


def _six(cfg, conf: dict, lens_conf: dict, worktree: Path, diff: str, *, base: str, head: str, pr: int,
         ac_text: str, refuse) -> dict:
    results = run_lenses(cfg, conf, lens_conf, worktree, diff, base=base, head=head, pr=pr, ac_text=ac_text)
    raw, meta = _raw_findings(results, conf["min_confidence"])
    refuse("lens output", raw)
    organised = _organise(cfg, conf, raw, pr=pr, head=head)
    refuse("organiser output", organised)
    return {"summary": organised["summary"], "lenses": meta, "min_confidence": conf["min_confidence"],
            "findings": _compose(raw, organised["groups"], set(conf["always_escalate"]))}


def review(cfg, conf: dict, lens_conf: dict | None, worktree: Path, diff: str, *, base: str, head: str,
           pr: int, ac_text: str, refuse) -> dict:
    """The whole review of ``diff`` in a checkout of ``head``, in ``conf["mode"]``.

    ``single``: one reviewer. ``lenses``: the six lenses (:func:`run_lenses`), the findings over
    the confidence bar, the organiser's groups, and the posted findings composed from the lenses'
    own text. Returns ``{"summary", "findings"}``, plus ``"lenses"`` and ``"min_confidence"`` in
    lens mode. ``refuse(what, data)`` is called on every session's output before it is used, and
    raises to stop the review (``review.refuse_leaks``). ``lens_conf`` is needed in lens mode only.
    """
    if conf["mode"] == "lenses":
        return _six(cfg, conf, lens_conf, worktree, diff, base=base, head=head, pr=pr, ac_text=ac_text,
                    refuse=refuse)
    return _single(cfg, conf, worktree, diff, base=base, head=head, pr=pr, ac_text=ac_text, refuse=refuse)
