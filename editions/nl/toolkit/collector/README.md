# pqtls-collector 0.8.0

Een zelfstandige Rust-binary om de sleuteluitwisselingsgroepen te observeren die NGINX voor HTTPS-verzoeken logt. De collector volgt een lokaal bestand en serveert Prometheus-metrics via HTTP. De Python-fixture en deploymentprobe kunnen afzonderlijk worden geïnstalleerd.

## Uitvoeren op een Linux-host

Gebruik vanuit de uitgepakte toolkithoofdmap `bin/linux-x86_64/pqtls-collector` op x86-64 Linux met glibc 2.34+ en libgcc_s. Als het unzip-programma het uitvoerbit heeft verwijderd, voert u `chmod +x bin/linux-x86_64/pqtls-collector` uit. Op andere Unix-doelen bouwt u de crate lokaal met Rust 1.70+.

1. Kopieer `collector/examples/nginx-http.conf` en de aangrenzende map `log-modes/` naar `/etc/nginx/pqtls/` (of de gekozen configuratiemap). Voeg in het NGINX-`http`-blok toe:

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   Voeg in elke HTTPS-server die u wilt meten naast de normale access logs precies één mode-include toe. De standaardconfiguratie gebruikt:

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Vervang voor opt-in naar buffering `unbuffered.conf` op die regel door `buffered.conf`. Gebruik dezelfde modus voor elke server die naar hetzelfde TLS-logpad schrijft. Een bestaande installatie kan buffering ook inschakelen met `buffer=4k flush=1s` in de specifieke TLS-`access_log`-directief. Houd voor dat log één directief aan.

   | Modus | Wanneer de collector elk record kan lezen |
   | --- | --- |
   | Unbuffered (standaard) | Zodra NGINX het verzoekrecord schrijft en de collector het bestand daarna leest. |
   | Buffered (opt-in) | Nadat NGINX zijn buffer van 4 KiB leegt. Bij weinig verkeer voegt dit ongeveer één seconde toe vóór de volgende collectorpoll. Bij meer verkeer kan de buffer eerder vol raken. Een abrupte workerstop kan records in behandeling verliezen. |

   Kies om terug te schakelen `unbuffered.conf` (of verwijder de twee bufferparameters), valideer en herlaad zoals in stap 2. Beide modi gebruiken hetzelfde pad, collectorcommando en dezelfde Prometheus-tellers.

   Als de server access logs van de bovenliggende context erft, herhaal dan de overgeërfde directieven in de server of voeg het collectorlog toe op het bovenliggende niveau. Controleer overschrijvingen van access logs op locationniveau. Laat de NGINX-schrijver en collectorlezer naar hetzelfde bestand verwijzen. Containers moeten de logmap mounten zodat de lezer na rotatie vervangende bestanden kan zien.

2. Voer `nginx -t` uit en herlaad NGINX via uw gebruikelijke deploymentproces. NGINX 1.21.5+ met OpenSSL 3.0+ ondersteunt de variabele voor de onderhandelde groep. Voor daadwerkelijke hybride onderhandeling is ook een groep nodig die door de client en terminator wordt ondersteund. De meegeleverde livetest gebruikte NGINX 1.26.3 met OpenSSL 3.5.9.

3. Start de collector als gebruiker met leesrechten voor het log.

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```

4. Verstuur een HTTPS-verzoek en inspecteer het resultaat in een tweede terminal.

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` betekent dat het bestand bij de laatste poll toegankelijk was. Een geldig voorbeeld is `pqtls_live_requests_total{class="hybrid"} 1`. Verbind Prometheus met `examples/prometheus.yml` in de collectormap. De standaardlistener accepteert lokale scrapes. Gebruik voor externe scrapes `--listen PRIVATE_IP:9469` op een vertrouwd monitoringnetwerk. Het eindpunt serveert gewone HTTP zonder authenticatie.

## Wat wordt geteld

Elk voltooid access-logrecord verhoogt één verzoeksteller. Hergebruik van verbindingen en HTTP/2-multiplexing kunnen veel records opleveren voor één handshake. Mislukte handshakes en TLS-verkeer dat geen access-logrecord produceert vallen buiten deze metric. Beperk het speciale log tot de TLS-terminator die de relevante clients bedient. Als een CDN openbaar TLS beëindigt, observeert een collector aan de origin het origintraject.

