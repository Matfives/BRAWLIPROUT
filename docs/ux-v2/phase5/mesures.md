# Mesures locales · phase 4 → phase 5

| Scénario | Page | Médiane (ms) | p95 (ms) | Pic Python (Kio) | SQL | Vague ×4 (ms) |
|---|---|---:|---:|---:|---:|---:|
| Vide | /tableau-de-bord | 34.1 → 36.5 | 39.9 → 81.6 | 219 → 217 | 6 | 96.5 → 96.3 |
| Collection | /tableau-de-bord | 40.2 → 37.3 | 45.5 → 43.2 | 239 | 8 | 109.6 → 118.4 |
| Collection | /brawlers | 113.7 → 134.9 | 184.5 → 147.4 | 1128 → 1255 | 3 | — |
| 1000 | /tableau-de-bord | 59.2 → 57.8 | 76.2 → 66.5 | 276 | 8 | 230.8 → 289.2 |
| 1000 | /ranked | 128.0 → 119.6 | 142.8 → 158.9 | 1269 → 1273 | 4 | — |
| 1000 | /modes | 49.9 → 42.0 | 57.5 → 51.2 | 1907 → 160 | 3 | — |
| 1000 | /cartes | 53.3 → 49.3 | 94.5 → 61.7 | 1907 → 496 | 3 | — |
| 10000 | /tableau-de-bord | 106.6 → 89.1 | 127.7 → 99.8 | 276 | 8 | 595.3 → 561.2 |
| 10000 | /ranked | 267.9 → 246.2 | 336.9 → 312.4 | 5740 | 4 | — |
| 10000 | /modes | 286.6 → 183.5 | 427.8 → 230.5 | 18821 → 160 | 3 | — |
| 10000 | /cartes | 310.4 → 266.1 | 349.0 → 299.7 | 18822 → 4207 | 3 | — |
| 50000 | /tableau-de-bord | 140.0 → 139.7 | 161.5 → 174.6 | 276 | 8 | 602.6 → 619.8 |
| 50000 | /ranked | 863.2 → 764.6 | 1008.1 → 882.6 | 29170 → 29462 | 4 | — |
| 50000 | /modes | 1315.6 → 869.3 | 1443.0 → 1077.5 | 94412 → 161 | 3 | — |
| 50000 | /cartes | 1415.9 → 1285.7 | 2362.1 → 1412.7 | 94409 → 21016 | 3 | — |
| 30 membres | /clubs/ABC | 59.5 → 60.4 | 88.8 → 172.2 | 712 → 711 | 13 | 263.7 → 243.5 |

## Poids des pages et des ressources

| Scénario | Page | HTML (o) | SVG | SVG (o) |
|---|---|---:|---:|---:|
| Vide | /tableau-de-bord | 21995 → 22000 | 45 | 6551 → 6556 |
| Collection | /tableau-de-bord | 23607 → 23612 | 45 | 6605 → 6610 |
| Collection | /brawlers | 177752 → 203711 | 133 → 466 | 36471 → 33821 |
| 1000 | /tableau-de-bord | 29681 → 29686 | 48 | 7082 → 7087 |
| 1000 | /ranked | 207354 → 207368 | 23 | 3973 → 3978 |
| 1000 | /modes | 12997 → 13136 | 21 | 3364 → 3369 |
| 1000 | /cartes | 21460 → 21865 | 21 | 3364 → 3369 |
| 10000 | /tableau-de-bord | 29718 → 29723 | 47 | 7014 → 7019 |
| 10000 | /ranked | 208054 → 208068 | 23 | 3973 → 3978 |
| 10000 | /modes | 13046 → 13185 | 21 | 3364 → 3369 |
| 10000 | /cartes | 21549 → 21954 | 21 | 3364 → 3369 |
| 50000 | /tableau-de-bord | 29718 → 29723 | 47 | 7014 → 7019 |
| 50000 | /ranked | 208790 → 208804 | 23 | 3973 → 3978 |
| 50000 | /modes | 13071 → 13210 | 21 | 3364 → 3369 |
| 50000 | /cartes | 21564 → 21969 | 21 | 3364 → 3369 |
| 30 membres | /clubs/ABC | 62981 → 62938 | 22 | 8590 → 8595 |

| Ressources statiques | Phase 4 (o) | Phase 5 (o) |
|---|---:|---:|
| css | 125353 | 129017 |
| js | 34816 | 38214 |

Ressources CSS et JS de premier niveau dans `app/static`, non compressées et normalisées en LF. Chaque route ne charge qu’une partie de ce total. Les colonnes SVG comptent les balises racines et leur taille dans la réponse HTML, y compris les symboles et icônes. Après rendu, le graphique de trophées sur 30 jours contient 88 descendants SVG et entre 14 046 et 14 110 caractères de balisage aux six largeurs.

## Lecture des résultats

