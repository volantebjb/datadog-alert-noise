from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from noisy_monitor_report.models import MonitorStats, Window
from noisy_monitor_report.report import Report, to_json, to_markdown, to_slack_text, web_url


def make_report(window: Window, ranked: list[MonitorStats], slack_used: bool = True) -> Report:
    return Report(
        window=window,
        generated_at=datetime(2024, 5, 13, 9, 30, tzinfo=UTC),
        site="datadoghq.eu",
        ranked=ranked,
        monitors_total=10,
        monitors_alerting=3,
        notifications_total=sum(s.notifications for s in ranked) + 4,
        slack_used=slack_used,
    )


def noisy() -> list[MonitorStats]:
    a = MonitorStats(
        1001,
        "CPU | web <prod> & co",
        "metric alert",
        ("team:web",),
        alerts=6,
        recoveries=6,
        short_alerts=4,
        flaps=4,
        slack_messages=6,
        slack_unanswered=6,
        first_seen=datetime(2024, 5, 7, tzinfo=UTC),
        last_seen=datetime(2024, 5, 8, tzinfo=UTC),
    )
    a.groups = {"host:b", "host:a"}
    a.hints = ["Flaps a lot."]
    b = MonitorStats(1002, "Disk", alerts=1)
    return [a, b]


def test_markdown_table_and_hints(window: Window) -> None:
    md = to_markdown(make_report(window, noisy()))

    assert md.startswith("# Noisy Datadog monitors\n")
    assert "Window: 2024-05-06 00:00 UTC to 2024-05-13 00:00 UTC (7 days)." in md
    assert "- The 2 monitors below sent 64% of them." in md
    assert (
        "| 1 | [CPU \\| web <prod> & co](https://app.datadoghq.eu/monitors/1001) | 10 | 6 | 0 | 0 "
        "| 0 | 6 | 4 | 4 | 2 | 6/6 |"
    ) in md
    assert "| 2 | [Disk](https://app.datadoghq.eu/monitors/1002) | 1 | 1 |" in md
    assert md.rstrip().endswith("counted per group.")
    assert "Deleted monitors" not in md
    assert "   - Flaps a lot." in md
    assert (
        "| 2 | [Disk](https://app.datadoghq.eu/monitors/1002) | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 "
        "| - |" in md
    )


def test_markdown_without_slack_has_no_slack_column(window: Window) -> None:
    md = to_markdown(make_report(window, noisy(), slack_used=False))
    assert "Slack no reply" not in md


def test_markdown_when_nothing_alerted(window: Window) -> None:
    report = make_report(window, [])
    report = replace(report, notifications_total=0)
    md = to_markdown(report)
    assert md.endswith("No monitor notified in this window.\n")
    assert report.top_share == 0.0


def test_json_report(window: Window) -> None:
    data = json.loads(to_json(make_report(window, noisy())))

    assert data["schema_version"] == 1
    assert data["site"] == "datadoghq.eu"
    assert data["window"] == {
        "start": "2024-05-06T00:00:00+00:00",
        "end": "2024-05-13T00:00:00+00:00",
    }
    assert data["summary"] == {
        "monitors_total": 10,
        "monitors_alerting": 3,
        "monitors_deleted": 0,
        "notifications_total": 11,
        "listed": 2,
    }
    first = data["monitors"][0]
    assert first["groups"] == ["host:a", "host:b"]
    assert first["url"] == "https://app.datadoghq.eu/monitors/1001"
    assert first["score"] == 10
    assert first["first_seen"] == "2024-05-07T00:00:00+00:00"
    assert data["monitors"][1]["last_seen"] is None


def test_deleted_monitors_get_their_own_line(window: Window) -> None:
    md = to_markdown(replace(make_report(window, noisy()), monitors_deleted=2))
    assert "- Deleted monitors that still have alerts in the window: 2" in md


@pytest.mark.parametrize(
    ("site", "url"),
    [
        ("datadoghq.com", "https://app.datadoghq.com"),
        ("datadoghq.eu", "https://app.datadoghq.eu"),
        ("ddog-gov.com", "https://app.ddog-gov.com"),
        ("us5.datadoghq.com", "https://us5.datadoghq.com"),
        ("ap1.datadoghq.com", "https://ap1.datadoghq.com"),
    ],
)
def test_web_url_per_site(site: str, url: str) -> None:
    assert web_url(site) == url


def test_slack_text_escapes_and_limits(window: Window) -> None:
    text = to_slack_text(make_report(window, noisy()), limit=1)
    lines = text.splitlines()

    assert lines[0] == "*Noisy Datadog monitors, 2024-05-06 to 2024-05-13*"
    assert lines[1] == "11 notifications from 3 monitors. Top 1:"
    assert lines[2] == (
        "1. <https://app.datadoghq.eu/monitors/1001|CPU | web &lt;prod&gt; &amp; co>: "
        "6 notifications, 4 flaps. _Flaps a lot._"
    )
    assert len(lines) == 3


def test_slack_text_singular_and_empty(window: Window) -> None:
    one = to_slack_text(make_report(window, noisy()[1:]))
    assert "1 notification, 0 flaps." in one
    assert to_slack_text(make_report(window, [])).endswith("No monitor notified in this window.")
