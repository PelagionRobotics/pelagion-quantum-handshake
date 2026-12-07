# Validatiegids voor de TLS-toolkit · 0.8.0

## De drie metingen lezen

| Tool | Waar de waarneming vandaan komt | Een positief resultaat betekent | Een voorbeeld dat de tool niet kan vaststellen |
| --- | --- | --- | --- |
| `pq_tls_server` | Servergroep bij GET- of POST-verzoeken met vaste lengte die een tijdelijke loopbackserver voltooien. | Minstens één verzoek is voltooid, alle waargenomen groepen waren X25519MLKEM768 en de fixture heeft geen handshakefout geregistreerd. | Of het productie-CDN die groep gebruikt. |
| `pqtls-check` | Eén door de probe gestarte TLS 1.3-handshake met geverifieerd certificaat en hostnaam. | Het eindpunt selecteerde X25519MLKEM768 uit het aanbod van de probe op dat netwerkpad. | Of een applicatieclient hetzelfde aanbod doet of het HTTP-verzoek slaagt. |
| `pqtls-collector` | Speciale access-logrecords bij de NGINX TLS-terminator. | Elke toename van `hybrid` staat voor één HTTPS-verzoek waarvan de vastgelegde groep overeenkomt met de hybridetoelatingslijst van de collector. | Het aantal unieke clients of handshakes, of verkeer op een niet-waargenomen CDN-traject. |

**Voorbeeld:** De fixture en probe kunnen allebei hybrid rapporteren terwijl de collector klassieke verzoeken telt. Beide tests gebruikten clients met hybride ondersteuning. Andere clients die dezelfde terminator bereiken kunnen X25519 onderhandelen. Controleer het waargenomen netwerktraject en de clientpopulatie voordat u de metingen tegenstrijdig noemt.

De fixture en probe richten zich op X25519MLKEM768. De collector herkent ook SecP256r1MLKEM768 en SecP384r1MLKEM1024, plus de hex-ID van elk van de drie hybride groepen. Ontbrekend bewijs blijft zichtbaar als `inconclusive` in de Python-tools en als afzonderlijke `missing`-, `unknown`- of ongeldige-recordmetrics in de collector, afhankelijk van wat het log bevatte.

## Reproduceerbare gevallen

| Component en geval | Verwacht bewijs | Hoe getest |
| --- | --- | --- |
| Fixture, GET met query, lege POST en POST van 140,000 bytes | Twee nieuwe verbindingen per geval leveren twee hybride waarnemingen op. De grote body wordt in meerdere reads verzonden. | HTTP-applicatieclient → echte loopback-TLS-helper. |
| Fixture, HTTP-afwijzing | PUT en chunked upload krijgen 501. Een negatieve Content-Length krijgt 400. Beide leveren geen bewijs voor een voltooid verzoek. Een daaropvolgende geldige upload telt als één waarneming. | HTTPS-client uit de standaardbibliotheek en helper. |
| Fixture, mislukte of inactieve TLS | Een TLS-1.2-only-client laat een handshakefout achter. Een geslaagde handshake zonder HTTP-verzoek voegt geen groepswaarneming toe. Een pytest-sessie met een ongebruikte fixture exporteert een niet-sluitende uitkomst. | Echte TLS, plus afzonderlijke pytest-aanroep en controle van het metricsbestand. |
| Fixture, gemengde groepen en parallelle clients | HTTP-succes kan samengaan met een klassieke groep en een mislukte hybride assertion. Waarnemingen van parallelle workers worden één keer geaggregeerd. | Bestaande urllib-/HTTPX- en pytest-xdist-regressietests. |
| Probe, klassieke server | De standaardmodus geeft klassieke JSON en eindigt met 0. Afdwingen geeft dezelfde waarneming en eindigt met 1. Geverifieerde geslaagde probes verzenden geen HTTP-bytes, ook niet als de URL een pad bevat. | CLI-subproces tegen een lokale TLS-server. |
| Probe, verkeerde hostnaam, niet-vertrouwde keten, TLS-1.2-only-server | Verkeerde naam en niet-vertrouwde keten melden `certificate_verification`. Een mismatch van de TLS-versie meldt `tls_handshake`. Afdwingen eindigt met 2. | Lokale certificaten, echte TLS-handshakes en controle van een metricsbestand. |
| Probe, weigering, TLS die blijft hangen, ontbrekend CA-bestand | Meldt respectievelijk `connection_error`, `timeout` of `local_tls_configuration`. De snapshot bevat één niet-sluitende meting en nul positieve metingen. | Gereserveerde loopbackpoort, stille lokale listener of ontbrekend lokaal CA-bestand. |
| Probe, ongeldige argumenten | Ongeldige URL, inloggegevens in de URL, ongeldige poort, niet-positieve of niet-eindige timeout en ongeldige metriclabels falen vóór een verbinding. Een bestaande snapshot blijft behouden. | CLI-parser met verbindingssentinel. |
| Probe, DNS, IPv6-URL-parsing en oudere interpreter | Resolverfout wordt `dns`. Een IPv6-URL tussen blokhaken voldoet aan de verwachte host- en poortcontrole. Ontbrekende groepsinspectie meldt `unsupported_runtime`. | Resolver- en verbindingsstubs voor deterministische tests. Python 3.12 controleert ook daadwerkelijk de runtimecapaciteit. IPv6-netwerken vielen buiten deze run. |
| Collector, levenscyclus van de bron | Volgt standaard nieuwe regels, leest een bestand opnieuw met `--from-start`, zet tellers bij herstart terug, leest een na de start gemaakt logbestand en verwerkt bij rotatie late schrijfacties naar het vorige bestand. | Releasebinary met echte tijdelijke bestanden en HTTP-scrapes. |
| Collector, parsing en labels | Een representatieve bytestroom die bij elke mogelijke grens wordt gesplitst geeft dezelfde totalen. Een record van 512 bytes wordt geaccepteerd, een record van 513 bytes verhoogt de invalid-teller eenmaal en de volgende geldige regel wordt meegeteld. Onbekende waarden blijven in één serie. | Rust-unittests, inclusief ongeldige records en ongeldige UTF-8. |
| Collector, live NGINX | Elke meegeleverde NGINX-logpreset (unbuffered en buffered) telt 1 hybride en 99 klassieke verzoeken. Daarvan gebruiken 98 klassieke verzoeken dezelfde TLS-socket. De gebufferde telling wordt na flush gecontroleerd terwijl NGINX nog draait. Een gewoon HTTP-verzoek en een verbinding met alleen een handshake voegen in deze configuratie geen records toe. | NGINX, OpenSSL, HTTPS-client uit de standaardbibliotheek en een HTTP-scrape van de meegeleverde binary. |
| Alarmregels | Een exact klassiek aandeel van 5% blijft onder de afvuurdrempel. Alleen verkeer zonder bewijs kan het bewijsalarm activeren. Alarmen voor ongeldige records gaan af en herstellen. Eerdere controles omvatten stil verkeer, scrape-fouten, verouderde snapshots en regressies. | Beide Prometheus-regelsuites met synthetische tijdreeksen in `promtool`. |

