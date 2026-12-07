# Hybrides TLS in einem laufenden Dienst überprüfen

**Ein praxisorientiertes Recherchepapier für Plattformingenieure und Serviceverantwortliche**  
4. Dezember 2026 · Standards und Implementierungsleitlinien · Unabhängig von jedem Monitoring-Toolkit

## Zusammenfassung

Ein Dienst kann mit einem modernen Client eine hybride Gruppe aushandeln und dennoch Clients akzeptieren, die ausschließlich klassische Gruppen unterstützen. Wir beschreiben, wie ein Betreiber diese Richtlinien anhand einer freigegebenen Konfiguration, eines verifizierten erfolgreichen Handshakes, einer rein klassischen Kontrollverbindung und Beobachtungen auf Anfrageebene unterscheiden kann. Wir verglichen die primären Standards und Implementierungshandbücher mit Loopback-Tests auf NGINX 1.26.3 und OpenSSL 3.5.9. Beide Richtlinien bestanden die positive Prüfung. In dieser Zwei-Profil-Matrix wies nur der strikte Listener die rein klassische TLS-1.3-Kontrolle zurück. Ein separates Experiment zeigte, dass eine flache Gruppenliste mit der Hybridgruppe an erster Stelle weiterhin eine klassische Aushandlung ergeben konnte. Die praktischen Verfahren erfordern NGINX, OpenSSL und eine Shell.

### Was die Standards festlegen

| Autorität | Was sie festlegt | Entscheidung des Betreibers |
|---|---|---|
| NIST FIPS 203 [1] | Den ML-KEM-Algorithmus und seine Parametersätze. | Unterstützte Implementierung und geltende Assurance-Anforderungen auswählen. |
| IETF RFC 9846 und RFC 10024 [2, 3] | TLS 1.3 und drei interoperable benannte ECDHE/ML-KEM-Gruppen. | Zulässige Gruppen, Clientkompatibilität und Ort der Durchsetzung wählen. |
| IANA TLS Supported Groups [4] | Wire-IDs und Empfehlungsstatus im Register. | Unbekannte oder veraltete Werte in Nachweisen unterscheidbar halten. |
| NIST IR 8547 und CSWP 39 Update 1 [5, 6] | Leitlinien zu Migration und kryptografischer Agilität. | Abhängigkeiten inventarisieren, Verantwortliche benennen und reversible Änderungen planen. |

Ein verifizierter, frischer Handshake zeigt, welche Schlüsselaufbaugruppe auf diesem TLS-Abschnitt ausgehandelt wurde. Zertifikatskette, Signaturalgorithmen und Serviceidentität bleiben separate Kontrollen. Prüfen Sie bei regulierten Bereitstellungen das konkrete Modul, die Version und den Betriebsmodus anhand der geltenden Validierung und Sicherheitsrichtlinie. Ein ausgehandelter Gruppenname allein kann diesen Status nicht belegen. [1, 3, 7, 8]

**Umfang.** Das ausgearbeitete Beispiel umfasst frische TCP/TLS-Verbindungen zu einem HTTPS-Terminator. Für QUIC, TLS-Interception, Clientzertifikate, Sitzungswiederaufnahme und Anwendungsautorisierung sind, sofern eingesetzt, jeweils eigene Nachweise erforderlich. Die lokalen Messungen belegen Verhalten einer Build-Kombination. Sie liefern keine Schätzung des Produktionsdurchsatzes.

<!-- page -->

## 1. Für jeden TLS-Abschnitt eine Richtlinie wählen

Listen Sie jeden extern oder intern erreichbaren Listener auf. Notieren Sie für jeden DNS-Namen, Port, Verantwortlichen für TLS-Terminierung, Backend- oder Replikat-IDs, Clientbibliotheken, CA-Bundle, Zertifikatsverantwortlichen und Rollbackkontakt. Zeichnen Sie Browser-zu-CDN- und CDN-zu-Origin-Abschnitte separat. Ein grünes Häkchen am Origin sagt wenig darüber aus, was ein Browser mit dem CDN aushandelt. Nehmen Sie Health-Probes, alte SDKs, Service-Mesh-Sidecars und Batch-Clients in das Kompatibilitätsinventar auf. Legen Sie Prioritäten anhand der Datensensibilität und der erforderlichen Vertraulichkeitsdauer fest. [5, 6]

