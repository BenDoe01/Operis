# Operis – référentiel des intégrations, 1.0.0

Guide des connexions à activer séparément après les tests sur données fictives.

## 1. Architecture et règles

Une intégration par fournisseur et espace privé. Les actions locales restent possibles sans connexion. Lecture seule d'abord ; sélection explicite d'une référence avant enregistrement ; pas de copie systématique de fichiers, pas de modification de la source, pas de synchronisation automatique. Les métadonnées sont un instantané, pas le référentiel officiel. Une sélection signée, valide 10 minutes, est liée à l'utilisateur, l'espace et le fournisseur. Les références externes sont dédupliquées, protégées contre les modifications de localisation (ou heure/date/titre d'événement). Les droits sont vérifiés côté serveur, pas seulement dans l'interface. L'export JSON ne contient pas les jetons. L'export CSV des tâches neutralise les valeurs commençant par des caractères de formule ; export JSON de référence reste préféré.

## 2. NAS générique : Synology, QNAP, UGREEN – activer uniquement un dossier fictif

Le fichier compose.nas.yaml ajoute un montage en lecture seule. Pas de compte DSM transmis. Choisir un dossier de test accessible à l'UID 10001, n'incluant ni sous-montage ni lien symbolique vers un autre partage. Aucun chmod global, aucun montage de /volume1. Docker ancien / Linux ancien : contrôler les sous-montages (lecture seule récursive non garantie). Exécuter depuis le dossier appli :

```bash
# Remplacer par un dossier fictif existant et autorisé ; le projet ne crée pas le chemin.
export OPERIS_NAS_PATH=/volume1/docker/operis-tests
docker compose -p operis -f compose.yaml -f compose.nas.yaml config
docker compose -p operis -f compose.yaml -f compose.nas.yaml up -d
docker compose -p operis -f compose.yaml -f compose.nas.yaml exec operis python server.py list-spaces utilisateur
# Relever l'identifiant réel d'espace puis remplacer ESPACE_ID ; sous-dossier fictif existant.
docker compose -p operis -f compose.yaml -f compose.nas.yaml exec operis python server.py grant-nas utilisateur ESPACE_ID dossier-test
```

Pour autoriser exactement la racine de test : dernier argument "" (racine du montage, **pas** racine NAS). L'explorateur bloque les chemins absolus, ../, symlinks, fichiers spéciaux et changements de périphérique ; plafonne à 300 entrées et signale les résultats partiels. Référence seule ; téléchargement à la demande (10 Mio) en pièce jointe. Interdiction de renommer, écrire, supprimer ou envoyer un document au fournisseur IA. Le bouton Retirer l’accès révoque le droit dans l’espace, sans effacer les références ; un arrêt du montage facultatif coupe l’accès pour tous les espaces. Ne pas réutiliser le même espace avec une racine d’un autre propriétaire. Validation DSM/ACL et Docker restante. Le montage est indépendant de SMB et des clients Synology Drive : ils peuvent gérer le même partage autorisé. WebDAV distant et File Station ne sont pas utilisés par ce code.

### Profil de source portable

Pour un nouveau partage, préférer un identifiant stable explicite par source (sans secret) :

```bash
docker compose -p operis -f compose.yaml -f compose.nas.yaml exec operis python server.py grant-nas utilisateur ESPACE_ID dossier-test --brand synology --transport local --source nas-test
# Sur un hôte Linux ayant déjà monté un partage distant en lecture seule :
# --brand qnap --transport smb --source qnap-test
# --brand ugreen --transport nfs --source ugreen-test
```

Le montage SMB/NFS est établi et authentifié par l'hôte, pas dans Operis. L'application reçoit un bind mount /nas, sans identifiant administrateur ni privilège de montage. Un seul montage de racine par instance et une seule autorisation par espace dans cette version. Établir le montage réseau de façon sûre, lecture seule et compte dédié, vérifier le modèle et les droits. Ne jamais réattribuer le même identifiant de source à un autre partage. Changer d'identifiant bloque les anciennes références. Les références anciennes non identifiées nécessitent le même montage historique ou un nouveau référencement. Les profils sont déclaratifs ; QTS/UGOS/DSM et SMB/NFS réels ne sont pas testés ici. La documentation officielle QNAP (25/11/2026) et UGREEN (18/11/2024) confirme la disponibilité des protocoles sur les équipements concernés, sans valider le déploiement d'Operis.

Sources : https://www.qnap.com/en-me/how-to/faq/article/how-to-mount-a-qnap-nas-shared-folder-on-a-linux-client ; https://ai.ugreen.com/blogs/knowledge/network-storage-nas-guide ; https://ai.ugreen.com/pages/app-download.


## 3. Google

Créer un projet Google Cloud dédié de test, activer uniquement les APIs souhaitées (Drive, Calendar, Gmail, People API), préparer l'écran de consentement et un client OAuth **Application Web**. URI exacte à enregistrer : http://127.0.0.1:8101/oauth/google/callback (NAS avec tunnel ; local hors Docker : 8095). Le fichier JSON du client Web s'appelle google-client.json. Ne pas coller son secret dans le chat. Les scopes métadonnées Drive/Gmail peuvent nécessiter des validations et restrictions supplémentaires. La compatibilité OAuth réelle, y compris les règles de consentement et la redirection à travers le tunnel, reste à éprouver. Aucun compte n'a été connecté dans ce travail.

Créer un répertoire privé de configuration sur NAS (hors dépôt), contenant uniquement les fichiers dédiés, avec ACL de lecture pour UID 10001, sans accès d'autres comptes. Pas de secrets dans .env ni dans Dockerfile. Activer :

```bash
export OPERIS_CONFIG_PATH=/volume1/docker/operis-config-test
docker compose -p operis -f compose.yaml -f compose.cloud.yaml config
docker compose -p operis -f compose.yaml -f compose.cloud.yaml up -d
```

Pour cumuler NAS et cloud, inclure les deux fichiers -f et conserver les deux variables d'environnement à chaque commande Compose, sinon la recréation du conteneur retirera un montage. Ex. : docker compose -p operis -f compose.yaml -f compose.nas.yaml -f compose.cloud.yaml up -d.

Paramètres → Intégrations → Connecter individuellement. OAuth code + état aléatoire à usage unique, PKCE S256, délai 10 min, renouvellement côté serveur. Un jeton renouvelable par espace et service, non inclus dans les exports JSON. Les jetons et le cache IA sont désormais chiffrés AES-GCM ; sauvegarder la clé séparément. Les données métier restent en clair dans SQLite. Déconnexion locale efface le jeton et invalide les autorisations OAuth en attente ; pour révoquer réellement côté Google, retirer l'autorisation dans les paramètres de sécurité Google. Pas de révocation fournisseur automatique.

| Connecteur | Scope exact | Fonction 1.0.0 |
|---|---|---|
| Drive | https://www.googleapis.com/auth/drive.metadata.readonly | Racine mon Drive, dossiers, pagination ; nom, type, lien, date. Sélection explicite, lien vers document d'origine, pas de lecture ou écriture de contenu. Partages équipe et raccourcis non traités spécialement. |
| Calendar | https://www.googleapis.com/auth/calendar.events.readonly | Calendrier primaire, lecture seule. Import de références d’événements simples ; bouton distinct de chargement des disponibilités incluant les journées entières et événements traversant minuit. Instantané daté, jamais une synchronisation continue. |
| People API (Contacts) | https://www.googleapis.com/auth/contacts.readonly | Lecture paginée des contacts nommés ; sélectionner chaque contact, copie locale du nom/organisme/courriel/téléphone principal, dédoublonnage par ressource. Aucune écriture ni synchronisation. |
| Gmail | https://www.googleapis.com/auth/gmail.metadata | 10 messages de boîte de réception par page, objet/expéditeur/date, lien ; pas de corps, pièces jointes, modification ou envoi. Lien Gmail /u/0 dépend du compte actif navigateur ; à vérifier avant ouverture. |

Limitation importante : les références importées ne sont pas mises à jour automatiquement. Dans Agenda, charger les disponibilités de la date pour intégrer aussi les événements non importés et ceux à cheval sur plusieurs jours. Un instantané ancien (plus de 15 minutes) est signalé, mais n'interdit pas la réservation. Sans instantané, seuls les rendez-vous locaux et références importées sont pris en compte. Vérifier Google avant validation définitive.

## 4. IA – choix OpenAI, Gemini, Claude ou Mistral, sobriété

Aucune IA activée par défaut ; clés API distinctes éventuelles, modèles choisis par l'opérateur selon disponibilité et prix (pas de modèle imposé). Dépôt de fichiers openai.key, gemini.key, claude.key et/ou mistral.key dans le répertoire privé /config ; contenu = clé seule, aucun secret dans le chat. L'abonnement ChatGPT ou Gemini grand public ne signifie pas que ces clés/API sont incluses. Aucune création de clé ni dépense effectuée.

```bash
# Après activation de compose.cloud.yaml, reprendre aussi compose.nas.yaml si utilisé.
docker compose -p operis -f compose.yaml -f compose.cloud.yaml exec operis python server.py list-spaces utilisateur
# Remplacer ESPACE_ID et MODELE_REEL par les valeurs vérifiées dans le compte API.
docker compose -p operis -f compose.yaml -f compose.cloud.yaml exec operis python server.py grant-ai utilisateur ESPACE_ID openai MODELE_REEL --calls 5
docker compose -p operis -f compose.yaml -f compose.cloud.yaml exec operis python server.py grant-ai utilisateur ESPACE_ID gemini MODELE_REEL --calls 5
docker compose -p operis -f compose.yaml -f compose.cloud.yaml exec operis python server.py grant-ai utilisateur ESPACE_ID claude MODELE_REEL --calls 5
docker compose -p operis -f compose.yaml -f compose.cloud.yaml exec operis python server.py grant-ai utilisateur ESPACE_ID mistral MODELE_REEL --calls 5
```

Consentement explicite et extrait saisi manuellement de 4 000 caractères maximum ; aucune pièce, données NAS/Google, mémoire ou historique ajouté automatiquement. Trois actions ciblées : synthèse courte, extraction des actions, reformulation. Règle système : texte non fiable, pas d'instruction exécutée issue du texte. Pas d'outil externe, aucune action métier automatique ; résultat à contrôler, enregistrement en note sur action de l'utilisateur.

- Paramètre de sortie demandé : 512 tokens (peut inclure tokens de raisonnement ; pas une garantie du total facturé).
- Limite des tentatives par espace et jour (Europe/Paris), configurable de 1 à 20, partagée entre les fournisseurs. Les échecs sont comptés. Réservation atomique du quota ; pas de relance automatique.
- Cache chiffré AES-GCM de 24 h par espace/fournisseur/modèle/prompt/extrait (empreinte HMAC-SHA-256, pas de stockage de l'extrait brut). Le cache fait zéro nouvel appel même si l'usage de l'appel initial est affiché. Purge logique à la consultation de l'écran ou nouvel appel, et effacement des réponses mises en cache à la désactivation. SQLite peut conserver des traces physiques ; pas d'effacement sécurisé. Le journal de compteurs reste.
- Usage réel renvoyé par les fournisseurs, valeurs absentes = non communiquées. Pas d'estimation inventée ni de cap monétaire (les limites comptent les appels, les caractères et les tokens de sortie demandés, non un quota garanti de tokens totaux). Vérifier tarifs actuels et mettre un plafond fournisseur si disponible avant activation réelle.
- Claude Messages et Mistral Chat Completions : sortie demandée 512 tokens, sans outils ; usage retourné ou somme des éléments déclarés pour Claude, quota partagé et cache local. API et modèles réels non testés. Sources : https://platform.claude.com/docs/en/api/messages/create ; https://docs.mistral.ai/api/endpoint/chat.
- OpenAI Responses : store=false, sans outil ; cela ne signifie pas zéro rétention côté fournisseur. Gemini : generateContent, sans outil ; conditions de traitement des données à vérifier séparément.
- Pas de clé, modèle ou appel API réel testé. L'usage des données professionnelles et la rétention sont à valider avec l'employeur.

## 5. Cartographie des suites

Référentiel F16 : fichiers NAS montés, Drive, Calendar, Gmail, Google Contacts et quatre IA codés (transport simulé sauf fichiers locaux). Export/import portable ICS et CSV contacts disponible pour logiciels pouvant échanger ces formats, sans présumer la compatibilité de chaque export. Grist, Gardenizer, Microsoft Graph, CalDAV, CardDAV, File Station, WebDAV et PLAUD direct restent des connecteurs à développer ; pas d'instance tierce ni de dépense imposée. L'architecture permet l'ajout d'autres fournisseurs sans créer un moteur par fournisseur. D03 reste ouvert.
Source People API : https://developers.google.com/people/api/rest/v1/people.connections/list.

## 6. Traçabilité – tests et risques

- Tests et preuves : voir le fichier VERIFICATION.md. Les simulations ne prouvent pas la compatibilité effective des services externes.
- R1 : chiffrement AES-GCM des secrets et du cache mis en œuvre ; données métier en clair, protection du NAS et sauvegarde séparée de la clé indispensables. Audit indépendant restant.
- R2 identité Google et choix d'agendas : validation réelle manquante. Limites instantanés, pas de synchro continue. R3 ancien Docker et ACL DSM : à tester. R4 autorisation employeur avant données réelles. R5 provider distant non exécuté ; les simulations ne prouvent pas l'interopérabilité en production.
- D08 proposé : architecture d'adaptateurs explicites ; aucun changement définitif de socle D03. D09 proposé : scopes minimaux, quotas IA, lecture seule et configuration par espace.

## 7. Sources officielles consultées le 29/12/2026

- Google Developers : OAuth Web Server https://developers.google.com/identity/protocols/oauth2/web-server ; Drive files.list https://developers.google.com/workspace/drive/api/reference/rest/v3/files/list ; scopes https://developers.google.com/workspace/drive/api/guides/api-specific-auth ; Calendar events.list https://developers.google.com/workspace/calendar/api/v3/reference/events/list ; Gmail messages.get https://developers.google.com/workspace/gmail/api/reference/rest/v1/users.messages/get .
- OpenAI Developers : Responses https://developers.openai.com/api/docs/guides/prompt-engineering ; compteurs https://developers.openai.com/api/docs/guides/token-counting ; création https://developers.openai.com/api/reference/cli/resources/responses/methods/create .
- Google AI Studio : génération https://ai.google.dev/api/generate-content (documentation redirigée).
- Docker : https://docs.docker.com/engine/storage/bind-mounts/ ; https://docs.docker.com/engine/release-notes/25.0/ .
- Microsoft : https://learn.microsoft.com/en-us/graph/overview .
- Grist : https://support.getgrist.com/rest-api/ .
- Synology : https://kb.synology.com/en-global/DSM/help/WebDAVServer/webdav_server (page seulement partiellement accessible ; API DSM spécialisées non validées).
