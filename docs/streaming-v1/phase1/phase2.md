# Proposition pour la phase 2

Aucun moteur de session n'est activé en phase 1. Les choix suivants restent à valider avant toute évolution de schéma.

## Une seule session

- Réserver au démarrage une session unique à l'échelle de l'application par transaction SQLite avec contrainte d'unicité sur l'état actif. Vérifier les droits et le CSRF pour chaque commande. Figer le tag et l'heure UTC de départ. Le Studio devra demander une confirmation explicite pour arrêter et changer de joueur.
- Conserver séparément identifiant, état, début, échéance, motif de fin, références initiales, couverture et bilan. Ne jamais modifier ces références en enregistrant un thème ou une cible. Proposer le schéma et les contrôles de restauration avant migration.
- Proposer 2, 4, 6 ou 8 heures, 4 par défaut. Proposition de prolongation par tranches d'une heure, plafond cumulé de 8 heures à confirmer. Utiliser une horloge monotone pour les attentes et UTC pour les archives.
- Au démarrage du serveur, clôturer comme interrompue une session résiduelle sans reprendre la cadence accélérée. Conserver archives et bilan. Garantir un ordonnanceur unique avant tout passage à plusieurs processus. Une simple variable globale ne protégerait pas deux processus concurrents.

## Collecte et limites

Dans `app/collection.py`, `collect_periodically` pilote `_collect_cycle` pour les profils principaux et le tag historique. `Collector.collect` mutualise déjà les tâches en vol par tag via `_in_flight` et `asyncio.shield`. `_run` regroupe profil et journal et archive avant publication dans le cache. Deux demandes successives rapprochées peuvent néanmoins lancer deux collectes.

1. Conserver le cycle normal à 900 s pour les autres joueurs. Ajouter une échéance de 60 s pour le tag actif. Utiliser un arbitre partagé par les appels normaux, manuels et Streaming, avec dernière exécution et prochaine échéance par tag. Faire rejoindre une tâche en vol et décaler la prochaine échéance après une collecte manuelle. Préserver les écritures personnelles et historiques et distinguer les origines dans les métriques.
2. Conserver l'actualisation manuelle administrateur sous les protections habituelles. Aucune commande depuis la page OBS. Un lecteur de plus ne change jamais le nombre d'appels Supercell. Un cycle complet par minute représente jusqu'à 120 appels profil et journal par heure hors autres usages.
3. Partager la suspension sur 429 entre toutes les origines. Réutiliser le plus grand `retry_after` des deux sections, prévoir un délai croissant borné si absent et ne jamais raccourcir un Retry-After explicite. Afficher l'attente, sans rattrapage en rafale.
4. Réveiller immédiatement l'ordonnanceur à l'arrêt ou à expiration, invalider la génération de session et revérifier l'échéance juste avant chaque départ. Laisser finir les tâches déjà partagées. Une réponse tardive ne doit pas prolonger la session. Le cycle normal continue.

## Bilan et diffusion

- Comparer chaque mesure à son premier relevé valide de session. Signaler les références tardives, sans extrapolation. Séparer les périodes au changement de saison et signaler les ruptures de rang ou d'ELO au lieu de produire une perte artificielle.
- Filtrer par horodatage de bataille dans la fenêtre de session et réutiliser la clé d'archive par joueur pour dédupliquer. Signaler les journaux potentiellement tronqués via `coverage_warning`. Compter séparément parties, victoires, défaites, égalités et inconnues. Afficher le dénominateur des résultats décidés, sans inventer de résultat en Survivant ni de série sur une lacune.
- Diffuser des événements ordonnés avec identifiant de session, type, clé de bataille ou relevé et révision de cible. Prévoir un curseur par source initialisé au dernier événement à la connexion, conservé en cas de reconnexion. La mémoire des 512 derniers identifiants du rendu actuel reste une protection locale complémentaire.
- Tester avec horloge et API simulées les départs concurrents, les demandes simultanées et décalées, les réponses partielles, les 429, les changements de saison, la reprise après interruption, les délais de fin et la stabilité du bilan après modification graphique.
