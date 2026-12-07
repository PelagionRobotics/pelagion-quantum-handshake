# TLS-migratie monitoren

Het pakket voert na een deployment een eenmalige controle uit of exporteert bewijs van een bestaande pytest-run. De twee bronnen hebben verschillende `check`-labels. Elke bron publiceert een snapshot voor een stabiele service en omgeving. Applicatieprocessen hebben geen monitoringagent of SDK nodig.

## Uitproberen op een uitgerolde HTTPS-service

Voer dit uit in de omgeving met de geïnstalleerde wheel en Python 3.15+, gekoppeld aan hybride-capable OpenSSL 3.5+. Vervang de voorbeeld-URL door uw service. Geef met `--ca-file` een private trust root op.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

De opdracht doet één TLS 1.3-handshake, valideert de certificaatketen en hostnaam en print JSON met de onderhandelde groep, duur en een begrensde reasoncode. Er wordt geen HTTP-verzoek verzonden. Een representatieve klassieke uitslag is `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. DNS-fout, timeout, ongeldig certificaat, TLS-fout en een ongeschikte lokale runtime krijgen verschillende reasoncodes en de uitkomst `inconclusive`. Een eindpunt dat TLS-1.2-only is levert ook een niet-sluitende TLS 1.3-handshake op. De probe biedt één hybride groep, X25519MLKEM768, naast drie klassieke groepen aan. De uitslag beschrijft de geselecteerde groep op het geteste pad, inclusief eventuele TLS-terminator.

Standaard geven alle succesvol gerapporteerde bevindingen exitcode 0. Voeg `--require-hybrid` toe om 1 te retourneren bij een klassieke uitkomst of 2 bij een niet-sluitende uitkomst. Invoer- en uitvoerfouten laten de opdracht nog steeds mislukken. Het metricsbestand wordt vóór de beleidsexit geschreven, zodat CI het bewijs van een mislukte controle kan publiceren.

### De probe-uitvoer interpreteren

| JSON-resultaat en reden | Betekenis en volgende controle |
| --- | --- |
| `hybrid / negotiated` | Deze probe onderhandelde X25519MLKEM768. Lees `group` voor de waarde. |
| `classical / negotiated` | Het eindpunt en de probe selecteerden een aangeboden klassieke groep. Inspecteer het groepsbeleid bij de terminator die deze probe bereikte. |
| `inconclusive / certificate_verification` | Controleer de trust chain en de hostnaam in de URL. |
| `inconclusive / tls_handshake` | De onderhandeling is mislukt. Een eindpunt dat TLS-1.2-only is is een reproduceerbare oorzaak. |
| `inconclusive / dns`, `connection_error` of `timeout` | Controleer naamresolutie, bereikbaarheid en reactiesnelheid van de handshake vanaf de probehost. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration` of `unrecognized_group` | Controleer de probe-interpreter, CA-file, groepsondersteuning en waar beschikbaar de gerapporteerde groep. |

Een niet-nul exit met `--require-hybrid` kan nog steeds een volledig JSON-resultaat en snapshot opleveren. Een ongeldig commandlineargument eindigt met code 2 voordat bewijs wordt verzameld. Publiceer alleen een snapshot die door de huidige aanroep is geschreven. Zie de [validatiegids](../TESTING.md) voor reproductieopdrachten en verwachte resultaten.

