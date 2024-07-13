"""Settings from environment variables. Secrets come only from the environment, never from flags."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass


class ConfigError(ValueError):
    """A required setting is missing or wrong."""


@dataclass(frozen=True)
class Settings:
    dd_api_key: str | None
    dd_app_key: str | None
    dd_site: str
    slack_token: str | None
    slack_alert_channel: str | None
    slack_alert_bot_id: str | None
    slack_report_channel: str | None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env

        def get(name: str) -> str | None:
            value = e.get(name, "").strip()
            return value or None

        return cls(
            dd_api_key=get("DD_API_KEY"),
            dd_app_key=get("DD_APP_KEY"),
            dd_site=get("DD_SITE") or "datadoghq.com",
            slack_token=get("SLACK_BOT_TOKEN"),
            slack_alert_channel=get("SLACK_ALERT_CHANNEL"),
            slack_alert_bot_id=get("SLACK_ALERT_BOT_ID"),
            slack_report_channel=get("SLACK_REPORT_CHANNEL"),
        )

    def require_datadog(self) -> tuple[str, str]:
        if not self.dd_api_key or not self.dd_app_key:
            names = (("DD_API_KEY", self.dd_api_key), ("DD_APP_KEY", self.dd_app_key))
            missing = [name for name, value in names if not value]
            raise ConfigError(f"Set {' and '.join(missing)} (or run with --demo).")
        return self.dd_api_key, self.dd_app_key

    def require_slack_post(self) -> tuple[str, str]:
        if not self.slack_token or not self.slack_report_channel:
            raise ConfigError("--post-slack needs SLACK_BOT_TOKEN and SLACK_REPORT_CHANNEL.")
        return self.slack_token, self.slack_report_channel

    @property
    def reads_slack(self) -> bool:
        return bool(self.slack_alert_channel)

    def require_slack_read(self) -> tuple[str, str]:
        if not self.slack_token or not self.slack_alert_channel:
            raise ConfigError("SLACK_ALERT_CHANNEL needs SLACK_BOT_TOKEN too.")
        return self.slack_token, self.slack_alert_channel
