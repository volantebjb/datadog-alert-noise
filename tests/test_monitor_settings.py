from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from noisy_monitor_report.cli import run
from noisy_monitor_report.models import AlertEvent, Monitor, Transition
from noisy_monitor_report.monitor_settings import fires_on_one_event, settings_hints, window_minutes
from noisy_monitor_report.ranking import build_stats

EXAMPLES = Path(__file__).parent.parent / "docs" / "examples"
QUIET = Monitor(
    1,
    "error rate",
    "query alert",
    query="sum(last_10m):a / b * 100 > 5",
    message="Runbook: https://wiki.example.com/r",
    critical_recovery=2.0,
)


@pytest.mark.parametrize(
    ("query", "minutes"),
    [
        ("sum(last_1m):x > 0", 1),
        ("avg(last_15m):x > 1", 15),
        ("avg(last_2h):x > 1", 120),
        ("avg(last_1d):x > 1", 1440),
        ("avg(last_1w):x > 1", 10080),
        ('burn_rate("abc").over("7d") > 2', None),
    ],
)
def test_window_minutes(query: str, minutes: int | None) -> None:
    assert window_minutes(query) == minutes


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("sum(last_5m):x > 0", True),
        ("sum(last_5m):sum:errors{*}.as_count() >= 1", True),
        ("avg(last_5m):avg:disk.in_use{*} >= 1", False),
        ("avg(last_15m):avg:disk.in_use{*} >= 0.85", False),
        ("sum(last_5m):x > 0.5", False),
        ("sum(last_5m):sum:errors{*}.as_count() >= 2", False),
        ("sum(last_5m):x < 0", False),
    ],
)
def test_fires_on_one_event(query: str, expected: bool) -> None:
    assert fires_on_one_event(query) is expected


def test_a_good_monitor_gets_no_hint() -> None:
    assert settings_hints(QUIET) == []


def test_each_rule() -> None:
    noisy = Monitor(
        2,
        "errors",
        "metric alert",
        query="sum(last_1m):errors > 0",
        message="errors! @slack-alerts",
        renotify_minutes=10,
    )
    out = settings_hints(noisy)
    assert len(out) == 5
    assert out[0].startswith("Setting: looks at the last 1 min only")
    assert out[1].startswith("Setting: one event fires it")
    assert out[2].startswith("Setting: no recovery threshold")
    assert out[3].startswith("Setting: re-notifies every 10 min")
    assert out[4].startswith("Setting: the message has no link")


def test_threshold_rules_skip_other_monitor_types() -> None:
    check = Monitor(3, "heartbeat", "service check", query='"app.ok".over("*").last(2)')
    assert settings_hints(check) == [
        "Setting: the message has no link. Add the runbook and a dashboard link."
    ]


def test_a_monitor_with_no_query_gets_no_hint() -> None:
    assert settings_hints(Monitor(4, "made up", "metric alert")) == []


def test_build_stats_adds_the_setting_hints_after_the_alert_hints() -> None:
    noisy = Monitor(5, "errors", "query alert", query="sum(last_1m):errors > 0")
    event = AlertEvent(5, datetime(2024, 5, 13, tzinfo=UTC), Transition.ALERT)
    stats = build_stats([noisy], [event])
    assert stats[0].hints[0].startswith("Few alerts")
    assert stats[0].hints[1].startswith("Setting: looks at the last 1 min only")


def test_check_the_two_examples(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--check", str(EXAMPLES / "noisy-monitor.json")]) == 0
    noisy = capsys.readouterr().out
    assert noisy.startswith("orders-api errors (dev)\n")
    assert noisy.count("- Setting:") == 5

    assert run(["--check", str(EXAMPLES / "better-monitor.json")]) == 0
    assert "- No noisy setting found." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "cannot read"), ("{not json", "cannot read"), ("[1, 2]", "is not one monitor")],
)
def test_check_refuses_a_bad_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], content: str | None, message: str
) -> None:
    path = tmp_path / "monitor.json"
    if content is not None:
        path.write_text(content, encoding="utf-8")
    assert run(["--check", str(path)]) == 2
    assert message in capsys.readouterr().err


def test_check_names_the_file_when_the_monitor_has_no_name(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "monitor.json"
    path.write_text('{"type": "query alert", "query": "sum(last_10m):x > 5"}', encoding="utf-8")
    assert run(["--check", str(path)]) == 0
    assert capsys.readouterr().out.startswith(f"{path}\n")
