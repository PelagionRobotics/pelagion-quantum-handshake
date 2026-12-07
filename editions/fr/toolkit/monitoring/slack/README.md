# Envoyer les alertes du toolkit vers Slack

Activez cette intégration si l’équipe souhaite un message Slack au déclenchement d’une alerte TLS puis à sa résolution. Prometheus évalue les règles du toolkit. Alertmanager regroupe les notifications et les envoie au canal choisi pour le webhook Slack entrant. L’envoi Slack est indépendant du chemin de requête NGINX. Collecteur, sonde et fixture fonctionnent sans Slack.

## Relier un canal

1. Activez Incoming Webhooks dans une application Slack de l’espace de travail. Choisissez **Add New Webhook to Workspace**, sélectionnez le canal et autorisez l’application. Un webhook entrant moderne est lié à ce canal. [Configuration du webhook Slack](https://docs.slack.dev/messaging/sending-messages-using-incoming-webhooks/)
2. Stockez l’URL complète comme secret et montez-la dans un fichier lisible par Alertmanager à `/run/secrets/pqtls-slack-webhook`. Le fichier contient uniquement l’URL. Si le montage secret est ailleurs, modifiez `api_url_file` dans le receiver. Ne mettez pas l’URL dans Git ou les artefacts CI.
3. Fusionnez [receiver.yml](receiver.yml) dans la liste **receivers** d’Alertmanager. Remplacez le nom de canal d’exemple par celui autorisé par le webhook. Fusionnez [route.yml](route.yml) dans **route.routes**, avant les enfants existants susceptibles de consommer les mêmes alertes. Les deux fichiers sont des fragments de listes YAML. [Configuration Alertmanager](https://prometheus.io/docs/alerting/latest/configuration/#slack_config)
4. Vérifiez la configuration complète avec `amtool check-config /path/to/alertmanager.yml`, puis rechargez Alertmanager selon la procédure normale. Pour une installation existante, vérifiez aussi le routage des labels de service : `amtool config routes test --config.file=/path/to/alertmanager.yml alertname=PqTlsLiveLogUnavailable job=pqtls-collector`.
5. Chargez dans Prometheus les [règles fixture et sonde](../pqtls.rules.yml) et/ou les [règles du collecteur actif](../../collector/examples/pqtls-live.rules.yml). Vérifiez que Prometheus transmet les alertes à Alertmanager. Si ce lien existe déjà, réutilisez-le. Exemple minimal de services sur le même hôte :

   ```yaml
   alerting:
     alertmanagers:
       - static_configs:
           - targets: ["127.0.0.1:9093"]
   ```

Pour des conteneurs ou machines distincts, utilisez l’adresse du service Alertmanager joignable depuis Prometheus. Les silences, règles d’inhibition et fenêtres horaires existants s’appliquent toujours.

## Messages Slack

| Source | Alerte exemple | Contexte du message |
| --- | --- | --- |
| Sonde de déploiement | `PQTLSHybridRegression` | Service, environnement, contrôle et résumé de la règle |
| Fixture pytest avec métriques | `PQTLSClassicalObserved` | Service, environnement, contrôle et résumé |
| Dérive de politique | `PQTLSPolicyDrift` | Service, environnement, contrôle et dimension (disque ou runtime) |
| Collecteur NGINX actif | `PqTlsLiveClassicalShareHigh` | Job et instance si disponibles, plus le résumé |

Pendant un incident, le titre commence par `FIRING`; après résolution, par `RESOLVED`. Une résolution signifie seulement que la condition de règle a disparu; elle ne prouve pas que tous les clients négocient désormais l’hybride.

La route correspond aux préfixes `PQTLS` et `PqTlsLive`. Elle attend 30 s pour un groupe initial, regroupe les changements suivants par intervalles de 5 min et rappelle après 4 h pour une alerte persistante. L’opérateur peut ajuster ces paramètres. Avec `continue: true`, les routes sœurs correspondantes suivantes peuvent aussi notifier. Un receiver parent de repli seul est ignoré dès qu’un enfant correspond. Pour notifier aussi une destination existante, ajoutez-la comme sœur correspondante explicite ou la configuration Slack à son receiver. Vérifiez une alerte toolkit et une alerte sans rapport sur l’arbre fusionné.

Pour désactiver, retirez la route enfant et son receiver, puis rechargez. Pour changer de canal, créez un webhook autorisé pour le nouveau canal et mettez à jour le secret monté et la configuration receiver.

<a id="verify-locally"></a>

## Vérification locale

Avec Alertmanager et amtool, lancez depuis la racine du toolkit extrait :

```sh
python3 monitoring/slack/smoke.py --alertmanager alertmanager --amtool amtool
```

Le test valide une configuration fusionnée, démarre Alertmanager, soumet des alertes synthétiques par API et inspecte les pièces jointes Slack livrées à un serveur HTTP local. Il vérifie notifications déclenchées et résolues pour les quatre sources, conserve une destination préalable et exclut une alerte sans rapport de Slack. Les délais de regroupement sont raccourcis et aucun identifiant Slack n’est nécessaire. Une livraison Slack réelle nécessite le webhook du canal et un déploiement activé.
