# Bascule manuelle et retour arrière

**Document à relire avant exécution. Aucune commande de publication, de production ou de modification DNS n’a été lancée.** Exécuter un bloc à la fois après accord explicite. À chaque écart, suspendre, conserver les preuves privées et identifier le dernier état sain. Ne jamais afficher `docker compose config` sans `--quiet`, afficher tout l’environnement, partager des journaux bruts ou saisir un lien OBS privé dans une console.

## A · Dossier candidat

Sur le poste de développement dans le dépôt. Examiner les [six points](validation.md), les droits graphiques, les [résultats locaux](tests.md) et les changements depuis dev. Retenir un SHA complet revu, y compris les éventuels futurs compléments légaux. Sans validation technique et éditoriale, rester ici.

```powershell
$ErrorActionPreference = 'Stop'
Set-Location "$HOME\Documents\ChatGPT\brawliprout"
$release = Read-Host 'SHA complet approuvé sur feature/rebranding-seo'
if ($release -notmatch '^[a-f0-9]{40}$' -or (git rev-parse HEAD) -ne $release -or
    (git branch --show-current) -ne 'feature/rebranding-seo' -or (git status --porcelain)) { throw 'Candidat différent' }
git fetch origin dev main
if ($LASTEXITCODE) { throw 'Origine indisponible' }
git merge-base --is-ancestor origin/dev HEAD
if ($LASTEXITCODE) { throw 'Réexaminer les écarts avec dev' }
git diff --check origin/dev...HEAD
if ($LASTEXITCODE) { throw 'Diff à revoir' }
git diff --stat origin/dev...HEAD
git log --oneline origin/dev..HEAD
```

Vérifier manuellement les fichiers, les valeurs sensibles et les éventuels changements hors sprint. Aucune publication en cas de divergence nécessitant une adaptation.

## B · Deux revues GitHub

Après autorisation de publier uniquement. Ne pas forcer. Si `gh` n’est pas installé ou authentifié, utiliser Pull requests → New pull request dans le dépôt existant, avec les mêmes branches et le mode brouillon.

```powershell
git push -u origin feature/rebranding-seo
if ($LASTEXITCODE) { throw 'Publication interrompue' }
gh pr create --draft --base dev --head feature/rebranding-seo --title 'BSTracker — Rebranding, SEO et coexistence des domaines' --body-file docs/rebranding/phase3/README.md
if ($LASTEXITCODE) { throw 'Vérifier les PR ouvertes' }
gh pr checks feature/rebranding-seo --watch
if ($LASTEXITCODE) { throw 'CI absente ou non validée' }
```

Exiger la réussite des jobs Docker, HTTPS et sauvegardes Linux, la recette applicative et la revue du SHA. Après validation séparée, passer la PR en revue finale et utiliser **Merge pull request** sur GitHub vers dev. Dans une seconde revue, inspecter tout le delta entre dev et main.

```powershell
git fetch origin dev main
if ($LASTEXITCODE) { throw 'Actualisation impossible' }
git log --oneline origin/main..origin/dev
git diff --stat origin/main...origin/dev
gh pr create --draft --base main --head dev --title 'BSTracker — Préparation du changement de domaine' --body 'Revoir tout dev, Docker, HTTPS, restauration, coexistence OBS et repli avant production.'
if ($LASTEXITCODE) { throw 'Vérifier la PR dev' }
gh pr checks dev --watch
if ($LASTEXITCODE) { throw 'Suspendre avant main' }
```

Après accord sur la deuxième PR et CI verte, fusion manuelle dans GitHub. Noter le SHA complet résultant sur main et vérifier le périmètre. Aucun déploiement implicite. Ne pas renommer le dépôt.

## C · DNS

Appliquer la [procédure OVH](domaines.md) sur bstracker.fr seulement, puis contrôler les quatre noms. Attendre la résolution confirmée depuis plusieurs réseaux. Une IP incertaine, un ancien www manquant, un AAAA incorrect, un proxy non recensé ou un conflit mail empêchent de poursuivre. Pas de changement d’expéditeur ni de publication du nouveau domaine aux utilisateurs à ce stade.

