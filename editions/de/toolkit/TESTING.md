# Validierungsleitfaden für das TLS-Toolkit · 0.8.0

## Die drei Messungen richtig lesen

| Tool | Woher die Beobachtung stammt | Ein positives Ergebnis bedeutet | Was damit nicht festgestellt werden kann |
| --- | --- | --- | --- |
| `pq_tls_server` | Serverseitige Gruppe bei GET- oder POST-Anfragen fester Länge, die einen temporären Loopback-Server erreichen. | Mindestens eine Anfrage wurde abgeschlossen, alle beobachteten Gruppen waren X25519MLKEM768 und die Fixture zeichnete keinen Handshake-Fehler auf. | Ob das Produktions-CDN diese Gruppe verwendet. |
| `pqtls-check` | Ein vom Probe initiierter TLS 1.3-Handshake mit verifiziertem Zertifikat und Hostnamen. | Der Endpunkt wählte X25519MLKEM768 aus dem Angebot der Probe auf diesem Netzwerkpfad. | Ob der Client einer Anwendung dasselbe anbietet oder ihre HTTP-Anfrage gelingt. |
| `pqtls-collector` | Spezielle Access-Log-Einträge am NGINX-TLS-Terminator. | Jede Erhöhung von `hybrid` entspricht einer HTTPS-Anfrage, deren protokollierte Gruppe der Hybrid-Zulassungsliste des Collectors entspricht. | Die Anzahl eindeutiger Clients oder Handshakes oder Verkehr auf einem nicht beobachteten CDN-Abschnitt. |

**Beispiel:** Fixture und Probe können beide Hybrid melden, während der Collector klassische Anfragen zählt. Beide Tests verwendeten hybridfähige Clients. Andere Clients am selben Terminator können X25519 aushandeln. Prüfen Sie den beobachteten Netzwerkabschnitt und die Clientpopulation, bevor Sie die Messwerte als widersprüchlich einstufen.

Fixture und Probe zielen auf X25519MLKEM768. Der Collector erkennt zusätzlich SecP256r1MLKEM768 und SecP384r1MLKEM1024 sowie die hexadezimale ID jeder der drei Hybridgruppen. Fehlende Nachweise bleiben in den Python-Tools als `inconclusive` sichtbar und erscheinen im Collector je nach Loginhalt als getrennte Metriken für `missing`, `unknown` oder ungültige Datensätze.

## Reproduzierbare Fälle

