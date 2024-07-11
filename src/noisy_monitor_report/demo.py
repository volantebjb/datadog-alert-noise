"""Made-up monitors and alerts, so the report can be seen without a Datadog account."""

from __future__ import annotations

from datetime import timedelta

from noisy_monitor_report.models import AlertEvent, Monitor, SlackAlert, Transition, Window

MONITORS = [
    Monitor(1001, "CPU above 90% on web hosts", "metric alert", tags=("team:web",)),
    Monitor(1002, "Disk used above 85%", "metric alert", tags=("team:platform",)),
    Monitor(1003, "Checkout p99 latency above 800 ms", "query alert", tags=("team:payments",)),
    Monitor(1004, "Queue consumer heartbeat missing", "service check", tags=("team:platform",)),
    Monitor(1005, "5xx rate above 2% on the API", "query alert", tags=("team:web",)),
    Monitor(1006, "Certificate expires in 14 days", "metric alert", tags=("team:security",)),
]


def _flapping(window: Window) -> list[AlertEvent]:
    events = []
    for day in range(7):
        for n, host in enumerate(("web-1", "web-2", "web-3")):
            start = window.start + timedelta(days=day, hours=2 + 5 * n)
            events.append(AlertEvent(1001, start, Transition.ALERT, f"host:{host}"))
            events.append(
                AlertEvent(1001, start + timedelta(minutes=6), Transition.RECOVER, f"host:{host}")
            )
    return events


def _many_groups(window: Window) -> list[AlertEvent]:
    events = []
    for i in range(14):
        t = window.start + timedelta(hours=10 * i + 1)
        group = f"device:/data,host:db-{i:02d}"
        events.append(AlertEvent(1002, t, Transition.ALERT, group))
        events.append(
            AlertEvent(1002, t + timedelta(hours=1, minutes=1), Transition.RENOTIFY, group)
        )
        events.append(AlertEvent(1002, t + timedelta(hours=5), Transition.RECOVER, group))
    return events


def _warnings(window: Window) -> list[AlertEvent]:
    events = []
    for i in range(18):
        t = window.start + timedelta(hours=9 * i + 4)
        kind = Transition.ALERT if i % 6 == 0 else Transition.WARN
        events.append(AlertEvent(1003, t, kind, "service:checkout"))
        events.append(
            AlertEvent(1003, t + timedelta(hours=2), Transition.RECOVER, "service:checkout")
        )
    return events


def _no_data(window: Window) -> list[AlertEvent]:
    events = []
    for i in range(11):
        t = window.start + timedelta(hours=15 * i + 3)
        events.append(AlertEvent(1004, t, Transition.NO_DATA, "consumer:orders"))
        events.append(
            AlertEvent(1004, t + timedelta(hours=1), Transition.RECOVER, "consumer:orders")
        )
    return events


def _real_incident(window: Window) -> list[AlertEvent]:
    t = window.start + timedelta(days=3, hours=14)
    return [
        AlertEvent(1005, t, Transition.ALERT, "service:api"),
        AlertEvent(1005, t + timedelta(hours=2), Transition.RECOVER, "service:api"),
    ]


def _deleted_monitor(window: Window) -> list[AlertEvent]:
    events = []
    for i in range(6):
        t = window.start + timedelta(days=i, hours=8)
        events.append(AlertEvent(990, t, Transition.ALERT, "", "[Triggered] Old smoke test"))
        events.append(AlertEvent(990, t + timedelta(hours=3), Transition.RECOVER, ""))
    return events


def events(window: Window) -> list[AlertEvent]:
    return [
        *_flapping(window),
        *_many_groups(window),
        *_warnings(window),
        *_no_data(window),
        *_real_incident(window),
        *_deleted_monitor(window),
    ]


def slack_alerts(window: Window) -> list[SlackAlert]:
    """The flapping monitor gets no reply; the real incident gets a thread."""
    out = [SlackAlert(1001, f"{window.start.timestamp() + i:.6f}", 0) for i in range(21)]
    out += [SlackAlert(1003, f"{window.start.timestamp() + 100 + i:.6f}", i % 2) for i in range(18)]
    out.append(SlackAlert(1005, f"{window.start.timestamp() + 500:.6f}", 7))
    return out
