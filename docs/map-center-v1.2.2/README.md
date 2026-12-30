# Map Center V1.2.2 · Historique privé

Base de départ a27af88, fusion de #83 dans dev. [Procédure et checklist de Mathis](exploitation.md) · [Qualification et coûts](qualification.md).

## Chemin des données

Le cycle joueur garde la priorité. En fin de cycle admissible, la tâche existante exécutée hors boucle asyncio réserve sa tentative avant transport. Après une réponse valide du point officiel GET /v1/events/rotation et le remplacement atomique du cache, elle appelle le module [rotation_history](../../app/rotation_history.py) dans le même thread. Aucun accès au réseau dans le module, aucun traitement depuis la visite ou la sonde manuelle. Ni reprise des anciennes réponses ni prédiction. Le cache reste disponible si SQLite échoue. Le prochain lot accepté reprendra le suivi. Une coupure après publication du cache peut donc coûter un relevé.

| AUTO | HISTORY | Résultat dans le cycle normal |
| --- | --- | --- |
| 0 | 0 ou 1 | Aucun appel de rotation, aucune création de base |
| 1 | 0 | Cache seul |
| 1 | 1 | Cache puis historique des lots valides |

Les deux variables complètes sont BRAWL_MAP_CENTER_AUTO_ENABLED et BRAWL_MAP_CENTER_HISTORY_ENABLED. Valeur livrée 0. Le volume de production contient /data/battles.sqlite3 inchangée et /data/rotations.sqlite3 indépendante. Réserver un répertoire par instance. Le chemin de l’historique est fixe dans ce répertoire. Ne pas partager le fichier entre installations.

## Stockage version 1

Le [schéma autonome](../../app/sqlite_backup.py) est commun à l’application et à la validation sur hôte. Initialisation transactionnelle si base vide, contrôle de user_version et des définitions SQL. Refus des schémas inconnus, sans migration automatique. WAL, synchronous FULL, clés étrangères, BEGIN IMMEDIATE. Attente maximale des verrous SQLite de 150 ms par opération. Une panne matérielle ou un fsync lent peut dépasser ce délai. Aucune purge de l’historique.

- occurrence conserve la clé interne, le slot et les identifiants éventuellement nuls, le mode et le nom, les deux bornes UTC ISO à la microseconde, les observations initiale et finale en secondes Unix et la source. Saison nullable réservée à une information explicite. Aucun indicateur spécial ni version de jeu supposés. La collecte actuelle ne connaît aucune saison. Deux index par emplacement, mode, ID et début ou fin.
- revision conserve les anciennes bornes à la seconde d’observation d’une correction. La nouvelle paire figure dans la révision suivante ou dans occurrence. Les comparaisons exigent source, slot, identifiants, mode, nom et saison identiques. Une modification de fin seule ou un début décalé de 900 s au plus avec même fin peut être rapproché si la ligne était visible au lot précédent, sans interruption, avec slot et ID, une seule fenêtre dans le groupe et un seul candidat. Sinon conserver séparément. Un homonyme sans ID aux mêmes bornes reste indiscernable. Un changement simultané des deux bornes ou un renommage peut surcompter. Ne pas inférer une saison d’un changement de rythme.
- coverage conserve début, dernière réussite et nombre de lots par période. Un écart strictement supérieur à 1 800 s ouvre une nouvelle période. Ce seuil tolère la gigue et ne signale pas chaque relevé manqué. Un seul collecteur et un seul lot par seconde. Les rejoués ou plus anciens sont ignorés sous verrou. Aucune réponse brute conservée.

## Supervision

Dans /admin/tracking, vérifier les deux interrupteurs, le dernier état du cache, la pause partagée, le dernier échec d’écriture depuis le démarrage, les occurrences, slots, lots, bornes observées, silence courant, interruptions closes et taille logique hors WAL. Lecture en thread et en lecture seule. La date d’écriture affichée correspond à l’observation du dernier lot validé. L’état configuré ne prouve pas que le planificateur tourne. Vérifier également l’ordonnanceur. Aucune action réseau depuis ce panneau.

Les 429 conservent le délai maximal partagé. La prise du verrou interprocessus de publication tente six fois avec cinq pauses de 10 ms. En cas d’échec, avertissement générique et maintien en mémoire. La persistance après redémarrage et la propagation interprocessus ne sont alors plus garanties. Une échéance illisible suspend les appels. Surveiller les erreurs de stockage avant toute reprise.
