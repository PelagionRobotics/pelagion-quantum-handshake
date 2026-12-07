# pqtls-collector 0.8.0

Eine eigenständige Rust-Executable zur Beobachtung der Schlüsselaustauschgruppen, die NGINX für HTTPS-Anfragen protokolliert. Sie verfolgt eine lokale Datei und stellt Prometheus-Metriken über HTTP bereit. Die Python-Fixture und die Bereitstellungsprobe können unabhängig voneinander installiert werden.

## Auf einem Linux-Host ausführen

Verwenden Sie im entpackten Toolkit-Stammverzeichnis `bin/linux-x86_64/pqtls-collector` auf x86-64 Linux mit glibc 2.34+ und libgcc_s. Falls das Entpackprogramm das Ausführungsbit entfernt hat, führen Sie `chmod +x bin/linux-x86_64/pqtls-collector` aus. Auf anderen Unix-Systemen erstellen Sie den Crate lokal mit Rust 1.70+.

1. Kopieren Sie `collector/examples/nginx-http.conf` und das benachbarte Verzeichnis `log-modes/` nach `/etc/nginx/pqtls/` (oder in Ihr gewähltes Konfigurationsverzeichnis). Fügen Sie im NGINX-`http`-Block Folgendes hinzu:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   Fügen Sie in jedem zu messenden HTTPS-Server neben den normalen Access-Logs genau ein Mode-Include hinzu. Die Standardkonfiguration verwendet:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Um gepufferte Protokollierung zu aktivieren, ersetzen Sie `unbuffered.conf` in dieser Zeile durch `buffered.conf`. Verwenden Sie für alle Server, die in denselben TLS-Logpfad schreiben, denselben Modus. Eine bestehende Installation kann Pufferung auch mit `buffer=4k flush=1s` in ihrer speziellen TLS-`access_log`-Direktive aktivieren. Verwenden Sie für dieses Log eine Direktive.

   | Modus | Wann der Collector jeden Datensatz lesen kann |
   | --- | --- |
   | Ungepuffert (Standard) | Sobald NGINX den Anfrage-Datensatz schreibt und der Collector die Datei anschließend liest. |
   | Gepuffert (optional) | Nachdem NGINX seinen 4-KiB-Puffer leert. Bei geringem Verkehr entsteht dadurch etwa eine Sekunde Verzögerung bis zum nächsten Collector-Poll. Bei höherem Verkehr kann sich der Puffer früher füllen. Ein abrupter Worker-Abbruch kann ausstehende Datensätze verlieren. |

   Um zurückzuwechseln, wählen Sie `unbuffered.conf` (oder entfernen Sie die beiden Pufferparameter), validieren Sie und laden Sie wie in Schritt 2 neu. Beide Modi verwenden denselben Pfad, Collector-Befehl und dieselben Prometheus-Zähler.

   Wenn der Server Access-Logs vom übergeordneten Block erbt, wiederholen Sie die geerbten Direktiven im Server oder ergänzen Sie das Collector-Log auf Ebene des übergeordneten Blocks. Prüfen Sie Access-Log-Überschreibungen auf Ebene von Locations. NGINX-Schreiber und Collector-Leser müssen dieselbe Datei verwenden. Container sollten das Logverzeichnis einbinden, damit der Leser nach einer Rotation Ersatzdateien sehen kann.

2. Führen Sie `nginx -t` aus und laden Sie NGINX über Ihren üblichen Bereitstellungsprozess neu. NGINX 1.21.5+ mit OpenSSL 3.0+ unterstützt die Variable der ausgehandelten Gruppe. Eine tatsächliche hybride Aushandlung erfordert zusätzlich eine vom Client und Terminator unterstützte Gruppe. Der enthaltene Live-Test verwendete NGINX 1.26.3 mit OpenSSL 3.5.9.

