# Dashboard- en uitrolrapporten

## Live Grafana-dashboard

Voer op een Linux-host met Docker Compose en Python 3 `sh visibility/start.sh` uit vanuit de uitgepakte toolkit. Meld je aan als `admin` met het initiële wachtwoord in `visibility/.env`. Open **TLS migration evidence** op `http://127.0.0.1:3000/d/pqtls-overview`. Het starts script richt Grafana, Prometheus en een textfile-exporter in op loopback. Houd het omgevingsbestand privé. Persistente volumes bewaren de Grafana- en Prometheus-gegevens. Gebruik `docker compose stop` in de map visibility om de stack te stoppen.

Start de Rust-collector op dezelfde host naast NGINX. Het standaard scrape-adres is `127.0.0.1:9469`. Stel de service-/environmentlabels in `visibility/prometheus/collectors.json` in en de verwachte controles in `visibility/prometheus/expected.rules.yml`. Schrijf fixture-, endpoint- en drift-snapshots naar aparte `.prom`-bestanden in `visibility/snapshots/`, of stel `PQTLS_SNAPSHOT_DIR` in op een bestaande leesbare map voordat je start. Gebruik dezelfde service en environment bij het maken van de snapshots. Herstart Prometheus na wijzigingen aan de regels. De voorbeeldinventaris is uploads-api/staging.

Het dashboard toont fixture- en endpointobservaties, drift op schijf/runtime, bewijsleeftijd, live verkeer, klassiek aandeel, bron-/scrapegezondheid en ontbrekende verwachte controles. Panels vereisen bewijs van de geconfigureerde bronnen. Importeer voor een bestaande Grafana-instantie `grafana/dashboards/pqtls.json` uit deze map, configureer een Prometheus-databron met UID `pqtls-prom` en voeg de scrape-jobs en inventarisregels samen met je Prometheus-configuratie. Loopback-URL's in de meegeleverde compose-configuratie veronderstellen Linux host networking.

## Eén HTML- en PDF-rapport per uitrol

Installeer de wheel met de reports-extra, inclusief ReportLab. Verzamel de volgende bestanden van dezelfde uitrol in een nieuwe bewijsmap. Behoud de oorspronkelijke proces-exitcodes, ook voor mislukte controles. Alle bronnen zijn optioneel. Ontbrekende bronnen worden in beide rapporten vermeld.

| Bron | Invoerbestanden |
|---|---|
| Fixture | `fixture.prom` uit pytest en `fixture.exit` met de pytest-exitcode |
| Endpoint-probe | `probe.prom` en `probe.exit`; optioneel `probe.json` uit stdout |
| Driftcontrole | `drift.prom` en `drift.exit`; optioneel `drift.json` uit stdout |
| Collector | `collector.prom` van één geslaagde scrape van de bedoelde collector en `collector.time` met de verzameltijd in Unix-seconden |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Open `report.html` in een browser, deel `report.pdf` of inspecteer `report.json`. De uitvoermap moet nieuw zijn. Een voltooid rapport kan ontbrekend, verouderd of onvolledig bewijs tonen. De status van het rapportcommando beschrijft het genereren van artefacten; het oorspronkelijke resultaat van de controles bepaalt het pipelinebeleid. Het standaard versheidsvenster is 1,800 seconden. Gebruik `--max-age` om dit te wijzigen en `--since` om bewijs te vereisen dat na een specifiek uitroltijdstip is verzameld. Collectortellingen gelden voor de huidige proceslevensduur; gebruik Grafana's tijdvensterpanelen om verkeerswijzigingen te zien.

Stel voor GitLab `PQTLS_REPORTS=1` in bij een job die de meegeleverde `.pqtls-check`-template uitbreidt en installeer de reports-extra in de runner-image. De job schrijft HTML, PDF en JSON onder de bewaarde artefacten in `pqtls-result/`. Stel `PQTLS_EXTRA_EVIDENCE` in op de artefactmap van vertrouwde fixture-, drift- en collectorjobs voor dezelfde uitrol. De job verzamelt zelf het endpointbewijs. De templates en voorbeeldrapporten versturen geen berichten naar externe werkruimten.
