from __future__ import annotations

from datetime import UTC, datetime, timedelta

from noisy_monitor_report.models import AlertEvent, Monitor, MonitorStats, SlackAlert, Transition
from noisy_monitor_report.ranking import (
    RankOptions,
    build_stats,
    count_flaps,
    count_lone_warnings,
    count_short_alerts,
    hints,
    rank,
)

T0 = datetime(2024, 5, 7, tzinfo=UTC)
A, W, N, R, RE = (
    Transition.ALERT,
    Transition.WARN,
    Transition.NO_DATA,
    Transition.RECOVER,
    Transition.RENOTIFY,
)


def ev(monitor_id: int, minutes: float, transition: Transition, group: str = "") -> AlertEvent:
    return AlertEvent(monitor_id, T0 + timedelta(minutes=minutes), transition, group)


def test_count_short_alerts_counts_fast_recoveries_only() -> None:
    events = [
        ev(1, 0, A),
        ev(1, 10, R),  # short
        ev(1, 60, A),
        ev(1, 61, RE),
        ev(1, 200, R),  # slow: not short
        ev(1, 300, W),
        ev(1, 310, A),
        ev(1, 320, R),  # 20 min after the warning that opened it: short
        ev(1, 400, R),  # recovery with nothing open: ignored
    ]
    assert count_short_alerts(events, timedelta(minutes=30)) == 2


def test_count_short_alerts_sorts_by_time() -> None:
    assert count_short_alerts([ev(1, 5, R), ev(1, 0, A)], timedelta(minutes=30)) == 1


def test_count_flaps_counts_alerts_that_open_again_soon() -> None:
    events = [
        ev(1, 0, A),
        ev(1, 10, R),
        ev(1, 25, A),  # 15 min after the recovery: flap
        ev(1, 26, RE),  # still open: not a new alert
        ev(1, 60, R),
        ev(1, 200, W),  # 140 min after the recovery: not a flap
        ev(1, 210, R),
        ev(1, 230, N),  # 20 min after the recovery: flap
        ev(1, 300, R),
        ev(1, 301, R),  # recovery with nothing open: ignored
    ]
    assert count_flaps(events, timedelta(minutes=30)) == 2


def test_one_short_incident_is_not_a_flap() -> None:
    events = [ev(1, 0, W), ev(1, 1, A), ev(1, 17, R)]
    assert count_flaps(events, timedelta(minutes=30)) == 0
    assert count_short_alerts(events, timedelta(minutes=30)) == 1


def test_count_lone_warnings_skips_warnings_that_became_alerts() -> None:
    events = [
        ev(1, 0, W),
        ev(1, 2, R),  # lone warning
        ev(1, 10, W),
        ev(1, 11, A),  # the warning did its job
        ev(1, 20, R),
        ev(1, 30, A),
        ev(1, 31, W),  # down from an alert: not lone
        ev(1, 40, R),
        ev(1, 50, W),  # still open at the end: not counted
    ]
    assert count_lone_warnings(events) == 1


def test_deleted_monitor_gets_one_hint_and_ranks_last() -> None:
    events = [ev(1, 0, A), ev(9, 0, A), ev(9, 5, R), ev(9, 10, A), ev(9, 15, R), ev(9, 20, A)]
    stats = build_stats([Monitor(1, "Live")], events)
    ranked = rank(stats)
    assert [s.monitor_id for s in ranked] == [1, 9]
    assert ranked[1].deleted
    assert ranked[1].hints == ["The monitor does not exist any more. Nothing to tune."]


def test_build_stats_counts_per_monitor_and_group() -> None:
    monitors = [Monitor(1, "CPU", "metric alert", tags=("team:a",)), Monitor(2, "Quiet")]
    events = [
        ev(1, 0, A, "host:a"),
        ev(1, 5, R, "host:a"),
        ev(1, 1, A, "host:b"),
        ev(1, 90, R, "host:b"),
        ev(1, 100, W, "host:a"),
        ev(1, 110, N, "host:c"),
        ev(1, 120, RE, "host:c"),
        AlertEvent(1, T0, Transition.OTHER),
    ]
    slack = [SlackAlert(1, "1", 0), SlackAlert(1, "2", 3)]

    (cpu,) = build_stats(monitors, events, slack)

    assert (cpu.alerts, cpu.warnings, cpu.no_data, cpu.renotifies, cpu.recoveries) == (
        2,
        1,
        1,
        1,
        2,
    )
    assert (cpu.short_alerts, cpu.flaps) == (1, 0)
    assert cpu.groups == {"host:a", "host:b", "host:c"}
    assert cpu.notifications == 5
    assert cpu.score == 6
    assert cpu.first_seen == T0
    assert cpu.last_seen == T0 + timedelta(minutes=120)
    assert (cpu.slack_messages, cpu.slack_unanswered) == (2, 1)
    assert cpu.name == "CPU"
    assert cpu.tags == ("team:a",)


