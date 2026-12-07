# Controles op gebeurtenissen uitvoeren

Installeer de wheel in een Python-omgeving die de probe- en driftcontroles kan uitvoeren. Kopieer `runner.example.json`, vervang de voorbeeldorigin door een origin die u beheert en geef uw beoordeelde baseline en NGINX-paden op. Paden in de argumentenlijst van een target worden opgelost ten opzichte van de map met het register. De runner gebruikt zijn eigen interpreter voor de controles. Het targettype `fixture` voert een vertrouwde pytest-suite uit met de plugin geladen. Laat de argumenten naar uw eigen tests verwijzen, installeer hun afhankelijkheden en stel `PQTLS_PYTHON` in als een aparte helperinterpreter nodig is. Houd de werkboom en tests van het fixturetarget onder dezelfde vertrouwensgrens als een CI-job.

## Een bezorgmodus kiezen

| Modus | Invoer en uitvoering | Uitvoer |
| --- | --- | --- |
| Eventtrigger | Roep `pqtls-run trigger` aan vanuit een geslaagde deploy- of reloadhook. Elk eventtype wordt naar de geconfigureerde targets gerouteerd. | Eén JSON-resultaat per target. De exitcode kan de pipeline blokkeren. |
| Stream | Pipe één JSON-object per regel naar `pqtls-run stream`. Elk volledig event start direct. | Flusht na verwerking van elk event één resultaat per target, zolang stdin open blijft. |
| Batch | Pipe hetzelfde formaat naar `pqtls-run batch --batch-size 25`. Uitvoering start wanneer de batch vol is of invoer sluit. Targets draaien na elkaar. | Eén JSON-object per batch, met resultaten gegroepeerd per invoerevent. EOF flusht de laatste gedeeltelijke batch. |
| Bezorging via wachtrij | Voeg `--queue /path/to/checks.sqlite` toe aan elke invoermodus. Opnames in een batch delen één transactie. | De producer bevestigt na commit. Een aparte lokale worker voert controles uit en slaat resultaten op. |

Geef in een deploymentpipeline elk event een stabiele ID van die pipeline. Verstuur een reloadhook pas nadat de reload is geslaagd.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Een voorbeeldregel is `{"id":"reload-42","type":"nginx.reloaded"}`. Bij het fixturevoorbeeld selecteert het event `ci.test` de meegeleverde uploadsuite als het register in de oorspronkelijke map `execution` staat. Een event levert alleen de ID en het geregistreerde type aan. Operators beheren eindpunten, argumenten en routering via het register. Een CI-stap, servicehook of messageconsumer kan de CLI aanroepen. Een webgerichte eventontvanger vereist een aparte adapter.

## Retry-instellingen

Standaard voeren de Python-controles één keer uit. `retries` bepaalt het aantal **extra pogingen**. Een waarde van 2 staat bijvoorbeeld 3 totale pogingen toe. Configureer een runnerbreed beleid onder `retry`, een override voor een controletype onder `check_types` en optioneel `retry` op elk target. Dictionaries worden in die volgorde samengevoegd. De genoemde bewerking overschrijft daarna de effectieve instellingen voor die bewerking. Een budget per reden kan het totaal verlagen. De `deadline` van een target begrenst de volledige beheerde controle, inclusief retries en backoff (standaard 120 seconden).

| Veld | Betekenis | Standaard |
| --- | --- | --- |
| `retries` | Maximumaantal extra pogingen per bewerking binnen één job | 0 |
| `delay`, `factor`, `cap` | Eerste wachttijd in seconden, vermenigvuldigingsfactor (1 voor vaste vertraging), maximumwachttijd in seconden | 0.25, 2, 10 |
| `jitter` | Fractie van 0 tot 1. Trek elke wachttijd uniform tussen `delay × (1 − jitter)` en de huidige begrensde vertraging. | 0 |
| `operations` | Overschrijf afzonderlijke bewerkingen. Beschikbare namen: `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics` en `helper_start`. | Overnemen |
| `reason_limits` | Extra pogingen toegestaan voor één oorzaak. Gebruik 0 om die oorzaak uit te schakelen. Ondersteund: `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout` en `helper_busy`. | Bewerkingsbudget |

Het voorbeeld staat maximaal één retry toe voor de API-probe na een timeout, maximaal één DNS-retry voor de probereason `dns` voor alle jobs en schakelt retries van de NGINX-configuratiedump uit. De driftresolver gebruikt de afzonderlijke reden `name_resolution`. Bij een reeks gemengde tijdelijke fouten gelden zowel de limieten per reden als het bewerkingsbrede totaal.