## De bestaande pytest-controle exporteren

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` kan nog steeds naar een afzonderlijke geschikte helperinterpreter verwijzen. Zonder `--pqtls-metrics-file` verzendt pytest geen telemetrie. Als dit wel is ingesteld, schrijft alleen de controller de laatste snapshot, inclusief tellingen van xdist-workers. Selecteer de integratietests die de workload vertegenwoordigen. De eigen opzettelijke fallback- en trust-failuretests van het prototype leveren die waarnemingen op als ze zijn opgenomen. De pytest-exitcode blijft door testassertions bepaald. Een niet-gerelateerde applicatieassertion kan mislukken, ook als de handshake hybride was.

## Metrics

| Metric | Betekenis van een sample |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Gauge met het aantal waarnemingen van de laatste run. Resultaat is hybrid, classical of inconclusive. Een eindpuntcontrole levert één waarneming op. Voor de fixture levert een voltooide verbinding met verzoek één waarneming op. Handshakefouten en fixtures zonder bewijs tellen als inconclusive. Een gemengde run kan meerdere uitkomsten rapporteren. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Unix-voltooiingstijd. Gebruik deze gauge om een zojuist voltooide controle te onderscheiden van een oude snapshot die nog wordt gescrapet. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Verstreken tijd voor de eindpuntcontrole, inclusief het opzetten van de verbinding, of de verstreken pytest-sessietijd voor de fixture. |

`check` is `deployed_endpoint` of `client_fixture`. Houd één producer en één doel aan per service/omgeving/check-identiteit. Gebruik afzonderlijke stabiele servicenamen voor onafhankelijk gemonitorde eindpunten. Hostnamen, URL's, pipeline-ID's, commits, gebruikers en ruwe foutmeldingen worden weggelaten uit metriclabels. Bewaar gedetailleerde diagnostiek in het JSON-jobartefact. Deze samples vertegenwoordigen synthetische controles en testverkeer. Werkelijke hybride adoptie bij eindgebruikers vereist aparte verkeersmetingen bij de TLS-terminator.

## Driftmonitoring

Installeer voor onafhankelijke alarmen over schijf- en runtimebeleid de [optionele driftcontrole](../nginx/DRIFT.md). Registreer verwachte controles onder de stabiele identiteit `policy_drift` voor meldingen over ontbrekende runs.

## Verbinden met Prometheus en Alertmanager

Volg de [optionele Slack-installatie](slack/README.md) om toolkitalarmen naar een kanaal te routeren en herstelmeldingen te ontvangen.

**Persistente runner.** Als de host al Node Exporter draait, stelt u het metricspad in op een uniek `.prom`-bestand in de geconfigureerde textfile-collectormap. De tool vervangt het bestand atomair. Gebruik een apart pad per service, omgeving en controle. Serialiseer op een gedeeld bestandssysteem schrijfacties per identiteit.

**Kortlevende CI-runner.** De meegeleverde [GitLab-template](../ci/gitlab-pqtls.yml) kan elk resultaat via HTTPS PUT publiceren naar een Prometheus Pushgateway. Zonder `PQTLS_PUSHGATEWAY` bewaart de runner alleen lokale CI-artefacten. Configureer de gatewaytoegang en trust roots van de runner. Configureer Prometheus om de gateway te scrapen en laad daarna de onderstaande regels. Het platformteam kan de geïnstalleerde wheel, Python-runtime en curl in het gedeelde CI-image plaatsen. Voorbeeldjob na opnemen van de template:

```yaml
check_uploads_tls:
  extends: .pqtls-check
  stage: verify
  needs:
    - job: deploy_staging
      artifacts: true
  variables:
    PQTLS_SERVICE: uploads-api
    PQTLS_ENVIRONMENT: staging
    PQTLS_ENFORCE: "0"
```

Declareer de `verify`-stage tussen stagingdeployment en promotie. De deployjob exporteert `DEPLOYED_URL` met een dotenv-report. Geef de gateway-URL op via platformconfiguratie. Activeer de gate indien nodig met `PQTLS_ENFORCE=1`. Houd het netwerkpad en de authenticatie van de runner tussen runs gelijk. Verwijder bij buitengebruikstelling de inventarisregel van de ingetrokken service en de gatewaygroep of textfile.

Laad [pqtls.rules.yml](pqtls.rules.yml) via Prometheus `rule_files`. Kopieer voor geplande controles [expected.example.yml](expected.example.yml) en registreer de service-/omgeving-/controle-identiteiten die u daadwerkelijk verwacht. Verbind Prometheus met uw bestaande Alertmanager en routeer alarmen op basis van `severity` en `service`.

| Alarm | Trigger en actie voor operator |
| --- | --- |
| `PQTLSHybridRegression` | Hoog. Een verse controle zag klassieke uitwisseling nadat voor dezelfde identiteit in de afgelopen 24 uur een hybrid-only run is geregistreerd. Onderzoek de deployment en TLS-configuratie. |
| `PQTLSClassicalObserved` | Waarschuwing. Een verse controle zag klassieke uitwisseling zonder die recente geverifieerde baseline. Controleer de migratiedekking. Dit alarm wordt onderdrukt wanneer het regressiealarm van toepassing is. |
| `PQTLSCheckInconclusive` | Waarschuwing. Een verse run bevat een mislukte handshake of ontbrekend bewijs. Lees de probe-JSON of pytest-fout voor de oorzaak. |
| `PQTLSCheckMissing` | Waarschuwing. Een verwachte controle heeft geen sample nieuwer dan 30 minuten, gedurende 5 minuten achtereen. Dit omvat ook een geregistreerde controle die nooit heeft gerapporteerd. Controleer runner, publicatie en scraping. |

De meegeleverde drempels gaan uit van een periodieke controle ongeveer elke 10 minuten. Een job die alleen bij deploy draait kan terecht dagen inactief zijn. Registreer die alleen voor alarmen bij ontbrekende data als u ook een regelmatig schema instelt, of pas de vensters aan dat schema aan. Verse waarnemingen wissen de bijbehorende conditie wanneer regels worden geëvalueerd. Snapshotverzameling kan een kortstondige overgang tussen scrapes missen; CI-JSON-artefacten bewaren elke uitvoering.

## De regels controleren

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

De scenario's omvatten de eerste klassieke waarneming, bevestigde regressie, herstel, een niet-sluitende waarneming, een verouderde snapshot en een service die nooit heeft gerapporteerd. Gebruik voor de actuele dekking in Grafana een Prometheus-tabel van `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`. Gebruik voor de leeftijd van een controle in seconden `time() - pqtls_last_run_timestamp_seconds`.

Referenties: [Prometheus-metrics voor batchjobs](https://prometheus.io/docs/practices/pushing/), [alertingregels](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [regeltests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
