from __future__ import annotations

from typing import Any

import pytest
from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import SlackAlert, Window
from noisy_monitor_report.slack_client import make_web_client, post_message
from noisy_monitor_report.slack_source import SlackSource, monitor_id_of
from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

from .conftest import FakeSlack, load


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ({"text": "<https://app.datadoghq.com/monitors/42?group=a|CPU>"}, 42),
        ({"attachments": [{"title_link": "https://app.datadoghq.eu/monitors/7"}]}, 7),
        ({"blocks": [{"text": {"text": "see /monitors/99"}}]}, 99),
        ({"text": "no link here"}, None),
    ],
)
def test_monitor_id_of(message: dict[str, Any], expected: int | None) -> None:
    assert monitor_id_of(message) == expected


def test_alerts_from_recorded_channel(window: Window) -> None:
    slack = FakeSlack()
    alerts = list(SlackSource(slack, "C0ALERTS").alerts(window))

    assert alerts == [
        # One person replied in the thread. The bot's own "Recovered" reply does not count
        SlackAlert(monitor_id=1001, ts="1715050800.000100", human_replies=1),
        SlackAlert(monitor_id=1002, ts="1715166000.000300", human_replies=0),
        SlackAlert(monitor_id=1002, ts="1715167000.000400", human_replies=0),
    ]
    name, kwargs = slack.calls[0]
    assert name == "conversations_history"
    assert kwargs["channel"] == "C0ALERTS"
    assert kwargs["oldest"] == f"{window.start.timestamp():.6f}"
    assert kwargs["latest"] == f"{window.end.timestamp():.6f}"
    assert kwargs["limit"] == 200
    assert slack.calls[1] == (
        "conversations_replies",
        {"channel": "C0ALERTS", "ts": "1715050800.000100", "limit": 200},
    )


def test_bot_id_keeps_only_the_datadog_bot(window: Window) -> None:
    alerts = list(SlackSource(FakeSlack(), "C0ALERTS", bot_id="B0DATADOG").alerts(window))
    assert [a.ts for a in alerts] == ["1715050800.000100", "1715166000.000300"]


def test_history_pages_follow_the_cursor(window: Window) -> None:
    first = {
        "messages": [{"ts": "1.0", "text": "/monitors/5"}],
        "response_metadata": {"next_cursor": "1"},
    }
    second = {"messages": [{"ts": "2.0", "text": "/monitors/6"}], "response_metadata": {}}
    slack = FakeSlack(history_pages=[first, second])

    alerts = list(SlackSource(slack, "C1").alerts(window))

    assert [a.monitor_id for a in alerts] == [5, 6]
    assert slack.calls[1][1]["cursor"] == "1"


def test_slack_errors_become_source_errors(window: Window) -> None:
    with pytest.raises(SourceError, match="not_in_channel"):
        list(SlackSource(FakeSlack(error="not_in_channel"), "C1").alerts(window))


def test_post_message_sends_plain_text() -> None:
    slack = FakeSlack()
    post_message(slack, "C0REPORT", "hello")
    assert slack.calls == [
        (
            "chat_postMessage",
            {"channel": "C0REPORT", "text": "hello", "unfurl_links": False, "unfurl_media": False},
        )
    ]


def test_post_message_error() -> None:
    with pytest.raises(SourceError, match="channel_not_found"):
        post_message(FakeSlack(error="channel_not_found"), "C0REPORT", "hello")


def test_web_client_retries_on_rate_limit() -> None:
    client = make_web_client("xoxb-test-token")
    assert any(isinstance(h, RateLimitErrorRetryHandler) for h in client.retry_handlers)


def test_fixture_has_the_shape_slack_returns() -> None:
    history = load("slack_history.json")
    assert history["ok"] is True
    assert "next_cursor" in history["response_metadata"]
