# Reprendre BRAWLIPROUT après la perte du VPS

La reprise utilise le dépôt de confiance, les lots SQLite chiffrés sur S3, une identité S3 de lecture indépendante et la clé privée `age`. Le téléchargement et le déchiffrement se font sur le poste de confiance. Le nouveau serveur reçoit les deux fichiers du lot SQLite déjà mis en quarantaine. Il reconstruit l’image Docker et importe le lot dans un volume neuf. [Checklist d’urgence](checklist-reprise.md)

## Avant un incident

Conserve hors du VPS la référence Git approuvée, ce guide, les coordonnées du stockage et le préfixe, l’accès d’administration au bucket et l’identité de restauration. Garde deux copies protégées de la clé privée `age` et teste leur lecture. Conserve séparément des preuves de dépôt, par exemple la date, la clé S3, les deux identifiants de version et l’empreinte contrôlée par une machine indépendante. Garde aussi les moyens de récupérer les accès à l’hébergeur, au DNS, à GitHub, à Supercell et au fournisseur email. [Gérer les identités S3 et la rétention](sauvegardes-externalisees.md) · [Conserver les clés age](sauvegardes-chiffrees.md)

Prévois un poste Windows ou Linux de confiance avec Python 3.11 ou ultérieur, `age`, Git, OpenSSH et un espace de travail privé sur disque chiffré. Il faut de l’espace pour le lot chiffré, le SQLite décompressé, sa reconstruction SQLite et le lot en quarantaine. Le serveur vierge utilise Ubuntu avec un Docker Compose qui accepte `!override` pour la surcharge des ports de Caddy. [Installer age](sauvegardes-chiffrees.md#installer-age) · [Installer Docker sur Ubuntu](deploiement-ovh.md#4-terminal-ssh--installer-docker-et-configurer-le-site) · [Surcharges de ports Compose](https://docs.docker.com/reference/compose-file/merge/#replace-value)

L’objectif est un **RPO de 24 h** entre le sinistre et le dernier lot dont la provenance et la récupération sont vérifiées. Le **RTO indicatif est de 2 h** entre le début de l’interruption et la réouverture publique vérifiée. Ces objectifs dépendent de la taille des données, du débit, de la disponibilité des accès et de la vérification humaine. Un exercice local mesure son propre parcours jusqu’au service privé.

## 1. Contenir l’incident

Depuis un poste sain, révoque les accès compromis, en particulier l’identité d’envoi S3 et les jetons applicatifs. Préserve les versions distantes, leurs rétentions et les journaux côté stockage depuis le compte d’administration. Note l’heure de découverte et la première date plausible de compromission. Garde le nouveau serveur en accès SSH limité et les ports publics 80 et 443 fermés pendant l’enquête et la validation.

### Choisir un lot dont la provenance est établie

Choisis un lot antérieur à la compromission présumée. Rapproche les deux versions de l’inventaire indépendant, de l’historique de rétention et des journaux du fournisseur. Compare l’empreinte conservée hors serveur si elle existe. Le SHA-256 détecte un changement des octets par rapport à une valeur de référence. Le chiffrement `age` rend le contenu lisible au détenteur de la clé privée et vérifie l’intégrité lors du déchiffrement. Une personne qui possède la clé publique peut créer un autre lot chiffré, avec son propre manifeste et sa propre clé S3. Une paire cohérente en apparence doit donc passer le contrôle de provenance. Si aucun lot ne satisfait ce contrôle, maintiens le service fermé et poursuis l’investigation. [Format age](https://age-encryption.org/v1) · [Versions d’objets S3](https://docs.aws.amazon.com/AmazonS3/latest/API/API_ListObjectVersions.html)

## 2. PowerShell sur le poste de confiance — télécharger et déchiffrer

Pour les lots contenant des relevés Classé V2, le validateur doit reconnaître la table facultative `ranked_profile_points`. Vérifie la [version des outils de reprise](sauvegardes-ovh.md#classe-v2) sur le poste de confiance et sur l’hôte. L’absence de la table dans les lots plus anciens est normale.

Utilise un checkout sain du dépôt à la version Git approuvée. Depuis ce checkout, prépare un espace privé sur le disque chiffré. L’exemple utilise `%LOCALAPPDATA%`. Adapte-le si ton volume chiffré se trouve ailleurs.

```powershell
$vault = Join-Path $env:LOCALAPPDATA ('brawliprout-reprise-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $vault -ErrorAction Stop | Out-Null
$operator = (whoami).Trim()
icacls.exe $vault '/inheritance:r' '/grant:r' "${operator}:(OI)(CI)F"
if ($LASTEXITCODE -ne 0) { throw 'Impossible de protéger le dossier de reprise.' }
py -m venv (Join-Path $vault 'venv')
if ($LASTEXITCODE -ne 0) { throw 'Impossible de créer le venv.' }
$recoveryPython = Join-Path $vault 'venv\Scripts\python.exe'
& $recoveryPython -m pip install -r requirements-offsite.txt
if ($LASTEXITCODE -ne 0) { throw "Impossible d’installer le client S3." }
$credentialFile = Join-Path $vault 'recovery-credentials.json'
notepad.exe $credentialFile
```

Saisis `access_key_id` et `secret_access_key` dans ce fichier JSON, avec `session_token` si nécessaire. Sur Linux de confiance, crée l’équivalent avec `umask 077`, `mkdir -m 700`, `python3 -m venv` et un fichier d’identifiants à `0600`. Les politiques du compte de restauration autorisent la liste dans le préfixe et la lecture. Le mode versionné demande aussi `s3:ListBucketVersions` et `s3:GetObjectVersion`. [Permissions de lecture S3](https://docs.aws.amazon.com/AmazonS3/latest/API/API_GetObject.html)

```powershell
$env:BRAWL_RECOVERY_ENDPOINT = Read-Host 'Origine HTTPS du stockage'
$env:BRAWL_RECOVERY_REGION = Read-Host 'Région S3'
$env:BRAWL_RECOVERY_BUCKET = Read-Host 'Bucket'
$env:BRAWL_RECOVERY_PREFIX = 'brawliprout'
& $recoveryPython -m scripts.brawliprout_recovery --credentials $credentialFile list
if ($LASTEXITCODE -ne 0) { throw 'Inventaire S3 indisponible.' }
```

Si le stockage propose des versions, relance `list --versions`. Le libellé « complet » indique que la liste contient les deux noms attendus, avec leurs tailles. Contrôle séparément quelles versions vont ensemble et leur provenance. `--tier daily`, `--tier weekly` et `--tier pre-deploy` réduisent un inventaire volumineux.

```powershell
& $recoveryPython -m scripts.brawliprout_recovery --credentials $credentialFile list --versions
if ($LASTEXITCODE -ne 0) { throw 'Inventaire des versions indisponible.' }
```

Renseigne l’identifiant complet `catégorie/horodatage/SHA-256`. Dans l’exemple, les deux versions sont facultatives ensemble, ainsi que l’empreinte issue du journal indépendant. Pour un stockage versionné, préfère les deux versions explicitement vérifiées.

```powershell
$lotId = Read-Host 'Identifiant du lot dont la provenance est établie'
$archiveVersion = Read-Host "Version S3 de l’archive, ou vide"
$manifestVersion = Read-Host 'Version S3 du manifeste, ou vide'
if ([bool]$archiveVersion -ne [bool]$manifestVersion) { throw 'Renseigne les deux versions ensemble.' }
$expected = Read-Host 'SHA-256 indépendant, ou vide'
$selection = @()
if ($archiveVersion) { $selection += "--archive-version=$archiveVersion", "--manifest-version=$manifestVersion" }
if ($expected) { $selection += "--expected-sha256=$expected" }
$download = Join-Path $vault 'chiffre'
& $recoveryPython -m scripts.brawliprout_recovery --credentials $credentialFile download $lotId --output $download @selection
if ($LASTEXITCODE -ne 0) { throw 'Lot non récupéré. Contrôle le fournisseur ou choisis un autre lot vérifié.' }
$stamp = ($lotId -split '/')[1]
$encrypted = Join-Path (Join-Path $download $stamp) "$stamp.sqlite3.gz.age"
$identity = Read-Host 'Chemin de la clé privée age hors serveur'
$quarantine = Join-Path $vault 'quarantaine'
& $recoveryPython -m scripts.brawliprout_backup recover $encrypted --identity $identity --output $quarantine
if ($LASTEXITCODE -ne 0) { throw 'Le déchiffrement ou la validation SQLite a échoué.' }
$archive = Join-Path (Join-Path $quarantine $stamp) "$stamp.sqlite3.gz"
```

Le téléchargement utilise HTTPS et la vérification du certificat. `BRAWL_RECOVERY_CA_FILE` accepte un fichier absolu d’autorités privées approuvées. Les délais de connexion et de lecture sont respectivement de 5 et 30 secondes par défaut (`BRAWL_RECOVERY_CONNECT_TIMEOUT`, `BRAWL_RECOVERY_READ_TIMEOUT`). Le téléchargement contrôle un délai total de 900 s entre les lectures, une taille maximale de 4 096 Mio et une réserve locale de 64 Mio (`BRAWL_RECOVERY_TIMEOUT_SECONDS`, `BRAWL_RECOVERY_MAX_MIB`, `BRAWL_RECOVERY_MIN_FREE_MIB`). Le manifeste est limité à 256 octets. L’inventaire est borné à 20 pages. En cas d’interruption ou d’échec, relance sur le même espace. Un lot déjà publié demande un autre dossier de sortie.

`recover` contrôle le format gzip, la version de schéma reconnue pour la reprise, `integrity_check` et `foreign_key_check`. Il refuse les vues, tables virtuelles et déclencheurs inconnus. La quarantaine préserve les comptes et leurs identifiants, les archives, les relevés, les favoris, les objectifs et les collections. Elle efface les sessions, demandes de code et droits administrateur d’origine, bloque les anciens mots de passe et retire les emails et profils principaux. Les fichiers d’origine, les exécutables et les secrets applicatifs restent hors de la reconstruction. Après un incident, examine aussi les données métier suspectes et cite la preuve de provenance lors de la décision de reprise.

## 3. Ubuntu vierge — reconstruire et importer

Installe Docker Engine et Compose sur le nouveau serveur, ouvre uniquement SSH à ton poste et vérifie la nouvelle empreinte d’hôte depuis la console de l’hébergeur. Clone la référence approuvée. Prépare un nouveau `.env` avec un secret de code généré sur place. Renseigne le domaine prévu dans `BRAWL_HOSTNAME`, même avant la bascule DNS. Le profil de contrôle privé utilisera son propre nom local. [Première connexion et Docker](deploiement-ovh.md#3-powershell--ouvrir-la-première-session-ssh)

```bash
( umask 022; git clone https://github.com/Matfives/BRAWLIPROUT.git )
cd BRAWLIPROUT
read -r -p 'Référence Git approuvée : ' release_ref
git switch --detach "$release_ref"
(
    set -eu
    set -o noclobber
    umask 077
    { sed '/^BRAWL_EMAIL_CODE_SECRET=/d' .env.example; printf '\nBRAWL_EMAIL_CODE_SECRET=%s\n' "$(openssl rand -hex 32)"; } > .env
)
nano .env
sudo docker compose --env-file .env.example -p brawliprout-reprise -f compose.yaml build app
install -d -m 0700 "$HOME/brawliprout-import"
```

Crée de nouveaux accès auprès des fournisseurs. Prévois une clé d’envoi Resend neuve pour le contrôle de l’inscription par le futur administrateur. Le jeton Supercell pourra être introduit après les contrôles privés, une fois la nouvelle IPv4 de sortie autorisée. Mets uniquement la clé publique `age` et les futurs identifiants d’envoi sur le serveur, selon la documentation des sauvegardes. L’identité S3 de lecture et la clé privée `age` restent sur le poste de confiance.

Depuis PowerShell, transfère les deux fichiers déjà mis en quarantaine par SSH. Remplace l’adresse de documentation par celle du nouveau serveur.

```powershell
$newServer = 'ubuntu@203.0.113.10'
scp $archive "$archive.sha256" "${newServer}:brawliprout-import/"
if ($LASTEXITCODE -ne 0) { throw 'Import SSH incomplet.' }
```

Sur Ubuntu, place ces deux fichiers dans un nouveau dossier privé, puis importe le lot dans un volume neuf. La commande de restauration revérifie le fichier et la quarantaine avant la création du volume. Note le nom attribué au volume.

```bash
read -r -p 'Nom du lot horodaté : ' stamp
if [[ "$stamp" =~ ^brawliprout-[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}\.[0-9]{6}Z$ ]]; then
    lot="/var/backups/brawliprout-recovery/$stamp"
    archive="$stamp.sqlite3.gz"
    sudo install -d -m 0700 /var/backups/brawliprout-recovery &&
        sudo mkdir -m 0700 "$lot" &&
        sudo install -m 0600 "$HOME/brawliprout-import/$archive" "$HOME/brawliprout-import/$archive.sha256" "$lot/" &&
        sudo python3 -m scripts.brawliprout_backup restore "$lot/$archive" \
            --image brawliprout-reprise-app --production-candidate --confirm QUARANTAINE
else
    printf 'Nom de lot invalide.\n' >&2
fi
```

## 4. Contrôler Caddy, les données et les comptes en privé

Saisis le nom du volume créé. Le projet de contrôle expose Caddy sur `127.0.0.1:8443`. Compose fixe les cookies `Secure`, ferme `/local` et garde le port Uvicorn privé. Les collecteurs Brawl Stars restent à l’arrêt pendant les contrôles grâce au jeton vide.

```bash
read -r -p 'Volume restauré : ' candidate
check_candidate() {
    [[ "$candidate" =~ ^brawliprout-restore-production-[a-f0-9]{32}$ ]] &&
        [[ "$(sudo docker volume inspect --format '{{index .Labels "brawliprout.restore"}}' "$candidate")" == production ]]
}
prive() {
    check_candidate || return 1
    sudo env BRAWL_RESTORE_VOLUME="$candidate" BRAWL_API_TOKEN= BRAWL_PLAYER_TAG= BRAWL_RECOVERY_HTTPS_PORT=8443 \
        docker compose --env-file .env -p brawliprout-reprise -f compose.yaml -f compose.prod.yaml \
        -f compose.restore.yaml -f compose.recovery.yaml "$@"
}
prive config --quiet && prive up -d --no-build && prive ps
prive cp caddy:/data/caddy/pki/authorities/local/root.crt "$HOME/brawliprout-import/caddy-reprise.crt"
```

Depuis PowerShell, ouvre le tunnel et garde cette fenêtre ouverte. Dans une seconde fenêtre, télécharge le certificat par le SSH vérifié et limite sa confiance au contrôle. Vérifie que le site répond et que `/local/tableau-de-bord` renvoie `404`.

```powershell
ssh -N -o ExitOnForwardFailure=yes -L '127.0.0.1:8443:127.0.0.1:8443' $newServer
```

```powershell
$caFile = Join-Path $vault 'caddy-reprise.crt'
scp "${newServer}:brawliprout-import/caddy-reprise.crt" $caFile
if ($LASTEXITCODE -ne 0) { throw 'Certificat privé indisponible.' }
$tls = @('--noproxy', '*', '--cacert', $caFile, '--resolve', 'brawliprout-recovery.localhost:8443:127.0.0.1')
curl.exe @tls --output NUL --write-out "%{http_code}\n" 'https://brawliprout-recovery.localhost:8443/'
curl.exe @tls --output NUL --write-out "%{http_code}\n" 'https://brawliprout-recovery.localhost:8443/local/tableau-de-bord'
```

Dans la session SSH, contrôle les relations et les comptes avant toute nouvelle inscription. Compare les comptes et leurs IDs, les parties, les relevés, les favoris, les objectifs et les skins aux mesures connues du lot choisi. Une fonctionnalité jamais utilisée peut avoir une table absente.

```bash
prive exec -T app python - <<'PY'
from contextlib import closing
from pathlib import Path
from app.sqlite_backup import APPLICATION_TABLES, SAVED_AUTH_TABLES, open_read_only, verify_database

path = Path('/data/battles.sqlite3')
verify_database(path, quarantine=True)
with closing(open_read_only(path)) as db:
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
    assert db.execute('PRAGMA foreign_key_check').fetchone() is None
    for table in sorted(APPLICATION_TABLES & names):
        value = db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        if table in (*SAVED_AUTH_TABLES, 'brawliprout_admins'):
            assert value == 0
        print(f'{table} : {value}')
    columns = {row[1] for row in db.execute('PRAGMA table_info(brawliprout_accounts)')}
    checks = "password_hash <> '!restauration-bloquee'"
    for column in ('email', 'email_key', 'email_verified_at', 'primary_tag', 'primary_name'):
        if column in columns:
            checks += f' OR {column} IS NOT NULL'
    assert db.execute(f'SELECT 1 FROM brawliprout_accounts WHERE {checks}').fetchone() is None
    print('Identifiants conservés :', [row[0] for row in db.execute('SELECT id FROM brawliprout_accounts ORDER BY id')])
PY
```

**Premier administrateur.** Depuis un profil de navigateur temporaire qui fait confiance uniquement à la CA privée de ce contrôle, ouvre `https://brawliprout-recovery.localhost:8443` par le tunnel. Si le navigateur ne résout pas ce nom, associe-le à `127.0.0.1` sur le poste de contrôle. Configure les nouveaux identifiants Resend dans le `.env` du serveur puis recrée le conteneur app avec `prive up -d --force-recreate app`. Inscris un nouveau compte avec une adresse sous ton contrôle, un pseudo inédit et un mot de passe unique. Vérifie l’adresse en suivant le parcours d’inscription normal. Accorde ensuite les droits depuis le serveur et vérifie `/admin` avec ce compte. Retire la confiance à la CA privée et ferme le tunnel à la fin de l’essai.

```bash
read -r -p 'Pseudo du nouveau compte vérifié : ' admin_name
prive exec -T app python -m app.admin_access grant -- "$admin_name"
```

**Comptes récupérés.** Garde les anciennes identités bloquées jusqu’à un rapprochement individuel autorisé. Vérifie l’identité de la personne par un canal indépendant. La récupération par email ne peut fonctionner qu’après un nouveau rattachement vérifié. La version actuelle permet de créer un nouveau compte vérifié. Le transfert des données vers ce compte demande un rapprochement distinct. Garde la trace de chaque décision et évite de réattribuer un compte au seul vu de son pseudo ou de son tag Brawl Stars.

## 5. Décider de la réouverture et préparer le retour arrière

Confirme la provenance, les comptes et accès, les volumes, les contrôles SQLite et la nouvelle administration. Prépare un lot indépendant du candidat contrôlé. Vérifie le domaine, la nouvelle IPv4 autorisée par Supercell, la configuration des cookies et l’identité Resend. Mets à jour la configuration du timer de sauvegarde avec le projet et le volume choisis. Valide également les droits d’envoi S3 et le premier lot distant depuis la machine de confiance.

Après validation et décision de réouverture, arrête le projet privé sans retirer le volume. Suis ensuite le guide OVHcloud pour le DNS et les ports publics. Lance Caddy avec `compose.prod.yaml` et `compose.restore.yaml`, le volume validé et `BRAWL_HOSTNAME` renseigné. Garde `compose.restore.yaml` dans les commandes ultérieures qui utilisent ce volume. Vérifie le certificat public, les redirections, les cookies, l’administration et la collecte. [Déploiement HTTPS et vérifications](deploiement-ovh.md)

```bash
public() {
    check_candidate || return 1
    sudo env BRAWL_RESTORE_VOLUME="$candidate" docker compose --env-file .env -p brawliprout-prod \
        -f compose.yaml -f compose.prod.yaml -f compose.restore.yaml "$@"
}
public config --quiet && prive down && public up -d --build && public ps
```

En cas d’échec, coupe l’accès public et lance `public stop caddy app`. Conserve le volume candidat pour le diagnostic. Reviens à la page de maintenance, ou restaure un autre lot dont la provenance est établie dans un nouveau volume et reprends les contrôles privés. Préserve les lots chiffrés et les journaux d’incident. Retire les copies de travail en clair du poste et du serveur à l’issue du contrôle, selon ta politique de conservation.

## Exercer la reprise

Sur un Ubuntu de test avec Docker Compose, `age`, OpenSSL, `curl` et Python, lance l’exercice depuis le dépôt. Il crée deux projets jetables avec un stockage S3 HTTPS simulé. Il détruit le projet source, son volume et ses reçus avant le téléchargement, refuse le lot récent corrompu et sélectionne explicitement un lot antérieur. Le rapport compare les lignes, les identifiants et les relations, compte les accès neutralisés et mesure les étapes jusqu’à Caddy privé. L’inscription du nouvel administrateur utilise un expéditeur fictif.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-offsite.txt
sudo .venv/bin/python -u -m scripts.check_disaster_recovery
```

Le job GitHub Actions **Exercice de reprise après perte du VPS** lance ce scénario avec deux projets Docker isolés sur le même runner. Le rapport affiché ne contient que des mesures et des identifiants fictifs. L’exercice laisse la vérification du fournisseur S3 réel, du DNS, de l’envoi d’emails et du certificat public à un environnement de préproduction.

### Mesures de l’exercice du 13 décembre 2026

Deux VM Ubuntu ont servi à l’exercice. La VM source a été arrêtée après le retrait de ses volumes et de ses reçus. Le stockage HTTPS simulé est resté disponible sur le poste Windows. Le lot récent altéré a été refusé et le lot vérifié de **5 h 02** a été restauré sur l’autre VM. Les mesures portent sur une petite base fictive et des images de base déjà téléchargées.

| Étape mesurée | Durée |
| --- | ---: |
| Téléchargement du lot retenu | 13 ms |
| Déchiffrement `age` | 37 ms |
| Contrôles SQLite et quarantaine | 22 ms |
| Reconstruction de l’image, import et validation HTTPS privée | 58,6 s |
| De la mise hors ligne de la source à la fin de la reprise privée | 65,4 s |

| Données contrôlées | Lot retenu | Candidat en quarantaine |
| --- | ---: | ---: |
| Comptes et identifiants | 2 | 2 |
| Parties archivées | 1 | 1 |
| Relevés compte, brawler et prestige | 1 de chaque | 1 de chaque |
| Favoris et objectifs | 1 de chaque | 1 de chaque |
| Skins déclarés et observés | 1 de chaque | 1 de chaque |
| Sessions, vérifications email, demandes de changement d’email et de suppression | 3, 4, 1, 1 | 0 |
| Droits administrateurs, mots de passe utilisables, emails et profils principaux | 2, 2, 1, 1 | 0 |

Les identifiants, les lignes conservées et les relations SQLite ont été comparés avant l’inscription du nouvel administrateur fictif. La partie supplémentaire du lot récent reste hors du candidat. En situation réelle, la sélection d’un lot fiable, le renouvellement des accès, le rapprochement des comptes et la décision de réouverture restent des interventions humaines.

L’exercice automatisé du workflow a aussi réussi sur un seul hôte Ubuntu avec deux projets Docker isolés. Il a duré **99,8 s** depuis la création de la source fictive, dont **58,4 s** après sa disparition. Ces mesures locales établissent le fonctionnement du parcours avec son jeu de données de test.
