# Recette locale du 26 décembre 2026

Branche `feature/rebranding-seo`, Windows, environnement Python du projet. Les essais utilisent des bases temporaires, des comptes de test et des services simulés. Aucune intervention sur un système distant de production, aucun envoi réel.

## Résultat final

**787 réussites, 4 tests ignorés, 0 échec en 310,09 s** sur 791 tests. Un avertissement de dépréciation de Starlette TestClient concernant httpx. Aucune dépendance changée. La suite englobe les comptes et la réinitialisation manuelle corrigée, les permissions et protections CSRF, la collecte, les overlays et sessions, le SEO, la confidentialité et les sauvegardes.

| Test ignoré | Motif sur ce poste |
|---|---|
| `test_offsite_backup.py:173` | Impossible de créer le lien symbolique du scénario de sauvegarde |
| `test_offsite_backup.py:267` | Montage LoadCredential de systemd sous Linux |
| `test_offsite_backup.py:278` | Groupes de lecture pour systemd sous Linux |
| `test_offsite_recovery.py:218` | Impossible de créer le lien symbolique du scénario de reprise |

Les 47 exclusions liées à age ont disparu. Les deux exécutables du paquet WinGet FiloSottile.age étaient présents en version 1.4.0. OpenSSL 3.2.3 est fourni par Git sur le poste testé. Depuis la racine, dans un terminal réservé aux essais, adapter les chemins si nécessaire. Les variables ci-dessous sont locales au processus.

```powershell
$ageDir = Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Packages\FiloSottile.age_Microsoft.Winget.Source_8wekyb3d8bbwe\age'
$env:PATH = "$ageDir;C:\Program Files\Git\usr\bin;$env:PATH"
$env:PYTHONPATH = 'tests;.'
$env:PYTHONUTF8 = '1'
age --version
age-keygen --version
openssl version
.\.venv\Scripts\python.exe -m pytest -q -rs --tb=short tests
```

Quatre contrôles ciblés de copie et reprise ont réussi avant la suite complète. Ils couvrent la copie compressée et ses repères, le chiffrement réel age et la quarantaine indépendante, une ancienne copie sans les nouvelles tables, et la reprise externalisée via un simulateur HTTPS local. Les assertions vérifient la conservation des données métier et la neutralisation des dates de maintenance restaurées. Le stockage distant du propriétaire et la rotation de ses copies restent à vérifier séparément.

## Interface et HTTPS

```powershell
node --test tests/test_analytics_script.cjs
.\.venv\Scripts\python.exe -m pytest -q docs/rebranding/finalisation/preview.py
node docs/rebranding/finalisation/browser.cjs
& 'C:\Program Files\Git\bin\bash.exe' -n scripts/check_docker_https.sh
.\.venv\Scripts\python.exe docs/rebranding/phase3/https_local.py .pytest_cache/caddy2119/caddy.exe
```

- Trois tests Node réussis pour le script de mesure. Une fixture Python hors suite réussie pour le rendu de contrôle avec textes de test, dans le cache pytest ignoré. Le script navigateur utilise Edge et `playwright-core` déjà disponible via NODE_PATH, sans installation dans le projet.
- Douze routes vérifiées à 320, 390 et 1 280 px. Liens légaux dans les pieds de page sauf OBS, case obligatoire à l’inscription, aucune erreur JavaScript, aucune tentative externe ou de chargement du script de mesure. Contrôle du débordement horizontal sur accueil, inscription, mentions et confidentialité. La publication réelle des deux pages reste désactivée.
- Syntaxe Bash correcte. Uvicorn et Caddy 2.11.9 en local avec certificat temporaire, quatre noms simulés, cookies, ressources, 301 anonymes, sitemap conditionnel, accès OBS et état avec jeton, marqueurs dans les journaux et retour arrière. Collecteur hors service pendant cet essai. Utiliser uniquement un binaire Caddy local vérifié, hors Git.

## Reste à valider

Docker et WSL indisponibles ici. Exécuter la CI Linux, les quatre scénarios exclus et la recette Docker Compose HTTPS avant fusion. Aucun essai de l’émission publique des certificats, des DNS, d’un vrai client OBS, de la livraison Resend ou d’une restauration des copies de production. Suivre le [plan progressif](../phase3/deploiement.md) après autorisation.