| Metric of klasse | Betekenis |
| --- | --- |
| `hybrid` | Toegestane X25519MLKEM768, SecP256r1MLKEM768 of SecP384r1MLKEM1024, op naam of toegewezen TLS-hex-ID. |
| `classical` | Toegestane X25519-, X448-, NIST P-256/P-384/P-521- of FFDHE-groepen, inclusief gangbare aliassen en hun TLS-hex-ID's. |
| `missing` | Het log bevat een lege groep of de NGINX-marker voor een ontbrekende waarde. |
| `unknown` | Het groepsveld heeft een waarde buiten deze lijsten. Dit omvat andere hybride, experimentele en zelfstandige PQ-groepen totdat mappings zijn toegevoegd. |
| `pqtls_live_invalid_records_total` | Volledige regels met een onverwacht schema, ongeldige codering of lengte boven 512 bytes. |
| `pqtls_live_log_source_up` | Gezondheid van het volgen van het bestand tijdens de laatste poll. Nul bij een ontbrekende of onleesbare bron. |

Het speciale formaat is `pqtls1|$ssl_protocol|$ssl_curve`. Het bevat geen clientadressen, URL's, requestbodies of door gebruikers opgegeven labels. NGINX kan de onderhandelde groep op naam of in hexadecimaal loggen. De meervoudige variabele `$ssl_curves` beschrijft groepen die door de client zijn aangeboden. [NGINX SSL-variabelen](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alarmen en operationele grenzen

De [optionele Slack-integratie](../monitoring/slack/README.md) routeert waarschuwingen voor live verkeer en collectorgezondheid via Alertmanager.

Het voorbeeldbeleid waarschuwt als klassiek verkeer vijf minuten lang meer dan 5% van de geclassificeerde verzoeken beslaat, met minstens 100 geclassificeerde verzoeken per voortschrijdend tijdvak van tien minuten. Een aparte regel bewaakt hiaten in groepsbewijs. Behandel drempels als deploymentinstellingen. Een volledig inactief eindpunt met leesbare logs veroorzaakt geen alarm over het groepsaandeel. Gebruik de actieve deploymentprobe van de toolkit als u tijdens inactiviteit een onafhankelijk signaal nodig hebt.

De collector pollt een inactief bestand elke 100 ms en stelt een vaste verzameling series beschikbaar. Het NGINX-log voegt per gelogd verzoek één extra geformatteerd record en de bijbehorende I/O toe. Doorvoer en impact op uw proxy vereisen een workloadspecifieke benchmark.

Configureer NGINX bij rotatie met hernoemen en opnieuw aanmaken om het nieuwe bestand te openen. De collector verwerkt het oude bestand tot het einde en volgt één eerdere inode op late schrijfacties totdat er vijf seconden geen activiteit is of de volgende rotatie plaatsvindt. Geef de voorkeur aan deze rotatiestijl. Bij afkappen en opnieuw groeien kan copytruncate bytes overslaan als dit volledig tussen polls gebeurt. De standaard startpositie is het einde van een bestaand log. Tellers staan in geheugen en worden bij een procesherstart teruggezet. Regels die tijdens downtime zijn geschreven kunnen worden gemist. Gebruik voor bewust opnieuw afspelen `--from-start`; hiermee wordt het huidige bestand vanaf byte nul gelezen. Houd replaymetrics gescheiden van live scrapes.

## Controles bouwen en reproduceren

Vanuit de map `collector` hebben de Rust-build en unittests geen crates van derden nodig.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

De NGINX-test gebruikt beide meegeleverde logmodi met dezelfde collectorbinary. Elke modus krijgt één hybride HTTPS-verzoek en 99 klassieke HTTPS-verzoeken, waaronder 98 op één keep-alive-verbinding. De test verstuurt ook gewone HTTP en opent een TLS-verbinding zonder HTTP te sturen. De test wacht op de volledige telling terwijl NGINX actief blijft, zodat de gebufferde preset de getimede flush test. Zowel NGINX als de OpenSSL-CLI moeten X25519MLKEM768 ondersteunen.

Als het eindpunt bereikbaar is maar alle verzoekaantallen nul zijn, controleer de file-health-gauge, verstuur na de start van de collector een HTTPS-verzoek en controleer of de relevante NGINX-server of location het speciale log produceert. Een probe die alleen een handshake uitvoert levert in de geteste configuratie geen verzoeksample op. Zie de [validatiegids](../TESTING.md) voor start-, replay- en alarmgevallen.

### Retry-instellingen voor logbronnen configureren

Gebruik `--max-retries 0` voor één poging of `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` voor een begrensd herstelvenster. Als u het aantal retries weglaat, blijft herstel mogelijk. Een geslaagde poll zet het aantal opeenvolgende fouten terug. Gebruik `--poll-ms` om de pollinterval bij inactiviteit te wijzigen. Als het retrybudget op is, blijft de metricslistener beschikbaar en staat de bronstatus op nul. Herstart de collector nadat de logbron is hersteld. [Opties voor retries en bezorging](../execution/README.md)
