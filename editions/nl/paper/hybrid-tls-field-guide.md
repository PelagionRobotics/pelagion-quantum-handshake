# Hybride TLS in een actieve dienst verifiëren

**Een praktisch onderzoeksrapport voor platformtechnici en service-eigenaren**  
4 december 2026 · Standaarden en implementatierichtlijnen · Onafhankelijk van elke monitoringtoolkit

## Samenvatting

Een dienst kan met een moderne client een hybride groep onderhandelen en toch clients accepteren die alleen klassieke groepen ondersteunen. We beschrijven hoe een beheerder dit beleid kan onderscheiden met een goedgekeurde configuratie, een geverifieerde geslaagde handshake, een klassieke controleclient en observaties op verzoekniveau. We vergeleken de primaire standaarden en implementatiehandleidingen met loopbacktests op NGINX 1.26.3 en OpenSSL 3.5.9. Beide beleidsprofielen slaagden voor de positieve controle. Bij de vergelijking van deze twee profielen wees alleen de strikte listener de TLS 1.3-controleclient met uitsluitend klassieke groepen af. Een afzonderlijk experiment toonde dat de hybride groep bovenaan een vlakke lijst nog steeds tot klassieke onderhandeling kon leiden. De procedures vereisen NGINX, OpenSSL en een shell.

### Wat de standaarden vastleggen

| Autoriteit | Wat deze vastlegt | Beslissing voor de beheerder |
|---|---|---|
| NIST FIPS 203 [1] | Het ML-KEM-algoritme en de parameterverzamelingen. | Kies een ondersteunde implementatie en toepasselijke assurance-eisen. |
| IETF RFC 9846 en RFC 10024 [2, 3] | TLS 1.3 en drie interoperabele benoemde ECDHE/ML-KEM-groepen. | Kies acceptabele groepen, clientcompatibiliteit en waar het beleid wordt afgedwongen. |
| IANA TLS Supported Groups [4] | Identificaties op de draad en de aanbevelingsstatus in het register. | Houd onbekende of verouderde waarden herkenbaar in bewijs. |
| NIST IR 8547 en CSWP 39 Update 1 [5, 6] | Richtlijnen voor migratie en cryptografische wendbaarheid. | Inventariseer afhankelijkheden, wijs eigenaren toe en plan omkeerbare wijzigingen. |

Een nieuwe, geverifieerde handshake toont welke groep de partijen op dat TLS-traject voor de sleuteluitwisseling hebben gekozen. De certificaatketen, handtekeningalgoritmen en service-identiteit blijven afzonderlijke beheersmaatregelen. Verifieer voor een gereguleerde implementatie de specifieke module, versie en bedrijfsmodus aan de hand van de toepasselijke validatie en het beveiligingsbeleid. Alleen een onderhandelde groepsnaam kan die status niet aantonen. [1, 3, 7, 8]

**Reikwijdte.** Het uitgewerkte voorbeeld betreft nieuwe TCP/TLS-verbindingen naar een HTTPS-terminator. QUIC, TLS-inspectie, clientcertificaten, sessieherstel en applicatieautorisatie hebben elk eigen bewijs nodig als ze worden ingezet. De lokale metingen tonen gedrag voor één combinatie van builds aan. Ze leveren geen schatting van productiedoorvoer.

<!-- page -->

## 1. Kies een beleid voor elk TLS-traject

Maak een lijst van elke extern of intern bereikbare listener. Noteer voor elk de DNS-naam, poort, eigenaar van TLS-terminatie, backend- of replicaid's, clientbibliotheken, CA-bundel, certificaateigenaar en rollbackcontact. Breng het traject browser-naar-CDN en CDN-naar-origin afzonderlijk in kaart. Een groen vinkje bij de origin zegt weinig over wat een browser met de CDN onderhandelt. Neem healthchecks, oude SDK's, service-mesh-sidecars en batchclients op in de compatibiliteitsinventaris. Stel prioriteiten vast op basis van gegevensgevoeligheid en hoe lang vertrouwelijkheid nodig blijft. [5, 6]

