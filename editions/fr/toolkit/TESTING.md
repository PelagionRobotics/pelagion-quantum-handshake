# Guide de validation du toolkit TLS · 0.8.0

## Interpréter les trois mesures

| Outil | Origine de l’observation | Sens d’un résultat positif | Exemple qu’il ne démontre pas |
| --- | --- | --- | --- |
| `pq_tls_server` | Groupe serveur sur GET ou POST de longueur fixe terminé auprès d’un serveur loopback temporaire. | Au moins une requête terminée, tous les groupes observés X25519MLKEM768, aucune erreur de handshake enregistrée. | Le groupe utilisé par le CDN de production. |
| `pqtls-check` | Une négociation TLS 1.3 avec certificat et nom vérifiés, initiée par la sonde. | L’endpoint a choisi X25519MLKEM768 parmi les offres sur cette route. | L’offre du client applicatif ou la réussite de sa requête HTTP. |
| `pqtls-collector` | Entrées d’un journal dédié au terminateur NGINX TLS. | Chaque incrément `hybrid` est une requête HTTPS dont le groupe consigné appartient à la liste hybride du collecteur. | Nombre de clients ou de handshakes uniques, ou trafic sur une liaison CDN non observée. |

**Exemple :** fixture et sonde peuvent toutes deux signaler l’hybride alors que le collecteur compte des requêtes classiques. Les deux tests utilisent des clients compatibles; d’autres clients du même terminateur peuvent négocier X25519. Vérifiez la liaison et la population cliente avant de conclure à une contradiction.

Fixture et sonde ciblent X25519MLKEM768. Le collecteur reconnaît aussi SecP256r1MLKEM768 et SecP384r1MLKEM1024, et l’ID hexadécimal des trois groupes hybrides. Une preuve absente reste visible comme `inconclusive` dans Python et comme métriques séparées `missing`, `unknown` ou enregistrement invalide pour le collecteur.

## Cas reproductibles

| Composant/cas | Preuve attendue | Exercice |
|---|---|---|
| Fixture : GET avec query, POST vide et POST de 140 000 octets | Deux nouvelles connexions par cas donnent chacune deux observations hybrides; le grand corps passe par plusieurs lectures. | Client HTTP applicatif → assistant TLS réel sur loopback. |
| Fixture : rejet HTTP | PUT et envoi fragmenté reçoivent 501; Content-Length négatif reçoit 400. Aucun ne donne preuve de requête terminée; un envoi valide ultérieur ajoute une observation. | Client HTTPS standard et assistant. |
| Fixture : TLS échoué/inactif | Client TLS 1.2 uniquement laisse une erreur; handshake sans HTTP n’ajoute pas de groupe; fixture inactive exporte un résultat non concluant. | TLS réel, pytest séparé et contrôle du fichier métrique. |
| Fixture : groupes mixtes/parallèle | Réussite HTTP possible avec groupe classique et assertion hybride échouée; observations de workers agrégées une fois. | Régressions urllib/HTTPX et pytest-xdist. |
| Sonde : serveur classique | Mode par défaut JSON classique et code 0; enforcement même observation et code 1. Les sondes vérifiées n’envoient aucun octet HTTP, même avec chemin URL. | Sous-processus CLI contre serveur TLS local. |
| Sonde : mauvais nom, chaîne non fiable, serveur TLS 1.2 seulement | Nom/chaîne donnent `certificate_verification`; écart version donne `tls_handshake`; enforcement code 2. | Certificats locaux, vrais handshakes et contrôle métrique. |
| Sonde : refus, TLS bloqué, CA absente | `connection_error`, `timeout` ou `local_tls_configuration`; instantané : une mesure non concluante, zéro positive. | Port loopback réservé, écouteur muet ou fichier CA local absent. |
| Sonde : arguments invalides | URL invalide, identifiants URL, port invalide, timeout ≤0/non fini et labels invalides échouent avant connexion; instantané préalable préservé. | Analyseur CLI avec sentinelle de connexion. |
| Sonde : DNS, IPv6, runtime ancien | Erreur résolveur → `dns`; URL IPv6 entre crochets transmet hôte/port attendus; inspection de groupe absente → `unsupported_runtime`. Python 3.12 vérifie aussi la capacité réelle. Réseau IPv6 non testé. | Bouchons résolveur/connexion et contrôle runtime réel. |
| Collecteur : cycle de source | Suit nouvelles entrées, rejoue via `--from-start`, remet compteurs à zéro au redémarrage, lit journal créé après démarrage et vide écritures tardives pendant rotation. | Binaire livré, vrais fichiers temporaires et scrapes HTTP. |
| Collecteur : analyse/labels | Découper le flux à chaque frontière donne mêmes totaux. Ligne 512 octets acceptée; 513 augmente invalides une fois; ligne valide suivante comptée. Inconnus restent dans une série. | Tests unitaires Rust, malformations et UTF-8 invalide. |
| Collecteur : NGINX actif | Chaque preset (avec/sans tampon) compte 1 hybride et 99 classiques; 98 classiques partagent le socket TLS. Le tampon est vérifié après vidage pendant que NGINX tourne. HTTP clair et handshake seul ajoutent zéro entrée. | NGINX, OpenSSL, client HTTPS standard et scrape du binaire. |
| Règles d’alerte | Part classique exactement 5 % non déclenchée; trafic seulement manquant peut déclencher l’alerte de preuve; invalides déclenchent puis se résolvent. Tests couvrent aussi trafic calme, échec scrape, instantané ancien et régression. | Deux suites Prometheus sur séries synthétiques `promtool`. |

