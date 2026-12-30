# Vérification d’Operis 1.0.0

Essais du 29 décembre 2026 réalisés sous Linux x86-64, avec données fictives. Les résultats décrivent les vérifications effectuées sur cette livraison.

| Contrôle | Résultat |
|---|---|
| Serveur, comptes, espaces, GED, connecteurs simulés, sauvegardes et migration de langue | 59 tests Python réussis |
| Planificateur TypeScript et JavaScript | 14 tests réussis |
| Interface dans Chromium | 3 parcours réussis, dont import par lots, contrôles mobiles, français et anglais par compte, retour au français |
| Interface DOM avec serveur HTTP et démo autonome | 4 scénarios réussis |
| Persistance | Deux processus successifs retrouvent les mêmes données |
| Reprise | Restauration d’un document chiffré vérifiée. Mauvaise clé, flux tronqué et destination occupée refusés |
| Docker Compose | Configuration de base et combinaison des extensions validées avec Compose v2.40.3 |
| Dépendances Python | Paquets Linux x86-64 et ARM64 récupérés, empreintes enregistrées. Installation locale vérifiée sur x86-64 |

Les appels Google et IA sont simulés. Le moteur Docker et le NAS physique ne sont pas disponibles sur la machine de vérification. La construction inclut un contrôle local du serveur, de l’UID, des langues OCR et de la sauvegarde. Aucun déploiement sur un NAS, test en charge ou audit de sécurité indépendant n’est attesté.

## Reproduire les essais

Dans une copie extraite, utiliser Python 3.12 avec les dépendances de requirements.txt et, pour les tests, Pillow, reportlab, Playwright et Chromium. Prévoir Poppler, Tesseract, Node.js 24 et jsdom 23.2.0. Les essais ne requièrent aucun identifiant externe.

```bash
set -e
python selftest.py
python -m unittest discover -s tests -v
python tests/restart.py
node --test tests/planner.test.ts tests/planner-browser.test.ts
python tools/build_demo.py
node tests/demo.cjs
node tests/ui.cjs
node tests/ui_access.cjs
node tests/ui_documents.cjs
python tests/browser_accounts.py
python tests/browser_documents.py
python tests/browser_language.py
docker compose -p operis config -q
```

Le navigateur peut être sélectionné par la variable CHROMIUM. Au premier déploiement, vérifier les droits et la redirection SSH, tester les fichiers et les sauvegardes avec des données fictives, puis contrôler chaque connexion autorisée.

## English

The local test run passed 59 Python tests, 14 planner tests, three Chromium scenarios, four DOM/demo scenarios and a restart test. Restore checks covered encrypted contents, invalid keys, incomplete input and existing destinations. Docker Compose configurations were validated. Python packages were retrieved for both supported target architectures and installed locally on x86-64. External calls were simulated. The Docker image build, physical NAS, ARM64 execution and live integrations require target verification.