def test_unknown_monitor_takes_its_name_from_the_title() -> None:
    events = [
        AlertEvent(9, T0, A, "", "[P1] [Triggered on {host:a}] Old check"),
        AlertEvent(8, T0, A, "", "[Triggered"),
        AlertEvent(7, T0, A, "", ""),
    ]
    stats = {s.monitor_id: s for s in build_stats([], events)}
    assert stats[9].name == "Old check"
    assert stats[8].name == "[Triggered"
    assert stats[7].name == "(deleted monitor)"
    assert stats[9].hints[0].startswith("The monitor does not exist")


def test_known_only_drops_monitors_outside_the_list() -> None:
    events = [ev(1, 0, A), ev(2, 0, A)]
    slack = [SlackAlert(1, "1", 0), SlackAlert(2, "2", 0)]
    stats = build_stats([Monitor(1, "Listed")], events, slack, RankOptions(known_only=True))
    assert [(s.monitor_id, s.alerts, s.slack_messages) for s in stats] == [(1, 1, 1)]


def test_slack_only_monitor_is_kept_but_not_ranked() -> None:
    stats = build_stats([Monitor(3, "Slack only")], [], [SlackAlert(3, "1", 0)])
    assert stats[0].slack_messages == 1
    assert stats[0].unanswered_ratio == 1.0
    assert rank(stats) == []


def test_rank_orders_by_score_then_count_then_groups() -> None:
    def s(monitor_id: int, alerts: int, flaps: int = 0, groups: int = 0) -> MonitorStats:
        out = MonitorStats(monitor_id, f"m{monitor_id}", alerts=alerts, flaps=flaps)
        out.groups = {f"g{i}" for i in range(groups)}
        return out

    stats = [s(1, 5), s(2, 4, flaps=1), s(3, 5, groups=2), s(4, 9), s(5, 0)]
    assert [x.monitor_id for x in rank(stats, RankOptions(top=0))] == [4, 3, 1, 2]
    assert [x.monitor_id for x in rank(stats, RankOptions(top=2))] == [4, 3]
    assert [x.monitor_id for x in rank(stats, RankOptions(top=0, min_notifications=6))] == [4]


def _hints(**counts: int) -> list[str]:
    stats = MonitorStats(1, "m")
    for name, value in counts.items():
        setattr(stats, name, value)
    stats.warnings = stats.lone_warnings
    return hints(stats, deleted=False, flap_window=timedelta(minutes=30))


def test_hint_rules() -> None:
    assert "Flaps: fired again 4 times within 30 min" in _hints(alerts=6, flaps=4)[0]
    flapping = _hints(alerts=6, short_alerts=4, flaps=4)
    assert not any(h.startswith("Short alerts") for h in flapping)
    assert _hints(alerts=6, short_alerts=4)[0].startswith("Short alerts: 4 alerts ended")
    assert _hints(alerts=1, no_data=3)[0].startswith("Mostly no-data")
    assert _hints(alerts=1, lone_warnings=3)[0].startswith("Mostly warnings that never")
    assert _hints(alerts=2, renotifies=1)[0].startswith("Re-notifies")
    assert _hints(alerts=9)[0].startswith("High alert count")
    assert _hints(alerts=2)[0].startswith("Few alerts")
    assert _hints() == []


def test_hint_for_many_groups_and_no_replies() -> None:
    stats = MonitorStats(1, "m", alerts=12, slack_messages=4, slack_unanswered=4)
    stats.groups = {f"host:{i}" for i in range(12)}
    out = hints(stats, deleted=False, flap_window=timedelta(minutes=30))
    assert out == [
        "Alerts on 12 groups. Check the group-by; the threshold may fit some groups only.",
        "No one replied to 4 of 4 Slack alerts. Lower the priority, change who gets it, "
        "or delete it.",
    ]


def test_no_reply_hint_needs_three_messages() -> None:
    stats = MonitorStats(1, "m", alerts=2, slack_messages=2, slack_unanswered=2)
    out = hints(stats, deleted=False, flap_window=timedelta(minutes=30))
    assert not any("Slack" in h for h in out)
    assert MonitorStats(2, "n").unanswered_ratio is None