## Vérifier l’application de la politique endpoint

La suite NGINX loopback couvre les profils facultatifs. Avec certificats RSA et ECDSA P-256, client hybride seul et client annonçant hybride mais envoyant d’abord une clé classique négocient X25519MLKEM768. Le profil préférentiel sert aussi les clients TLS 1.3 classiques et TLS 1.2; le profil obligatoire les rejette avant HTTP.

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Consultez le [guide des politiques](nginx/README.md) pour la compatibilité et le déploiement.

## Vérifier la dérive disque/runtime

Depuis un environnement avec wheel et Python conscient des groupes, lancez `python nginx/test_drift.py --nginx /usr/sbin/nginx`. Le test démarre un endpoint obligatoire, modifie l’include pour préférer l’hybride, recharge, restaure le fichier strict et vérifie chaque combinaison disque/runtime. Il teste aussi base préférentielle, preuve illisible/invalide, certificat non approuvé et métriques par dimension. [Interpréter les résultats](nginx/DRIFT.md)

## Vérifier Slack localement

Le [smoke test Slack](monitoring/slack/README.md#verify-locally) utilise le receiver Slack natif Alertmanager et un remplaçant loopback du webhook. Il attend quatre notifications actives et quatre résolues, ainsi qu’une livraison à une destination antérieure. Une alerte contrôle sans rapport va uniquement à la destination existante.

## Exécuter les suites

Décompressez la version et placez-vous dans `pytest-pqtls`. Commandes POSIX avec Python 3.15+ compatible hybride lié à OpenSSL 3.5+; l’installation de dépendances peut nécessiter le réseau. Tests TLS sur loopback.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install './dist/pytest_pqtls-0.8.0-py3-none-any.whl[test]'
python -m pytest -q -n 2 tests examples
```

Pour un interpréteur applicatif ancien, installez le wheel et extras test dans Python 3.12 séparé, puis lancez pytest avec `--pqtls-python=/absolute/path/to/the/3.15/python`. Le client reste Python 3.12 avec sa pile TLS; les cas hybrides positifs exigent une bibliothèque TLS compatible.

```sh
cargo test --manifest-path collector/Cargo.toml --locked --offline
python3 collector/tests/smoke.py bin/linux-x86_64/pqtls-collector --nginx /usr/sbin/nginx
promtool test rules monitoring/pqtls.rules.test.yml
promtool test rules collector/examples/pqtls-live.rules.test.yml
```

Le smoke test requiert loopback, CLI OpenSSL et build NGINX HTTP SSL hybride. Omettez `--nginx` pour les scénarios de suivi de fichier. Pour une autre architecture Unix, compilez `cargo build --manifest-path collector/Cargo.toml --release --locked --offline`, puis utilisez `collector/target/release/pqtls-collector`.

## Portée de validation

La suite Python couvre également budgets de reprises, conservation de preuves, sortie flux/lots, admission transactionnelle de file, identité événement, reprise après redémarrage et délais de job. La suite binaire collecteur exerce la limite configurable de reprise source. Voir le [guide d’exécution](execution/README.md).

Exécutions de livraison : Linux x86-64, Python 3.15.2 et 3.12.16 avec assistant 3.15.2, OpenSSL 3.5.9, NGINX 1.26.3, Rust 1.85.1 et promtool 2.53.3. Les suites valident ces configurations. Débit de production, surcoût de journalisation, trafic HTTP/2 ou HTTP/3 et autres terminateurs exigent des mesures séparées.