| Komponente und Fall | Erwartete Nachweise | Testmethode |
| --- | --- | --- |
| Fixture, GET mit Query, leerer POST und POST mit 140,000 Byte | Zwei neue Verbindungen je Fall ergeben zwei hybride Beobachtungen. Der große Body wird über mehrere Reads übertragen. | HTTP-Anwendungsclient → echter Loopback-TLS-Helfer. |
| Fixture, HTTP-Ablehnung | PUT und Chunked Upload erhalten 501. Ein negativer Content-Length-Wert erhält 400. Keiner liefert Nachweise für eine abgeschlossene Anfrage. Ein späterer gültiger Upload trägt eine Beobachtung bei. | HTTPS-Client der Standardbibliothek und Helfer. |
| Fixture, fehlgeschlagenes oder untätiges TLS | Ein TLS-1.2-only-Client hinterlässt einen Handshake-Fehler. Ein erfolgreicher Handshake ohne HTTP-Anfrage fügt keine Gruppenbeobachtung hinzu. Eine pytest-Sitzung mit ungenutzter Fixture exportiert ein nicht schlüssiges Ergebnis. | Echtes TLS, separater pytest-Aufruf und Prüfung der Metrikdatei. |
| Fixture, gemischte Gruppen und parallele Clients | HTTP-Erfolg kann mit einer klassischen Gruppe und einer fehlschlagenden Hybrid-Assertion einhergehen. Beobachtungen paralleler Worker werden einmal aggregiert. | Vorhandene urllib-/HTTPX- und pytest-xdist-Regressionstests. |
| Probe, klassischer Server | Der Standardmodus gibt klassisches JSON aus und endet mit 0. Erzwingung meldet dieselbe Beobachtung und endet mit 1. Verifizierte erfolgreiche Probes senden keine HTTP-Bytes, selbst wenn die URL einen Pfad enthält. | CLI-Unterprozess gegen einen lokalen TLS-Server. |
| Probe, falscher Hostname, nicht vertrauenswürdige Kette, TLS-1.2-only-Server | Falscher Name und nicht vertrauenswürdige Kette melden `certificate_verification`. Ein TLS-Versionskonflikt meldet `tls_handshake`. Erzwingung endet mit 2. | Lokale Zertifikate, echte TLS-Handshakes und Prüfung einer Metrikdatei. |
| Probe, Ablehnung, stockendes TLS, fehlende CA-Datei | Meldet jeweils `connection_error`, `timeout` oder `local_tls_configuration`. Der Snapshot enthält eine nicht schlüssige und null positive Messungen. | Reservierter Loopback-Port, stiller lokaler Listener oder nicht vorhandene lokale CA-Datei. |
| Probe, ungültige Argumente | Ungültige URL, Zugangsdaten in URL, ungültiger Port, nicht positiver oder nicht endlicher Timeout und ungültige Metriklabels schlagen vor einer Verbindung fehl. Ein vorhandener Snapshot bleibt erhalten. | CLI-Parser mit Verbindungssentinel. |
| Probe, DNS, IPv6-URL-Parsing und älterer Interpreter | Resolverfehler wird `dns`. Eine IPv6-URL in Klammern besteht die erwartete Host-/Port-Prüfung. Fehlende Gruppeninspektion meldet `unsupported_runtime`. | Resolver- und Verbindungs-Stubs für deterministische Tests. Python 3.12 prüft außerdem die tatsächliche Laufzeitfähigkeit. IPv6-Netzwerkbetrieb war nicht Teil dieses Laufs. |
| Collector, Quellenlebenszyklus | Verfolgt neue Einträge standardmäßig, liest mit `--from-start` eine Datei erneut, setzt Zähler beim Neustart zurück, liest eine nach dem Start erstellte Datei und leert bei Rotation verspätete Schreibvorgänge in die vorherige Datei. | Release-Executable mit echten temporären Dateien und HTTP-Scrapes. |
| Collector, Parsing und Labels | Eine repräsentative Bytefolge, an jeder möglichen Grenze geteilt, ergibt dieselben Summen. Ein 512-Byte-Datensatz wird akzeptiert, ein 513-Byte-Datensatz erhöht den Fehlerzähler einmal und die nächste gültige Zeile wird gezählt. Unbekannte Werte bleiben in einer Zeitreihe. | Rust-Unit-Tests mit fehlerhaften Datensätzen und ungültigem UTF-8. |
| Collector, Live-NGINX | Jede NGINX-Logvorgabe (ungepuffert und gepuffert) zählt 1 hybride und 99 klassische Anfragen. 98 klassische Anfragen verwenden denselben TLS-Socket. Die gepufferte Zahl wird nach dem Flush bei laufendem NGINX geprüft. Eine einfache HTTP-Anfrage und eine Verbindung nur mit Handshake erzeugen in dieser Konfiguration keine Einträge. | NGINX, OpenSSL, HTTPS-Client der Standardbibliothek und HTTP-Scrape der mitgelieferten Executable. |
| Alarmregeln | Ein exakter klassischer Anteil von 5 % bleibt unter der Auslöseschwelle. Nur fehlender Verkehr kann den Nachweisalarm auslösen. Alarme wegen ungültiger Datensätze werden ausgelöst und zurückgesetzt. Frühere Prüfungen umfassen ruhigen Verkehr, Scrape-Fehler, veraltete Snapshots und Regressionen. | Beide Prometheus-Regelsuites mit synthetischen Zeitreihen in `promtool`. |

## Endpunkt-Erzwingung überprüfen

