# Vérifier TLS hybride dans un service en fonctionnement

**Un guide de recherche pratique pour les ingénieurs de plateforme et les responsables de services**  
4 décembre 2026 · Normes et recommandations de mise en œuvre · Indépendant de tout kit de supervision

## Résumé

Un service peut négocier un groupe hybride avec un client moderne tout en acceptant des clients classiques uniquement. Nous décrivons comment un opérateur peut distinguer ces politiques au moyen d’une configuration approuvée, d’une négociation positive vérifiée, d’un contrôle classique uniquement et d’observations au niveau des requêtes. Nous avons comparé les normes principales et les manuels d’implémentation à des tests sur loopback avec NGINX 1.26.3 et OpenSSL 3.5.9. Les deux politiques ont réussi le contrôle positif. Dans cette comparaison des deux profils, seul l’écouteur strict a rejeté la connexion témoin TLS 1.3 qui proposait uniquement des groupes classiques. Une expérience distincte a montré que placer le groupe hybride en premier dans une liste de groupes plate pouvait tout de même conduire à une négociation classique. Les procédures opérationnelles nécessitent NGINX, OpenSSL et un shell.

### Ce qu’établissent les normes

| Autorité | Ce qu’elle établit | Décision laissée à l’opérateur |
|---|---|---|
| NIST FIPS 203 [1] | L’algorithme ML-KEM et ses ensembles de paramètres. | Choisir une implémentation prise en charge et les exigences d’assurance applicables. |
| IETF RFC 9846 et RFC 10024 [2, 3] | TLS 1.3 et trois groupes nommés ECDHE/ML-KEM interopérables. | Choisir les groupes acceptables, la compatibilité des clients et l’endroit où appliquer la politique. |
| Groupes pris en charge TLS de l’IANA [4] | Identifiants sur le fil et état de recommandation du registre. | Garder les valeurs inconnues ou anciennes distinctes dans les éléments de preuve. |
| NIST IR 8547 et CSWP 39 Update 1 [5, 6] | Recommandations sur la migration et l’agilité cryptographique. | Inventorier les dépendances, désigner des responsables et planifier des changements réversibles. |

Une négociation fraîche vérifiée montre quel groupe d’établissement de clé a été négocié sur cette liaison TLS. La chaîne de certificats, les algorithmes de signature et l’identité du service restent des contrôles distincts. Pour un déploiement réglementé, vérifiez le module, la version et le mode de fonctionnement spécifiques au regard de la validation applicable et de la politique de sécurité. Le seul nom du groupe négocié ne permet pas d’établir ce statut. [1, 3, 7, 8]

**Portée.** L’exemple décrit des connexions TCP/TLS fraîches vers un terminateur HTTPS. QUIC, l’interception TLS, les certificats client, la reprise de session et l’autorisation applicative nécessitent chacun leurs propres éléments de preuve lorsqu’ils sont déployés. Les mesures locales établissent le comportement d’une seule combinaison de versions. Elles ne fournissent aucune estimation du débit en production.

<!-- page -->

## 1. Choisir une politique pour chaque liaison TLS

Dressez la liste de chaque écouteur accessible depuis l’extérieur ou l’intérieur. Pour chacun, consignez le nom DNS, le port, le responsable de la terminaison TLS, les identifiants des serveurs principaux ou des réplicas, les bibliothèques clientes, le bundle d’autorités de certification, le responsable du certificat et le contact de retour arrière. Représentez séparément les liaisons navigateur-vers-CDN et CDN-vers-origine. Une validation positive à l’origine en dit peu sur ce qu’un navigateur négocie avec le CDN. Incluez les sondes d’état, les anciens SDK, les sidecars du maillage de services et les clients batch dans l’inventaire de compatibilité. Définissez les priorités selon la sensibilité des données et la durée pendant laquelle leur confidentialité doit être préservée. [5, 6]

**Préférer l’hybride** lorsque les clients compatibles doivent utiliser le groupe cible et que certains clients classiques spécifiés peuvent encore se connecter. Consignez chaque repli autorisé. **Exiger l’hybride** lorsque les clients utilisant d’autres groupes doivent être refusés et que le responsable du service accepte le coût de compatibilité. Utilisez un écouteur de transition et un canari avant de basculer la route publique. Ce sont des choix de déploiement. Les nouveaux protocoles applicatifs utilisant TLS ont des recommandations distinctes sur la version TLS dans la RFC 9852. [2, 3, 9]

