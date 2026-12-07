# Konfigurations- und Laufzeitrichtliniendrift erkennen

Verwenden Sie `pqtls-drift`, wenn Sie feststellen müssen, ob ein bereitgestellter NGINX-Listener weiterhin einer freigegebenen TLS-Richtlinie folgt. Eine hybride Aushandlung kann sowohl beim bevorzugenden als auch beim voraussetzenden Profil erfolgreich sein. Diese Prüfung vergleicht NGINX-Dateien mit einem freigegebenen Fingerabdruck und testet den laufenden Endpunkt separat mit frischen TLS-Verbindungen, darunter auch mit einem rein klassischen Angebot. Sie sendet keine HTTP-Anfragen, lädt NGINX nicht neu und korrigiert die Richtlinie nicht.

## Eine Baseline einmalig freigeben

Installieren Sie das Toolkit-Wheel auf dem Prüfhost und verwenden Sie für die Laufzeittests Python 3.15+, das mit hybridfähigem OpenSSL 3.5+ verknüpft ist. Der Prüfer benötigt dieselbe NGINX-Executable, Hauptkonfiguration, denselben Prefix, dieselben Berechtigungen und dieselbe Dateisystemansicht wie bei der Bereitstellungsprüfung. Setzen Sie `--prefix`, wenn Ihre Instanz einen benutzerdefinierten Prefix hat. Wählen Sie den HTTPS-Ursprung des von Ihnen verwalteten Listeners.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Erzeugen Sie den Kandidaten aus einer überprüften, bekanntermaßen funktionierenden Bereitstellung oder einem gleichwertigen Build, der an denselben Pfaden eingebunden ist. Prüfen Sie die beabsichtigte Richtlinie, den Endpunkt und den Digest. Führen Sie die Prüfung gegen diesen bekanntermaßen funktionierenden Listener aus und speichern Sie das akzeptierte JSON anschließend in der Versionsverwaltung oder als schreibgeschütztes Bereitstellungsartefakt. Das Ersetzen der freigegebenen Datei ist eine separate Aktion des Operators. Geplante Prüfungen lesen nur die freigegebene Datei. Bei einer beabsichtigten Änderung prüfen Sie einen neuen Kandidaten, bevor Sie ihn akzeptieren.

