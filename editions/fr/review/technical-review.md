# Examen contradictoire de pytest-pqtls 0.7.0

**4 décembre 2026 · Produit examiné et décision de livraison**

Le toolkit distingue les profils NGINX préférentiel et obligatoire lors de tests contrôlés et observe l’échange de clés hybride sur de vraies requêtes. Il convient à un pilote supervisé en préproduction. **Reporter l’utilisation de son code de sortie runner ou des métriques fixture comme unique gate de mise en production.** Tous deux peuvent signaler un succès alors qu’une partie de la mesure a échoué. Cinq constats ont un impact élevé dans les conditions indiquées. Les correctifs prioritaires concernent le traitement des preuves et la supervision des processus; aucun changement de primitive cryptographique n’est proposé.

Le paquet livré est exactement la version examinée. Son SHA-256 est `e5e94b0c99525e84e529fa2f74a2171d972de517ec0f1e0adfb4f8f0de1db1f0`. Les références telles que `jobs.py:85` désignent `src/pytest_pqtls/` dans cette archive, sauf indication contraire. Les remèdes listés sont des propositions.

## Méthode d’examen

Quatre agents GPT-6.2 Sol, avec raisonnement extra-élevé, ont reçu des missions distinctes : examen technique de TLS, fixtures, collecteur et preuves; examen des reprises, file, cycle de vie runner, Prometheus, CI et packaging; et deux analyses indépendantes des normes et guides officiels (IETF/IANA/NIST et NGINX/OpenSSL/procédures). Le responsable a vérifié chemins de livraison, sources, empreinte archive et observations choisies, relancé les suites fournies et refait la matrice manuelle de négociation. Il s’agit d’un examen logiciel interne appuyé par des observations locales reproductibles.

**Priorités.** Élevée : faux succès, remplacement dangereux d’un fichier ou processus non maîtrisé avec conséquence opérationnelle notable. Moyenne : perte de preuve, diagnostic trompeur ou échec dans une condition plus étroite. Faible : défaut borné de validation ou de statut. Ces priorités décrivent l’impact de déploiement, pas un score formel de vulnérabilité.

## Constats de priorité élevée

### H1. Une sonde interrompue peut faire réussir le gate de déploiement

**Observé.** La négociation vérifiée a réussi; la sonde a émis son résultat puis reçu SIGTERM avant l’écriture de l’instantané métrique. Le statut enfant était −15 sous Linux, l’instantané manquait, mais `pqtls-run trigger` a renvoyé 0. Le responsable a observé le même résultat. Le groupe dans le JSON était authentique; le succès global du job était faux. Les vidanges de file utilisent la même agrégation. Reproduction avec déclenchement en ligne. Voir `jobs.py:111–125` et `runner.py:56, 79–83`.

**Action opérateur.** Pour un contrôle obligatoire, validez résultat du job/enfant, artefact frais requis et son identité avant promotion. Refusez signal ou publication manquante. **Critère de correction.** Convertir sorties/signaux inattendus en erreur opérationnelle structurée, code 2, conserver statut enfant initial et preuve TLS, et couvrir cas en ligne et en file.

### H2. La fixture peut réussir alors qu’une erreur de handshake est encore en cours d’écriture

**Observé.** Après une requête hybride vérifiée, une tentative TLS 1.2 a été rejetée. Une assertion immédiate a pu lire l’ancien instantané avant l’écriture de l’erreur par l’assistant. L’examinateur a observé 19 faux succès sur 30 itérations; le responsable en a observé 22 sur 30. Ces comptes montrent une course d’ordonnancement, pas une fréquence de production. Deux tests existants ajoutent une requête réussie, synchronisant l’assistant séquentiel. Voir `_server.py:36–46`, `plugin.py:86–110` et `tests/test_fixture.py:52, 131`.

**Action.** Pour un test provoquant un rejet, vérifiez directement le résultat du client rejeté et conservez cette preuve. **Correction.** Barrière explicite couvrant toutes les opérations démarrées et instantané cohérent; tester assertion immédiate après rejet sans requête ou attente arbitraire.

### H3. La perte d’un worker xdist peut laisser un instantané fixture frais entièrement hybride

**Observé.** Un worker a signalé une observation valide, puis le worker d’un test utilisant la fixture a disparu. Pytest a échoué, mais les métriques sauvegardées indiquaient hybride 1, classique 0, non concluant 0, combinaison acceptée comme hybride vérifié par la règle Prometheus livrée. Le contrôleur collecte les rapports teardown et accepte le code 1 s’il a reçu des comptes. Voir `plugin.py:59–72` et `monitoring/pqtls.rules.yml:9–16`.