| Groupe TLS 1.3 | Décimal / hexadécimal | Recommandé par l’IANA |
|---|---|---|
| SecP256r1MLKEM768 | 4587 / 0x11EB | N |
| X25519MLKEM768 | 4588 / 0x11EC | Y |
| SecP384r1MLKEM1024 | 4589 / 0x11ED | N |

Les trois figurent dans la RFC 10024. La valeur N de l’IANA peut indiquer une application spécialisée. Ne reclassez jamais une valeur non reconnue comme classique et gardez les anciens groupes de brouillon Kyber distincts des groupes normalisés. Ce document utilise X25519MLKEM768 comme cible concrète. Un client ne prenant en charge qu’un seul des autres hybrides normalisés ne correspond pas à l’exemple strict. [3, 4]

### Vérifier les binaires réellement utilisés

```sh
nginx -V 2>&1
openssl version -a
openssl list -tls-groups -tls1_3
```

Consignez les versions de build et des bibliothèques à l’exécution. L’interface en ligne de commande et le serveur peuvent être liés à des bibliothèques différentes. Vérifiez que l’interface répertorie la cible, exécutez le test de configuration avec le build NGINX déployé et confirmez le résultat avec une connexion. Une restriction de fournisseur ou un choix de certificat peut modifier les combinaisons qui fonctionnent. Conservez la chaîne de certificats, le nom d’hôte et les exigences d’authentification client existants. [7, 10, 11, 12]

<!-- page -->

## 2. Configurer et déployer un canari

Les fragments ci-dessous s’insèrent dans un service HTTPS existant doté d’un certificat et d’une clé privée valides. Utilisez un écouteur de test dédié ou alignez son serveur par défaut et tous les hôtes virtuels partageant l’adresse. Certaines directives TLS prennent effet avant la sélection par nom de serveur. Confirmez d’abord comment le responsable du service lance NGINX, notamment le binaire, le chemin de configuration, le préfixe et les éventuelles substitutions en ligne de commande. [10, 13, 14]

**Profil préféré.** Vérifiez que l’écouteur effectif active TLS 1.3, puis placez le groupe hybride dans son propre premier tuple de préférence. Conservez le plancher de protocole approuvé de l’écouteur et les paramètres de certificat existants. Cet exemple autorise trois groupes classiques de repli.

```nginx
ssl_ecdh_curve X25519MLKEM768/X25519:prime256v1:secp384r1;
```

Dans OpenSSL 3.5, la barre oblique sépare les niveaux de préférence. Les deux-points séparent les membres d’un même niveau. Un client qui annonce l’hybride tout en envoyant initialement une clé classique peut recevoir un HelloRetryRequest pour l’hybride préféré. Cela ajoute un aller-retour à cette négociation. Le contrôle de la page suivante vérifie cette distinction. [2, 10, 11]

**Profil strict.** Pour un écouteur dédié et géré qui exige un nouvel échange X25519MLKEM768, voici une configuration opérationnelle :

```nginx
ssl_protocols TLSv1.3;
ssl_ecdh_curve X25519MLKEM768;
ssl_session_tickets off;
ssl_session_cache off;
ssl_early_data off;
```

Confirmez le comportement après un rechargement gracieux. Les connexions existantes peuvent se terminer sur les anciens workers. Pour une exigence de nouvelle négociation, testez si une ancienne ou une nouvelle session enregistrée peut réellement être reprise. Dans notre test strict, le serveur a émis des messages de tickets TLS 1.3, mais une tentative de réutilisation a abouti à une nouvelle négociation. OpenSSL distingue les tickets avec état et sans état. [10, 15, 16]

**Déploiement.** Conservez la configuration antérieure approuvée et sa révision. Exécutez `nginx -t` avec le binaire, le préfixe et le chemin de configuration déployés. En cas de succès, rechargez via le mécanisme normal du service, examinez le journal d’erreurs et testez de nouvelles connexions sur chaque réplica canari. Pour revenir en arrière, restaurez la révision précédente, validez-la, rechargez et répétez les mesures. Coordonnez tout assouplissement d’une politique stricte avec son responsable. [13, 14, 15]

