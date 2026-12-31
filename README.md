# Operis

**Français** · [English](#english) · [Installation NAS](INSTALLATION.md) · [Vérifications](VERIFICATION.md)

Operis regroupe les projets, les tâches, les rendez-vous et les documents dans des espaces individuels. L’écran **Aujourd’hui** indique les échéances, les relances et le temps disponible. En ouvrant un projet, on retrouve la dernière revue, les décisions prises, les pièces manquantes et les prochaines actions.

## Candidat 1.5.0-rc1 — Récurrences et relances

Les nouvelles séries disposent d’une identité stable et d’une date théorique d’occurrence indépendante de l’échéance. Une collision entre séries distinctes bloque la génération plutôt que de fusionner des tâches par titre. Les chaînes anciennes cohérentes sont adoptées lors d’une modification ; les chaînes anormales restent intactes, apparaissent dans Tâches et peuvent être arrêtées sans suppression. Les relances déclarées sont inscrites au journal sans créer de tâche ou envoyer de message. Le journal indique les transitions d’état. Le schéma SQLite reste en version 2 : les métadonnées sont enregistrées dans les extensions transactionnelles des objets. La reprise d’une série arrêtée nécessite une nouvelle tâche ; la réparation automatique des dates historiques n’est pas effectuée.

## Candidat 1.4.0-rc1 — Plan de charge et référentiel

- Plan de charge jour, semaine, mois et année calculé à partir des objets existants ; les créneaux réservés ne prouvent pas le temps réalisé.
- Import JSON avec prévisualisation et confirmation : références DOS/ACT, rattachement, contrôle de conflits, aucun écrasement des fiches existantes. Voir [REFERENTIEL.md](REFERENTIEL.md).
- Durée estimée facultative (les anciennes estimations sont conservées). Recherche par référence, source et condition de reprise.
- Les créneaux liés suivent le dossier de leur tâche et leur titre suit celui de la tâche lorsque le titre n’a pas été personnalisé.
- Exports Word et Excel enrichis. Aucun changement de schéma SQLite (v2).

## Candidat métier 1.3.0-rc1

- Références de dossiers et actions stables et uniques par espace (DOS et ACT).
- Distinction entre échéance de travail et échéance institutionnelle, source, condition de reprise et consigne de relance.
- États suspendu, information, annulé et sans objet ; une action non planifiable n’est pas proposée dans le planificateur.
- Temps réalisé facultatif, indépendant du temps estimé et des créneaux réservés.
- Trois actions au maximum dans les listes de travail du tableau de bord. Pas d’envoi automatique de relances.
- Migration SQLite v1 vers v2 sans réécriture des objets historiques ; recette sur copie avant déploiement.

## Candidat relationnel 1.2.0-rc1

Migration SQLite vers des tables métier, références typées et journal relationnel.
Sauvegarde et recette isolée indispensables avant mise à niveau. Voir [DATABASE.md](DATABASE.md).
Ce candidat conserve les fonctionnalités Google et les correctifs 1.1.0-rc2.

## Candidat Google et agenda 1.1.0-rc2

Configuration OAuth dans l’administration, journées entières, agenda Google secondaire avec échange bidirectionnel manuel et récurrences de tâches enrichies. [Limites et configuration](GOOGLE-CALENDAR.md).

## Candidat HTTPS 1.0.1-rc1

La branche candidate propose un reverse proxy HTTPS facultatif. Suivre [le guide HTTPS et mise à jour](HTTPS-PROXY.md). Le déploiement réel sur NAS et la sécurité d’une exposition Internet restent à vérifier. Les fichiers d’installation 1.0.0 ci-dessous correspondent à la version stable précédente, pas au candidat.

## Installer la version 1.0.0

- **Depuis un terminal SSH** — ouvrir [Operis-1.0.0-SSH.txt](Operis-1.0.0-SSH.txt) en mode brut et copier les blocs dans MobaXterm. Ce guide autonome inclut le programme. Aucun jeton GitHub n’est demandé sur le NAS.
- **Pour consulter ou modifier le code** — [Operis-1.0.0.zip](Operis-1.0.0.zip) contient les sources, Dockerfile, Compose, licences, tests et guides. Vérifier [SHA256SUMS](SHA256SUMS) avant extraction.
- **Pour essayer l’interface** — ouvrir `demo.html` extrait de l’archive dans un navigateur. Les exemples sont fictifs. L’authentification, les fichiers chiffrés et les intégrations nécessitent le serveur.
- **Pour migrer** — [sauvegarder puis restaurer dans des volumes vides](INSTALLATION.md#reprise-sans-écrasement). Ne pas créer les comptes avant une restauration.

L’interface démarre en français. **Paramètres → Langue de l’application** permet de choisir Français ou English. Le compte conserve ce choix dans tous ses espaces. La langue de la page de connexion peut être réglée séparément sur l’appareil. Les données saisies, les titres et les documents restent dans leur langue d’origine.

## Travailler avec Operis

| Besoin | Fonctionnement |
|---|---|
| Commencer la journée | Consulter la charge, noter une idée dans Réception, afficher une seule action en mode guidé ou réduire les distractions en mode concentration. |
| Piloter une activité | Regrouper les projets par activité, suivre l’avancement, les priorités, les échéances, les favoris et les revues. Créer une procédure de réunion, d’instruction ou de travaux. |
| Organiser les tâches | Décomposer une action en étapes, suivre les sous-tâches et les contacts, prévoir des relances et répéter une tâche à sa clôture. |
| Planifier | Afficher un jour, une semaine ou un mois. Chercher des créneaux avec marges et durée estimée. Confirmer le créneau choisi. |
| Retrouver les pièces | Utiliser la liste ou les cartes, filtrer par projet et par état, chercher dans le titre, les mots-clés ou le texte extrait. Distinguer une référence, une pièce attendue et un fichier déposé. |
| Classer les fichiers | Déposer jusqu’à 30 fichiers à la fois ou surveiller un dossier dédié. Appliquer les règles locales, rattacher les correspondances uniques aux projets et laisser les ambiguïtés à vérifier. |
| Conserver les versions | Télécharger, réindexer et restaurer une version antérieure en créant une nouvelle version. Le contrôle facultatif des doublons compare le nom et le contenu du fichier courant dans le même projet. |
| Lire hors application | Créer des copies en clair sous **Activité / Projet / Catégorie / Fichier**, avec inventaire CSV. Les références externes donnent des fiches de lien. Les modifications de ces copies ne reviennent pas dans Operis. |
| Privilégier l’écrit | Saisir des notes, décisions et comptes rendus, importer une transcription TXT ou Markdown et consulter le journal du projet. Les informations importantes sont affichées à l’écrit. |
| Adapter l’affichage | Choisir le texte agrandi, le contraste renforcé ou la palette bleue. Les modes guidé et concentration laissent les autres vues accessibles. |
| Échanger | Exporter des tâches en CSV ou Excel, des fiches projet en Word, des contacts en CSV et l’agenda en ICS. Importer les formats CSV prévus ou un ICS simple. L’export JSON sert à reprendre les fiches dans un nouvel espace. |

### Documents et intégrations

Le classement et l’indexation fonctionnent localement sans IA. L’extraction est limitée à 24 000 caractères. Elle prend en charge les textes, certains documents Office, les PDF textuels et la reconnaissance de caractères sur images ou PDF numérisés. Vérifier les résultats de l’OCR. Les limites sont de 8 Mio par fichier, 30 versions par document, 1 000 versions et 250 Mio de fichiers originaux cumulés par espace. L’export automatique s’arrête à huit instantanés conservés.

Le NAS expose à Operis des dossiers dédiés montés sur l’hôte. Les profils Synology, QNAP et UGREEN utilisent ces montages. Les autorisations se définissent par espace. Les connexions facultatives à Google Drive, Calendar, Gmail et Contacts permettent une consultation sélective en lecture seule. La disponibilité du calendrier est un instantané à actualiser. La configuration détaillée se trouve dans `reference/INTEGRATIONS.md` dans le paquet.

OpenAI, Gemini, Claude et Mistral sont facultatifs. L’administrateur choisit le fournisseur, le modèle et le plafond quotidien partagé. Une demande porte sur un extrait confirmé de 4 000 caractères au plus. Operis demande au maximum 512 jetons de sortie et réutilise pendant 24 heures les réponses identiques dans le même espace et la même langue. Les fournisseurs, leurs tarifs, leurs autorisations et leurs politiques de traitement doivent être validés séparément.

### Hébergement et confidentialité

Serveur Python 3.12, SQLite, interface HTML/CSS/JavaScript, conteneur non privilégié et accès local par tunnel SSH. Un compte administrateur gère les utilisateurs et les autorisations. Un compte ordinaire suffit au quotidien. Les binaires de la GED, le texte extrait et les secrets des connecteurs sont chiffrés. Les métadonnées et les copies de consultation sont lisibles sur le stockage. Protéger les droits d’accès et conserver la clé séparément de la sauvegarde. Voir [SECURITY.md](SECURITY.md).

Le paquet vise une instance privée. Les tests applicatifs locaux et la validation Compose sont documentés. La construction de l’image, les droits sur les partages et les services externes restent à confirmer sur l’environnement cible avant l’emploi de données réelles.

## English

Operis brings projects, tasks, appointments and documents together in individual workspaces. **Today** shows deadlines, follow-ups and available time. Opening a project brings back the last review, recorded decisions, missing files and next actions.

### Recurrence and follow-up candidate 1.5.0-rc1

New series have a stable identity and a theoretical occurrence date independent of the editable deadline. A collision between separate series blocks generation instead of merging by title. Consistent legacy chains are adopted at edit time; inconsistent chains are retained, flagged in Tasks and can be stopped without deletion. Reported follow-ups are journaled without creating tasks or sending messages. Status transitions are recorded. SQLite schema remains version 2: recurrence metadata use transactional object extensions. Restarting a stopped series requires a new task; historical dates are not automatically repaired.

### Workload and reference register candidate 1.4.0-rc1

Daily, weekly, monthly and yearly workload computed from existing tasks and calendar slots; imported DOS/ACT references are previewed and confirmed without overwriting existing records. Optional estimates, linked calendar metadata updates, enhanced Word and Excel exports. SQLite schema remains v2. See [REFERENTIEL.md](REFERENTIEL.md).

### Workflow candidate 1.3.0-rc1

Stable case/action references, explicit follow-up instructions, separate institutional deadlines and actual time, blocked planning for inactive cases, and at most three suggested actions on the dashboard. SQLite migration from schema 1 to 2; test on a backup before deployment.

### Relational candidate 1.2.0-rc1

Transactional migration of workspace records into relational SQLite tables.
Back up and test offline before upgrading. See [DATABASE.md](DATABASE.md).

### Google and calendar candidate 1.1.0-rc2

In-app OAuth setup, all-day events, manual two-way exchange with a dedicated Google calendar and improved task recurrence. [Setup and limitations](GOOGLE-CALENDAR.md).

### HTTPS candidate 1.0.1-rc1

The optional HTTPS reverse proxy is documented in [HTTPS-PROXY.md](HTTPS-PROXY.md). Validate the NAS deployment and Internet-facing protections first. The 1.0.0 packages below are the previous stable release, not this candidate.

### Install version 1.0.0

- **SSH** — open [Operis-1.0.0-SSH.txt](Operis-1.0.0-SSH.txt) as raw text and paste the blocks into one SSH session. The guide includes the application. No GitHub token is required on the NAS.
- **Source code** — [Operis-1.0.0.zip](Operis-1.0.0.zip) includes the complete source, Dockerfile, Compose configuration, licences, tests and guides. Check [SHA256SUMS](SHA256SUMS) before extraction.
- **Preview** — open `demo.html` from the archive to explore fictional data. Authentication, encrypted uploads and external connections require the server.
- **Migration** — use a verified database and the original key with empty target volumes. Restore before creating any new accounts. See the [installation and recovery guide in French](INSTALLATION.md).

The interface defaults to French. Choose **Paramètres → Langue de l’application → English** and apply the selection. This account preference follows you across workspaces. Change it back under **Settings → Application language**. The sign-in page has a separate device selector. Titles, documents and user content stay in their original language. Some technical messages, exports, CSV templates and administration guides use French conventions.

### Everyday features

- **Workspaces and projects.** Organise projects by activity, track deadlines, progress, favourites and reviews. Apply a meeting, case review or works template.
- **Tasks and calendar.** Capture ideas in the inbox, use priorities, subtasks, checklists, recurrence, contacts and follow-ups. View a day, week or month and confirm suggested slots with meeting buffers.
- **Document management.** Link references, track expected files, upload batches, filter cards and lists, search indexed contents, reindex and restore prior versions without deleting history. A dedicated inbox supports automatic filing. Ambiguous matches remain available for review.
- **Offline consultation.** Authorised plaintext snapshots use the structure **Activity / Project / Category / File** and include a CSV inventory. External references become link records. Changes to exported copies are not synchronised back.
- **Written information and accessibility.** Notes, decisions, activity logs, transcript imports, focus mode, single-step guidance, large text and high contrast support different working preferences.
- **Data exchange.** Task CSV and Excel, Word project reports, contacts CSV, simple ICS events and JSON metadata transfer. Uploaded files require a full database backup and its separate key.

Local text extraction supports text files, selected Office formats, PDF and image OCR, capped at 24,000 characters. Verify OCR results. Limits are 30 files per batch, 8 MiB per file, 30 versions per document and 1,000 versions or 250 MiB of original files per workspace. Automatic snapshots stop at eight retained copies.

### Connections, AI and hosting

Synology, QNAP and UGREEN profiles use dedicated host-mounted folders with workspace permissions. Optional read-only Google connections cover Drive metadata, Calendar, Gmail metadata and Contacts. Calendar availability is a snapshot. Refresh it before relying on it.

OpenAI, Gemini, Claude and Mistral are optional. An administrator selects providers, models and a shared daily limit. The user confirms each excerpt of up to 4,000 characters. Operis requests at most 512 output tokens and caches identical answers for 24 hours within the same workspace and language.

The application uses Python 3.12, SQLite and a browser interface. A non-root container is reached through an SSH tunnel. The administrator manages users and permissions. Document binaries, extracted text and connection secrets are encrypted. Business metadata and authorised viewing copies remain readable on storage. Protect access and store keys separately from backups.

Local application tests and Compose validation are documented in [VERIFICATION.md](VERIFICATION.md). Confirm the image build, NAS permissions and any external services in the target environment before handling real data.

### Licence / License

AGPL-3.0-only. Le paquet inclut les sources et les notices de tiers dans `licences/`. The archive contains the corresponding sources and third-party notices, including the MIT-licensed interval merge adaptation from Cal.diy.
