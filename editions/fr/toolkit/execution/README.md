# Exécuter des contrôles sur des événements

Installez le wheel dans un environnement Python capable d’exécuter les contrôles de sonde et de dérive. Copiez `runner.example.json`, remplacez l’origine d’exemple par une origine gérée et indiquez la base examinée et les chemins NGINX. Les chemins des arguments de cible sont relatifs au répertoire du registre. L’exécuteur utilise son propre interpréteur. La cible `fixture` lance une suite pytest de confiance avec le plugin chargé. Indiquez vos tests, installez leurs dépendances et définissez `PQTLS_PYTHON` si un interpréteur d’assistance distinct est nécessaire. Réservez le répertoire de travail et les tests à la même limite de confiance qu’un job CI.

## Choisir un mode de livraison

| Mode | Entrée et exécution | Sortie |
| --- | --- | --- |
| Déclenchement | `pqtls-run trigger` après déploiement ou rechargement réussi. Chaque type est dirigé vers ses cibles configurées. | Un résultat JSON par cible; le code de sortie peut conditionner le pipeline. |
| Flux | Un objet JSON par ligne vers `pqtls-run stream`; chaque événement complet démarre aussitôt. | Un résultat par cible après chaque événement, même si stdin reste ouvert. |
| Lot | `pqtls-run batch --batch-size 25`; démarre quand le lot est plein ou l’entrée close. Cibles séquentielles. | Un objet JSON par lot, résultats regroupés par événement; EOF vide le lot partiel final. |
| File | Ajoutez `--queue /path/to/checks.sqlite`. Les admissions d’un lot partagent une transaction. | Confirmation après validation; un worker local distinct exécute et sauvegarde les résultats. |

Dans un pipeline, attribuez à chaque événement un ID stable. Un hook de rechargement ne soumet l’événement qu’après réussite du rechargement.

```sh
pqtls-run trigger --config checks.json --type deployment.finished --id "deploy-$CI_PIPELINE_ID"
pqtls-run stream --config checks.json < events.ndjson
pqtls-run batch --batch-size 25 --config checks.json < events.ndjson
```

Ligne d’exemple : `{"id":"reload-42","type":"nginx.reloaded"}`. L’événement `ci.test` choisit la suite de téléversement fournie si le registre se trouve dans le répertoire `execution` d’origine. Un événement ne fournit que son ID et son type enregistré. Les opérateurs configurent endpoints, arguments et routage dans le registre. Une étape CI, un hook de service ou un consommateur de messages peut lancer la CLI; un récepteur exposé au Web exige un adaptateur distinct.

## Paramètres de nouvelle tentative

Par défaut, les contrôles Python s’exécutent une fois. `retries` est le nombre de tentatives **supplémentaires**; 2 permet 3 tentatives au total. La politique globale se trouve sous `retry`, la surcharge du type sous `check_types`, et une surcharge facultative `retry` sur chaque cible. Les dictionnaires fusionnent dans cet ordre. L’opération remplace ensuite les valeurs effectives. Un budget par motif peut réduire le total. La `deadline` de cible borne le contrôle géré, tentatives et délais compris (120 s par défaut).

| Champ | Sens | Défaut |
| --- | --- | --- |
| `retries` | Tentatives supplémentaires maximales par opération et job | 0 |
| `delay`, `factor`, `cap` | Première attente (s), multiplicateur (1 = délai fixe), attente max. (s) | 0.25, 2, 10 |
| `jitter` | Fraction 0–1; chaque attente est uniforme entre `delay × (1 − jitter)` et le délai plafonné courant | 0 |
| `operations` | Surcharges parmi `probe`, `resolve`, `config`, `hybrid_capable`, `classical_only`, `tls12`, `metrics`, `helper_start` | Hérité |
| `reason_limits` | Tentatives supplémentaires par cause; 0 désactive. Causes : `timeout`, `dns`, `name_resolution`, `connection_error`, `nginx_timeout`, `io_transient`, `helper_timeout`, `helper_busy` | Budget d’opération |

L’exemple autorise une reprise de la sonde API après timeout, une reprise DNS pour `dns` et aucune reprise du dump NGINX. Le résolveur de dérive utilise `name_resolution`. Les limites par motif et le total par opération s’appliquent aux erreurs mixtes.

Pour les commandes autonomes, placez la politique interne dans un JSON séparé. Les valeurs d’environnement de `PQTLS_RETRY_JSON` sont fusionnées avec le fichier. `--retries` remplace les comptes globaux et par opération, mais respecte les limites par motif. Les jobs gérés utilisent la politique résolue du registre.