<!-- page -->

## 3. Prouver ce qu’un client a réellement négocié

Dans Bash, remplacez les valeurs d’exemple par le nom d’hôte du certificat, l’adresse IP et le port d’un point de terminaison que vous exploitez, et un fichier d’autorités de certification de confiance. Gardez le nom d’hôte fixe lorsque vous épinglez un réplica. SNI sélectionne l’hôte virtuel. La vérification du nom d’hôte contrôle l’identité du certificat. L’option explicite d’échec en cas d’erreur fait échouer le test si la vérification échoue. [7, 17]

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

Utilisez un nouveau processus pour chaque ligne et conservez séparément stdout, stderr et le code de sortie de chaque invocation. Consignez la date, la destination, le SNI, l’offre, la vérification du certificat, le protocole, le groupe et toute alerte TLS. Le groupe est rapporté séparément de la suite de chiffrement. Sur OpenSSL 3.5.9, l’exécution hybride affichait « Negotiated TLS1.3 group » et l’exécution classique affichait « Peer Temp Key ». Un délai d’attente, une erreur DNS, une déconnexion générique ou un échec de certificat ne constituent pas une preuve suffisante d’application de la politique. Une alerte TLS précoce ne peut pas authentifier son propre émetteur ; associez-la au contrôle positif vérifié sur le même trajet. [2, 7, 11, 17]

| Offre fraîche du client | Canari préféré, TLS 1.2 autorisé | Canari strict |
|---|---|---|
| TLS 1.3, hybride uniquement | Hybride vérifié | Hybride vérifié |
| TLS 1.3, les deux, envoie d’abord la part X25519 | Hybride vérifié | Hybride vérifié |
| TLS 1.3, classique uniquement | X25519 vérifié | Échec de négociation, alerte 40 |
| TLS 1.2, classique uniquement | X25519 vérifié | Version de protocole, alerte 70 |

Il s’agit de résultats mesurés sur les builds de test. Avec une liste serveur composée uniquement de deux-points, la deuxième ligne a négocié X25519 dans un contrôle distinct. Avec le SNI inchangé, un nom d’hôte de vérification incorrect a échoué au contrôle d’identité. Un écouteur TLS 1.2 sans groupe ECDHE utilisable en commun a également rejeté l’offre TLS 1.2, avec l’alerte 40. Vérifiez le paramètre de protocole effectif avant de déclarer une version désactivée. Répétez les tests sur plusieurs familles IP, piles clientes et réplicas.

<!-- page -->

## 4. Observer le trafic, la dérive et la reprise

**Requêtes.** Ajoutez un petit format de journal au niveau `http` et référencez-le sur l’écouteur TLS. Préservez explicitement le journal d’accès ordinaire du service si la définition d’un nouvel `access_log` remplace un journal hérité. Testez l’emplacement final utilisé pour la journalisation. Un enregistrement représente une requête journalisée terminée sur la liaison observée. Le keep-alive peut produire de nombreux enregistrements pour une négociation. Une négociation rejetée peut n’en produire aucun. [10, 18]

```nginx
# http context
log_format tls_groups '$ssl_protocol|$ssl_curve|$ssl_session_reused';
# TLS server or applicable location, alongside existing access logs
access_log /var/log/nginx/tls-groups.log tls_groups;
```

Utilisez le champ sélectionné `$ssl_curve`. `$ssl_curves` décrit les offres du client. Vérifiez le journal avec une requête terminée d’un client connu. Acceptez les identifiants hexadécimaux ainsi que les noms ; le NGINX testé a écrit `0x11ec` pour l’hybride. Séparez les requêtes reprises avec `$ssl_session_reused` ; leur groupe rapporté peut correspondre à une négociation antérieure. Distinguez les champs manquants, les identifiants inconnus, les erreurs de syntaxe, les valeurs classiques et les hybrides reconnus. Surveillez séparément l’actualité du journal et les changements de compteurs, indépendamment de la disponibilité du processus. L’option facultative `buffer=4k flush=1s` regroupe les écritures et retarde leur visibilité. Dimensionnez la rotation et la rétention selon les volumes de requêtes mesurés. [4, 10, 18]

