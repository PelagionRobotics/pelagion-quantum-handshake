# Prüfungen auf Ereignissen ausführen

Installieren Sie das Wheel in einer Python-Umgebung, die Probe und Driftprüfungen ausführen kann. Kopieren Sie `runner.example.json`, ersetzen Sie den Beispielursprung durch einen von Ihnen betriebenen und geben Sie Ihre geprüfte Baseline sowie NGINX-Pfade an. Pfade in der Argumentliste eines Ziels werden relativ zum Verzeichnis des Registers aufgelöst. Der Runner verwendet für die Prüfungen seinen eigenen Interpreter. Der Zieltyp `fixture` führt eine vertrauenswürdige pytest-Suite mit geladenem Plugin aus. Verweisen Sie dessen Argumente auf Ihre Tests, installieren Sie deren Abhängigkeiten und setzen Sie `PQTLS_PYTHON`, falls ein separater Helfer-Interpreter erforderlich ist. Halten Sie Arbeitsbaum und Tests des Fixture-Ziels innerhalb derselben Vertrauensgrenze wie einen CI-Job.

## Zustellungsmodus wählen

| Modus | Eingabe und Ausführung | Ausgabe |
| --- | --- | --- |
| Ereignisauslöser | Rufen Sie `pqtls-run trigger` aus einem erfolgreichen Deploy- oder Reload-Hook auf. Jeder Ereignistyp wird seinen konfigurierten Zielen zugeordnet. | Ein JSON-Ergebnis pro Ziel. Der Exitcode kann die Pipeline steuern. |
| Stream | Leiten Sie je Zeile ein JSON-Objekt an `pqtls-run stream` weiter. Jedes vollständige Ereignis startet sofort. | Gibt nach Verarbeitung jedes Ereignisses ein Ergebnis pro Ziel aus, solange stdin offen bleibt. |
| Batch | Leiten Sie dasselbe Format an `pqtls-run batch --batch-size 25` weiter. Die Ausführung beginnt bei voller Batch oder geschlossenem Input. Ziele laufen nacheinander. | Ein JSON-Objekt pro Batch mit nach Eingabeereignis gruppierten Ergebnissen. EOF leert die letzte unvollständige Batch. |
| Warteschlangenzustellung | Fügen Sie jedem Eingabemodus `--queue /path/to/checks.sqlite` hinzu. Aufnahmen in einer Batch teilen eine Transaktion. | Der Produzent bestätigt nach Commit. Ein separater lokaler Worker führt Prüfungen aus und speichert Ergebnisse. |

Geben Sie in einer Bereitstellungspipeline jedem Ereignis eine stabile ID aus dieser Pipeline. Senden Sie bei einem Reload-Hook erst nach erfolgreichem Reload.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Eine Beispiel-Eingabezeile lautet `{"id":"reload-42","type":"nginx.reloaded"}`. Beim Fixture-Beispiel wählt das Ereignis `ci.test` die mitgelieferte Upload-Suite aus, wenn sich das Register im ursprünglichen Verzeichnis `execution` befindet. Ein Ereignis liefert nur seine ID und den registrierten Typ. Betreiber bestimmen Endpunkte, Argumente und Routing über das Register. Ein CI-Schritt, Service-Hook oder Nachrichtenkonsument kann die CLI aufrufen. Ein webbasiertes Ereignisziel erfordert einen separaten Adapter.

## Wiederholungseinstellungen

Standardmäßig führen die Python-Prüfungen einen Lauf aus. `retries` gibt die Anzahl der **zusätzlichen Versuche** an. Beispielsweise ermöglicht 2 insgesamt 3 Versuche. Konfigurieren Sie eine runnerweite Richtlinie unter `retry`, eine Überschreibung des Prüfungstyps unter `check_types` und optional `retry` für jedes Ziel. Dictionaries werden in dieser Reihenfolge zusammengeführt. Der benannte Vorgang überschreibt anschließend die effektiven Einstellungen für diesen Vorgang. Ein Budget je Fehlergrund kann die Gesamtzahl reduzieren. `deadline` des Ziels begrenzt die vollständige verwaltete Prüfung einschließlich Wiederholungen und Backoff (Standard 120 Sekunden).

