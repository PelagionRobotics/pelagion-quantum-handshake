# pqtls-collector 0.8.0

Exécutable Rust autonome qui observe les groupes d’échange de clés consignés par NGINX pour les requêtes HTTPS. Il suit un fichier local dédié et expose des métriques Prometheus en HTTP. Fixture Python et sonde de déploiement s’installent séparément.

## Exécuter sur Linux

Depuis la racine du toolkit extrait, utilisez `bin/linux-x86_64/pqtls-collector` sur Linux x86-64 avec glibc 2.34+ et libgcc_s. Si unzip a supprimé le bit exécutable, lancez `chmod +x bin/linux-x86_64/pqtls-collector`. Pour les autres Unix, compilez localement avec Rust 1.70+.

1. Copiez `collector/examples/nginx-http.conf` et son répertoire `log-modes/` dans `/etc/nginx/pqtls/` ou un répertoire choisi. Dans le bloc `http` de NGINX, ajoutez :

   ```nginx
   include /etc/nginx/pqtls/nginx-http.conf;
   ```

   Dans chaque serveur HTTPS mesuré, ajoutez **un** include de mode à côté des journaux d’accès normaux. Par défaut :

   ```nginx
   include /etc/nginx/pqtls/log-modes/unbuffered.conf;
   ```

   Pour activer la mise en tampon, remplacez `unbuffered.conf` par `buffered.conf`. Utilisez le même mode pour tous les serveurs qui écrivent dans le même journal TLS. Une installation existante peut ajouter `buffer=4k flush=1s` à sa directive `access_log` TLS dédiée. Gardez une seule directive pour ce journal.

   | Mode | Moment où le collecteur lit chaque entrée |
   | --- | --- |
   | Sans tampon (défaut) | Après écriture de la requête par NGINX et prochaine lecture du fichier. |
   | Avec tampon (facultatif) | Après vidage du tampon NGINX de 4 Kio. Par trafic léger, cela ajoute environ une seconde avant le prochain scrutage; par trafic élevé le tampon peut se remplir plus tôt. L’arrêt brutal d’un worker peut perdre des entrées en attente. |

   Pour revenir en arrière, choisissez `unbuffered.conf` (ou retirez les paramètres), puis validez et rechargez comme à l’étape 2. Les modes partagent chemin, commande du collecteur et compteurs Prometheus. Si le serveur hérite des journaux, répétez leurs directives dans le serveur ou ajoutez le journal du collecteur au niveau parent. Vérifiez les remplacements au niveau location. Dirigez writer NGINX et lecteur vers le même fichier. Montez le répertoire de journaux dans les conteneurs afin que le lecteur voie les fichiers après rotation.
2. Lancez `nginx -t`, puis rechargez selon la procédure normale. NGINX 1.21.5+ avec OpenSSL 3.0+ prend en charge la variable de groupe négocié. La négociation hybride exige aussi un groupe pris en charge par client et terminateur. Le test actif fourni utilisait NGINX 1.26.3 avec OpenSSL 3.5.9.
3. Lancez le collecteur avec un compte lisant le journal :

   ```sh
   ./bin/linux-x86_64/pqtls-collector --log /var/log/nginx/pqtls-live.log
   ```
4. Envoyez une requête HTTPS et inspectez depuis un autre terminal :

   ```sh
   curl -fsS http://127.0.0.1:9469/metrics
   ```

   `pqtls_live_log_source_up 1` signifie que le fichier était accessible au dernier scrutage. Un échantillon valide ressemble à `pqtls_live_requests_total{class="hybrid"} 1`. Reliez Prometheus au `examples/prometheus.yml` du répertoire collector. L’écouteur par défaut accepte les scrapes locaux. Pour un scrape distant, utilisez `--listen PRIVATE_IP:9469` sur un réseau de supervision de confiance. L’endpoint sert HTTP en clair sans authentification.

## Comptabilisation

Chaque entrée complète du journal d’accès incrémente un compteur de requêtes. Réutilisation de connexion et multiplexage HTTP/2 peuvent produire plusieurs entrées pour un seul handshake. Les handshakes échoués et le trafic TLS sans entrée access-log ne sont pas inclus. Limitez le journal dédié au terminateur des clients visés. Si un CDN termine TLS public, le collecteur côté origine observe la liaison d’origine.

