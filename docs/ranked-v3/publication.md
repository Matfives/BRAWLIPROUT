# Qualification avant publication · PR 95

**Avis favorable à une activation surveillée derrière le flag**, avec conservation du libellé estimé et de la vue classique. Les deux points à surveiller sont la latence après invalidation du cache et les trous invisibles du journal. Les contrôles sont locaux, sans lecture de production.

## Emblèmes

La vue classique et la V3 appellent le même `rank_info`, le même composant `game_icon` et le même script de chargement. Les deux utilisent les fichiers PNG de `https://cdn.brawlify.com/ranked/regular/{league}.png`. L’ancien test refusait tout trafic externe. Ce blocage explique l’absence du vrai logo dans les captures. Une règle de taille globale à 68 px pouvait aussi dépasser du médaillon mobile. La V3 garde désormais la taille proportionnelle prévue et masque le bouclier pendant le chargement. Une erreur de téléchargement ou un rang sans image rétablit le bouclier.

Les huit PNG ont répondu HTTP 200. Dimensions intrinsèques identiques vérifiées dans Edge sur les deux vues, en pixels.

| Bronze | Argent | Or | Diamant | Mythique | Légendaire | Maîtres | Pro |
|---|---|---|---|---|---|---|---|
| 229 × 242 | 248 × 242 | 248 × 251 | 249 × 242 | 201 × 265 | 311 × 265 | 265 × 277 | 342 × 287 |

Le navigateur de recette autorise uniquement ces huit URL externes, met les réponses en mémoire pendant le test, simule une panne puis vérifie la visibilité du véritable emblème et sa taille sur les six largeurs. Les [captures](README.md) utilisent les pages TestClient et des profils fictifs. Aucun nouvel appel à l’API du jeu.

## BO3 · essai de diversité reproductible

`test_diverse_lobbies` emploie la graine 9503, un joueur suivi, 18 324 tags distincts au total, 120 cartes fictives, 100 choix de brawler et 10 642 trios alliés distincts. Insertion et ordre des équipes mélangés. Les séquences s’enchaînent sans pause spécifique de fin de série. Les durées synthétiques varient de 55 à 153 secondes, les transitions de 8 à 24 secondes. Ces paramètres sont compatibles avec les hypothèses du moteur, inchangé.

| Situation imposée | Résultat observé |
|---|---|
| 6 000 séries indépendantes tirées au hasard | 6 000 scores exacts, aucune fusion observée |
| 1 000 paires de séries avec les mêmes joueurs et permutation de deux choix | 2 000 scores exacts |
| 500 paires complètes de mêmes joueurs, équipes, carte et brawlers, VV puis DD | 1 000 scores exacts |
| 50 paires de BO1 gagnés avec signature et cadence identiques, sans relevé de rang | 50 faux BO3 à 2–0 |
| 1 000 fins de série tronquées à VD | 1 000 groupes non résolus |
| 900 manches centrales absentes laissant un trou temporel | 900 groupes non résolus |
| 100 manches centrales absentes sans trou détectable | 100 faux 2–0 à la place de 2–1 |
| 450 séquences avec résultat inconnu | 450 groupes non résolus |

22 297 manches sur 27 447 regroupées, soit 81,2 % de couverture dans ce scénario. Les proportions de cas sont choisies, y compris les collisions forcées. **Ni la fréquence réelle des répétitions ni la précision réelle des scores ne sont mesurées.** Le test ne modélise pas les habitudes de matchmaking des hauts rangs. Les faux scores montrent pourquoi une grande variété de joueurs ne suffit pas à éliminer le risque de manche absente. La [méthode](methode.md) et les taux séparés restent inchangés.

## Diagnostic ultérieur

Aucune archive réelle autorisée dans le worktree. Pour une qualification ultérieure autorisée, depuis la racine du dépôt, sur une copie SQLite cohérente issue du mécanisme de sauvegarde existant et conservée sur place, avec la configuration de retrait de profils applicable dans l’environnement, exécuter uniquement sur cette copie.

```sh
python -m scripts.ranked_v3_coverage /chemin/vers/copie.sqlite3
```

Le script ne nécessite ni jeton de jeu ni réseau. Il ouvre la base avec `mode=ro` et `query_only`, lit une transaction cohérente et exclut les tags retirés. Il ne crée aucun fichier de résultat. Seuls les nombres globaux de manches, manches regroupées, BO1, BO3, groupes non résolus et le pourcentage de couverture sont imprimés. Une partie vue par deux joueurs suivis compte dans leurs deux historiques. Le résultat est pondéré par le nombre de manches et ne mesure aucune exactitude. Éviter une lecture longue sur une base en activité. Le script est un outil du dépôt, hors image applicative.

## Contrôles de publication

- Fusion locale de `compose.yaml` et `compose.prod.yaml` avec un domaine fictif. Flag absent, à 1 puis à 0, valeurs résolues respectives 0, 1, 0. Le tableau de bord local reste désactivé dans les trois cas. Aucun démarrage des services.
- Les dépendances de routes et les contrôles de retrait restent ceux du site. Les tests couvrent les visiteurs, profils retirés, participants masqués, cache, accès classique, en-têtes no-store et appels Supercell simulés à zéro. Aucune migration SQLite, aucun changement de fréquence de collecte.
- Le test WAL reproduit un accès en cache après stabilisation, le recalcul d’une série quand arrive sa deuxième manche et une invalidation même après écriture d’un autre joueur. La fenêtre de cinq minutes est un maximum de réutilisation, sans garantie de succès du cache. Surveiller la latence à froid et les écritures concurrentes. Pour revenir au rendu classique, suivre les [instructions de désactivation](README.md).
