# noisy-monitor-report

Finds the Datadog monitors that page the most, and says why. It counts alerts, flaps and Slack
alerts nobody answered, then gives each monitor a hint on what to fix.

| Step | What `noisy-monitor-report` does |
|---|---|
| 1 | Reads the monitors and their alert events from Datadog |
| 2 | Reads the Slack alert channel, if `SLACK_ALERT_CHANNEL` is set |
| 3 | Ranks the monitors. Score and hints: [ranking.py](src/noisy_monitor_report/ranking.py). Noisy settings: [monitor_settings.py](src/noisy_monitor_report/monitor_settings.py) |
| 4 | Writes Markdown and JSON to `reports/`. Posts to Slack only with `--post-slack` |

## Run

```sh
uv venv --python 3.12.3
uv pip sync requirements-dev.txt
uv pip install --no-deps -e .
source .venv/bin/activate  # Windows: .venv\Scripts\activate
noisy-monitor-report --demo --stdout   # made-up data, no keys
noisy-monitor-report                   # last 7 days, top 20
noisy-monitor-report --check FILE      # noisy settings of one exported monitor, no keys
noisy-monitor-report --help
```

Exit codes: `0` done, `1` a Datadog or Slack call failed, `2` a wrong setting or option.

Keys and tokens come from environment variables only:

| Variable | Needed | What |
|---|---|---|
| `DD_API_KEY` | yes | Datadog API key |
| `DD_APP_KEY` | yes | Application key with `monitors_read` and `events_read` |
| `DD_SITE` | no | Default `datadoghq.com` |
| `SLACK_BOT_TOKEN` | for Slack | `channels:history` to read (`groups:history` for a private channel), `chat:write` to post |
| `SLACK_ALERT_CHANNEL` | no | Channel ID where Datadog posts alerts |
| `SLACK_ALERT_BOT_ID` | no | Count only the messages from this bot |
| `SLACK_REPORT_CHANNEL` | for `--post-slack` | Channel ID that gets the summary |

## Develop

```sh
bash scripts/lefthook.sh install
ruff check
ruff format --check
mypy
pytest
```
