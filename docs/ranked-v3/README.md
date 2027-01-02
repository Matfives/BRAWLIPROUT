# Ranked V3

La page conserve le cadre de navigation, la typographie, les couleurs du Classé, le graphique ELO et les portraits de BSTracker. Le joueur peut passer du bilan aux performances, aux matchups, aux compositions et au journal par des liens partageables. Le dernier rang connu et son record restent globaux. Le reste du bilan suit la sélection. La vue classique conserve le journal par manche, les tris, les cartes et les coéquipiers.

[Qualification avant publication et diagnostic](publication.md) · [Audit initial et sources](audit.md) · [Reconstitution, statistiques et limites](methode.md) · [Tests et benchmarks](validation.md)

## Captures sur données fictives

| Rubrique | Ordinateur | Mobile |
|---|---|---|
| Vue d’ensemble | [1 440 px](captures/overview-1440.jpg) | [390 px](captures/overview-390.jpg) |
| Performances | [1 440 px](captures/performance-1440.jpg) | [390 px](captures/performance-390.jpg) |
| Matchups | [1 440 px](captures/matchups-1440.jpg) | [390 px](captures/matchups-390.jpg) |
| Compositions | [1 440 px](captures/teams-1440.jpg) | [390 px](captures/teams-390.jpg) |
| Historique déplié | [1 440 px](captures/history-1440.jpg) | [390 px](captures/history-390.jpg) |
| Petit échantillon | [1 440 px](captures/sparse-1440.jpg) | [390 px](captures/sparse-390.jpg) |
| Archive vide | [1 440 px](captures/empty-1440.jpg) | [390 px](captures/empty-390.jpg) |

## Activation et retour arrière

L’option `BRAWL_RANKED_V3_ENABLED` vaut **0 par défaut**. Pour une instance de test isolée, mettre `BRAWL_RANKED_V3_ENABLED=1` dans son environnement, puis relancer le processus. Sous Compose, utiliser le fichier d’environnement de ce projet de test et recréer son service app après construction de la branche. Vérifier la seule clé avec `docker compose config --no-env-resolution | grep BRAWL_RANKED_V3_ENABLED`. Le serveur lit l’environnement en priorité puis le fichier local, comme Community Meta.

Vérifier `/ranked` avec un profil principal et `/joueurs/TAG/ranked` avec un profil public autorisé. `/local/ranked` reste soumis à sa configuration habituelle. Ajouter `?view=classic` pour comparer les rendus. Les liens contenant un coéquipier ouvrent aussi le rapport classique. Repasser l’option à 0 et relancer ou recréer le processus de test pour revenir à la version précédente. Aucune opération sur la base ou les sauvegardes. Aucun déploiement ni activation en production dans cette branche.

## Architecture et fichiers

- `app/config.py`, `.env.example` et `compose.yaml` transmettent l’option. `app/main.py` conserve les dépendances des trois routes, le blocage des profils retirés, la politique no-store et l’exécution du calcul hors boucle asynchrone.
- `app/ranked_v3/archive.py` ouvre SQLite en lecture seule et en transaction. Il charge les instantanés du joueur et parcourt son journal dans l’ordre des dates. Le traitement ne charge pas tous les JSON simultanément. Il ne consulte aucun autre profil. Une composition contenant un tag retiré ne peut être rendue comme équipe complète.
- `series.py` normalise les participants et infère les séries. `analysis.py` propose des fonctions indépendantes pour les indicateurs, les matchups et les compositions. `report.py` construit les choix, la période, le graphique et la page demandée. Les routes n’ajoutent aucun appel Supercell. Le pseudo vient du cache local quand il existe.
- `app/templates/ranked_v3*.html` utilise les composants existants, les images locales et l’emblème de rang déjà utilisé par le site. En cas d’indisponibilité du CDN, un bouclier local et le libellé du rang restent affichés. `ranked.html` maintient le passage vers la vue classique. Les feuilles et scripts propres à la V3 sont limités à `app/static/ranked-v3.*`. Le catalogue global est inchangé.
- `tests/conftest.py` isole l’option. `tests/test_ranked_v3.py` vérifie le moteur et les pages. Le présent dossier contient le protocole de recette, les captures et les mesures.

## Exploitation et risques

Le cache LRU en mémoire conserve au plus trois instantanés par processus avec les options et le bilan global. Sa clé inclut le chemin, le tag, la liste des retraits, les métadonnées du fichier et de son WAL et une tranche de cinq minutes. Les tags des adversaires ne sont pas conservés dans les manches du cache. Les filtres et classements spécifiques sont calculés à la demande. Les écritures sans rapport avec le joueur peuvent invalider le cache. Une restauration préservant taille, dates et identifiant de fichier peut différer son invalidation. Redémarrer après restauration pour forcer le recalcul historique immédiat. Ce recalcul est déterministe et sans écriture métier.

Le coût du premier accès et la mémoire croissent avec l’historique. La première lecture parcourt aussi les entrées hors Classé pour repérer les interruptions. Avant une ouverture large, mesurer la fréquence réelle des invalidations, la concurrence et les jeux de compositions très variés. Le prochain gain possible serait un cache incrémental par joueur, à comparer au coût d’une invalidation plus complexe.

Priorités suivantes · confronter les résultats à un corpus annoté et autorisé, vérifier les durées, les règles de lobby mixte et les égalités, puis exploiter un identifiant officiel s’il devient disponible. Aucune migration, aucune modification du collecteur, aucun changement des fonctions Esport, Coach ou Draft.
