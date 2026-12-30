# Operis 1.0.0

## Installation privée sur NAS

Pour une première installation, ouvrir **Operis-1.0.0-SSH.txt** dans un éditeur de texte. Copier les blocs dans **la même session SSH MobaXterm**, un bloc à la fois. Le fichier contient le programme compressé, sa somme de contrôle et les commandes ci-dessous. Aucun transfert SFTP, script à télécharger ou jeton GitHub sur le NAS. Le dossier proposé est `/volume1/docker/operis-1.0.0`. L’adapter si le volume porte un autre nom. Ne pas choisir un dossier partagé avec les utilisateurs.

Prévoir un NAS Linux x86-64 ou ARM64 avec Docker, Compose v2, une session SSH autorisée à utiliser Docker et la redirection de ports, un accès aux dépôts d’images et de dépendances pour la construction, ainsi que de la place pour les fichiers, leurs versions et les sauvegardes. Les anciens NAS 32 bits ne sont pas ciblés. Le service utilise une seule instance et une base SQLite sur un volume Docker local. Le dossier d’arrivée peut, lui, être un partage monté.

**Si une autre instance contient des données, lire la section Reprise avant toute création de compte.** Les commandes de création concernent une installation neuve. Conserver intégralement les anciens volumes et leurs clés. La suppression des paquets sur GitHub n’intervient pas sur le NAS.

### Préparer et construire

Si l’archive complète est déjà accessible sur le NAS, utiliser le bloc suivant à la place du transfert contenu dans le guide SSH. Placer l’archive et `SHA256SUMS` dans le même répertoire et s’y positionner. Pour une installation avec le guide autonome, éviter de refaire les étapes déjà exécutées.

```bash
export OPERIS_DIR=/volume1/docker/operis-1.0.0
(
  set -eu
  umask 077
  docker info >/dev/null
  docker compose version
  grep '  Operis-1.0.0.zip$' SHA256SUMS | sha256sum -c -
  test ! -e "$OPERIS_DIR"
  mkdir "$OPERIS_DIR"
  unzip -n Operis-1.0.0.zip -d "$OPERIS_DIR"
  cd "$OPERIS_DIR"
  docker compose -p operis config -q
  docker compose -p operis build
)
```

L’image vérifie la présence de l’OCR français et anglais et exécute un essai hors ligne avec une base temporaire. Si la construction échoue, corriger la cause et relancer uniquement `docker compose -p operis build` depuis le nouveau répertoire.

### Créer deux comptes sur une installation neuve

Les commandes sont interactives. Choisir deux mots de passe distincts de 14 à 256 caractères, saisis deux fois. Aucun mot de passe n’est fourni dans le paquet. Exécuter chaque commande séparément. Si des volumes portent déjà les noms indiqués, arrêter et identifier leur origine.

```bash
cd "$OPERIS_DIR" && docker volume ls --format '{{.Name}}' | grep -E '^operis_operis_(data|keys)$' || true
```

```bash
cd "$OPERIS_DIR" && docker compose -p operis run --rm --no-deps operis python server.py add-user admin --admin
```

```bash
cd "$OPERIS_DIR" && docker compose -p operis run --rm --no-deps operis python server.py add-user utilisateur
```

### Démarrer et vérifier

```bash
(
  set -eu
  cd "$OPERIS_DIR"
  docker compose -p operis up -d --no-build
  CID=$(docker compose -p operis ps -q operis)
  test -n "$CID"
  N=0
  until [ "$(docker inspect --format '{{.State.Health.Status}}' "$CID")" = healthy ]; do
    N=$((N + 1))
    if [ "$N" -ge 45 ]; then docker compose -p operis logs --tail=40 operis; exit 1; fi
    sleep 2
  done
  docker compose -p operis exec -T operis python server.py check-db
  docker compose -p operis exec -T operis python doctor.py
  docker inspect --format 'IP du conteneur {{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$CID"
)
```

Dans MobaXterm, ouvrir **Tunneling → New SSH tunnel → Local port forwarding**. Choisir le serveur et le compte SSH habituels. Indiquer le port local **8101**, l’adresse IP du conteneur affichée ci-dessus et le port distant **8095**. Limiter l’écoute locale à la boucle locale. Ouvrir **http://127.0.0.1:8101**. Le tunnel doit rester actif. Après recréation, vérifier l’IP. Aucun port Docker n’est publié. Conserver cette configuration privée.

1. Ouvrir le compte quotidien. Dans Paramètres, vérifier la version et la langue. Basculer en anglais, se reconnecter puis rétablir le français.
2. Créer un projet fictif, une tâche et un document texte. Vérifier la recherche d’un mot de son contenu, télécharger puis comparer le fichier.
3. Vérifier la séparation des comptes et des espaces. Après redémarrage, contrôler la persistance des données.
4. Réaliser la sauvegarde et l’essai de restauration ci-dessous avant tout usage réel. Faire valider les usages professionnels et les accès externes par l’organisation concernée.

### Sauvegarde complète et contrôle