**Hybrid bevorzugen**, wenn kompatible Clients die Zielgruppe verwenden sollen und bestimmte klassische Clients weiterhin eine Verbindung herstellen dürfen. Dokumentieren Sie jeden freigegebenen Fallback. **Hybrid voraussetzen**, wenn Clients mit anderen Gruppen zurückgewiesen werden müssen und der Serviceverantwortliche die Kompatibilitätskosten akzeptiert. Verwenden Sie einen gestaffelten Listener und einen Canary, bevor Sie die öffentliche Route umstellen. Dies sind Entscheidungen für die Bereitstellung. Für neue Anwendungsprotokolle, die TLS verwenden, gelten separate Leitlinien zur TLS-Version in RFC 9852. [2, 3, 9]

| TLS-1.3-Gruppe | Dezimal / Hex | Von IANA empfohlen |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Alle drei sind in RFC 10024 enthalten. Das N von IANA kann eine spezialisierte Anwendung kennzeichnen. Benennen Sie einen unbekannten Wert niemals in „klassisch“ um und halten Sie historische Kyber-Entwurfsgruppen von den standardisierten Gruppen getrennt. Dieses Paper verwendet X25519MLKEM768 als konkretes Ziel. Ein Client, der nur eine der beiden anderen standardisierten Hybridgruppen unterstützt, fällt außerhalb des strikten Beispiels. [3, 4]

### Tatsächliche Binärdateien vorab prüfen

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Notieren Sie Build- und Laufzeitversionen der Bibliotheken. CLI und Server können mit unterschiedlichen Bibliotheken verknüpft sein. Prüfen Sie, ob die CLI das Ziel aufführt, testen Sie die Konfiguration mit dem bereitgestellten NGINX-Build und bestätigen Sie das Ergebnis mit einer Verbindung. Eine Providerbeschränkung oder Zertifikatsauswahl kann ändern, welche Kombinationen funktionieren. Bewahren Sie bestehende Anforderungen an Zertifikatskette, Hostname und Clientauthentifizierung. [7, 10, 11, 12]

<!-- page -->

## 2. Canary konfigurieren und ausrollen

Die folgenden Fragmente gehören in einen bestehenden HTTPS-Dienst mit funktionierendem Zertifikat und privatem Schlüssel. Verwenden Sie einen dedizierten Test-Listener oder richten Sie dessen Standardserver und alle virtuellen Hosts aus, die die Adresse gemeinsam nutzen. Einige TLS-Direktiven greifen, bevor die Auswahl nach Servername erfolgt. Klären Sie zuerst, wie der Serviceverantwortliche NGINX startet, einschließlich Binärdatei, Konfigurationspfad, Prefix und etwaigen Kommandozeilenüberschreibungen. [10, 13, 14]

**Bevorzugendes Profil.** Prüfen Sie, dass der effektive Listener TLS 1.3 aktiviert, und setzen Sie die Hybridgruppe dann in ein eigenes erstes Präferenztuple. Behalten Sie die freigegebene Mindestprotokollversion des Listeners und die bestehenden Zertifikatseinstellungen bei. Dieses Beispiel erlaubt drei klassische Fallbackgruppen.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

In OpenSSL 3.5 trennt der Schrägstrich Präferenzstufen; Doppelpunkte trennen Elemente derselben Stufe. Ein Client, der Hybrid ankündigt, anfangs aber einen klassischen Schlüsselanteil sendet, kann für das bevorzugte Hybrid einen HelloRetryRequest erhalten. Das kostet bei diesem Handshake eine zusätzliche Rundreise. Die Kontrolle auf der nächsten Seite prüft diesen Unterschied. [2, 10, 11]