**Geef de voorkeur aan hybride** wanneer compatibele clients de doelgroep moeten gebruiken, maar bepaalde klassieke clients nog verbinding mogen maken. Leg elke goedgekeurde terugval vast. **Vereis hybride** waar clients met andere groepen moeten worden geweigerd en de service-eigenaar de compatibiliteitskosten aanvaardt. Gebruik een gefaseerde listener en een canary voordat je de publieke route omschakelt. Dit zijn implementatiekeuzes. Nieuwe applicatieprotocollen die TLS gebruiken hebben afzonderlijke richtlijnen voor de TLS-versie in RFC 9852. [2, 3, 9]

| TLS 1.3-groep | Decimaal / hex | Aanbevolen door IANA |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Alle drie staan in RFC 10024. Een N van IANA kan duiden op een gespecialiseerde toepassing. Label een niet-herkende waarde nooit opnieuw als klassiek, en houd historische Kyber-draftgroepen gescheiden van de gestandaardiseerde groepen. Dit rapport gebruikt X25519MLKEM768 als concreet doel. Een client die slechts één van de andere gestandaardiseerde hybriden ondersteunt, valt buiten het strikte voorbeeld. [3, 4]

### Controleer vooraf de daadwerkelijke binaries

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Leg de versies van build en runtimebibliotheek vast. De CLI en de server kunnen aan verschillende bibliotheken gekoppeld zijn. Controleer of de CLI het doel vermeldt, voer de configuratietest uit met de uitgerolde NGINX-build en bevestig het resultaat met een verbinding. Een providerbeperking of certificaatkeuze kan wijzigen welke combinaties werken. Behoud de bestaande eisen voor certificaatketen, hostnaam en clientauthenticatie. [7, 10, 11, 12]

<!-- page -->

## 2. Configureer en rol een canary uit

De onderstaande fragmenten horen in een bestaande HTTPS-dienst met een werkend certificaat en een privésleutel. Gebruik een aparte testlistener of stem de standaardserver en alle virtuele hosts die het adres delen op elkaar af. Sommige TLS-richtlijnen worden actief voordat selectie op servernaam plaatsvindt. Controleer eerst hoe de service-eigenaar NGINX start, inclusief de binary, configuratiepad, prefix en eventuele opdrachtregeloverschrijvingen. [10, 13, 14]

**Voorkeursprofiel.** Controleer of TLS 1.3 daadwerkelijk is ingeschakeld op de listener. Plaats de hybride groep in een eigen eerste voorkeurstuple. Behoud de goedgekeurde protocolondergrens van de listener en bestaande certificaatinstellingen. Dit voorbeeld staat drie klassieke terugvalgroepen toe.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

In OpenSSL 3.5 scheidt de slash voorkeurtier's. Dubbele punten scheiden leden binnen dezelfde tier. Een client die hybride aankondigt maar aanvankelijk een klassieke key share verstuurt, kan een HelloRetryRequest voor de voorkeurshybride ontvangen. Dat kost op die handshake een extra retourronde. De controle op de volgende pagina test dit onderscheid. [2, 10, 11]

**Strikt profiel.** Voor een aparte, beheerde listener die een nieuwe X25519MLKEM768-uitwisseling vereist, is dit een uitgewerkte configuratie:

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Bevestig het gedrag na een graceful reload. Bestaande verbindingen kunnen op oude workers worden afgerond. Test voor een eis van een nieuwe handshake of een oude of nieuw opgeslagen sessie daadwerkelijk kan worden hervat. In onze strikte test stuurde de server TLS 1.3-ticketberichten, maar een poging tot hergebruik viel terug op een nieuwe handshake. OpenSSL maakt onderscheid tussen stateful en stateless tickets. [10, 15, 16]

