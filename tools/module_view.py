#!/usr/bin/env python3
"""Build the module view of the harness from its own imports, and check its layers (ADR-0005, ADR-0006).

    python3 tools/module_view.py            # rewrite docs/architecture.md and architecture-implementation.md
    python3 tools/module_view.py --check    # exit 1 if the layer rule is broken or a file is stale

It also writes the implementation view (``implementation``): the repository's top level
(``REPO_TREE``, checked against the tracked entries), the tree of ``bin/``, and the groups each
harness test imports.

The edges come from the code (``ast``), never from memory. A module's layer and group are the
folders it sits in (``bin/core/records/state.py``: Core, Records; ADR-0006); ``LAYERS`` and
``GROUPS`` name those folders, in order. ``ROOT`` places the modules at the root of ``bin/``: only ``h``,
the Entry layer. The rest is kept by hand: ``DESCRIPTIONS``, and
``EXCEPTIONS``, the imports that break the rule today. The rule: a module imports from the layer
directly below its own, or from its own layer without closing a cycle; a module of the Rules group
imports only other rules and ``PURE_ALLOWED``; inside its layer, a module of a group named in
``GROUP_IMPORTS`` imports only the groups listed there; every import is absolute.

The check fails on an import that breaks the rule and is not an exception, on an exception that
no longer breaks it (so the list only shrinks), on a module outside a known layer and group folder
and not in ``ROOT``, on a ``ROOT`` entry that does not exist or already sits in a folder, on a
package ``__init__.py`` that is not empty or missing, and on two modules with one name.
"""

from __future__ import annotations

import argparse
import ast
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "template" / ".harness" / "bin"
OUT = REPO / "docs" / "architecture.md"
IMPL_OUT = REPO / "docs" / "architecture-implementation.md"
TESTS = REPO / "template" / ".harness" / "tests"

# The implementation view's top of the repository: each tracked top-level entry and what it holds.
# The check fails when a tracked entry is missing here, or an entry here is not tracked.
REPO_TREE: list[tuple[str, str]] = [
    ("install.py", "The installer: copies `template/` into a git repository, `--upgrade` updates one "
                   "(the install view in [architecture-allocation.md](architecture-allocation.md))."),
    ("template/", "What is installed: `.harness/` (the machinery: `bin/`, its `tests/`, `review/`, "
                  "`checklists/`, `config.toml`), `.claude/` (hooks, settings, agents, commands, skills), "
                  "`AGENTS.md`, `CLAUDE.md`, `docs/adr/` and `work/`."),
    ("tools/", "This repository's own tools: `module_view.py` checks the layers and generates "
               "the module view and this file; `run_capture.py` turns a session transcript into a run record, "
               "`run_feedback.py` saves a piece of feedback into one, `run_drafts.py` turns its test ideas into "
               "draft eval cases, `run_backfill.py` imports older runs' feedback into run records, and "
               "`slow_tests.py` lists the slowest tests of a suite."),
    ("tests/", "This repository's tests: the installer, `module_view` and the benchmark. The "
               "harness's own tests are installed, in `template/.harness/tests/`."),
    ("bench/", "The benchmark of harness versions (ADR-0007, #91), outside the installed template: "
               "`ab.py` is the one command, from two refs and a level to a report; `compare.py` turns two sets of trial records into a report; `smoke.py` checks every "
               "task of the suite `tasks/` with Harbor (no model); `harness_trial.py` holds the steps "
               "of a trial that runs the real harness, `simulated_human.py` the human who answers its "
               "questions, `usage.py` counts and prices its tokens, `budget.py` says whether the run can afford "
               "another trial, `floor.py` measures and keeps how far a version differs from itself, "
               "`known_bad.py` says whether the benchmark is validated: whether it told a base from the base with a "
               "patch of `variants/`, which is applied only to a trial's exported copy of the harness, "
               "`publish.py` is the one way out of a run's data: the PR comment, and the commit of the data through its own PR, "
               "after `scan.py` looked for what must not be published, "
               "`record.py` builds a trial's record, `scrub.py` holds the credential "
               "definitions and the results scrubber, and `fake_reviewer.py` the review a trial's harness gets; `harbor_agents/` holds the agents Harbor loads, the only code that "
               "imports `harbor`."),
    ("ci/", "The CI workflow `install.py` adds to a GitHub project."),
    ("examples/", "Filled configs for real stacks, optional extras, the friction log template; not installed."),
    ("docs/", "The architecture views (module, runtime, implementation, allocation), the ADRs, the "
              "evaluation rules, the version notes and the data of the benchmark's runs (`benchmarks/`)."),
    ("README.md", "What the harness is, how to install it, the repository layout."),
    ("GLOSSARY.md", "The harness's terms."),
    ("LICENSE", "The MIT license of this repository."),
    (".gitignore", "This repository's ignore rules."),
    (".github/", "The pull request template with the harness-change checklist, and the harness's "
                 "CI workflow for this repository's running copy."),
    (".gitattributes", "Union merge for the running copy's signal store and ticket comments."),
    (".harness/", "The running copy of the harness, installed from a tag (Pilot 0, #93); "
                  "tickets change `template/`, never this."),
    (".claude/", "The running copy's Claude Code bindings: hooks, settings, agents, commands, skills."),
    ("work/", "This repository's tickets, handoffs, retros, signals and friction log."),
    ("AGENTS.md", "The instructions every agent reads in this repository (the running copy's, filled in)."),
    ("CLAUDE.md", "Points Claude Code to `AGENTS.md`."),
]

# Lowest layer first: (key, title, its package under bin/, or None for a layer at bin/'s root).
LAYERS: list[tuple[str, str, str | None]] = [
    ("L0", "Core", "core"),
    ("L1", "Commands", "commands"),
    ("L2", "Entry", None),
]

