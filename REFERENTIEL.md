# Référentiel et plan de charge / Reference register and workload

## Français

Dans Paramètres → Référentiel métier, sélectionner un JSON UTF-8. Les objets sont prévisualisés puis créés en une transaction après confirmation et contrôle de la révision de l'espace. Une référence existante n'est jamais écrasée ; un titre identique sans référence devra être rapproché manuellement dans l'application. Les dossiers archivés ne sont pas réactivés.

Exemple entièrement fictif :

```json
{"format":"operis-reference-1","records":[
  {"kind":"project","reference":"DOS-000001","title":"Dossier fictif","status":"doing","activity":"Exemple","followup_policy":"unspecified"},
  {"kind":"task","reference":"ACT-000001","title":"Vérifier une pièce","project_ref":"DOS-000001","status":"waiting","resume_condition":"Réception de la pièce","duration":null,"actual_minutes":null,"followup_policy":"forbidden"}
]}
```

200 objets maximum par import. Les états et références doivent être explicites. Les dates, durées et sources manquantes ne doivent pas être inventées. Les durées nulles ne sont pas intégrées aux sommes. Les métadonnées peuvent être sensibles : ne jamais publier un référentiel réel sur GitHub.

Le plan de charge est une projection, pas une nouvelle table : capacité théorique en semaine selon les horaires réglés, temps libre calculé sur les événements connus et les instantanés Google disponibles, échéances personnelles dans la période, échéances antérieures et actions non datées séparées. Les créneaux liés d'une même tâche se fusionnent par jour. Le temps réalisé est cumulatif et non horodaté : il ne constitue pas un bilan par période. Le reste estimé déduit le réalisé déclaré et les réservations à partir d'aujourd'hui ; une réservation aujourd'hui peut déjà avoir été réalisée, ce résultat est indicatif, non une mesure. Les récurrences non créées et congés absents de l'agenda ne sont pas anticipés. Les calendriers incomplets ou anciens ne prouvent pas la disponibilité.

## English

Import an UTF-8 JSON reference register in Settings. Explicit DOS and ACT references and status are required; preview and confirm before transactional creation. Existing records are never overwritten, archived cases are never reopened. Unknown estimates and actual times can be null. The workload is derived from existing calendar and task data, not a separately maintained table. Capacity assumes Monday–Friday configured hours and known events only; missing or stale calendar snapshots mean availability is uncertain. Actual time is a cumulative value, not dated work logs. Remaining estimates are indicative.

