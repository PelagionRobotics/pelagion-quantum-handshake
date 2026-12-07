# Toolkitwaarschuwingen naar Slack sturen

Schakel deze integratie in als uw team een Slack-bericht wil wanneer een TLS-alarm afgaat en nog een wanneer het wordt opgeheven. Prometheus evalueert de toolkitregels. Alertmanager groepeert de meldingen en bezorgt ze aan het kanaal dat bij een Slack incoming webhook hoort. Slack-bezorging staat los van het NGINX-verzoekpad. De collector, probe en fixture kunnen allemaal draaien zonder Slack.

## Een kanaal verbinden

1. Schakel Incoming Webhooks in voor een Slack-app in uw workspace. Kies **Add New Webhook to Workspace**, selecteer het doelkanaal en autoriseer de app. Een moderne incoming webhook is aan dat kanaal gekoppeld. [Slack incoming webhook instellen](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Sla de volledige webhook-URL op als secret en mount deze als bestand dat Alertmanager kan lezen op `/run/secrets/pqtls-slack-webhook`. Het bestand bevat alleen de URL. Als uw secret elders wordt gemount, wijzigt u `api_url_file` in de receiver. Plaats de URL niet in Git of CI-artefacten.
3. Voeg [receiver.yml](receiver.yml) samen met de lijst **receivers** in uw bestaande Alertmanager-configuratie. Wijzig de voorbeeldkanaalnaam zodat die overeenkomt met het kanaal dat voor die webhook is geautoriseerd. Voeg [route.yml](route.yml) toe aan **route.routes**, vóór bestaande childroutes die dezelfde alarmen kunnen verwerken. Beide bestanden zijn YAML-lijstfragmenten. [Alertmanager-configuratie](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Voer `amtool check-config /path/to/alertmanager.yml` uit op de volledige configuratie en herlaad Alertmanager via uw gebruikelijke deploymentproces. Controleer bij een bestaande installatie ook de routering voor uw servicelabels met `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Laad de [fixtureregels en proberegels](../pqtls.rules.yml) en/of de [live collectorrules](../../collector/examples/pqtls-live.rules.yml) van de toolkit in Prometheus. Zorg dat Prometheus waarschuwingen doorstuurt naar Alertmanager. Hergebruik de bestaande verbinding als die er al is. Een minimaal Prometheus-voorbeeld voor services op dezelfde host:

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Gebruik voor afzonderlijke containers of machines het Alertmanager-serviceadres dat vanuit Prometheus bereikbaar is. Bestaande silences, inhibitierules en tijdvensters voor meldingen blijven gelden.

## Wat verschijnt in Slack

| Bron | Voorbeeldalarm | Context in bericht |
| --- | --- | --- |
| Deploymentprobe | `PQTLSHybridRegression` | Service, omgeving, controle en de samenvatting van de regel |
| Pytest-fixture met ingeschakelde metrics | `PQTLSClassicalObserved` | Service, omgeving, controle en de samenvatting van de regel |
| Beleidsdrift | `PQTLSPolicyDrift` | Service, omgeving, controle en de getroffen dimensie (schijf of runtime) |
| Live NGINX-collector | `PqTlsLiveClassicalShareHigh` | Job en instantie indien aanwezig, plus de samenvatting van de regel |

Tijdens een incident begint de berichttitel met `FIRING`; wanneer het alarm is opgeheven begint die met `RESOLVED`. Een opgeloste melding betekent dat de regelvoorwaarde niet meer geldt. Het bewijst bijvoorbeeld niet dat elke client nu hybride onderhandelt.

De route komt overeen met toolkitalarmnamen met de prefixen `PQTLS` en `PqTlsLive`. De route wacht 30 seconden op een eerste groep, bundelt volgende wijzigingen met intervallen van vijf minuten en stuurt na vier uur een herinnering voor aanhoudende alarmen. Operators kunnen deze instellingen wijzigen. Met `continue: true` kunnen ook latere overeenkomende siblingroutes meldingen sturen. Een bovenliggende receiver die alleen als fallback wordt gebruikt, wordt overgeslagen zodra een childroute overeenkomt. Als ook uw bestaande bestemming deze alarmen moet ontvangen, maakt u die een expliciet passende sibling of voegt u de Slack-configuratie toe aan de juiste bestaande receiver. Controleer in de samengevoegde routeringsboom zowel een toolkitalarm als een niet-gerelateerd alarm.

Verwijder om Slack uit te schakelen de Slack-childroute en de receiver en herlaad vervolgens. Maak voor een kanaalwijziging een webhook die voor het nieuwe kanaal is geautoriseerd en werk het gemounte secret en de receiverconfiguratie bij.

<a id="verify-locally"></a>

## Lokaal controleren

Voer dit vanuit de uitgepakte toolkithoofdmap uit met Alertmanager en amtool beschikbaar:

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

De test valideert een samengevoegde configuratie, start een echte Alertmanager, dient synthetische alarmen in via de API en inspecteert de Slack-attachmentpayloads die bij een lokale HTTP-server aankomen. De test controleert actieve en opgeloste meldingen voor alle vier bronnen, behoudt een eerdere bestemming en sluit een niet-gerelateerd alarm uit van Slack. De test verkort de groeperingsintervallen en heeft geen Slack-inloggegevens nodig. Voor live Slack-bezorging zijn de webhook van uw kanaal en een ingeschakelde deployment vereist.