**Striktes Profil.** Für einen dedizierten, verwalteten Listener, der einen frischen X25519MLKEM768-Austausch voraussetzt, dient folgende Konfiguration als Beispiel:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Bestätigen Sie das Verhalten nach einem Graceful Reload. Bestehende Verbindungen können von alten Workern abgeschlossen werden. Prüfen Sie bei der Anforderung eines frischen Handshakes, ob eine alte oder neu gespeicherte Sitzung tatsächlich fortgesetzt werden kann. In unserem strikten Test sendete der Server TLS-1.3-Ticketmeldungen, doch ein Wiederverwendungsversuch fiel auf einen neuen Handshake zurück. OpenSSL unterscheidet zustandsbehaftete und zustandslose Tickets. [10, 15, 16]

**Bereitstellen.** Bewahren Sie die freigegebene vorherige Konfiguration und deren Revision auf. Führen Sie `nginx -t` mit der bereitgestellten Binärdatei, dem Prefix und Konfigurationspfad aus. Wenn der Test besteht, laden Sie über den normalen Mechanismus des Dienstes neu, prüfen Sie das Fehlerprotokoll und testen Sie neue Verbindungen je Canary-Replikat. Für Rollback stellen Sie die vorherige Revision wieder her, validieren und laden neu und wiederholen die Messungen. Stimmen Sie jede Lockerung einer strikten Richtlinie mit der zuständigen Person ab. [13, 14, 15]

<!-- page -->

## 3. Belegen, was ein Client tatsächlich ausgehandelt hat

Ersetzen Sie in Bash die Beispielwerte durch den Hostnamen im Zertifikat, die IP-Adresse und den Port eines von Ihnen betriebenen Endpunkts sowie eine vertrauenswürdige CA-Datei. Halten Sie beim Anpinnen eines Replikats den Hostnamen fest. SNI wählt den virtuellen Host. Die Hostnamenprüfung kontrolliert die Zertifikatsidentität. Die explizite Option zum Abbruch bei Fehlern beendet den Test bei Verifizierungsfehlern. [7, 17]

```bash
tls_host=api.example.test
tls_peer=192.0.2.10:443
tls_ca=/path/to/trusted-ca.pem
offer() {
  openssl s_client -connect "$tls_peer" -servername "$tls_host" \
    -verify_hostname "$tls_host" -verify_return_error \
    -verifyCAfile "$tls_ca" -brief -no_ign_eof "$@" </dev/null
}

offer -tls1_3 -groups X25519MLKEM768
offer -tls1_3 -groups '*X25519:X25519MLKEM768'
offer -tls1_3 -groups X25519:P-256:P-384
offer -tls1_2 -groups X25519:P-256:P-384
```

Verwenden Sie für jede Tabellenzeile einen neuen Prozess und bewahren Sie stdout, stderr und Exitcode für jeden Aufruf separat auf. Notieren Sie Datum, Ziel, SNI, Angebot, Zertifikatsprüfung, Protokoll, Gruppe und etwaige TLS-Warnung. Die Gruppe wird getrennt von der Cipher Suite ausgegeben. Unter OpenSSL 3.5.9 zeigte der Hybridlauf „Negotiated TLS1.3 group“ und der klassische Lauf „Peer Temp Key“. Timeout, DNS-Fehler, allgemeiner Verbindungsabbruch oder Zertifikatsfehler sind keine ausreichenden Nachweise einer Durchsetzung. Eine frühe TLS-Warnung authentifiziert ihren Absender nicht; kombinieren Sie sie mit der verifizierten Positivkontrolle auf demselben Pfad. [2, 7, 11, 17]

| Frisches Clientangebot | Bevorzugender Canary, TLS 1.2 erlaubt | Strikter Canary |
|---|---|---|
| Nur Hybrid in TLS 1.3 | Verifiziert hybrid | Verifiziert hybrid |
| TLS 1.3 mit beiden, sendet zuerst X25519-Anteil | Verifiziert hybrid | Verifiziert hybrid |
| Nur klassisch in TLS 1.3 | Verifiziert X25519 | Handshake-Fehler, Alert 40 |
| Nur klassisch in TLS 1.2 | Verifiziert X25519 | Protokollversion, Alert 70 |