| Métrique/classe | Sens |
| --- | --- |
| `hybrid` | X25519MLKEM768, SecP256r1MLKEM768 ou SecP384r1MLKEM1024 autorisé, par nom ou ID hex TLS. |
| `classical` | X25519, X448, NIST P-256/P-384/P-521 ou groupes FFDHE autorisés, alias courants et ID hex TLS compris. |
| `missing` | Groupe vide ou marqueur de valeur manquante NGINX. |
| `unknown` | Valeur hors listes, y compris groupes hybrides, expérimentaux ou PQ autonomes avant ajout de correspondances. |
| `pqtls_live_invalid_records_total` | Lignes complètes au schéma inattendu, encodage invalide ou longueur supérieure à 512 octets. |
| `pqtls_live_log_source_up` | Santé de suivi du fichier au dernier scrutage; zéro si source absente ou illisible. |

Le format dédié est `pqtls1|$ssl_protocol|$ssl_curve`. Il n’inclut ni adresses client, URL, corps de requête ni labels fournis par l’utilisateur. NGINX peut journaliser le groupe par nom ou en hexadécimal. `$ssl_curves` au pluriel décrit les groupes offerts par le client. [Variables SSL NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html#var_ssl_curve) · [Groupes TLS IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8)

## Alertes et limites d’exploitation

L’[intégration Slack facultative](../monitoring/slack/README.md) route alertes de trafic actif et de santé du collecteur via Alertmanager.

La politique d’exemple alerte si le trafic classique dépasse 5 % des requêtes classifiées pendant 5 min, avec au moins 100 requêtes classifiées par fenêtre glissante de 10 min. Une règle distincte suit les trous de preuve de groupe. Traitez les seuils comme paramètres de déploiement. Un endpoint totalement inactif avec journaux lisibles ne déclenche pas l’alerte de part; utilisez la sonde active pour un signal indépendant durant l’inactivité.

Le collecteur scrute un fichier inactif toutes les 100 ms et expose un ensemble fixe de séries. Le journal NGINX ajoute un enregistrement formaté par requête et les E/S associées. Mesurez débit et impact proxy sur votre charge.

Pour la rotation renommage/création, configurez NGINX pour rouvrir le nouveau fichier. Le collecteur vide l’ancien et suit un inode antérieur pour écritures tardives pendant cinq secondes d’inactivité au maximum ou jusqu’à la rotation suivante. Préférez ce type. Une troncature suivie d’une repousse entièrement entre deux scrutages peut sauter des octets avec copytruncate. Au démarrage, la position par défaut est la fin du journal existant. Les compteurs en mémoire sont remis à zéro au redémarrage; des entrées pendant l’arrêt peuvent manquer. Pour relire, utilisez `--from-start` qui lit le fichier courant dès l’octet zéro; séparez ces métriques des scrapes actifs.

## Compiler et reproduire les contrôles

Depuis `collector`, build Rust et tests unitaires n’ont besoin d’aucun crate tiers.

```sh
cargo test --locked --offline
cargo build --release --locked --offline
python3 tests/smoke.py target/release/pqtls-collector
python3 tests/smoke.py target/release/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules examples/pqtls-live.rules.test.yml
```

Le test NGINX exerce les deux modes avec le même binaire. Chaque mode reçoit une requête HTTPS hybride et 99 classiques, dont 98 sur une connexion keep-alive. Le test envoie aussi HTTP en clair et ouvre TLS sans envoyer HTTP. Il attend le compte complet pendant que NGINX fonctionne, ce qui vérifie le vidage temporisé du preset tamponné. NGINX et OpenSSL CLI doivent prendre en charge X25519MLKEM768.

Si endpoint joignable mais compte nul, vérifiez l’indicateur de santé fichier, envoyez une requête HTTPS après démarrage du collecteur et confirmez que le serveur/location NGINX produit le journal dédié. Une sonde limitée au handshake ne crée aucun échantillon de requête dans cette configuration. Le [guide de validation](../TESTING.md) décrit les cas démarrage, rejeu et alertes.

### Régler les reprises de source

Utilisez `--max-retries 0` pour une tentative ou `--max-retries 5 --retry-ms 100 --retry-max-ms 2000` pour une fenêtre bornée. Sans nombre de reprises, la récupération est continue. Une lecture réussie remet à zéro le compteur consécutif. `--poll-ms` change l’intervalle d’inactivité. Quand le budget est épuisé, l’écouteur métrique reste disponible avec santé à zéro. Après réparation du journal, redémarrez le collecteur. [Options de reprise et livraison](../execution/README.md)
