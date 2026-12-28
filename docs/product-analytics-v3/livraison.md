# Livraison Analytics V3

Procédure future uniquement. Chaque publication, ouverture ou fusion de PR et chaque opération de production reste soumise à autorisation. Aucun accès au VPS pendant cette qualification. Les noms de services, chemins et volumes proviennent des fichiers versionnés. Vérifier la concordance sur place avant toute action. Aucune migration V3.

## 1. Contrôles de départ dans PowerShell

Depuis le worktree bstracker-product-analytics-v3. Utiliser le SHA complet du rapport final, documentation incluse. Arrêter en cas de branche inattendue, de travail local, d’évolution distante ou de diff étranger. Ne pas utiliser les branches locales main et dev, en retard sur origin.

~~~powershell
$ErrorActionPreference = 'Stop'
function Invoke-BstGit {
  & git @args
  if ($LASTEXITCODE -ne 0) { throw "Échec Git $args" }
}
$branch = 'feature/product-analytics-v3'
$candidate = Read-Host 'SHA final approuvé'
$base = 'b3d1de5a8937ef5b56dc6e2260839acf46536a50'
$dev = '643d69d152bee62377b1e0964ef9b2daabc737d1'
if ((Invoke-BstGit branch --show-current) -ne $branch) { throw 'Branche inattendue' }
if (Invoke-BstGit status --porcelain) { throw 'Worktree occupé' }
if ((Invoke-BstGit rev-parse HEAD) -ne $candidate) { throw 'Candidat différent' }
Invoke-BstGit fetch origin
if ((Invoke-BstGit rev-parse origin/main) -ne $base) { throw 'Requalifier main' }
if ((Invoke-BstGit rev-parse origin/dev) -ne $dev) { throw 'Requalifier dev' }
Invoke-BstGit merge-base --is-ancestor origin/dev origin/main
Invoke-BstGit merge-base --is-ancestor origin/main HEAD
Invoke-BstGit diff --exit-code origin/dev origin/main
Invoke-BstGit diff --check origin/dev HEAD
Invoke-BstGit diff --stat origin/dev HEAD
Invoke-BstGit log --oneline origin/dev..HEAD
if ((Invoke-BstGit merge-tree --write-tree origin/dev HEAD) -ne (Invoke-BstGit rev-parse 'HEAD^{tree}')) { throw 'Arbre intégré différent' }
~~~

## 2. Ordre des PR après accord

Les arbres de dev et main sont identiques. La seule différence d’historique est la fusion #68 déjà présente dans le candidat. Une PR de synchronisation intermédiaire serait vide en contenu. Vérifier les règles GitHub, validations obligatoires et éventuels déploiements externes avant chaque fusion. Le seul workflow versionné valide Docker et les sauvegardes. Une automatisation externe ne peut être écartée sur cette seule base.

