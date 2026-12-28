# Revue de livraison Product UX V2.1

Procédure à exécuter uniquement après autorisation de chaque étape. Aucun serveur inspecté. Le dépôt décrit la cible, pas l’état actuel de production.

## Base contrôlée

Le fetch autorisé place `origin/main` à `ef8747c` et `origin/dev` à `a5d3ebb`. La chaîne des ancêtres est dev distant → main distant → `41622a0` → `24bcdd3` (correction graphique). Le dernier commit documentaire se vérifie avec `git rev-parse HEAD`. Les branches locales main et dev sont en retard de 2 et 66 commits. Aucune branche UX distante observée.

- De dev vers main, quatre commits propres à main dans le graphe (`3c277aa`, `70d686b`, `b7d5f78`, `ef8747c`). Huit fichiers différents. La PR 65 applique la rotation json-file 3 × 10m à app et Caddy et distingue désormais la cible système de 30 jours de la durée variable des logs Docker. Six fichiers de préparation dans `docs/rebranding/finalisation`. Aucun de ces huit fichiers ne change dans la livraison UX.
- Depuis main, `9ed825e` retraits et OBS, `d516b31` mesures et pagination, `198fda5` navigation, `a683242` analyses, `6b77ae2` recette, `c1178a3` tracés, `323e409` finitions, `41622a0` documentation, `24bcdd3` distinction des taux. Aucune divergence de contenu à résoudre au fetch. Réexaminer toute évolution de base.
- Aucun changement des définitions de routes supprimant un chemin existant détecté. Vérifier les anciens liens publics, personnels et OBS sur les domaines encore configurés. Le refus des profils retirés est volontaire.
- Aucune migration SQL supplémentaire dans le diff UX. Schéma de sauvegarde, scripts et configuration Docker identiques à main. Conserver les initialisations existantes. Si la version installée diffère de la base revue, arrêter et examiner le différentiel réel, notamment les éventuelles migrations intermédiaires.
- Les retraits sont vérifiés en lecture, y compris partenaires, favoris, clubs, récapitulatifs et Studio. Le changement de profil revalide la session, l’ancien profil et les conséquences de la diffusion sous transaction, puis déconnecte les accès concernés. Voir les [tests de régression](../../tests/test_product_v2.py). Les contrôles portent aussi sur les sessions, l’authentification, les anciens comptes, la pagination par 20 après filtrage, les dates de référence et le dernier succès de collecte.
- Recherche locale de signatures de clés, jetons, secrets littéraux et fichiers sensibles sur l’index. Aucun secret avéré. Les correspondances examinées concernaient des exemples, des tests ou des appels de fonctions. Ce contrôle ne certifie ni l’historique Git ni les fichiers hors dépôt. Les captures ne sont pas dans le contexte Docker, limité à app et requirements.txt pour les sources copiées.
- La correction remplace la convention des mini-courbes de taux décrite dans la [recette initiale](README.md). Sans décision, le taux reste indisponible. Les totaux prolongés ne sont pas des mesures. Le nombre de parties concerne les archives uniquement.

## Résultats sur le code 24bcdd3

Python sous Windows, 798 réussites, quatre cas ignorés (tests/test_offsite_backup.py lignes 173, 267 et 278, tests/test_offsite_recovery.py ligne 218), un avertissement Starlette/httpx. Node, six tests réussis. Edge, deux origines simulées, 18 exports de récapitulatifs et contrôle des taux discontinus et du bandeau de couverture à 320, 390, 430, 768, 1280 et 1920 px. Aucun accès aux données de production. Docker et WSL indisponibles ici.

## Mesures locales

[Protocole existant](../ux-v2/phase5/bench.py), FastAPI et SQLite temporaires, 12 requêtes après deux échauffements par cas, autres tests en parallèle. Médiane / p95 en ms, p95 égal au maximum de ce petit échantillon. Aucune requête externe. Ces chiffres ne prédisent pas la charge du serveur.

