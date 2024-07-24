"""Find monitor settings that make noise, from the monitor alone, before it sends any alert.

The rules, each one a hint in the report:

| Rule | Why it is noisy |
|---|---|
| Window under 5 min, such as `last_1m` | One short spike fires the alert |
| Threshold `> 0`, or `>= 1` on a count | One error fires it. Alert on a rate or an SLO burn rate |
| No `critical_recovery` | The value moves around the threshold and the alert flaps |
| Re-notify under 60 min | The same open alert pings again and again |
| No link in the message | The person who gets it must search for the runbook |

The first 3 rules are for metric and query alerts only. A monitor with no query (made-up data)
gets no setting hint, because its settings are not known.
"""

from __future__ import annotations

import re

from noisy_monitor_report.models import Monitor

MIN_WINDOW_MINUTES = 5
MIN_RENOTIFY_MINUTES = 60
THRESHOLD_TYPES = frozenset({"metric alert", "query alert"})

_WINDOW = re.compile(r"\(last_(?P<n>\d+)(?P<unit>[mhdw])\)")
_UNIT_MINUTES = {"m": 1, "h": 60, "d": 1440, "w": 10080}
_THRESHOLD = re.compile(r"(?P<op>>=|>)\s*(?P<value>[0-9.]+)\s*$")


def window_minutes(query: str) -> int | None:
    match = _WINDOW.search(query)
    if match is None:
        return None
    return int(match.group("n")) * _UNIT_MINUTES[match.group("unit")]


def fires_on_one_event(query: str) -> bool:
    match = _THRESHOLD.search(query)
    if match is None:
        return False
    value = float(match.group("value"))
    if match.group("op") == ">":
        return value == 0
    # `>= 1` is one event only on a count; on a gauge such as disk use it is a normal threshold
    return value == 1 and ".as_count()" in query


def settings_hints(monitor: Monitor) -> list[str]:
    if not monitor.query:
        return []
    out: list[str] = []
    if monitor.type in THRESHOLD_TYPES:
        minutes = window_minutes(monitor.query)
        if minutes is not None and minutes < MIN_WINDOW_MINUTES:
            out.append(
                f"Setting: looks at the last {minutes} min only, so one short spike fires it. "
                f"Use {MIN_WINDOW_MINUTES} min or more."
            )
        if fires_on_one_event(monitor.query):
            out.append(
                "Setting: one event fires it. Alert on a rate (errors / requests) "
                "or on an SLO burn rate."
            )
        if monitor.critical_recovery is None:
            out.append(
                "Setting: no recovery threshold, so it can flap around the threshold. "
                "Add critical_recovery."
            )
    if monitor.renotify_minutes and monitor.renotify_minutes < MIN_RENOTIFY_MINUTES:
        out.append(
            f"Setting: re-notifies every {monitor.renotify_minutes} min while open. "
            f"Use {MIN_RENOTIFY_MINUTES} min or more, or none."
        )
    if "http" not in monitor.message:
        out.append("Setting: the message has no link. Add the runbook and a dashboard link.")
    return out