## D · Sauvegarde vérifiée avant intervention

Depuis PowerShell, utiliser uniquement l’hôte SSH confirmé et l’empreinte de confiance déjà vérifiée.

```powershell
$vps = Read-Host 'Destination SSH confirmée, utilisateur inclus'
ssh -o StrictHostKeyChecking=yes $vps
```

Ubuntu, même session Bash dédiée pour D à I. Si elle est interrompue, reconstituer les références consignées avant toute nouvelle action. Les commandes ci-dessous ciblent la configuration standard documentée. Si une reprise a laissé `compose.restore.yaml`, un volume de reprise ou une surcharge réseau, **arrêter** et adapter le plan au montage réel avec le [plan de reprise](../../plan-reprise-activite.md). Ne jamais repartir sur le volume par défaut dans ce cas.

```bash
set -euo pipefail
cd /home/ubuntu/BRAWLIPROUT
prod() { sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"; }
mounted() { sudo docker inspect -f '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$1"; }
test -z "$(git status --porcelain)"
prod config --quiet
prod ps
old_revision=$(git rev-parse HEAD)
old_app=$(prod ps -q app)
old_caddy=$(prod ps -q caddy)
test -n "$old_app"
test -n "$old_caddy"
sudo docker inspect -f '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$old_app" "$old_caddy"
volume=$(mounted "$old_app")
test "$volume" = brawliprout-prod_data
sudo docker volume inspect "$volume" --format '{{.Name}}'
old_image=$(sudo docker inspect -f '{{.Image}}' "$old_app")
old_data=$(mounted "$old_caddy")
test -n "$old_data"
printf '%s\n' "$old_revision" "$old_image" "$volume" "$old_data"
prod exec -T app printenv BRAWL_COLLECT_INTERVAL_SECONDS
df -h /var/backups /var/lib/docker
```

Comparer les fichiers Compose réellement employés, les paramètres publics, les volumes, la révision, le réseau et la plage de collecte avec les valeurs attendues. Relever les compteurs d’archives et le dernier cycle dans l’administration sans lancer de mise à jour. Consigner en privé les anciennes valeurs non secrètes et les identifiants d’image et de volume. Attendre la fin de tous les lives, prévenir d’une brève indisponibilité. Ne pas poursuivre si le contrôle de sauvegarde ou la machine de reprise ne comprend pas le schéma déjà en service.

```bash
snapshot() {
  sudo systemctl start brawliprout-backup@pre-deploy.service
  sudo systemctl show -p Result --value brawliprout-backup@pre-deploy.service | grep -Fx success
  sudo systemctl start brawliprout-offsite.service
  sudo systemctl show -p Result --value brawliprout-offsite.service | grep -Fx success
  sudo journalctl -u brawliprout-backup@pre-deploy.service -u brawliprout-offsite.service -n 40 --no-pager
  sudo find /var/backups/brawliprout/encrypted/pre-deploy -maxdepth 2 -type f -name '*.age' -printf '%T+ %s %p\n' | sort | tail -2
}
snapshot
```

Contrôler le nouveau lot horodaté, sa taille, les validations SQLite, gzip, SHA-256, le chiffrement age et les **deux** reçus distants du même lot. Un service désactivé peut renvoyer succès. En cas d’absence ou d’échec, arrêter. Voir [sauvegarde](../../sauvegardes-ovh.md), [chiffrement](../../sauvegardes-chiffrees.md) et [copie externe existante](../../sauvegardes-externalisees.md). Aucun nouveau stockage payant.

Sur le poste de reprise PowerShell de confiance, utiliser le dépôt vérifié et le coffre privé existant sur disque chiffré. Initialiser `$vault`, `$recoveryPython`, `$credentialFile`, région, endpoint, bucket et préfixe du [plan de reprise](../../plan-reprise-activite.md). Ne jamais placer la clé privée age sur le VPS.

