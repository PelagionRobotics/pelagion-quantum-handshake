# Détecter la dérive de configuration et de politique d’exécution

Utilisez `pqtls-drift` pour vérifier qu’un écouteur NGINX déployé suit toujours une politique TLS approuvée. Une négociation hybride réussie est possible avec les profils préférentiel et obligatoire. Ce contrôle compare les fichiers NGINX à une empreinte approuvée et teste l’endpoint actif avec de nouvelles connexions TLS, notamment une offre classique uniquement. Il n’envoie aucune requête HTTP, ne recharge jamais NGINX et ne corrige pas la politique.

## Approuver une base une fois

Installez le wheel du toolkit sur le vérificateur et utilisez Python 3.15+ lié à OpenSSL 3.5+ compatible hybride pour les tests d’exécution. Le vérificateur doit voir le même exécutable NGINX, la configuration principale, le préfixe, les permissions et le système de fichiers que ceux du déploiement. Définissez `--prefix` si l’instance a un préfixe personnalisé. Choisissez l’origine HTTPS de l’écouteur que vous gérez.

```sh
pqtls-drift baseline --config /etc/nginx/nginx.conf \
  --policy require-hybrid --origin https://api.example.com \
  > api-baseline.candidate.json
```

Générez le candidat depuis un déploiement vérifié et examiné, ou un build équivalent monté aux mêmes chemins. Examinez la politique prévue, l’endpoint et l’empreinte. Effectuez un contrôle sur cet endpoint de référence, puis stockez le JSON accepté dans le contrôle de version ou un artefact de déploiement en lecture seule. Le remplacement du fichier approuvé est une action opérateur distincte. Les contrôles planifiés ne font que lire ce fichier. Pour tout changement intentionnel, examinez un nouveau candidat avant de l’approuver.

Le JSON contient l’origine, le profil attendu, la version du schéma et le SHA-256 de toute la sortie `nginx -T` réussie. Il ne contient pas le dump de configuration. L’empreinte couvre le texte de la configuration principale et incluse, les noms de fichier et leur ordre. Les commentaires ou directives NGINX sans rapport déclenchent aussi une dérive disque. Le contenu des certificats/clés référencés, l’environnement externe et les autres options de démarrage du processus ne sont pas couverts. Une configuration absente ou invalide donne un résultat disque non concluant. [Référence des options NGINX](https://nginx.org/en/docs/switches.html)

## Exécuter après déploiement et périodiquement

```sh
pqtls-drift check --baseline /etc/pqtls/api-baseline.json \
  --config /etc/nginx/nginx.conf \
  --metrics-file /var/lib/node_exporter/textfile_collector/api-drift.prom \
  --service api --environment production
```

Ajoutez `--ca-file /path/to/private-ca.pem` pour les autorités de confiance privées. Pour tester une réplique précise, ajoutez `--connect-ip 192.0.2.10`. Le client conserve le nom d’hôte de l’origine approuvée pour SNI et la vérification du certificat. Chaque exécution sélectionne une adresse IP de destination pour ses offres. Un répartiteur peut toutefois choisir différents serveurs principaux pour chaque connexion TCP. Pour une assurance par réplique, ciblez directement chaque serveur pertinent et séparez l’identité métrique et le fichier. Le chemin doit terminer TLS sur l’écouteur examiné.

| Disque | Exécution | Interprétation |
| --- | --- | --- |
| correspond | correspond | L’empreinte sur disque correspond et les négociations échantillonnées se sont comportées comme prévu. |
| dérive | correspond | Les fichiers ont changé. Une modification en attente de rechargement, sans rapport ou hors des sondes peut l’expliquer. |
| dérive | dérive | Les fichiers ont changé et une négociation échantillonnée contredit la politique déclarée. |
| correspond | dérive | Les fichiers correspondent à la base, mais l’endpoint contacté se comporte différemment. Vérifiez workers chargés, déploiement et véritable point de terminaison TLS. |
| non concluant | quel qu’il soit | Le contrôle disque n’a pas pu lire ou valider la configuration. Les preuves d’exécution restent disponibles si la base est lisible. |
| quel qu’il soit | non concluant | La sonde n’a pas de résultat fiable, par exemple après une erreur de connexion, de confiance ou de capacité d’exécution. |

Le JSON comprend un résultat global, des résultats disque/exécution indépendants et les preuves disponibles par offre. Le code de sortie 0 signifie que les deux contrôles concordent, 1 qu’au moins une différence est confirmée, et 2 que les preuves sont insuffisantes ou l’invocation invalide. Une différence confirmée prime sur un résultat non concluant dans l’autre dimension.

### Ce qu’établit le test d’exécution

Les deux profils reçoivent un client TLS 1.3 vérifié qui annonce l’hybride mais envoie d’abord une clé classique. La sélection attendue est X25519MLKEM768. Tous deux reçoivent aussi un client TLS 1.3 classique uniquement proposant X25519, P-256 et P-384. Un endpoint préférentiel doit servir ce client; un endpoint obligatoire doit le refuser. Le profil obligatoire ajoute une tentative TLS 1.2. Une réussite classique ou TLS 1.2 vérifiée sur cet endpoint constitue une preuve directe d’incohérence de politique.

Pour un rejet attendu, le vérificateur accepte des alertes TLS spécifiques d’échec de négociation ou de version de protocole provenant du chemin contacté. Une réussite exige aussi un contrôle positif vérifié. Un délai dépassé, une erreur DNS, une connexion fermée ou l’échec de vérification du certificat ne constitue pas une preuve suffisante. Les rejets TLS seuls n’authentifient pas le pair qui les envoie et ne révèlent pas la directive qui a rejeté. Les résultats s’appliquent aux nouvelles négociations complètes avec ces offres; ils ne couvrent pas tous les groupes, la reprise de session ni le comportement applicatif.

## Alerter et récupérer

Planifiez le contrôle dans votre exécuteur existant, par exemple toutes les 10 minutes, et chargez `monitoring/pqtls.rules.yml` dans Prometheus. Enregistrez `check: policy_drift` pour le service/environnement attendu dans l’inventaire existant si vous voulez être alerté en cas d’absence d’exécution. La fenêtre de fraîcheur intégrée est de 30 minutes. Utilisez un fichier métrique séparé de la fixture et de la sonde d’endpoint.

- `PQTLSPolicyDrift` se déclenche sur une divergence confirmée et fraîche, avec `dimension="disk"` ou `dimension="runtime"`.
- `PQTLSPolicyDriftInconclusive` signale un contrôle récent sans preuve pour cette dimension.
- `PQTLSCheckMissing` couvre les contrôles enregistrés qui cessent de produire des instantanés frais.

La [route Slack facultative](../monitoring/slack/README.md) gère les nouveaux noms d’alerte. Mettez à jour les règles Prometheus et fragments Slack lors d’une mise à niveau. Une exécution concordante et fraîche efface la condition de dérive de cette dimension. Examinez les alertes de fraîcheur et de résultat non concluant avec les notifications de rétablissement.

Pour reproduire la séquence modification, rechargement, retour arrière et rétablissement, installez le wheel dans un interpréteur compatible et lancez `python nginx/test_drift.py --nginx /usr/sbin/nginx` depuis la racine du toolkit. Le test ne modifie qu’une instance NGINX locale temporaire.
