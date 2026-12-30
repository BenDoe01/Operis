# Operis 1.0.1-rc1 — HTTPS derrière un proxy inverse

**Candidat à la validation sur NAS, pas une certification de sécurité.** La version 1.0.0 stable reste disponible. Tester avec des données fictives et un accès limité au réseau local avant toute exposition Internet. Le proxy HTTPS ne constitue pas un second facteur d'authentification.

## Principes

- Une origine HTTPS exacte, sous la forme `https://operis.example.test` (port 443, sans chemin ni barre finale).
- Le proxy DSM termine TLS et transmet sur le réseau bridge Docker dédié. Aucun port Docker publié, ni mode réseau hôte. Le conteneur utilise une adresse privée statique et la passerelle du bridge est le seul pair autorisé pour le nom d’hôte HTTPS.
- Un jeton aléatoire de 32 octets encodé en 64 caractères hexadécimaux est partagé hors Git entre la configuration du proxy et Operis. Le proxy écrase les en-têtes `Host`, `X-Forwarded-Proto` et `X-Operis-Proxy-Token` avec ses propres valeurs. Ne jamais transmettre le jeton au navigateur ni le journaliser. La configuration du NAS et `docker inspect` sont à considérer comme réservés à l'administrateur.
- Cookies de session `Secure`, `HttpOnly`, `SameSite=Lax` pour HTTPS. L'origine HTTPS exacte est exigée pour les requêtes JSON de modification. Le proxy ne reçoit aucune confiance implicite dans `X-Forwarded-For` ni dans une origine déclarée par le client.
- Le tunnel SSH local reste accessible par l'adresse du conteneur. Le mode par défaut reste limité à localhost. Le service `/health` ne divulgue que l'état et la version.
- La limite de tentatives d'authentification est partagée pour les clients du proxy ; un abus peut donc suspendre temporairement toutes les connexions via celui-ci. Pas de MFA natif ni d'audit externe dans cette version : renforcer la protection au proxy et utiliser des mots de passe longs, uniques et un compte administratif séparé. Ne jamais publier les ports 8095, 5000, 5001 ou SSH sur Internet au seul motif de rendre Operis accessible.

## Variables de déploiement

Définir les valeurs réelles dans un fichier `.env` privé (droits `0600`) ou dans la session SSH. Ne jamais les ajouter à Git. Choisir un sous-réseau RFC1918 sans conflit avec les réseaux existants du NAS, du LAN et des VPN ; vérifier les routes et `docker network inspect`. Les valeurs ci-dessous ne sont que des exemples.

```dotenv
OPERIS_HTTPS_ORIGIN=https://operis.example.test
OPERIS_PROXY_SUBNET=172.30.45.0/29
OPERIS_PROXY_GATEWAY=172.30.45.1
OPERIS_PROXY_ADDRESS=172.30.45.2
OPERIS_PROXY_TOKEN=<64 caractères hexadécimaux aléatoires>
```

Créer un jeton distinct par instance avec `secrets.token_hex(32)` via Python dans l'image Docker, ou `openssl rand -hex 32`. Ne pas envoyer sa valeur au support. Au besoin faire une rotation simultanée dans la règle DSM et dans les paramètres du conteneur.

## Mise à jour sans perte de données