**Dérive.** Consignez la politique attendue pour chaque écouteur et réplica. Utilisez le même binaire, préfixe, chemin de configuration et options de démarrage. Comparez sa sortie réussie de `nginx -T` avec la configuration approuvée du même préfixe ; une empreinte exacte change également pour les commentaires et noms de fichiers. Gardez les dumps bruts privés. Ne calculez l’empreinte qu’après le succès de la commande. Testez séparément le comportement réel avec la matrice. Une empreinte disque modifiée accompagnée de négociations correspondantes peut refléter une modification en attente de rechargement. Une configuration disque identique et une réussite classique vérifiée sur un écouteur strict constituent une dérive exploitable. Vérifiez la sélection du réplica, les erreurs de rechargement et les anciens workers. Un horodatage et un test réussi sur un autre réplica ne fournissent pas les éléments de preuve manquants. [13, 15]

**Exploitation.** Décidez si l’objectif de niveau de service porte sur les requêtes ou les négociations. Utilisez les requêtes classifiées comme dénominateur d’une alerte sur la part classique et suivez séparément la couverture des éléments de preuve. Définissez un trafic minimal, une durée de maintien et une fraîcheur adaptés à l’environnement d’exploitation. Préservez la première violation de politique confirmée. Réessayez les erreurs de transport transitoires après un délai borné, conservez l’historique des tentatives et rendez les états « non concluants » visibles. La reprise d’alerte doit exiger des éléments de preuve frais et attribuables. [19]

**Dossier de promotion.** Enregistrez la révision approuvée, les binaires, les paramètres de confiance, la matrice par pair, les nombres de requêtes et la couverture. Exercez le retour arrière, les connexions de longue durée, la réutilisation de session, la compatibilité client et la latence sous une charge représentative. Pour tester une session, utilisez `s_client -sess_out` et `-sess_in` sur un fichier temporaire protégé et vérifiez le résultat New/Reused indiqué. Incluez un contrôle positif avec reprise possible. Traitez les données de session enregistrées comme sensibles. [16, 17]

<!-- page -->

## 5. Conserver manuellement un dossier vérifiable

**Comparer une configuration disque examinée.** Dans Bash, utilisez le même binaire, préfixe, fichier de configuration et les mêmes permissions que le service. Exécutez cette commande une fois sur un canari reconnu comme sain. Après examen de sa configuration et des résultats de négociation, stockez l’empreinte affichée avec la révision approuvée. Pour les vérifications suivantes, conservez séparément la valeur approuvée et répétez la commande. Calculez l’empreinte de stdout uniquement. Les diagnostics NGINX vont sur stderr. `pipefail` de Bash propage l’échec d’un dump de configuration. [13]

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

Une empreinte correspondante couvre le texte de configuration aux mêmes chemins. Le contenu des certificats référencés, la version chargée par le processus et l’identité du terminateur externe nécessitent d’autres vérifications. Sur les builds où l’API Control facultative de NGINX 1.31.5+ est déjà activée, un opérateur local autorisé peut comparer la configuration en mémoire du maître via `GET /1/control/config`. Protégez les permissions de son socket et la réponse sensible. Le build testé précédemment ne disposait pas de cette fonctionnalité. [13, 20]

**Compter un échantillon borné de requêtes.** Pour le format à trois colonnes de la page précédente, prenez un intervalle fermé, par exemple un segment de journal ayant subi rotation et vidage pour un seul écouteur. Cette commande regroupe le protocole, le groupe négocié et l’état de réutilisation sans supposer une liste exhaustive de groupes autorisés.

```sh
LC_ALL=C sort /path/to/closed-tls-groups.log | uniq -c
```

Consignez explicitement les lignes aux valeurs manquantes, les enregistrements invalides et les noms non reconnus. Normalisez les identifiants de groupe selon l’IANA, puis calculez les requêtes classiques divisées par les requêtes classiques reconnues plus les requêtes hybrides reconnues. Consignez le nombre classifié et le total avec cette proportion. Si le dénominateur est nul, signalez un trafic insuffisant. Une requête HTTP synthétique vérifiée peut contrôler indépendamment que le chemin de journalisation enregistre encore les nouvelles observations. [4, 10, 18]