# The groups inside a layer: (layer key, title, its package inside the layer's), drawn in this order.
# In a layer that has groups, every module is in exactly one.
GROUPS: list[tuple[str, str, str]] = [
    ("L0", "Records", "records"),
    ("L0", "Rules", "rules"),
    ("L0", "Ports", "ports"),
    ("L0", "Tools", "tools"),
    ("L1", "Dispatch", "dispatch"),
    ("L1", "Many tickets", "many"),
    ("L1", "Run a ticket", "run"),
    ("L1", "Review and close", "review"),
    ("L1", "Gates", "gates"),
    ("L1", "Hooks", "hooks"),
]

# The modules at the root of bin/: (layer key, group title or None, modules). Only `h`, the Entry
# layer, sits there (ADR-0006); every other module lives in its group's folder, and the check fails
# when a listed module sits in a folder.
ROOT: list[tuple[str, str | None, list[str]]] = [
    ("L2", None, ["h"]),
]

# A layer or group with its modules, as `places` derives it: (key, title, modules).
Placed = list[tuple[str, str, list[str]]]

# The group whose modules must stay pure, and what they may import besides each other.
PURE_GROUP = "Rules"
PURE_ALLOWED = {"clock", "globs"}

# The groups whose imports inside their layer are ruled (ADR-0005): group -> the groups it may
# import. Rules is ruled by its purity check instead (PURE_GROUP).
GROUP_IMPORTS: dict[str, set[str]] = {
    "Dispatch": {"Dispatch", "Many tickets", "Run a ticket", "Review and close", "Gates", "Hooks"},
    "Many tickets": {"Many tickets", "Run a ticket", "Review and close", "Gates"},
    "Run a ticket": {"Run a ticket", "Review and close"},
    "Review and close": {"Review and close", "Gates"},
    "Gates": {"Gates"},
    "Hooks": {"Hooks"},
    "Records": {"Records", "Rules", "Tools"},
    "Ports": {"Tools"},
    "Tools": {"Tools"},
}

# Modules so widely used inside their layer that each layer diagram shows them as a note naming
# their importers, instead of one arrow per import. Only imports that keep the rules are folded.
HUBS = {"clock", "globs"}

# What each layer and group holds, and when a module belongs there (ADR-0005).
DESCRIPTIONS: dict[str, tuple[str, str]] = {
    "Entry": ("`h`: sets up the module path and hands the verb to Commands. The hooks enter by "
              "their own shims in `.claude/hooks/`, each importing its module directly.",
              "It is the one command line people, skills and the permission rule call."),
    "Commands": ("One module per `h` verb or hook, each doing one job, in groups that each import "
                 "only the groups below them.",
                 "A person, a skill or a hook asks for it by name."),
    "Dispatch": ("`verbs`: the table from each `h` verb to the command that runs it, and config "
                 "loading.",
                 "It routes a verb to the command that runs it. Checked: it may import any Commands "
                 "group."),
    "Run a ticket": ("Setting a ticket up and keeping its records: the ticket file and its tracker "
                     "mirror, preflight, the state and signal command lines, the retro summary, the "
                     "generated settings.",
                     "It starts, records or inspects one ticket's run, outside the gates and the "
                     "review. Checked: it imports only Run a ticket and Review and close."),
    "Gates": ("The checks a change passes before it is committed (G0, G0-scope, G0b, G2), the "
              "mutant check, and the one commit path that runs them.",
              "It runs or records a gate. Checked: it imports only other gates."),
    "Review and close": ("The cross-family review, its sessions (`lenses`) and its canary, reviewer "
                         "verdicts, the audit of a run's claims, status changes, and asking the human.",
                         "It judges a finished change or moves a ticket's status. Checked: it "
                         "imports only Review and close and Gates."),
    "Many tickets": ("Runs that drive several tickets or sessions; the only modules that know "
                     "workers, slots and the lead session; and `configcmd`, which checks every "
                     "config section, the fleet's among them.",
                     "It coordinates more than one ticket or session, or checks the config of "
                     "every group (`configcmd`). Checked: it imports any group but Dispatch and "
                     "Hooks."),
    "Hooks": ("What Claude Code's hooks run: the write guard, and the compaction and context hooks. "
              "Each hook's shim in `.claude/hooks/` imports its module directly, not through `h`; "
              "`verdict` (SubagentStop) is a hook too but sits in Review and close.",
              "A hook calls it, and it must stay cheap to import. Checked: it imports only other "
              "hooks."),
    "Core": ("What the commands work with, in four groups: each imports only the groups below "
             "it, and nothing in Core imports a port.",
             "Commands use it, and it knows no verb."),
    "Rules": ("Pure decisions: what a scope allows, which head must be merged, whether a proof "
              "held, what a pause answer means.",
              "It can be tested without a disk. Checked: it imports only other rules, `clock` and "
              "`globs`."),
    "Records": ("The harness's files: ticket state, the signal log, the handoff, the run markers "
                "and logs, the config. Each has one writer.",
                "It reads or writes one harness file and decides nothing beyond that file's format. "
                "Checked: it imports only Records, Rules and Tools."),
    "Ports": ("The three places a project can swap: where PRs live (`forge`), where tickets are "
              "mirrored (`tracker`), the agent sessions (`sessions`).",
              "Projects differ in the outside program behind it. Checked: it imports only Tools."),
    "Tools": ("Time, path globs, shell and git, the secret scan, the AC runner.",
              "Every group may use it. Checked: it imports only other tools, and only `proc` "
              "starts an outside program."),
}

