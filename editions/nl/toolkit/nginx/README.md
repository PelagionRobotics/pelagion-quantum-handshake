# Hybride sleuteluitwisseling inschakelen op een NGINX-HTTPS-eindpunt

Een service-eigenaar kan bepalen wat nieuwe verbindingen onderhandelen door de NGINX-instantie te configureren die TLS beëindigt. De applicatie kan in elke taal zijn geschreven. Als openbaar TLS eindigt bij een CDN of beheerde load balancer, configureer dan die dienst om de clientverbinding te wijzigen. Een NGINX-originprofiel geldt alleen voor verbindingen die die origin bereiken.

Deze twee optionele profielen gebruiken de TLS-implementatie van OpenSSL. De collector kan naast elk van beide profielen draaien of zelfstandig worden gebruikt.

| Eindpuntbeleid | TLS 1.3-client met hybride ondersteuning | Client die alleen klassieke groepen ondersteunt |
| --- | --- | --- |
| [Hybride voorkeur geven](policies/prefer-hybrid.conf) | Geeft bij volledige handshakes voorrang aan X25519MLKEM768 wanneer de client dit aankondigt. Een nieuwe poging kan één extra handshake-rondreis toevoegen als de client aanvankelijk alleen een klassieke key share verstuurde. | Kan verbinding maken met een toegestane klassieke groep (X25519, P-256 of P-384), afhankelijk van het protocol-, certificaat- en cipherbeleid van het eindpunt. |
| [Hybride vereisen](policies/require-hybrid.conf) | Vereist TLS 1.3 en X25519MLKEM768. Het profiel schakelt stateless sessietickets, de sessiecache en early data uit. De geteste listener verstuurde nog steeds ticketberichten. Pogingen tot sessiehervatting leidden tot nieuwe, volledige handshakes. Met HTTP keep-alive kunnen meerdere verzoeken over dezelfde verbinding lopen. | De TLS-handshake mislukt vóór HTTP. Dit geldt ook voor TLS 1.2-clients en clients die alleen andere hybride groepen ondersteunen. |

**Voor een openbare API** begint u in staging met het voorkeursbeleid. Neem SDK's, healthchecks en gateways op in de compatibiliteitstest voor clients. Dit profiel stelt een specifieke lijst met fallbackgroepen in; controleer daarom clients die afhankelijk zijn van andere groepen. **Voor een interne API met een beheerde clientvloot** gebruikt u het vereiste beleid nadat u die clients hebt gecontroleerd. Bestaande verbindingen kunnen tijdens een graceful reload actief blijven.

## Een profiel toepassen

1. Gebruik een NGINX HTTP SSL-build die is gekoppeld aan OpenSSL 3.5+ en X25519MLKEM768 ondersteunt. Controleer `nginx -V`. Een afzonderlijk geïnstalleerd openssl-commando kan een andere TLS-bibliotheek gebruiken. De meegeleverde test gebruikt de daadwerkelijke NGINX-binary.
2. Kopieer het gekozen bestand uit `nginx/policies/` naar een map die uw deployment beheert, zoals `/etc/nginx/pqtls/policies/`. Voeg in het HTTPS-`server`-blok één include toe. Bijvoorbeeld:

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Kies voor afdwingen `require-hybrid.conf`. Voeg overlappende TLS-directieven samen op dat configuratieniveau, zodat elke directief één keer voorkomt. Controleer overgeërfde `ssl_conf_command`-instellingen op conflicterend groepsbeleid. Gebruik voor het vereiste profiel een aparte TLS-listener, of configureer en test elke virtuele host die deze deelt, inclusief de standaardserver. Controleer dat de applicatie niet ook via een onbedoelde plaintext- of alternatieve ingressroute bereikbaar is.
3. Valideer met `nginx -t`, laad opnieuw via uw normale deploymentproces en test daarna nieuwe verbindingen. Zet voor rollback de vorige directieven terug en herhaal de validatie en reload. De toolkit levert de profielen inactief.

## Het uitgerolde beleid controleren

Voer `pqtls-check https://your-host --require-hybrid` uit met de juiste trust root om een geslaagde hybride handshake vanaf dat clientpad te bevestigen. Deze positieve controle kan bij beide profielen slagen. Test voor strikte afdwinging ook een client die alleen klassieke groepen aanbiedt. Gebruik dezelfde hostnaam, certificaatverificatie en netwerkroute als bij de positieve controle. Bevestig dat het strikte eindpunt de TLS-handshake afwijst. Een DNS-fout, TCP-weigering of certificaatfout is een ander resultaat.

De collector rapporteert groepen voor voltooide verzoeken die zijn gelogd. Handshakes die vóór HTTP worden afgewezen leveren in de geteste configuratie geen access-logrecord op. Gebruik telemetrie op handshakeniveau bij de terminator als u afgewezen clients wilt tellen. Geen van beide profielen biedt postkwantumcertificaat-handtekeningen of bescherming op applicatieniveau. Onderhoud de normale certificaatketen en authenticatie en autorisatie van het eindpunt zoals bij uw gebruikelijke deployment.

## Latere beleidswijzigingen detecteren

Gebruik de [driftcontrole voor schijf en runtime](DRIFT.md) om een beoordeelde baseline te vergelijken met het effectieve gedrag van een actief eindpunt.

## Lokale tests reproduceren

Gebruik vanuit de toolkithoofdmap Python 3.15+ met groepsondersteuning, de OpenSSL 3.5+-CLI en compatibele NGINX:

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

De test valideert elke meegeleverde configuratie, voert een geïsoleerde NGINX op loopback uit met RSA- en ECDSA P-256-testcertificaten, verifieert de hostnaam en het certificaatvertrouwen, controleert de onderhandelde groep bij de client en bevestigt welke verzoeken de HTTP-handler bereikten. De test omvat een client die alleen hybride aanbiedt, een client die hybride aankondigt maar aanvankelijk alleen een klassieke key share verstuurt, een TLS 1.3-client die alleen klassieke groepen ondersteunt en een TLS 1.2-client. Deze controles betreffen volledige handshakes. Productieprestaties, andere TLS-terminators en QUIC vereisen aparte metingen.

[OpenSSL-groepvoorkeuren](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [NGINX HTTPS-configuratie](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [Selectie van virtuele NGINX-servers](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
