# Surveiller la migration TLS

Le paquet exécute un contrôle ponctuel après déploiement ou exporte les preuves d’un pytest existant. Les sources ont des labels `check` distincts et publient un instantané par service/environnement stable. Aucun agent ni SDK n’est requis dans les processus applicatifs.

## Essayer sur un service HTTPS déployé

Depuis l’environnement contenant le wheel installé et Python 3.15+ lié à OpenSSL 3.5+ compatible hybride, remplacez l’URL d’exemple par celle du service. Ajoutez `--ca-file` pour une racine privée.

```sh
pqtls-check https://uploads.example.com \
  --service uploads-api --environment staging --metrics-file uploads.prom
```

La commande effectue une négociation TLS 1.3, valide chaîne et nom d’hôte, et imprime un JSON avec groupe, durée et code de motif borné. Elle n’envoie aucune requête HTTP. Exemple classique : `{"result":"classical","reason":"negotiated","group":"x25519","duration_seconds":0.031}`. Les erreurs DNS, délai dépassé, certificat invalide, échec TLS et runtime local inadapté ont des motifs distincts et donnent `inconclusive`. Un endpoint TLS 1.2 uniquement donne également un résultat TLS 1.3 non concluant. La sonde propose X25519MLKEM768 et trois groupes classiques. Le résultat décrit le groupe choisi sur le chemin testé, terminateur TLS compris.

Par défaut, tous les résultats signalés correctement renvoient le code 0. `--require-hybrid` renvoie 1 pour un résultat classique et 2 pour un résultat non concluant. Les erreurs d’entrée/sortie échouent toujours. Le fichier métrique est écrit avant le code de politique, afin que CI puisse publier les preuves d’un contrôle échoué.

### Interpréter la sortie de la sonde

| Résultat et motif JSON | Sens et vérification suivante |
| --- | --- |
| `hybrid / negotiated` | Cette sonde a négocié X25519MLKEM768; lire `group`. |
| `classical / negotiated` | L’endpoint et la sonde ont choisi un groupe classique offert. Examiner la politique du terminateur atteint. |
| `inconclusive / certificate_verification` | Vérifier chaîne de confiance et nom d’hôte de l’URL. |
| `inconclusive / tls_handshake` | Négociation échouée; un endpoint TLS 1.2 uniquement en est une cause reproductible. |
| `inconclusive / dns`, `connection_error`, `timeout` | Vérifier résolution, accès et réactivité du handshake depuis l’hôte de sonde. |
| `inconclusive / unsupported_runtime`, `local_tls_configuration`, `unrecognized_group` | Vérifier interpréteur, CA, prise en charge des groupes et groupe rapporté si disponible. |

Avec `--require-hybrid`, une sortie non nulle peut tout de même produire JSON complet et instantané. Un argument CLI invalide renvoie 2 avant la collecte. Ne publiez que l’instantané écrit par l’invocation courante. Voir le [guide de validation](../TESTING.md).

## Exporter le contrôle pytest existant

```sh
python -m pytest examples/test_upload.py \
  --pqtls-metrics-file client.prom \
  --pqtls-service upload-worker --pqtls-environment staging
```

`--pqtls-python` peut toujours pointer vers un assistant distinct compatible. Sans `--pqtls-metrics-file`, pytest n’émet aucune télémétrie. Avec cette option, seul le contrôleur écrit l’instantané final, y compris les comptes des workers xdist. Sélectionnez les tests d’intégration représentatifs de la charge. Les tests de repli et d’échec de confiance inclus dans le prototype produisent ces observations s’ils sont sélectionnés. Le code pytest reste régi par les assertions; une assertion applicative sans rapport peut échouer malgré un handshake hybride.

## Métriques

| Métrique | Sens d’un échantillon |
| --- | --- |
| `pqtls_last_run_observations{service,environment,check,result}` | Nombre d’observations de la dernière exécution; résultat hybrid, classical ou inconclusive. Le contrôle endpoint donne une observation. Pour la fixture, une connexion avec requête terminée en donne une. Les erreurs de handshake et fixture sans preuve contribuent à inconclusive. Une exécution mixte peut rapporter plusieurs résultats. |
| `pqtls_last_run_timestamp_seconds{service,environment,check}` | Heure de fin Unix, pour distinguer un contrôle récent d’un ancien instantané encore collecté. |
| `pqtls_last_run_duration_seconds{service,environment,check}` | Durée du contrôle endpoint, connexion comprise, ou de la session pytest fixture. |