## Eindpuntafdwinging controleren

De twee optionele NGINX-profielen hebben een afzonderlijke loopback-integratiesuite. Met zowel RSA- als ECDSA P-256-certificaten onderhandelden een client die alleen hybride aanbiedt en een client die aanvankelijk een klassieke key share verstuurt maar hybride aankondigt, allebei X25519MLKEM768. Het voorkeursprofiel bediende op de testlistener ook de TLS 1.3-client met alleen klassieke groepen en de TLS 1.2-client. Het vereiste profiel wees beide af voordat een HTTP-verzoek de handler bereikte. Zie de [beleidsgids](nginx/README.md) voor compatibiliteit en uitrol.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

## Drift op schijf en runtime controleren

Voer `python nginx/test_drift.py --nginx /usr/sbin/nginx` uit in een omgeving met de geïnstalleerde wheel en Python met groepsondersteuning. De test begint met een vereist eindpunt, wijzigt het opgenomen beleid naar voorkeur voor hybrid, laadt opnieuw, herstelt het strikte bestand voordat opnieuw wordt geladen en controleert elke combinatie van schijf- en runtime-uitkomsten. Ook een voorkeursbaseline, onleesbaar/ongeldig bewijs, het geval met een niet-vertrouwd certificaat en de geëxporteerde metrics per dimensie worden gecontroleerd. [Resultaten interpreteren](nginx/DRIFT.md)

## Slack-bezorging lokaal controleren

De [smoketest voor Slack-integratie](monitoring/slack/README.md#verify-locally) gebruikt de native Slack-receiver van Alertmanager en een loopbackvervanger voor de webhook. De test verwacht vier actieve en vier opgeloste Slack-meldingen, plus afzonderlijke bezorging aan een al bestaande receiver. Een niet-gerelateerd controlealarm bereikt alleen de bestaande receiver.

## De suites uitvoeren

Pak de release uit en start in de map `pytest-pqtls`. De volgende opdrachten gaan uit van een POSIX-shell en Python 3.15+ met hybride ondersteuning, gekoppeld aan OpenSSL 3.5+. Voor het installeren van testafhankelijkheden kan netwerktoegang nodig zijn. De TLS-verificatietests gebruiken loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Om een oudere applicatie-interpreter te testen, installeert u dezelfde wheel met de testextras in een aparte Python 3.12-omgeving. Voer pytest uit met `--pqtls-python=/absolute/path/to/the/3.15/python`. De client blijft Python 3.12 en gebruikt zijn eigen TLS-stack. De positieve hybride gevallen vereisen een TLS-bibliotheek met hybride ondersteuning.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

De smokeharness vereist een host met loopbackmogelijkheden, de OpenSSL-CLI en een NGINX HTTP SSL-build met ondersteuning voor de hybride groep. Laat `--nginx` weg om scenario's voor het volgen van bestanden uit te voeren. Voor een andere Unix-architectuur bouwt u vanuit de bron met `cargo build --manifest-path collector/Cargo.toml --release --locked --offline` en gebruikt u `collector/target/release/pqtls-collector` als binary.

## Reikwijdte van verificatie

De Python-suite controleert ook retrybudgetten, behoud van bewijs, stream- en batchuitvoer, transactionele queue-admissie, eventidentiteit, herstel na herstart en jobdeadlines. De suite voor de collectorbinary test de configureerbare retrylimiet van de bron. Zie de [uitvoeringsgids](execution/README.md).

De releaseruns gebruikten x86-64 Linux, Python 3.15.2 en Python 3.12.16 met een afzonderlijke 3.15.2-helper, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 en promtool 2.53.3. De suites valideren gedrag op die configuraties. Productiedoorvoer, loggingoverhead, HTTP/2- of HTTP/3-verkeer en andere TLS-terminators vereisen afzonderlijke metingen.