| Page | 10 000 parties | 50 000 parties | Requêtes SQL à 50 000 |
|---|---:|---:|---:|
| Tableau de bord | 77,8 / 102,0 | 125,6 / 159,0 | 10 |
| Classé | 197,6 / 232,8 | 786,5 / 903,0 | 4 |
| Modes | 181,6 / 220,3 | 791,2 / 861,0 | 3 |
| Cartes | 262,8 / 309,4 | 1 131,2 / 1 250,4 | 3 |

Le Classé atteint environ 29 296 Kio d’allocations Python mesurées et les cartes 21 018 Kio. Les agrégations restent sensibles au volume même avec un journal paginé. Surveiller les temps de réponse et la mémoire du worker unique.

## Intégration future sous PowerShell

Ne pas exécuter ces blocs en chaîne. Ils supposent des PR fusionnées avec un commit de fusion conservant l’ascendance, après revue et CI. Utiliser l’interface GitHub pour ouvrir les liens indiqués. Pas besoin de gh. Garder la même session PowerShell. Aucune mise à jour des autres worktrees.

~~~powershell
Set-Location -LiteralPath 'C:\Users\mathp\Documents\ChatGPT\bstracker-product-ux-v2'
$ErrorActionPreference = 'Stop'
function Invoke-BstGit {
  & git @args
  if ($LASTEXITCODE -ne 0) { throw "Échec Git : $args" }
}
if ((Invoke-BstGit branch --show-current) -ne 'feature/product-ux-v2') { throw 'Branche inattendue' }
if (Invoke-BstGit status --porcelain) { throw 'Travail local à préserver' }
$ux = Invoke-BstGit rev-parse HEAD
$approved = Read-Host 'SHA complet UX validé dans le rapport'
if ($ux -ne $approved) { throw 'Révision UX différente' }
Invoke-BstGit fetch origin
$base = Invoke-BstGit rev-parse origin/main
if ($base -ne 'ef8747c607c699d2d58796596b8a38969afbd201') { throw 'Relire main' }
if ((Invoke-BstGit rev-parse origin/dev) -ne 'a5d3ebb49cc3f2fbba6070c3bd0dcf1d68b85db7') { throw 'Relire dev' }
Invoke-BstGit merge-base --is-ancestor origin/dev origin/main
Invoke-BstGit merge-base --is-ancestor origin/main HEAD
Invoke-BstGit diff --check origin/main HEAD
Invoke-BstGit diff --stat origin/dev origin/main
Invoke-BstGit log --oneline origin/main..HEAD
~~~