`check` vaut `deployed_endpoint` ou `client_fixture`. Gardez un producteur et une cible par identité service/environnement/check. Utilisez des noms de service stables distincts pour les endpoints suivis séparément. Noms d’hôte, URL, ID pipeline, commits, utilisateurs et messages bruts d’erreur ne sont pas des labels; gardez les détails dans l’artefact JSON du job. Ces échantillons représentent contrôles synthétiques et trafic de test. L’adoption hybride réelle par les utilisateurs exige des mesures distinctes au terminateur TLS.

## Surveiller la dérive

Pour des alertes indépendantes sur la politique disque et d’exécution, installez le [contrôle facultatif de dérive](../nginx/DRIFT.md). Enregistrez les contrôles attendus sous l’identité stable `policy_drift` pour les alertes d’exécution manquante.

## Relier Prometheus et Alertmanager

Pour acheminer les alertes du toolkit vers un canal et recevoir les messages de récupération, suivez la [configuration Slack facultative](slack/README.md).

**Exécuteur persistant.** Si l’hôte exécute Node Exporter, écrivez dans un fichier `.prom` unique de son répertoire textfile configuré. Le remplacement est atomique. Un chemin distinct par service/environnement/check; sérialisez les écritures d’une identité sur un système partagé.

**Exécuteur CI éphémère.** Le [modèle GitLab](../ci/gitlab-pqtls.yml) peut publier chaque résultat vers Prometheus Pushgateway par PUT HTTPS. Sans `PQTLS_PUSHGATEWAY`, seuls les artefacts CI locaux sont conservés. Configurez accès et autorités de confiance du gateway, faites-le collecter par Prometheus, puis chargez les règles ci-dessous. L’équipe plateforme peut installer wheel, runtime Python et curl dans son image CI partagée. Exemple après inclusion du modèle :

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

Déclarez l’étape `verify` entre déploiement staging et promotion. Le job de déploiement exporte `DEPLOYED_URL` dans un rapport dotenv. Fournissez l’URL du gateway par configuration plateforme. Activez le gate avec `PQTLS_ENFORCE=1` si approprié. Gardez chemin réseau et authentification du runner cohérents. Lors du retrait, supprimez la règle d’inventaire et le groupe gateway ou fichier textfile du service retiré.

Chargez [pqtls.rules.yml](pqtls.rules.yml) avec `rule_files` de Prometheus. Pour les contrôles planifiés, copiez [expected.example.yml](expected.example.yml) et inscrivez les identités réelles attendues. Reliez Prometheus à Alertmanager et routez selon `severity` et `service`.

| Alerte | Déclencheur et action |
| --- | --- |
| `PQTLSHybridRegression` | Élevée. Un contrôle récent observe du classique après un résultat hybride uniquement enregistré dans les 24 h pour la même identité. Examinez déploiement et configuration TLS. |
| `PQTLSClassicalObserved` | Avertissement. Un contrôle frais observe du classique sans référence hybride vérifiée récente. Révisez la couverture de migration. Supprimée quand la régression s’applique. |
| `PQTLSCheckInconclusive` | Avertissement. Une exécution récente comprend échec de handshake ou preuve manquante. Consultez JSON de sonde ou échec pytest. |
| `PQTLSCheckMissing` | Avertissement. Contrôle attendu sans échantillon de moins de 30 min pendant 5 min; couvre aussi les contrôles jamais signalés. Vérifiez exécution, publication et collecte. |

Les seuils supposent un contrôle périodique d’environ 10 minutes. Un job uniquement au déploiement peut rester silencieux des jours. Ne l’inscrivez pour les alertes d’absence que si une cadence régulière est prévue, ou ajustez les fenêtres. Les observations fraîches effacent la condition à l’évaluation suivante. La collecte peut manquer une transition brève entre scrapes; les artefacts JSON CI conservent chaque exécution.

## Vérifier les règles

```sh
cd monitoring
promtool check rules pqtls.rules.yml expected.example.yml
promtool test rules pqtls.rules.test.yml
```

Les scénarios couvrent première observation classique, régression confirmée, rétablissement, observation non concluante, instantané ancien et service jamais signalé. Pour visualiser la couverture Grafana, utilisez une table Prometheus de `pqtls_last_run_observations{check="deployed_endpoint",result="hybrid"} and on(service,environment,check) pqtls:recent_check`; pour l’âge en secondes : `time() - pqtls_last_run_timestamp_seconds`.

Références : [métriques Prometheus pour tâches](https://prometheus.io/docs/practices/pushing/), [règles d’alerte](https://prometheus.io/docs/prometheus/latest/configuration/alerting_rules/), [tests de règles](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/).
