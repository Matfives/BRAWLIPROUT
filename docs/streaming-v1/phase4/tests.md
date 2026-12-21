# Journal de validation

Code applicatif `4336d74` sur `feature/streaming-overlays-v1`. Référence initiale `9f7ac8d`. Bases, sessions, adresses et identités de test isolées. Aucun accès Supercell, OVH ou au stockage externe réel.

| Périmètre | Résultat |
|---|---|
| Streaming, moteur, accès, proxy et premières régressions | 55 réussis en 85,99 s |
| Fichier final `tests/test_stream_release.py`, incluant la reprise des phases 1 et 2 et la sonde HTTPS | 10 réussis en 19,02 s, dont cinq déjà inclus ci-dessus |
| Suite complète Windows | **741 réussis, 4 ignorés, 0 échec**, 380,21 s |
| Horloge et API simulées | 5 tests, 15 scénarios réussis |
| SQLite et charge réelle locale | 4 tests réussis, dont 3 tailles de base |
| Lecteurs sur instantané | 1 test réussi, 5 effectifs, points de contrôle à 2, 4 et 8 h |
| Edge phase 1 | 96 combinaisons, signature, images indisponibles, animation, perte réseau, reprise et révocation |
| Edge phase 2 | Six largeurs, raccourcis, bilan et événements. FastAPI avec création du lien, démarrage, prolongation, objectif, reset, fin, deux bilans et révocation |
| Edge phase 3 | Studio et pilotage à 320, 390, 768, 1 280, 1 440 et 1 920 px. Aucun débordement horizontal constaté. Places, pagination, confirmations et séparation des droits contrôlées |
| Parcours intégré | Visiteur, inscription, courriel fictif et code, activation explicite du profil principal, émission d’un lien, live, modification d’objectif et bilan. Trois clients Edge isolés pour l’ouverture, la supervision et la coupure globale. Le refus 403 après la coupure est attendu |
| OBS Studio réel | Trois sources en parallèle, scène rouverte, coupure et reprise. Voir [conditions et réserves](obs.md) |
| HTTPS | Test local du middleware, de la base de test et de la réponse Bearer. Syntaxe Bash contrôlée. Exécution Docker/Caddy à confirmer en CI |

Les résultats se recouvrent. Les bancs de charge restent hors de la suite Python courante. Celle-ci couvre aussi comptes et authentification, suivi, profils, trophées et prestige, Classé, clubs, récapitulatifs, administration, UX V2 et sauvegardes. Un avertissement de dépréciation du couple Starlette TestClient et httpx demeure.

Le premier lancement ciblé a rencontré une adresse cliente de test non valide pour l’inscription et les restrictions Windows sur les liens physiques. Le scénario utilise désormais une adresse de documentation et les tests ont été rejoués hors du bac à sable. Les quatre tests restant ignorés sont les liens symboliques dans `test_offsite_backup.py` et `test_offsite_recovery.py` et les deux contrôles systemd de montage des credentials et groupes de lecture. WSL non installé et Docker indisponible sur ce poste. Les jobs Linux de la CI restent nécessaires.

## Reproduire depuis la racine

Utiliser le venv du projet avec `requirements-dev.txt`, OpenSSL, age et age-keygen accessibles dans le PATH. Pour les captures, Edge avec `playwright-core` disponible dans le chemin de résolution de Node. Aucun paquet ajouté en production.

```powershell
$python = '.\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
New-Item -ItemType Directory -Force .pytest_cache | Out-Null
$env:STUDIO_CAPTURE = '1'
& $python -m pytest -q tests/test_stream_release.py tests/test_stream_multi.py tests/test_streaming.py tests/test_stream_engine.py tests/test_proxy_network.py
Remove-Item Env:STUDIO_CAPTURE
$env:STUDIO_OUT = '.pytest_cache/release-phase1'
$env:STUDIO_PHASE2_OUT = '.pytest_cache/release-phase2'
$env:STUDIO_PHASE3_OUT = '.pytest_cache/release-phase3'
foreach ($script in 'phase1/browser','phase2/browser','phase2/live_ui','phase3/browser','phase3/live_ui') {
    node "docs/streaming-v1/$script.cjs"
    if ($LASTEXITCODE) { throw $script }
}
& $python -m pytest -q -rs --tb=short tests
$env:PYTHONPATH = 'tests;.'
foreach ($bench in 'simulation','disk','readers') {
    & $python -m pytest -q --tb=short "docs/streaming-v1/phase4/$bench.py"
    if ($LASTEXITCODE) { throw $bench }
}
```

Les bancs produisent les agrégats `clock-*.json`, `db-*.json`, `wall.json` et `readers.json` sous `.pytest_cache`. Le scénario de lecteurs traite plus d’un million de requêtes et peut être long. Aucune attente réelle de huit heures pour l’expiration. Voir [méthode et valeurs](performances.md). Les captures de la phase 4 ont été sélectionnées dans les trois sorties Edge.

Sur une machine de test Linux avec Docker et Compose, lancer `bash scripts/check_docker_https.sh` puis suivre les jobs du workflow [Validation Docker de la bêta](../../../.github/workflows/docker-beta.yml). Utiliser un hôte isolé adapté aux exercices systemd. Ne jamais lancer ces exercices sur le VPS de production.