# The imports that break the rule today: (importer, imported, the ADR-0005 move that removes it,
# or None when no move does yet). Empty since move 4: the code keeps the rule. A new entry needs a
# reason and a move that removes it.
EXCEPTIONS: list[tuple[str, str, int | None]] = []

# Who may start an outside program (ADR-0005): `proc` alone. A port names the program and its
# arguments, `proc` runs it.
OUTSIDE_ALLOWED = {"proc"}
# Modules that still start one themselves: (module, the #50 PR that moves them). It only shrinks:
# the check fails when a listed module no longer starts one.
OUTSIDE_EXCEPTIONS: list[tuple[str, int]] = []
# Who may import a module by name at run time, an import neither check can see, except `verbs`'
# `COMMANDS` table, which `scan` reads.
DYNAMIC_ALLOWED = {"verbs"}
# The dispatch table read as imports: (module, the module-level dict whose values name modules).
DISPATCH_TABLE = ("verbs", "COMMANDS")

# What starts an outside program: these modules, and these names in `os`.
SPAWN_MODULES = {"subprocess", "pty", "multiprocessing"}
SPAWN_OS = re.compile(r"^(system|popen|exec\w*|spawn\w*|posix_spawn\w*|fork\w*|kill\w*)$")


@dataclass
class Module:
    name: str
    summary: str
    top: set[str] = field(default_factory=set)   # imported at module level
    lazy: set[str] = field(default_factory=set)  # imported inside a function only
    spawns: set[str] = field(default_factory=set)   # what starts an outside program (SPAWN_*)
    dynamic: set[str] = field(default_factory=set)  # importlib or __import__
    folder: tuple[str, ...] = ()                    # its folders under bin/; () at the root
    relative: bool = False                          # it has a relative import


def files(root: Path) -> list[Path]:
    """The module files under ``root``: ``h`` and every ``.py`` but a package's ``__init__.py``."""
    found = [f for f in root.rglob("*.py") if f.name != "__init__.py" and "__pycache__" not in f.parts]
    return sorted(found + [f for f in [root / "h"] if f.exists()])


def dotted(root: Path, f: Path) -> str:
    """The name ``f`` is imported by: ``core.records.state`` for ``core/records/state.py``."""
    return ".".join(f.relative_to(root).with_suffix("").parts)


def modules(root: Path | None = None) -> dict[str, Module]:
    """Every module under ``root`` (``bin/``), by its own name: the last part of its dotted name."""
    root = BIN if root is None else root
    fs = files(root)
    names = {dotted(root, f): f.stem for f in fs}
    found: dict[str, Module] = {}
    for f in fs:
        mod = scan(f.stem, f.read_text(), names, str(f))
        mod.folder = f.relative_to(root).parent.parts
        found[mod.name] = mod
    return found


def layout_errors(root: Path | None = None) -> list[str]:
    """What the tree breaks of ADR-0006: two modules with one name, a package without its
    ``__init__.py``, or an ``__init__.py`` that is not empty."""
    root = BIN if root is None else root
    errs, seen = [], {}
    for f in files(root):
        rel = f.relative_to(root).as_posix()
        if f.stem in seen:
            errs.append(f"two modules are named {f.stem}: {seen[f.stem]} and {rel}")
        seen.setdefault(f.stem, rel)
    packages: set[Path] = set()
    for f in files(root):
        rel = f.parent.relative_to(root)
        while rel != Path("."):
            packages.add(rel)
            rel = rel.parent
    for d in sorted(packages):
        init = root / d / "__init__.py"
        rel = (d / "__init__.py").as_posix()
        if not init.exists():
            errs.append(f"{rel} is missing: each package has one, empty")
        elif init.read_text().strip():
            errs.append(f"{rel} is not empty: a package holds no code (ADR-0006)")
    return errs


