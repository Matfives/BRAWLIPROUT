# Mettre BRAWLIPROUT en ligne sur une VM Oracle

L’exemple utilise Ubuntu 24.04 LTS et le nom `brawliprout.example.net`. Remplace ce nom et l’IP d’exemple par les tiens.

## PowerShell — préparer la clé SSH

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.ssh" | Out-Null
$sshKey = "$env:USERPROFILE\.ssh\brawliprout-oracle"
if (-not (Test-Path -LiteralPath $sshKey)) {
    ssh-keygen -t ed25519 -f $sshKey
}
Get-Content "$sshKey.pub"
```

## Console Oracle et DNS

1. Dans la région principale du compte, crée une instance Ubuntu 24.04 LTS pour Arm avec la forme `VM.Standard.A1.Flex`. Choisis par exemple 1 OCPU et 6 Go si la console confirme l’éligibilité **Always Free** de la configuration et le quota de volume de démarrage disponible. Colle la clé SSH publique affichée par PowerShell. [Ressources Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
2. Attribue une IPv4 publique dans un sous-réseau public du VCN. Sa table de routage doit diriger `0.0.0.0/0` vers une passerelle Internet. Dans les règles entrantes avec état du sous-réseau ou du groupe de sécurité de la VM, autorise TCP **80 et 443** depuis Internet et limite TCP **22** à l’IPv4 publique de ton poste (`/32`). Vérifie aussi les autres règles rattachées à la VM et son pare-feu éventuel. Le port 8000 sert uniquement aux échanges entre Caddy et Uvicorn. Garde la sortie Internet disponible pour les dépôts, le DNS, Supercell et les certificats. [Réseau et règles OCI](https://docs.oracle.com/en-us/iaas/Content/Security/Reference/networking_security.htm) · [Pare-feu Docker](https://docs.docker.com/engine/network/packet-filtering-firewalls/)
3. Crée chez ton fournisseur DNS un enregistrement **A** pour le nom du site vers l’IPv4 publique de la VM. Caddy utilise ce nom et les ports 80 et 443 pour obtenir et renouveler le certificat. [HTTPS automatique de Caddy](https://caddyserver.com/docs/automatic-https)

## PowerShell — connexion et copie facultative

```powershell
$vm = "ubuntu@203.0.113.10"
ssh -i $sshKey $vm
```

Pour reprendre ton historique, ouvre un second terminal PowerShell dans le dépôt. Crée une sauvegarde cohérente de la base utilisée sur le PC, puis transfère-la. Si tu as configuré `BRAWL_DB_PATH`, utilise ce fichier comme source.

```powershell
$sshKey = "$env:USERPROFILE\.ssh\brawliprout-oracle"
$vm = "ubuntu@203.0.113.10"
.\.venv\Scripts\python.exe -m app.sqlite_backup .\battles.sqlite3 .\brawliprout-transfert.sqlite3
if ($LASTEXITCODE -eq 0) {
    scp -i $sshKey .\brawliprout-transfert.sqlite3 "${vm}:~/brawliprout-transfert.sqlite3"
}
```

## VM par SSH — installer Docker et configurer le site

Sur l’Ubuntu neuf, installe Docker Engine et le plugin Compose depuis le dépôt officiel. [Installation Docker sur Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl git nano
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fLsS -o /etc/apt/keyrings/docker.asc https://download.docker.com/linux/ubuntu/gpg
sudo chmod 0644 /etc/apt/keyrings/docker.asc
docker_codename="$(. /etc/os-release && printf '%s' "$VERSION_CODENAME")"
printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' \
    "$(dpkg --print-architecture)" "$docker_codename" | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker compose version
```

Depuis la VM, relève l’IPv4 de sortie avec la commande ci-dessous. Autorise cette adresse lorsque tu crées le jeton sur le portail Supercell. Saisis le jeton uniquement dans le `.env` de la VM et renseigne `BRAWL_HOSTNAME=brawliprout.example.net` avec ton vrai nom DNS. `BRAWL_PLAYER_TAG` est facultatif. [Portail officiel Brawl Stars](https://developer.brawlstars.com/) · [Service IPv4 utilisé](https://www.ipify.org/)

```bash
curl -4fsS https://api.ipify.org
printf '\n'
git clone --branch main https://github.com/Matfives/BRAWLIPROUT.git
cd BRAWLIPROUT
if [ ! -e .env ]; then
    install -m 0600 .env.example .env
fi
chmod 600 .env
nano .env
```

Dans le terminal SSH, définis la commande pour ce projet de production.

```bash
compose_prod() {
    sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
compose_prod config --quiet
```

### Choisir une base neuve ou reprendre l’historique

**Base neuve.** Passe au démarrage. Compose crée le volume SQLite vide au premier lancement.

**Reprise.** Avant le premier démarrage, restaure la sauvegarde transférée dans le volume vide. La commande lance uniquement la restauration, refuse d’écraser une base existante et donne le fichier au compte qui exécutera l’application.

```bash
chmod 600 "$HOME/brawliprout-transfert.sqlite3"
compose_prod run --rm --build --no-deps -T --user 0:0 \
    -v "$HOME/brawliprout-transfert.sqlite3:/backup.sqlite3:ro" \
    app sh -c 'python -m app.sqlite_backup /backup.sqlite3 /data/battles.sqlite3 && chown 10001:10001 /data/battles.sqlite3'
```

### Démarrer et vérifier

Après vérification de la configuration et, pour une reprise, après une restauration réussie, démarre le serveur et son collecteur.

```bash
compose_prod up -d --build
compose_prod ps
compose_prod logs -f caddy app
```

Caddy publie les ports 80 et 443. La production force les cookies Secure et ferme `/local`. Garde les volumes du projet pour retrouver SQLite et les certificats lors des mises à jour.

Depuis PowerShell, vérifie que le DNS renvoie l’IP de la VM puis que le site répond avec un certificat accepté. Recherche un tag réel sur le site et vérifie dans les logs de la VM que le profil et le journal ont été reçus.

```powershell
Resolve-DnsName brawliprout.example.net -Type A
curl.exe -fsS -o NUL -w "HTTP %{http_code}\n" https://brawliprout.example.net/
```
