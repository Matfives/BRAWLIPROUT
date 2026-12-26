# Recette de phase 3

Code applicatif et tests du commit `731cfa6`. Windows, Python 3.14 dans le venv du projet, OpenSSL disponible. Aucune base ni clé réelle, aucun envoi email, aucune sollicitation Supercell. Les essais ne renseignent pas l’état du VPS.

| Vérification | Résultat observé |
|---|---|
| Migration seule, dont variantes GET et HEAD | 6 réussites |
| Migration, SEO, marque, clubs et récapitulatifs | 50 réussites, dont les 6 précédentes |
| Suite complète finale | 768 réussites, 4 ignorés, 0 échec en 164,20 s. Un avertissement de dépréciation Starlette TestClient et httpx |
| Caddy 2.11.9 Windows | Adaptation et validation du Caddyfile à quatre hôtes et de la configuration de reprise sans alias |
| Caddy et Uvicorn sur boucle locale | TLS vérifié pour quatre noms, coexistence, bascule 301, activation du sitemap, retour à brawliprout.fr. Quatre étapes réussies |
| Git Bash | `bash -n scripts/check_docker_https.sh` réussi. Les extraits Bash et PowerShell du plan sont analysés syntaxiquement, sans opération distante |

Les totaux se recouvrent. Deux tests de liens symboliques indisponibles sur ce poste et deux contrôles propres à systemd (LoadCredential et groupes Linux) sont ignorés dans `test_offsite_backup.py` et `test_offsite_recovery.py`. Les liens **physiques** du test de sauvegarde Clubs ont nécessité l’exécution sur des fichiers temporaires hors du bac à sable Windows. Aucun contrôle du produit n’a été assoupli.

## Rejouer depuis la racine

PowerShell avec environnement de développement existant, Git pour Windows et un exécutable [Caddy officiel](https://github.com/caddyserver/caddy/releases/tag/v2.11.9) contrôlé. L’archive Windows amd64 utilisée localement avait pour SHA-256 `ad93112d335ee687100c4c9f11bced16ca590377976b7fe7883882b9e797e472`. Aucun binaire ajouté au dépôt.

```powershell
$env:PATH = "C:\Program Files\Git\usr\bin;$env:PATH"
$env:PYTHONPATH = 'tests;.'
$env:PYTHONUTF8 = '1'
$python = '.\.venv\Scripts\python.exe'
& $python -m pytest -q tests/test_domain_migration.py tests/test_seo.py tests/test_brand.py tests/test_clubs.py tests/test_weekly.py --tb=short
if ($LASTEXITCODE) { throw 'Recette ciblée en échec' }
& $python -m pytest -q -rs --tb=short tests
if ($LASTEXITCODE) { throw 'Suite en échec' }
$caddy = Read-Host 'Chemin absolu du binaire Caddy vérifié'
& $python docs/rebranding/phase3/https_local.py $caddy
if ($LASTEXITCODE) { throw 'Recette TLS en échec' }
& 'C:\Program Files\Git\bin\bash.exe' -n scripts/check_docker_https.sh
if ($LASTEXITCODE) { throw 'Syntaxe Bash invalide' }
```

- [Tests FastAPI](../../../tests/test_domain_migration.py) sur clients simulés. Les huit entrées anonymes, les filtres publics de jeu, les paramètres refusés, les exceptions privées, l’isolation des cookies entre origines, le CSRF et la conservation du collecteur sont vérifiés. Inscription commencée sur l’ancien hôte puis vérifiée après bascule, récupération du mot de passe, connexion sur le nouveau domaine, paramètres et suppression d’un compte fictif. Horloge de test avancée de 60 s entre demandes, transport email fictif.
- Deux comptes fictifs créent chacun une source depuis une origine différente. Le premier jeton reste utilisable après bascule. Lecture des deux côtés, refus sans autorisation, contrôle des en-têtes et de la révocation sans fuite du jeton dans le contenu. Aucun appel de jeu observé. La suite existante couvre les métadonnées sociales, les fiches noindex, les archives, le schéma, la sauvegarde et la reprise.
- [Recette TLS](https_local.py) dans un processus neuf. Le script adapte en mémoire les ports, la liaison locale, le serveur amont et les options de test de Caddy. Une autorité éphémère non installée signe les certificats. Les clients se connectent uniquement à 127.0.0.1 avec SNI et validation de chaîne. Les quatre noms sont simulés, le transport TLS et le reverse proxy sont réels. Uvicorn sans journal d’accès et sans démarrage des tâches de fond. Les réglages de bascule sont simulés dans le processus. Un même Bearer fictif traverse le proxy à chaque étape. 404 sans droit, 403 en clair pour les sources et POST, 308 de transport pour l’accueil HTTP, statiques directs, cookie sécurisé, canoniques, 301, robots et XML vérifiés. La partie témoin demeure et ni le Bearer ni le titre témoin n’apparaissent dans le journal Caddy. Un premier scénario trop répétitif a atteint le 429 attendu après 30 refus. Les requêtes négatives redondantes ont été réduites.
- [Contrôle Compose](../../../scripts/check_docker_https.sh) adapté aux quatre noms locaux. Le témoin doit rester accessible par chaque origine, avec une seule app, des logs exempts des marqueurs, des cookies et quotas valides, des certificats et volumes conservés après recréation. Le contrôle utilise les ports dynamiques isolés existants.

## Encore à confirmer

Docker indisponible sur ce poste. Pas d’exécution des conteneurs, du réseau Compose, de systemd, de la chaîne Linux age et de la reprise du VPS. Les trois jobs de la CI doivent les confirmer sur PR. Pas de client OBS réel ni de certificat public ACME, de résolution réelle vérifiée, de test sur comptes réels, de contrôle de boîte mail, de stockage distant, de Google ou de l’infrastructure de production. Les mesures de persistance sur redémarrage réel et la vérification d’une source existante restent des conditions de la recette manuelle.
