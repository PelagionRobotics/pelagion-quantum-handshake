# pytest-pqtls

Version 0.8.0 ergänzt ein [Live-Dashboard und Berichte zu einzelnen Deployments](visibility/README.md).

Version 0.7.0 ergänzt [konfigurierbare Wiederholungen, Batches, Streams und eine dauerhafte Ereigniswarteschlange](execution/README.md). Lösen Sie benannte pytest-Suites, Bereitstellungsprobes und Driftprüfungen inline aus oder senden Sie sie an einen lokalen Worker. Vorhandene Befehle funktionieren weiterhin eigenständig.

Die optionale [NGINX-Driftprüfung](nginx/DRIFT.md) vergleicht einen geprüften Konfigurationsfingerabdruck mit den Dateien auf dem Datenträger und prüft separat, was der Endpunkt akzeptiert. Sie erkennt, wenn ein voraussetzender Endpunkt unbemerkt klassische Verbindungen zulässt, obwohl normale Clients weiterhin Hybrid aushandeln. Die Prüfung ist in die vorhandenen Prometheus- und optionalen Slack-Alarme integriert.

| Hier starten, wenn Sie wissen möchten … | Auszuführen | Nachweis |
| --- | --- | --- |
| Kann der tatsächliche HTTP-Client unserer Anwendung X25519MLKEM768 aushandeln? | Die pytest-Fixture `pq_tls_server`. Richten Sie den Client auf ihre URL und vertrauen Sie ihrer temporären CA. | Gruppen bei abgeschlossenen Testanfragen sowie von der Fixture erkannte fehlgeschlagene Handshakes. |
| Was handelt der bereitgestellte TLS-Endpunkt mit unserer Probe aus? | Installieren Sie dasselbe Wheel und führen Sie `pqtls-check https://your-host` aus. | Ein verifizierter TLS 1.3-Handshake. Die Probe sendet keine HTTP-Anfrage. |
| Welche Gruppen verwenden Clients auf dieser NGINX-Bereitstellung? | Führen Sie `pqtls-collector` neben dem HTTPS-Access-Log aus und scrapen Sie `/metrics`. | Anfragezahlen nach ausgehandelter Gruppenkategorie an diesem TLS-Terminator. |

Folgen Sie zur Einrichtung dem [Fixture-Beispiel weiter unten](#run-the-demo), dem [Leitfaden zu Probe und Telemetrie](monitoring/README.md) oder dem [Schnellstart für den Collector](collector/README.md). Verwenden Sie zum Vergleichen der Ergebnisse, Reproduzieren der Suites und Prüfen der getesteten Grenzen den [Validierungsleitfaden](TESTING.md).

<a id="run-the-demo"></a>

## Die Demo ausführen

Entpacken Sie das Archiv, öffnen Sie das Verzeichnis `pytest-pqtls` und führen Sie diese Befehle aus. Am einfachsten ist eine Python 3.15+-Installation, die mit OpenSSL 3.5+ verknüpft ist und die hybride Gruppe unterstützt.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

Aktivieren Sie die Umgebung in PowerShell mit `.venv\Scripts\Activate.ps1`. Das Plugin wird über seinen pytest-Einstiegspunkt registriert. Die Installation aus dem Quellcode ist ebenfalls mit `python -m pip install .` möglich.

Das erwartete Ergebnis ist ein erfolgreicher Upload und `{'X25519MLKEM768': 1}`. Um im *selben* Test eine Regression auf einer POSIX-Shell zu demonstrieren, führen Sie Folgendes aus:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Dieser Befehl endet absichtlich mit Code 1. Der Upload liefert 200 zurück; anschließend meldet die Fixture die beobachtete klassische Gruppe. Setzen Sie in PowerShell vor pytest `$env:PQTLS_DEMO_CLASSICAL = "1"` und entfernen Sie die Variable danach mit `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## Die tatsächliche Python-Laufzeit Ihrer Anwendung verwenden

Wenn die Anwendung eine ältere Python-Version nutzt, installieren Sie das Wheel in der Testumgebung der Anwendung. Verweisen Sie den Helfer auf einen separaten geeigneten Interpreter. Nur der Server läuft unter diesem Interpreter.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` legt denselben Pfad für einen CI-Job fest. Der Anwendungsinterpreter kann das Plugin ab Python 3.10 laden und muss die hybride Gruppe unterstützen, damit die positive Demo besteht. Fehlt der Laufzeitumgebung der Anwendung die Hybridunterstützung, ist eine fehlschlagende Assertion das erwartete Ergebnis. Eine Möglichkeit, den Helfer auf einem Entwicklungsrechner bereitzustellen, ist `uv python install 3.15`; verwenden Sie dann den Pfad aus `uv python find 3.15`.

## Zu einem vorhandenen Test hinzufügen

Verwenden Sie den normalen Client Ihrer Anwendung und eine frische Verbindung. Übergeben Sie die Basis-URL der Fixture und ihre temporäre CA über dieselben Konfigurationspfade, die Ihre Anwendung bereits verwendet. Behalten Sie die üblichen Einstellungen für den Schlüsselaustausch bei. Dieses Beispiel setzt eine vorhandene Client-Factory mit diesen Optionen voraus.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

Die Fixture akzeptiert GET und POST mit fester Länge unter jedem Pfad und liefert `200 ok` über HTTP/1.x zurück. Clients müssen Loopback direkt erreichen und der CA der Fixture vertrauen können. Tests, die eine anwendungsspezifische Antwort, HTTP/2 oder Chunked Uploads benötigen, erfordern eine Erweiterung. Jede Fixture-Instanz hat einen eigenen Port, eine eigene CA, einen Helfer und Beobachtungen. Sie schließt die Verbindung nach jeder Antwort und verwirft Request-Bodies.

| Ergebnis | Bedeutung |
| --- | --- |
| Bestanden | Mindestens eine Anfrage wurde abgeschlossen und jede beobachtete Verbindung mit Anfrage handelte die Ziel-Hybridgruppe aus. Die Assertion gibt Gruppenzähler zurück. |
| Klassische Gruppe gemeldet | Die HTTP-Anfrage funktionierte mit klassischem Schlüsselaustausch. Prüfen Sie die TLS-Bibliothek des Clients und die konfigurierten Gruppen. |
| Keine abgeschlossene Anfrage, Handshake-Fehler oder fehlende Gruppe | Der Fixture fehlen eindeutige Nachweise. Die Assertion schlägt fehl und nennt den Grund. |
| Fehler beim Einrichten des Helfers | Prüfen Sie den ausgewählten Interpreter, dessen verknüpftes OpenSSL und die verfügbaren Gruppen. |

Gemessen werden die vom Test verwendeten Verbindungen. Ein Produktions-Load-Balancer oder Proxy kann eine andere Gruppe aushandeln. Die temporäre CA verwendet herkömmliche Zertifikatssignaturen. Produktionsverkehr, postquantenresistente Signaturen und andere Anwendungsprotokolle erfordern eigene Prüfungen.

## Prototyp-Tests reproduzieren

Installieren Sie die zusätzlichen Testabhängigkeiten in derselben Umgebung wie pytest und führen Sie anschließend Folgendes aus:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

Die Tests decken urllib und HTTPX, hybride und klassische Clients, gemischte Verbindungen, fehlende Anfragen, Zertifikatsablehnung, Einrichtungsfehler und den Abbau nach einer Assertion ab. Das Beispiel führt den Upload mit den normalen Client-Standardwerten aus. Um das enthaltene Wheel neu zu erstellen, führen Sie `python -m pip wheel --no-deps . -w dist` aus.
