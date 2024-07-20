from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from datadog_api_client import ApiClient
from datadog_api_client.exceptions import ApiAttributeError, ApiException
from noisy_monitor_report import datadog_source
from noisy_monitor_report.datadog_source import (
    DatadogSource,
    classify,
    event_to_alert,
    make_api_client,
)
from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import Monitor, Transition, Window

from .conftest import FakeRest


@pytest.mark.parametrize(
    ("title", "status", "expected"),
    [
        ("[Triggered on {host:a}] CPU high", None, Transition.ALERT),
        ("[P1] [Triggered] CPU high", "error", Transition.ALERT),
        ("[Re-Triggered on {host:a}] CPU high", None, Transition.RENOTIFY),
        ("[Warn on {host:a}] CPU high", None, Transition.WARN),
        ("[Warning] CPU high", None, Transition.WARN),
        ("[No Data on {host:a}] CPU high", None, Transition.NO_DATA),
        ("[Re-No Data] CPU high", None, Transition.RENOTIFY),
        ("[Recovered on {host:a}] CPU high", None, Transition.RECOVER),
        ("[recovered] lower case title", None, Transition.RECOVER),
        ("CPU high", "error", Transition.ALERT),
        ("CPU high", "warn", Transition.WARN),
        ("CPU high", "OK", Transition.RECOVER),
        ("CPU high", "info", Transition.OTHER),
        ("CPU high", None, Transition.OTHER),
    ],
)
def test_classify(title: str, status: str | None, expected: Transition) -> None:
    assert classify(title, status) is expected


def test_event_to_alert_reads_a_plain_dict() -> None:
    event = {
        "attributes": {
            "attributes": {
                "monitor": {"id": 7},
                "title": "[Triggered] X",
                "timestamp": 1715050800000,
                "monitor_groups": ["b:2", "a:1"],
            }
        }
    }
    alert = event_to_alert(event)
    assert alert is not None
    assert alert.monitor_id == 7
    assert alert.timestamp == datetime(2024, 5, 7, 3, 0, tzinfo=UTC)
    assert alert.group == "a:1,b:2"
    assert alert.transition is Transition.ALERT


@pytest.mark.parametrize(
    "event",
    [
        {},
        {"attributes": {}},
        {"attributes": {"attributes": {"title": "Deploy"}}},
        {"attributes": {"attributes": {"monitor_id": 3, "title": "[Triggered] X"}}},
    ],
)
def test_event_to_alert_skips_events_it_cannot_use(event: dict[str, Any]) -> None:
    assert event_to_alert(event) is None


def test_monitors_from_recorded_response(fake_datadog: tuple[ApiClient, FakeRest]) -> None:
    client, rest = fake_datadog
    monitors = DatadogSource.from_client(client).monitors(monitor_tags="team:web")

    assert monitors == [
        Monitor(
            id=1001,
            name="CPU above 90% on web hosts",
            type="metric alert",
            query="avg(last_5m):avg:system.cpu.user{role:web} by {host} > 90",
            tags=("team:web", "env:prod"),
            priority=3,
            message="CPU is high. @slack-alerts",
            critical_recovery=80.0,
            renotify_minutes=30,
        ),
        Monitor(
            id=1002,
            name="Disk used above 85%",
            type="metric alert",
            query="avg(last_15m):avg:system.disk.in_use{*} by {host,device} > 0.85",
            message="Disk is filling up.",
        ),
    ]
    assert rest.calls[0]["method"] == "GET"
    assert rest.calls[0]["query"]["monitor_tags"] == "team:web"
    assert rest.calls[0]["query"]["page_size"] == 1000


def test_alert_events_follow_the_cursor(
    fake_datadog: tuple[ApiClient, FakeRest],
    window: Window,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The client asks for the next page only when a page is full, so make a page hold two events
    monkeypatch.setattr(datadog_source, "EVENTS_PAGE_SIZE", 2)
    client, rest = fake_datadog

    alerts = list(DatadogSource.from_client(client).alert_events(window, "source:alert"))

    assert [(a.monitor_id, a.transition) for a in alerts] == [
        (1001, Transition.ALERT),
        (1001, Transition.RECOVER),
        (1002, Transition.WARN),
    ]
    assert alerts[0].group == "host:web-1"
    assert alerts[0].timestamp == datetime(2024, 5, 7, 3, 0, tzinfo=UTC)
    assert alerts[2].group == "device:/data,host:db-1"

    first, second = (c["body"] for c in rest.calls)
    assert first["filter"] == {
        "query": "source:alert",
        "from": "2024-05-06T00:00:00Z",
        "to": "2024-05-13T00:00:00Z",
    }
    assert first["sort"] == "timestamp"
    assert first["page"] == {"limit": 2}
    assert second["page"] == {"limit": 2, "cursor": "cursor-page-2"}


def _failing_rest(status: int, reason: str) -> FakeRest:
    def fail(_call: dict[str, Any]) -> Any:
        raise ApiException(status=status, reason=reason)

    return FakeRest({"/api/v1/monitor": fail, "/api/v2/events/search": fail})


def test_api_errors_become_source_errors(
    fake_datadog: tuple[ApiClient, FakeRest], window: Window
) -> None:
    client, _ = fake_datadog
    client.rest_client = _failing_rest(403, "Forbidden")
    source = DatadogSource.from_client(client)

    with pytest.raises(SourceError, match="monitors API: 403 Forbidden"):
        source.monitors()
    with pytest.raises(SourceError, match="events API: 403 Forbidden"):
        list(source.alert_events(window, "source:alert"))


def test_other_attribute_errors_are_not_hidden(window: Window) -> None:
    class BrokenEvents:
        def search_events_with_pagination(self, **_kwargs: Any) -> Any:
            raise ApiAttributeError("EventResponse has no attribute 'data'", None)

    source = DatadogSource(monitors_api=Any, events_api=BrokenEvents())  # type: ignore[arg-type]
    with pytest.raises(ApiAttributeError, match="'data'"):
        list(source.alert_events(window, "source:alert"))


def test_make_api_client_uses_the_site_and_keys() -> None:
    client = make_api_client("api", "app", "datadoghq.eu")
    config = client.configuration
    assert config.api_key["apiKeyAuth"] == "api"
    assert config.api_key["appKeyAuth"] == "app"
    assert config.server_variables["site"] == "datadoghq.eu"
    assert config.enable_retry is True
