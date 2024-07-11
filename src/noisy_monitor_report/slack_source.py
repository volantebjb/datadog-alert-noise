"""Read the alert messages that Datadog posted in a Slack channel, and their threads."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator, Mapping
from typing import Any

from slack_sdk.errors import SlackApiError

from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import SlackAlert, Window

# Datadog links every alert message to its monitor, for example
# https://app.datadoghq.com/monitors/12345?group=host%3Aweb-1
_MONITOR_LINK = re.compile(r"/monitors/(\d+)")
PAGE_SIZE = 200


def monitor_id_of(message: Mapping[str, Any]) -> int | None:
    """Find the monitor link in the text, the attachments or the blocks of a message."""
    match = _MONITOR_LINK.search(json.dumps(message))
    return int(match.group(1)) if match else None


def _is_human(message: Mapping[str, Any]) -> bool:
    return bool(message.get("user")) and not message.get("bot_id") and not message.get("subtype")


def _pages(call: Any, **kwargs: Any) -> Iterator[Mapping[str, Any]]:
    cursor = None
    while True:
        extra: dict[str, Any] = {"cursor": cursor} if cursor else {}
        try:
            response = call(**kwargs, limit=PAGE_SIZE, **extra)
        except SlackApiError as e:
            raise SourceError(f"Slack API: {e.response.get('error', e)}") from e
        yield response
        cursor = (response.get("response_metadata") or {}).get("next_cursor")
        if not cursor:
            return


class SlackSource:
    def __init__(self, client: Any, channel: str, bot_id: str | None = None) -> None:
        """`client` is a slack_sdk WebClient, or a fake with the same two conversations methods."""
        self._client = client
        self._channel = channel
        self._bot_id = bot_id

    def alerts(self, window: Window) -> Iterator[SlackAlert]:
        pages = _pages(
            self._client.conversations_history,
            channel=self._channel,
            oldest=f"{window.start.timestamp():.6f}",
            latest=f"{window.end.timestamp():.6f}",
            inclusive=True,
        )
        for page in pages:
            for message in page.get("messages") or []:
                if self._bot_id and message.get("bot_id") != self._bot_id:
                    continue
                monitor_id = monitor_id_of(message)
                if monitor_id is None:
                    continue
                yield SlackAlert(
                    monitor_id=monitor_id,
                    ts=str(message.get("ts", "")),
                    human_replies=self._human_replies(message),
                )

    def _human_replies(self, message: Mapping[str, Any]) -> int:
        """Count thread replies by people. A bot reply (re-notify, recovery) is not an answer."""
        if not message.get("reply_count"):
            return 0
        count = 0
        for page in _pages(
            self._client.conversations_replies, channel=self._channel, ts=message["ts"]
        ):
            for reply in page.get("messages") or []:
                if reply.get("ts") == message["ts"]:
                    continue
                if _is_human(reply):
                    count += 1
        return count
