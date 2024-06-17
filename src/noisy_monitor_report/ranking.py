"""Count alerts per monitor, find flaps, rank the monitors and add a hint for each one."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta

from noisy_monitor_report.models import (
    NOISY_TRANSITIONS,
    AlertEvent,
    Monitor,
    MonitorStats,
    Transition,
)


@dataclass(frozen=True)
class RankOptions:
    # A recovery this soon after an alert, on the same group, counts as a flap
    flap_window: timedelta = timedelta(minutes=30)
    top: int = 20
    # A monitor with fewer notifications than this is not listed
    min_notifications: int = 1


def build_stats(
    monitors: Iterable[Monitor],
    events: Iterable[AlertEvent],
    options: RankOptions | None = None,
) -> list[MonitorStats]:
    opts = options or RankOptions()
    known = {m.id: m for m in monitors}
    stats: dict[int, MonitorStats] = {}

    def stats_for(monitor_id: int, title: str = "") -> MonitorStats:
        if monitor_id not in stats:
            monitor = known.get(monitor_id)
            stats[monitor_id] = MonitorStats(
                monitor_id=monitor_id,
                name=monitor.name if monitor else (_name_from_title(title) or "(deleted monitor)"),
                type=monitor.type if monitor else "",
                tags=monitor.tags if monitor else (),
            )
        return stats[monitor_id]

    by_group: dict[tuple[int, str], list[AlertEvent]] = defaultdict(list)
    for event in events:
        s = stats_for(event.monitor_id, event.title)
        _count(s, event)
        by_group[(event.monitor_id, event.group)].append(event)

    for (monitor_id, _group), group_events in by_group.items():
        stats[monitor_id].flaps += count_flaps(group_events, opts.flap_window)

    return list(stats.values())


def rank(stats: Iterable[MonitorStats], options: RankOptions | None = None) -> list[MonitorStats]:
    opts = options or RankOptions()
    listed = [s for s in stats if s.notifications >= opts.min_notifications]
    listed.sort(key=lambda s: (-s.score, -s.notifications, -len(s.groups), s.monitor_id))
    return listed[: opts.top] if opts.top > 0 else listed


def _count(s: MonitorStats, event: AlertEvent) -> None:
    match event.transition:
        case Transition.ALERT:
            s.alerts += 1
        case Transition.WARN:
            s.warnings += 1
        case Transition.NO_DATA:
            s.no_data += 1
        case Transition.RECOVER:
            s.recoveries += 1
        case Transition.RENOTIFY:
            s.renotifies += 1
        case Transition.OTHER:
            return
    if event.transition in NOISY_TRANSITIONS and event.group:
        s.groups.add(event.group)
    if s.first_seen is None or event.timestamp < s.first_seen:
        s.first_seen = event.timestamp
    if s.last_seen is None or event.timestamp > s.last_seen:
        s.last_seen = event.timestamp


def count_flaps(events: Iterable[AlertEvent], window: timedelta) -> int:
    """Count recoveries that come within `window` of the alert they close, on one group."""
    flaps = 0
    opened_at = None
    for event in sorted(events, key=lambda e: e.timestamp):
        if event.transition in NOISY_TRANSITIONS:
            if opened_at is None:
                opened_at = event.timestamp
        elif event.transition is Transition.RECOVER and opened_at is not None:
            if event.timestamp - opened_at <= window:
                flaps += 1
            opened_at = None
    return flaps


def _name_from_title(title: str) -> str:
    """Take the monitor name from an event title such as "[Triggered on {host:a}] CPU high"."""
    name = title
    while name.startswith("["):
        end = name.find("]")
        if end == -1:
            break
        name = name[end + 1 :].lstrip()
    return name.strip()