3. Starten Sie den Collector unter einem Benutzer mit Leseberechtigung für das Log.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. Senden Sie eine HTTPS-Anfrage und prüfen Sie das Ergebnis in einem zweiten Terminal.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` bedeutet, dass die Datei beim letzten Poll verfügbar war. Ein gültiges Beispiel sieht so aus: `pqtls_live_requests_total{class="hybrid"} 1`. Verbinden Sie Prometheus mit `examples/prometheus.yml` im Collector-Verzeichnis. Der Standard-Listener akzeptiert lokale Scrapes. Für Remote-Scraping verwenden Sie `--listen PRIVATE_IP:9469` in einem vertrauenswürdigen Monitoringnetz. Der Endpunkt stellt ungeschütztes HTTP bereit.

## Was gezählt wird

Jeder abgeschlossene Access-Log-Eintrag erhöht einen Anfragezähler. Verbindungswiederverwendung und HTTP/2-Multiplexing können viele Einträge für einen Handshake erzeugen. Fehlgeschlagene Handshakes und TLS-Verkehr ohne Access-Log-Eintrag liegen außerhalb dieser Metrik. Beschränken Sie das spezielle Log auf den TLS-Terminator für die betreffenden Clients. Terminiert ein CDN das öffentliche TLS, beobachtet ein Collector am Ursprung den Origin-Abschnitt.

| Metrik oder Klasse | Bedeutung |
| --- | --- |
| `hybrid` | Zulässige Gruppen X25519MLKEM768, SecP256r1MLKEM768 oder SecP384r1MLKEM1024, nach Name oder zugewiesener TLS-Hex-ID. |
| `classical` | Zulässige Gruppen X25519, X448, NIST P-256/P-384/P-521 oder FFDHE einschließlich gängiger Aliase und TLS-Hex-IDs. |
| `missing` | Das Log enthält eine leere Gruppe oder den NGINX-Marker für fehlende Werte. |
| `unknown` | Das Gruppenfeld hat einen Wert außerhalb dieser Listen. Dazu gehören andere hybride, experimentelle und eigenständige PQ-Gruppen, bis Zuordnungen ergänzt werden. |
| `pqtls_live_invalid_records_total` | Vollständige Zeilen mit unerwartetem Schema, ungültiger Kodierung oder mehr als 512 Byte Länge. |
| `pqtls_live_log_source_up` | Gesundheitsstatus der Datei beim letzten Poll. Bei fehlender oder nicht lesbarer Quelle ist der Wert null. |

Das dedizierte Format lautet `pqtls1|$ssl_protocol|$ssl_curve`. Es enthält keine Clientadressen, URLs, Request-Bodies oder benutzergesteuerten Labels. NGINX kann die ausgehandelte Gruppe als Namen oder hexadezimal protokollieren. Die Pluralvariable `$ssl_curves` beschreibt die vom Client angebotenen Gruppen. [NGINX-SSL-Variablen](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alarme und Betriebsgrenzen

Die [optionale Slack-Integration](../monitoring/slack/README.md) leitet Live-Verkehrs- und Collector-Zustandsalarme über Alertmanager weiter.

Die Beispielrichtlinie alarmiert, wenn klassischer Verkehr fünf Minuten lang 5 % der klassifizierten Anfragen übersteigt und mindestens 100 klassifizierte Anfragen in zehn gleitenden Minuten vorliegen. Eine separate Regel verfolgt Lücken bei Gruppennachweisen. Behandeln Sie Schwellenwerte als Bereitstellungseinstellungen. Ein vollständig untätiger Endpunkt mit lesbaren Logs löst keinen Alarm zum Gruppenanteil aus. Verwenden Sie bei Bedarf eines unabhängigen Signals in Ruhephasen die aktive Bereitstellungsprobe des Toolkits.

Der Collector fragt eine untätige Datei alle 100 ms ab und stellt eine feste Anzahl von Zeitreihen bereit. Das NGINX-Log fügt pro protokollierter Anfrage einen formatierten Datensatz und zugehörige E/A hinzu. Durchsatz und Auswirkungen auf Ihren Proxy müssen workload-spezifisch gemessen werden.

Konfigurieren Sie bei Rotation durch Umbenennen und Neuanlegen NGINX so, dass die neue Datei geöffnet wird. Der Collector liest die alte Datei bis zum Ende und beobachtet eine vorherige Inode für verspätete Schreibvorgänge, bis fünf Sekunden lang keine Aktivität vorliegt oder die nächste Rotation erfolgt. Bevorzugen Sie diese Rotationsart. Bei Abschneiden und erneutem Anwachsen können mit copytruncate zwischen zwei Polls geschriebene Bytes übersprungen werden. Standardmäßig beginnt der Collector am Ende eines vorhandenen Logs. Zähler liegen im Speicher und werden beim Neustart zurückgesetzt. Während einer Ausfallzeit geschriebene Einträge können fehlen. Für eine bewusste Wiedergabe verwenden Sie `--from-start`, um die aktuelle Datei ab Byte null zu lesen. Halten Sie Wiedergabe-Metriken von Live-Scrapes getrennt.

## Checks erstellen und reproduzieren

Im Verzeichnis `collector` benötigen Rust-Build und Unit-Tests keine Drittanbieter-Crates.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

Der NGINX-Test prüft beide ausgelieferten Logmodi mit derselben Collector-Binärdatei. Jeder Modus erhält eine hybride HTTPS-Anfrage und 99 klassische HTTPS-Anfragen, davon 98 über dieselbe Keep-Alive-Verbindung. Der Test sendet außerdem einfaches HTTP und öffnet eine TLS-Verbindung ohne HTTP. Er wartet auf die vollständige Anzahl, während NGINX läuft, sodass die gepufferte Vorgabe den zeitgesteuerten Flush testet. Für diesen Test müssen sowohl NGINX als auch die OpenSSL-CLI X25519MLKEM768 unterstützen.

Wenn der Endpunkt erreichbar ist, aber alle Anfragezähler null bleiben, prüfen Sie die Datei-Health-Metrik, senden Sie nach dem Collector-Start eine HTTPS-Anfrage und verifizieren Sie, dass der relevante NGINX-Server oder die Location das spezielle Log schreibt. Eine Probe, die nur einen Handshake ausführt, erzeugt in der getesteten Konfiguration kein Anfragebeispiel. Start-, Wiedergabe- und Alarmfälle finden Sie im [Validierungsleitfaden](../TESTING.md).

### Wiederholungen für Logquellen konfigurieren

Verwenden Sie `--max-retries 0` für einen einzigen Versuch oder `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` für ein begrenztes Wiederherstellungsfenster. Ohne Angabe der Anzahl sind fortlaufende Wiederholungen möglich. Ein erfolgreicher Poll setzt die Zahl aufeinanderfolgender Fehler zurück. Ändern Sie das Intervall für inaktive Polls mit `--poll-ms`. Wenn das Wiederholungsbudget aufgebraucht ist, bleibt der Metrik-Listener verfügbar und der Quellenstatus auf null. Starten Sie den Collector nach Reparatur der Logquelle neu. [Wiederholungs- und Zustelloptionen](../execution/README.md)
