# Activer l’échange de clés hybride sur un endpoint HTTPS NGINX

Le propriétaire du service peut modifier les négociations des nouvelles connexions en configurant l’instance NGINX qui termine TLS. L’application peut être écrite dans n’importe quel langage. Si le TLS public se termine sur un CDN ou un répartiteur géré, configurez ce service pour modifier la connexion côté client. Un profil NGINX d’origine ne s’applique qu’aux connexions qui atteignent cette origine.

Ces deux profils facultatifs utilisent l’implémentation TLS d’OpenSSL. Le collecteur peut fonctionner avec l’un ou l’autre, ou seul.

| Politique d’endpoint | Client TLS 1.3 compatible hybride | Client classique uniquement |
| --- | --- | --- |
| [Préférer hybride](policies/prefer-hybrid.conf) | Donne la priorité à X25519MLKEM768 dans les négociations complètes lorsque le client l’annonce. Une nouvelle tentative peut ajouter un aller-retour si le client n’a d’abord envoyé qu’une clé classique. | Peut se connecter avec un groupe classique autorisé (X25519, P-256 ou P-384), selon la politique de protocole, de certificat et de chiffrement de l’endpoint. |
| [Exiger hybride](policies/require-hybrid.conf) | Exige TLS 1.3 et X25519MLKEM768. Le profil désactive les tickets sans état, le cache de sessions et les données anticipées. Le serveur testé a continué à envoyer des messages de ticket. Les tentatives de reprise ont donné lieu à de nouvelles négociations complètes. HTTP keep-alive permet plusieurs requêtes sur une même connexion. | La négociation TLS échoue avant HTTP. Cela concerne aussi les clients TLS 1.2 et ceux qui ne prennent en charge que d’autres groupes hybrides. |

**Pour une API publique**, commencez par la politique préférentielle en préproduction. Incluez SDK, contrôles d’état et passerelles dans les tests de compatibilité. Ce profil définit une liste précise de groupes de repli : vérifiez les clients dépendant d’autres groupes. **Pour une API interne avec parc client maîtrisé**, utilisez la politique obligatoire après vérification des clients. Les connexions déjà établies peuvent se poursuivre après un rechargement gracieux.

## Appliquer un profil

1. Utilisez un build NGINX HTTP SSL lié à OpenSSL 3.5+ prenant en charge X25519MLKEM768. Vérifiez `nginx -V`. La commande openssl installée séparément peut utiliser une autre bibliothèque TLS. Le test fourni exerce le véritable binaire NGINX.
2. Copiez le fichier choisi de `nginx/policies/` vers un répertoire géré par votre déploiement, par exemple `/etc/nginx/pqtls/policies/`. Dans le bloc HTTPS `server`, ajoutez un include. Exemple :

   ```nginx
   include /etc/nginx/pqtls/policies/prefer-hybrid.conf;
   ```

   Pour appliquer strictement la politique, choisissez `require-hybrid.conf`. Fusionnez les directives TLS qui se chevauchent au même niveau de configuration afin que chacune n’apparaisse qu’une fois. Examinez les paramètres hérités `ssl_conf_command` pour repérer les politiques de groupes en conflit. Utilisez un écouteur TLS dédié pour le profil obligatoire, ou configurez et testez chaque hôte virtuel qui le partage, y compris le serveur par défaut. Vérifiez que l’application n’est pas aussi joignable par un chemin d’entrée en clair ou alternatif involontaire.
3. Validez avec `nginx -t`, rechargez selon la procédure normale, puis testez de nouvelles connexions. Pour revenir en arrière, restaurez les directives précédentes et répétez validation et rechargement. Les profils fournis sont inactifs par défaut.

## Vérifier la politique déployée

Lancez `pqtls-check https://your-host --require-hybrid` avec l’autorité de confiance appropriée pour confirmer une négociation hybride réussie depuis ce chemin client. Ce contrôle positif peut réussir avec les deux profils. Pour vérifier l’application stricte, testez aussi un client classique uniquement. Utilisez le même nom d’hôte, la vérification du certificat et le chemin réseau que pour le contrôle positif. Confirmez le rejet de la négociation TLS sur l’endpoint strict. Une erreur DNS, un refus TCP ou une erreur de certificat constitue un autre résultat.

Le collecteur signale les groupes des requêtes consignées terminées. Les négociations rejetées avant HTTP ne produisent aucun enregistrement de journal d’accès dans la configuration testée. Pour compter les clients rejetés, utilisez la télémétrie de négociation au niveau du terminateur. Aucun profil ne fournit de signatures post-quantiques de certificat ni de protections applicatives. Conservez la chaîne de certificats, l’authentification et l’autorisation habituelles de l’endpoint.

## Détecter les changements ultérieurs de politique

Utilisez le [contrôle de dérive disque et exécution](DRIFT.md) pour comparer une base examinée au comportement effectif d’un endpoint actif.

## Reproduire les tests locaux

Depuis la racine du toolkit, utilisez Python 3.15+ conscient des groupes, une CLI OpenSSL 3.5+ et NGINX compatible :

```sh
python3.15 nginx/test_policies.py --nginx /usr/sbin/nginx
```

Le test valide chaque configuration fournie, lance un NGINX isolé sur loopback avec des certificats de test RSA et ECDSA P-256, vérifie nom d’hôte et confiance, contrôle le groupe négocié côté client et confirme les requêtes arrivées au gestionnaire HTTP. Il couvre un client hybride uniquement, un client qui annonce hybride mais envoie d’abord une clé classique, un client TLS 1.3 classique uniquement et un client TLS 1.2. Ces contrôles couvrent les négociations complètes. Les performances de production, autres terminateurs TLS et QUIC nécessitent des mesures distinctes.

[Préférences de groupes OpenSSL](https://docs.openssl.org/3.5/man3/SSL_CTX_set1_curves/) · [Configuration HTTPS NGINX](https://nginx.org/en/docs/http/ngx_http_ssl_module.html) · [Sélection des serveurs virtuels NGINX](https://nginx.org/en/docs/http/server_names.html#virtual_server_selection)
