"""Fakes for the Datadog HTTP layer and the Slack client. No test opens a network connection."""

from __future__ import annotations

import json
import socket
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from datadog_api_client import ApiClient, Configuration
from noisy_monitor_report.models import Window
from slack_sdk.errors import SlackApiError

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail any test that tries to open a socket."""

    def refuse(*_args: Any, **_kwargs: Any) -> None:
        raise AssertionError("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


@pytest.fixture()
def window() -> Window:
    return Window(
        start=datetime(2024, 5, 6, tzinfo=UTC),
        end=datetime(2024, 5, 13, tzinfo=UTC),
    )


class FakeHttpResponse:
    def __init__(self, payload: Any, status: int = 200) -> None:
        self.status = status
        self.reason = "OK"
        self.data = json.dumps(payload).encode("utf-8")
        self.headers = {"Content-Type": "application/json; charset=utf-8"}


class FakeRest:
    """Stands in for the client's REST layer. `routes` maps a URL path to a reply function."""

    def __init__(self, routes: dict[str, Callable[[dict[str, Any]], Any]]) -> None:
        self.routes = routes
        self.calls: list[dict[str, Any]] = []

    def request(
        self,
        method: str,
        url: str,
        query_params: Any = None,
        **kwargs: Any,
    ) -> FakeHttpResponse:
        body = kwargs.get("body")
        if isinstance(body, str | bytes):
            body = json.loads(body)
        call = {"method": method, "url": url, "query": dict(query_params or []), "body": body}
        self.calls.append(call)
        for path, reply in self.routes.items():
            if url.endswith(path):
                return FakeHttpResponse(reply(call))
        raise AssertionError(f"no fake route for {method} {url}")

    def close(self) -> None:
        return None


@pytest.fixture()
def fake_datadog() -> tuple[ApiClient, FakeRest]:
    """A real ApiClient whose HTTP calls go to recorded-style JSON files."""
    pages = {None: load("dd_events_page1.json"), "cursor-page-2": load("dd_events_page2.json")}

    def events(call: dict[str, Any]) -> Any:
        return pages[call["body"]["page"].get("cursor")]

    rest = FakeRest(
        {"/api/v1/monitor": lambda _call: load("dd_monitors.json"), "/api/v2/events/search": events}
    )
    configuration = Configuration()
    configuration.api_key["apiKeyAuth"] = "test-api-key"
    configuration.api_key["appKeyAuth"] = "test-app-key"
    client = ApiClient(configuration)
    client.rest_client = rest
    return client, rest


class FakeSlack:
    """The two read methods and the post method of slack_sdk.WebClient, with canned pages."""

    def __init__(
        self,
        history_pages: list[dict[str, Any]] | None = None,
        replies: dict[str, dict[str, Any]] | None = None,
        error: str | None = None,
    ) -> None:
        self.history_pages = history_pages or [load("slack_history.json")]
        self.replies = replies or {"1715050800.000100": load("slack_replies.json")}
        self.error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def _fail_if_asked(self) -> None:
        if self.error:
            raise SlackApiError("failed", {"ok": False, "error": self.error})

    def conversations_history(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("conversations_history", kwargs))
        self._fail_if_asked()
        index = int(kwargs.get("cursor") or 0)
        return self.history_pages[index]

    def conversations_replies(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(("conversations_replies", kwargs))
        self._fail_if_asked()
        return self.replies[kwargs["ts"]]

    def chat_postMessage(self, **kwargs: Any) -> dict[str, Any]:  # noqa: N802 - slack_sdk name
        self.calls.append(("chat_postMessage", kwargs))
        self._fail_if_asked()
        return {"ok": True}
