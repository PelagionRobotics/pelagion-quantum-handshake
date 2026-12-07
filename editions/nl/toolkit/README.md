# pytest-pqtls

Versie 0.8.0 voegt een [live dashboard en rapporten per deployment](visibility/README.md) toe.

Versie 0.7.0 voegt [configureerbare retries, batches, streams en een duurzame eventqueue](execution/README.md) toe. Start benoemde pytest-suites, deploymentprobes en driftcontroles inline of stuur ze naar een lokale worker. Bestaande opdrachten blijven zelfstandig werken.

De optionele [NGINX-driftcontrole](nginx/DRIFT.md) vergelijkt een beoordeelde configuratiefingerprint met de bestanden op schijf en controleert afzonderlijk wat het eindpunt accepteert. De controle detecteert een vereist eindpunt dat stilzwijgend klassieke verbindingen toestaat terwijl normale clients nog steeds hybride onderhandelen. De controle integreert met de bestaande Prometheus- en optionele Slack-waarschuwingen.

| Begin hier als u wilt weten… | Uitvoeren | Bewijs |
| --- | --- | --- |
| Kan de daadwerkelijke HTTP-client van onze applicatie X25519MLKEM768 onderhandelen? | De pytest-fixture `pq_tls_server`. Richt de client op de URL en vertrouw de tijdelijke CA. | Groepen van voltooide testverzoeken en mislukte handshakes die door de fixture zijn gezien. |
| Wat onderhandelt het uitgerolde TLS-eindpunt met onze probe? | Installeer dezelfde wheel en voer `pqtls-check https://your-host` uit. | Eén geverifieerde TLS 1.3-handshake. De probe verzendt geen HTTP-verzoek. |
| Welke groepen gebruiken clients op deze NGINX-deployment? | Voer `pqtls-collector` naast het HTTPS-toegangslog uit en scrape `/metrics`. | Verzoekaantallen per klasse van onderhandelde groep bij die TLS-terminator. |

Volg voor de installatie het [fixturevoorbeeld hieronder](#run-the-demo), de [gids voor probe en telemetrie](monitoring/README.md) of de [snelle start voor de collector](collector/README.md). Gebruik de [validatiegids](TESTING.md) om resultaten te vergelijken, suites te reproduceren en de geteste beperkingen te bekijken.

<a id="run-the-demo"></a>

## De demo uitvoeren

Pak het archief uit, open de map `pytest-pqtls` en voer deze opdrachten uit. De eenvoudigste configuratie gebruikt Python 3.15+ dat is gekoppeld aan OpenSSL 3.5+ met de hybride groep beschikbaar.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

Activeer de omgeving in PowerShell met `.venv\Scripts\Activate.ps1`. De plugin wordt geregistreerd via het pytest-entrypoint. Installatie vanuit de broncode is ook mogelijk met `python -m pip install .`.

Het verwachte resultaat is een geslaagde upload en `{'X25519MLKEM768': 1}`. Om op een POSIX-shell een regressie in dezelfde test te demonstreren, voert u het volgende uit:

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Deze opdracht eindigt opzettelijk met code 1. De upload retourneert 200 en daarna rapporteert de fixture de waargenomen klassieke groep. Stel in PowerShell vóór pytest `$env:PQTLS_DEMO_CLASSICAL = "1"` in en verwijder de variabele daarna met `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## De daadwerkelijke Python-runtime van uw applicatie gebruiken

Als de app een oudere Python-versie gebruikt, installeert u de wheel in de testomgeving van de app. Wijs de helper naar een afzonderlijke geschikte interpreter. Alleen de server draait onder die interpreter.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` stelt hetzelfde pad in voor een CI-job. De app-interpreter kan de plugin laden op Python 3.10+ en moet de hybride groep ondersteunen om de positieve demo te laten slagen. Als de runtime van uw app geen hybride ondersteuning heeft, is een falende assertion het verwachte resultaat. Een manier om de helper op een ontwikkelmachine beschikbaar te maken is `uv python install 3.15`; gebruik vervolgens het pad uit `uv python find 3.15`.

## Aan een bestaande test toevoegen

Gebruik de normale client van uw applicatie en een verse verbinding. Geef de basis-URL en tijdelijke CA van de fixture door via dezelfde configuratiepaden die uw applicatie al gebruikt. Behoud de gebruikelijke instellingen voor sleuteluitwisseling. Dit voorbeeld gaat uit van een bestaande client factory met die opties.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

De fixture accepteert GET en POST met vaste lengte op elk pad en retourneert `200 ok` via HTTP/1.x. Clients moeten loopback rechtstreeks kunnen bereiken en de CA van de fixture vertrouwen. Tests die een applicatiespecifiek antwoord, HTTP/2 of chunked uploads nodig hebben vereisen een uitbreiding. Elke fixture-instantie heeft een eigen poort, CA, helper en waarnemingen. De fixture sluit de verbinding na elk antwoord en verwerpt requestbodies.

| Resultaat | Betekenis |
| --- | --- |
| Geslaagd | Minstens één verzoek is voltooid en elke waargenomen verbinding met verzoek onderhandelde de beoogde hybride groep. De assertion retourneert groepstellingen. |
| Klassieke groep gemeld | Het HTTP-verzoek werkte met klassieke sleuteluitwisseling. Controleer de TLS-bibliotheek van de client en de geconfigureerde groepen. |
| Geen voltooid verzoek, handshakefout of ontbrekende groep | De fixture heeft geen overtuigend bewijs. De assertion mislukt en meldt de reden. |
| Fout bij het opzetten van de helper | Controleer de gekozen interpreter, het gekoppelde OpenSSL en de beschikbare groepen. |

Dit meet de verbindingen die door de test zijn gebruikt. Een productie-load balancer of proxy kan een andere groep onderhandelen. De tijdelijke CA gebruikt conventionele certificaat-handtekeningen. Productieverkeer, postkwantumhandtekeningen en andere applicatieprotocollen vereisen eigen controles.

## De prototypetests reproduceren

Installeer de extra testafhankelijkheden in dezelfde omgeving als pytest en voer daarna uit:

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

De tests omvatten urllib en HTTPX, hybride en klassieke clients, gemengde verbindingen, geen verzoeken, certificaatafwijzing, setupfouten en teardown na een assertion. Het voorbeeld voert de upload uit met de normale standaardinstellingen van de client. Bouw de meegeleverde wheel opnieuw met `python -m pip wheel --no-deps . -w dist`.
