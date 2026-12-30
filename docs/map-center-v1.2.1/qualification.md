# Recette hors ligne

## Mesures cumulées

Exécuter `python docs/map-center-v1.2.1/bench.py` depuis la racine. Mesures sur ce poste Windows, Python 3.14, base SQLite temporaire en WAL avec synchronous FULL. Chaque journée fictive comporte 14 emplacements à durée de 24 h, un cycle de sept cartes et 96 observations espacées de 900 s. Les 14 emplacements sont une hypothèse de charge, sans déduction de stabilité du relevé de Mathis.

| Durée | Lots | Occurrences | Octets du fichier | Temps écoulé | Temps CPU | Détection pour 14 slots |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 30 jours | 2 880 | 420 | 57 344 | 7,509 s | 1,984 s | 1,644 ms |
| 365 jours | 35 040 | 5 110 | 479 232 | 94,671 s | 24,406 s | 2,937 ms |
| 1 095 jours | 105 120 | 15 330 | 1 388 544 | 295,587 s | 76,422 s | 3,780 ms |

Taille après point de contrôle et troncature du WAL. Les 1 471 680 lignes d’entrée simulées sur trois ans coûtent en moyenne 2,81 ms par lot, synchronisation locale comprise. Détection mesurée sur 20 passages par palier, avant l’ajout de la vérification d’une annonce déjà reçue. Aucune attente réelle entre deux lots. Ces mesures n’incluent ni réseau ni chiffrement ni snapshots de sauvegarde. Les corrections, interruptions et événements rapides augmenteront le volume. Un emplacement renouvelé toutes les deux heures peut à lui seul générer douze fois plus d’occurrences qu’un quotidien. Réserver séparément le pic WAL et les copies de sauvegarde. Refaire la mesure sur l’environnement retenu avant activation.

## Vérifications

- Recette Playwright et Edge sans fenêtre, via TestClient. Les destinations externes sont bloquées. Largeurs de 320, 375, 390 et 1 440 px, absence de débordement horizontal, images chargées, tri et filtre, onglets au clavier, expiration, changement d’état, absence d’annonce, ancienneté, fiche, zoom, Échap et retour avec filtre. Pour reproduire, définir PYTHONPATH avec la racine et MAP_CENTER_CAPTURE_DIR vers un dossier temporaire puis lancer `python docs/map-center-v1.2/capture.py`. Utiliser BROWSER_CHANNEL=msedge si nécessaire.
- `node --check app/static/map-center.js` et six tests réussis avec `node --test tests/test_insights.cjs tests/test_analytics_script.cjs`.
- Laboratoire fictif, 12 tests dans `docs/map-center-v1.2.1/test_lab.py`. Contrôles de corrections, doublons et reprises concurrentes, fenêtre chevauchante, événements spéciaux, saison, durée, changement de mode, données manquantes, interruption longue, disque plein et protection contre une annonce déjà connue. Le test prospectif obtient une abstention, trois correspondances et une erreur volontaire, puis suspend les estimations. Ce scénario ne mesure aucune précision réelle.
- Bot Discord hors ligne, 75 tests unitaires réussis. L’environnement distinct utilise les dépendances de qualification existantes et psutil pour les mesures. Aucun envoi vers Discord.
- Les workflows de la PR exécutent aussi la qualification Map Center sous Linux, Chromium, la suite Python générale, Docker et les contrôles de sauvegarde et restauration. Consulter les résultats du dernier commit sur [la PR #83](https://github.com/Matfives/BRAWLIPROUT/pull/83/checks).

### Tests Python ciblés

Résultat local final sur Windows, **144 tests réussis**, aucun ignoré. Exécuter dans un environnement de développement avec les dépendances de qualification Discord et BSTRACKER_BENCH=1 pour inclure les cas de charge.

```sh
python -m pytest -q tests/test_map_center.py tests/test_auto_collect.py tests/test_primary_collect.py tests/test_admin_v2.py tests/test_clubs.py tests/test_stream_engine.py tests/test_stream_multi.py docs/map-center-v1.2.1/test_lab.py tests/test_discord_api.py tests/test_esport_coach.py
```

Les cas Supercell utilisent des transports simulés. Ils couvrent la propagation du 429 entre les routes, les deux formats de Retry-After, la priorité des joueurs, les interruptions brutales, le budget, l’isolation des comptes et la lecture publique sans appel externe. Une alerte de dépréciation Starlette concerne TestClient avec httpx.
