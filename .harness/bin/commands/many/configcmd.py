"""``h config``: is the config valid? ``h config show`` prints it as JSON.

``config.load`` (Core) checks only what the guard needs on every write. Each other section is
checked by the module it configures; :func:`section_errors` runs those parsers, so ``h config``
and preflight catch a bad section before the step that reads it. It sits beside ``fleet``
because ``fleet.settings`` is one of them and ``config`` may not import a command.
"""

from __future__ import annotations

import json
import sys

from core.tools import acrun
from commands.gates import actrace
from core.records import config
from commands.many import fleet
from commands.review import review
from core.tools import scan
from core.ports import tracker


def section_errors(cfg) -> list[str]:
    """Errors from each section's own parser, so ``h config`` and preflight catch a bad ``[review]``,
    ``[review.arbiter]``, ``[fleet]``, scan pattern, ``[tracker]``, AC runner, ``ac.tag`` or ``[mutant]``
    before the step that reads it.

    The parsers stay with what they configure (``review``, ``fleet``, ``scan``, ``tracker``, ``acrun``,
    ``actrace``). ``load`` does not run them: the guard loads the config on every write and must stay light,
    and a mistake in one of these sections must not block every write.
    """
    errors = []
    for parse in (review.settings, review.arbiter_settings, review.lens_settings, fleet.settings, scan.patterns,
                  tracker.settings, acrun.settings, actrace.check_tag):
        try:
            parse(cfg)
        except (fleet.FleetError, ValueError) as exc:  # ValueError: ConfigError and scan's
            errors.append(str(exc))
        except (OSError, KeyError) as exc:  # the review schema the categories come from
            errors.append(f"{parse.__module__}.{parse.__name__}: cannot read what it checks against: {exc}")
    return list(dict.fromkeys(errors))  # the arbiter's parser runs the review's first: one report each


def main(cfg, argv: list[str]) -> int:
    if argv[:1] == ["show"]:
        print(json.dumps(cfg.raw, indent=2, default=str))
        return 0
    errors = section_errors(cfg)
    for error in errors:
        print(f"error: {error}", file=sys.stderr)
    if errors:
        return 2
    for warning in config.check(cfg):
        print(f"warning: {warning}")
    print(f"config ok: {cfg.name}")
    return 0
