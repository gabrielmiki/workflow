"""Reproduce review F-01: a symlinked stamp in the target, and the pre-existing .gitignore case."""
import subprocess
import sys
import tempfile
from pathlib import Path

INSTALL = Path(sys.argv[1])

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp).resolve()
    for name, rel in (("stamp", ".harness/install-stamp.toml"), ("gitignore", ".gitignore")):
        target = tmp / f"t-{name}"
        target.mkdir()
        subprocess.run(["git", "-C", str(target), "init", "-q"], check=True)
        outside = tmp / f"outside-{name}.txt"
        outside.write_text("precious\n")
        link = target / rel
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(outside)
        res = subprocess.run([sys.executable, str(INSTALL), str(target), "--ci", "none"],
                             capture_output=True, text=True)
        print(f"{name}: rc={res.returncode}; outside file now starts: {outside.read_text().splitlines()[:1]};"
              f" link still a symlink: {link.is_symlink()}")
