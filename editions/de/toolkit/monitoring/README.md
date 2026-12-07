# TLS-Migration überwachen

Das Paket führt nach einer Bereitstellung eine einmalige Prüfung aus oder exportiert Nachweise aus einem vorhandenen pytest-Lauf. Die beiden Quellen haben unterschiedliche `check`-Labels. Jede veröffentlicht einen Snapshot für einen stabilen Service und eine Umgebung. Anwendungsprozesse benötigen weder Monitoring-Agent noch SDK.

## An einem bereitgestellten HTTPS-Dienst ausprobieren

Führen Sie dies in der Umgebung mit installiertem Wheel und Python 3.15+ aus, das mit hybridfähigem OpenSSL 3.5+ verknüpft ist. Ersetzen Sie die Beispiel-URL durch Ihren Dienst. Geben Sie mit `--ca-file` eine private Vertrauensbasis an.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

Der Befehl führt einen TLS 1.3-Handshake aus, prüft Zertifikatskette und Hostnamen und gibt JSON mit ausgehandelter Gruppe, Dauer und begrenztem Fehlercode aus. Er sendet keine HTTP-Anfrage. Ein repräsentatives klassisches Ergebnis lautet `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. DNS-Fehler, Timeout, ungültiges Zertifikat, TLS-Fehler und ungeeignete lokale Laufzeit erzeugen unterschiedliche Fehlercodes sowie das Ergebnis `inconclusive`. Ein Endpunkt, der TLS-1.2-only ist, erzeugt ebenfalls einen nicht schlüssigen TLS 1.3-Handshake. Die Probe bietet eine Hybridgruppe, X25519MLKEM768, zusammen mit drei klassischen Gruppen an. Das Ergebnis beschreibt die ausgewählte Gruppe auf dem geprüften Pfad einschließlich etwaiger TLS-Terminatoren.

Standardmäßig liefern alle erfolgreich gemeldeten Befunde Exitcode 0. Ergänzen Sie `--require-hybrid`, um bei klassischem Ergebnis 1 und bei nicht schlüssigem Ergebnis 2 zurückzugeben. Ein- und Ausgabefehler lassen den Befehl weiterhin fehlschlagen. Die Metrikdatei wird vor dem Richtlinien-Exit geschrieben, sodass CI die Nachweise einer fehlgeschlagenen Prüfung veröffentlichen kann.

### Probe-Ausgabe interpretieren

| JSON-Ergebnis und Grund | Bedeutung und nächste Prüfung |
| --- | --- |
| `hybrid / negotiated` | Diese Probe handelte X25519MLKEM768 aus. `group` enthält den Wert. |
| `classical / negotiated` | Endpunkt und Probe wählten eine angebotene klassische Gruppe. Prüfen Sie die Gruppenrichtlinie am vom Probe erreichten Terminator. |
| `inconclusive / certificate_verification` | Prüfen Sie Vertrauenskette und Hostnamen in der URL. |
| `inconclusive / tls_handshake` | Die Aushandlung schlug fehl. Ein Endpunkt mit TLS-1.2-only ist eine reproduzierbare Ursache. |
| `inconclusive / dns`, `connection_error` oder `timeout` | Prüfen Sie Namensauflösung, Erreichbarkeit und Handshake-Reaktionszeit vom Probe-Host. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration` oder `unrecognized_group` | Prüfen Sie Probe-Interpreter, CA-Datei, Gruppenunterstützung und, falls verfügbar, die gemeldete Gruppe. |

Ein von `--require-hybrid` verursachter Exitcode ungleich null kann weiterhin ein vollständiges JSON-Ergebnis und einen Snapshot erzeugen. Ein ungültiges Kommandozeilenargument endet vor dem Sammeln von Nachweisen mit Code 2. Veröffentlichen Sie nur einen Snapshot, der beim aktuellen Aufruf geschrieben wurde. Reproduktionsbefehle und erwartete Ergebnisse finden Sie im [Validierungsleitfaden](../TESTING.md).