def scan(name: str, source: str, names: set[str] | dict[str, str], filename: str = "<source>") -> Module:
    """One module: its summary, its imports of the harness's own modules, and what in it starts an
    outside program or imports by name at run time. ``names`` maps each dotted name a module is
    imported by to that module's own name (a set: each name is both)."""
    names = dict(names) if isinstance(names, dict) else {n: n for n in names}
    tree = ast.parse(source, filename)
    doc = (ast.get_docstring(tree) or "").strip()
    mod = Module(name, " ".join(doc.split("\n\n")[0].split()))
    nested = {id(n) for fn in ast.walk(tree)
              if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
              for n in ast.walk(fn)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os" \
                and SPAWN_OS.match(node.attr):
            mod.spawns.add(f"os.{node.attr}")
        elif isinstance(node, ast.Name) and node.id == "__import__":
            mod.dynamic.add("__import__")
        if isinstance(node, ast.ImportFrom) and node.level > 0:
            mod.relative = True
            continue
        if isinstance(node, ast.Import):
            targets = [names.get(a.name, a.name.split(".")[0]) for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            own = [names[f"{node.module}.{a.name}"] for a in node.names if f"{node.module}.{a.name}" in names]
            targets = own or [names.get(node.module, node.module.split(".")[0])]
            if node.module == "os":
                mod.spawns |= {f"os.{a.name}" for a in node.names if SPAWN_OS.match(a.name)}
            if node.module == "concurrent.futures":
                mod.spawns |= {a.name for a in node.names if a.name == "ProcessPoolExecutor"}
        else:
            continue
        for t in targets:
            if t in names.values() and t != mod.name:
                (mod.lazy if id(node) in nested else mod.top).add(t)
            elif t in SPAWN_MODULES:
                mod.spawns.add(t)
            elif t == "importlib":
                mod.dynamic.add(t)
    if name == DISPATCH_TABLE[0]:
        for node in tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Dict) \
                    and any(isinstance(t, ast.Name) and t.id == DISPATCH_TABLE[1] for t in node.targets):
                mod.lazy |= {names[v.value] for v in node.value.values
                             if isinstance(v, ast.Constant) and v.value in names and names[v.value] != name}
    mod.lazy -= mod.top
    return mod


def places(mods: dict[str, Module]) -> tuple[Placed, Placed, list[str]]:
    """Each layer and group with its modules, read from the folders and ``ROOT``; and what in the
    tree has no place."""
    layer_dir = {d: k for k, _, d in LAYERS if d}
    group_dir = {(k, d): t for k, t, d in GROUPS}
    root = {m: (k, g) for k, g, ms in ROOT for m in ms}
    where: dict[str, tuple[str, str | None]] = {}
    errs = []
    for m, (k, g) in root.items():
        if m not in mods:
            errs.append(f"ROOT lists {m}, which does not exist")
        elif mods[m].folder:
            errs.append(f"ROOT lists {m}, which sits in {'/'.join(mods[m].folder)}/: delete it")
        else:
            where[m] = (k, g)
    for m in sorted(mods):
        folder = mods[m].folder
        if not folder:
            if m not in root:
                errs.append(f"{m} sits at the root of bin/ but is not in ROOT: move it into its "
                            "group's folder")
            continue
        k = layer_dir.get(folder[0])
        g = group_dir.get((k, folder[1])) if k and len(folder) == 2 else None
        if g is None:
            errs.append(f"{m} sits in {'/'.join(folder)}/, which is no layer and group folder")
        else:
            where[m] = (k, g)
    layers = [(k, t, [m for m in where if where[m][0] == k]) for k, t, _ in LAYERS]
    groups = [(k, t, [m for m in where if where[m] == (k, t)]) for k, t, _ in GROUPS]
    return layers, groups, errs


def placed(mods: dict[str, Module]) -> tuple[Placed, Placed]:
    layers, groups, _ = places(mods)
    return layers, groups


def layer_of(layers: Placed) -> dict[str, int]:
    return {m: i for i, (_, _, ms) in enumerate(layers) for m in ms}


def components(graph: dict[str, set[str]]) -> list[list[str]]:
    """Strongly connected components of more than one module (Tarjan), each sorted."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on: set[str] = set()
    out: list[list[str]] = []

    def visit(v: str) -> None:
        index[v] = low[v] = len(index)
        stack.append(v)
        on.add(v)
        for w in sorted(graph[v]):
            if w not in index:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], index[w])
        if low[v] == index[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    for v in sorted(graph):
        if v not in index:
            visit(v)
    return sorted(out)


def cycles(mods: dict[str, Module], lazy: bool) -> list[list[str]]:
    return components({m: mod.top | (mod.lazy if lazy else set()) for m, mod in mods.items()})


def reaches(graph: dict[str, set[str]], src: str, dst: str) -> bool:
    seen, todo = {src}, [src]
    while todo:
        for w in graph[todo.pop()]:
            if w == dst:
                return True
            if w not in seen:
                seen.add(w)
                todo.append(w)
    return False


def check(mods: dict[str, Module], layers: list[tuple[str, str, list[str]]] | None = None,
          exceptions: list[tuple[str, str, int | None]] | None = None,
          groups: list[tuple[str, str, list[str]]] | None = None,
          group_imports: dict[str, set[str]] | None = None,
          outside_exceptions: list[tuple[str, int]] | None = None) -> list[str]:
    """Every way the code breaks the layer rule, beyond the listed exceptions; empty when it keeps it."""
    outside_exceptions = OUTSIDE_EXCEPTIONS if outside_exceptions is None else outside_exceptions
    if layers is None:
        layers, found, errs = places(mods)
        if errs:
            return errs
        groups = found if groups is None else groups
    groups = placed(mods)[1] if groups is None else groups
    exceptions = EXCEPTIONS if exceptions is None else exceptions
    group_imports = GROUP_IMPORTS if group_imports is None else group_imports
    lay = layer_of(layers)
    errs = [f"module {m} has no layer in LAYERS" for m in sorted(set(mods) - set(lay))]
    errs += [f"LAYERS lists {m}, which does not exist" for m in sorted(set(lay) - set(mods))]
    if errs:
        return errs
    index = {k: i for i, (k, _, _) in enumerate(layers)}
    name = {i: t for i, (_, t, _) in enumerate(layers)}
    group: dict[str, str] = {}
    for k, title, ms in groups:
        for m in ms:
            if m in group:
                errs.append(f"{m} is in two groups: {group[m]} and {title}")
            elif lay.get(m) != index[k]:
                errs.append(f"group {title} lists {m}, which is not in {name[index[k]]}")
            group[m] = title
    grouped = {index[k] for k, _, _ in groups}
    errs += [f"module {m} has no group in {name[lay[m]]}"
             for m in sorted(mods) if lay[m] in grouped and m not in group]
    if errs:
        return errs
    listed = {(a, b) for a, b, _ in exceptions}
    graph = {m: mod.top | mod.lazy for m, mod in mods.items()}
    for m, t, _ in edges(mods):
        if (m, t) in listed:
            continue
        if lay[t] > lay[m]:
            errs.append(f"{m} ({name[lay[m]]}) imports {t} ({name[lay[t]]}), a higher layer")
        elif lay[m] - lay[t] > 1:
            skipped = ", ".join(name[i] for i in range(lay[t] + 1, lay[m]))
            errs.append(f"{m} ({name[lay[m]]}) imports {t} ({name[lay[t]]}), skipping {skipped}")
    pure = {m for m, g in group.items() if g == PURE_GROUP}
    for m, t, _ in edges(mods):
        if m in pure and t not in pure | PURE_ALLOWED:
            errs.append(f"{m} ({PURE_GROUP}) imports {t}: a rule imports only other rules, "
                        f"{', '.join(sorted(PURE_ALLOWED))}")
    for m, t, _ in edges(mods):
        g = group.get(m)
        if lay[m] == lay[t] and g in group_imports and group.get(t) not in group_imports[g]:
            errs.append(f"{m} ({g}) imports {t} ({group.get(t)}): {g} imports only "
                        f"{', '.join(sorted(group_imports[g]))}")
    kept = {m: {t for t in ts if (m, t) not in listed and lay[t] <= lay[m]}
            for m, ts in graph.items()}
    for comp in components(kept):
        errs.append(f"import cycle in layer {name[lay[comp[0]]]}: {' ↔ '.join(comp)}")
    for a, b, _ in exceptions:
        if b not in graph.get(a, set()):
            errs.append(f"EXCEPTIONS lists {a} → {b}, but {a} no longer imports {b}: delete it")
        elif lay[a] - lay[b] == 1 or (lay[b] == lay[a] and not reaches(graph, b, a)):
            errs.append(f"EXCEPTIONS lists {a} → {b}, which no longer breaks the rule: delete it")
    errs += [f"{m} has a relative import: imports are absolute (ADR-0006)"
             for m, mod in sorted(mods.items()) if mod.relative]
    return errs + outside(mods, outside_exceptions)


def outside(mods: dict[str, Module], exceptions: list[tuple[str, int]]) -> list[str]:
    """Only ``OUTSIDE_ALLOWED`` starts an outside program, beyond the listed modules; only
    ``DYNAMIC_ALLOWED`` imports by name at run time."""
    listed = {m for m, _ in exceptions}
    errs = [f"{m} starts an outside program ({', '.join(sorted(mod.spawns))}): only "
            f"{', '.join(sorted(OUTSIDE_ALLOWED))} may"
            for m, mod in sorted(mods.items()) if mod.spawns and m not in OUTSIDE_ALLOWED | listed]
    errs += [f"OUTSIDE_EXCEPTIONS lists {m}, which no longer starts an outside program: delete it"
             for m in sorted(listed) if m not in mods or not mods[m].spawns]
    errs += [f"{m} imports at run time ({', '.join(sorted(mod.dynamic))}): only "
             f"{', '.join(sorted(DYNAMIC_ALLOWED))} may"
             for m, mod in sorted(mods.items()) if mod.dynamic and m not in DYNAMIC_ALLOWED]
    return errs


def ordered(mods: dict[str, Module], layers: Placed) -> list[str]:
    """Layer by layer, lowest first; inside a layer, a module after the ones it imports at module
    level (that graph has no cycle), else by name. Then every import that keeps to the layers sits
    below the matrix diagonal, and a mark above it is an upward or back import."""
    lay = layer_of(layers)
    out: list[str] = []
    for i, (_, _, ms) in enumerate(layers):
        left = set(ms)
        while left:
            ready = sorted(m for m in left
                           if not any(t in left for t in mods[m].top if lay[t] == i))
            nxt = ready[0] if ready else sorted(left)[0]
            out.append(nxt)
            left.discard(nxt)
    return out


def edges(mods: dict[str, Module]) -> list[tuple[str, str, bool]]:
    """(importer, imported, at module level), sorted."""
    return sorted((m, t, t in mod.top) for m, mod in mods.items() for t in mod.top | mod.lazy)


def layer_links(pairs: list[tuple[int, int, bool]]) -> list[tuple[int, int, int, int]]:
    """(from layer, to layer, imports at module level, inside a function) per pair of layers."""
    count: dict[tuple[int, int], list[int]] = {}
    for a, b, top in pairs:
        count.setdefault((a, b), [0, 0])[0 if top else 1] += 1
    return [(a, b, c[0], c[1]) for (a, b), c in sorted(count.items())]


def mermaid_links(links: list[tuple[str, str, int, int, bool]]) -> list[str]:
    """Arrows labelled with their import count; dotted when all are inside a function; red upward."""
    lines, red = [], []
    for n, (a, b, top, lazy, up) in enumerate(links):
        label = f"{top}" + (f" + {lazy} in fn" if lazy else "") if top else f"{lazy} in fn"
        lines.append(f'  {a} {"-->" if top else "-.->"}|"{label}"| {b}')
        if up:
            red.append(n)
    if red:
        lines.append(f"  linkStyle {','.join(map(str, red))} stroke:#d33,stroke-width:2px")
    return lines


def group_of(groups: Placed) -> dict[str, str]:
    return {m: title for _, title, ms in groups for m in ms}


def overview(mods: dict[str, Module], layers: Placed, groups: Placed) -> list[str]:
    """The layers, highest first, each a box with its groups stacked inside and its modules in
    them; one arrow per pair of layers that the code links. Red: it skips a layer or goes up."""
    lay = layer_of(layers)
    lines = ["```mermaid", "flowchart TB"]
    stack: list[str] = []
    for i in reversed(range(len(layers))):
        k, title, ms = layers[i]
        mine = [(f"{k}_{n}", g, gms) for n, (gk, g, gms) in enumerate(groups) if gk == k]
        lines.append(f'  subgraph {k}["{title}"]')
        if mine:
            lines.append("    direction TB")
            for gid, g, gms in mine:
                label = f"{g} · pure" if g == PURE_GROUP else g
                lines += [f'    subgraph {gid}["{label}"]', "      direction LR",
                          "      " + "; ".join(gms), "    end"]
            stack += [f"  {a} ~~~ {b}" for (a, _, _), (b, _, _) in zip(mine, mine[1:])]
        else:
            lines += ["    direction LR", "    " + "; ".join(ms)]
        lines.append("  end")
    pairs = sorted({(lay[m], lay[t]) for m, t, _ in edges(mods) if lay[m] != lay[t]},
                   key=lambda p: (-p[0], -p[1]))
    lines += [f"  {layers[a][0]} --> {layers[b][0]}" for a, b in pairs]
    red = [n for n, (a, b) in enumerate(pairs) if b > a or a - b > 1]
    lines += stack
    if red:
        lines.append(f"  linkStyle {','.join(map(str, red))} stroke:#d33,stroke-width:2px")
    return lines + ["```"]


def described(mods: dict[str, Module], layers: Placed, groups: Placed) -> list[str]:
    """One row per layer, highest first, and one per group under it; *Imports from* is read from
    the code: the layers a layer imports, the groups a group imports."""
    lay, grp = layer_of(layers), group_of(groups)
    where = {m: grp.get(m, layers[lay[m]][1]) for m in mods}
    layer_of_key = {k: i for i, (k, _, _) in enumerate(layers)}

    def uses(members: set[str], by_layer: bool) -> str:
        hit = {(layers[lay[t]][1] if by_layer else where[t])
               for m in members for t in mods[m].top | mods[m].lazy}
        rank = {t: (-i, n) for n, (i, t) in enumerate(
            [(i, t) for i, (_, t, _) in enumerate(layers)]
            + [(layer_of_key[k], g) for k, g, _ in groups])}
        return ", ".join(sorted(hit, key=rank.__getitem__)) or "–"

    lines = ["| Layer · group | Holds | A module belongs here when | Imports from (today) |",
             "|---|---|---|---|"]
    for i in reversed(range(len(layers))):
        k, title, ms = layers[i]
        holds, when = DESCRIPTIONS.get(title, ("", ""))
        lines.append(f"| **{title}** | {holds} | {when} | {uses(set(ms), True)} |")
        for gk, g, gms in groups:
            if gk == k:
                holds, when = DESCRIPTIONS.get(g, ("", ""))
                lines.append(f"| ↳ {g} | {holds} | {when} | {uses(set(gms), False)} |")
    return lines


def render(mods: dict[str, Module]) -> str:
    layers, groups = placed(mods)
    lay = layer_of(layers)
    grp = group_of(groups)
    key = {i: k for i, (k, _, _) in enumerate(layers)}
    short = {i: t for i, (_, t, _) in enumerate(layers)}
    listed = {(a, b) for a, b, _ in EXCEPTIONS}
    all_edges = edges(mods)
    importers: dict[str, set[str]] = {m: set() for m in mods}
    for m, t, _ in all_edges:
        importers[t].add(m)

    lines = [
        "# Architecture: module view",
        "",
        "<!-- Generated by tools/module_view.py from the imports in template/.harness/bin/."
        " Do not edit by hand. -->",
        "",
        "The harness's modules (`template/.harness/bin/`) in the three layers of ADR-0005, as the",
        "code is today. A module imports from the layer directly below its own, or from its own layer",
        "without closing a cycle; a module of the Rules group imports only other rules, `clock` and",
        "`globs`. Inside a layer, each group imports only the groups below it: in Commands, Dispatch,",
        "Many tickets, Run a ticket, Review and close, Gates, top to bottom, with Hooks on its own; in",
        "Core, Records imports Records, Rules and Tools, and Ports and Tools import only Tools. Only",
        "`proc` starts an outside program, and only `verbs` imports a module by name at run time.",
        "The ADR holds the designed view; this file shows the code, and its known exceptions are",
        "where the two still differ.",
        "",
        "Four views, from coarse to fine: the layers and their groups, each layer on its own, the full",
        "import matrix, and a table of every module. Then the known exceptions and the cycles.",
        "",
        "The other views: the tree these modules live in, in",
        "[architecture-implementation.md](architecture-implementation.md); the processes that run",
        "them, in [architecture-runtime.md](architecture-runtime.md); where an install puts them and",
        "where each process runs, in [architecture-allocation.md](architecture-allocation.md).",
        "",
        "What runs (the processes, stores and outside services) is in the runtime view,",
        "[architecture-runtime.md](architecture-runtime.md), written by hand.",
        "",
        "## Layers",
        "",
    ]
    lines += overview(mods, layers, groups)
    lines += ["", "An arrow means the upper layer imports from the lower one. Red: it skips a layer or",
              "goes up, which only a known exception may do. Groups are for reading; the rule does",
              "not see them.", ""]
    lines += described(mods, layers, groups)
    lines += ["", "## Each layer", "",
              "Each layer's modules sit in their groups. Arrows inside the box are imports between the",
              "layer's own modules, except those into a hub (`clock`, `globs`): a hub is a note naming",
              "the modules of the layer that import it. Arrows leaving the box are all its imports of",
              "one other layer, collapsed into one, labelled with how many imports it stands for;",
              "\"in fn\" counts imports made inside a function only (usually on purpose, to keep a hook",
              "fast). Dotted: all of them are inside a function. Red: the arrow skips a layer or points",
              "up, or, inside a layer, it is a known exception.", ""]

    for i, (k, title, ms) in enumerate(layers):
        if len(ms) < 2:
            continue
        inner = [(m, t, top) for m, t, top in all_edges if lay[m] == i and lay[t] == i]
        folded = {(m, t) for m, t, _ in inner if t in HUBS and (m, t) not in listed}
        inner = [e for e in inner if (e[0], e[1]) not in folded]
        users = {h: sorted(m for m, t in folded if t == h) for h in HUBS}

        def node(m: str) -> str:
            if not users.get(m):
                return m
            return f'{m}[["{m} · used by {len(users[m])}: {", ".join(users[m])}"]]'

        out = [(i, lay[t], top) for m, t, top in all_edges if lay[m] == i and lay[t] != i]
        lines += [f"### {short[i]}", "", "```mermaid", "flowchart TB",
                  f'  subgraph {k}["{short[i]}"]']
        mine = [(g, gms) for gk, g, gms in groups if gk == k]
        if mine:
            lines.append("    direction TB")
            for n, (g, gms) in enumerate(mine):
                label = f"{g} · pure" if g == PURE_GROUP else g
                lines += [f'    subgraph {k}_{n}["{label}"]']
                lines += [f"      {node(m)}" for m in gms]
                lines.append("    end")
        else:
            lines += [f"    {node(m)}" for m in ordered(mods, layers) if m in ms]
        lines.append("  end")
        targets = sorted({b for _, b, _ in out})
        lines += [f'  {key[b]}(["{short[b]}"])' for b in targets]
        lines += [f"  {m} {'-->' if top else '-.->'} {t}" for m, t, top in inner]
        collapsed = layer_links(out)
        lines += mermaid_links([(k, key[b], top, lazy, False) for _, b, top, lazy in collapsed])
        red = [n for n, (m, t, _) in enumerate(inner) if (m, t) in listed]
        red += [len(inner) + n for n, (a, b, _, _) in enumerate(collapsed) if b > a or a - b > 1]
        if red:
            lines.append(f"  linkStyle {','.join(map(str, red))} stroke:#d33,stroke-width:2px")
        lines += ["```", ""]

    order = ordered(mods, layers)
    pos = {m: n for n, m in enumerate(order, 1)}
    lines += ["## Import matrix", "",
              "Row imports column: `●` at module level, `○` inside a function only. Rows and columns",
              "are in layer order, and inside a layer a module comes after what it imports. So every",
              "import that keeps to the layers sits below the diagonal (`╲`), and any mark above it is",
              "an upward import or closes a cycle. The *L* column is the layer.", "",
              "| # | Module | L | " + " | ".join(str(n) for n in pos.values()) + " |",
              "|--:|---|---|" + "|".join(":-:" for _ in order) + "|"]
    for m in order:
        cells = []
        for t in order:
            if t == m:
                cells.append("╲")
            elif t in mods[m].top:
                cells.append("●")
            elif t in mods[m].lazy:
                cells.append("○")
            else:
                cells.append(" ")
        lines.append(f"| {pos[m]} | `{m}` | {lay[m]} | " + " | ".join(cells) + " |")

    lines += ["", "## Modules", "",
              "| Module | Layer | Owns | Imports | Imported by |",
              "|---|---|---|---|---|"]
    for m in order:
        mod = mods[m]
        imp = sorted(mod.top) + [f"{t}\\*" for t in sorted(mod.lazy)]
        summary = mod.summary.replace("|", "\\|")
        place = f"{short[lay[m]]} · {grp[m]}" if m in grp else short[lay[m]]
        lines.append(f"| `{m}` | {place} | {summary} | {', '.join(imp) or '–'} | "
                     f"{', '.join(sorted(importers[m])) or '–'} |")
    lines += ["", "\\* inside a function only.", "", "## Known exceptions", ""]

    if not EXCEPTIONS:
        lines.append("None: every import keeps to the layers.")
    else:
        lines += ["The imports that break the rule today, listed in `EXCEPTIONS` in the tool. Each",
                  "ADR-0005 move deletes its rows; the check fails if a row is no longer needed.", "",
                  "| Import | Breaks the rule by | Where | Removed by |",
                  "|---|---|---|---|"]
        for a, b, move in sorted(EXCEPTIONS, key=lambda e: (e[2] is None, e[2] or 0, e[0], e[1])):
            how = (f"going up from {short[lay[a]]} to {short[lay[b]]}" if lay[b] > lay[a]
                   else f"skipping from {short[lay[a]]} to {short[lay[b]]}" if lay[a] - lay[b] > 1
                   else f"closing a cycle in {short[lay[a]]}")
            where = "module level" if b in mods[a].top else "inside a function"
            lines.append(f"| `{a}` → `{b}` | {how} | {where} | "
                         f"{f'move {move}' if move else 'no move yet'} |")

    lines += ["", "Modules that still start an outside program themselves, listed in `OUTSIDE_EXCEPTIONS`",
              "in the tool; only `proc` may (#50). The check fails if a row is no longer needed.", ""]
    if not OUTSIDE_EXCEPTIONS:
        lines[-1:] = ["", "None."]
    else:
        lines += ["| Module | Starts | Moved by |", "|---|---|---|"]
        lines += [f"| `{m}` | {', '.join(f'`{x}`' for x in sorted(mods[m].spawns))} | #50 PR {pr} |"
                  for m, pr in sorted(OUTSIDE_EXCEPTIONS, key=lambda e: (e[1], e[0]))]

    lines += ["", "## Cycles", ""]
    hard = cycles(mods, lazy=False)
    soft = [c for c in cycles(mods, lazy=True) if c not in hard]
    if not (hard or soft):
        lines.append("None.")
    for c in hard:
        lines.append(f"- **At module level:** {' ↔ '.join(f'`{m}`' for m in c)}")
    for c in soft:
        lines.append(f"- **Through a function-level import:** {' ↔ '.join(f'`{m}`' for m in c)}")
    return "\n".join(lines) + "\n"


def tracked_top(repo: Path = REPO) -> list[str] | None:
    """The repository's tracked top-level entries (a folder ends in ``/``); ``None`` outside git."""
    try:
        res = subprocess.run(["git", "-C", str(repo), "ls-files"], capture_output=True, text=True,
                             check=False)
    except OSError:
        return None
    if res.returncode != 0:
        return None
    return sorted({f.split("/", 1)[0] + ("/" if "/" in f else "") for f in res.stdout.splitlines()})


def repo_tree_errors(top: list[str] | None) -> list[str]:
    """``REPO_TREE`` against the tracked top-level entries: none missing, none extra."""
    if top is None:
        return []
    listed = [name for name, _ in REPO_TREE]
    errs = [f"{name} is tracked but not in REPO_TREE: say what it holds"
            for name in top if name not in listed]
    errs += [f"REPO_TREE lists {name}, which is not tracked" for name in listed if name not in top]
    return errs


def imports_by_test(mods: dict[str, Module], tests: Path = TESTS,
                    root: Path | None = None) -> list[tuple[str, list[str]]]:
    """Each harness test file and the harness modules it imports, in file order."""
    root = BIN if root is None else root
    names = {dotted(root, f): f.stem for f in files(root)}
    out = []
    for f in sorted(tests.glob("*.py")):
        mod = scan(f.stem, f.read_text(), names, str(f))
        out.append((f.name, sorted((mod.top | mod.lazy) & set(mods))))
    return out


def implementation(mods: dict[str, Module], tests: list[tuple[str, list[str]]]) -> str:
    """The implementation view: the repository's tree, the tree of ``bin/``, and what each test imports."""
    layers, groups = placed(mods)
    grp = group_of(groups)
    layer_title = {k: title for k, title, _ in LAYERS}
    layer_folder = {k: lf for k, _, lf in LAYERS}
    folder_of = {(k, title): f"{layer_folder[k]}/{sub}/" for k, title, sub in GROUPS}
    lines = [
        "# Architecture: implementation view",
        "",
        "<!-- Generated by tools/module_view.py from the repository tree and the imports in"
        " template/.harness/. Do not edit by hand. -->",
        "",
        "Where the code lives while it is developed: the repository's folders, then the tree of",
        "`template/.harness/bin/`, which *is* the module view (ADR-0006): a module's folder is its",
        "layer and group. The other views: modules and imports in [architecture.md](architecture.md),",
        "processes in [architecture-runtime.md](architecture-runtime.md), and where an install puts",
        "each file, and where each process runs, in",
        "[architecture-allocation.md](architecture-allocation.md).",
        "",
        "## The repository",
        "",
        "| Path | Holds |",
        "|---|---|",
    ]
    lines += [f"| `{name}` | {holds} |" for name, holds in REPO_TREE]
    lines += [
        "",
        "## `template/.harness/bin/`: the layers as folders",
        "",
        "Each layer is a package, each group a subpackage with an empty `__init__.py` and a README",
        "with a row per module. Imports are absolute (`from core.records import state`). `h` alone",
        "sits at the root: it is the Entry layer. A new module goes in its group's folder; a new",
        "group is a new folder in `GROUPS` (`tools/module_view.py`).",
        "",
        "```",
        "bin/",
        "├── h" + " " * 19 + "Entry",
    ]
    by_layer = [(k, lf) for k, _, lf in reversed(LAYERS) if lf]
    for li, (k, lf) in enumerate(by_layer):
        last_layer = li == len(by_layer) - 1
        lines.append(f"{'└' if last_layer else '├'}── {lf + '/':<20}{layer_title[k]}")
        subs = [(title, ms) for gk, title, ms in groups if gk == k]
        for gi, (title, ms) in enumerate(subs):
            stem = "    " if last_layer else "│   "
            sub = folder_of[(k, title)].split("/")[1] + "/"
            lines.append(f"{stem}{'└' if gi == len(subs) - 1 else '├'}── {sub:<16}{title}: {', '.join(ms)}")
    lines += ["```", "", "| Folder | Layer · group | Holds | Modules |", "|---|---|---|---|",
              f"| `h` | Entry | {DESCRIPTIONS['Entry'][0]} | `h` |"]
    for k, lf in by_layer:
        for gk, title, ms in groups:
            if gk != k:
                continue
            folder = folder_of[(k, title)]
            lines.append(f"| [`{folder}`](../template/.harness/bin/{folder}README.md)"
                         f" | {layer_title[k]} · {title} | {DESCRIPTIONS[title][0]} | {len(ms)} |")
    order = [title for k, _ in by_layer for gk, title, _ in groups if gk == k]
    lines += [
        "",
        "## `template/.harness/tests/`: what each test covers",
        "",
        "The harness's tests stay in one flat folder (ADR-0006); `h selftest` runs them all. Each",
        "file below with the groups of the modules it imports, so a change to a group shows which",
        "tests to run first. `support.py` is the shared fixture.",
        "",
        "| Test file | Groups | Modules |",
        "|---|---|---|",
    ]
    for name, imported in tests:
        gs = sorted({grp[m] for m in imported if m in grp}, key=order.index)
        mods_text = ", ".join(f"`{m}`" for m in imported) or "–"
        lines.append(f"| `{name}` | {', '.join(gs) or '–'} | {mods_text} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="fail if the layer rule is broken or a generated doc is stale")
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--impl-out", type=Path, default=IMPL_OUT)
    args = ap.parse_args(argv)
    mods = modules()
    errs = layout_errors() + check(mods) + repo_tree_errors(tracked_top())
    if errs:
        print("\n".join(f"module_view: {e}" for e in errs), file=sys.stderr)
        return 1
    outputs = [(args.out, render(mods)), (args.impl_out, implementation(mods, imports_by_test(mods)))]
    if args.check:
        stale = [out for out, text in outputs if not out.exists() or out.read_text() != text]
        for out in stale:
            print(f"module_view: {out} is stale; run tools/module_view.py", file=sys.stderr)
        return 1 if stale else 0
    for out, text in outputs:
        out.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
