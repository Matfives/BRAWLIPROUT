# Bascule contrôlée de BSTracker

Le titulaire confirme les PR 63 et 64, le VPS sur `70d686b`, les quatre DNS, le site historique disponible, le lot age récupéré en quarantaine et vérifié, le validateur VPS à jour, la sauvegarde de contrôle, l’image et le fichier de configuration de repli. Conserver ces preuves. Ne refaire une sauvegarde que si la fenêtre ou le risque de perte de données l’exige. Vérifier la révision du validateur de reprise sur PC.

**Arrêt avant exécution**. Ces commandes sont destinées à une future fenêtre autorisée. La release 70d686b ne contient pas ce correctif. Attendre la revue, la CI et le SHA final de main. Maintenir les pages juridiques fermées et résoudre le préalable d’information du [registre](exploitation.md) avant exposition publique. Aucun changement de DNS, d’expéditeur, de timer ou de journald ici.

## Vérifications locales du correctif

24 tests réussis sur confidentialité, conservation et coexistence des domaines. Lecture YAML avec résolution des ancres et comparaison des services hors journalisation à la release, lecture du fragment journald, analyse Bash sans exécution des trois blocs et compilation des extraits Python. Compteurs identiques sur SQLite fictive et sa copie gzip, blocage sur live actif. Docker indisponible localement. La CI antérieure couvre la release de départ uniquement. Aucun compteur de production présumé.

## 1 · Compteurs et configuration

Sur le PC, dans le dépôt approuvé, exécuter `.\.venv\Scripts\python.exe docs\rebranding\finalisation\compteurs.py (Read-Host 'Chemin complet du fichier .sqlite3.gz de quarantaine')`. Le script extrait seulement une copie temporaire sur le même disque privé chiffré, puis la libère. Prévoir la place décompressée. Garder les agrégats en privé. En quarantaine, aucun lien actif attendu, les empreintes sont neutralisées. Ne jamais substituer cette base à celle du service.

Les trois alias sont `BRAWL_CADDY_ALIASES="www.brawliprout.fr bstracker.fr www.bstracker.fr"`. Garder `BRAWL_HOSTNAME=brawliprout.fr`.

Sur Ubuntu, utiliser une session Bash dédiée pour les trois étapes, sans traçage, depuis le dépôt sur la nouvelle révision approuvée. Dans nano, conserver tous les secrets, retraits et paramètres réseau. Remplacer les clés existantes sans doublon par les valeurs contrôlées dans le bloc. Mettre les trois alias entre guillemets, vider les identifiants Umami et laisser BRAWL_RETENTION_MODE absent. Préserver la copie privée antérieure de .env.

```bash
set -euo pipefail
export LC_ALL=C
umask 077
cd /home/ubuntu/BRAWLIPROUT
read -rp 'SHA complet approuvé après revue et CI : ' release
[[ $release =~ ^[0-9a-f]{40}$ ]]
test "$(git rev-parse HEAD)" = "$release"
test -z "$(git status --porcelain)"
git merge-base --is-ancestor 70d686b70e1253e50d174c63d2c2a52eb3cd6c87 HEAD
sudo cmp app/sqlite_backup.py /usr/local/libexec/brawliprout/app/sqlite_backup.py
prod() { sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"; }
mounts() { sudo docker inspect -f '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Destination .Name}}{{end}}{{end}}' "$1" | sort; }
guard() {
  test "$(prod ps -q app | wc -l)" -eq 1
  test "$(prod ps -q caddy | wc -l)" -eq 1
  test "$(mounts "$(prod ps -q app)")" = '/data brawliprout-prod_data'
  test "$(mounts "$(prod ps -q caddy)")" = "$(printf '/config brawliprout-prod_caddy-config\n/data brawliprout-prod_caddy-data')"
}
stats() { prod exec -T app python - /data/battles.sqlite3 < docs/rebranding/finalisation/compteurs.py; }
guard
old=$(prod ps -q app)
image=$(sudo docker inspect -f '{{.Image}}' "$old")
stats
df -h /var/lib/docker
nano .env
prod config -q
prod config --format json | python3 -c '
import json,sys
model=json.load(sys.stdin)
s=model["services"]
if set(s)!={"app","caddy"} or model["name"]!="brawliprout-prod": sys.exit("Projet inattendu")
for name in ("data","caddy-data","caddy-config"):
 if model["volumes"][name]["name"]!="brawliprout-prod_"+name: sys.exit("Volume inattendu")
if {(k,m["target"],m["source"]) for k in s for m in s[k]["volumes"] if m["type"]=="volume"}!={("app","/data","data"),("caddy","/data","caddy-data"),("caddy","/config","caddy-config")}: sys.exit("Montages incorrects")
a=s["app"]["environment"]
c=s["caddy"]["environment"]
expected=dict(BRAWL_HOSTNAME="brawliprout.fr",BRAWL_CONTACT_EMAIL="contact@bstracker.fr",
 BRAWL_LEGAL_APPROVED="0",BRAWL_UMAMI_ENABLED="0",BRAWL_PUBLIC_REDIRECTS="0",
 BRAWL_SITEMAP_ENABLED="0",BRAWL_COLLECT_INTERVAL_SECONDS="900",BRAWL_DB_PATH="/data/battles.sqlite3",
 BRAWL_SECURE_COOKIES="1",BRAWL_LOCAL_DASHBOARD_ENABLED="0")
for k,v in expected.items():
 if a.get(k)!=v: sys.exit("Corriger "+k)
if any(a.get(k) for k in ("BRAWL_RETENTION_MODE","BRAWL_UMAMI_WEBSITE_ID","BRAWL_UMAMI_DOMAINS")): sys.exit("Options actives")
if c["BRAWL_HOSTNAME"]!=a["BRAWL_HOSTNAME"] or c["BRAWL_CADDY_ALIASES"].split()!=["www.brawliprout.fr","bstracker.fr","www.bstracker.fr"]: sys.exit("Alias incorrects")
for key in ("app","caddy"):
 if s[key]["logging"]!={"driver":"json-file","options":{"max-size":"10m","max-file":"3"}}: sys.exit("Rotation incorrecte")
'
prod run --rm --no-deps --entrypoint caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
```