**Uitrollen.** Bewaar de goedgekeurde vorige configuratie en de revisie ervan. Voer `nginx -t` uit met de uitgerolde binary, prefix en configuratiepad. Als de test slaagt, reload dan via het normale mechanisme van de dienst, inspecteer het foutenlogboek en test nieuwe verbindingen per canaryreplica. Voor rollback herstel je de vorige revisie, valideer je, reload je en herhaal je de metingen. Stem elke versoepeling van een strikt beleid af met de eigenaar. [13, 14, 15]

<!-- page -->

## 3. Bewijs wat een client daadwerkelijk heeft onderhandeld

Vervang in Bash de voorbeeldwaarden door de hostnaam op het certificaat, het IP-adres en de poort van een endpoint dat je beheert, en een vertrouwd CA-bestand. Houd de hostnaam vast wanneer je een replica vastzet. SNI selecteert de virtuele host. Hostnaamverificatie controleert de certificaatidentiteit. De expliciete optie om bij fouten te stoppen zorgt dat verificatiefouten de test beëindigen. [7, 17]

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

Gebruik voor elke rij een nieuw proces en bewaar stdout, stderr en de exitcode afzonderlijk voor elke aanroep. Noteer datum, bestemming, SNI, aanbod, certificaatverificatie, protocol, groep en eventuele TLS-alert. De groep wordt afzonderlijk van de cipher suite gerapporteerd. Op OpenSSL 3.5.9 toonde de hybride run “Negotiated TLS1.3 group” en de klassieke run “Peer Temp Key”. Een timeout, DNS-fout, generieke verbreking of certificaatfout is onvoldoende bewijs van afdwinging. Een vroege TLS-alert kan de afzender niet authenticeren; combineer die met de geverifieerde positieve controle op hetzelfde traject. [2, 7, 11, 17]

| Vers aanbod van client | Voorkeurscanary, TLS 1.2 toegestaan | Strikte canary |
|---|---|---|
| Alleen TLS 1.3 hybride | Geverifieerd hybride | Geverifieerd hybride |
| TLS 1.3 beide, verstuurt eerst X25519-share | Geverifieerd hybride | Geverifieerd hybride |
| Alleen TLS 1.3 klassiek | Geverifieerd X25519 | Handshake mislukt, alert 40 |
| Alleen TLS 1.2 klassiek | Geverifieerd X25519 | Protocolversie, alert 70 |

Dit zijn gemeten uitkomsten op de testbuilds. Met een serverlijst met alleen dubbele punten onderhandelde de tweede rij in een aparte controle X25519. Met een ongewijzigde SNI-naam mislukte de identiteitscontrole toen de client voor de verificatie de verkeerde hostnaam gebruikte. Een TLS 1.2-listener zonder onderling bruikbare ECDHE-groep wees het TLS 1.2-aanbod ook af, met alert 40. Controleer de effectieve protocolinstelling voordat je verklaart dat een versie is uitgeschakeld. Herhaal voor IP-families, clientstacks en replica's.

<!-- page -->

## 4. Observeer verkeer, afwijkingen en herstel

**Verzoeken.** Voeg een klein logformaat toe op `http`-niveau en verwijs ernaar bij de TLS-listener. Behoud het gewone accesslogboek van de dienst expliciet als het definiëren van een nieuw `access_log` een overgeërfde instelling overschrijft. Test de uiteindelijke locatie die voor logging wordt gebruikt. Een record staat voor een afgerond gelogd verzoek op het geobserveerde traject. Keep-alive kan veel records per handshake opleveren. Een geweigerde handshake kan er geen opleveren. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Gebruik het geselecteerde veld `$ssl_curve`. `$ssl_curves` beschrijft het aanbod van de client. Controleer het logboek met een afgerond verzoek van een bekende client. Accepteer hexadecimale ID's naast namen; de geteste NGINX schreef `0x11ec` voor hybride. Groepeer verzoeken met een hervatte sessie apart met behulp van `$ssl_session_reused`. De gerapporteerde groep kan afkomstig zijn uit een eerdere handshake. Scheid ontbrekende velden, onbekende ID's, syntaxisfouten, klassiek en herkend hybride. Bewaak versheid van logs en tellermutaties onafhankelijk van uptime van het proces. Optioneel `buffer=4k flush=1s` voegt schrijfbewerkingen samen en vertraagt de zichtbaarheid. Stem rotatie en bewaartermijn af op gemeten verzoekvolumes. [4, 10, 18]