Dies sind gemessene Ergebnisse auf den Test-Builds. Mit einer reinen Doppelpunkte-Serverliste handelte die zweite Zeile in einer separaten Kontrolle X25519 aus. Bei festem SNI schlug die Prüfung mit falschem Hostnamen bei der Identitätskontrolle fehl. Ein TLS-1.2-Listener ohne gemeinsam verwendbare ECDHE-Gruppe wies ebenfalls das TLS-1.2-Angebot mit Alert 40 zurück. Prüfen Sie die effektive Protokolleinstellung, bevor Sie eine Version als deaktiviert bezeichnen. Wiederholen Sie die Tests über IP-Familien, Client-Stacks und Replikate hinweg.

<!-- page -->

## 4. Verkehr, Drift und Wiederherstellung beobachten

**Anfragen.** Fügen Sie im `http`-Kontext ein kleines Logformat hinzu und verweisen Sie im TLS-Listener darauf. Bewahren Sie das normale Access-Log des Dienstes ausdrücklich auf, wenn eine neue `access_log`-Direktive ein geerbtes Log überschreibt. Prüfen Sie die endgültige Location, die für die Protokollierung verwendet wird. Ein Datensatz entspricht einer abgeschlossenen protokollierten Anfrage auf dem beobachteten Abschnitt. Keep-Alive kann mehrere Datensätze je Handshake erzeugen. Ein zurückgewiesener Handshake kann keinen erzeugen. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Verwenden Sie das ausgewählte Feld `$ssl_curve`. `$ssl_curves` beschreibt die Clientangebote. Prüfen Sie das Log mit einer abgeschlossenen Anfrage eines bekannten Clients. Akzeptieren Sie hexadezimale IDs ebenso wie Namen; das getestete NGINX schrieb `0x11ec` für Hybrid. Gruppieren Sie fortgesetzte Anfragen getrennt anhand von `$ssl_session_reused`; die gemeldete Gruppe kann sich auf einen früheren Handshake beziehen. Trennen Sie fehlende Felder, unbekannte IDs, Syntaxfehler, klassische und erkannte hybride Gruppen. Überwachen Sie Aktualität des Logs und Zähleränderungen unabhängig von der Prozesslaufzeit. Optionales `buffer=4k flush=1s` bündelt Schreibvorgänge und verzögert deren Sichtbarkeit. Dimensionieren Sie Rotation und Aufbewahrung anhand gemessener Anfragevolumina. [4, 10, 18]

**Drift.** Erfassen Sie die erwartete Richtlinie je Listener und Replikat. Verwenden Sie dieselbe Binärdatei, denselben Prefix, Konfigurationspfad und Start-Flags. Vergleichen Sie erfolgreiche Ausgabe von `nginx -T` mit der freigegebenen Konfiguration desselben Prefix; ein exakter Digest ändert sich auch bei Kommentaren und Dateinamen. Bewahren Sie Roh-Dumps vertraulich auf. Hashen Sie erst, wenn der Befehl erfolgreich war. Prüfen Sie Live-Verhalten separat mit der Matrix. Ein geänderter Datenträger-Fingerabdruck bei passenden Handshakes kann auf eine Änderung vor dem Reload hinweisen. Passender Datenträger und verifizierter klassischer Erfolg an einem strikten Listener sind umsetzbare Drift. Prüfen Sie Replikatauswahl, Reload-Fehler und alte Worker. Zeitstempel und erfolgreicher Test eines anderen Replikats liefern die fehlenden Nachweise nicht. [13, 15]

