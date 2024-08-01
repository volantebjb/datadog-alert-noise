"""Command line: build the report, write the files, and post to Slack when asked."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from noisy_monitor_report import __version__, demo
from noisy_monitor_report.config import ConfigError, Settings
from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import AlertEvent, Monitor, SlackAlert, Window
from noisy_monitor_report.monitor_settings import settings_hints
from noisy_monitor_report.ranking import RankOptions, build_stats, rank
from noisy_monitor_report.report import Report, to_json, to_markdown, to_slack_text

log = logging.getLogger("noisy_monitor_report")

DEFAULT_EVENT_QUERY = "source:alert"


@dataclass
class Sources:
    """Where the data comes from. The CLI fills it from the environment; a test fills it by hand."""

    monitors: Callable[[], list[Monitor]]
    events: Callable[[Window], list[AlertEvent]]
    slack_alerts: Callable[[Window], list[SlackAlert]] | None = None
    post_slack: Callable[[str], None] | None = None


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="noisy-monitor-report",
        description="Rank the Datadog monitors that sent the most alerts in a time window.",
        epilog="Secrets come from env vars: DD_API_KEY, DD_APP_KEY, SLACK_BOT_TOKEN. See README.",
    )
    p.add_argument("--days", type=float, default=7, help="window length in days (default 7)")
    p.add_argument(
        "--end",
        type=_parse_time,
        default=None,
        help="window end, ISO 8601 such as 2024-05-13T00:00:00Z (default: now)",
    )
    p.add_argument("--top", type=int, default=20, help="monitors to list, 0 = all (default 20)")
    p.add_argument("--min-notifications", type=int, default=1, help="hide quieter monitors")
    p.add_argument(
        "--flap-minutes",
        type=float,
        default=30,
        help="a recovery this soon after its alert is a flap (default 30)",
    )
    p.add_argument("--monitor-tags", help="only monitors with these tags, for example team:web")
    p.add_argument(
        "--event-query",
        default=DEFAULT_EVENT_QUERY,
        help=f"Events search query for monitor alerts (default {DEFAULT_EVENT_QUERY!r})",
    )
    p.add_argument("--out-dir", type=Path, default=Path("reports"), help="default ./reports")
    p.add_argument(
        "--format",
        choices=["all", "md", "json"],
        default="all",
        help="files to write (default all)",
    )
    p.add_argument("--stdout", action="store_true", help="also print the Markdown report")
    p.add_argument("--post-slack", action="store_true", help="post a short summary to Slack")
    p.add_argument("--demo", action="store_true", help="use made-up data; needs no keys")
    p.add_argument(
        "--check",
        type=Path,
        metavar="FILE",
        help="print the noisy settings of one monitor JSON file (a Datadog export); needs no keys",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)
    if args.days <= 0:
        p.error("--days must be more than 0")
    if args.top < 0:
        p.error("--top must be 0 or more")
    return args


def _parse_time(value: str) -> datetime:
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"not an ISO 8601 time: {value}") from e
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def live_sources(settings: Settings, args: argparse.Namespace) -> Sources:
    # Imported here so --demo and --help work without building the API clients
    from noisy_monitor_report.datadog_source import DatadogSource, make_api_client
    from noisy_monitor_report.slack_client import make_web_client, post_message
    from noisy_monitor_report.slack_source import SlackSource

    api_key, app_key = settings.require_datadog()
    client = make_api_client(api_key, app_key, settings.dd_site)
    dd = DatadogSource.from_client(client)
    sources = Sources(
        monitors=lambda: dd.monitors(args.monitor_tags),
        events=lambda w: list(dd.alert_events(w, args.event_query)),
    )
    if settings.reads_slack:
        token, channel = settings.require_slack_read()
        slack = SlackSource(make_web_client(token), channel, settings.slack_alert_bot_id)
        sources.slack_alerts = lambda w: list(slack.alerts(w))
    if args.post_slack:
        token, channel = settings.require_slack_post()
        web = make_web_client(token)
        sources.post_slack = lambda text: post_message(web, channel, text)
    return sources


def demo_sources(_settings: Settings, args: argparse.Namespace) -> Sources:
    def post(text: str) -> None:
        print("--- Slack message (demo, not sent) ---")
        print(text)

    return Sources(
        monitors=lambda: list(demo.MONITORS),
        events=demo.events,
        slack_alerts=demo.slack_alerts,
        post_slack=post if args.post_slack else None,
    )


def build_report(
    sources: Sources, window: Window, options: RankOptions, site: str, now: datetime
) -> Report:
    monitors = sources.monitors()
    log.info("read %d monitors", len(monitors))
    events = sources.events(window)
    log.info("read %d alert events", len(events))
    slack_alerts = sources.slack_alerts(window) if sources.slack_alerts else []
    if sources.slack_alerts:
        log.info("read %d Slack alert messages", len(slack_alerts))
    stats = build_stats(monitors, events, slack_alerts, options)
    alerting = [s for s in stats if s.notifications > 0]
    deleted = [s for s in alerting if s.deleted]
    return Report(
        window=window,
        generated_at=now,
        site=site,
        ranked=rank(stats, options),
        monitors_total=len(monitors),
        monitors_alerting=len(alerting) - len(deleted),
        notifications_total=sum(s.notifications for s in alerting),
        slack_used=sources.slack_alerts is not None,
        monitors_deleted=len(deleted),
    )


def write_files(report: Report, out_dir: Path, fmt: str) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"noisy-monitors-{report.window.end:%Y-%m-%d}"
    written = []
    if fmt in ("all", "md"):
        path = out_dir / f"{stem}.md"
        path.write_text(to_markdown(report), encoding="utf-8")
        written.append(path)
    if fmt in ("all", "json"):
        path = out_dir / f"{stem}.json"
        path.write_text(to_json(report), encoding="utf-8")
        written.append(path)
    return written


def run(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    sources: Sources | None = None,
    now: datetime | None = None,
) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.INFO if args.verbose else logging.WARNING,
        format="%(levelname)s %(message)s",
    )
    if args.check:
        return check_file(args.check)
    settings = settings or Settings.from_env()
    now = now or datetime.now(UTC)
    end = args.end or now
    window = Window(start=end - timedelta(days=args.days), end=end)
    options = RankOptions(
        flap_window=timedelta(minutes=args.flap_minutes),
        top=args.top,
        min_notifications=args.min_notifications,
        known_only=bool(args.monitor_tags),
    )
    try:
        if sources is None:
            make = demo_sources if args.demo else live_sources
            sources = make(settings, args)
        report = build_report(sources, window, options, settings.dd_site, now)
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    except SourceError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    for path in write_files(report, args.out_dir, args.format):
        print(f"wrote {path}")
    if args.stdout:
        print(to_markdown(report))
    if args.post_slack and sources.post_slack:
        try:
            sources.post_slack(to_slack_text(report))
        except SourceError as e:
            print(f"error: the files are written, but the Slack post failed: {e}", file=sys.stderr)
            return 1
        if not args.demo:
            print("posted the summary to Slack")
    return 0


def check_file(path: Path) -> int:
    """Print the setting hints of one monitor, read from the JSON that Datadog exports."""
    # Imported here so --demo and --help work without building the API clients
    from noisy_monitor_report.datadog_source import monitor_from_api

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"error: cannot read {path}: {e}", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print(f"error: {path} is not one monitor (a JSON object)", file=sys.stderr)
        return 2
    # An export from the monitor page has no id
    monitor = monitor_from_api({"id": 0, **data})
    found = settings_hints(monitor)
    print(monitor.name or str(path))
    for hint in found:
        print(f"- {hint}")
    if not found:
        print("- No noisy setting found.")
    return 0


def main() -> None:
    sys.exit(run())
