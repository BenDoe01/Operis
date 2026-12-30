# Revue fonctionnelle / Functional review — 1.1.0-rc1

Référence : `reference/Referentiel-fonctionnel.zip`, cahier des charges
01_Cahier_des_charges.md et charte ergonomique. Audit sur le code et les
tests locaux ; ni certification d'accessibilité ni recette métier en production.
« Partiel » désigne un écart réel au cahier, même si les fonctions de base existent.

| Exigence | État | Écart ou validation nécessaire |
|---|---|---|
| F01 Espaces | Partiel | Espaces individuels et rôles ; partage collaboratif et consolidation multi-espaces absents. |
| F02 Accueil | Partiel | Aujourd'hui, priorités et relances ; mesure des trois interactions et consolidation à tester. |
| F03 Réception | Partiel | Capture de tâches et références ; tri multimodal complet et dictée directe absents. |
| F04 Projets/tâches | Partiel | Projets, statuts, sous-tâches, échéances et favoris ; hiérarchie complexe/jalons dédiés absents. Récurrence enrichie et doublons signalés dans ce candidat. |
| F05 Agenda | Partiel | Jour/semaine/mois, marges, disponibilité, journées entières et échange manuel Google dédié ; pas de synchronisation automatique, rétroplanning complet ni calendrier scolaire. |
| F06 GED | Partiel | Stockage chiffré, OCR, index, règles locales, versions, pièces attendues et export d'arborescence. Prévisualisation universelle, synchronisation des copies et validation ACL sur NAS à compléter. |
| F07 Journal | Partiel | Journal et décisions ; contrôle de couverture, recherche multicritère et conservation à vérifier. |
| F08 Correspondance | Partiel | Métadonnées Gmail, pas de corps/pièces jointes ni fils complets. |
| F09 Réunions | Partiel | Modèles, notes, transcription TXT/Markdown importable ; workflow participants et extraction assistée à compléter. |
| F10 Connaissances | Partiel | Notes et versions ; pas d'éditeur blocs riche, sous-pages ou liens inverses généralisés. |
| F11 Annuaire | Partiel | Contacts locaux, CSV, Google Contacts en lecture ; pas de fédération Grist/organismes complète. |
| F12 Pilotage | Partiel | Rapports de projet Word, tâches Excel/CSV ; indicateurs transversaux et PDF dédiés à développer. |
| F13 Procédures | Partiel | Modèles simples et règles de classement ; propriétés typées et moteur de règles général absents. |
| F14 Registres spécialisés | À développer | Pas de registre métier générique de conventions/subventions/engagements. |
| F15 Terrain | À développer | Pas de mode hors connexion fiable, formulaire géolocalisé et résolution de conflits. |
| F16 Interopérabilité | Partiel | Dossiers montés, profils NAS, Google et formats ouverts ; pas de File Station/WebDAV/CalDAV/CardDAV, Microsoft Graph, Grist ou Gardenizer. |
| F17 IA | Partiel | Quatre fournisseurs, budget, cache et extrait explicite ; pas de mémoire documentaire experte ni résultats sourcés automatiques. Tests distants nécessaires. |
| F18 Administration | Partiel | Comptes, diagnostics, sauvegarde, clé, HTTPS et configuration OAuth. MFA, mise à jour intégrée et test de restauration complet sur NAS à prévoir. |
| F19 Objectifs/périodes | Partiel | Activités et projets ; programmes/cycles distincts et vues croisées à compléter. |
| F20 Planification | Partiel | Calcul local, marges, créneaux, instantané Google ; profils d'exceptions, fractionnement et collectif à développer. |
| F21 Réservation | À développer | Pas de réservation publique ni invitations automatiques ; priorité à la proposition écrite contrôlée. |
| F22 Registres configurables | À développer | Pas de propriétés typées personnalisables ni vues relationnelles générales. |
| F23 Reprise contextuelle | Partiel | Revue projet, décisions, tâches, documents ; préparation de réunion et synthèse des modifications à approfondir. |

## Ergonomie et accessibilité
- Navigation, cartes, formulaires, grille, boutons tactiles et longueurs
  d'écran améliorés via CSS adaptatif. Les fonctions restent disponibles sur
  téléphone. Modes concentration et guidé, texte agrandi, contraste, FR/EN conservés.
- Priorités : vérifier au clavier, au zoom 200 %, sur appareils réels ; tests
  d'usage avec personnes concernées (charge mentale, auditif, TDAH, DI).
  Ne pas considérer les tests de largeur comme une conformité WCAG.
- Déploiement prudent : tester OAuth réel avec un compte dédié, sans données pro,
  restaurer une sauvegarde dans une instance de recette, valider le proxy et
  MFA avant exposition de données sensibles. Voir GOOGLE-CALENDAR.md.

## English summary
This is a source-based gap review against functional requirements F01–F23.
Most core modules are implemented partially, with materially missing advanced
capabilities. Responsive changes preserve all navigation and functions, but
real-device, keyboard, 200% zoom and usability testing remain necessary.
The Google integration is a manual two-way exchange with an app-created
secondary calendar; production Google interoperability is unverified.
Prioritize secure access, reliable backup/restore, agenda interoperability,
document workflow and low cognitive load before expanding specialized modules.

## Correctif RC2 — cohérence entre rubriques
La base unique par espace était déjà partagée, mais le rafraîchissement
périodique ne concernait que la GED. La vérification de révision concerne
désormais les vues métier, à la navigation, au retour au premier plan et
toutes les 30 secondes. Une saisie ou une opération active n'est pas écrasée.
Un bouton Actualiser est disponible. Les changements externes ne déclenchent
pas d'appel IA. Une échéance de tâche n'est pas automatiquement transformée
en rendez-vous ; le créneau de travail reste distinct et conserve le lien.
Les tests de navigation réels restent nécessaires.

La corbeille RC2 rend la suppression réversible pour projets, tâches et
créneaux. La suppression d'un projet inclut les objets actifs rattachés ;
la suppression d'une tâche inclut ses sous-tâches et créneaux liés. Le
groupe est restaurable. Les relations faisant obstacle à la suppression
sont contrôlées ; pas de purge physique ni de suppression Google implicite.