```powershell
& $recoveryPython -m scripts.brawliprout_recovery --credentials $credentialFile list --tier pre-deploy
if ($LASTEXITCODE) { throw 'Inventaire incomplet' }
$lotId = Read-Host 'Identifiant complet pre-deploy/horodatage/SHA-256 du nouveau lot'
$expected = Read-Host 'SHA-256 indépendant du fichier chiffré'
if ($lotId -notmatch '^pre-deploy/[^/]+/[0-9a-f]{64}$' -or $expected -notmatch '^[0-9a-f]{64}$') { throw 'Lot à vérifier' }
$download = Join-Path $vault ('verification-' + [guid]::NewGuid().ToString('N'))
& $recoveryPython -m scripts.brawliprout_recovery --credentials $credentialFile download $lotId --output $download --expected-sha256 $expected
if ($LASTEXITCODE) { throw 'Copie distante non vérifiée' }
```

En stockage versionné, contrôler également les deux versions selon le plan. Vérifier la dernière preuve de déchiffrement et d’intégrité en quarantaine hors production. Si une nouvelle répétition est requise, suivre le plan après autorisation. Aucune restauration sur le serveur. Renouveler la sauvegarde si la fenêtre ou les données ont changé entre-temps.

## E · Coexistence

Ubuntu. Confirmer l’image de repli locale et la compatibilité des versions. Si la production est antérieure aux changements SQLite Streaming, effectuer d’abord la [recette dédiée](../../streaming-v1/phase4/exploitation.md) sur une copie de confiance et obtenir l’accord correspondant. Aucune migration SQLite propre au domaine.

```bash
read -r -p 'SHA complet approuvé sur main ' release
[[ "$release" =~ ^[0-9a-f]{40}$ ]]
git fetch origin main
test "$(git rev-parse origin/main)" = "$release"
git merge-base --is-ancestor "$old_revision" "$release"
test -z "$(git status --porcelain)"
sudo docker image inspect "$old_image" --format '{{.Id}}'
sudo docker image tag "$old_image" "brawliprout-repli:$old_revision"
git switch --detach "$release"
test "$(git rev-parse HEAD)" = "$release"
validator=/usr/local/libexec/brawliprout/app/sqlite_backup.py
git rev-parse HEAD:app/sqlite_backup.py
sudo cmp app/sqlite_backup.py "$validator"
```

Si le validateur diffère, vérifier la provenance et la compatibilité avant de l’actualiser. Pour une version Streaming déjà validée, `sudo install -o root -g root -m 0644 app/sqlite_backup.py "$validator"` puis `sudo cmp app/sqlite_backup.py "$validator"`. Côté reprise, comparer `git rev-parse HEAD:app/sqlite_backup.py` sur la même révision et mettre à jour l’éventuelle copie autonome selon le guide Streaming. Pas de remplacement si identiques.

Dans `nano .env`, remplacer ou ajouter une seule occurrence de chacune des quatre lignes, sans changer les autres valeurs ni les permissions. Ne pas charger le fichier dans le shell.

```dotenv
BRAWL_HOSTNAME=brawliprout.fr
BRAWL_CADDY_ALIASES="www.brawliprout.fr bstracker.fr www.bstracker.fr"
BRAWL_PUBLIC_REDIRECTS=0
BRAWL_SITEMAP_ENABLED=0
```

```bash
guard() {
  test "$(prod ps -q app | wc -l)" -eq 1
  test "$(mounted "$(prod ps -q app)")" = "$volume"
  test "$(mounted "$(prod ps -q caddy)")" = "$old_data"
  sudo docker volume inspect "$volume" --format '{{.Name}}'
}
check_config() {
  prod config --quiet
  prod run --rm --no-deps --entrypoint caddy caddy adapt --config /etc/caddy/Caddyfile --adapter caddyfile --validate >/dev/null
}
guard
test "$(prod ps -q app)" = "$old_app"
check_config
prod build app
guard
prod up -d --no-deps --no-build app
guard
prod up -d --no-deps --force-recreate caddy
guard
prod ps
```