**Action.** Traitez un rapport de perte worker comme preuve incomplète même si l’instantané TLS est frais; exigez aussi le résultat pytest original. **Correction.** Suivre explicitement observation fixture incomplète et perte worker; un crash doit produire une preuve non concluante, distincte d’un échec de test ordinaire avec observations TLS complètes.

### H4. Une destination métrique peut écraser un include de politique NGINX

**Observé.** Avec permission d’écriture, un contrôle dont la destination métrique pointait vers un include actif temporaire a renvoyé 0 et remplacé le fichier par du texte Prometheus. Le test de configuration NGINX suivant a échoué. Le vérificateur protège configuration principale et base, mais le remplacement atomique final peut viser un include. Voir `drift.py:199–205, 224–229` et `metrics.py:63`.

**Action.** Accordez seulement un accès en lecture aux configurations, base et autorités de confiance; l’écriture doit se limiter à un répertoire métrique séparé. **Correction.** Restreindre/valider les destinations avant mesure, y compris includes et entrées explicites; tester préservation des octets d’origine pour destination rejetée et fonctionnement d’un répertoire métrique valide.

### H5. Une échéance de fixture peut laisser l’assistant TLS actif

**Observé.** Une fixture réelle a dépassé une échéance gérée de 2 s. Le runner a signalé `job_deadline`, mais l’assistant acceptait encore les connexions locales. L’échéance termine directement le processus pytest; le nettoyage normal de l’assistant se fait dans pytest. La répétition peut laisser écouteurs, processus et matériel temporaire. Voir `jobs.py:84–88`, `plugin.py:136, 157–164` et `_server.py:98`.

**Action.** Exécutez chaque job fixture géré dans un périmètre de processus ou conteneur à durée bornée et nettoyez tout le périmètre à l’arrêt. **Correction.** Superviser descendants sur plateformes prises en charge, les récupérer après délai et vérifier disparition du processus, du port et des identifiants temporaires.

## Constats complémentaires

| Priorité et emplacement | Preuve et conséquence | Correction et critère de régression |
|---|---|---|
| Moyenne, potentiellement élevée pour supervision sans opérateur · `collector/src/follow.rs:22–30, 110–122` | À la rotation, un FIFO de remplacement a bloqué l’ouverture avant vérification de fichier régulier. Après retour d’un fichier normal, deux entrées sont restées non comptées et santé source à 1. | Ouverture non bloquante, vérification du type ouvert, âge du dernier polling réussi. Tester fichier sain → FIFO → fichier sain sur plusieurs scrutages; surveiller fraîcheur séparément. |
| Moyenne · `jobs.py:85–86`, `runner.py:79–80` | Un test terminé a produit un octet non UTF-8; le décodage strict du worker a échoué avant sauvegarde. Job resté actif, récupération pouvant répéter ses effets. | Capture binaire avec politique de décodage définie et erreur terminale par job si approprié; test binaire et successeur en file exécutés une fois. |
| Moyenne · `runner.py:34–37`, `jobqueue.py:70–74` | Un événement conservé rejoué après suppression de sa route renvoie une erreur de type non configuré plutôt que l’accusé de doublon. | Valider enveloppe puis rechercher ID/type conservés dans la transaction avant résolution des routes des nouveaux événements; tester changement de route et conflit de type. |
| Moyenne · `jobs.py:91–109`, `plugin.py:175–176` | Un échec transitoire de démarrage assistant a été récupéré, mais avec capture pytest par défaut le résultat géré n’avait pas le diagnostic; capture désactivée le montrait. | Conserver diagnostics structurés indépendamment de la capture pytest; comparer capture activée/désactivée. |
| Moyenne · `monitoring/pqtls.rules.yml:9–30` | Règles signalent une régression sévère 24 h 10 min après le dernier hybride; évaluations répétées rajeunissent le statut, et la limite promise de 24 h écarte l’avertissement attendu. | Conserver l’heure réelle de fin vérifiée dans la requête historique; tester de part et d’autre de 24 h avec scrapes continus. |
| Moyenne · `drift.py:74, 94–101` | Résolution n’utilisait que la première adresse. Sur listener IPv4 fonctionnel, une première réponse IPv6 rendait dérive non concluante alors que l’IPv4 épinglée concordait. | Évaluer les adresses approuvées distinctes ou sélectionner une adresse joignable et la garder pour toutes les offres; consigner chemins non testés et garder visibles erreurs certificat/politique. |
| Faible · `probe.py:26, 63` | Timeout socket fini très grand accepté puis débordement non intercepté, sans JSON et code 1, normalement réservé au TLS classique en enforcement. | Valider limites de plateforme avant connexion; valeur excessive doit renvoyer 2 comme entrée invalide. |
| Faible · `ci/gitlab-pqtls.yml:16–24` | Entrée invalide sans instantané : sonde code 2 mais modèle CI code 1, échec pipeline avec motif ambigu. | Préserver l’erreur sonde ou classifier publication absente comme erreur opérationnelle; tester artefact manquant. |

