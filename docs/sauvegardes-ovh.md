# Sauvegarder et restaurer BRAWLIPROUT sur OVHcloud

Le service vise Ubuntu 24.04 et le projet Compose `brawliprout-prod` dans `/home/ubuntu/BRAWLIPROUT`. Il vérifie que le conteneur `app` utilise le volume attendu pour `/data`. Un conteneur auxiliaire sans réseau monte ce volume en lecture seule et appelle `app.sqlite_backup`. L’API SQLite prend un instantané cohérent pendant les écritures. [API de sauvegarde SQLite](https://www.sqlite.org/backup.html)

Chaque lot publié sous `/var/backups/brawliprout/` contient un `.sqlite3.gz` et son fichier `.sha256`. L’horodatage est en UTC et se termine par `Z`. La copie, la compression et les contrôles se font dans un dossier temporaire privé. Un renommage publie le lot complet après les contrôles du schéma, de `integrity_check`, de `foreign_key_check`, du flux gzip et du SHA-256. Les dossiers ont les droits `0700` et les fichiers publiés les droits `0600`. Caddy ne monte aucun de ces dossiers.

Le service accède au moteur Docker local depuis un script installé sous un chemin appartenant à `root`. Il utilise l’image du conteneur `app` et ne charge pas le `.env` du projet. Les auxiliaires utilisent `--pull=never` et des montages explicites. Le verrou couvre la sauvegarde, la rotation et la restauration. Une interruption ordinaire nettoie le dossier de travail. Après une coupure forcée, les dossiers `.pending-*` peuvent subsister et ne sont jamais présentés comme des sauvegardes. Contrôle leur contenu et l’absence d’opération active avant tout nettoyage manuel.

Si le volume a été configuré en mode WAL, valide aussi la sauvegarde lorsque l’application est arrêtée. Un volume monté en lecture seule ne peut pas recréer les fichiers `-wal` et `-shm` nécessaires à l’ouverture d’une base WAL. Un refus d’ouverture laisse les copies précédentes en place. [Lecture SQLite en mode WAL](https://www.sqlite.org/wal.html#read_only_databases)

## Conservation

| Dossier | Création | Durée par défaut |
|---|---|---|
| `daily` | Chaque jour à 04 h, heure de Paris | 7 jours |
| `weekly` | Le dimanche, ou au premier passage de la semaine si celui du dimanche a été manqué | 4 semaines, soit 28 jours |
| `pre-deploy` | À la demande avant une mise à jour ou une restauration | 14 jours |

Le lot hebdomadaire utilise des liens physiques vers les deux fichiers du lot quotidien lorsqu’ils sont créés ensemble. Une exécution réussie vérifie les lots arrivés à échéance avant de supprimer leurs deux fichiers. Elle ignore les fichiers étrangers et les lots non reconnus ou dont l’empreinte est invalide. Le nouveau lot valide est conservé. Si la sauvegarde ou sa vérification échoue, la rotation ne démarre pas.

Un compte supprimé peut figurer dans la dernière sauvegarde faite avant sa suppression. En fonctionnement régulier, une copie hebdomadaire peut garder ses données jusqu’à 28 jours après la copie, puis jusqu’au prochain passage réussi du timer. La conservation peut donc atteindre environ 29 jours. Une panne prolongée, une suspension du timer, un lot dont l’empreinte est invalide ou une copie manuelle peuvent prolonger la conservation. Inclue ces copies dans ta politique de suppression. Le timer rattrape une exécution après une indisponibilité et suit le fuseau de Paris lors des changements d’heure. [Timers systemd](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html#Persistent=)

## Installer sur Ubuntu

Depuis PowerShell, connecte-toi au VPS quand tu es prêt à installer le service.

```powershell
$vps = 'ubuntu@IP_DU_VPS'
ssh $vps
```

Dans le terminal SSH, une fois la version contenant ces fichiers disponible dans le dépôt, installe les scripts et unités. Le fichier de configuration existant est conservé.

```bash
cd /home/ubuntu/BRAWLIPROUT
sudo install -d -o root -g root -m 0755 /usr/local/libexec/brawliprout/app /etc/brawliprout
sudo install -o root -g root -m 0755 scripts/brawliprout_backup.py /usr/local/libexec/brawliprout/brawliprout_backup.py
sudo install -o root -g root -m 0644 app/__init__.py app/sqlite_backup.py /usr/local/libexec/brawliprout/app/
sudo install -d -o root -g root -m 0700 /var/backups/brawliprout
if ! sudo test -e /etc/brawliprout/backup.conf; then
    sudo install -o root -g root -m 0600 deploy/systemd/backup.conf.example /etc/brawliprout/backup.conf
fi
sudo install -o root -g root -m 0644 deploy/systemd/brawliprout-backup@.service deploy/systemd/brawliprout-backup.timer /etc/systemd/system/
sudo systemd-analyze verify /etc/systemd/system/brawliprout-backup@.service /etc/systemd/system/brawliprout-backup.timer
systemd-analyze calendar '*-*-* 04:00:00 Europe/Paris'
sudo systemctl daemon-reload
sudo systemctl start brawliprout-backup@scheduled.service
sudo systemctl enable --now brawliprout-backup.timer
systemctl list-timers --all brawliprout-backup.timer
```

Utilise `sudoedit /etc/brawliprout/backup.conf` pour régler les trois durées, le jour hebdomadaire, la réserve disque, le délai Docker et le volume source. Le jour `0` correspond au lundi et `6` au dimanche. Les sauvegardes nécessitent de la place pour l’instantané, sa compression et la réserve de 256 Mio par défaut. Si tu modifies `BRAWL_BACKUP_ROOT`, accorde aussi à l’unité l’écriture sur le nouveau chemin avec `sudo systemctl edit brawliprout-backup@.service` et `ReadWritePaths=` dans `[Service]`. Choisis un chemin privé sous un répertoire protégé visible par le démon Docker.

Pour modifier l’heure, utilise `sudo systemctl edit brawliprout-backup.timer` et ajoute le bloc suivant avec l’heure voulue. Recharge les unités et relance le timer après enregistrement.

```ini
[Timer]
OnCalendar=
OnCalendar=*-*-* 04:00:00 Europe/Paris
```

```bash
sudo systemctl daemon-reload
sudo systemctl restart brawliprout-backup.timer
systemctl list-timers --all brawliprout-backup.timer
```

## Exploitation et mise à jour

Toutes les commandes de cette section s’exécutent dans le terminal SSH du VPS.

```bash
sudo systemctl start brawliprout-backup@pre-deploy.service
sudo journalctl -u brawliprout-backup@scheduled.service -u brawliprout-backup@pre-deploy.service -n 50 --no-pager
sudo find /var/backups/brawliprout/daily /var/backups/brawliprout/weekly /var/backups/brawliprout/pre-deploy \
    -maxdepth 2 -type f -name 'brawliprout-*.sqlite3.gz' -printf '%p %s octets\n'
sudo du -sh /var/backups/brawliprout
```

Les codes `65`, `69`, `73`, `75` et `130` indiquent respectivement un problème de données ou de vérification, un échec Docker, un disque insuffisant, un verrou occupé et une interruption. Le journal indique le résultat et le chemin du lot. Il ne contient pas les données SQLite.

Pour conditionner une mise à jour à la sauvegarde, utilise les commandes suivantes. Après une restauration en production, ta commande Compose doit inclure la surcharge du volume restauré décrite plus bas.

```bash
cd /home/ubuntu/BRAWLIPROUT
compose_prod() {
    sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
sudo systemctl start brawliprout-backup@pre-deploy.service &&
    git pull --ff-only origin main &&
    compose_prod config --quiet &&
    compose_prod up -d --build
```

Pour suspendre les sauvegardes planifiées, arrête puis désactive le timer. Une sauvegarde manuelle reste disponible.

```bash
sudo systemctl disable --now brawliprout-backup.timer
systemctl list-timers --all brawliprout-backup.timer
```

## Restaurer dans un volume de test

Dans le terminal SSH, choisis le chemin du `.sqlite3.gz` affiché par la sauvegarde. Garde son `.sha256` dans le même lot privé. La commande de restauration vérifie les deux fichiers, décompresse la base, contrôle SQLite, invalide toutes les sessions et demandes de sécurité restaurées, puis copie l’instantané dans un volume neuf. Le compte et son historique restent consultables après une nouvelle connexion dans le labo.

```bash
read -r -p 'Chemin absolu du fichier .sqlite3.gz : ' archive
sudo /usr/bin/python3 -Es /usr/local/libexec/brawliprout/brawliprout_backup.py restore "$archive"
read -r -p 'Nom du volume de test imprimé : ' lab_volume
lab_kind=test

check_lab_volume() {
    [[ "$lab_kind" == test || "$lab_kind" == production ]] || return 1
    [[ "$lab_volume" =~ ^brawliprout-restore-${lab_kind}-[a-f0-9]{32}$ ]] || return 1
    [[ "$(sudo docker volume inspect --format '{{index .Labels "brawliprout.restore"}}' "$lab_volume")" == "$lab_kind" ]]
}
launch_lab() {
    check_lab_volume || return 1
    lab up -d || return 1
    lab port app 8000
}
lab() {
    sudo env BRAWL_RESTORE_VOLUME="$lab_volume" BRAWL_HTTP_PORT=0 BRAWL_SECURE_COOKIES=0 \
        BRAWL_API_TOKEN= BRAWL_PLAYER_TAG= BRAWL_EMAIL_PROVIDER= RESEND_API_KEY= \
        BRAWL_EMAIL_CODE_SECRET= BRAWL_EMAIL_FROM= BRAWL_UMAMI_WEBSITE_ID= BRAWL_UMAMI_DOMAINS= \
        docker compose --env-file .env.example -p "brawliprout-labo-${lab_volume##*-}" \
        -f compose.yaml -f compose.restore.yaml "$@"
}
cd /home/ubuntu/BRAWLIPROUT
launch_lab
```

Si le conteneur `app` n’existe plus, reconstruis d’abord l’image de la version prévue pour la reprise. La restauration peut alors recevoir `--image brawliprout-prod-app` si cette image a été construite localement sous ce nom. L’outil refuse de télécharger une image pendant une restauration.

Ouvre un second PowerShell et utilise le port obtenu avec `lab port`. Le service de test écoute sur la boucle locale du VPS.

```powershell
$vps = 'ubuntu@IP_DU_VPS'
$portVps = Read-Host 'Port renvoyé par lab port'
ssh -N -L "127.0.0.1:8002:127.0.0.1:$portVps" $vps
```

Dans l’environnement de validation fictif, vérifie l’accueil, la connexion du compte de test, son favori, ses parties et ses droits. Une session créée avant la sauvegarde doit demander une nouvelle connexion. Arrête ensuite la copie avec `lab down`. Le volume externe reste disponible pour inspection. Sur un hôte Linux de test équipé de Docker, le scénario existant peut générer ses propres données fictives et vérifier ce parcours de bout en bout.

```bash
sudo python3 -m scripts.check_docker_beta --managed-backup
```

## Préparer une restauration de production

Effectue cette procédure en maintenance. Le candidat de production garde les comptes et les historiques. Toutes les sessions et demandes de code sont invalidées, les anciens mots de passe et emails de récupération sont neutralisés, les droits administrateur archivés sont retirés et les anciens profils principaux sont désélectionnés pour éviter de relancer leur collecte. Le fichier compressé d’origine reste disponible pour un rapprochement autorisé.

1. Identifie la dernière sauvegarde fiable. Assure-toi que le volume actuel est bien celui attendu. Dans le terminal SSH, demande une confirmation explicite, arrête le timer, coupe l’accès public et arrête l’application pour suspendre les écritures. Garde le conteneur arrêté et le volume d’origine pour le retour arrière.

```bash
cd /home/ubuntu/BRAWLIPROUT
compose_prod() {
    sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
(
    set -eu
    current_app=$(compose_prod ps --all -q app)
    current_volume=$(sudo docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}' "$current_app")
    test "$current_volume" = brawliprout-prod_data
    read -r -p 'Saisis RESTAURER pour placer Brawliprout en maintenance : ' answer
    test "$answer" = RESTAURER
    sudo systemctl stop brawliprout-backup.timer
    compose_prod stop caddy app
    sudo systemctl start brawliprout-backup@pre-deploy.service
)
```

La sauvegarde préalable doit réussir avant de poursuivre. Si le timer vient de lancer un travail, attends qu’il termine et relance la sauvegarde préalable. Si `app` a été supprimé alors que le volume d’origine existe encore, contrôle le volume avec `sudo docker volume inspect brawliprout-prod_data`, puis utilise `compose_prod create app` pour retrouver un conteneur arrêté. Si le site utilise déjà un volume de restauration, emploie la commande Compose et le nom du volume actuellement en service pour ces contrôles.

2. Crée un nouveau volume de production mis en quarantaine. Il faut donner la confirmation dédiée à cette opération. Contrôle le nom et le label du volume obtenu avant de l’utiliser.

```bash
read -r -p 'Chemin absolu du fichier .sqlite3.gz retenu : ' archive
read -r -p 'Saisis QUARANTAINE pour préparer les comptes restaurés : ' answer
sudo /usr/bin/python3 -Es /usr/local/libexec/brawliprout/brawliprout_backup.py \
    restore "$archive" --production-candidate --confirm "$answer"
read -r -p 'Nom du candidat de production imprimé : ' candidate
```

3. Contrôle ce volume dans le labo avec les mêmes fonctions et le tunnel PowerShell. Garde Supercell désactivé pendant ce contrôle. Vérifie les volumes et les historiques, et confirme que les anciennes sessions, les anciens mots de passe et les codes archivés sont refusés.

```bash
lab_volume="$candidate"
lab_kind=production
launch_lab
```

Avant la réouverture, rapproche les comptes avec une source récente et fiable ou vérifie l’identité de chaque utilisateur concerné. Supprime les enregistrements à exclure seulement après cette vérification. Pour rétablir les accès, inscris de nouveau des utilisateurs vérifiés ou attribue des identifiants neufs aux comptes dont l’identité et les coordonnées ont été confirmées. Rétablis les droits administrateur explicitement après confirmation de l’identité. Ne réinjecte pas de hash de mot de passe, de session, de code ni d’adresse de récupération issue uniquement de l’ancienne sauvegarde.

Pour inscrire un nouvel administrateur vérifié en accès privé, utilise le même labo avec Resend. Cette commande garde Supercell et Umami désactivés. Elle relit uniquement la configuration applicative lors du démarrage du conteneur. Vérifie le nom et le label du candidat avec `launch_lab` avant de continuer. Mets à jour le tunnel PowerShell si le port change.

```bash
lab_inscription() {
    check_lab_volume || return 1
    sudo env BRAWL_RESTORE_VOLUME="$lab_volume" BRAWL_HTTP_PORT=0 BRAWL_SECURE_COOKIES=0 \
        BRAWL_API_TOKEN= BRAWL_PLAYER_TAG= BRAWL_UMAMI_WEBSITE_ID= BRAWL_UMAMI_DOMAINS= \
        docker compose --env-file .env -p "brawliprout-labo-${lab_volume##*-}" \
        -f compose.yaml -f compose.restore.yaml "$@"
}
lab_inscription up -d --force-recreate app && lab_inscription port app 8000
```

Une fois le compte vérifié inscrit dans le labo, accorde les droits puis arrête le projet privé avant de monter le volume en production.

```bash
read -r -p 'Pseudo du nouvel administrateur vérifié dans le labo : ' admin_name
lab_inscription exec -T app python -m app.admin_access grant -- "$admin_name" && lab_inscription down
```

4. Après les contrôles, saisis une dernière confirmation pour démarrer la production avec la surcharge du nouveau volume.

```bash
compose_repris() {
    sudo env BRAWL_RESTORE_VOLUME="$candidate" docker compose -p brawliprout-prod \
        -f compose.yaml -f compose.prod.yaml -f compose.restore.yaml "$@"
}
(
    set -eu
    [[ "$candidate" =~ ^brawliprout-restore-production-[a-f0-9]{32}$ ]]
    test "$(sudo docker volume inspect --format '{{index .Labels "brawliprout.restore"}}' "$candidate")" = production
    compose_repris config --quiet
    read -r -p "Saisis le nom exact du volume $candidate pour rouvrir le site : " answer
    test "$answer" = "$candidate"
    compose_repris up -d
    compose_repris ps
)
```

Vérifie les réponses HTTPS, `/local`, la connexion vérifiée et la collecte comme dans le guide de mise en ligne. Enregistre le nouveau volume dans `BRAWL_BACKUP_VOLUME` avec `sudoedit /etc/brawliprout/backup.conf`. Garde la surcharge de volume dans tes futures commandes Compose. Une fois la nouvelle sauvegarde contrôlée, réactive le timer.

```bash
sudo systemctl start brawliprout-backup@pre-deploy.service
sudo systemctl enable --now brawliprout-backup.timer
systemctl list-timers --all brawliprout-backup.timer
```

Pour revenir en arrière, arrête `caddy` et `app` avec `compose_repris`, puis utilise `compose_prod up -d` pour reprendre le volume d’origine si celui-ci est sain. Remets le nom du volume d’origine dans la configuration de sauvegarde. Garde les deux volumes jusqu’à la fin des vérifications. Une copie en quarantaine ne doit jamais être ouverte publiquement avant la vérification des accès.

## Limite des copies locales

Gzip compresse les données et le SHA-256 vérifie les octets. Les copies locales restent sur le même VPS et peuvent disparaître avec son stockage. Une extension future pourra répliquer les lots vérifiés vers un stockage hors site chiffré, avec les clés gardées séparément, une rétention définie et un exercice de restauration régulier.
