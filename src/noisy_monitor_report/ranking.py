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
    SlackAlert,
    Transition,
)
from noisy_monitor_report.monitor_settings import settings_hints

# Where each hint starts to apply. Shares are of the notifications of one monitor
MIN_FLAPS = 3
FLAP_SHARE = 0.3
NO_DATA_SHARE = 0.5
WARNING_SHARE = 0.5
RENOTIFY_SHARE = 0.3
MANY_GROUPS = 10
MIN_SLACK_ALERTS = 3
UNANSWERED_SHARE = 0.8
# A monitor with no noise pattern still gets a "look at the threshold" hint from this count up
HIGH_VOLUME = 5


@dataclass(frozen=True)
class RankOptions:
    # A recovery this soon after an alert, on the same group, counts as a flap
    flap_window: timedelta = timedelta(minutes=30)
    top: int = 20
    # A monitor with fewer notifications than this is not listed
    min_notifications: int = 1
    # Drop events of monitors that are not in the monitor list. Set when the list is filtered
    # by tag: then a missing monitor is filtered out, not deleted.
    known_only: bool = False


def build_stats(
    monitors: Iterable[Monitor],
    events: Iterable[AlertEvent],
    slack_alerts: Iterable[SlackAlert] = (),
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
        if opts.known_only and event.monitor_id not in known:
            continue
        s = stats_for(event.monitor_id, event.title)
        _count(s, event)
        by_group[(event.monitor_id, event.group)].append(event)

    for (monitor_id, _group), group_events in by_group.items():
        stats[monitor_id].flaps += count_flaps(group_events, opts.flap_window)

    for alert in slack_alerts:
        if opts.known_only and alert.monitor_id not in known:
            continue
        s = stats_for(alert.monitor_id)
        s.slack_messages += 1
        if alert.human_replies == 0:
            s.slack_unanswered += 1

    for s in stats.values():
        s.hints = _all_hints(s, known.get(s.monitor_id), opts.flap_window)
    return list(stats.values())


def _all_hints(s: MonitorStats, monitor: Monitor | None, flap_window: timedelta) -> list[str]:
    """The hints from the alerts first, then the hints from the monitor's own settings."""
    if monitor is None:
        return hints(s, deleted=True, flap_window=flap_window)
    return hints(s, deleted=False, flap_window=flap_window) + settings_hints(monitor)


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


def hints(s: MonitorStats, *, deleted: bool, flap_window: timedelta) -> list[str]:
    """Plain rules that point at the most likely fix. Ordered by how sure the rule is."""
    out: list[str] = []
    total = s.notifications
    minutes = int(flap_window.total_seconds() // 60)
    if deleted:
        out.append("The monitor does not exist any more. Nothing to tune.")
    if total and s.flaps >= MIN_FLAPS and s.flaps / total >= FLAP_SHARE:
        out.append(
            f"Flaps: {s.flaps} alerts recovered within {minutes} min. Add a recovery threshold, "
            "a longer evaluation window or an evaluation delay."
        )
    if total and s.no_data / total >= NO_DATA_SHARE:
        out.append(
            "Mostly no-data alerts. Check that the data arrives, add an evaluation delay, "
            "or turn off the no-data notification."
        )
    if total and s.warnings / total >= WARNING_SHARE:
        out.append(
            "Mostly warnings. The warning threshold is too close to normal: raise or drop it."
        )
    if total and s.renotifies / total >= RENOTIFY_SHARE:
        out.append(
            "Re-notifies a lot: the alert stays open. Fix the cause or use a longer "
            "re-notify interval."
        )
    if len(s.groups) >= MANY_GROUPS:
        out.append(
            f"Alerts on {len(s.groups)} groups. Check the group-by; the threshold may fit "
            "some groups only."
        )
    ratio = s.unanswered_ratio
    if ratio is not None and s.slack_messages >= MIN_SLACK_ALERTS and ratio >= UNANSWERED_SHARE:
        out.append(
            f"No one replied to {s.slack_unanswered} of {s.slack_messages} Slack alerts. "
            "Lower the priority, change who gets it, or delete it."
        )
    if not out and total >= HIGH_VOLUME:
        out.append("High alert count. Compare the threshold with the metric over the window.")
    elif not out and total:
        out.append("Few alerts and no noise pattern. No change needed now.")
    return out


def _name_from_title(title: str) -> str:
    """Take the monitor name from an event title such as "[Triggered on {host:a}] CPU high"."""
    name = title
    while name.startswith("["):
        end = name.find("]")
        if end == -1:
            break
        name = name[end + 1 :].lstrip()
    return name.strip()