Plaats voor zelfstandige tools het binnenste retrybeleid in een eigen JSON-bestand en gebruik de openbare opties hieronder. Omgevingsstandaarden uit `PQTLS_RETRY_JSON` worden met het bestand samengevoegd. De zelfstandige optie `--retries` overschrijft algemene en bewerkingsspecifieke aantallen, maar de limieten per reden blijven gelden. Beheerde jobs gebruiken het opgeloste registerbeleid.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Klassieke onderhandeling, certificaatverificatiefout, expliciete TLS-afwijzing en bevestigde drift zijn terminale waarnemingen voor hun bewerking. Helperretries betreffen alleen het opstarten. Normale controleretries voeren geen pytest-assertion of applicatieverzoek opnieuw uit. Crashherstel kan een volledige wachtrijsuite opnieuw afspelen; kies daarom `--crash-retries 0` voor tests met niet-herhaalbare effecten. Een tijdelijke fout bij het schrijven van snapshots kan publicatie herhalen zonder de handshake te herhalen. Zelfstandige opdrachten schrijven retrywaarschuwingen en fouten bij uitgeput budget als JSON naar stderr. De beheerde runner voegt die diagnoses toe aan het resultaat.

## Wachtrijbeheer en foutafhandeling

Maak de database in een beschrijfbare map op permanente lokale opslag en voer een worker uit op dezelfde host. De producer slaat de argumenten en het opgeloste retrybeleid van elke controle op. Houd de gebruikte CA-, baseline- en configuratiebestanden beschikbaar voor de worker.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Een database accepteert gelijktijdige producers en één worker. Alle targets voor één event gaan samen de wachtrij in. Een event dat de capaciteit overschrijdt retourneert `queue_full` en exit 2. Configureer producers met dezelfde capaciteit en dien een afgewezen event opnieuw in zodra ruimte beschikbaar is. De standaardcapaciteit is 10,000 openstaande jobs.
- Nogmaals dezelfde ID en hetzelfde type aanbieden retourneert `duplicate` zolang het event bewaard blijft. Een conflicterend type retourneert `id_conflict`. Inline-runs worden voor elke invoer uitgevoerd, ook bij herhaalde ID's.
- De worker slaat een voltooid resultaat op voordat het wordt uitgegeven. Bij onderbreking vóór de commit kan de job opnieuw worden uitgevoerd. Standaard is één extra start toegestaan. `--crash-retries 0` registreert bij herstel expliciet een fout voor een onderbroken job. Een proces dat tijdens een controle wordt beëindigd kan het childproces de poging laten afronden. Behandel externe effecten zoals metricpublicatie als herhaalbaar. Deze wachtrij is ontworpen voor lokale verwerking met minstens één uitvoering en begrensd crashherstel.
- `work` verwerkt openstaande jobs en sluit af. `--limit N` begrenst een run en `--follow` wacht op nieuwe events. `result` retourneert de status pending, running of completed, het aantal starts en eventueel opgeslagen bewijs. De exitcode beschrijft de opvraging. Lees voor de controle-uitkomst de opgeslagen exitcode van de job. Pruning verwijdert voltooide records en hun deduplicatiegeschiedenis.
- Ongeldige events leveren een fout met het regelnummer; latere invoer gaat door. Ongeldige runnerconfiguratie, opslagfouten, een jobdeadline of een mislukt controleproces leveren fouten op. De runner gebruikt exit 2 voor een niet-sluitende controle of operationele fout, 1 voor een beleidsovertreding in de afdwingmodus en 0 voor geslaagde uitvoering. Een probe in rapportagemodus kan een klassieke waarschuwing met exit 0 teruggeven. Een fixturetarget rapporteert het pytest-oordeel, de exitcode en de laatste samenvattingsregel. Mislukte tests eindigen met 1; pytest-configuratie- of collectionfouten met 2. Bij een batch of drain wint de hoogste exitcode. Exit 0 van een producer die in de wachtrij schrijft bevestigt alleen opname.
- Elke voltooide probe- of driftjob bevat beschikbaar TLS-bewijs, ook als het publiceren van een metricsnapshot is mislukt. Een harde jobdeadline kan een controle onderbreken voordat volledig bewijs is uitgegeven. Beperk database- en logtoegang tot operators die met dat bewijs werken.

## Collector en integraties

Het afzonderlijke Rust-proces volgt NGINX-logs continu. De opties `--poll-ms`, `--retry-ms`, `--retry-max-ms` en `--max-retries` regelen polling en bronherstel per collector. Standaard wordt elke 100 ms gepolld en wordt onbeperkt opnieuw geprobeerd met een vaste interval van 100 ms. Een geslaagde read zet het budget voor opeenvolgende fouten terug. Stel een hogere maximale vertraging in voor begrensde exponentiële backoff. Bij uitputting stopt de volger, blijft het metricseindpunt beschikbaar en rapporteert `pqtls_live_log_source_up 0`. Herstart de collector nadat de bron is gecorrigeerd. Gedeeltelijke en onjuist gevormde logrecords blijven door de bestaande begrensde parser en tellers lopen.

Het GitLab Pushgateway-voorbeeld biedt `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` en `PQTLS_PUSH_TIMEOUT` voor curl-bezorging. Alertmanager blijft Slack-meldingen groeperen en bezorgen. Jobretryinstellingen gelden voor controles. Configureer de timing van meldingen in de [Slack-integratie](../monitoring/slack/README.md).