| Feld | Bedeutung | Standard |
| --- | --- | --- |
| `retries` | Maximale zusätzliche Versuche je Vorgang in einem Job | 0 |
| `delay`, `factor`, `cap` | Erste Wartezeit in Sekunden, Multiplikator (1 für feste Verzögerung), maximale Wartezeit in Sekunden | 0.25, 2, 10 |
| `jitter` | Anteil von 0 bis 1. Jede Wartezeit wird gleichmäßig zwischen `delay × (1 − jitter)` und der aktuellen gedeckelten Verzögerung gezogen. | 0 |
| `operations` | Einzelne Vorgänge überschreiben. Verfügbare Namen: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` und `helper_start`. | Erben |
| `reason_limits` | Zusätzliche Versuche für eine Fehlerursache. Mit 0 wird diese Ursache deaktiviert. Unterstützt: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` und `helper_busy`. | Vorgangsbudget |

Das Beispiel erlaubt der API-Probe nach einem Timeout höchstens eine Wiederholung, allen Jobs für den Probe-Grund `dns` höchstens einen DNS-Retry und deaktiviert Wiederholungen des NGINX-Konfigurationsdumps. Der Drift-Resolver verwendet separat `name_resolution`. Bei einer Folge gemischter vorübergehender Fehler gelten sowohl jedes Limit je Grund als auch die Gesamtgrenze des Vorgangs.

Legen Sie bei eigenständigen Tools die innere Retry-Richtlinie in einer eigenen JSON-Datei ab und verwenden Sie die öffentlichen Optionen unten. Umgebungsstandardwerte aus `PQTLS_RETRY_JSON` werden mit der Datei zusammengeführt. Die Standalone-Option `--retries` überschreibt allgemeine und vorgangsspezifische Wiederholungszahlen; Limits je Fehlergrund gelten weiter. Verwaltete Jobs verwenden die aufgelöste Registerrichtlinie.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Eine klassische Aushandlung, Zertifikatsprüfungsfehler, explizite TLS-Zurückweisung und bestätigte Drift sind für die jeweiligen Vorgänge endgültige Beobachtungen. Helfer-Wiederholungen betreffen nur den Start. Normale Prüfungswiederholungen führen weder eine pytest-Assertion noch eine Anwendungsanfrage erneut aus. Eine Absturzwiederherstellung kann eine vollständige eingereihte Suite erneut ausführen; wählen Sie daher `--crash-retries 0` für Tests mit nicht wiederholbaren Effekten. Ein vorübergehender Snapshot-Schreibfehler kann die Veröffentlichung wiederholen, ohne den Handshake zu wiederholen. Eigenständige Befehle schreiben Wiederholungswarnungen und Erschöpfungsfehler als JSON nach stderr. Der verwaltete Runner fügt diese Diagnosen dem Ergebnis hinzu.

## Warteschlange und Fehlerbehandlung

