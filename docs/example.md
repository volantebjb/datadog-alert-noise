# Noisy monitor example

An error monitor on `orders-api`, made quieter without missing real problems. Real data: 7 days of
`trace.http.server.request.errors` and `.hits` from a test cluster.

- Before: [examples/noisy-monitor.json](examples/noisy-monitor.json)
- After: [examples/better-monitor.json](examples/better-monitor.json)

Check any exported monitor, no keys needed:

```sh
uv run noisy-monitor-report --check docs/examples/noisy-monitor.json
```

## Changes

| Setting | Before | After | Why |
|---|---|---|---|
| Measures | error count | error rate in % | 1 error in 50 requests is not 1 error in 10,000 |
| Window | `last_1m` | `last_10m` | A short spike won't fire it |
| Threshold | `> 0` | warning `2`, critical `5` | One error is normal. Warning = look today, critical = act now |
| Recovery | none | `warning_recovery 1`, `critical_recovery 2` | Stops flapping |
| Grouping | one monitor per env | one monitor, `by {env}` | No copies to keep in sync |
| No data | notify | don't notify | The test cluster is often off |
| Auto-resolve | none | `timeout_h: 1` | Closes alerts left open when the cluster stops |
| Re-notify | every 10 min | none | Repeats get ignored |
| Who gets it | Slack for everything | Slack for critical and recovery only | Only alerts that need action reach people |
| Message | "orders-api has errors!" | env, value, threshold, severity, dashboard, runbook | Enough to start right away |
| Priority | none | `2` | Shows urgency, can filter on it |

## Replay

Both monitors replayed over the 7 days:

| | Before | After |
|---|---:|---:|
| Monitors | 3 | 1 |
| Alerts to Slack | 17 | 6 |
| Re-notifies to Slack | 4 | 0 |
| No-data alerts to Slack | 21 | 0 |
| **All Slack notifications** | **42** | **6** |
| Warnings (Datadog only) | 0 | 6 |

| Event | Before | After |
|---|---|---|
| 1 error in 54 requests | alert, recovered 1 min later | nothing |
| 2 to 4 errors a minute for 9 min | 3 alerts, 3 recoveries | warning |
| 45% of requests fail | alert | critical |
| Cluster turned off | no-data alert | nothing |

## Live test

Both monitors ran in Datadog on `hello-api`, about 200 requests a minute. Errors came from the
service's fault switch (`PUT /admin/faults`). Times are minutes from the start.

| Phase | Errors | Before | After |
|---|---|---|---|
| First test, 4 min | 1% | alert | OK |
| Min 0 to 5, hours later | 0% | still in alert | OK |
| Min 5 to 16 | 1% | still in alert | OK |
| Min 16 to 23 | 30% | still in alert | warning at 17, critical at 18 |
| Min 23 to 35 | 0% | still in alert | recovered at 33 |

The old monitor never recovered and re-notified every 10 min for 4 hours. A minute with no errors
sends no data point, so it never sees a 0. The replay let it recover on a 0, so in real use it is
noisier than the replay shows.

### With Slack

Both monitors got `@slack-labs-alerts`. The new one sends only critical and recovery to Slack.

| Phase | Errors | Before | After |
|---|---|---|---|
| Min 0 to 5 | 0% | no data | OK |
| Min 5 to 15 | 1% | alert at 5, re-notify at 15 | OK |
| Min 15 to 22 | 30% | still in alert | warning at 16, critical at 17 |
| Min 22 to 34 | 0% | no data, no recovery | warning at 32, recovered at 33 |

| | Before | After |
|---|---:|---:|
| Datadog notifications | 2 | 4 |
| Sent to Slack | 2, both noise | 2, the real problem and its end |

The old monitor was deleted after this run.

## Datadog docs

| Setting | Doc |
|---|---|
| Rate with a formula | [Metric monitor](https://docs.datadoghq.com/monitors/types/metric/) |
| `as_count()` | [as_count() in monitor evaluations](https://docs.datadoghq.com/monitors/guide/as-count-in-monitor-evaluations/) |
| Window, thresholds, `by {env}`, no data, `timeout_h` | [Configure monitors](https://docs.datadoghq.com/monitors/configuration/) |
| Recovery thresholds | [Recovery thresholds](https://docs.datadoghq.com/monitors/guide/recovery-thresholds/) |
| Re-notify, priority | [Notifications](https://docs.datadoghq.com/monitors/notify/) |
| `{{#is_alert}}`, `{{env.name}}`, `{{value}}` | [Variables](https://docs.datadoghq.com/monitors/notify/variables/) |
| All JSON fields | [Monitors API](https://docs.datadoghq.com/api/latest/monitors/), [datadog_monitor](https://registry.terraform.io/providers/DataDog/datadog/latest/docs/resources/monitor) |
| SLO burn rate | [Burn rate alerts](https://docs.datadoghq.com/service_management/service_level_objectives/burn_rate/) |
| Low traffic guard | [Composite monitor](https://docs.datadoghq.com/monitors/types/composite/) |

## Limits

- **Low traffic.** 1 error in 10 requests is 10%. Add a "requests > 100" monitor and alert on a
  composite of both.
- **Proxy errors.** An Envoy 503 before the app is not in the app metric. Watch the mesh or load
  balancer error rate too.
- **SLO burn rate is better.** Same idea, tied to a target such as 99.9% over 7 days.
