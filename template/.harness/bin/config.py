"""Load and validate ``.harness/config.toml``, the only project-specific machinery file.

Every other script asks this module for project facts: the ticket id pattern, the
foundation paths, the caps, where state and signals live. No script hard-codes any of them.

``load()`` raises :class:`ConfigError` on anything it cannot trust. ``check()`` returns
warnings for things that are legal but probably a mistake (an unknown section, no
``[runtime]``).
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from scope import glob_to_re, matches_any

CONFIG_REL = ".harness/config.toml"

#: Tier B, built in: the harness's own machinery. A run must never be able to edit what is
#: constraining it. Projects add their gate scripts through ``paths.extra_harness_paths``.
BUILTIN_HARNESS = (
    ".harness/**",
    ".claude/**",
    ".github/workflows/**",
    "work/signals/**",
)

KNOWN_SECTIONS = frozenset(
    {
        "project", "tracker", "areas", "paths", "ac", "gates", "runtime", "preflight",
        "review", "signals", "worktree", "caps", "permissions", "verdicts", "context", "quiet", "mutant", "audit",
        "fleet",
    }
)
LOOPS = frozenset({"tdd", "verify-only"})
#: local and none: the ticket file is the record · github: gh · linear-mcp: printed for the MCP
TRACKER_KINDS = frozenset({"local", "github", "linear-mcp", "none"})
RED_MODES = frozenset({"all", "per-ac"})  # all ACs RED first (default) | the per-AC pilot
DEFAULT_CAPS = {
    "ac_iterations": 3,
    "eval_iterations": 3,
    "amendments": 3,
    "amend_reason_min_chars": 40,
}


#: Where a fleet worker leaves a change the human must apply by hand (``[fleet] drafts``).
DEFAULT_DRAFTS = "work/drafts/"


def drafts_folder(cfg) -> str:
    """``[fleet] drafts``, repo-relative and ending in ``/`` (``load`` refuses anything else)."""
    return (cfg.raw.get("fleet") or {}).get("drafts", DEFAULT_DRAFTS).rstrip("/") + "/"


class ConfigError(ValueError):
    """The config cannot be trusted. Callers that enforce policy must fail closed on it."""


@dataclass(frozen=True)
class Config:
    root: Path
    raw: dict
    name: str
    ticket_pattern: str
    foundation: tuple[str, ...]
    harness: tuple[str, ...]
    always_allow: tuple[str, ...]
    areas: dict = field(default_factory=dict)
    caps: dict = field(default_factory=dict)
    deny: tuple[str, ...] = ()
    allow: tuple[str, ...] = ()
    signals_store: Path = Path()

    # ── derived paths ────────────────────────────────────────────────────────────────
    @property
    def run_dir(self) -> Path:
        return self.root / ".harness" / "run"

    @property
    def state_dir(self) -> Path:
        return self.run_dir / "state"

    @property
    def active_ptr(self) -> Path:
        return self.run_dir / "active"

    @property
    def deny_all(self) -> tuple[str, ...]:
        """Never reachable from inside a ticket run, by ``allowed_paths`` or amendment."""
        return self.foundation + self.harness

    @property
    def default_branch(self) -> str:
        """``[project] default_branch``: what tickets branch from and PRs merge into."""
        return (self.raw.get("project") or {}).get("default_branch", "main")

    # ── ticket ids ───────────────────────────────────────────────────────────────────
    def is_ticket(self, value: str) -> bool:
        return isinstance(value, str) and re.fullmatch(self.ticket_pattern, value) is not None

    def find_ticket(self, text: str) -> str | None:
        match = re.search(rf"(?<![\w-])({self.ticket_pattern})(?![\w-])", text or "")
        return match.group(1) if match else None


def find_root(start: Path | None = None) -> Path:
    """The nearest directory at or above ``start`` that holds ``.harness/config.toml``."""
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / CONFIG_REL).is_file():
            return candidate
    raise ConfigError(f"no {CONFIG_REL} found at or above {here}")


def _str_list(raw: dict, key: str, where: str, default: tuple = ()) -> tuple[str, ...]:
    value = raw.get(key, list(default))
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError(f"{where}.{key} must be a list of non-empty strings")
    return tuple(v.strip() for v in value)


def load(root: Path | None = None) -> Config:
    root = find_root(root) if root is None or not (Path(root) / CONFIG_REL).is_file() else Path(root)
    path = root / CONFIG_REL
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"{path}: {exc}") from exc

    project = raw.get("project")
    if not isinstance(project, dict):
        raise ConfigError("[project] is required")
    name = project.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ConfigError("project.name is required")

    pattern = project.get("ticket_pattern")
    if not isinstance(pattern, str) or not pattern:
        raise ConfigError("project.ticket_pattern is required (a regex such as '[A-Z]+-\\d+')")
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise ConfigError(f"project.ticket_pattern is not a valid regex: {exc}") from exc
    if compiled.fullmatch("") or compiled.fullmatch("-"):
        raise ConfigError("project.ticket_pattern must not match an empty id or '-'")

    paths = raw.get("paths", {})
    if not isinstance(paths, dict):
        raise ConfigError("[paths] must be a table")
    foundation = _str_list(paths, "foundation", "paths")
    always_allow = _str_list(paths, "always_allow", "paths",
                             ("work/handoffs/**", "work/retros/**", "work/tickets/**", "work/drafts/**"))
    harness = BUILTIN_HARNESS + _str_list(paths, "extra_harness_paths", "paths")


    for pattern_ in (*foundation, *harness, *always_allow):
        glob_to_re(pattern_)
    for allowed in always_allow:
        hit = matches_any(allowed, foundation + harness)
        if hit:
            raise ConfigError(
                f"paths.always_allow entry {allowed!r} overlaps the denylist ({hit!r}); "
                "deny wins, so this entry would be dead"
            )

    areas = raw.get("areas", {})
    if not isinstance(areas, dict):
        raise ConfigError("[areas] must be a table of [areas.<name>] tables")
    for area_name, area in areas.items():
        if not isinstance(area, dict):
            raise ConfigError(f"[areas.{area_name}] must be a table")
        _str_list(area, "paths", f"areas.{area_name}")
        loop = area.get("loop", "tdd")
        if loop not in LOOPS:
            raise ConfigError(f"areas.{area_name}.loop must be one of {sorted(LOOPS)}, got {loop!r}")
        if loop == "verify-only" and not area.get("verify"):
            raise ConfigError(f"areas.{area_name} is verify-only, so it needs a 'verify' command list")
        _str_list(area, "test_dirs", f"areas.{area_name}")

    tracker = raw.get("tracker", {})
    if not isinstance(tracker, dict):
        raise ConfigError("[tracker] must be a table")
    if tracker.get("kind", "local") not in TRACKER_KINDS:
        raise ConfigError(f"tracker.kind must be one of {sorted(TRACKER_KINDS)}, got {tracker.get('kind')!r}")
    if not isinstance(tracker.get("dir", "work/tickets"), str) or not tracker.get("dir", "work/tickets").strip():
        raise ConfigError("tracker.dir must be a non-empty path")

    ac = raw.get("ac", {})
    if not isinstance(ac, dict):
        raise ConfigError("[ac] must be a table")
    if ac.get("red", "all") not in RED_MODES:
        raise ConfigError(f"ac.red must be one of {sorted(RED_MODES)}, got {ac.get('red')!r}")
    if "run" in ac and (not isinstance(ac["run"], str) or "{files}" not in ac["run"]):
        raise ConfigError("ac.run must be a command containing {files}")
    no_tests = ac.get("no_tests_exit_codes", [])
    if not isinstance(no_tests, list) or not all(isinstance(c, int) and not isinstance(c, bool) for c in no_tests):
        raise ConfigError("ac.no_tests_exit_codes must be a list of exit codes")
    for pattern_ in _str_list(ac, "no_tests_patterns", "ac"):
        try:
            re.compile(pattern_)
        except re.error as exc:
            raise ConfigError(f"ac.no_tests_patterns entry {pattern_!r} is not a valid regex: {exc}") from exc

    caps = dict(DEFAULT_CAPS)
    user_caps = raw.get("caps", {})
    if not isinstance(user_caps, dict):
        raise ConfigError("[caps] must be a table")
    for key, value in user_caps.items():
        if key not in DEFAULT_CAPS:
            raise ConfigError(f"unknown cap caps.{key}; expected one of {sorted(DEFAULT_CAPS)}")
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise ConfigError(f"caps.{key} must be a positive integer")
        caps[key] = value

    perms = raw.get("permissions", {})
    if not isinstance(perms, dict):
        raise ConfigError("[permissions] must be a table")
    deny = _str_list(perms, "deny", "permissions", ("git push --force", "git reset --hard", "gh pr merge"))
    allow = _str_list(perms, "allow", "permissions")

    signals = raw.get("signals", {})
    store = signals.get("store", "work/signals/signals.jsonl") if isinstance(signals, dict) else None
    if not isinstance(store, str) or not store:
        raise ConfigError("signals.store must be a repo-relative path")
    if not matches_any(store, harness):
        raise ConfigError(
            f"signals.store {store!r} must sit under a Tier B path (e.g. work/signals/), "
            "or write tools could rewrite the store"
        )

    context = raw.get("context", {})
    if not isinstance(context, dict):
        raise ConfigError("[context] must be a table")
    pct = context.get("autocompact_pct", 50)
    if not isinstance(pct, int) or isinstance(pct, bool) or not 0 <= pct <= 100:
        raise ConfigError("context.autocompact_pct must be an integer from 0 (Claude Code's default) to 100")

    quiet = raw.get("quiet", {})
    if not isinstance(quiet, dict):
        raise ConfigError("[quiet] must be a table")
    for pattern_ in _str_list(quiet, "cause_patterns", "quiet"):
        try:
            re.compile(pattern_)
        except re.error as exc:
            raise ConfigError(f"quiet.cause_patterns entry {pattern_!r} is not a valid regex: {exc}") from exc

    mutant = raw.get("mutant", {})
    if not isinstance(mutant, dict):
        raise ConfigError("[mutant] must be a table")
    if "run" in mutant and (not isinstance(mutant["run"], str) or "{test}" not in mutant["run"]):
        raise ConfigError("mutant.run must be a command containing {test}")
    codes = mutant.get("fail_exit_codes", [1])
    if not isinstance(codes, list) or not codes or not all(isinstance(c, int) and not isinstance(c, bool) and c > 0 for c in codes):
        raise ConfigError("mutant.fail_exit_codes must be a list of positive exit codes")
    timeout = mutant.get("timeout", 600)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or timeout <= 0:
        raise ConfigError("mutant.timeout must be a positive number of seconds")

    audit = raw.get("audit", {})
    if not isinstance(audit, dict):
        raise ConfigError("[audit] must be a table")
    warmup = audit.get("warmup", 3)
    if not isinstance(warmup, int) or isinstance(warmup, bool) or warmup < 0:
        raise ConfigError("audit.warmup must be a non-negative integer (0 = blocking from the first ticket)")
    _str_list(audit, "non_production", "audit")

    worktree = raw.get("worktree", {})
    if not isinstance(worktree, dict):
        raise ConfigError("[worktree] must be a table")
    _str_list(worktree, "include", "worktree")
    _str_list(worktree, "prepare", "worktree")
    fleet = raw.get("fleet", {})
    if not isinstance(fleet, dict):
        raise ConfigError("[fleet] must be a table")
    if fleet.get("permission_mode") == "bypassPermissions":
        raise ConfigError("fleet.permission_mode = bypassPermissions is refused: the deny list and the guard "
                          "must apply in every slot")
    if not isinstance(fleet.get("slot_dir", ""), str):
        raise ConfigError("fleet.slot_dir must be a folder path (empty = .harness/run/fleet/slots)")
    drafts = fleet.get("drafts", DEFAULT_DRAFTS)
    if not isinstance(drafts, str) or not drafts or drafts.startswith("/") or ".." in drafts.split("/"):
        raise ConfigError("fleet.drafts must be a repo-relative folder")

    cfg = Config(
        root=root,
        raw=raw,
        name=name.strip(),
        ticket_pattern=pattern,
        foundation=foundation,
        harness=harness,
        always_allow=always_allow,
        areas=areas,
        caps=caps,
        deny=deny,
        allow=allow,
        signals_store=root / store,
    )
    return cfg


def section_errors(cfg: Config) -> list[str]:
    """Errors from each section's own parser, so ``h config`` and preflight catch a bad ``[review]``,
    ``[review.arbiter]``, ``[fleet]``, scan pattern or ``ac.tag`` before the step that reads it.

    The parsers stay with what they configure (``review``, ``fleet``, ``scan``, ``actrace``). ``load`` does not
    run them: the guard loads the config on every write and must stay light.
    """
    import actrace
    import fleet
    import review
    import scan

    errors = []
    for parse in (review.settings, review.arbiter_settings, review.lens_settings, fleet.settings, scan.patterns,
                  actrace.tag_settings):
        try:
            parse(cfg)
        except (fleet.FleetError, ValueError) as exc:  # ValueError: ConfigError and scan's
            errors.append(str(exc))
        except (OSError, KeyError) as exc:  # the review schema the categories come from
            errors.append(f"{parse.__module__}.{parse.__name__}: cannot read what it checks against: {exc}")
    return list(dict.fromkeys(errors))  # the arbiter's parser runs the review's first: one report each


def check(cfg: Config) -> list[str]:
    """Warnings: legal config that is probably a mistake. Errors come from ``load`` and ``section_errors``."""
    warnings = []
    for section in cfg.raw:
        if section not in KNOWN_SECTIONS:
            warnings.append(f"unknown section [{section}] (typo?) — it is ignored")
    if "runtime" not in cfg.raw:
        warnings.append(
            "[runtime] is not configured, so G1 is recorded as 'N/A (not configured)'. "
            "If this project has a runnable app, configure it: G1 is what catches test escapes"
        )
    elif not cfg.raw["runtime"].get("required", True):
        warnings.append("runtime.required = false: G1 failures will not block the PR")
    if not cfg.areas:
        warnings.append("no [areas.*] defined: handoffs go to work/handoffs/_default and G0b has nothing to run")
    gates = cfg.raw.get("gates") or {}
    if gates.get("area") and not gates.get("area_always"):
        for name, area in sorted(cfg.areas.items()):
            if area.get("loop", "tdd") == "tdd" and not area.get("test_dirs"):
                warnings.append(f"G0b will select no test directory for area {name}: it has no test_dirs "
                                "and [gates] area_always is empty, so G0b passes having run nothing")
    if not cfg.foundation:
        warnings.append("paths.foundation is empty: Tier A protects nothing")

    drafts = drafts_folder(cfg)
    if not matches_any(drafts + "x.md", cfg.always_allow):
        warnings.append(f"fleet.drafts {drafts!r} is not under paths.always_allow: a fleet worker cannot write "
                        "its drafts for the human there")
    return warnings
