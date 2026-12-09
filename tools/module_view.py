#!/usr/bin/env python3
"""Build the module view of the harness from its own imports, and check its layers (ADR-0004).

    python3 tools/module_view.py            # rewrite docs/architecture.md
    python3 tools/module_view.py --check    # exit 1 if the layer rule is broken or the file is stale

The edges come from the code (``ast``), never from memory. Two parts are kept by hand: ``LAYERS``,
the layer of each module, and ``EXCEPTIONS``, the imports that break the rule today. The rule: a
module imports from a lower layer, or from its own layer without closing a cycle.

The check fails on an import that breaks the rule and is not an exception, on an exception that
no longer breaks it (so the list only shrinks), on a module with no layer and on a listed module
that does not exist.
"""

from __future__ import annotations

import argparse
import ast
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIN = REPO / "template" / ".harness" / "bin"
OUT = REPO / "docs" / "architecture.md"

# Lowest layer first: (key, title, modules). Each module sits where its code is today. A module
# that ADR-0004 splits across two layers sits where its name stays after the split.
LAYERS: list[tuple[str, str, list[str]]] = [
    ("L0", "0 Tools and ports", ["clock", "proc", "scan", "acrun", "forge"]),
    ("L1", "1 Rules", ["scope", "receipt", "proofs", "pause"]),
    ("L2", "2 Records", ["state", "signals", "handoff", "gates", "production", "config"]),
    ("L3", "3 Commands", ["ticket", "actrace", "scopecheck", "gate", "commit", "mutant", "verdict",
                          "audit", "review", "canary", "preflight", "render", "quiet"]),
    ("L4", "4 Many tickets", ["fleet", "cycle"]),
    ("L5", "5 Entry", ["h", "guard", "context"]),
]

# The imports that break the rule today: (importer, imported, the ADR-0004 move that removes it,
# or None when no move does yet). Each move deletes its entries; the target is an empty list.
EXCEPTIONS: list[tuple[str, str, int | None]] = [
    ("proc", "signals", 1), ("proc", "state", 1),
    ("proofs", "gates", 3),
    ("pause", "signals", 4), ("pause", "state", 4),
    ("state", "audit", 5),
    ("config", "actrace", 6), ("config", "fleet", 6), ("config", "review", 6),
    ("config", "ticket", 6), ("preflight", "fleet", 6),
    ("review", "canary", 7),
    ("forge", "receipt", 10),
]


@dataclass
class Module:
    name: str
    summary: str
    top: set[str] = field(default_factory=set)   # imported at module level
    lazy: set[str] = field(default_factory=set)  # imported inside a function only


def modules() -> dict[str, Module]:
    files = sorted(BIN.glob("*.py")) + [BIN / "h"]
    names = {f.stem if f.suffix else f.name for f in files}
    found: dict[str, Module] = {}
    for f in files:
        tree = ast.parse(f.read_text(), str(f))
        doc = (ast.get_docstring(tree) or "").strip()
        summary = " ".join(doc.split("\n\n")[0].split())
        mod = Module(f.stem if f.suffix else f.name, summary)
        nested = {id(n) for fn in ast.walk(tree)
                  if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
                  for n in ast.walk(fn)}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                targets = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                targets = [node.module.split(".")[0]]
            else:
                continue
            for t in targets:
                if t in names and t != mod.name:
                    (mod.lazy if id(node) in nested else mod.top).add(t)
        mod.lazy -= mod.top
        found[mod.name] = mod
    return found


def layer_of(layers: list[tuple[str, str, list[str]]] | None = None) -> dict[str, int]:
    return {m: i for i, (_, _, ms) in enumerate(layers or LAYERS) for m in ms}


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
          exceptions: list[tuple[str, str, int | None]] | None = None) -> list[str]:
    """Every way the code breaks the layer rule, beyond the listed exceptions; empty when it keeps it."""
    layers = LAYERS if layers is None else layers
    exceptions = EXCEPTIONS if exceptions is None else exceptions
    lay = layer_of(layers)
    errs = [f"module {m} has no layer in LAYERS" for m in sorted(set(mods) - set(lay))]
    errs += [f"LAYERS lists {m}, which does not exist" for m in sorted(set(lay) - set(mods))]
    if errs:
        return errs
    name = {i: t for i, (_, t, _) in enumerate(layers)}
    listed = {(a, b) for a, b, _ in exceptions}
    graph = {m: mod.top | mod.lazy for m, mod in mods.items()}
    for m, t, _ in edges(mods):
        if lay[t] > lay[m] and (m, t) not in listed:
            errs.append(f"{m} ({name[lay[m]]}) imports {t} ({name[lay[t]]}), a higher layer")
    kept = {m: {t for t in ts if (m, t) not in listed and lay[t] <= lay[m]}
            for m, ts in graph.items()}
    for comp in components(kept):
        errs.append(f"import cycle in layer {name[lay[comp[0]]]}: {' ↔ '.join(comp)}")
    for a, b, _ in exceptions:
        if b not in graph.get(a, set()):
            errs.append(f"EXCEPTIONS lists {a} → {b}, but {a} no longer imports {b}: delete it")
        elif lay[b] < lay[a] or (lay[b] == lay[a] and not reaches(graph, b, a)):
            errs.append(f"EXCEPTIONS lists {a} → {b}, which no longer breaks the rule: delete it")
    return errs