Publication autorisée séparément, sans force. Contrôler que le nom de branche est libre, puis ouvrir [Analytics V3 vers dev](https://github.com/Matfives/BRAWLIPROUT/compare/dev...feature/product-analytics-v3) avec le bilan des tests et limites. Aucun changement Discord dans cette PR.

~~~powershell
if (Invoke-BstGit ls-remote --heads origin "refs/heads/$branch") { throw 'Branche déjà publiée' }
Invoke-BstGit push origin "$($candidate):refs/heads/$branch"
~~~

Attendre tous les contrôles ci-dessous. Préférer un commit de fusion pour préserver les ancêtres. Après fusion autorisée vers dev, vérifier le contenu exact et l’absence de conflit sur main.

~~~powershell
Invoke-BstGit fetch origin
if ((Invoke-BstGit rev-parse origin/main) -ne $base) { throw 'Revoir main' }
Invoke-BstGit diff --exit-code $candidate origin/dev
Invoke-BstGit diff --check origin/main origin/dev
Invoke-BstGit merge-base --is-ancestor $candidate origin/dev
if ((Invoke-BstGit merge-tree --write-tree origin/main origin/dev) -ne (Invoke-BstGit rev-parse "$candidate^{tree}")) { throw 'Contenu de livraison différent' }
~~~

Si les règles imposent un squash ou un rebase, remplacer uniquement le contrôle d’ascendance du candidat par la vérification du SHA d’intégration de la PR sur la branche cible, en conservant l’égalité stricte des arbres. Ouvrir [dev vers main](https://github.com/Matfives/BRAWLIPROUT/compare/main...dev) après accord. Refaire tous les contrôles et attendre une validation distincte de fusion. Après fusion, consigner le SHA de main et l’arbre validé, sans lancer de déploiement.

~~~powershell
Invoke-BstGit fetch origin
Invoke-BstGit diff --exit-code $candidate origin/main
Invoke-BstGit merge-base --is-ancestor $base origin/main
Invoke-BstGit rev-parse origin/main 'origin/main^{tree}'
~~~

## 3. Linux et Docker avant livraison

Sur une VM Ubuntu 24.04 jetable sans configuration de production, avec Python venv, Node, Docker Compose, systemd et age. Le [workflow](../../.github/workflows/docker-beta.yml) ne lance pas toute la suite Python. Exécuter également les commandes suivantes à la racine du SHA à valider.

~~~bash
set -euo pipefail
tmp=$(mktemp -d)
python3 -m venv "$tmp/tests"
py="$tmp/tests/bin/python"
"$py" -m pip install -r requirements-dev.txt
"$py" -m pytest -q -rs
"$py" -m pytest -v -rs tests/test_offsite_backup.py tests/test_offsite_recovery.py
PYTHONPATH=tests V3_OUT="$tmp/vues" "$py" -m pytest -p conftest -q -s docs/product-analytics-v3/qualification.py docs/product-analytics-v3/recette.py
node --check app/static/play-sessions.js
node --test tests/test_insights.cjs tests/test_analytics_script.cjs
~~~

Exiger les quatre cas ignorés sous Windows effectivement réussis. Vérifier les logs des trois jobs sur le bon SHA de PR, sans ignorer les contrôles supplémentaires de protection. Le déclenchement manuel seul omet le premier job.

| Job | Validation attendue |
| --- | --- |
| docker-beta | Compose, persistance, permissions, sessions, CSRF, restauration SQLite et HTTPS Caddy |
| managed-backup | systemd, age, sauvegarde et restauration en quarantaine, transferts S3 simulés |
| disaster-recovery | perte de la source fictive et reprise en HTTPS privé |

En cas d’échec, de test manquant ou de périmètre différent, suspendre l’intégration. Pour reproduire les étapes du workflow dans la VM isolée uniquement, après le bloc précédent et avec les mêmes prérequis que la CI, utiliser les scripts du dépôt.

~~~bash
python3 -u scripts/check_docker_beta.py
bash scripts/check_docker_https.sh
python3 -m scripts.check_backup_systemd
sudo python3 -u -m scripts.check_docker_beta --managed-backup --test-systemd --test-age
sudo "$py" -u -m scripts.check_disaster_recovery
~~~

## 4. Fenêtre de production future, sous Bash

Réservée à l’exploitant après accord distinct. Suivre la [procédure d’exploitation existante](../rebranding/finalisation/mise-en-service.md) pour les montages et les compteurs. Ne pas rejouer le changement de domaine, les éditions du fichier d’environnement ou l’activation de pages juridiques. Traiter séparément les préalables encore ouverts du [registre](../rebranding/finalisation/exploitation.md). Ne jamais afficher la configuration complète ou copier les journaux privés dans Git.

### 1. Contrôles et sauvegarde avant toute mise à jour

Exiger une fenêtre sans diffusion ni nouveau live et une seule instance de collecte. Conserver une copie privée protégée de la configuration courante selon la procédure existante. Les blocs supposent que le serveur est déjà sur la version UX V2.1 de la PR 68 et que cette version est bien celle du conteneur en service. Vérifier ce dernier point avec le registre de livraison et l’ID d’image. Une autre base impose une revue distincte. Ne pas forcer la suite.

~~~bash
set -euo pipefail
umask 077
cd /home/ubuntu/BRAWLIPROUT
base=b3d1de5a8937ef5b56dc6e2260839acf46536a50
read -rp 'SHA complet de main approuvé après CI : ' release
[[ $release =~ ^[0-9a-f]{40}$ ]]
test "$(git branch --show-current)" = main
test "$(git rev-parse HEAD)" = "$base"
test -z "$(git status --porcelain)"
git fetch origin
test "$(git rev-parse origin/main)" = "$release"
read -rp 'Arbre Git approuvé de la livraison : ' tree
test "$(git rev-parse "$release^{tree}")" = "$tree"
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
# V3 uniquement. Après repli sur V2.1, ignorer ces deux sondes.
test "$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$host/sessions-jeu")" = 303
test "$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$host/static/play-sessions.js")" = 200
prod logs --since 10m --tail 100 app caddy
stats
~~~

Lire les logs uniquement en privé. Vérifier les alias et codes prévus par la configuration validée, la rotation des deux conteneurs selon la recette historique, l’absence de boucle de redémarrage, d’erreur SQLite et de requête Umami. Avec un compte de recette autorisé, tester connexion, recherche, favoris, retour au tableau, fiche, anciennes URL, classé paginé, trophées et graphiques. Sur V3, contrôler sur compte de recette la liste, la comparaison, les avertissements d’archives partielles et le téléchargement PNG sans identité. Surveiller les 503 répétés sur les lectures ordinaires. Tester les retraits sur des cas fictifs en environnement isolé. Contrôler OBS avec une source de test autorisée sans régénérer son lien. Examiner le prochain cycle normal via les journaux et le dernier succès en administration, sans déclenchement forcé ni promesse de délai. Vérifier ensuite la prochaine sauvegarde.

### 4. Repli vers UX V2.1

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
