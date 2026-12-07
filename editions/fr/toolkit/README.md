# pytest-pqtls

La version 0.8.0 ajoute un [tableau de bord en temps réel et des rapports de déploiement](visibility/README.md).

La version 0.7.0 ajoute des [nouvelles tentatives configurables, des lots, des flux et une file d’événements durable](execution/README.md). Déclenchez des suites pytest nommées, des sondes de déploiement et des contrôles de dérive en ligne, ou soumettez-les à un worker local. Les commandes existantes restent utilisables seules.

Le [contrôle facultatif de dérive NGINX](nginx/DRIFT.md) compare une empreinte de configuration examinée aux fichiers sur disque et vérifie séparément ce que l’endpoint accepte. Il détecte un endpoint en mode obligatoire qui autorise silencieusement les connexions classiques alors que les clients habituels négocient toujours l’hybride. Le contrôle s’intègre aux alertes Prometheus existantes et aux alertes Slack facultatives.

| Commencez ici pour savoir… | Commande | Preuve |
| --- | --- | --- |
| Si le client HTTP réel de notre application peut négocier X25519MLKEM768 | La fixture pytest `pq_tls_server`. Dirigez le client vers son URL et faites confiance à son autorité de certification temporaire. | Groupes des requêtes de test terminées, ainsi que négociations échouées observées par la fixture. |
| Ce que l’endpoint TLS déployé négociera avec notre sonde | Installez le même wheel, puis lancez `pqtls-check https://your-host`. | Une négociation TLS 1.3 vérifiée. La sonde n’envoie aucune requête HTTP. |
| Les groupes utilisés par les clients sur ce déploiement NGINX | Lancez `pqtls-collector` avec le journal d’accès HTTPS et collectez `/metrics`. | Nombre de requêtes par classe de groupe négociée sur ce terminateur TLS. |

Pour la configuration, consultez [l’exemple de fixture ci-dessous](#run-the-demo), le [guide des sondes et de la télémétrie](monitoring/README.md) ou le [démarrage rapide du collecteur](collector/README.md). Pour comparer les résultats, reproduire les suites et connaître les limites testées, consultez le [guide de validation](TESTING.md).

<a id="run-the-demo"></a>

## Exécuter la démonstration

Extrayez l’archive, ouvrez le répertoire `pytest-pqtls` et lancez ces commandes. La configuration la plus simple utilise Python 3.15+ lié à OpenSSL 3.5+ avec le groupe hybride disponible.

```sh
python3.15 -m venv .venv
. .venv/bin/activate
python -m pip install ./dist/pytest_pqtls-0.8.0-py3-none-any.whl
python -m pytest -q -s examples/test_upload.py
```

Dans PowerShell, activez l’environnement avec `.venv\Scripts\Activate.ps1`. Le plugin est enregistré via le point d’entrée pytest. L’installation depuis les sources est également possible avec `python -m pip install .`.

Le résultat attendu est un téléversement réussi et `{'X25519MLKEM768': 1}`. Pour montrer une régression dans le *même* test sous un shell POSIX, lancez :

```sh
PQTLS_DEMO_CLASSICAL=1 python -m pytest -q examples/test_upload.py
```

Cette commande se termine intentionnellement avec le code 1. Le téléversement renvoie 200, puis la fixture signale le groupe classique observé. Dans PowerShell, définissez `$env:PQTLS_DEMO_CLASSICAL = "1"` avant pytest, puis supprimez-le avec `Remove-Item Env:PQTLS_DEMO_CLASSICAL`.

## Utiliser le véritable environnement Python de l’application

Si l’application utilise une version antérieure de Python, installez le wheel dans son environnement de test. Pointez l’assistant vers un interpréteur distinct et compatible. Seul le serveur s’exécute avec cet interpréteur.

```sh
python -m pytest --pqtls-python=/path/to/python3.15 -q -s examples/test_upload.py
```

`PQTLS_PYTHON` définit le même chemin pour un job CI. L’interpréteur de l’application peut charger le plugin avec Python 3.10+ et doit prendre en charge le groupe hybride pour que la démonstration positive réussisse. Si son environnement n’offre pas cette prise en charge, l’échec de l’assertion est attendu. Pour installer l’assistant sur une machine de développement, utilisez par exemple `uv python install 3.15`, puis le chemin donné par `uv python find 3.15`.

## L’ajouter à un test existant

Utilisez le client normal de l’application et une nouvelle connexion. Fournissez l’URL de base de la fixture et son autorité de certification temporaire par les mêmes chemins de configuration que ceux déjà employés par l’application. Conservez ses paramètres habituels d’échange de clés. Cet exemple suppose une fabrique de clients existante avec ces options.

```python
def test_document_submission(pq_tls_server):
    client = make_document_client(
        base_url=pq_tls_server.url,
        ca_bundle=pq_tls_server.ca_file,
    )
    assert client.upload(b"test document").status_code == 200
    pq_tls_server.assert_hybrid_key_exchange()
```

La fixture accepte GET et POST de longueur fixe sur tout chemin, et renvoie `200 ok` en HTTP/1.x. Les clients doivent pouvoir accéder directement à loopback et faire confiance à l’autorité de certification de la fixture. Les tests exigeant une réponse propre à l’application, HTTP/2 ou des téléversements fragmentés nécessitent une extension. Chaque instance de fixture a son propre port, sa propre autorité, son assistant et ses observations. Elle ferme la connexion après chaque réponse et abandonne les corps de requête.

| Résultat | Signification |
| --- | --- |
| Réussite | Au moins une requête s’est terminée et toutes les connexions observées portant une requête ont négocié le groupe hybride cible. L’assertion renvoie le nombre par groupe. |
| Groupe classique signalé | La requête HTTP a fonctionné avec un échange de clés classique. Vérifiez la bibliothèque TLS du client et les groupes configurés. |
| Aucune requête terminée, erreur de négociation ou groupe manquant | La fixture ne dispose pas de preuves fiables. L’assertion échoue et indique la raison. |
| Erreur de configuration de l’assistant | Vérifiez l’interpréteur sélectionné, son OpenSSL lié et les groupes disponibles. |

Cette mesure porte sur les connexions exercées par le test. Un répartiteur de charge ou un proxy de production peut négocier un autre groupe. L’autorité temporaire utilise des signatures de certificat classiques. Le trafic de production, les signatures post-quantiques et les autres protocoles applicatifs exigent leurs propres contrôles.

## Reproduire les tests du prototype

Installez les dépendances de test supplémentaires dans le même environnement que pytest, puis lancez :

```sh
python -m pip install '.[test]'
python -m pytest -q -n 2 tests examples
```

Les tests couvrent urllib et HTTPX, les clients hybrides et classiques, les connexions mixtes, l’absence de requête, le rejet du certificat, les erreurs de configuration et le nettoyage après une assertion. L’exemple exécute le téléversement avec les valeurs normales du client. Pour reconstruire le wheel fourni, lancez `python -m pip wheel --no-deps . -w dist`.