## Conformité aux guides officiels

| Affirmation/hypothèse produit | Résultat de l’examen | Conséquence |
|---|---|---|
| Groupe hybride cible normalisé | Conforme : RFC 10024 définit trois groupes TLS 1.3 ECDHE/ML-KEM et IDs collecteur concordant avec IANA. | Sonde, fixture et profil strict ciblent X25519MLKEM768; collecteur compte aussi les deux autres. Préserver la distinction dans les tableaux de bord. [RFC 10024](https://www.rfc-editor.org/rfc/rfc10024.html) · [IANA](https://www.iana.org/assignments/tls-parameters/tls-parameters.xhtml#tls-parameters-8) |
| Profil préférentiel met à niveau un client envoyant d’abord une clé classique | Conforme pour builds et offre testés : tuple séparé par barre oblique négocie hybride; liste plate séparée par deux-points choisit X25519 dans le contrôle. | Refaire combinaison groupe annoncé/clé initiale après changement bibliothèque ou écouteur. [Préférences OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) |
| Rejet d’offre TLS 1.2 prouve désactivation de version | Insuffisant comme affirmation générale. Écouteur TLS 1.2 activé mais paramètres ECDHE incompatibles a rejeté l’offre; version livrée a renvoyé dérive disque et concordance runtime. | « Concorde » ne vaut que pour les offres échantillonnées; vérifier paramètres effectifs pour la désactivation. [HTTPS NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) |
| Réglages stricts empêchent reprise de session | Sessions fraîches et sauvegardées ont déclenché de nouvelles négociations dans tests stricts locaux; messages de tickets TLS 1.3 toujours présents. Le contrôle préféré a repris. | Vérifier New/Reused des deux côtés et nuancer les formulations sur émission de tickets. [Tickets OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set_options/) |
| Journaux accès révèlent usage hybride en production | Ils mesurent les requêtes HTTP journalisées sur la liaison observée; plusieurs requêtes peuvent partager handshake et rejets n’ajoutent rien. `collector/src/metrics.rs:26–37` compte aussi comme classique un enregistrement pré-TLS 1.3 marqué avec un ID hybride, car il fait confiance à la paire protocole/groupe. | Définir dénominateur, surveiller inconnus, invalides, fraîcheur et signal indépendant; vérifier paires impossibles. [Journalisation NGINX](https://nginx.org/en/docs/http/ngx_http_log_module.html) |
| Succès du groupe prouve migration PQ ou conformité | La mesure constate un établissement de clé précis. Authentification, signatures PQ, validation de module, inventaire de données, autres terminaisons et règles organisationnelles exigent d’autres preuves. | Relier résultat au responsable, liaison, build et périmètre; utiliser le guide papier séparément. [Migration NIST](https://csrc.nist.gov/pubs/ir/8547/final) · [NIST CMVP](https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules) |

## Validation de base et limites de livraison

- **85 tests Python réussis deux fois**, sous Python 3.15.2 puis 3.12.16 avec assistant 3.15.2. Sept tests unitaires Rust réussis. Les deux configurations de journal NGINX ont compté 100 requêtes au smoke test. Tests de dérive NGINX natifs, deux suites Prometheus et alertes/récupérations Alertmanager vers receiver local compatible Slack réussis.
- Un test de concurrence base propre a admis un des huit envois concurrents et accusé sept doublons dans chacun des dix tours. Limitation publiée d’un worker par base et rejeu après crash borné sont des contraintes importantes.
- Tests de profils NGINX fournis et matrice OpenSSL indépendante réussis sur loopback. Restent à mesurer débit/latence en production, changements de découverte de service, clients et réplicas hétérogènes, transports comme QUIC. Le receiver Slack local valide format/routage dans cette configuration.
- **La publication open source requiert une décision propriétaire.** Le ZIP de 51 entrées contient sources, wheel, collecteur Linux x86-64 et docs, mais aucune licence à la racine; manifestes Python et Rust sans licence. Choisir les conditions de redistribution et ajouter texte/métadonnées avant toute présentation comme open source. [Définition Open Source](https://opensource.org/osd)
- **Promotion de livraison.** Corriger H1–H5 et relancer leurs critères avec les suites. Tester ensuite des clients réels, entrées de configuration en lecture seule, identités par réplique et retour arrière mesuré. Documenter la limite de fraîcheur du collecteur avant alerte sans supervision. Performances production et exécution CI hébergée du couple enforcement restent à valider.