Die beiden optionalen NGINX-Profile haben eine eigene Loopback-Integrationssuite. Bei RSA- und ECDSA-P-256-Zertifikaten handelten sowohl ein reiner Hybrid-Client als auch ein Client, der zunächst einen klassischen Schlüsselanteil sendet, aber Hybrid ankündigt, X25519MLKEM768 aus. Das bevorzugende Profil bediente auf dem Test-Listener auch den rein klassischen TLS 1.3- und den TLS 1.2-Client. Das voraussetzende Profil wies beide zurück, bevor eine HTTP-Anfrage den Handler erreichte. Einzelheiten zur Kompatibilität und Einführung stehen im [Richtlinienleitfaden](nginx/README.md).

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Drift auf Datenträger und Laufzeit überprüfen

Führen Sie `python nginx/test_drift.py --nginx /usr/sbin/nginx` in einer Umgebung mit installiertem Wheel und gruppenfähigem Python aus. Der Test beginnt mit einem voraussetzenden Endpunkt, ändert die eingebundene Richtlinie zu Hybrid bevorzugen, lädt sie neu, stellt die strikte Datei vor einem erneuten Reload wieder her und prüft jede Kombination aus Datenträger- und Laufzeitergebnis. Außerdem prüft er eine bevorzugende Baseline, nicht lesbare/ungültige Nachweise, den Fall eines nicht vertrauenswürdigen Zertifikats und exportierte Metriken je Dimension. [Ergebnisse interpretieren](nginx/DRIFT.md)

## Slack-Zustellung lokal überprüfen

Der [Slack-Integrationstest](monitoring/slack/README.md#verify-locally) verwendet den nativen Slack-Empfänger von Alertmanager und einen Loopback-Ersatz für den Webhook. Der Test erwartet vier ausgelöste und vier aufgelöste Slack-Benachrichtigungen sowie eine getrennte Zustellung an einen bereits vorhandenen Empfänger. Ein nicht verwandter Kontrollalarm erreicht nur den bestehenden Empfänger.

## Suites ausführen

Entpacken Sie das Release und starten Sie im Verzeichnis `pytest-pqtls`. Die folgenden Befehle setzen eine POSIX-Shell und Python 3.15+ mit Hybridunterstützung voraus, das mit OpenSSL 3.5+ verknüpft ist. Die Installation der Testabhängigkeiten kann Netzwerkzugriff erfordern. Die TLS-Prüfungen verwenden Loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Für einen älteren Anwendungsinterpreter installieren Sie dasselbe Wheel mit Testextras in einer separaten Python 3.12-Umgebung. Führen Sie pytest mit `--pqtls-python=/absolute/path/to/the/3.15/python` aus. Der Client verwendet weiterhin Python 3.12 und seinen eigenen TLS-Stack. Positive Hybridfälle erfordern eine hybridfähige TLS-Bibliothek.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

Der Smoke-Harness benötigt einen Loopback-fähigen Host, die OpenSSL-CLI und einen NGINX-HTTP-SSL-Build mit Unterstützung der Hybridgruppe. Lassen Sie `--nginx` weg, um die Szenarien zum Verfolgen von Dateien auszuführen. Für eine andere Unix-Architektur erstellen Sie aus dem Quellcode mit `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` und verwenden `collector/target/release/pqtls-collector` als Executable.

## Umfang der Verifikation

Die Python-Suite deckt außerdem Wiederholungsbudgets, Aufbewahrung von Nachweisen, Stream- und Batch-Ausgabe, transaktionale Aufnahme in die Warteschlange, Ereignisidentität, Wiederherstellung nach Neustart und Job-Deadlines ab. Die Suite für die Collector-Executable testet ihr konfigurierbares Limit für Quellenwiederholungen. Siehe den [Leitfaden zur Ausführung](execution/README.md).

Die Release-Läufe verwendeten x86-64 Linux, Python 3.15.2 und Python 3.12.16 mit einem separaten Helfer unter 3.15.2, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 und promtool 2.53.3. Die Suites validieren das Verhalten auf diesen Konfigurationen. Produktionsdurchsatz, Logging-Overhead, HTTP/2- oder HTTP/3-Verkehr und andere TLS-Terminatoren erfordern separate Messungen.
