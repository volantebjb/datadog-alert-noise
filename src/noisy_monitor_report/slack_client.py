"""Build the Slack client and post the summary."""

from __future__ import annotations

from typing import Any

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError
from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler

from noisy_monitor_report.errors import SourceError


def make_web_client(token: str) -> WebClient:
    client = WebClient(token=token)
    # Reading a busy alert channel hits the history rate limit; wait and retry instead of failing
    client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=5))
    return client


def post_message(client: Any, channel: str, text: str) -> None:
    """`client` is a slack_sdk WebClient, or a fake with the same `chat_postMessage`."""
    try:
        client.chat_postMessage(channel=channel, text=text, unfurl_links=False, unfurl_media=False)
    except SlackApiError as e:
        raise SourceError(f"Slack API: {e.response.get('error', e)}") from e