Le contrôle ponctuel Caddy ne publie aucun port et ne lance aucun collecteur. La recréation de Caddy relit le fichier monté après le changement Git. Ne pas dupliquer le projet. Si l’un des services échoue ou si le montage diffère, arrêter immédiatement la bascule.

## F · Recette sur les quatre origines

Sur Ubuntu, contrôler les adresses et certificats réels. Ne jamais désactiver la vérification TLS.

```bash
hosts=(brawliprout.fr www.brawliprout.fr bstracker.fr www.bstracker.fr)
pages=(/ /clubs /recaps /guides/trophees /guides/classe /guides/brawlers /guides/modes-et-cartes /guides/overlay-obs)
probe() { curl --silent --show-error --max-time 15 --max-redirs 0 -o /dev/null -w '%{http_code}' "$@"; }
direct() {
  for h in "${hosts[@]}"; do
    openssl s_client -connect "$h:443" -servername "$h" -verify_hostname "$h" -verify_return_error </dev/null 2>/dev/null |
      openssl x509 -noout -subject -issuer -dates
    for p in /connexion /overlay /static/overlay.js /static/overlay.css /static/brand/logo-96.webp /robots.txt; do
      test "$(probe "https://$h$p")" = 200
    done
    test "$(probe "https://$h/overlay/state")" = 404
    test "$(probe "https://$h/local/tableau-de-bord")" = 404
  done
}
guard
prod top app
prod exec -T app printenv BRAWL_HOSTNAME BRAWL_PUBLIC_REDIRECTS BRAWL_SITEMAP_ENABLED BRAWL_COLLECT_INTERVAL_SECONDS
direct
for h in "${hosts[@]}"; do
  for p in "${pages[@]}"; do test "$(probe "https://$h$p")" = 200; done
  test "$(probe "https://$h/sitemap.xml")" = 404
done
```

Depuis un autre réseau, répéter les contrôles GET, tester IPv6 si publiée. Vérifier, sans copie des cookies, qu’un utilisateur autorisé retrouve ses données après reconnexion et que son onglet historique reste utilisable. Confirmer CSRF et protections des comptes. Aucun envoi réel, création ou suppression de compte réel pour la recette. Observer le cycle normal suivant, les statistiques archivées, les quotas, le nombre de workers et l’absence de rafraîchissement forcé. Faire constater par le titulaire d’une ancienne source OBS son rendu, ses objectifs et deux synchronisations normales sans changer le lien. Vérifier le Studio sur le nouvel hôte avec un compte autorisé sans source existante uniquement après accord. Aucune régénération. Contrôler que les en-têtes et fragments restent absents des journaux et mesures d’audience. Ne pas continuer sur une anomalie.

## G · Migration des pages publiques

Après la période de coexistence validée, de nouveau sans live actif, refaire D si la fenêtre a changé. Dans `nano .env`, modifier uniquement ces lignes.

```dotenv
BRAWL_HOSTNAME=bstracker.fr
BRAWL_CADDY_ALIASES="www.bstracker.fr brawliprout.fr www.brawliprout.fr"
BRAWL_PUBLIC_REDIRECTS=1
BRAWL_SITEMAP_ENABLED=0
```

```bash
apply_web() {
  guard
  check_config
  prod up -d --no-deps --no-build app
  guard
  prod up -d --no-deps --force-recreate caddy
  guard
}
apply_web
```

Après disponibilité des services, refaire les contrôles directs et vérifier chaque réponse sans cookie ni suivi automatique.

```bash
direct
for p in "${pages[@]}"; do
  target="https://bstracker.fr$p"
  test "$(probe "$target")" = 200
  test "$(probe -I "$target")" = 200
  curl -fsS "$target" | grep -F "rel=\"canonical\" href=\"$target\"" >/dev/null
  for h in brawliprout.fr www.brawliprout.fr www.bstracker.fr; do
    test "$(curl -sS -o /dev/null -w '%{http_code} %{redirect_url}' "https://$h$p")" = "301 $target"
    test "$(probe -I "https://$h$p")" = 301
  done
done
test "$(probe https://bstracker.fr/sitemap.xml)" = 404
```