Depuis l'instance stable, suivre la section sauvegarde du guide `INSTALLATION.md` : copie SQLite vérifiée et clé d'origine, protégées et conservées séparément. Ne jamais utiliser `docker compose down -v`. Le candidat ne change pas le schéma SQLite. Télécharger ses **sources** dans un nouveau dossier de staging (ne pas utiliser l'archive 1.0.0 ou le guide SSH 1.0.0 pour le candidat). Construire l'image avec `docker compose -p operis -f compose.yaml build`, sans toucher à l'instance active. Préparer les variables et valider `docker compose -p operis -f compose.yaml -f compose.proxy.yaml config -q`. Éviter d'afficher la configuration complète, car elle contient le jeton. Lancer ensuite `docker compose -p operis -f compose.yaml -f compose.proxy.yaml up -d --no-build` depuis le nouveau dossier, avec le même nom de projet et les mêmes deux volumes. Arrêter les écritures pendant la bascule. Vérifier `ps`, `check-db`, `doctor.py` et `/health`. En cas de retour arrière, arrêter le candidat et redémarrer l'image stable depuis son dossier d'origine, avec les mêmes volumes (candidat sans modification de schéma). Ne conserver qu'un seul processus Operis actif pour une même base.

## Reverse proxy DSM 7

Panneau de configuration → Portail de connexion → Avancé → Proxy inversé → Créer.

- Source HTTPS, nom d'hôte exact du sous-domaine configuré, port 443 ; certificat valide pour ce nom. Créer d'abord un profil de contrôle d'accès limité au réseau local pour la recette.
- Destination HTTP, adresse `OPERIS_PROXY_ADDRESS`, port 8095. Aucun accès direct au port depuis le LAN ou Internet.
- En-têtes personnalisés : `Host` = nom d'hôte public exact (sans schéma), `X-Forwarded-Proto` = `https`, `X-Operis-Proxy-Token` = jeton aléatoire de l'instance. Examiner le résultat réel : les en-têtes doivent être uniques et remplacés, ils ne doivent pas être relayés depuis le client. Si la version de DSM ne permet pas de les écraser, ne pas ouvrir l'accès extérieur.
- Vérifier le DNS (résolution interne vers l'adresse du NAS, et externe vers l'accès Internet ; selon l'infrastructure le NAT loopback ou DNS local doit être configuré). Vérifier l'affectation du certificat dans DSM, y compris le sous-domaine.
- Tester en HTTPS depuis le LAN avec une session fictive ; vérifier cookie `Secure` et absence de divulgation du jeton. Tester qu'un accès direct au port échoue depuis un autre appareil. Tester les origines non autorisées et un en-tête falsifié. Avant de retirer la restriction LAN, vérifier les mises à jour DSM, le pare-feu, la limitation des abus et l'absence de redirections indésirables ; n'ouvrir que 443 vers le proxy. Si ces conditions ne peuvent pas être vérifiées, conserver l'accès local/SSH. Tester ensuite depuis un autre réseau. Pour professionnaliser l'accès Internet, prévoir un second facteur au proxy et un audit indépendant.

Pour OAuth Google, inscrire exactement `OPERIS_HTTPS_ORIGIN` suivi de `/oauth/google/callback` dans le client OAuth Web. Aucun secret Google n'est transmis à GitHub. Les connexions réelles restent à tester.

Références : [Synology DSM — Proxy inversé](https://kb.synology.com/fr-fr/DSM/help/DSM/AdminCenter/system_login_portal_advanced), [Docker — bridge networks](https://docs.docker.com/engine/network/drivers/bridge/), [Google OAuth — Web server](https://developers.google.com/identity/protocols/oauth2/web-server).

# English

**NAS validation candidate, not an Internet security certification.** Test using fictional data and a LAN-only access profile first. Define `OPERIS_HTTPS_ORIGIN` (exact HTTPS hostname on 443), `OPERIS_PROXY_SUBNET`, `OPERIS_PROXY_GATEWAY`, `OPERIS_PROXY_ADDRESS`, and `OPERIS_PROXY_TOKEN` (random 64 lowercase hex characters) outside Git. The optional `compose.proxy.yaml` creates a dedicated bridge with a static container address; no host ports are published. DSM terminates TLS and must replace `Host`, `X-Forwarded-Proto: https`, and `X-Operis-Proxy-Token` with trusted values. The actual TCP peer must be the configured bridge gateway. Never forward the proxy token to the browser. HTTPS cookies are Secure, HttpOnly and SameSite=Lax; JSON writes require the exact Origin. Local SSH remains supported. The authentication failure budget is shared across proxy users; there is no native MFA. Keep the stable code and verified database/key backups before switching. Build the candidate in a staging directory and reuse project `operis` and its data/key volumes without `down -v`. Test locally, verify endpoint isolation, headers, TLS, DNS and access controls before allowing remote access. No direct backend, DSM administration or SSH port should be published for this purpose. Register the exact HTTPS Google callback if enabling OAuth. See the French section for deployment details and references.