## Vorhandene pytest-Prüfung exportieren

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` kann weiterhin auf einen separaten geeigneten Helfer-Interpreter verweisen. Ohne `--pqtls-metrics-file` gibt pytest keine Telemetrie aus. Damit schreibt nur der Controller den endgültigen Snapshot, einschließlich der Zähler von xdist-Workern. Wählen Sie Integrationstests, die die Workload abbilden. Die absichtlichen Fallback- und Vertrauensfehler-Tests des Prototyps erzeugen diese Beobachtungen, wenn sie enthalten sind. Der pytest-Exitcode wird weiterhin durch Test-Assertions bestimmt. Eine nicht verwandte Assertion der Anwendung kann fehlschlagen, selbst wenn der Handshake hybrid war.

## Metriken

| Metrik | Bedeutung einer Messprobe |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge mit der Anzahl der Beobachtungen des letzten Laufs. Ergebnis: hybrid, classical oder inconclusive. Eine Endpunktprüfung ergibt eine Beobachtung. Bei der Fixture liefert eine abgeschlossene Verbindung mit Anfrage eine Beobachtung. Handshake-Fehler und Fixtures ohne Nachweise zählen als inconclusive. Ein gemischter Lauf kann mehrere Ergebnisse melden. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix-Abschlusszeit. Diese Gauge unterscheidet eine gerade abgeschlossene Prüfung von einem alten, weiterhin gescrapten Snapshot. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Verstrichene Zeit der Endpunktprüfung einschließlich Verbindungsaufbau oder Dauer der pytest-Sitzung für die Fixture. |

`check` ist entweder `deployed_endpoint` oder `client_fixture`. Verwenden Sie je Service/Umgebung/Check-Identität einen Produzenten und ein Ziel. Verwenden Sie für unabhängig überwachte Endpunkte getrennte stabile Servicenamen. Hostnamen, URLs, Pipeline-IDs, Commits, Benutzer und rohe Fehlermeldungen werden aus Metriklabels weggelassen. Bewahren Sie detaillierte Diagnoseinformationen im JSON-Jobartefakt auf. Diese Messungen stammen aus synthetischen Prüfungen und Testverkehr. Die tatsächliche Hybridnutzung durch Endnutzer erfordert separate Verkehrsmessungen am TLS-Terminator.

## Driftüberwachung

Installieren Sie für unabhängige Alarme zu Datenträger- und Laufzeitrichtlinien die [optionale Driftprüfung](../nginx/DRIFT.md). Registrieren Sie erwartete Prüfungen unter der stabilen Identität `policy_drift`, damit fehlende Läufe alarmiert werden.

## Mit Prometheus und Alertmanager verbinden

Folgen Sie zum Weiterleiten von Toolkit-Alarmen an einen Kanal und für Wiederherstellungsmeldungen der [optionalen Slack-Einrichtung](slack/README.md).

**Dauerhafter Runner.** Falls der Host bereits Node Exporter ausführt, legen Sie den Metrikpfad als eindeutige `.prom`-Datei im konfigurierten Textfile-Collector-Verzeichnis fest. Das Tool ersetzt die Datei atomar. Verwenden Sie je Service, Umgebung und Prüfung einen eigenen Pfad. Serialisieren Sie auf einem gemeinsam genutzten Dateisystem Schreibvorgänge derselben Identität.

**Kurzlebiger CI-Runner.** Die enthaltene [GitLab-Vorlage](../ci/gitlab-pqtls.yml) kann jedes Ergebnis per HTTPS PUT an ein Prometheus Pushgateway senden. Ohne `PQTLS_PUSHGATEWAY` bleiben nur lokale CI-Artefakte erhalten. Konfigurieren Sie den Gateway-Zugriff und Vertrauensbasen des Runners. Lassen Sie Prometheus das Gateway scrapen und laden Sie anschließend die folgenden Regeldateien. Das Plattformteam kann Wheel, Python-Laufzeit und curl im gemeinsamen CI-Image bereitstellen. Beispieljob nach Einbindung der Vorlage:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Legen Sie die Stage `verify` zwischen Staging-Bereitstellung und Promotion. Der Deploy-Job exportiert `DEPLOYED_URL` über einen dotenv-Bericht. Geben Sie die Gateway-URL über Plattformkonfiguration an. Aktivieren Sie das Gate bei Bedarf mit `PQTLS_ENFORCE=1`. Halten Sie Netzwerkpfad und Authentifizierung des Runners zwischen Läufen konsistent. Entfernen Sie bei Außerbetriebnahme die Inventarregel des stillgelegten Diensts sowie dessen Gateway-Gruppe oder Textdatei.

Laden Sie [pqtls.rules.yml](pqtls.rules.yml) über Prometheus `rule_files`. Kopieren Sie für geplante Prüfungen [expected.example.yml](expected.example.yml) und registrieren Sie die Service-/Umgebungs-/Prüfidentitäten, die Sie tatsächlich erwarten. Verbinden Sie Prometheus mit Ihrem bestehenden Alertmanager und routen Sie Alarme anhand von `severity` und `service`.

| Alarm | Auslöser und Aktion des Operators |
| --- | --- |
| `PQTLSHybridRegression` | Hoch. Eine aktuelle Prüfung erkannte klassischen Austausch nach einem aufgezeichneten Lauf mit ausschließlich Hybrid für dieselbe Identität innerhalb der letzten 24 Stunden. Untersuchen Sie die Bereitstellung und TLS-Konfiguration. |
| `PQTLSClassicalObserved` | Warnung. Eine aktuelle Prüfung erkannte klassischen Austausch ohne diese kürzlich verifizierte Baseline. Prüfen Sie den Migrationsumfang. Dieser Alarm wird unterdrückt, solange der Regressionsalarm gilt. |
| `PQTLSCheckInconclusive` | Warnung. Ein aktueller Lauf enthält einen fehlgeschlagenen Handshake oder fehlende Nachweise. Lesen Sie das Probe-JSON oder den pytest-Fehler. |
| `PQTLSCheckMissing` | Warnung. Eine erwartete Prüfung hat seit mehr als 30 Minuten keine Probe; dies hält 5 Minuten an. Gilt auch für registrierte Prüfungen ohne bisherigen Bericht. Prüfen Sie Runner, Veröffentlichung und Scraping. |

Die enthaltenen Schwellenwerte setzen eine regelmäßige Prüfung etwa alle 10 Minuten voraus. Ein reiner Deploy-Job kann berechtigterweise tagelang inaktiv sein. Registrieren Sie ihn nur dann für Alarme bei fehlenden Daten, wenn Sie auch regelmäßige Läufe einrichten, oder passen Sie Zeitfenster an den Zeitplan an. Aktuelle Beobachtungen löschen die jeweilige Bedingung bei der Regelauswertung. Snapshot-Sammlung kann einen kurzlebigen Übergang zwischen Scrapes verpassen; CI-JSON-Artefakte bewahren jede Ausführung auf.

## Regeln überprüfen

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Die Szenarien decken erste klassische Beobachtung, bestätigte Regression, Wiederherstellung, nicht schlüssige Beobachtung, veralteten Snapshot und einen Dienst ohne bisherigen Bericht ab. Verwenden Sie für aktuelle Abdeckung in Grafana eine Prometheus-Tabelle mit `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. Für das Alter der Prüfung in Sekunden verwenden Sie `time() - pqtls_last_run_timestamp_seconds`.

Referenzen: [Prometheus-Metriken für Batch-Jobs](https://prometheus.io/docs/practices/pushing/), [Alarmregeln](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [Regeltests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
