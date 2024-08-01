"""Plain data types shared by the sources, the ranking and the report."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class Transition(StrEnum):
    """What a monitor alert event says happened."""

    ALERT = "alert"
    WARN = "warn"
    NO_DATA = "no_data"
    RECOVER = "recover"
    RENOTIFY = "renotify"
    OTHER = "other"


NOISY_TRANSITIONS = frozenset({Transition.ALERT, Transition.WARN, Transition.NO_DATA})


@dataclass(frozen=True)
class Monitor:
    id: int
    name: str
    type: str = ""
    query: str = ""
    tags: tuple[str, ...] = ()
    priority: int | None = None
    message: str = ""
    critical_recovery: float | None = None
    renotify_minutes: int | None = None


@dataclass(frozen=True)
class AlertEvent:
    monitor_id: int
    timestamp: datetime
    transition: Transition
    group: str = ""
    title: str = ""


@dataclass(frozen=True)
class SlackAlert:
    """One alert message that Datadog posted in a Slack channel."""

    monitor_id: int
    ts: str
    human_replies: int


@dataclass
class MonitorStats:
    monitor_id: int
    name: str
    type: str = ""
    tags: tuple[str, ...] = ()
    alerts: int = 0
    warnings: int = 0
    no_data: int = 0
    recoveries: int = 0
    renotifies: int = 0
    # Alerts that ended by themselves soon after they opened
    short_alerts: int = 0
    # Alerts that opened again soon after a recovery
    flaps: int = 0
    # Warnings that recovered and never became an alert
    lone_warnings: int = 0
    # The monitor is in the alert events but not in the monitor list any more
    deleted: bool = False
    groups: set[str] = field(default_factory=set)
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    slack_messages: int = 0
    slack_unanswered: int = 0
    hints: list[str] = field(default_factory=list)

    @property
    def notifications(self) -> int:
        """Events that page or ping someone: alert, warn, no data and re-notify."""
        return self.alerts + self.warnings + self.no_data + self.renotifies

    @property
    def score(self) -> int:
        """Rank key. A short alert counts twice: it pages, then it ends with no action taken."""
        return self.notifications + self.short_alerts

    @property
    def unanswered_ratio(self) -> float | None:
        if self.slack_messages == 0:
            return None
        return self.slack_unanswered / self.slack_messages


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime

    @property
    def days(self) -> float:
        return (self.end - self.start).total_seconds() / 86400