Erstellen Sie die Datenbank in einem beschreibbaren Verzeichnis auf dauerhaftem lokalem Speicher und führen Sie einen Worker auf demselben Host aus. Der Produzent speichert Argumente und aufgelöste Wiederholungsrichtlinie jeder Prüfung. Referenzierte CA-, Baseline- und Konfigurationsdateien müssen für den Worker verfügbar bleiben.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Eine Datenbank akzeptiert gleichzeitige Produzenten und einen Worker. Alle Ziele eines Ereignisses werden gemeinsam eingereiht. Ein Ereignis über der Kapazität liefert `queue_full` und Exit 2. Konfigurieren Sie Produzenten mit derselben Kapazität und senden Sie abgelehnte Ereignisse erneut, sobald Platz frei ist. Standardkapazität: 10,000 ausstehende Jobs.
- Erneut verwendete ID und Typ liefern `duplicate`, solange das Ereignis gespeichert ist. Ein widersprüchlicher Typ liefert `id_conflict`. Inline-Läufe werden für jede Eingabe ausgeführt, auch bei wiederholten IDs.
- Der Worker speichert ein abgeschlossenes Ergebnis, bevor er es ausgibt. Wird er vor dem Commit unterbrochen, kann er den Job erneut ausführen. Standardmäßig ist ein zusätzlicher Start erlaubt. `--crash-retries 0` speichert bei der Wiederherstellung einen expliziten Fehler wegen unterbrochenem Job. Ein während einer Prüfung beendeter Prozess kann sein Kind den Versuch noch abschließen lassen. Behandeln Sie externe Effekte wie Metrikveröffentlichung als wiederholbar. Diese Warteschlange ist für lokale Verarbeitung mit mindestens einmaliger Ausführung und begrenzter Absturzwiederherstellung ausgelegt.
- `work` leert ausstehende Jobs und beendet sich. `--limit N` begrenzt einen Lauf, `--follow` wartet auf weitere Ereignisse. `result` liefert den Zustand ausstehend, laufend oder abgeschlossen, Startanzahl und gespeicherte Nachweise. Sein Exitcode beschreibt die Abfrage. Für das Prüfergebnis lesen Sie den gespeicherten Job-Exitcode. Bereinigen entfernt abgeschlossene Datensätze und den zugehörigen Deduplizierungsverlauf.
- Ungültige Ereignisse liefern einen Fehler mit Zeilenangabe; spätere Eingaben laufen weiter. Ungültige Runner-Konfiguration, Speicherfehler, Job-Deadline oder fehlgeschlagener Prüfprozess erzeugen Fehler. Der Runner nutzt Exit 2 für nicht schlüssige Prüfung oder Betriebsfehler, 1 für Richtlinienverstoß im Erzwingungsmodus und 0 für erfolgreiche Ausführung. Eine Probe im reinen Berichtsmodus kann eine klassische Warnung mit Exit 0 liefern. Ein Fixture-Ziel meldet pytest-Urteil, Exitcode und letzte Zusammenfassungszeile. Fehlgeschlagene Tests enden mit 1, pytest-Konfigurations- oder Collection-Fehler mit 2. Bei Batch oder Drain gewinnt der höchste Exitcode. Exit 0 eines eingereihten Produzenten bestätigt nur die Aufnahme.
- Jeder abgeschlossene Probe- oder Driftjob enthält verfügbare TLS-Nachweise, auch wenn das Schreiben eines Metrik-Snapshots fehlschlug. Eine harte Job-Deadline kann eine Prüfung unterbrechen, bevor vollständige Nachweise ausgegeben werden. Beschränken Sie Datenbank- und Logzugriff auf Operatoren, die diese Nachweise bearbeiten.

## Collector und Integrationen

Der separate Rust-Prozess verfolgt NGINX-Logs fortlaufend. Seine Optionen `--poll-ms`, `--retry-ms`, `--retry-max-ms` und `--max-retries` steuern Polling und Wiederherstellung der Quelle pro Collector. Standard sind 100 ms Polling und feste Wiederholung alle 100 ms ohne Begrenzung der Versuche. Erfolgreiches Lesen setzt das Budget aufeinanderfolgender Fehler zurück. Für gedeckelten exponentiellen Backoff können Sie die maximale Verzögerung erhöhen. Bei ausgeschöpftem Budget stoppt der Follower, hält den Metrik-Endpunkt verfügbar und meldet `pqtls_live_log_source_up 0`. Starten Sie ihn nach Korrektur der Quelle neu. Teilweise und fehlerhafte Log-Datensätze verwenden weiterhin den vorhandenen begrenzten Parser und dessen Zähler.

Das GitLab-Pushgateway-Beispiel stellt `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` und `PQTLS_PUSH_TIMEOUT` für curl-Zustellung bereit. Alertmanager verwaltet weiterhin Gruppierung und Zustellung der Slack-Benachrichtigungen. Job-Wiederholungseinstellungen gelten für Prüfungen. Konfigurieren Sie den Benachrichtigungszeitpunkt in der [Slack-Integration](../monitoring/slack/README.md).