Comparer comptes, favoris, parties, trophées, prestige, Classé, clubs, configurations OBS et sessions au cliché PC. Expliquer les écarts par l’activité depuis le cliché. Une anomalie, une copie trop ancienne, un live en cours, un autre collecteur, une indisponibilité ou un manque d’espace imposent l’arrêt. Réserver la fenêtre sans nouveau live.

## 2 · Construction et repli

Préserver les trois volumes. Le repli applicatif utilise l’ancienne image exacte et les réglages sécurisés de coexistence. Il ne restaure ni base ni anciennes échéances. En cas d’échec après recréation, arrêter la recette et exécuter `rollback` dans le même shell. En cas de perte du shell, retrouver le fichier de repli privé affiché et utiliser le même projet avec ce fichier en dernière surcharge. Ne jamais lancer un second projet. Une panne de proxy exige de diagnostiquer Caddy séparément. Ne pas rétablir aveuglément un ancien .env pouvant réactiver la mesure.

```bash
back=$(mktemp "$HOME/bstracker-repli.XXXXXXXX")
echo "$back"
tag="brawliprout-repli:$(date -u +%Y%m%d%H%M%S)"
sudo docker image tag "$image" "$tag"
printf 'services:\n  app:\n    image: %s\n' "$tag" > "$back"
rollback() (
  set -euo pipefail
  test "$(sudo docker image inspect -f '{{.Id}}' "$tag")" = "$image"
  prod -f "$back" up -d --no-deps --no-build --pull never --force-recreate app
  prod up -d --no-deps --no-build --pull never --force-recreate caddy
  guard
  test "$(sudo docker inspect -f '{{.Image}}' "$(prod ps -q app)")" = "$image"
  stats
)
deploy() (
  set -euo pipefail
  prod build app
  guard
  test "$(prod ps -q app)" = "$old"
  read -rp 'Accord explicite, compteurs conformes et aucun live. Saisir BASCULE : ' go
  test "$go" = BASCULE
  stats
  prod up -d --no-deps --no-build --pull never --force-recreate app
  guard
  prod up -d --no-deps --no-build --pull never --force-recreate caddy
  guard
  prod ps
)
set +e
deploy
rc=$?
echo "Code bascule $rc"
```

Si le code est non nul avant remplacement, corriger la cause et ne pas basculer. Après remplacement, vérifier les montages avant repli. En cas d’écart de volume, interrompre les écritures et examiner le projet avant toute recréation. Garder les validateurs récents et toute maintenance réelle interdite. Après repli vérifier le site historique, les comptes et les sources OBS. Conserver les protections de retrait, sinon suspendre l’exposition.

## 3 · Recette

Après disponibilité de Caddy et émission des certificats, sans envoyer de jeton dans le terminal. Réutiliser `recette` après un cycle normal de 900 secondes. Ne pas forcer une collecte.

```bash
recette() (
  set -euo pipefail
  test "$rc" = 0
  guard
  for s in app caddy; do
    sudo docker inspect -f '{{json .HostConfig.LogConfig}}' "$(prod ps -q "$s")" |
      python3 -c 'import json,sys
d=json.load(sys.stdin)
if d["Type"]!="json-file" or d["Config"].get("max-size")!="10m" or d["Config"].get("max-file")!="3": sys.exit("Rotation incorrecte")'
  done
  for h in brawliprout.fr www.brawliprout.fr bstracker.fr www.bstracker.fr; do
    for p in / /connexion /clubs /recaps /overlay /static/overlay.js /overlay/state /sitemap.xml /mentions-legales /confidentialite; do
      expected=200
      case "$p" in /overlay/state|/sitemap.xml|/mentions-legales|/confidentialite) expected=404;; esac
      code=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' "https://$h$p")
      echo "$h$p $code"
      test "$code" = "$expected"
    done
  done
  prod exec -T app printenv BRAWL_COLLECT_INTERVAL_SECONDS BRAWL_UMAMI_ENABLED BRAWL_LEGAL_APPROVED BRAWL_PUBLIC_REDIRECTS BRAWL_SITEMAP_ENABLED
  prod exec -T app python -m app.retention
  stats
)
recette
```

Vérifier les cinq valeurs dans l’ordre 900, 0, 0, 0, 0. Contrôler le dernier cycle réussi en administration, les relevés d’un joueur suivi et la cohérence des compteurs dont les liens actifs avant/après. Une partie nouvelle n’est pas obligatoire. Avec un compte existant, tester reconnexion sur le nouveau domaine sans transfert de cookie, profil principal, favoris, historique, trophées, Classé, clubs et récapitulatifs. Contrôler l’absence de requête Umami. Avec le titulaire, observer l’ancienne source HTTPS dans OBS sur plusieurs synchronisations sans changer le fragment ni régénérer le lien. Ne pas partager capture ou URL privée. Consigner les résultats et vérifier la prochaine sauvegarde avec le nouveau schéma. Garder les redirections et le sitemap désactivés.
