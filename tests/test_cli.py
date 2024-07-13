from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from datadog_api_client import ApiClient
from noisy_monitor_report import cli, datadog_source, slack_client
from noisy_monitor_report.cli import Sources, live_sources, run
from noisy_monitor_report.config import ConfigError, Settings
from noisy_monitor_report.errors import SourceError
from noisy_monitor_report.models import Window

from .conftest import FakeRest, FakeSlack

NOW = datetime(2024, 5, 13, 6, 0, tzinfo=UTC)
END = ["--end", "2024-05-13T00:00:00Z"]


def settings(**env: str) -> Settings:
    return Settings.from_env(env)


LIVE = settings(DD_API_KEY="test-api", DD_APP_KEY="test-app")


def test_demo_writes_markdown_and_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = run(["--demo", *END, "--out-dir", str(tmp_path)], settings(), now=NOW)

    assert code == 0
    md = (tmp_path / "noisy-monitors-2024-05-13.md").read_text(encoding="utf-8")
    data = json.loads((tmp_path / "noisy-monitors-2024-05-13.json").read_text(encoding="utf-8"))
    assert "| 1 | [CPU above 90% on web hosts]" in md
    assert data["monitors"][0]["monitor_id"] == 1001
    assert data["window"]["start"] == "2024-05-06T00:00:00+00:00"
    assert "wrote" in capsys.readouterr().out


def test_demo_slack_post_is_printed_not_sent(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    args = [
        "--demo",
        *END,
        "--out-dir",
        str(tmp_path),
        "--format",
        "md",
        "--post-slack",
        "--stdout",
    ]
    assert run(args, settings(), now=NOW) == 0
    out = capsys.readouterr().out
    assert "--- Slack message (demo, not sent) ---" in out
    assert "# Noisy Datadog monitors" in out
    assert not (tmp_path / "noisy-monitors-2024-05-13.json").exists()


def test_missing_keys_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["--out-dir", str(tmp_path)], settings(), now=NOW) == 2
    assert "Set DD_API_KEY and DD_APP_KEY" in capsys.readouterr().err
    assert not tmp_path.exists() or not any(tmp_path.iterdir())


def test_injected_sources_and_window(tmp_path: Path) -> None:
    seen: list[Window] = []

    def events(window: Window) -> list[Any]:
        seen.append(window)
        return []

    sources = Sources(monitors=list, events=events)
    args = ["--days", "1.5", "--format", "json", "--out-dir", str(tmp_path), "-v"]
    assert run(args, LIVE, sources, now=NOW) == 0

    assert seen == [Window(datetime(2024, 5, 11, 18, 0, tzinfo=UTC), NOW)]
    data = json.loads((tmp_path / "noisy-monitors-2024-05-13.json").read_text(encoding="utf-8"))
    assert data["monitors"] == []


def test_source_error_exit_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def broken() -> list[Any]:
        raise SourceError("Datadog monitors API: 403 Forbidden")

    sources = Sources(monitors=broken, events=lambda _w: [])
    assert run(["--out-dir", str(tmp_path)], LIVE, sources, now=NOW) == 1
    assert "403 Forbidden" in capsys.readouterr().err


def test_slack_post_error_keeps_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def post(_text: str) -> None:
        raise SourceError("Slack API: channel_not_found")

    sources = Sources(monitors=list, events=lambda _w: [], post_slack=post)
    assert run(["--post-slack", "--out-dir", str(tmp_path)], LIVE, sources, now=NOW) == 1
    assert "files are written, but the Slack post failed" in capsys.readouterr().err
    assert (tmp_path / "noisy-monitors-2024-05-13.md").exists()


def test_live_slack_post_says_so(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    posted: list[str] = []
    sources = Sources(monitors=list, events=lambda _w: [], post_slack=posted.append)
    assert run(["--post-slack", "--out-dir", str(tmp_path)], LIVE, sources, now=NOW) == 0
    assert posted
    assert posted[0].startswith("*Noisy Datadog monitors")
    assert "posted the summary to Slack" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--days", "0"], "--days must be more than 0"),
        (["--top", "-1"], "--top must be 0 or more"),
        (["--end", "yesterday"], "not an ISO 8601 time"),
    ],
)
def test_bad_arguments(argv: list[str], message: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        run(argv, LIVE, now=NOW)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err


def test_end_without_zone_is_utc() -> None:
    args = cli.parse_args(["--end", "2024-05-13T00:00:00"])
    assert args.end == datetime(2024, 5, 13, tzinfo=UTC)


def _args(**kw: Any) -> argparse.Namespace:
    base = {"monitor_tags": None, "event_query": "source:alert", "post_slack": False}
    return argparse.Namespace(**{**base, **kw})


def test_live_sources_wire_datadog_and_slack(
    monkeypatch: pytest.MonkeyPatch,
    fake_datadog: tuple[ApiClient, FakeRest],
    window: Window,
) -> None:
    client, rest = fake_datadog
    fake_slack = FakeSlack()
    monkeypatch.setattr(datadog_source, "make_api_client", lambda *_a: client)
    monkeypatch.setattr(slack_client, "make_web_client", lambda _token: fake_slack)
    env = settings(
        DD_API_KEY="a",
        DD_APP_KEY="b",
        SLACK_BOT_TOKEN="xoxb-test",  # noqa: S106 - a fake token
        SLACK_ALERT_CHANNEL="C0ALERTS",
        SLACK_REPORT_CHANNEL="C0REPORT",
    )

    sources = live_sources(env, _args(post_slack=True, monitor_tags="team:web"))

    assert [m.id for m in sources.monitors()] == [1001, 1002]
    assert len(sources.events(window)) == 2  # page 1 is not full, so no second call
    assert sources.slack_alerts is not None
    assert len(sources.slack_alerts(window)) == 3
    assert sources.post_slack is not None
    sources.post_slack("hi")
    assert fake_slack.calls[-1][1]["channel"] == "C0REPORT"
    assert rest.calls[0]["query"]["monitor_tags"] == "team:web"


def test_live_sources_need_slack_settings() -> None:
    with pytest.raises(ConfigError, match="SLACK_ALERT_CHANNEL needs SLACK_BOT_TOKEN"):
        live_sources(settings(DD_API_KEY="a", DD_APP_KEY="b", SLACK_ALERT_CHANNEL="C1"), _args())
    with pytest.raises(ConfigError, match="--post-slack needs"):
        live_sources(LIVE, _args(post_slack=True))


def test_settings_defaults_and_blank_values() -> None:
    s = settings(DD_API_KEY=" ", DD_SITE="", SLACK_ALERT_BOT_ID="B1")
    assert s.dd_api_key is None
    assert s.dd_site == "datadoghq.com"
    assert s.slack_alert_bot_id == "B1"
    assert not s.reads_slack
    with pytest.raises(ConfigError, match="Set DD_APP_KEY"):
        settings(DD_API_KEY="a").require_datadog()


def test_settings_read_the_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DD_SITE", "us5.datadoghq.com")
    assert Settings.from_env().dd_site == "us5.datadoghq.com"


def test_main_exits_with_the_run_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "run", lambda: 3)
    with pytest.raises(SystemExit) as exc:
        cli.main()
    assert exc.value.code == 3
