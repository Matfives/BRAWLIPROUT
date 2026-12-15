# Chiffrer et récupérer les sauvegardes SQLite avec age

Quand le chiffrement est activé, chaque sauvegarde locale validée produit aussi un lot sous `/var/backups/brawliprout/encrypted/{daily,weekly,pre-deploy}/`. Chaque lot contient un fichier `.sqlite3.gz.age` et son `.sha256`. Les deux fichiers sont publiés ensemble après le succès de `age` et la vérification de leur empreinte. Les durées de conservation des trois catégories s’appliquent aux lots chiffrés.

Les sauvegardes gzip locales restent disponibles pour le parcours existant. Si `age` échoue, le service signale un échec et conserve la sauvegarde locale vérifiée. Le service d’externalisation prend exclusivement les lots chiffrés complets dans `encrypted/`. Les deux copies restent sur le même disque tant que le transfert n’a pas abouti. [Sauvegardes locales et rétention](sauvegardes-ovh.md) · [Configurer l’externalisation](sauvegardes-externalisees.md)

## Installer age

Sur Windows, ouvre PowerShell sur l’ordinateur de confiance.

```powershell
winget install --id FiloSottile.age --exact
age --version
```

Ouvre un nouveau terminal si la commande est ajoutée au `PATH` pendant l’installation. Sur Ubuntu, le paquet officiel de la distribution s’installe avec les commandes suivantes. [Installation de age](https://github.com/FiloSottile/age#installation)

```bash
sudo apt update
sudo apt install age
age --version
```

Pour une nouvelle clé dédiée, utilise `age` 1.4 ou plus récent sur le serveur et l’ordinateur de confiance. La version 1.4 génère des clés post-quantiques par défaut, dont le destinataire commence par `age1pq1`. Si le paquet Ubuntu est plus ancien, télécharge l’archive officielle adaptée à l’architecture et vérifie sa preuve Sigsum. Exemple avec l’archive officielle 1.4.0 sous Ubuntu x86-64. [Version 1.4.0 et preuves des binaires](https://github.com/FiloSottile/age/releases/tag/v1.4.0) · [Vérifier les binaires](https://github.com/FiloSottile/age#installation)

```bash
tar -xzf age-v1.4.0-linux-amd64.tar.gz
sudo install -o root -g root -m 0755 age/age age/age-keygen /usr/local/bin/
/usr/local/bin/age --version
```

## Créer la clé sur un ordinateur de confiance

Choisis un dossier hors du dépôt et des dossiers synchronisés, sur un disque chiffré. Sous PowerShell, crée le dossier et retire les autorisations héritées avant de générer la clé.

```powershell
$backupVault = Join-Path $env:LOCALAPPDATA 'Brawliprout-Recuperation'
New-Item -ItemType Directory -Path $backupVault -ErrorAction Stop | Out-Null
$backupSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls $backupVault /inheritance:r /grant:r "*${backupSid}:(OI)(CI)F"
if ($LASTEXITCODE -ne 0) { throw 'Impossible de protéger le dossier de récupération.' }
$ageIdentity = Join-Path $backupVault 'brawliprout-2026.agekey'
$ageRecipient = Join-Path $backupVault 'brawliprout-2026.agepub'
age-keygen -o $ageIdentity
if ($LASTEXITCODE -ne 0) { throw 'La génération de la clé age a échoué.' }
age-keygen -y $ageIdentity | Set-Content -LiteralPath $ageRecipient -Encoding ascii
if ($LASTEXITCODE -ne 0) { throw 'Impossible de dériver la clé publique.' }
```

Sous Linux, sur un ordinateur de confiance, les commandes équivalentes protègent le dossier en `0700` et la clé en `0600`.

```bash
umask 077
mkdir -m 0700 "$HOME/brawliprout-recuperation"
age-keygen -o "$HOME/brawliprout-recuperation/brawliprout-2026.agekey"
age-keygen -y "$HOME/brawliprout-recuperation/brawliprout-2026.agekey" \
    > "$HOME/brawliprout-recuperation/brawliprout-2026.agepub"
```

Conserve deux copies vérifiées de la clé privée sur deux supports chiffrés hors ligne, rangés séparément. Associe à chacune la date ou l’identifiant de la clé publique et garde les moyens d’ouvrir les supports séparément. Vérifie que chacune déchiffre un même lot fictif. Cette clé sert uniquement aux sauvegardes. Utilise tes clés SSH habituelles pour te connecter. [Utilisation des identités age](https://github.com/FiloSottile/age#usage)

## Activer le chiffrement sur un serveur de confiance

Installe le script de cette version selon le [guide des sauvegardes](sauvegardes-ovh.md#installer-sur-ubuntu). Dans `sudoedit /etc/brawliprout/backup.conf`, colle uniquement la ligne publique du fichier `.agepub` à la droite de `BRAWL_BACKUP_AGE_RECIPIENT=` et passe `BRAWL_BACKUP_AGE_ENABLED` de `0` à `1`. Le serveur reçoit uniquement le destinataire public. Vérifie la valeur sur le serveur contre l’original sur ton ordinateur de confiance.

```bash
sudo systemctl start brawliprout-backup@pre-deploy.service
sudo journalctl -u brawliprout-backup@pre-deploy.service -n 15 --no-pager
sudo find /var/backups/brawliprout/encrypted/pre-deploy -maxdepth 2 -type f -name '*.age'
```

La réserve disque et le délai existants s’appliquent aussi au chiffrement. Un échec laisse les lots précédents disponibles. Pour relancer le chiffrement d’un lot local existant, utilise son chemin affiché par le service. Cette commande retire une copie temporaire de SQLite après validation et publie le lot chiffré dans la catégorie correspondante. Elle lit le destinataire que tu indiques et refuse de remplacer un lot déjà publié.

```bash
read -r -p 'Chemin absolu du lot local .sqlite3.gz : ' archive
read -r -p 'Destinataire public age : ' recipient
sudo env BRAWL_BACKUP_AGE_ENABLED=1 BRAWL_BACKUP_AGE_RECIPIENT="$recipient" \
    /usr/bin/python3 -Es /usr/local/libexec/brawliprout/brawliprout_backup.py encrypt "$archive"
unset recipient
```

Ajoute `--root` avant `encrypt` si le service utilise un autre répertoire de sauvegarde.

## Récupérer après la perte du VPS

Pour un lot externalisé, le plan de reprise couvre le choix de la version S3, le téléchargement et la reconstruction privée sur un serveur neuf. [Plan de reprise](plan-reprise-activite.md)

1. Récupère le répertoire horodaté entier avec le fichier `.age` et son `.sha256`. Choisis un lot dont tu connais la provenance et la date. Après un incident, pars d’un lot antérieur à la compromission présumée. Le SHA-256 détecte les altérations de la copie et `age` vérifie le contenu lors du déchiffrement. La provenance du lot doit être vérifiée séparément.
2. Sur l’ordinateur de confiance, place le lot reçu sous le dossier privé. Depuis la racine du dépôt, lance `recover`. Cette commande vérifie l’empreinte, déchiffre, ouvre le gzip, contrôle le schéma SQLite, `integrity_check` et `foreign_key_check`, puis prépare la base en quarantaine. Le lot obtenu conserve les historiques et neutralise les sessions, les demandes de code et les anciens accès. Le résultat est un nouveau dossier horodaté contenant un `.sqlite3.gz` et son `.sha256`.

```powershell
$ageArchive = Read-Host 'Chemin du fichier .sqlite3.gz.age'
$recoveryOutput = Join-Path $backupVault 'reprise'
py -m scripts.brawliprout_backup recover $ageArchive --identity $ageIdentity --output $recoveryOutput
if ($LASTEXITCODE -ne 0) { throw 'La récupération a échoué.' }
```

La même commande fonctionne sous Ubuntu avec `python3` à la place de `py`. Les fichiers de travail restent dans le répertoire privé de récupération pendant l’opération. Garde le lot de récupération sur un disque chiffré et retire les fichiers en clair une fois la reprise vérifiée.

3. Prépare un serveur neuf, reconstruis l’image de la version prévue pour la reprise avec `sudo docker compose --env-file .env.example -p brawliprout-prod -f compose.yaml build app` et installe les scripts de sauvegarde. Depuis PowerShell, remplace l’adresse d’exemple et transfère uniquement les deux fichiers du lot **déjà mis en quarantaine**. La clé privée reste sur l’ordinateur de confiance.

```powershell
$newVps = 'ubuntu@203.0.113.10'
$recoveredName = Split-Path -Leaf (Split-Path -Parent $ageArchive)
$recoveredArchive = Join-Path (Join-Path $recoveryOutput $recoveredName) "$recoveredName.sqlite3.gz"
ssh $newVps 'install -d -m 0700 "$HOME/brawliprout-import"'
if ($LASTEXITCODE -ne 0) { throw 'Impossible de préparer le dossier privé sur le nouveau serveur.' }
scp $recoveredArchive "$recoveredArchive.sha256" "${newVps}:brawliprout-import/"
if ($LASTEXITCODE -ne 0) { throw 'Le transfert du lot de récupération a échoué.' }
```

4. Sur le nouveau serveur, indique le nom horodaté du lot. Les deux fichiers sont copiés avec les droits `0600` dans un nouveau dossier appartenant à `root`. La restauration crée un volume indépendant. Vérifie le site en privé avant toute bascule vers le volume restauré. [Contrôler et utiliser un volume en quarantaine](sauvegardes-ovh.md#préparer-une-restauration-de-production)

```bash
read -r -p 'Nom du lot horodaté : ' stamp
if [[ "$stamp" =~ ^brawliprout-[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{2}-[0-9]{2}-[0-9]{2}\.[0-9]{6}Z$ ]]; then
    lot="/var/backups/brawliprout-recovery/$stamp"
    archive="$stamp.sqlite3.gz"
    sudo install -d -m 0700 /var/backups/brawliprout-recovery &&
        sudo mkdir -m 0700 "$lot" &&
        sudo install -m 0600 "$HOME/brawliprout-import/$archive" "$HOME/brawliprout-import/$archive.sha256" "$lot/" &&
        sudo /usr/bin/python3 -Es /usr/local/libexec/brawliprout/brawliprout_backup.py restore "$lot/$archive" \
            --image brawliprout-prod-app --production-candidate --confirm QUARANTAINE
else
    printf 'Nom de lot invalide.\n' >&2
fi
```

Après vérification, retire les copies de travail en clair, y compris les fichiers importés sur le nouveau serveur. Reprends l’étape de rapprochement des accès du guide OVHcloud avant la réouverture publique.

## Renouveler la clé et retrouver les anciens lots

Lors d’une rotation, génère la nouvelle paire sur l’ordinateur de confiance. Remplace la seule valeur publique dans `backup.conf`, lance une sauvegarde et vérifie une récupération avec la nouvelle identité. Garde les anciennes clés privées associées à leurs dates tant que leurs lots existent. Une rotation vise les sauvegardes suivantes. Les lots existants restent liés à leur clé d’origine.

Les anciens lots `.sqlite3.gz` suivent le parcours de restauration local du guide OVHcloud. Les anciens lots `.age` nécessitent la clé privée qui leur correspond et une version de `age` compatible.

Si les deux copies d’une clé privée sont perdues, les lots chiffrés avec cette clé sont irrécupérables. Il faut alors repartir d’un autre lot restaurable ou d’une sauvegarde locale encore disponible.
