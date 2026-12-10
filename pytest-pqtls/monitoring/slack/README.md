# Send toolkit alerts to Slack

Enable this integration if your team wants a Slack message when a TLS alert fires and another when it clears. Prometheus evaluates the toolkit rules. Alertmanager groups their notifications and delivers them to the channel selected for a Slack incoming webhook. Slack delivery runs independently of the NGINX request path. The collector, probe and fixture can all run with Slack disabled.

## Connect a channel

1. Enable Incoming Webhooks on a Slack app in your workspace. Choose **Add New Webhook to Workspace**, select the destination channel, and authorize the app. A modern incoming webhook is tied to that channel. [Slack incoming webhook setup](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Store the complete webhook URL as a secret and mount it as a file readable by Alertmanager at `/run/secrets/pqtls-slack-webhook`. The file contains just the URL. If your secret mounts elsewhere, change `api_url_file` in the receiver. Keep the URL out of Git and CI artifacts.
3. Merge [receiver.yml](receiver.yml) into the **receivers** list in your existing Alertmanager configuration. Change the example channel name to match the channel authorized for that webhook. Merge [route.yml](route.yml) into **route.routes** before existing children that could consume the same alerts. Both files are YAML list fragments. [Alertmanager configuration](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Run `amtool check-config /path/to/alertmanager.yml` against the complete configuration, then reload Alertmanager using your usual deployment process. For an existing installation, also check routing for your service labels with `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Load the toolkit's [fixture and probe rules](../pqtls.rules.yml) and/or [live collector rules](../../collector/examples/pqtls-live.rules.yml) into Prometheus. Ensure Prometheus forwards alerts to your Alertmanager. If you already have this connection, reuse it. A minimal Prometheus example for services on the same host is:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

For separate containers or machines, use the Alertmanager service address reachable from Prometheus. Existing silences, inhibition rules and notification time windows still apply.

## What appears in Slack

| Source | Example alert | Context in message |
| --- | --- | --- |
| Deployment probe | `PQTLSHybridRegression` | Service, environment, check and the rule's summary |
| Pytest fixture with metrics enabled | `PQTLSClassicalObserved` | Service, environment, check and the rule's summary |
| Policy drift | `PQTLSPolicyDrift` | Service, environment, check and affected dimension (disk or runtime) |
| Live NGINX collector | `PqTlsLiveClassicalShareHigh` | Job and instance when present, plus the rule's summary |

During an incident, the message title begins with `FIRING`. When the group clears it begins with `RESOLVED`. A resolved notification means the rule condition cleared. For example, it does not prove that every client now negotiates hybrid.

The route matches toolkit alert-name prefixes `PQTLS` and `PqTlsLive`. It waits 30 seconds for an initial group, batches subsequent changes at five-minute intervals, and reminds after four hours for persistent alerts. Operators can adjust these settings. With `continue: true`, later matching sibling routes can also notify. A parent receiver used only as fallback is skipped once a child matches. If your existing destination must also receive these alerts, make it an explicit matching sibling or add the Slack configuration to the appropriate existing receiver. Verify both a toolkit alert and an unrelated alert against the merged routing tree.

Remove the Slack child route and its receiver, then reload to disable. For a channel change, create a webhook authorized for the new channel and update the mounted secret and receiver configuration.

## Verify locally

With Alertmanager and amtool available, run this from the toolkit directory (`pytest-pqtls/`):

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

The test validates a merged configuration, starts a real Alertmanager, submits synthetic alerts through its API, and inspects the Slack attachment payloads delivered to a local HTTP server. It checks firing and resolved notifications for all four sources, preserves a prior destination, and excludes an unrelated alert from Slack. The test shortens grouping intervals and needs no Slack credentials. A live Slack delivery requires your channel's webhook and an enabled deployment.