**Afwijkingen.** Leg het verwachte beleid per listener en replica vast. Gebruik hetzelfde uitvoerbare bestand, dezelfde prefix, hetzelfde configuratiepad en dezelfde opstartopties. Vergelijk de succesvolle uitvoer van `nginx -T` van dezelfde binary met de goedgekeurde configuratie vanaf dezelfde prefix; een exacte digest verandert ook door opmerkingen en bestandsnamen. Houd ruwe dumps privé. Bereken de hash alleen als het commando slaagt. Test live gedrag afzonderlijk met de matrix. Een gewijzigde vingerafdruk op schijf met overeenkomende handshakes kan wijzen op een wijziging die nog op reload wacht. Een overeenkomende schijfconfiguratie plus een geverifieerd klassiek succes op een strikte listener is een bruikbare afwijking. Controleer replicaselectie, reloadfouten en oude workers. Een tijdstempel en geslaagde test op een andere replica leveren het ontbrekende bewijs niet. [13, 15]

**Beheer.** Beslis of de service-SLO over verzoeken of handshakes gaat. Gebruik geclassificeerde verzoeken als noemer voor een alert over het klassieke aandeel en volg bewijsdekking apart. Stel minimumverkeer, wachttijd en versheid in voor de bedrijfsomgeving. Bewaar de eerste bevestigde beleidsschending. Probeer tijdelijke transportfouten opnieuw met begrensde vertraging, behoud de pogingsgeschiedenis en maak “onbeslist” zichtbaar. Herstel van alerts moet vers, toerekenbaar bewijs vereisen. [19]

**Promotieverslag.** Bewaar de goedgekeurde revisie, binaries, vertrouwensinstellingen, matrix per peer, aantallen verzoeken en dekking. Test rollback, langlevende verbindingen, sessiehergebruik, clientcompatibiliteit en latency bij representatieve belasting. Gebruik voor een sessietest `s_client -sess_out` en `-sess_in` op een beveiligd tijdelijk bestand en controleer het gemelde resultaat New/Reused. Voeg een hervatbare positieve controle toe. Behandel opgeslagen sessiemateriaal als gevoelig. [16, 17]

<!-- page -->

## 5. Houd handmatig een controleerbaar verslag bij

**Vergelijk een beoordeelde schijfconfiguratie.** Gebruik in Bash dezelfde binary, prefix, configuratie en machtigingen als de dienst. Voer dit eenmaal uit op een canary waarvan bekend is dat die goed is. Sla na beoordeling van de configuratie en handshake-resultaten de afgedrukte digest op met de goedgekeurde revisie. Bewaar voor latere controles de goedgekeurde waarde apart en herhaal het commando. Hash alleen stdout. NGINX-diagnostiek gaat naar stderr. Bash `pipefail` propageert een mislukte configuratiedump. [13]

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

Een overeenkomende digest dekt configuratietekst op dezelfde paden. Inhoud van genoemde certificaten, de geladen versie van het proces en de identiteit van de externe terminator vereisen andere controles. Op builds waarop de optionele NGINX 1.31.5+-Control API al is ingeschakeld, kan een bevoegde lokale beheerder de configuratie in het geheugen van de master vergelijken met `GET /1/control/config`. Let op machtigingen op de socket en op de gevoelige respons. De eerdere testbuild had deze functie niet. [13, 20]

