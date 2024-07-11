"""Build the Slack client."""

from __future__ import annotations

from slack_sdk import WebClient
from slack_sdk.http_retry.builtin_handlers import RateLimitErrorRetryHandler


def make_web_client(token: str) -> WebClient:
    client = WebClient(token=token)
    # Reading a busy alert channel hits the history rate limit; wait and retry instead of failing
    client.retry_handlers.append(RateLimitErrorRetryHandler(max_retry_count=5))
    return client
