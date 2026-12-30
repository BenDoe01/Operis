# Operis 1.1.0-rc2 — Google et agenda / Google and calendar

## Français

Candidat à tester, pas une version finale. Aucun compte Google réel n'a été testé.
- Administration : saisir un client OAuth Web (ID et secret, chiffré AES-GCM
  dans le coffre). L'URI de retour exacte est affichée. La création du client
  et les API à activer (Calendar, Drive, Gmail, People) restent dans Google Cloud.
  Déconnecter les services Google avant de remplacer les identifiants.
- Intégrations : connecter séparément le calendrier Google en lecture seule et
  « Google Calendar — agenda partagé Operis ». Ce dernier utilise le scope
  calendar.app.created, et crée un calendrier secondaire dédié. Il ne modifie
  pas les calendriers existants. Chaque espace autorise sa propre connexion.
- Cocher « Partager le titre et les dates avec Google Calendar » sur les
  événements locaux voulus. Les notes, projets et pièces ne sont pas transmis.
  Lancer Synchroniser dans les intégrations. Les événements simples créés dans
  le calendrier dédié sont importés ; modifications des deux côtés détectées.
  Conflits non écrasés, réconciliation manuelle. Annulations locales propagées
  uniquement via confirmation dédiée et si la version distante n'a pas changé.
  Pas de synchronisation automatique ni incrémentielle à ce stade. Les
  événements récurrents, avec participants ou horaires sur plusieurs jours
  sont ignorés (les journées entières sur plusieurs jours sont prises en charge).
  Un échec après une écriture distante peut nécessiter une nouvelle synchronisation.
- Journée entière, date de fin incluse, disponibilité, catégorie ; export ICS
  avec fin exclusive. Les tâches récurrentes proposent un intervalle, une fin
  facultative, les jours ouvrés et l'année. Signalement des doublons possibles
  (titre, projet, échéance). Aucun effacement automatique des tâches existantes.
- Avant déploiement : sauvegarder la base et la clé séparément ; conserver la
  configuration privée HTTPS, les volumes et l'ancien conteneur/image.
  Utiliser un compte Google de test avant les données professionnelles.
- Références Google : https://developers.google.com/identity/protocols/oauth2/web-server
  https://developers.google.com/workspace/calendar/api/v3/reference/calendars/insert
  https://developers.google.com/identity/protocols/oauth2/scopes

## English

Release candidate, no live Google account tested. Configure the Web OAuth
client in Google Cloud, then enter its ID and secret in Operis administration
(encrypted local vault). The exact callback URI is displayed. Existing file
configuration remains managed by the operator.

The separate read/write connection creates an app-owned secondary calendar;
it does not modify existing calendars. Select local events explicitly, then
run manual synchronization. Only title, dates/times and busy/free status are
shared. Simple remote events are imported. Conflicts are reported, not
overwritten. Local cancellations require explicit confirmation and unchanged
remote versions. No automatic/incremental synchronization yet; recurring,
attendee-bearing and multi-day timed events are skipped. All-day date ranges
are supported. Retain the old image, private HTTPS configuration and verified
database/key backups. Use a test Google account before production.
Task recurrence supports intervals, optional end dates, weekdays and yearly
patterns. Possible duplicates are flagged, never automatically removed.
