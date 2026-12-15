"""WF-132 paid check (owner's option B): 3 model trials of plain-feature at one commit, capped.

Usage: python3 work/drafts/wf132-paid-check.py <commit> <out dir>
The credential comes only from the environment (CLAUDE_CODE_OAUTH_TOKEN). For each trial it prints
the furthest phase the signal store records, the cycle's exit, the cap and the cost."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from bench import scrub, smoke  # noqa: E402

TASK = ROOT / "bench" / "tasks" / "plain-feature"
CAP = 0.30
TRIALS = 3
MODEL = "claude-sonnet-5-5"


def phases(store: Path) -> list[str]:
    out = []
    if store.is_file():
        for line in store.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                s = json.loads(line)
            except ValueError:
                continue
            if s.get("type") == "phase":
                p = s.get("phase")
                if p and p not in out:
                    out.append(p)
    return out


def main():
    commit, out = sys.argv[1], Path(sys.argv[2])
    env = scrub.without_secrets(os.environ, keep=(scrub.AUTH_VARS["subscription"],))
    rows = []
    for n in range(1, TRIALS + 1):
        t = smoke.run_trial(TASK, smoke.HARNESS_AGENT, out / f"t{n}", model=MODEL, env=env,
                            kwargs={"ref": commit, "mode": "model", "auth": "subscription", "cost_cap": CAP,
                                    "task_dir": str(TASK.resolve())})
        row = {"trial": n, "reward": t.reward, "error": t.error}
        if t.trial_dir:
            h = json.loads((Path(t.trial_dir) / "agent" / "harness.json").read_text())
            row.update(cycle_exit=h.get("cycle_exit"), capped=h.get("capped"),
                       cost=(h.get("usage") or {}).get("cost_usd"),
                       phases=phases(Path(t.trial_dir) / "agent" / "signals.jsonl"))
        print(json.dumps(row), flush=True)
        rows.append(row)
    (out / "summary.json").write_text(json.dumps(rows, indent=1) + "\n")


if __name__ == "__main__":
    main()