**Conservez une ligne par trajet de test.** Enregistrez la révision, les versions du binaire et du fournisseur, l’heure, le réplica/IP, le SNI, l’offre, le résultat de vérification de la chaîne et du nom d’hôte, la version et le groupe sélectionnés ou le motif d’échec. Pour les modifications, ajoutez les résultats avant/après, la décision de l’opérateur et la révision de retour arrière. Ce dossier permet à l’ingénieur suivant de distinguer les changements de politique des changements de client ou de route.

<!-- page -->

## Références et méthode

Les sources ont été vérifiées le 4 décembre 2026. Les recommandations opérationnelles synthétisent les normes, les mécanismes des fournisseurs et les contrôles loopback indiqués. Les exigences des RFC, le comportement des implémentations et les choix de politique locale ont des portées différentes. Ce guide technique s’appuie sur des sources primaires et un examen contradictoire interne.

1. [NIST FIPS 203](https://csrc.nist.gov/pubs/fips/203/final). Norme ML-KEM, août 2024. La page de publication renvoie aux errata applicables.
2. [IETF RFC 9846](https://www.rfc-editor.org/rfc/rfc9846.html). TLS 1.3, juillet 2026, Standards Track. Les sections 4.1–4.4 couvrent la négociation et l’authentification. Remplace la RFC 8446.
3. [IETF RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html). Mécanismes hybrides d’accord de clé, août 2026, Standards Track. Les sections 4–7 couvrent les groupes, le contexte, la sécurité et les affectations.
4. [Groupes pris en charge TLS de l’IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8). Entrées de registre 4587–4589 et anciennes entrées de brouillon.
5. [NIST IR 8547, version finale](https://csrc.nist.gov/pubs/ir/8547/final). Transition vers les normes de cryptographie post-quantique, octobre 2026.
6. [NIST CSWP 39 Update 1](https://csrc.nist.gov/pubs/cswp/39/upd1/considerations-for-achieving-crypto-agility/final). Considérations pour atteindre l’agilité cryptographique, juin 2026.
7. [IETF RFC 9525](https://www.rfc-editor.org/rfc/rfc9525.html). Identité de service dans TLS, novembre 2023, Standards Track. Sections 4–6.
8. [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules). Modules validés et politiques de sécurité publiées.
9. [IETF RFC 9852](https://www.rfc-editor.org/rfc/rfc9852.html). Les nouveaux protocoles utilisant TLS doivent exiger TLS 1.3, juillet 2026, BCP 195.
10. [Module SSL HTTP de NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html). Sélection des groupes, variables négociées et proposées, directives de protocole, ticket et session.
11. [Configuration des groupes OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/). Tuples de groupes, préférences et parts de clé initiales.
12. [Liste OpenSSL 3.5](https://docs.openssl.org/3.5/man1/openssl-list/). Liste des groupes pris en charge.
13. [Paramètres de ligne de commande NGINX](https://nginx.org/en/docs/switches.html). Options pour la configuration, le préfixe, les tests et les dumps.
14. [Sélection des serveurs virtuels NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection). Étapes de sélection par adresse, serveur par défaut et SNI.
15. [Contrôle de NGINX](https://nginx.org/en/docs/control.html). Validation du rechargement, transfert entre workers et échecs de modification.
16. [Options SSL OpenSSL 3.5](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/). Tickets de session TLS 1.3 et SSL_OP_NO_TICKET.
17. [OpenSSL 3.5 s_client](https://docs.openssl.org/3.5/man1/openssl-s_client/). Vérification du pair, SNI, groupes, entrée/sortie de session et inspection des résultats.
18. [Module de journalisation HTTP NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html). Journalisation des requêtes, sélection d’emplacement, mise en tampon et vidage.
19. [Fonctions de requête Prometheus](https://prometheus.io/docs/prometheus/latest/querying/functions/). Augmentations de compteurs, échantillons manquants et fenêtres temporelles. Les seuils d’alerte de ce document relèvent des choix de l’opérateur.
20. [API Control NGINX](https://blog.nginx.org/blog/nginx-control-api-view-in-memory-configuration-and-reload-via-http-requests). Interface facultative de configuration en mémoire et de rechargement, introduite en 1.31.5.
