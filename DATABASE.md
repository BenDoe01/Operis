# Base de données / Database — 1.3.0-rc1

Schéma 2 : colonnes métier facultatives dans projects et tasks ; index uniques partiels par espace sur les références non vides. Les valeurs historiques absentes restent absentes. Le temps réalisé est nul si non renseigné (distinct de zéro). Migration transactionnelle de v1 vers v2 ; restauration de v0 toujours prise en charge.

## Français

SQLite reste embarqué. Le stockage des objets métier n'est plus un document JSON
par espace : les objets sont enregistrés dans `records` et dans des tables
typées (`projects`, `tasks`, `calendar_events`, `documents`, `contacts`,
`notes`, `decisions`). Les références externes et le journal ont leurs propres
tables. Les clés étrangères sont limitées à l'espace et les liens projet,
parent, contact et tâche planifiée sont typés. Des index couvrent les projets,
statuts/échéances, dates d'agenda, catégories documentaires et journal.

Les préférences et instantanés de disponibilité restent dans `spaces.settings`.
Les champs composites (étapes, historique et métadonnées complémentaires) sont
conservés sous forme JSON au niveau de l'objet, pas de l'espace. L'API existante
reconstruit une vue JSON ; les écritures sont transactionnelles, avec révision
optimiste. Les règles métier restent contrôlées côté serveur. Les documents
chiffrés et les clés conservent leur emplacement et leurs identifiants.

## Migration et retour arrière

- Effectuer et vérifier une sauvegarde de la base **et de la clé avec la version
  installée**, avant de lancer le nouveau code sur la base de production.
- Tester la restauration dans un environnement isolé sans réseau ni volumes
  de production. Vérifier la clé, les documents, les relations et la migration.
- Arrêter l'ancien serveur avant de lancer la nouvelle version. La migration
  s'exécute au premier accès au stockage, en transaction, et conserve les
  identifiants, révisions et données. Si une relation ou le contrôle de fidélité
  échoue, elle est annulée. Elle est idempotente.
- Ne pas redémarrer l'ancien binaire sur le nouveau schéma : retour arrière
  uniquement par restauration de la sauvegarde pré-migration dans des volumes
  distincts. Ne jamais effacer les anciens volumes avant validation.
- `python server.py check-db` contrôle également les clés étrangères. Les
  sauvegardes anciennes sont encore vérifiables.

Ce candidat ne remplace pas un audit de sécurité ni une recette sur NAS.
Les entités métiers supplémentaires (domaines normalisés, réunions, dépendances,
durées réelles, politique de relance et registres configurables) restent à
développer. Aucun jeu de données professionnel réel n'est inclus.

## English

SQLite remains embedded. Business records now live in a common record table
and typed detail tables, with workspace-scoped foreign keys and indexes.
External references and history entries are stored separately. Preferences and
bounded structured record properties still use JSON. The existing API stays
compatible with the user interface. The migration is transactional, idempotent
and verifies an exact round trip including IDs and revisions. Back up the
database and its key using the installed version, test restoration offline,
stop the old server before migration, and never run an old binary against a
migrated database. Roll back by restoring the pre-migration backup into separate
volumes. Further workflow-specific rules and real-device validation are pending.
