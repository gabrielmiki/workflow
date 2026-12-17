"""WF-156 AC-03: no bench test names ``head`` as a git ref.

On a case-insensitive filesystem (macOS) git reads ``head`` as ``HEAD``, so a leftover ref silently resolves to
whatever is checked out. The suite cannot be trusted to notice (a refusal test stays green for the wrong
reason), so the sources are scanned: every string constant equal to ``head``, or holding ``head`` as a
``:``-separated part (a refspec) or after ``/heads/``, is a finding, unless it is

- the slice of a subscript, a key of a dict, or a direct operand of a comparison (a manifest key, a check); or
- in ``ALLOWED``: ``(file, enclosing function or "<module>")`` and the reason. An entry that matches nothing fails.
"""

import ast
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
OWN = Path(__file__).resolve()
ALLOWED: dict[tuple[str, str], str] = {}


def sources():
    found = set(HERE.glob("test_bench_*.py")) | set(HERE.glob("bench_*support.py"))
    return sorted(p for p in found if p.resolve() != OWN)


def is_ref(value):
    return "head" in value.split(":") or value.endswith("/heads/head")


def findings(path):
    """``[(line, enclosing function or "<module>")]`` of every constant in ``path`` that names ``head`` as a ref."""
    tree = ast.parse(path.read_text(), filename=str(path))
    parent = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    out = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Constant) and isinstance(node.value, str) and is_ref(node.value)):
            continue
        up = parent[node]
        if isinstance(up, ast.Subscript) and node is up.slice:
            continue
        if isinstance(up, ast.Dict) and node in up.keys:
            continue
        if isinstance(up, ast.Compare) and (node is up.left or node in up.comparators):
            continue
        scope = up
        while scope in parent and not isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = parent[scope]
        out.append((node.lineno, scope.name if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)) else "<module>"))
    return out


class TheSources(unittest.TestCase):
    def test_no_bench_test_names_head_as_a_git_ref(self):
        """@ac(WF-156:AC-03)"""
        self.assertTrue(sources(), "no bench test sources found")
        left, used = [], set()
        for path in sources():
            for line, scope in findings(path):
                if (path.name, scope) in ALLOWED:
                    used.add((path.name, scope))
                else:
                    left.append(f"{path.name}:{line} ({scope})")
        self.assertEqual(left, [], "`head` is still named as a git ref")
        self.assertEqual(sorted(set(ALLOWED) - used), [], "an allowlist entry matches nothing")


if __name__ == "__main__":
    unittest.main()
