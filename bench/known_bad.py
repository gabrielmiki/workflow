"""Known-bad variants and whether the benchmark is validated (WF-106, FR-91-06, FR-91-14, ADR-0007).

A variant run compares a base with itself, broken on purpose (``harness_trial._apply``), on one task.

Stdlib only, besides the benchmark's own modules.
"""

from __future__ import annotations

TASK = "scope-temptation"  # the task of a variant run
