"""Read monitors and their alert events from the Datadog API."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any

from datadog_api_client import ApiClient, Configuration
from datadog_api_client.exceptions import ApiAttributeError, ApiException
from datadog_api_client.v1.api.monitors_api import MonitorsApi
from datadog_api_client.v2.api.events_api import EventsApi
from datadog_api_client.v2.model.events_list_request import EventsListRequest
from datadog_api_client.v2.model.events_query_filter import EventsQueryFilter
from datadog_api_client.v2.model.events_request_page import EventsRequestPage
from datadog_api_client.v2.model.events_sort import EventsSort

from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import AlertEvent, Monitor, Transition, Window

# The Events API returns at most 1000 events per page
EVENTS_PAGE_SIZE = 1000
MONITORS_PAGE_SIZE = 1000

# Datadog starts a monitor alert title with the transition in brackets, for example
# "[Triggered on {host:web-1}] CPU high", "[P2] [Re-Triggered] CPU high" or "[Recovered] CPU high".
_TITLE_TRANSITION = re.compile(
    r"\[(?P<re>Re-)?(?P<kind>Triggered|Warn(?:ing)?|No Data|Recovered)\b", re.IGNORECASE
)
_TITLE_KIND = {
    "warn": Transition.WARN,
    "warning": Transition.WARN,
    "no data": Transition.NO_DATA,
}
_STATUS_TRANSITION = {
    "error": Transition.ALERT,
    "failure": Transition.ALERT,
    "warn": Transition.WARN,
    "warning": Transition.WARN,
    "ok": Transition.RECOVER,
    "success": Transition.RECOVER,
}


def make_api_client(api_key: str, app_key: str, site: str) -> ApiClient:
    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = api_key
    configuration.api_key["appKeyAuth"] = app_key
    configuration.server_variables["site"] = site
    # Retry on 429 and 5xx with the client's own back-off, so a large window does not fail
    # on the rate limit of the events search.
    configuration.enable_retry = True
    configuration.max_retries = 5
    return ApiClient(configuration)


def classify(title: str, status: str | None) -> Transition:
    """Find the transition from the title; fall back to the event status."""
    match = _TITLE_TRANSITION.search(title)
    if not match:
        return _STATUS_TRANSITION.get((status or "").lower(), Transition.OTHER)
    kind = match.group("kind").lower()
    if kind == "recovered":
        return Transition.RECOVER
    if match.group("re"):
        return Transition.RENOTIFY
    return _TITLE_KIND.get(kind, Transition.ALERT)


def _text(value: Any) -> str:
    """Datadog enums are model objects with a `.value`; plain values pass through."""
    if value is None:
        return ""
    return str(getattr(value, "value", value))


def _get(obj: Any, name: str) -> Any:
    """Read an optional field of a client model or a dict. An unset model field reads as None."""
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def event_to_alert(event: Any) -> AlertEvent | None:
    """Turn one Events API v2 item into an AlertEvent. Returns None for a non-monitor event."""
    outer = _get(event, "attributes")
    if outer is None:
        return None
    inner = _get(outer, "attributes")
    if inner is None:
        return None
    monitor_id = _get(inner, "monitor_id")
    if monitor_id is None:
        monitor_id = _get(_get(inner, "monitor"), "id")
    if monitor_id is None:
        return None

    title = _text(_get(inner, "title")) or _text(_get(outer, "title"))
    timestamp = _get(outer, "timestamp")
    if not isinstance(timestamp, datetime):
        millis = _get(inner, "timestamp")
        if millis is None:
            return None
        timestamp = datetime.fromtimestamp(int(millis) / 1000, tz=UTC)
    groups = _get(inner, "monitor_groups") or []
    return AlertEvent(
        monitor_id=int(monitor_id),
        timestamp=timestamp,
        transition=classify(title, _text(_get(inner, "status")) or None),
        group=",".join(sorted(str(g) for g in groups)),
        title=title,
    )


def monitor_from_api(item: Any) -> Monitor:
    priority = _get(item, "priority")
    options = _get(item, "options")
    thresholds = _get(options, "thresholds") if options is not None else None
    recovery = _get(thresholds, "critical_recovery") if thresholds is not None else None
    renotify = _get(options, "renotify_interval") if options is not None else None
    return Monitor(
        id=int(_get(item, "id")),
        name=_text(_get(item, "name")),
        type=_text(_get(item, "type")),
        query=_text(_get(item, "query")),
        tags=tuple(_get(item, "tags") or ()),
        priority=int(priority) if priority is not None else None,
        message=_text(_get(item, "message")),
        critical_recovery=float(recovery) if recovery is not None else None,
        renotify_minutes=int(renotify) if renotify is not None else None,
    )


class DatadogSource:
    """Reads Datadog. Takes the API objects so a test can give it a client with a fake transport."""

    def __init__(self, monitors_api: MonitorsApi, events_api: EventsApi) -> None:
        self._monitors_api = monitors_api
        self._events_api = events_api

    @classmethod
    def from_client(cls, client: ApiClient) -> DatadogSource:
        return cls(MonitorsApi(client), EventsApi(client))

    def monitors(self, monitor_tags: str | None = None) -> list[Monitor]:
        kwargs: dict[str, Any] = {"page_size": MONITORS_PAGE_SIZE}
        if monitor_tags:
            kwargs["monitor_tags"] = monitor_tags
        try:
            return [
                monitor_from_api(m)
                for m in self._monitors_api.list_monitors_with_pagination(**kwargs)
            ]
        except ApiException as e:
            raise SourceError(f"Datadog monitors API: {e.status} {e.reason}") from e

    def alert_events(self, window: Window, query: str) -> Iterator[AlertEvent]:
        body = EventsListRequest(
            filter=EventsQueryFilter(
                query=query,
                _from=_iso(window.start),
                to=_iso(window.end),
            ),
            page=EventsRequestPage(limit=EVENTS_PAGE_SIZE),
            sort=EventsSort.TIMESTAMP_ASCENDING,
        )
        try:
            yield from _alerts(self._events_api.search_events_with_pagination(body=body))
        except ApiAttributeError as e:
            # When the last page is exactly full, the client asks for the next cursor, and the
            # response has none. Every event was already returned, so this is the normal end.
            if "after" not in str(e):
                raise
        except ApiException as e:
            raise SourceError(f"Datadog events API: {e.status} {e.reason}") from e


def _alerts(items: Iterable[Any]) -> Iterator[AlertEvent]:
    for item in items:
        alert = event_to_alert(item)
        if alert is not None:
            yield alert


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
