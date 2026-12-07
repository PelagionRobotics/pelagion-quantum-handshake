# Dashboard- und Bereitstellungsberichte

## Live-Grafana-Dashboard

Führe auf einem Linux-Host mit Docker Compose und Python 3 im entpackten Toolkit `sh visibility/start.sh` aus. Melde dich als `admin` mit dem initialen Passwort aus `visibility/.env` an. Öffne **TLS migration evidence** unter `http://127.0.0.1:3000/d/pqtls-overview`. Das Startskript stellt Grafana, Prometheus und einen Textfile-Exporter auf Loopback bereit. Halte die Umgebungsdatei vertraulich. Persistente Volumes bewahren die Grafana- und Prometheus-Daten. Mit `docker compose stop` im Verzeichnis visibility wird der Stack angehalten.

Starte den Rust-Collector auf demselben Host neben NGINX. Die Standard-Scrape-Adresse lautet `127.0.0.1:9469`. Setze die Service-/Environment-Labels in `visibility/prometheus/collectors.json` und die erwarteten Prüfungen in `visibility/prometheus/expected.rules.yml`. Schreibe Fixture-, Endpoint- und Drift-Snapshots in separate `.prom`-Dateien unter `visibility/snapshots/`, oder setze `PQTLS_SNAPSHOT_DIR` vor dem Start auf ein vorhandenes lesbares Verzeichnis. Verwende beim Erstellen der Snapshots denselben Service und dieselbe Umgebung. Starte Prometheus nach Änderungen an den Regeln neu. Das Beispielinventar lautet uploads-api/staging.

Das Dashboard umfasst Fixture- und Endpoint-Beobachtungen, Drift von Datenträger und Laufzeit, das Alter der Nachweise, Live-Verkehr, den klassischen Anteil, Quellen-/Scrape-Status und fehlende erwartete Prüfungen. Panels benötigen Nachweise aus den konfigurierten Quellen. Importiere in eine bestehende Grafana-Instanz `grafana/dashboards/pqtls.json` aus diesem Verzeichnis, richte eine Prometheus-Datenquelle mit der UID `pqtls-prom` ein und führe Scrape-Jobs und Inventarregeln mit deiner Prometheus-Konfiguration zusammen. Loopback-URLs in der bereitgestellten Compose-Konfiguration setzen Linux-Host-Netzwerk voraus.

## Ein HTML- und PDF-Bericht pro Bereitstellung

Installiere das Wheel mit dem Reports-Extra einschließlich ReportLab. Sammle die folgenden Dateien derselben Bereitstellung in einem neuen Nachweisverzeichnis. Bewahre die ursprünglichen Prozess-Exitcodes auch für fehlgeschlagene Prüfungen auf. Alle Quellen sind optional. Fehlende Quellen werden in beiden Berichten ausgewiesen.

| Quelle | Eingabedateien |
|---|---|
| Fixture | `fixture.prom` aus pytest und `fixture.exit` mit dem pytest-Exitcode |
| Endpoint-Probe | `probe.prom` und `probe.exit`; optional `probe.json` aus stdout |
| Driftprüfung | `drift.prom` und `drift.exit`; optional `drift.json` aus stdout |
| Collector | `collector.prom` aus einem erfolgreichen Scrape des vorgesehenen Collectors und `collector.time` mit dem Erfassungszeitpunkt in Unix-Sekunden |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Öffne `report.html` im Browser, teile `report.pdf` oder prüfe `report.json`. Das Ausgabeverzeichnis muss neu sein. Ein fertiger Bericht kann fehlende, veraltete oder unvollständige Nachweise ausweisen. Der Status des Report-Befehls beschreibt die Artefakterstellung; die Statuswerte der ursprünglichen Prüfungen bestimmen die Pipeline-Richtlinie. Das Standard-Aktualitätsfenster beträgt 1,800 Sekunden. Ändere es mit `--max-age` und verlange mit `--since` Nachweise, die nach einem bestimmten Bereitstellungszeitpunkt erfasst wurden. Collector-Zähler gelten für die Laufzeit des aktuellen Prozesses; mit den Zeitfenster-Panels von Grafana lassen sich Verkehrsänderungen erkennen.

Setze für GitLab `PQTLS_REPORTS=1` bei einem Job, der die mitgelieferte `.pqtls-check`-Vorlage erweitert, und installiere das Reports-Extra im Runner-Image. Der Job schreibt HTML, PDF und JSON in die aufbewahrten Artefakte unter `pqtls-result/`. Setze `PQTLS_EXTRA_EVIDENCE` auf das Artefaktverzeichnis vertrauenswürdiger Fixture-, Drift- und Collector-Jobs derselben Bereitstellung. Der Job erfasst die Endpoint-Nachweise selbst. Die Vorlagen und Beispielberichte senden keine Nachrichten an externe Arbeitsbereiche.
