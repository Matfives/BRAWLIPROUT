# Recette sur données fictives

Windows, Python 3.14. Aucun accès Supercell, VPS ou compte réel. Les 73 tests ciblés de test_rotation_history, test_automated_backup, test_map_center et test_admin_v2 ont réussi. Deuxième groupe de 78 tests réussis sur Discord API avec mesures, streaming, collecte automatique et principale, clubs et coach Esport. Les 75 tests unitaires du bot et les 6 tests Node Analytics et Insights ont réussi. Avertissement de dépréciation du client de test Starlette/httpx.

La recette [pytest](../../tests/test_rotation_history.py) emploie de vraies clés age éphémères, sauvegardes scheduled et pre-deploy, ancien et nouveau format, ouverture du WAL, quarantaine, intégrité, révisions et observations, manifeste altéré, échec partiel, absence requise, pression disque via max_page_count, verrou, corruption, contention, rejeu concurrent et sortie brutale d’un processus pendant une transaction. Vérifier les résultats Linux du dernier commit dans la PR. Le workflow [Map Center](../../.github/workflows/map-center.yml) construit les deux images et exécute [la reprise Docker](../../scripts/check_rotation_rollback.py) sur un volume neuf avec réseau désactivé. Les autres workflows couvrent la suite Python générale, Compose, HTTPS, sauvegarde et reprise hors site simulée. Docker est absent du poste local.

## Mesures

Depuis la racine avec PYTHONPATH=. exécuter `python docs/map-center-v1.2.2/bench.py`. Base temporaire, quatorze slots fictifs, un cycle de sept cartes. Mesure des écritures de changement et de la taille après checkpoint. Échantillon de 50 réobservations par palier. Le temps cumulé à 96 lots par jour est extrapolé en ajoutant les répétitions à leur coût moyen. Les bascules espacées créent des périodes de couverture artificielles dans cette mesure accélérée, ce qui majore la place des interruptions. Le temps exclut ouverture de connexion, réseau, compression et transfert.

| Cadence par slot | Jours | Occurrences | Octets | Bascules cumulées (s) | Répétition (ms) | Temps estimé (s) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 24 h | 30 | 420 | 135 168 | 0,074 | 2,830 | 8,14 |
| 24 h | 365 | 5 110 | 1 171 456 | 0,998 | 2,533 | 88,85 |
| 24 h | 1 095 | 15 330 | 3 547 136 | 3,130 | 2,479 | 260,99 |
| 2 h | 30 | 5 040 | 1 200 128 | 0,946 | 2,584 | 7,46 |
| 2 h | 365 | 61 320 | 14 467 072 | 13,514 | 2,613 | 93,62 |
| 2 h | 1 095 | 183 960 | 42 909 696 | 41,725 | 2,897 | 308,20 |

Ces scénarios bornent uniquement la simulation. Réserver en plus le WAL, les index futurs, révisions, copies temporaires, archives locales et lots chiffrés. Mesurer à nouveau sur le stockage cible après autorisation.

## Correction de la procédure avec Discord · PR #84

Sur Windows, syntaxe des blocs Bash vérifiée sans exécuter les instructions VPS. Les 66 tests de test_map_center, test_rotation_history et test_automated_backup ont réussi. Les chemins ont été recoupés avec les guides du dépôt et les unités systemd versionnées. L’état réel de la machine reste à confirmer par Mathis avant toute opération.

Le [test Compose](../../scripts/check_rotation_compose.sh) du workflow Qualification Map Center vérifie le rendu de la configuration complète avec un .env et deux secrets fictifs. Le nom de production sert uniquement à config. Pour la partie dynamique, un projet temporaire distinct utilise les deux images locales de l’application sans planificateur, des réseaux internes et des conteneurs témoins à la place du bot connecté et de Caddy. Le test exige une réponse HTTP 204 du backend depuis le réseau du bot, la stabilité des identifiants des deux témoins et le retour à l’image antérieure. Il ne valide ni une connexion à Discord ni les secrets de production. Les [contrôles de la PR](https://github.com/Matfives/BRAWLIPROUT/pull/84/checks) font foi pour chaque commit.
