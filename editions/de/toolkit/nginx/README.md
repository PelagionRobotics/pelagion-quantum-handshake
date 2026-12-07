# Hybriden Schlüsselaustausch auf einem NGINX-HTTPS-Endpunkt aktivieren

Ein Serviceverantwortlicher kann festlegen, was neue Verbindungen aushandeln, indem er die NGINX-Instanz konfiguriert, die TLS terminiert. Die Anwendung kann in jeder Sprache geschrieben sein. Wird öffentliches TLS an einem CDN oder einem verwalteten Load Balancer terminiert, konfigurieren Sie diesen Dienst, um die clientseitige Verbindung zu ändern. Ein NGINX-Ursprungsprofil gilt nur für Verbindungen, die diesen Ursprung erreichen.

Diese beiden optionalen Profile verwenden die TLS-Implementierung von OpenSSL. Der Collector kann parallel zu einem der Profile oder unabhängig davon laufen.

| Endpunktrichtlinie | TLS 1.3-Client mit Hybridunterstützung | Client, der nur klassische Gruppen unterstützt |
| --- | --- | --- |
| [Hybrid bevorzugen](policies/prefer-hybrid.conf) | Bevorzugt bei vollständigen Handshakes X25519MLKEM768, wenn der Client die Gruppe anbietet. Ein erneuter Versuch kann eine zusätzliche Handshake-Rundreise verursachen, wenn der Client zunächst nur einen klassischen Schlüsselanteil sendet. | Kann eine zugelassene klassische Gruppe (X25519, P-256 oder P-384) verwenden, vorbehaltlich der Protokoll-, Zertifikat- und Cipher-Richtlinie des Endpunkts. |
| [Hybrid voraussetzen](policies/require-hybrid.conf) | Erfordert TLS 1.3 und X25519MLKEM768. Das Profil deaktiviert zustandslose Sitzungstickets, den Sitzungscache und frühe Daten. Der getestete Listener sendete weiterhin Ticketnachrichten. Bei den Wiederaufnahmeversuchen fanden neue vollständige Handshakes statt. HTTP-Keep-Alive ermöglicht mehrere Anfragen über dieselbe Verbindung. | Der TLS-Handshake schlägt vor HTTP fehl. Das gilt auch für TLS 1.2-Clients und Clients, die nur andere hybride Gruppen unterstützen. |

**Für eine öffentliche API** beginnen Sie mit der bevorzugenden Richtlinie in der Staging-Umgebung. Nehmen Sie SDKs, Zustandsprüfungen und Gateways in den Client-Kompatibilitätstest auf. Dieses Profil legt eine bestimmte Liste von Rückfallgruppen fest; prüfen Sie daher Clients, die von anderen Gruppen abhängen. **Für eine interne API mit verwalteter Clientflotte** verwenden Sie die voraussetzende Richtlinie, nachdem Sie diese Clients überprüft haben. Bestehende Verbindungen können einen Graceful Reload überdauern.

## Ein Profil anwenden

1. Verwenden Sie einen NGINX-HTTP-SSL-Build, der mit OpenSSL 3.5+ verknüpft ist und X25519MLKEM768 unterstützt. Prüfen Sie `nginx -V`. Ein separat installiertes openssl-Kommando kann eine andere TLS-Bibliothek verwenden. Der mitgelieferte Test prüft die tatsächliche NGINX-Binärdatei.
2. Kopieren Sie die gewählte Datei aus `nginx/policies/` in ein von Ihrer Bereitstellung verwaltetes Verzeichnis, etwa `/etc/nginx/pqtls/policies/`. Fügen Sie im HTTPS-`server`-Block ein Include hinzu. Zum Beispiel:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Wählen Sie zum Erzwingen `require-hybrid.conf`. Führen Sie sich überschneidende TLS-Direktiven auf dieser Konfigurationsebene zusammen, sodass jede nur einmal vorkommt. Prüfen Sie geerbte `ssl_conf_command`-Einstellungen auf widersprüchliche Gruppenrichtlinien. Verwenden Sie für das voraussetzende Profil einen eigenen TLS-Listener oder konfigurieren und testen Sie jeden gemeinsam genutzten virtuellen Host einschließlich des Standardservers. Stellen Sie sicher, dass die Anwendung nicht auch über einen unbeabsichtigten Klartext- oder alternativen Eingang erreichbar ist.
3. Prüfen Sie mit `nginx -t`, laden Sie die Konfiguration über Ihren üblichen Bereitstellungsprozess neu und testen Sie anschließend neue Verbindungen. Stellen Sie für ein Rollback die vorherigen Direktiven wieder her und wiederholen Sie Prüfung und Reload. Das Toolkit liefert die Profile inaktiv aus.

## Bereitgestellte Richtlinie überprüfen

Führen Sie `pqtls-check https://your-host --require-hybrid` mit der passenden Vertrauensbasis aus, um einen erfolgreichen hybriden Handshake über diesen Clientpfad zu bestätigen. Diese positive Prüfung kann bei beiden Profilen bestehen. Um die strikte Durchsetzung zu prüfen, testen Sie auch einen Client, der nur klassische Gruppen anbietet. Verwenden Sie denselben Hostnamen, dieselbe Zertifikatsprüfung und denselben Netzwerkpfad wie bei der positiven Prüfung. Bestätigen Sie, dass der strikte Endpunkt den TLS-Handshake zurückweist. Ein DNS-Fehler, eine TCP-Ablehnung oder ein Zertifikatsfehler ist ein anderes Ergebnis.

Der Collector meldet Gruppen abgeschlossener protokollierter Anfragen. Handshakes, die vor HTTP zurückgewiesen werden, erzeugen in der getesteten Konfiguration keinen Access-Log-Eintrag. Verwenden Sie Telemetrie auf Handshake-Ebene am Terminator, wenn Sie abgewiesene Clients zählen müssen. Keines der Profile bietet postquantenresistente Zertifikatssignaturen oder Schutz auf Anwendungsebene. Pflegen Sie die normale Zertifikatskette sowie Authentifizierung und Autorisierung des Endpunkts wie bei Ihrer üblichen Bereitstellung.

## Spätere Richtlinienänderungen erkennen

Verwenden Sie die [Driftprüfung für Datenträger und Laufzeit](DRIFT.md), um eine geprüfte Baseline mit dem effektiven Verhalten eines laufenden Endpunkts zu vergleichen.

## Lokale Tests reproduzieren

Verwenden Sie im Toolkit-Stammverzeichnis Python 3.15+ mit Gruppenunterstützung, die OpenSSL 3.5+-CLI und ein kompatibles NGINX:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Der Test validiert jede mitgelieferte Konfiguration, startet ein isoliertes NGINX auf Loopback mit RSA- und ECDSA-P-256-Testzertifikaten, prüft Hostnamen und Zertifikatsvertrauen, kontrolliert die ausgehandelte Gruppe beim Client und bestätigt, welche Anfragen den HTTP-Handler erreicht haben. Abgedeckt werden ein Client, der nur Hybrid anbietet, ein Client, der Hybrid ankündigt, zunächst aber nur einen klassischen Schlüsselanteil sendet, ein reiner klassischer TLS 1.3-Client und ein TLS 1.2-Client. Diese Prüfungen betreffen vollständige Handshakes. Produktionsleistung, andere TLS-Terminatoren und QUIC erfordern separate Messungen.

[OpenSSL-Gruppenpräferenzen](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX-HTTPS-Konfiguration](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [Auswahl virtueller NGINX-Server](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