**Tel een begrensde steekproef van verzoeken.** Neem voor het drie kolommen bevattende formaat op de vorige pagina een gesloten interval, bijvoorbeeld één geroteerd en doorgespoeld logsegment voor één listener. Dit commando groepeert protocol, onderhandelde groep en hergebruikstatus zonder een volledige lijst van toegestane groepen te veronderstellen.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Noteer records met ontbrekende waarden, ongeldige records en niet-herkende namen expliciet. Normaliseer groeps-ID's met IANA en bereken vervolgens klassieke verzoeken gedeeld door herkende klassieke plus herkende hybride verzoeken. Noteer geclassificeerd totaal en totaal naast dat aandeel. Is de noemer nul, rapporteer dan onvoldoende verkeer. Een synthetisch geverifieerd HTTP-verzoek kan onafhankelijk controleren of het logpad nog steeds nieuwe observaties registreert. [4, 10, 18]

**Houd één rij per testtraject bij.** Bewaar revisie, versies van binary en provider, tijd, replica/IP, SNI, aanbod, keten-/hostnaamresultaat, geselecteerde versie en groep of reden van mislukking. Voeg bij wijzigingen de resultaten van voor en na, de beheerbeslissing en de rollbackrevisie toe. Zo kan de volgende technicus beleidswijzigingen onderscheiden van veranderingen in client of route.

<!-- page -->

## Referenties en methode

Bronnen gecontroleerd op 4 december 2026. De aanbevelingen voor beheerders combineren standaarden, leveranciersmechanismen en de vermelde loopbackcontroles. RFC-eisen, implementatiegedrag en lokale beleidskeuzes hebben verschillende reikwijdten. Dit is een technische praktijkgids op basis van primaire bronnen en interne tegensprekelijke beoordeling.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). ML-KEM-standaard, augustus 2024. De publicatiepagina verwijst naar toepasselijke errata.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, juli 2026, Standards Track. Secties 4.1–4.4 behandelen onderhandeling en authenticatie. Vervangt RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Hybride sleutelovereenkomstmechanismen, augustus 2026, Standards Track. Secties 4–7 behandelen groepen, context, beveiliging en toewijzingen.
4. [IANA TLS Supported Groups](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Registervermeldingen 4587–4589 en historische draftvermeldingen.
5. [NIST IR 8547, definitief](https://csrc.nist.gov/pubs/ir/8547/final). Overgang naar postkwantumcryptografiestandaarden, oktober 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Overwegingen voor cryptografische wendbaarheid, juni 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Service-identiteit in TLS, november 2023, Standards Track. Secties 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Gevalideerde modules en gepubliceerde beveiligingsbeleidsregels.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). Nieuwe protocollen met TLS moeten TLS 1.3 vereisen, juli 2026, BCP 195.
10. [NGINX HTTP SSL-module](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Groepsselectie, onderhandelde en aangeboden variabelen, protocol-, ticket- en sessierichtlijnen.
11. [OpenSSL 3.5-groepsconfiguratie](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Groepstuple's, voorkeuren en initiële key shares.
12. [OpenSSL 3.5 list](https://docs.openssl.org/3.5/man1/openssl-list/). Overzicht van ondersteunde groepen.
13. [NGINX-opdrachtregelparameters](https://nginx.org/en/docs/switches.html). Vlaggen voor configuratie, prefix, tests en dumps.
14. [NGINX-selectie van virtuele servers](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Selectiestappen voor adres, standaardserver en SNI.
15. [NGINX beheren](https://nginx.org/en/docs/control.html). Validatie van reloads, overdracht tussen workers en mislukte wijzigingen.
16. [OpenSSL 3.5 SSL-opties](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). TLS 1.3-sessietickets en SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Peer-verificatie, SNI, groepen, sessie-invoer/-uitvoer en resultaatinspectie.
18. [NGINX HTTP-logmodule](https://nginx.org/en/docs/http/ngx_http_log_module.html). Verzoeklogging, locatieselectie, buffering en flushgedrag.
19. [Prometheus-queryfuncties](https://prometheus.io/docs/prometheus/latest/querying/functions/). Counter-increases, ontbrekende samples en rangevensters. Alertdrempels in dit rapport zijn keuzes van de beheerder.
20. [NGINX Control API](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Optionele interface voor configuratie in geheugen en reload, geïntroduceerd in 1.31.5.