1. [PR de synchronisation main vers dev](https://github.com/Matfives/BRAWLIPROUT/compare/dev...main). Faire approuver explicitement le contenu de la PR 65 pour dev. Après fusion et accord de publication de la branche UX uniquement, vérifier l’égalité des arbres.

~~~powershell
Invoke-BstGit fetch origin
if ((Invoke-BstGit rev-parse origin/main) -ne $base) { throw 'Main a évolué' }
Invoke-BstGit merge-base --is-ancestor $base origin/dev
Invoke-BstGit diff --exit-code $base origin/dev
if (Invoke-BstGit branch -r --list origin/feature/product-ux-v2) { throw 'Branche distante déjà présente' }
Invoke-BstGit push origin "$($ux):refs/heads/feature/product-ux-v2"
~~~

2. [PR UX vers dev](https://github.com/Matfives/BRAWLIPROUT/compare/dev...feature/product-ux-v2). Attendre les tests Linux et Docker. Après fusion, vérifier que dev contient exactement l’arbre validé.

~~~powershell
Invoke-BstGit fetch origin
if ((Invoke-BstGit rev-parse origin/main) -ne $base) { throw 'Nouvelle revue requise' }
Invoke-BstGit merge-base --is-ancestor $ux origin/dev
Invoke-BstGit diff --exit-code $ux origin/dev
Invoke-BstGit diff --check origin/main origin/dev
Invoke-BstGit diff --stat origin/main origin/dev
~~~

3. [PR dev vers main](https://github.com/Matfives/BRAWLIPROUT/compare/main...dev) uniquement après validation explicite de la livraison. Après revue, CI et fusion autorisée, figer le SHA de livraison.

~~~powershell
Invoke-BstGit fetch origin
Invoke-BstGit merge-base --is-ancestor $ux origin/main
Invoke-BstGit diff --exit-code $ux origin/main
$release = Invoke-BstGit rev-parse origin/main
$release
~~~

## Qualification Linux préalable

Sur une VM Ubuntu 24.04 de test jetable, hors production, sans secrets ni volumes réels, lancer depuis la racine du candidat avec Docker Compose, systemd, age et Python venv disponibles. La [CI existante](../../.github/workflows/docker-beta.yml) inclut aussi le test de reprise après perte du VPS et le simulateur S3. Exiger les trois jobs sur PR, le job Docker principal ne tourne pas en déclenchement manuel.

~~~bash
set -euo pipefail
python3 -m venv /tmp/bst-ux-qualification
/tmp/bst-ux-qualification/bin/python -m pip install -r requirements-dev.txt
/tmp/bst-ux-qualification/bin/python -m pytest -q -rs tests/test_offsite_backup.py tests/test_offsite_recovery.py
python3 -m scripts.check_backup_systemd
python3 -u scripts/check_docker_beta.py
bash scripts/check_docker_https.sh
sudo python3 -u -m scripts.check_docker_beta --managed-backup --test-systemd --test-age
~~~

Vérifier que les quatre cas ignorés sur Windows ont réellement tourné, y compris les liens symboliques, LoadCredential et les groupes de lecture. En cas d’échec ou d’omission, bloquer la livraison.

## Fenêtre de production future, sous Bash

Réservée à l’exploitant après accord distinct. Suivre la [procédure d’exploitation existante](../rebranding/finalisation/mise-en-service.md) pour les montages et les compteurs. Ne pas rejouer le changement de domaine, les éditions du fichier d’environnement ou l’activation de pages juridiques. Traiter séparément les préalables encore ouverts du [registre](../rebranding/finalisation/exploitation.md). Ne jamais afficher la configuration complète ou copier les journaux privés dans Git.

### 1. Contrôles et sauvegarde avant toute mise à jour

Exiger une fenêtre sans diffusion ni nouveau live et une seule instance de collecte. Conserver une copie privée protégée de la configuration courante selon la procédure existante. Les blocs supposent que le serveur est déjà sur la base de la PR 65 et que cette version est bien celle du conteneur en service. Vérifier ce dernier point avec le registre de livraison et l’ID d’image. Une autre base, y compris `70d686b`, impose une revue distincte. Ne pas forcer la suite.

~~~bash
set -euo pipefail
umask 077
cd /home/ubuntu/BRAWLIPROUT
base=ef8747c607c699d2d58796596b8a38969afbd201
read -rp 'SHA complet de main approuvé après CI : ' release
[[ $release =~ ^[0-9a-f]{40}$ ]]
test "$(git branch --show-current)" = main
test "$(git rev-parse HEAD)" = "$base"
test -z "$(git status --porcelain)"
git fetch origin
test "$(git rev-parse origin/main)" = "$release"
git merge-base --is-ancestor "$base" "$release"
git diff --exit-code "$base" "$release" -- compose.yaml compose.prod.yaml Caddyfile Dockerfile .dockerignore scripts app/sqlite_backup.py
prod() { sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"; }
mounts() { sudo docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Destination .Name}}{{end}}{{end}}' "$1" | sort; }
guard() {
  test "$(prod ps -q app | wc -l)" -eq 1
  test "$(prod ps -q caddy | wc -l)" -eq 1
  test "$(mounts "$(prod ps -q app)")" = '/data brawliprout-prod_data'
  test "$(mounts "$(prod ps -q caddy)")" = "$(printf '/config brawliprout-prod_caddy-config\n/data brawliprout-prod_caddy-data')"
}
stats() { prod exec -T app python - /data/battles.sqlite3 < docs/rebranding/finalisation/compteurs.py; }
prod config --quiet
guard
stats
sudo cmp app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
df -h /var/lib/docker /var/backups/brawliprout
old=$(prod ps -q app)
proxy=$(prod ps -q caddy)
image=$(sudo docker inspect -f '{{.Image}}' "$old")
printf 'Image de départ %s\n' "$image"
cadence=$(prod exec -T app printenv BRAWL_COLLECT_INTERVAL_SECONDS)
test "$(prod exec -T app printenv BRAWL_UMAMI_ENABLED)" = 0
prod config --format json | python3 -c '
import json,sys
m=json.load(sys.stdin)
a=m["services"]["app"]["environment"]
expected=dict(BRAWL_DB_PATH="/data/battles.sqlite3",BRAWL_SECURE_COOKIES="1",BRAWL_LOCAL_DASHBOARD_ENABLED="0",BRAWL_UX_V2="1",BRAWL_UMAMI_ENABLED="0",BRAWL_COLLECT_INTERVAL_SECONDS=sys.argv[1])
if any(a.get(k)!=v for k,v in expected.items()): sys.exit("Configuration non conforme")
if m["name"]!="brawliprout-prod" or set(m["services"])!={"app","caddy"}: sys.exit("Projet inattendu")
for k in ("data","caddy-data","caddy-config"):
 if m["volumes"][k]["name"]!="brawliprout-prod_"+k: sys.exit("Volume inattendu")
' "$cadence"
~~~

Comparer aussi l’état actif et les réglages approuvés hors écran partagé, notamment les retraits, domaines, indicateurs légaux, cookies et secrets. Si l’espace, l’image, les compteurs ou la configuration diffèrent, arrêter. Déclencher le service installé et vérifier un lot **nouveau**.

~~~bash
start=$(date +%s)
sudo systemctl start brawliprout-backup@pre-deploy.service
test "$(sudo systemctl show -p Result --value brawliprout-backup@pre-deploy.service)" = success
sudo journalctl -u brawliprout-backup@pre-deploy.service -n 12 --no-pager
sudo bash -eu -c '
cd /var/backups/brawliprout/encrypted/pre-deploy
mapfile -t lots < <(find . -mindepth 2 -maxdepth 2 -type f -name "*.age.sha256" -newermt "@$1")
test "${#lots[@]}" = 1
cd "$(dirname "${lots[0]}")"
sha256sum --check --strict "$(basename "${lots[0]}")"
pwd
' _ "$start"
~~~

Transférer uniquement le lot chiffré et son empreinte vers le coffre privé autorisé selon [Sauvegardes chiffrées](../sauvegardes-chiffrees.md). Sur le poste de confiance, variables de chemins privés initialisées selon ce guide, hors dépôt et sans clé sur le serveur, faire valider par l’exploitant le dernier lot avant de poursuivre.

~~~powershell
$ageArchive = Read-Host 'Chemin du nouveau fichier .sqlite3.gz.age'
$ageIdentity = Read-Host 'Chemin de la clé age du coffre'
$recoveryOutput = Read-Host 'Dossier privé de quarantaine'
py -m scripts.brawliprout_backup recover $ageArchive --identity $ageIdentity --output $recoveryOutput
if ($LASTEXITCODE -ne 0) { throw 'Reprise invalide' }
py docs/rebranding/finalisation/compteurs.py (Read-Host 'Copie .sqlite3.gz issue de recover')
if ($LASTEXITCODE -ne 0) { throw 'Compteurs invalides' }
~~~

Exiger empreinte, déchiffrement, gzip, schéma, integrity_check et foreign_key_check valides. Comparer les compteurs agrégés, en tenant compte des accès neutralisés en quarantaine. Cette copie ne doit jamais remplacer directement la base active.

### 2. Image et bascule applicative

Même shell. Conserver hors dépôt le chemin du fichier de repli, le tag, l’ID de l’image, le SHA initial et les compteurs. Interrompre en cas d’écart. Aucune commande de migration supplémentaire.

~~~bash
tag="brawliprout-repli:$(date -u +%Y%m%d%H%M%S)"
sudo docker image tag "$image" "$tag"
back=$(mktemp "$HOME/bstracker-repli.XXXXXXXX")
printf 'services:\n  app:\n    image: %s\n' "$tag" > "$back"
printf '%s %s %s %s\n' "$back" "$tag" "$image" "$base"
git merge --ff-only "$release"
test "$(git rev-parse HEAD)" = "$release"
prod config --quiet
prod build app
guard
test "$(prod ps -q app)" = "$old"
stats
read -rp 'Sauvegarde vérifiée et bascule approuvée, saisir BASCULE : ' go
test "$go" = BASCULE
prod up -d --no-deps --no-build --pull never --force-recreate app
guard
test "$(prod ps -q caddy)" = "$proxy"
prod ps
~~~

### 3. Contrôles immédiats et différés

Pas de route de santé dédiée trouvée. Vérifier le processus, HTTP interne et HTTPS externe sur le domaine configuré, puis la collecte séparément. Si nécessaire attendre brièvement le démarrage avant les sondes.

~~~bash
prod exec -T app python -c 'from urllib.request import urlopen; print(urlopen("http://127.0.0.1:8000/",timeout=10).status)'
host=$(prod exec -T app printenv BRAWL_HOSTNAME)
test -n "$host"
for p in / /connexion /clubs /recaps /overlay /static/overlay.js /overlay/state; do
  expected=200
  if test "$p" = /overlay/state; then expected=404; fi
  code=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$host$p")
  printf '%s %s\n' "$p" "$code"
  test "$code" = "$expected"
done
test "$(prod exec -T app printenv BRAWL_COLLECT_INTERVAL_SECONDS)" = "$cadence"
test "$(prod exec -T app printenv BRAWL_UMAMI_ENABLED)" = 0
prod logs --since 10m --tail 100 app caddy
stats
~~~

Lire les logs uniquement en privé. Vérifier les alias et codes prévus par la configuration validée, la rotation des deux conteneurs selon la recette historique, l’absence de boucle de redémarrage, d’erreur SQLite et de requête Umami. Avec un compte de recette autorisé, tester connexion, recherche, favoris, retour au tableau, fiche, anciennes URL, classé paginé, trophées et graphiques. Tester les retraits sur des cas fictifs. Contrôler OBS avec une source de test autorisée sans régénérer son lien. Examiner le prochain cycle normal via les journaux et le dernier succès en administration, sans déclenchement forcé ni promesse de délai. Vérifier ensuite la prochaine sauvegarde.

### 4. Repli

Avant recréation, si le build échoue, l’ancien conteneur continue. Suspendre les commandes automatiques de redémarrage car le checkout et le tag de build peuvent avoir changé. Après bascule, arrêter en cas d’erreur persistante, de perte de session anormale, d’accès retiré visible, de régression OBS ou de collecte dégradée. En cas de volumes incorrects, arrêter les écritures et diagnostiquer avant de recréer. Si l’ancienne image n’assure pas les protections de retrait, suspendre l’exposition publique avant repli et la maintenir suspendue jusqu’à correction.

Exécuter le repli dans le même shell ou rétablir les fonctions et variables depuis le registre privé. Un échec sous `set -e` peut fermer le shell. Vérifier les montages du conteneur même arrêté. Ne jamais démarrer une deuxième pile.

~~~bash
test "$(sudo docker image inspect -f '{{.Id}}' "$tag")" = "$image"
test "$(mounts "$(prod ps -a -q app)")" = '/data brawliprout-prod_data'
prod -f "$back" config --quiet
prod -f "$back" up -d --no-deps --no-build --pull never --force-recreate app
guard
test "$(sudo docker inspect -f '{{.Image}}' "$(prod ps -q app)")" = "$image"
prod ps
stats
~~~

Refaire les contrôles HTTP, confidentialité, OBS, collecte et sauvegarde. Conserver explicitement la surcharge de repli pour toute commande ultérieure jusqu’à la livraison corrective. Le checkout reste au SHA de livraison. Ne pas rétablir un ancien .env ni restaurer automatiquement la base. En cas de corruption avérée, isoler les écritures, préserver le volume, chiffrer la perte possible depuis le cliché et suivre le [plan de reprise](../plan-reprise-activite.md) après accord spécifique. Aucune suppression de volume.
