# Toolkit-Alarme an Slack senden

Aktivieren Sie diese Integration, wenn Ihr Team bei einem TLS-Alarm eine Slack-Nachricht und beim Aufheben des Alarms eine weitere erhalten soll. Prometheus wertet die Toolkit-Regeln aus. Alertmanager gruppiert die Benachrichtigungen und sendet sie an den für einen Slack-Incoming-Webhook ausgewählten Kanal. Slack-Zustellung läuft unabhängig vom NGINX-Anfragepfad. Collector, Probe und Fixture können alle ohne Slack betrieben werden.

## Einen Kanal verbinden

1. Aktivieren Sie Incoming Webhooks in einer Slack-App Ihres Workspace. Wählen Sie **Add New Webhook to Workspace**, den Zielkanal und autorisieren Sie die App. Ein moderner Incoming-Webhook ist an diesen Kanal gebunden. [Slack-Incoming-Webhook einrichten](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Speichern Sie die vollständige Webhook-URL als Secret und stellen Sie sie Alertmanager als lesbare Datei unter `/run/secrets/pqtls-slack-webhook` bereit. Die Datei enthält ausschließlich die URL. Wenn Ihr Secret an anderer Stelle eingebunden wird, ändern Sie `api_url_file` im Receiver. Nehmen Sie die URL nicht in Git oder CI-Artefakte auf.
3. Führen Sie [receiver.yml](receiver.yml) in die Liste **receivers** Ihrer bestehenden Alertmanager-Konfiguration ein. Ändern Sie den Beispielkanalnamen passend zum für den Webhook autorisierten Kanal. Führen Sie [route.yml](route.yml) vor vorhandenen Kindern in **route.routes** ein, die dieselben Alarme verarbeiten könnten. Beide Dateien sind YAML-Listenfragmente. [Alertmanager-Konfiguration](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Prüfen Sie die vollständige Konfiguration mit `amtool check-config /path/to/alertmanager.yml` und laden Sie Alertmanager über Ihren üblichen Bereitstellungsprozess neu. Prüfen Sie bei einer bestehenden Installation auch das Routing Ihrer Service-Labels mit `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Laden Sie die [Fixture- und Probe-Regeln](../pqtls.rules.yml) und/oder die [Live-Collector-Regeln](../../collector/examples/pqtls-live.rules.yml) des Toolkits in Prometheus. Stellen Sie sicher, dass Prometheus Alarme an Alertmanager weiterleitet. Verwenden Sie die bestehende Verbindung, falls vorhanden. Ein minimales Prometheus-Beispiel für Dienste auf demselben Host:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Verwenden Sie für getrennte Container oder Rechner die von Prometheus erreichbare Alertmanager-Serviceadresse. Vorhandene Stummschaltungen, Unterdrückungsregeln und Benachrichtigungszeitfenster gelten weiterhin.

## Was in Slack erscheint

| Quelle | Beispielalarm | Kontext in der Nachricht |
| --- | --- | --- |
| Bereitstellungsprobe | `PQTLSHybridRegression` | Service, Umgebung, Prüfung und Zusammenfassung der Regel |
| Pytest-Fixture mit aktivierten Metriken | `PQTLSClassicalObserved` | Service, Umgebung, Prüfung und Zusammenfassung der Regel |
| Richtliniendrift | `PQTLSPolicyDrift` | Service, Umgebung, Prüfung und betroffene Dimension (Datenträger oder Laufzeit) |
| Live-NGINX-Collector | `PqTlsLiveClassicalShareHigh` | Job und Instanz, falls vorhanden, sowie Zusammenfassung der Regel |

Während eines Vorfalls beginnt der Nachrichtentitel mit `FIRING`; nach Aufhebung beginnt er mit `RESOLVED`. Eine aufgelöste Meldung bedeutet, dass die Regelbedingung nicht mehr gilt. Sie beweist zum Beispiel nicht, dass jetzt jeder Client Hybrid aushandelt.

Die Route passt auf Toolkit-Alarmnamen mit den Präfixen `PQTLS` und `PqTlsLive`. Sie wartet 30 Sekunden auf eine erste Gruppe, bündelt nachfolgende Änderungen in Fünf-Minuten-Intervallen und erinnert bei anhaltenden Alarmen nach vier Stunden. Betreiber können diese Einstellungen ändern. Bei `continue: true` können auch nachfolgende passende Geschwisterrouten benachrichtigen. Ein übergeordneter Receiver, der nur als Rückfall dient, wird übersprungen, sobald ein Kind passt. Muss auch Ihr vorhandenes Ziel diese Alarme erhalten, machen Sie es zu einem ausdrücklich passenden Geschwister oder ergänzen Sie die Slack-Konfiguration im geeigneten bestehenden Receiver. Prüfen Sie im zusammengeführten Routingbaum sowohl einen Toolkit-Alarm als auch einen nicht verwandten Alarm.

Entfernen Sie zum Deaktivieren die Slack-Kindroute und ihren Receiver und laden Sie neu. Erstellen Sie für einen Kanalwechsel einen Webhook, der für den neuen Kanal autorisiert ist, und aktualisieren Sie das eingebundene Secret sowie die Receiver-Konfiguration.

<a id="verify-locally"></a>

## Lokal überprüfen

Führen Sie dies mit verfügbarem Alertmanager und amtool im entpackten Toolkit-Stammverzeichnis aus:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

Der Test validiert eine zusammengeführte Konfiguration, startet einen echten Alertmanager, sendet synthetische Alarme über dessen API und untersucht die an einen lokalen HTTP-Server zugestellten Slack-Anhangs-Payloads. Er prüft ausgelöste und aufgelöste Meldungen für alle vier Quellen, erhält ein früheres Ziel und schließt einen nicht verwandten Alarm aus Slack aus. Der Test verkürzt Gruppierungsintervalle und benötigt keine Slack-Zugangsdaten. Eine echte Slack-Zustellung erfordert den Webhook Ihres Kanals und eine aktivierte Bereitstellung.
