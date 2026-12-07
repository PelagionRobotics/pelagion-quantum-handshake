# Tableau de bord et rapports de déploiement

## Tableau de bord Grafana en direct

Sur un hôte Linux avec Docker Compose et Python 3, lancez `sh visibility/start.sh` depuis le toolkit extrait. Connectez-vous comme `admin` avec le mot de passe initial de `visibility/.env`. Ouvrez **TLS migration evidence** à `http://127.0.0.1:3000/d/pqtls-overview`. Le script provisionne Grafana, Prometheus et un exportateur textfile sur loopback. Gardez le fichier d’environnement privé. Les volumes persistants conservent les données Grafana et Prometheus. Lancez `docker compose stop` depuis le répertoire visibility pour arrêter la pile.

Démarrez le collecteur Rust sur le même hôte que NGINX. Son adresse de scrape par défaut est `127.0.0.1:9469`. Définissez les labels de service/environnement dans `visibility/prometheus/collectors.json` et les contrôles attendus dans `visibility/prometheus/expected.rules.yml`. Envoyez les instantanés fixture, endpoint et dérive dans des fichiers `.prom` distincts de `visibility/snapshots/`, ou définissez `PQTLS_SNAPSHOT_DIR` sur un répertoire lisible existant avant le démarrage. Utilisez le même service et environnement pour créer les instantanés. Redémarrez Prometheus après modification des règles. L’inventaire d’exemple est uploads-api/staging.

Le tableau couvre les observations fixture et endpoint, la dérive disque/exécution, l’âge des preuves, le trafic, la part classique, la santé source/scrape et les contrôles attendus manquants. Les panneaux nécessitent des preuves de leurs sources configurées. Pour une instance Grafana existante, importez `grafana/dashboards/pqtls.json` depuis ce répertoire, configurez une source Prometheus avec l’UID `pqtls-prom` et fusionnez les jobs de scrape et règles d’inventaire dans Prometheus. Les URL loopback de la configuration compose fournie supposent le réseau hôte Linux.

## Un rapport HTML et PDF par déploiement

Installez le wheel avec l’extra reports, y compris ReportLab. Rassemblez les fichiers suivants du même déploiement dans un répertoire de preuves neuf. Conservez les codes de sortie des processus, même pour les contrôles échoués. Toutes les sources facultatives peuvent être omises; les omissions apparaissent dans les deux rapports.

| Source | Fichiers d’entrée |
|---|---|
| Fixture | `fixture.prom` produit par pytest et `fixture.exit` contenant son code de sortie |
| Sonde d’endpoint | `probe.prom` et `probe.exit`; `probe.json` de stdout facultatif |
| Contrôle de dérive | `drift.prom` et `drift.exit`; `drift.json` de stdout facultatif |
| Collecteur | `collector.prom` issu d’un scrape réussi du collecteur prévu et `collector.time` contenant l’heure de capture Unix |

```sh
python -m pip install 'dist/pytest_pqtls-0.8.0-py3-none-any.whl[reports]'
pqtls-report --service uploads-api --environment staging --deployment release-42 \
  --artifacts ./evidence --output ./reports/release-42
```

Ouvrez `report.html` dans un navigateur, partagez `report.pdf` ou inspectez `report.json`. Le répertoire de sortie doit être neuf. Un rapport terminé peut signaler des preuves manquantes, anciennes ou incomplètes. Le statut de la commande concerne la création des artefacts; les statuts des contrôles d’origine déterminent la politique du pipeline. La fenêtre de fraîcheur par défaut est de 1 800 secondes. `--max-age` la modifie et `--since` exige des preuves recueillies après un horodatage de déploiement précis. Les comptes du collecteur couvrent la durée de vie du processus; utilisez les panneaux Grafana par fenêtre temporelle pour voir les variations du trafic.

Pour GitLab, définissez `PQTLS_REPORTS=1` sur un job qui étend le modèle fourni `.pqtls-check` et installez l’extra reports dans son image d’exécution. Le job écrit HTML, PDF et JSON dans ses artefacts conservés `pqtls-result/`. Définissez `PQTLS_EXTRA_EVIDENCE` vers le répertoire d’artefacts des jobs fixture, dérive et collecteur de confiance pour ce même déploiement. Le job obtient lui-même les preuves de l’endpoint. Les modèles et rapports d’exemple n’envoient aucun message à un espace de travail externe.