**Betrieb.** Entscheiden Sie, ob das Service-Level-Ziel Anfragen oder Handshakes betrifft. Verwenden Sie klassifizierte Anfragen als Nenner für einen Alarm zum klassischen Anteil und verfolgen Sie die Nachweisabdeckung separat. Legen Sie Mindestverkehr, Haltezeit und Aktualität für die Betriebsumgebung fest. Bewahren Sie den ersten bestätigten Richtlinienverstoß auf. Wiederholen Sie vorübergehende Transportfehler mit begrenzter Verzögerung, behalten Sie den Versuchsverlauf und machen Sie „inconclusive“ sichtbar. Eine Alarmwiederherstellung sollte frische, zuordenbare Nachweise erfordern. [19]

**Beförderungsnachweis.** Speichern Sie freigegebene Revision, Binärdateien, Vertrauenseinstellungen, Matrix je Peer, Anfragezahlen und Abdeckung. Üben Sie Rollback, langlebige Verbindungen, Sitzungswiederverwendung, Clientkompatibilität und Latenz unter repräsentativer Last. Verwenden Sie für einen Sitzungstest `s_client -sess_out` und `-sess_in` mit einer geschützten temporären Datei und prüfen Sie das gemeldete New/Reused-Ergebnis. Fügen Sie eine fortsetzbare Positivkontrolle hinzu. Behandeln Sie gespeichertes Sitzungsmaterial als vertraulich. [16, 17]

<!-- page -->

## 5. Manuell einen prüfbaren Datensatz führen

**Freigegebene Konfiguration auf dem Datenträger vergleichen.** Verwenden Sie in Bash dieselbe Binärdatei, denselben Prefix, dieselbe Konfiguration und dieselben Berechtigungen wie der Dienst. Führen Sie dies einmal für einen bekanntermaßen guten Canary aus. Nachdem Sie Konfiguration und Handshake-Ergebnisse geprüft haben, speichern Sie den ausgegebenen Digest zusammen mit der freigegebenen Revision. Bewahren Sie den freigegebenen Wert für spätere Prüfungen separat auf und wiederholen Sie den Befehl. Hashen Sie nur stdout. NGINX-Diagnosen gehen an stderr. Bash-`pipefail` überträgt den Fehler eines fehlgeschlagenen Konfigurationsdumps. [13]

```bash
set -o pipefail
nginx_bin=/usr/sbin/nginx
nginx_prefix=/etc/nginx/
nginx_conf=/etc/nginx/nginx.conf
disk_digest() {
  "$nginx_bin" -p "$nginx_prefix" -c "$nginx_conf" -T |
    sha256sum | cut -d ' ' -f 1
}
if digest=$(disk_digest); then
  printf '%s\n' "$digest"
else
  printf '%s\n' 'Disk check inconclusive' >&2
fi
```

Ein passender Digest umfasst Konfigurationstext an denselben Pfaden. Inhalte referenzierter Zertifikate, geladene Prozessversion und Identität des externen Terminators erfordern andere Prüfungen. Bei Builds, auf denen die optionale NGINX-1.31.5+-Control-API bereits aktiviert ist, kann ein berechtigter lokaler Operator die Konfiguration im Arbeitsspeicher des Masters mit `GET /1/control/config` vergleichen. Achten Sie auf Berechtigungen des Sockets und auf die sensible Antwort. Dem früheren Test-Build fehlte diese Funktion. [13, 20]

**Begrenzte Anfragestichprobe zählen.** Verwenden Sie für das dreispaltige Format der vorherigen Seite ein abgeschlossenes Intervall, etwa ein rotiertes, geleertes Logsegment für einen einzelnen Listener. Dieser Befehl gruppiert Protokoll, ausgehandelte Gruppe und Wiederverwendungsstatus, ohne eine vollständige Gruppen-Zulassungsliste vorauszusetzen.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Erfassen Sie Zeilen mit fehlenden Werten, ungültigen Datensätzen und unbekannten Namen ausdrücklich. Normalisieren Sie Gruppen-IDs anhand von IANA und berechnen Sie klassische Anfragen geteilt durch erkannte klassische plus erkannte hybride Anfragen. Erfassen Sie die klassifizierte Anzahl und die Gesamtsumme zusammen mit diesem Anteil. Bei Nenner null melden Sie unzureichenden Verkehr. Eine synthetische, verifizierte HTTP-Anfrage kann unabhängig überprüfen, ob der Logpfad weiterhin neue Beobachtungen aufzeichnet. [4, 10, 18]