- Les valeurs simples sont identiques dans les deux séries. Le tiret indique une mesure non réalisée. Les 16 couples ont produit **zéro accès au transport Supercell** après préparation et préchauffage. Les recherches et changements de densité ne font aucun appel à l’API. Les chargements d’images locales restent possibles.
- **Modes** à 50 000 parties, médiane en baisse de 34 %. La lecture parcourt les JSON au fil de l’eau, sans créer la liste de toutes les parties et sans préparer les comparaisons par brawler ou les dates inutilisées. Le pic d’allocations Python passe de 94 412 à 161 Kio pour ce scénario. La mémoire interne du tri SQLite est exclue. Les cinq cartes distinctes limitent la taille des ensembles de noms.
- **Cartes** à 50 000 parties, médiane en baisse de 9 %, pic Python en baisse de 78 %. Le rapport garde les données réduites nécessaires aux alias et filtres. Les objets JSON ne sont plus tous retenus en mémoire. Les clés des brawlers sont calculées uniquement si un filtre ou une comparaison les exige.
- Le nombre d’instructions SQL ne croît pas avec le volume des archives sur ces parcours. Le club interroge les données des membres par groupe. Aucun aller-retour SQL par brawler observé. La lecture intégrale des grands historiques reste coûteuse sur les cartes et le Classé. Évaluer les temps sur le VPS avant toute décision d’indexation ou de préagrégation. Pas de modification de schéma.
- **Coûts observés** avec 111 brawlers, le HTML augmente de 25 959 octets (+14,6 %) et la médiane de 21,2 ms. Les informations de filtrage et les icônes accessibles ont un coût malgré les symboles partagés. Le p95 augmente notamment sur le tableau vide et le club. Sur les petites séries, une seule requête lente suffit à le déplacer. La médiane du Classé a baissé sans optimisation ciblée de cet agrégat. Ne pas extrapoler ces écarts.
- La vague simultanée de quatre lectures du tableau à 50 000 parties atteint 619,8 ms pour la plus lente. Le surcoût sous concurrence reste à surveiller. Les résultats ne définissent pas une capacité en utilisateurs simultanés.

## Interactions dans Edge

Le test alterne « leon » et le champ vide 20 fois sur 80 cartes et force la mesure de la hauteur après chaque saisie. Les valeurs sont des temps de script et de mise en page, hors affichage à l’écran. Le rendu différé des cartes hors champ par `content-visibility:auto` a ramené la médiane à 1280 px de 28,6 ms à 1,9 ms entre les deux passages de phase 5. Les charges de la machine diffèrent. Aucune cadence d’images sur téléphone physique n’en est déduite.

| Écran (px) | Colonnes | Hauteur première carte compacte / détaillée (px) | Médiane / p95 (ms) |
|---:|---:|---:|---:|
| 320 | 1 | 172 / 305 | 2,9 / 3,1 |
| 390 | 1 | 172 / 290 | 1,9 / 3,7 |
| 768 | 3 | 172 / 320 | 1,9 / 2,9 |
| 1024 | 4 | 172 / 320 | 2,8 / 4,3 |
| 1280 | 4 | 172 / 320 | 1,9 / 2,6 |
| 1920 | 4 | 172 / 290 | 2,2 / 2,9 |

## Protocole reproductible

[Script](bench.py) · [Données phase 4](before.jsonl) · [Données phase 5](after.jsonl)

Windows, CPython 3.14, même environnement virtuel et fixtures FastAPI TestClient, SQLite temporaire par scénario, transport HTTP simulé. Le scénario −1 correspond à un profil vide, 0 à tous les brawlers du catalogue sans match. Les autres profils ont une partie toutes les 15 minutes en remontant depuis l’heure du test, cinq modes et un quart de parties classées. Leurs objets simplifiés comportent uniquement la participation du joueur. Un vrai journal peut être plus volumineux. Le club a 30 membres, 20 compositions, un profil principal suivi avec 1 000 parties, 14 autres membres avec une participation et 15 sans participation. L’initialisation du schéma de club a été ajoutée à la fixture après un premier échec de préparation. Le cas club de la référence a ensuite été rejoué seul.

Par page, deux préchauffages puis 12 GET séquentiels, temps de réponse complet en mémoire, médiane et p95 au rang supérieur (ici le maximum). Les relevés SQL par trace SQLite et le pic `tracemalloc` sont mesurés sur deux requêtes supplémentaires, séparément. La vague utilise quatre threads avec la même session pour le tableau et le club. Les bases, les horloges et les caches sont propres à chaque exécution. Le poste a également servi à la validation, sans isolation du CPU. Aucun temps réseau réel, RSS, stockage VPS, accès concurrent en écriture ou test de débit soutenu.

Exécuter depuis la racine dans un terminal PowerShell de développement. Utiliser un répertoire de référence neuf. Le script ajoute les lignes au fichier de résultats choisi.

```powershell
$root = (Get-Location).Path
$python = "$root\.venv\Scripts\python.exe"
$env:PYTHONPATH = "tests;docs/ux-v2/phase3"
$env:PYTHONUTF8 = "1"
$ref = Join-Path $root ".pytest_cache/bench-$(New-Guid)"
New-Item -ItemType Directory -Path $ref
git archive --format=zip --output="$ref/source.zip" aa68e8b app tests scripts docs/ux-v2/phase3/render.py
& $python -m zipfile -e "$ref/source.zip" $ref
Copy-Item docs/ux-v2/phase5/bench.py $ref
$env:UX_RESULTS = "$ref/before.jsonl"
Push-Location $ref
try { & $python -m pytest -p conftest -q -s bench.py } finally { Pop-Location }
$env:UX_RESULTS = "$ref/after.jsonl"
& $python -m pytest -p conftest -q -s docs/ux-v2/phase5/bench.py
```