Das JSON enthält Ursprung, erwartetes Profil, Schema-Version und SHA-256 des vollständigen erfolgreichen `nginx -T`-Outputs. Es enthält keinen Konfigurationsdump. Der Fingerabdruck umfasst Text der Haupt- und eingebundenen Konfiguration, Dateinamen und Reihenfolge. Änderungen an Kommentaren oder nicht verwandten NGINX-Direktiven melden ebenfalls Datenträgerdrift. Inhalte referenzierter Zertifikate/Schlüssel, externe Umgebung und alternative Prozessstart-Flags gehören nicht zum Fingerabdruck. Bei fehlender oder ungültiger Konfiguration ist das Datenträgerergebnis nicht schlüssig. [NGINX-Befehlszeilenreferenz](https://nginx.org/en/docs/switches.html)

## Nach der Bereitstellung und regelmäßig ausführen

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Fügen Sie für private Vertrauensbasen `--ca-file /path/to/private-ca.pem` hinzu. Um eine bestimmte Replik zu prüfen, ergänzen Sie `--connect-ip 192.0.2.10`. Der Client verwendet weiterhin den Hostnamen des freigegebenen Ursprungs für SNI und Zertifikatsprüfung. Jeder Lauf wählt für seine Angebote eine Ziel-IP. Ein Load Balancer kann dennoch für jede TCP-Verbindung andere Backends wählen. Für eine Zusicherung pro Replik zielen Sie direkt auf jedes relevante Backend und halten Sie Metrikidentität und Datei getrennt. Der Pfad muss TLS am zu prüfenden Listener terminieren.

| Datenträger | Laufzeit | Bedeutung |
| --- | --- | --- |
| Übereinstimmung | Übereinstimmung | Der Fingerabdruck auf dem Datenträger stimmt überein, und die Stichproben-Handshakes verhielten sich wie erwartet. |
| Drift | Übereinstimmung | Die Dateien haben sich geändert. Eine Änderung vor dem Reload, eine nicht verwandte Änderung oder Verhalten außerhalb der Probes könnten dies erklären. |
| Drift | Drift | Die Dateien haben sich geändert, und ein Stichproben-Handshake widersprach der deklarierten Richtlinie. |
| Übereinstimmung | Drift | Die Dateien stimmen mit der Baseline überein, der kontaktierte Endpunkt verhält sich aber anders. Prüfen Sie geladene Worker, Rollout-Status und den tatsächlichen TLS-Terminierungspunkt. |
| Nicht schlüssig | beliebig | Die Datenträgerprüfung konnte die Konfiguration nicht lesen oder validieren. Laufzeitnachweise bleiben verfügbar, wenn die Baseline lesbar ist. |
| beliebig | Nicht schlüssig | Der Probe fehlt ein vertrauenswürdiges Ergebnis, etwa nach einem Verbindungs-, Vertrauens- oder Laufzeitfähigkeitsfehler. |

Das JSON enthält ein Gesamtergebnis, unabhängige Datenträger- und Laufzeitergebnisse sowie verfügbare Nachweise je Angebot. Exitcode 0 bedeutet, dass beide Prüfungen übereinstimmen, 1 bedeutet mindestens eine bestätigte Abweichung und 2 bedeutet unzureichende Nachweise oder einen ungültigen Aufruf. Eine bestätigte Abweichung hat Vorrang vor einem nicht schlüssigen Ergebnis in der anderen Dimension.

### Was der Laufzeittest nachweist

Beide Profile erhalten einen verifizierten TLS 1.3-Client, der Hybrid anbietet, zunächst aber einen klassischen Schlüsselanteil sendet. Erwartete Auswahl ist X25519MLKEM768. Beide erhalten außerdem einen rein klassischen TLS 1.3-Client, der X25519, P-256 und P-384 anbietet. Ein bevorzugender Endpunkt sollte diesen Client bedienen. Ein voraussetzender Endpunkt sollte ihn zurückweisen. Das voraussetzende Profil erhält zusätzlich einen TLS 1.2-Versuch. Ein verifizierter klassischer Erfolg oder TLS 1.2-Erfolg an diesem Endpunkt ist ein direkter Hinweis auf eine Richtlinienabweichung.

Bei einer erwarteten Zurückweisung akzeptiert der Prüfer bestimmte TLS-Handshake-Fehler- oder Protokollversionswarnungen vom kontaktierten Pfad. Ein positives Ergebnis erfordert auch eine verifizierte Positivkontrolle. Timeout, DNS-Fehler, geschlossene Verbindung oder fehlgeschlagene Zertifikatsprüfung liefern keine ausreichenden Nachweise. TLS-Zurückweisungen authentifizieren allein weder den zurückweisenden Peer noch zeigen sie die genaue zurückweisende Direktive. Ergebnisse gelten für neue vollständige Handshakes mit diesen Angeboten. Sie decken nicht alle Gruppenkombinationen, Sitzungswiederaufnahme oder das Verhalten auf Anwendungsebene ab.

## Alarmieren und reagieren

Planen Sie die Prüfung in Ihrem bestehenden Runner, zum Beispiel alle 10 Minuten, und laden Sie `monitoring/pqtls.rules.yml` in Prometheus. Registrieren Sie `check: policy_drift` für den erwarteten Service/die erwartete Umgebung im bestehenden Inventar, wenn Sie Alarme bei fehlenden Läufen wünschen. Das mitgelieferte Snapshot-Aktualitätsfenster beträgt 30 Minuten. Verwenden Sie eine andere Metrikdatei als für Fixture und Endpoint-Probe.

- `PQTLSPolicyDrift` wird bei einer aktuellen bestätigten Abweichung mit `dimension="disk"` oder `dimension="runtime"` ausgelöst.
- `PQTLSPolicyDriftInconclusive` meldet eine aktuelle Prüfung, der Nachweise für diese Dimension fehlen.
- `PQTLSCheckMissing` betrifft registrierte Prüfungen, die keine aktuellen Snapshots mehr erzeugen.

Die [optionale Slack-Route](../monitoring/slack/README.md) verarbeitet die neuen Alarmnamen. Aktualisieren Sie beim Upgrade sowohl Prometheus-Regeln als auch Slack-Fragmente. Ein aktueller passender Lauf hebt den Driftstatus dieser Dimension auf. Prüfen Sie Aktualität und nicht schlüssige Alarme gemeinsam mit Wiederherstellungsmeldungen.

Um die Sequenz aus Änderung, Reload, Rücknahme und Wiederherstellung zu reproduzieren, installieren Sie das Wheel in einem kompatiblen Interpreter und führen Sie `python nginx/test_drift.py --nginx /usr/sbin/nginx` im Toolkit-Stammverzeichnis aus. Der Test ändert ausschließlich eine temporäre lokale NGINX-Instanz.