**Eine Zeile pro Testpfad führen.** Speichern Sie Revision, Binär- und Provider-Versionen, Zeitpunkt, Replikat/IP, SNI, Angebot, Ergebnis der Ketten-/Hostnamenprüfung, ausgewählte Version und Gruppe oder Fehlergrund. Ergänzen Sie bei Änderungen Vorher-/Nachher-Ergebnisse, Operatorentscheidung und Rollback-Revision. So kann der nächste Engineer Richtlinienänderungen von Änderungen am Client oder Netzwerkpfad unterscheiden.

<!-- page -->

## Referenzen und Methode

Quellen wurden am 4. Dezember 2026 geprüft. Die Empfehlungen für Betreiber fassen Standards, Herstellermechanismen und die genannten Loopback-Kontrollen zusammen. Anforderungen von RFCs, Implementierungsverhalten und lokale Richtlinienentscheidungen haben unterschiedliche Geltungsbereiche. Dies ist ein technischer Leitfaden auf Basis von Primärquellen und interner adversarialer Prüfung.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). ML-KEM-Standard, August 2024. Die Veröffentlichungsseite verlinkt geltende Errata.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, Juli 2026, Standards Track. Abschnitte 4.1–4.4 behandeln Aushandlung und Authentifizierung. Ersetzt RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Hybride Schlüsselaustauschmechanismen, August 2026, Standards Track. Abschnitte 4–7 behandeln Gruppen, Kontext, Sicherheit und Zuweisungen.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Registereinträge 4587–4589 und historische Entwurfseinträge.
5. [NIST IR 8547, final](https://csrc.nist.gov/pubs/ir/8547/final). Übergang zu Post-Quanten-Kryptografiestandards, Oktober 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Considerations for Achieving Crypto Agility, Juni 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Service Identity in TLS, November 2023, Standards Track. Abschnitte 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Validierte Module und veröffentlichte Sicherheitsrichtlinien.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). New Protocols Using TLS Must Require TLS 1.3, Juli 2026, BCP 195.
10. [NGINX HTTP SSL-Modul](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Gruppenauswahl, ausgehandelte und angebotene Variablen, Protokoll, Ticket- und Sitzungsdirektiven.
11. [OpenSSL-3.5-Gruppenkonfiguration](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Gruppen-Tuples, Präferenzen und anfängliche Schlüsselanteile.
12. [OpenSSL 3.5 list](https://docs.openssl.org/3.5/man1/openssl-list/). Auflistung unterstützter Gruppen.
13. [NGINX-Kommandozeilenparameter](https://nginx.org/en/docs/switches.html). Flags für Konfiguration, Prefix, Tests und Dumps.
14. [Auswahl virtueller NGINX-Server](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Schritte für Adresse, Standardserver und SNI-Auswahl.
15. [NGINX steuern](https://nginx.org/en/docs/control.html). Validierung beim Reload, Worker-Übergabe und fehlgeschlagene Änderungen.
16. [OpenSSL-3.5-SSL-Optionen](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). TLS-1.3-Sitzungstickets und SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Peer-Verifizierung, SNI, Gruppen, Sitzungs-Ein-/Ausgabe und Ergebnisprüfung.
18. [NGINX-HTTP-Logmodul](https://nginx.org/en/docs/http/ngx_http_log_module.html). Request-Logging, Location-Auswahl, Pufferung und Flush-Verhalten.
19. [Prometheus-Abfragefunktionen](https://prometheus.io/docs/prometheus/latest/querying/functions/). Counter-Inkremente, fehlende Samples und Bereichsfenster. Alarm-Schwellenwerte in diesem Paper sind Betreiberentscheidungen.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Optionale Schnittstelle für Konfiguration im Arbeitsspeicher und Reload, eingeführt in 1.31.5.
