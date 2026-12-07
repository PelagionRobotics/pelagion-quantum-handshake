# Drift in configuratie- en runtimebeleid detecteren

Gebruik `pqtls-drift` als u wilt weten of een uitgerolde NGINX-listener nog steeds een goedgekeurd TLS-beleid volgt. Een hybride onderhandeling kan bij zowel het voorkeurs- als het vereiste profiel slagen. Deze controle vergelijkt NGINX-bestanden met een goedgekeurde fingerprint en test het actieve eindpunt afzonderlijk met verse TLS-verbindingen, waaronder een aanbod met alleen klassieke groepen. De controle verzendt geen HTTP-verzoeken, herlaadt NGINX niet en corrigeert het beleid niet.

## Een baseline eenmalig goedkeuren

Installeer de toolkit-wheel op de checker en gebruik voor de runtimetests Python 3.15+ dat is gekoppeld aan hybride-capable OpenSSL 3.5+. De checker heeft hetzelfde NGINX-uitvoerbare bestand, hoofdconfiguratie, prefix, dezelfde rechten en dezelfde bestandssysteemweergave nodig als waarmee de deployment is gevalideerd. Stel `--prefix` in als uw instantie een aangepaste prefix gebruikt. Kies de HTTPS-origin van de listener die u beheert.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Genereer de kandidaat vanuit een beoordeelde, aantoonbaar goede deployment of een gelijkwaardige build die op dezelfde paden is aangekoppeld. Controleer het beoogde beleid, het eindpunt en de digest. Voer een controle uit tegen die aantoonbaar goede listener en sla de geaccepteerde JSON vervolgens op in versiebeheer of als alleen-lezen deploymentartefact. Het vervangen van het goedgekeurde bestand is een afzonderlijke handeling van een operator. Geplande controles lezen alleen het goedgekeurde bestand. Beoordeel bij een bedoelde wijziging een nieuwe kandidaat voordat u deze accepteert.

