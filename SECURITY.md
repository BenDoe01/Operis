# Sécurité

Operis 1.0.0 est destiné à une instance privée. Ne pas exposer l'instance directement à Internet et ne pas utiliser de données réelles tant que l'installation et les mesures de protection n'ont pas été validées.

## Signaler une vulnérabilité

Ne pas publier de secrets, données métier, chemins privés ou détails exploitables dans une issue publique. Lors de l'ouverture du dépôt, activer le signalement privé des vulnérabilités dans GitHub avant de recevoir les rapports externes. Dans l'intervalle, contacter le mainteneur par un canal privé convenu. Fournir une version, une description minimale reproductible avec données fictives et les conséquences observées.

## Principes de déploiement

- Aucun identifiant, clé API, URL privée, sauvegarde ou configuration d'instance dans Git.
- Montages NAS dédiés, lecture seule des sources, export en clair seulement après autorisation.
- Compte administrateur séparé, authentification obligatoire, tunnel SSH local, aucun port publié par défaut.
- Sauvegarde vérifiée de SQLite et de sa clé, séparément, tester la restauration.
- Les métadonnées métier restent en clair. Le chiffrement applicatif ne remplace ni les droits de l'hôte ni un audit de sécurité.
- Avant publication, prévoir un audit des dépendances, licences, code et historique du dépôt, vérifier l'absence de secrets et de données réelles.

Aucun engagement de délai de correction ni certification de sécurité n'est annoncé.

# Security

Operis is intended for private use. Do not expose it directly to the Internet. Test the deployment, access controls and recovery process with fictional data. Keep credentials, hostnames, data and backups outside Git. Store the database key separately. Application encryption does not cover business metadata or plaintext exports. Report problems privately to the maintainer without disclosing secrets or live data. The project makes no security certification claims.