def ordered(mods: dict[str, Module]) -> list[str]:
    """Layer by layer, lowest first; inside a layer, a module after the ones it imports at module
    level (that graph has no cycle), else by name. Then every import that keeps to the layers sits
    below the matrix diagonal, and a mark above it is an upward or back import."""
    lay = layer_of()
    out: list[str] = []
    for i, (_, _, ms) in enumerate(LAYERS):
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


def render(mods: dict[str, Module]) -> str:
    lay = layer_of()
    key = {i: k for i, (k, _, _) in enumerate(LAYERS)}
    short = {i: t for i, (_, t, _) in enumerate(LAYERS)}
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
        "The harness's modules (`template/.harness/bin/`) in the six layers of ADR-0004, lowest",
        "first, as the code is today. A module imports from a lower layer, or from its own layer",
        "without closing a cycle. The ADR holds the designed diagram; this file shows the code, and",
        "its known exceptions are where the two still differ.",
        "",
        "Three views, from coarse to fine: the layers, each layer on its own, and the full import",
        "matrix. Then a table of every module, the known exceptions and the cycles.",
        "",
        "In the diagrams an arrow means *imports*, labelled with how many imports it stands for;",
        "\"in fn\" counts imports made inside a function only (usually on purpose, to break a cycle or",
        "to keep a hook fast). Dotted: all of them are inside a function. Red: the arrow points up,",
        "or, inside a layer, it is a known exception.",
        "",
        "## Layers",
        "",
    ]
    for _, title, ms in LAYERS:
        lines.append(f"- **{title}:** {', '.join(f'`{m}`' for m in ms)}")

    cross = [(lay[m], lay[t], top) for m, t, top in all_edges if lay[m] != lay[t]]
    lines += ["", "```mermaid", "flowchart BT"]
    lines += [f'  {key[i]}["{short[i]}"]' for i in range(len(LAYERS))]
    lines += mermaid_links([(key[a], key[b], top, lazy, b > a)
                            for a, b, top, lazy in layer_links(cross)])
    lines += ["```", "", "## Each layer", "",
              "Arrows inside the box are imports between the layer's own modules. Arrows leaving it",
              "are all its imports of one other layer, collapsed into one.", ""]

    for i, (k, title, ms) in enumerate(LAYERS):
        if len(ms) < 2:
            continue
        inner = [(m, t, top) for m, t, top in all_edges if lay[m] == i and lay[t] == i]
        out = [(i, lay[t], top) for m, t, top in all_edges if lay[m] == i and lay[t] != i]
        lines += [f"### {short[i]}", "", "```mermaid", "flowchart BT",
                  f'  subgraph {k}["{short[i]}"]']
        lines += [f"    {m}" for m in ordered(mods) if m in ms]
        lines.append("  end")
        targets = sorted({b for _, b, _ in out})
        lines += [f'  {key[b]}(["{short[b]}"])' for b in targets]
        lines += [f"  {m} {'-->' if top else '-.->'} {t}" for m, t, top in inner]
        collapsed = layer_links(out)
        lines += mermaid_links([(k, key[b], top, lazy, False) for _, b, top, lazy in collapsed])
        red = [n for n, (m, t, _) in enumerate(inner) if (m, t) in listed]
        red += [len(inner) + n for n, (a, b, _, _) in enumerate(collapsed) if b > a]
        if red:
            lines.append(f"  linkStyle {','.join(map(str, red))} stroke:#d33,stroke-width:2px")
        lines += ["```", ""]

    order = ordered(mods)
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
        lines.append(f"| `{m}` | {short[lay[m]]} | {summary} | {', '.join(imp) or '–'} | "
                     f"{', '.join(sorted(importers[m])) or '–'} |")
    lines += ["", "\\* inside a function only.", "", "## Known exceptions", ""]

    if not EXCEPTIONS:
        lines.append("None: every import keeps to the layers.")
    else:
        lines += ["The imports that break the rule today, listed in `EXCEPTIONS` in the tool. Each",
                  "ADR-0004 move deletes its rows; the check fails if a row is no longer needed.", "",
                  "| Import | Breaks the rule by | Where | Removed by |",
                  "|---|---|---|---|"]
        for a, b, move in sorted(EXCEPTIONS, key=lambda e: (e[2] is None, e[2] or 0, e[0], e[1])):
            how = (f"going up from {short[lay[a]]} to {short[lay[b]]}" if lay[b] > lay[a]
                   else f"closing a cycle in {short[lay[a]]}")
            where = "module level" if b in mods[a].top else "inside a function"
            lines.append(f"| `{a}` → `{b}` | {how} | {where} | "
                         f"{f'move {move}' if move else 'no move yet'} |")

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


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="fail if the layer rule is broken or docs/architecture.md is stale")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    mods = modules()
    errs = check(mods)
    if errs:
        print("\n".join(f"module_view: {e}" for e in errs), file=sys.stderr)
        return 1
    text = render(mods)
    if args.check:
        if not args.out.exists() or args.out.read_text() != text:
            print(f"module_view: {args.out} is stale; run tools/module_view.py", file=sys.stderr)
            return 1
        return 0
    args.out.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
