# Recette et qualification

## Recette locale

Installer les dépendances dans un environnement Python du worktree. Depuis sa racine, définir PYTHONPATH=. puis lancer `python docs/map-center-v1.2/demo.py`. Ouvrir [Map Center sur le poste local](http://127.0.0.1:8765/map-center). La recette ouvre une archive temporaire, remplit le calendrier de créneaux fictifs et désactive le démarrage des tâches de fond. Arrêter avec Ctrl+C.

Pour régénérer les captures, installer Playwright et Chromium avec `python -m pip install playwright` puis `python -m playwright install chromium`. Utiliser BROWSER_CHANNEL=msedge pour un Edge existant. Lancer `python docs/map-center-v1.2/capture.py` avec PYTHONPATH=. Le navigateur reçoit les réponses de l’application via TestClient et les destinations externes sont bloquées. La recette vérifie le clavier, les onglets, la navigation, le décompte, l’ancienneté, les erreurs JavaScript et l’absence de débordement horizontal.

| Largeur | En cours | À venir | Fiche |
| --- | --- | --- | --- |
| 320 px | [Rotations](captures/rotations-320.png) | [À venir](captures/a-venir-320.png) | [Fiche](captures/fiche-320.png) |
| 375 px | [Rotations](captures/rotations-375.png) | [À venir](captures/a-venir-375.png) | [Fiche](captures/fiche-375.png) |
| 390 px | [Rotations](captures/rotations-390.png) | [À venir](captures/a-venir-390.png) | [Fiche](captures/fiche-390.png) |
| 1440 px | [Rotations](captures/rotations-1440.png) | [À venir](captures/a-venir-1440.png) | [Fiche](captures/fiche-1440.png) |

## Mesures locales

Exécuter `python docs/map-center-v1.2/bench.py` avec PYTHONPATH=. La fixture contient 10 010 parties sur deux joueurs. Chaque mesure comporte 30 répétitions sur Windows avec Python 3.14. Le rendu HTTP inclut les templates et la lecture du cache.

| Opération | Médiane | p95 |
| --- | ---: | ---: |
| Prototype, 7 jours | 0,90 ms | 1,38 ms |
| Prototype, 30 jours | 0,89 ms | 1,17 ms |
| Prototype, 90 jours | 0,93 ms | 1,25 ms |
| Prototype, historique plafonné | 8,40 ms | 9,70 ms |
| Lecture de l’instantané | 0,58 ms | 1,59 ms |
| Rendu des rotations | 6,28 ms | 50,51 ms |
| Rendu de la fiche | 6,15 ms | 10,61 ms |

`EXPLAIN QUERY PLAN` affiche `SEARCH battles USING INDEX sqlite_autoindex_battles_1 (player_tag=? AND battle_key>? AND battle_key<?)`. La requête utilise la plage de clés de l’index du joueur, sans tri temporaire.

## Qualification

Le workflow Map Center qualifie les fixtures, la reprise, les benchmarks, Chromium et le rendu dans une image Docker sans réseau externe. Les workflows de PR Analytics Linux et Validation Docker exécutent la suite Python complète, les vérifications liées à la sauvegarde et à la restauration ainsi que les tests Compose.

Sur Windows, 38 tests ciblés Map Center et collecte automatique, 6 tests JavaScript de non-régression et la recette Edge ont réussi. La qualification Linux et Docker est suivie dans les checks de la pull request.
