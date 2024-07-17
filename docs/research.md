# Other tools

Datadog can mark a monitor as noisy. It does not rank monitors or say why.

## Tools

| Tool | Gives | Missing | Used |
|---|---|---|---|
| Datadog Monitor Quality (`quality_issues` in `GET /api/v1/monitor/search`) | `noisy_monitor` flag for the top 5% by alerts over 10 days, plus other quality flags | Yes or no only. No count, no reason, fixed window | Idea only |
| Monitor Quality dashboard | Top 10 teams by noisy monitors | Counts per team, not per monitor | No |
| Export monitor alerts to CSV | Hourly alert counts per monitor | US site, admins, weekly. Being removed | No |
| Events API v2 (`POST /api/v2/events/search`) | Every alert event with `monitor_id`, `status`, `timestamp` | Raw events only | Yes, the data source |
| datadog-api-client-python (Apache-2.0) | Typed client with paging | Nothing | Yes |
| slack_sdk (MIT) | `conversations.history`, `chat.postMessage` | Nothing | Yes |
| GitHub search ("datadog noisy", "alert fatigue report" and others) | No maintained tool that ranks monitors by alerts | | No |
| PagerDuty, Dynatrace noise reduction | Group or hide alerts | Paid. Hides noise instead of naming the monitor | No |

## Kept from Datadog

- "Noisy" = most alerts in a window. Same ranking here.
- Flapping is the main noise pattern, so flaps are counted per monitor.

## Added here

- Counts per monitor: alerts, warnings, no data, recoveries, flaps, groups. Window of your choice,
  default 7 days.
- A hint per monitor, for example "flaps 12 times, add a recovery threshold".
- Slack alerts with no reply. Loud and ignored means fix or delete it first.
- Works on any Datadog site (`DD_SITE`).
- Markdown, JSON and an optional Slack post.

## Limits

- Datadog keeps events for a limited time, depending on the plan.
- Alert events come from the query `source:alert`. Change it with `--event-query`.
- Slack messages are matched to monitors by the `/monitors/<id>` link in them.

## Sources

- `docs.datadoghq.com/monitors/quality/`
- `docs.datadoghq.com/monitors/guide/clean_up_monitor_clutter/`
- `docs.datadoghq.com/monitors/guide/export-monitor-alerts-to-csv/`
- `docs.datadoghq.com/api/latest/events/search-events/`
- `github.com/DataDog/datadog-api-client-python`, `github.com/slackapi/python-slack-sdk`
