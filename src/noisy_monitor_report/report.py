"""Write the ranked monitors as Markdown, JSON and a short Slack message."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from noisy_monitor_report.models import MonitorStats, Window

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class Report:
    window: Window
    generated_at: datetime
    site: str
    ranked: list[MonitorStats]
    monitors_total: int
    monitors_alerting: int
    notifications_total: int
    slack_used: bool

    def monitor_url(self, monitor_id: int) -> str:
        return f"https://app.{self.site}/monitors/{monitor_id}"

    @property
    def top_share(self) -> float:
        """Share of all notifications that come from the listed monitors."""
        if not self.notifications_total:
            return 0.0
        return sum(s.notifications for s in self.ranked) / self.notifications_total


def _day(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%d %H:%M UTC")


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def to_markdown(report: Report) -> str:
    w = report.window
    lines = [
        "# Noisy Datadog monitors",
        "",
        f"Window: {_day(w.start)} to {_day(w.end)} ({w.days:g} days). "
        f"Generated {_day(report.generated_at)}.",
        "",
        f"- Monitors: {report.monitors_total}",
        f"- Monitors that notified: {report.monitors_alerting}",
        f"- Notifications: {report.notifications_total}",
        f"- The {len(report.ranked)} monitors below sent {report.top_share:.0%} of them.",
        "",
    ]
    if not report.ranked:
        lines.append("No monitor notified in this window.")
        return "\n".join(lines) + "\n"

    slack_head = " Slack no reply |" if report.slack_used else ""
    slack_rule = "---:|" if report.slack_used else ""
    lines += [
        f"| # | Monitor | Score | Alert | Warn | No data | Re-notify | Recover | Flaps | Groups |"
        f"{slack_head}",
        f"|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|{slack_rule}",
    ]
    for i, s in enumerate(report.ranked, start=1):
        name = f"[{_cell(s.name)}]({report.monitor_url(s.monitor_id)})"
        slack = ""
        if report.slack_used:
            slack = f" {s.slack_unanswered}/{s.slack_messages} |" if s.slack_messages else " - |"
        lines.append(
            f"| {i} | {name} | {s.score} | {s.alerts} | {s.warnings} | {s.no_data} | "
            f"{s.renotifies} | {s.recoveries} | {s.flaps} | {len(s.groups)} |{slack}"
        )

    lines += ["", "## What to look at", ""]
    for i, s in enumerate(report.ranked, start=1):
        lines.append(f"{i}. **{s.name}** (`{s.monitor_id}`)")
        for hint in s.hints:
            lines.append(f"   - {hint}")
    lines += [
        "",
        "Score = alert + warn + no data + re-notify + flaps. A flap is an alert that recovered "
        "soon after it fired, on the same group.",
    ]
    return "\n".join(lines) + "\n"


def stats_to_dict(s: MonitorStats, report: Report) -> dict[str, Any]:
    return {
        "monitor_id": s.monitor_id,
        "name": s.name,
        "type": s.type,
        "tags": list(s.tags),
        "url": report.monitor_url(s.monitor_id),
        "score": s.score,
        "notifications": s.notifications,
        "alerts": s.alerts,
        "warnings": s.warnings,
        "no_data": s.no_data,
        "renotifies": s.renotifies,
        "recoveries": s.recoveries,
        "flaps": s.flaps,
        "groups": sorted(s.groups),
        "first_seen": s.first_seen.isoformat() if s.first_seen else None,
        "last_seen": s.last_seen.isoformat() if s.last_seen else None,
        "slack_messages": s.slack_messages,
        "slack_unanswered": s.slack_unanswered,
        "hints": list(s.hints),
    }


def to_json(report: Report) -> str:
    data = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": report.generated_at.isoformat(),
        "site": report.site,
        "window": {"start": report.window.start.isoformat(), "end": report.window.end.isoformat()},
        "summary": {
            "monitors_total": report.monitors_total,
            "monitors_alerting": report.monitors_alerting,
            "notifications_total": report.notifications_total,
            "listed": len(report.ranked),
        },
        "monitors": [stats_to_dict(s, report) for s in report.ranked],
    }
    return json.dumps(data, indent=2) + "\n"
