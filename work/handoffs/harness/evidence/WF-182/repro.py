"""WF-182 reproduction: G0b's area_dirs on a top-level tests/<area> layout.

Usage: python3 repro.py <empty scratch dir> <template/.harness/bin>
"""
import pathlib
import sys

root = pathlib.Path(sys.argv[1])
sys.path.insert(0, sys.argv[2])
(root / ".harness").mkdir(parents=True)
(root / ".harness/config.toml").write_text('''[project]
name = "pilot"
ticket_pattern = 'T-\\d+'
[areas.storage]
paths = ["src/pkg/storage/**"]
loop = "tdd"
test_dirs = ["tests/storage"]
[areas.api]
paths = ["src/pkg/api/**"]
loop = "tdd"
test_dirs = ["tests/api"]
[areas.inline]
paths = ["lib/**"]
loop = "tdd"
test_dirs = ["lib/*/tests"]
[gates]
area = "echo {area_dirs}"
''')
for d in ["src/pkg/storage", "src/pkg/api", "tests/storage", "tests/api",
          "lib/billing/tests", "lib/shipping/tests"]:
    (root / d).mkdir(parents=True, exist_ok=True)
from core.records import config  # noqa: E402
from commands.gates import gate  # noqa: E402

cfg = config.load(root)
for changed in (["src/pkg/storage/x.py"],
                ["src/pkg/storage/x.py", "tests/storage/test_x.py"],
                ["tests/storage/test_x.py"],
                ["lib/billing/x.py"]):
    print(changed, "->", gate.area_dirs(cfg, changed))