De JSON bevat de origin, het verwachte profiel, de schemaversie en SHA-256 van de volledige geslaagde `nginx -T`-uitvoer. Er staat geen configuratiedump in. De fingerprint omvat de hoofd- en opgenomen configuratietekst, bestandsnamen en volgorde. Wijzigingen aan opmerkingen of niet-gerelateerde NGINX-directieven melden ook schijfdrift. Inhoud van genoemde certificaten/sleutels, externe omgeving en alternatieve processtartvlaggen vallen buiten die fingerprint. Een ontbrekende of ongeldige configuratie geeft een niet-sluitende schijfuitkomst. [NGINX-opdrachtregelreferentie](https://nginx.org/en/docs/switches.html)

## Na de deployment en periodiek uitvoeren

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Voeg `--ca-file /path/to/private-ca.pem` toe voor private trust roots. Voeg `--connect-ip 192.0.2.10` toe om een specifieke replica te controleren. De client gebruikt nog steeds de hostnaam van de goedgekeurde origin voor SNI en certificaatverificatie. Elke uitvoering kiest één bestemmings-IP voor de aanbiedingen. Een load balancer kan voor elke TCP-verbinding nog steeds andere backends kiezen. Richt u voor zekerheid per replica rechtstreeks op elke relevante backend en houd de metricidentiteit en het bestand gescheiden. Het pad moet TLS beëindigen bij de listener die wordt gecontroleerd.

| Schijf | Runtime | Betekenis |
| --- | --- | --- |
| komt overeen | komt overeen | De fingerprint op schijf komt overeen en de bemonsterde handshakes gedroegen zich zoals verwacht. |
| drift | komt overeen | De bestanden zijn gewijzigd. Een wijziging in afwachting van reload, een niet-gerelateerde wijziging of gedrag buiten de probes kan dit verklaren. |
| drift | drift | De bestanden zijn gewijzigd en een bemonsterde handshake sprak het gedeclareerde beleid tegen. |
| komt overeen | drift | De bestanden komen overeen met de baseline, maar het gecontacteerde eindpunt gedraagt zich anders. Controleer geladen workers, rolloutstatus en het daadwerkelijke TLS-beëindigingspunt. |
| niet-sluitend | willekeurig | De schijfcontrole kon de configuratie niet lezen of valideren. Runtimebewijs blijft beschikbaar als de baseline leesbaar is. |
| willekeurig | niet-sluitend | De probe heeft geen betrouwbare uitkomst, bijvoorbeeld na een verbindings-, vertrouwens- of runtime-capaciteitsfout. |

De JSON bevat een totaaluitslag, onafhankelijke resultaten voor schijf en runtime en beschikbaar bewijs per aanbod. Exitcode 0 betekent dat beide controles overeenkomen, 1 betekent minstens één bevestigde afwijking en 2 betekent onvoldoende bewijs of een ongeldige aanroep. Een bevestigde afwijking krijgt voorrang op een niet-sluitende uitslag in de andere dimensie.

### Wat de runtimetest vaststelt

Beide profielen krijgen een geverifieerde TLS 1.3-client die hybride aankondigt maar eerst een klassieke key share verstuurt. De verwachte selectie is X25519MLKEM768. Beide krijgen ook een TLS 1.3-client die alleen klassieke groepen ondersteunt en X25519, P-256 en P-384 aanbiedt. Een voorkeursendpoint hoort deze client te bedienen. Een vereist endpoint hoort deze af te wijzen. Het vereiste profiel krijgt bovendien een TLS 1.2-poging. Een geverifieerde klassieke of TLS 1.2-succesvolle verbinding bij dat eindpunt is direct bewijs van een beleidsafwijking.

Voor een verwachte afwijzing accepteert de checker specifieke TLS-handshake-fout- of protocolversie-alerts vanaf het gecontacteerde pad. Voor een geslaagde controle is ook een geverifieerde positieve controle nodig. Een timeout, DNS-fout, gesloten verbinding of mislukte certificaatverificatie levert onvoldoende bewijs. TLS-afwijzingen authenticeren de afwijzende peer niet en tonen niet welke specifieke directief de afwijzing veroorzaakte. Resultaten gelden voor nieuwe volledige handshakes met deze aanbiedingen. Ze dekken niet alle groepscombinaties, sessiehergebruik of gedrag op applicatieniveau.

## Alarmeren en herstellen

Plan de controle in uw bestaande runner, bijvoorbeeld elke 10 minuten, en laad `monitoring/pqtls.rules.yml` in Prometheus. Registreer `check: policy_drift` voor de verwachte service/omgeving in de bestaande inventaris als u waarschuwingen bij ontbrekende uitvoeringen wilt. Het meegeleverde snapshotvenster voor versheid is 30 minuten. Gebruik een ander metricsbestand dan voor fixture en endpointprobe.

- `PQTLSPolicyDrift` gaat af bij een verse bevestigde afwijking, met `dimension="disk"` of `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` meldt een verse controle zonder bewijs voor die dimensie.
- `PQTLSCheckMissing` betreft geregistreerde controles die geen verse snapshots meer opleveren.

De [optionele Slack-route](../monitoring/slack/README.md) verwerkt de nieuwe alarmnamen. Werk bij een upgrade zowel de Prometheus-regels als de Slack-fragmenten bij. Een verse overeenkomstige uitvoering wist de driftconditie voor die dimensie. Controleer waarschuwingen over versheid en onbesliste resultaten samen met herstelmeldingen.

Om de reeks van wijzigen, herladen, terugzetten en herstel te reproduceren, installeert u de wheel in een compatibele interpreter en voert u `python nginx/test_drift.py --nginx /usr/sbin/nginx` uit vanuit de toolkithoofdmap. De test wijzigt alleen een tijdelijke lokale NGINX-instantie.
