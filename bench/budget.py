"""What a benchmark run may spend, and whether its next trial still fits (WF-102, FR-91-15).

A trial starts only when the spend so far plus the trial cap is within the run cap, so a run never
starts a trial that could cross it. The trial itself is stopped at the trial cap by
``bench/harness_trial.py``; the cost is read at intervals, so a trial, and with it a run, can pass
its cap by one interval's spend.

Pure and stdlib-only; it imports nothing from ``bench``.
"""

from __future__ import annotations

import math

TRIAL_CAP = 8.0  # USD
RUN_CAPS = {"quick": 25.0, "full": 200.0}  # USD per level; smoke runs no model
_ROUNDING = 1e-9  # a sum of costs that equals the cap fits it


def amount(text: str) -> float:
    """An amount in USD from the command line; ``ValueError`` unless it is finite and over 0."""
    value = float(text)
    if not (math.isfinite(value) and value > 0):
        raise ValueError(text)
    return value


class Budget:
    def __init__(self, trial_cap: float, run_cap: float):
        self.trial_cap, self.run_cap, self.spent = trial_cap, run_cap, 0.0

    def fits(self) -> bool:
        """Whether one more trial, at its cap, stays within the run cap."""
        return self.spent + self.trial_cap <= self.run_cap + _ROUNDING

    def add(self, cost: float | None) -> None:
        """Counts an attempt; one whose cost is not known counts the trial cap."""
        self.spent += self.trial_cap if cost is None else cost

    def __str__(self) -> str:
        return f"Spent ${self.spent:.2f} of ${self.run_cap:.2f}; a trial may cost ${self.trial_cap:.2f}."