Confirmer l’image et les URL sociales finales, les profils hors index, l’absence de chaîne HTTPS et les exceptions de F. Si une erreur survient, ne pas annoncer la migration.

## H · Découverte

Seulement après validation de G, dans une fenêtre sans live, mettre uniquement `BRAWL_SITEMAP_ENABLED=1` dans `nano .env`. Recréer app seule puis patienter jusqu’à disponibilité avant les sondes.

```bash
guard
prod config --quiet
prod up -d --no-deps --no-build app
guard
```

```bash
direct
curl -fsS https://bstracker.fr/robots.txt | grep -Fx 'Sitemap: https://bstracker.fr/sitemap.xml'
curl -fsS https://bstracker.fr/sitemap.xml | python3 -c '
import sys, xml.etree.ElementTree as ET
urls = [e.text for e in ET.parse(sys.stdin).iter("{*}loc")]
assert sorted(urls) == sorted("https://bstracker.fr" + p for p in sys.argv[1:])
' "${pages[@]}"
for h in brawliprout.fr www.brawliprout.fr www.bstracker.fr; do
  test "$(probe "https://$h/sitemap.xml")" = 404
done
```

Si une URL manque ou si une URL privée apparaît, remettre le drapeau à 0 et suspendre. Ensuite seulement, suivre [Search Console](domaines.md). Aucun envoi automatisé à Google.

## I · Contrôle et seconde copie

Refaire F et G pour les exceptions et redirections, avec le sitemap de H. Vérifier l’état du nouveau cycle de collecte et la conservation des données après les redémarrages. Dans la même session, exécuter `guard` puis `snapshot`. Répéter le contrôle distant de D sur le **nouveau** lot en utilisant la catégorie existante pre-deploy, même après livraison. Comparer les deux horodatages et consigner version, état des quatre hôtes, preuves d’intégrité, alertes et décision finale. Ne pas clôturer avec une sauvegarde non vérifiée.

## Revenir à brawliprout.fr

1. En cas d’échec TLS, compte, OBS, collecte ou SEO, geler la promotion. Si le volume ou le schéma est douteux, arrêter les écritures concernées, préserver l’état courant et demander un diagnostic avant redémarrage. Ne jamais connecter une ancienne image incompatible.
2. Si la base est saine, garder l’image en cours et les quatre noms. Dans `nano .env`, remettre les quatre lignes de E, puis `apply_web` après vérification des volumes et des lives. Si seuls les indicateurs sont en cause, remettre les deux drapeaux à 0 et recréer app seule comme en H. Refaire F. Les nouveaux liens et anciennes sources restent servis, les écritures récentes sont conservées. Aucune 301 inverse, car des clients peuvent avoir mémorisé la première. Conserver les certificats. Si Google a été averti, suspendre les soumissions et examiner l’annulation dans l’outil officiel avant toute action.
3. En cas de défaut applicatif persistant, revenir au code seulement si l’ancienne image a été validée sur une copie du schéma actuel avec les mêmes protections et les fonctions Streaming nécessaires. Garder le Caddyfile multi-hôtes. Après autorisation, sur la configuration standard et sans live, employer l’image locale conservée en E.

```bash
guard
sudo docker image inspect "brawliprout-repli:$old_revision" --format '{{.Id}}' | grep -Fx "$old_image"
repli=$(mktemp)
printf 'services:\n  app:\n    image: brawliprout-repli:%s\n' "$old_revision" > "$repli"
prod -f "$repli" config --quiet
prod -f "$repli" up -d --no-deps --no-build --pull never app
guard
```

Consigner la surcharge et l’utiliser pour toute commande de recréation ultérieure jusqu’à correction. Vérifier F, le prochain cycle et un nouveau lot. Un retour à l’ancien proxy global casserait OBS. Ne jamais supprimer de volume ou réinitialiser SQLite. Aucun import, remise en place d’une copie ancienne ni restauration en production sans autorisation explicite. Une restauration en quarantaine neutralise les accès et ne constitue pas un retour de domaine.