```sh
pqtls-check https://api.example.test --retry-config retry.json --require-hybrid
pqtls-drift check --baseline approved.json --config /etc/nginx/nginx.conf --retries 0
pytest --pqtls-retry-config retry.json --pqtls-helper-retries 2
```

Une négociation classique, une erreur de certificat, un rejet TLS explicite et une dérive confirmée terminent leur opération. Les nouvelles tentatives de l’assistant couvrent uniquement le démarrage. Les reprises normales ne relancent ni assertion pytest ni requête applicative. La récupération après crash peut rejouer toute une suite: choisissez `--crash-retries 0` pour les tests à effets non répétables. Une erreur transitoire d’écriture d’instantané peut répéter la publication sans répéter la négociation. Les commandes autonomes émettent avertissements et épuisements en JSON sur stderr; l’exécuteur géré joint ces diagnostics au résultat.

## Opérations de file et gestion des échecs

Créez la base dans un répertoire inscriptible du stockage local persistant et lancez un worker sur le même hôte. Le producteur sauvegarde arguments et politique résolue. Gardez les CA, bases et configurations référencées accessibles au worker.

```sh
pqtls-run trigger --config checks.json --type nginx.reloaded --id reload-42 --queue ./checks.sqlite --capacity 500
pqtls-run work --queue ./checks.sqlite --follow --poll 0.5 --crash-retries 1
pqtls-run result --queue ./checks.sqlite --id reload-42
pqtls-run prune --queue ./checks.sqlite --older-than 604800
```

- Une base accepte plusieurs producteurs concurrents et un worker. Les cibles d’un événement entrent ensemble. Au-delà de la capacité, réponse `queue_full`, code 2; réessayez l’événement rejeté quand la place revient. Capacité par défaut : 10 000 jobs en attente.
- Répéter ID et type renvoie `duplicate` tant que l’événement est conservé; un type contradictoire renvoie `id_conflict`. Les exécutions en ligne ont lieu pour chaque entrée, même avec ID répété.
- Le worker sauvegarde le résultat avant émission. S’il est interrompu avant validation, il peut rejouer le job; un démarrage supplémentaire est autorisé par défaut. `--crash-retries 0` enregistre une erreur explicite lors de la récupération. Un enfant peut finir sa tentative après l’arrêt du parent. Considérez la publication métrique comme répétable. La file vise un traitement local au moins une fois avec récupération bornée.
- `work` vide la file puis quitte; `--limit N` borne l’exécution et `--follow` attend de nouveaux événements. `result` rapporte état, démarrages et preuves; son code concerne la recherche, l’issue du contrôle est dans le job sauvegardé. L’élagage supprime enregistrements terminés et historique de déduplication.
- Les événements invalides signalent leur ligne, puis l’entrée continue. Configuration invalide, stockage, échéance ou processus échoué produisent une erreur. Codes de l’exécuteur : 2 pour preuve non concluante ou échec opérationnel, 1 pour violation en mode enforcement, 0 pour succès. En mode rapport seul, une alerte classique peut renvoyer 0. Une cible fixture rapporte verdict pytest, code et dernière ligne de synthèse; échec de tests = 1, erreur de configuration/collecte = 2. Pour lot ou vidange, le code maximal prévaut. Le code 0 du producteur confirme seulement l’admission.
- Les jobs sonde/dérive terminés gardent leurs preuves TLS si disponibles même si la publication métrique échoue. Une échéance stricte peut interrompre avant preuve complète. Limitez l’accès base et journaux aux opérateurs concernés.

## Collecteur et intégrations

Le processus Rust séparé suit continuellement les journaux NGINX. `--poll-ms`, `--retry-ms`, `--retry-max-ms` et `--max-retries` règlent interrogation et récupération par collecteur. Valeurs par défaut : polling 100 ms et nouvelle tentative fixe 100 ms illimitée. Une lecture réussie remet à zéro le compteur d’échecs. Un délai maximal plus élevé permet un backoff exponentiel plafonné. À épuisement, le suivi s’arrête, l’endpoint métrique reste disponible et `pqtls_live_log_source_up 0` est signalé. Redémarrez après réparation de la source. Les enregistrements partiels ou mal formés restent gérés par l’analyseur borné et les compteurs existants.

L’exemple GitLab Pushgateway expose `PQTLS_PUSH_RETRIES`, `PQTLS_PUSH_RETRY_DELAY` et `PQTLS_PUSH_TIMEOUT` pour curl. Alertmanager gère toujours le regroupement et l’envoi Slack. Les paramètres de reprise des jobs concernent les contrôles; réglez le délai des notifications dans l’[intégration Slack](../monitoring/slack/README.md).