L’export JSON comprend les fiches et les préférences de l’espace. Pour conserver le contenu des fichiers, leurs versions, les comptes et les secrets chiffrés, sauvegarder **la base et sa clé**. Exécuter sur un terminal de confiance sans journalisation des données. Les deux répertoires privés ci-dessous doivent avoir des droits restreints. Conserver ensuite la clé et la base sur des supports protégés séparés. Les dossiers sources et les fichiers de configuration nécessitent leur propre sauvegarde.

```bash
export OPERIS_DIR=/volume1/docker/operis-1.0.0
export LOT=$(date +%Y%m%d-%H%M%S)
export BASE="$HOME/operis-sauvegardes/$LOT"
export CLE="$HOME/operis-cles/$LOT"
(
  set -eu
  umask 077
  cd "$OPERIS_DIR"
  mkdir -p "$HOME/operis-sauvegardes" "$HOME/operis-cles"
  mkdir "$BASE" "$CLE"
  docker compose -p operis exec -T operis python server.py backup-stream database > "$BASE/operis.sqlite3"
  docker compose -p operis exec -T operis python server.py backup-stream key > "$CLE/operis.key"
  test "$(wc -c < "$CLE/operis.key")" -eq 32
  cat "$CLE/operis.key" "$BASE/operis.sqlite3" | docker compose -p operis exec -T operis python server.py restore-stream --check
  printf 'Sauvegarde vérifiée %s\n' "$LOT"
)
```

Ne retenir qu’un lot terminé avec `key_confirmed` à `true`. Estimer l’espace temporaire nécessaire à une copie de la base. Ne jamais afficher la clé, la transmettre au support ou la mettre dans Git.

### Reprise sans écrasement

Lancer ce bloc dans la même session pour vérifier la restauration dans un **nouveau projet Docker**, indépendant de l’instance active. Pour un autre lot, redéfinir BASE et CLE avec ses deux répertoires. Arrêter les écritures sur l’instance d’origine avant une bascule définitive. Cette commande laisse les automatismes en pause et n’active aucun montage facultatif.

```bash
export CIBLE="operis-reprise-$(date +%Y%m%d%H%M%S)"
(
  set -eu
  cd "$OPERIS_DIR"
  test -s "$BASE/operis.sqlite3"
  test "$(wc -c < "$CLE/operis.key")" -eq 32
  cat "$CLE/operis.key" "$BASE/operis.sqlite3" | docker compose -p "$CIBLE" run --rm -T --no-deps operis python server.py restore-stream --restore-empty
  docker compose -p "$CIBLE" run --rm -T --no-deps operis python server.py check-db
  printf 'Projet restauré %s\n' "$CIBLE"
)
```

Pour ouvrir la copie, reprendre le bloc de démarrage en remplaçant chaque `-p operis` par `-p "$CIBLE"`. Utiliser un autre port local, par exemple 8102. Vérifier les documents avant de choisir l’instance à conserver. Ne jamais activer deux instances sur le même dossier d’arrivée. La copie de test contient les mêmes données confidentielles et doit rester protégée.

Pour migrer depuis un ancien conteneur, arrêter les écritures et créer une copie SQLite cohérente au moyen de sa commande `backup`. Copier séparément sa clé d’origine. La version 1.0.0 vérifie les valeurs chiffrées avant restauration. Si une ancienne base ne contient aucune valeur chiffrée, le lien avec la clé ne peut pas être prouvé. L’outil refuse alors la restauration automatique. Conserver l’instance intacte et exporter les fiches JSON si elle n’a aucun fichier à transférer.

### Automatisation facultative

Créer deux dossiers dédiés distincts. Donner à l’UID 10001 la lecture sur l’arrivée et l’écriture sur la consultation. Préparer les sous-dossiers de chaque espace et limiter les droits des utilisateurs du NAS. Les copies de consultation sont lisibles en clair. Les fichiers sources restent en lecture seule.

```bash
export OPERIS_INBOX_PATH=/volume1/docker/operis-arrivee
export OPERIS_CONSULTATION_PATH=/volume1/docker/operis-consultation
(
  set -eu
  cd "$OPERIS_DIR"
  test -d "$OPERIS_INBOX_PATH" && test -d "$OPERIS_CONSULTATION_PATH" || exit 1
  docker compose -p operis -f compose.yaml -f compose.automation.yaml config -q
  docker compose -p operis -f compose.yaml -f compose.automation.yaml up -d --no-build
)
```

Dans Administration, autoriser les sous-dossiers de l’espace. Dans Documents → Automatisation, saisir les règles, activer et enregistrer. Essayer un fichier fictif et consulter le dernier passage. Le traitement ne descend pas dans les sous-dossiers d’arrivée. À huit copies de consultation, l’export s’arrête jusqu’au tri manuel. Pour conserver des options cumulées, reprendre toutes les variables et tous les fichiers Compose concernés à chaque recréation. Voir `reference/INTEGRATIONS.md` dans l’archive.

### Arrêt et retour arrière

```bash
cd "$OPERIS_DIR" && docker compose -p operis stop
```

Conserver les volumes de données et de clés. Ne jamais utiliser `down -v` pour une mise à jour. Pour revenir en arrière, redémarrer l’ancienne instance avec ses propres volumes intacts. Ne pas réutiliser une base migrée avec un ancien serveur.
