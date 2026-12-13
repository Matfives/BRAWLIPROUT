# Déployer BRAWLIPROUT sur un VPS OVHcloud

Ce guide suit un **VPS-1 sous Ubuntu 24.04 LTS** depuis un PC Windows. Remplace l’IPv4 `203.0.113.10` et le nom `brawliprout.example.net` par les tiens.

## 1. PowerShell — préparer ta clé SSH

Si `Get-Command ssh, scp, ssh-keygen` ne trouve pas les commandes, ajoute **Client OpenSSH** dans les fonctionnalités facultatives de Windows. [OpenSSH pour Windows](https://learn.microsoft.com/fr-fr/windows-server/administration/openssh/openssh_install_firstuse)

```powershell
$sshKey = Join-Path $env:USERPROFILE '.ssh\brawliprout-ovh'
New-Item -ItemType Directory -Force (Split-Path -Parent $sshKey) | Out-Null
if (-not (Test-Path -LiteralPath $sshKey)) {
    ssh-keygen -t ed25519 -f $sshKey
    if ($LASTEXITCODE -ne 0) { throw 'La création de la clé SSH a échoué.' }
}
Get-Content -LiteralPath "$sshKey.pub"
```

Utilise la ligne du fichier `.pub` pour installer la clé. Garde la clé privée sur ton PC.

## 2. Espace client OVHcloud — préparer le VPS

Dans **Bare Metal Cloud › VPS**, sélectionne le VPS-1 et son image **Ubuntu 24.04 LTS**. Si l’installation propose une clé SSH, colle la clé publique. Une fois le serveur livré, relève son IPv4 publique dans la fiche du VPS. La console KVM de cette fiche permet d’accéder au serveur si SSH est indisponible. [Offres VPS OVHcloud](https://www.ovhcloud.com/fr/vps/) · [Premiers pas sur un VPS](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/starting-with-a-vps)

Pour le contrôle privé, garde les ports web fermés. Si le pare-feu OVHcloud est actif, autorise **TCP 22** depuis l’IPv4 publique de ton PC et conserve la règle du trafic TCP établi. [Pare-feu réseau OVHcloud](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/dedicated-servers/firewall-network)

## 3. PowerShell — ouvrir la première session SSH

```powershell
$vps = 'ubuntu@203.0.113.10'
ssh -i $sshKey -o IdentitiesOnly=yes $vps
```

À la première connexion, vérifie l’empreinte du serveur avant de l’accepter. La commande `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` dans la console KVM affiche l’empreinte ED25519. Si OVHcloud a fourni un mot de passe temporaire, utilise celui du lien de livraison puis reconnecte-toi après le changement demandé par Ubuntu. [Première connexion et console KVM](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/virtual-private-servers/starting-with-a-vps)

Si la clé publique reste à installer après cette connexion, reviens dans PowerShell avec `exit` puis lance ces commandes.

```powershell
Get-Content -LiteralPath "$sshKey.pub" | ssh $vps 'umask 077 && mkdir -p ~/.ssh && cat >> ~/.ssh/authorized_keys && chmod 700 ~/.ssh && chmod 600 ~/.ssh/authorized_keys'
ssh -i $sshKey -o IdentitiesOnly=yes -o PreferredAuthentications=publickey $vps
```

## 4. Terminal SSH — installer Docker et configurer le site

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

Relève **l’IPv4 de sortie du VPS** avec la première commande ci-dessous. Autorise cette adresse lorsque tu crées le jeton sur le portail Supercell. Saisis le jeton dans `BRAWL_API_TOKEN` uniquement dans le `.env` du serveur. Donne à `BRAWL_HOSTNAME` le nom DNS du site, par exemple `brawliprout.example.net`, et renseigne `BRAWL_PLAYER_TAG` si tu veux suivre un tag historique. [Portail officiel Brawl Stars](https://developer.brawlstars.com/) · [Service IPv4 utilisé](https://www.ipify.org/)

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

Définis les deux commandes dans ce terminal SSH, à la racine du dépôt. Elles utilisent le volume `brawliprout-prod_data`. `config --quiet` valide la configuration sans afficher le jeton.

```bash
compose_prod() {
    sudo docker compose -p brawliprout-prod -f compose.yaml -f compose.prod.yaml "$@"
}
compose_prive() {
    sudo env BRAWL_API_TOKEN= BRAWL_SECURE_COOKIES=0 BRAWL_HTTP_PORT=8001 \
        docker compose -p brawliprout-prod -f compose.yaml "$@"
}
compose_prod config --quiet
compose_prive config --quiet
```

## 5. PowerShell et terminal SSH — reprendre l’historique SQLite

Pour une base neuve, passe au contrôle privé. Pour reprendre l’historique, restaure-le avant le premier démarrage sur le VPS.

**Terminal SSH du serveur.** Prépare un dossier accessible uniquement à ton utilisateur.

```bash
install -d -m 0700 "$HOME/brawliprout-import"
```

**PowerShell sur le PC.** Depuis le dépôt et l’environnement du lancement local, récupère le chemin utilisé par le projet. Il peut être défini par `BRAWL_DB_PATH`. `app.sqlite_backup` crée un instantané cohérent, même si le serveur Windows tourne.

```powershell
$sshKey = Join-Path $env:USERPROFILE '.ssh\brawliprout-ovh'
$vps = 'ubuntu@203.0.113.10'
$sourceDb = .\.venv\Scripts\python.exe -c 'from app.config import load_database_path; print(load_database_path())'
if ($LASTEXITCODE -ne 0) { throw 'Impossible de déterminer le chemin de la base locale.' }
$transfer = "brawliprout-transfert-$(Get-Date -Format 'yyyyMMdd-HHmmss').sqlite3"
.\.venv\Scripts\python.exe -m app.sqlite_backup $sourceDb $transfer
if ($LASTEXITCODE -ne 0) { throw 'La sauvegarde locale a échoué.' }
scp -i $sshKey $transfer "${vps}:brawliprout-import/battles.sqlite3"
if ($LASTEXITCODE -ne 0) { throw "Transfert SSH échoué. La sauvegarde reste disponible dans $transfer." }
```

**Terminal SSH du serveur.** Restaure l’instantané dans un volume vide. La commande refuse d’écraser une base existante. Attends son succès avant de continuer.

```bash
chmod 600 "$HOME/brawliprout-import/battles.sqlite3"
compose_prod run --rm --build --no-deps -T --user 0:0 \
    -v "$HOME/brawliprout-import/battles.sqlite3:/backup.sqlite3:ro" \
    app sh -c 'python -m app.sqlite_backup /backup.sqlite3 /data/battles.sqlite3 && chown 10001:10001 /data/battles.sqlite3'
```

## 6. Terminal SSH et PowerShell — vérifier la base en privé

**Terminal SSH du serveur.** Démarre uniquement l’application avec la collecte désactivée. Le port affiché doit être `127.0.0.1:8001`.

```bash
compose_prive up -d --build app
compose_prive port app 8000
```

**PowerShell sur le PC.** Dans un second terminal, utilise les mêmes valeurs `$sshKey` et `$vps` et laisse le tunnel ouvert pendant le contrôle.

```powershell
ssh -i $sshKey -o ExitOnForwardFailure=yes -N -L 127.0.0.1:8002:127.0.0.1:8001 $vps
```

Ouvre [le site privé sur le port 8002](http://127.0.0.1:8002/). Si tu as repris une base avec un compte, connecte-toi et vérifie ton profil principal, tes favoris et tes parties archivées. Tu peux aussi ouvrir `/joueurs/TAG/trophees?period=all`, `/joueurs/TAG/modes` et `/joueurs/TAG/ranked` avec le tag archivé sans `#`. Une fois le site publié, ces statistiques sont accessibles par tag.

Ferme le tunnel avec **Ctrl+C**. Dans le terminal SSH du serveur, arrête l’instance privée avec `compose_prive down`. Cette commande conserve le volume SQLite pour la mise en ligne.

## 7. Espace client OVHcloud, SSH et PowerShell — publier en HTTPS

1. **DNS.** Dans la zone faisant autorité pour ton domaine, ajoute un enregistrement **A** pour le nom configuré dans `BRAWL_HOSTNAME` vers l’IPv4 du VPS. Tout enregistrement **AAAA** pour ce même nom doit pointer vers une IPv6 du VPS joignable par le Web. [Modification de la zone DNS OVHcloud](https://docs.ovhcloud.com/en/guides/web-cloud/domains/dns-zone-edit)
2. **Pare-feu.** Autorise **TCP 80 et 443** depuis Internet et garde l’accès SSH sur TCP 22. Si le pare-feu réseau OVHcloud est actif, ajoute les ouvertures avant le refus final et conserve les règles du trafic établi. Applique aussi le filtrage hôte nécessaire pour IPv6. Compose publie les ports web de Caddy et garde Uvicorn sur le réseau interne. [Pare-feu réseau OVHcloud](https://docs.ovhcloud.com/en/guides/bare-metal-cloud/dedicated-servers/firewall-network) · [Publication de ports avec Docker](https://docs.docker.com/engine/network/packet-filtering-firewalls/)
3. **PowerShell.** Vérifie que le DNS renvoie l’IPv4 du VPS.

```powershell
$site = 'brawliprout.example.net'
Resolve-DnsName $site -Type A
```

**Terminal SSH du serveur.** Lance la production. Caddy obtient et renouvelle le certificat. La production force les cookies Secure, ferme les routes `/local` et réutilise la base contrôlée. Garde les volumes SQLite et Caddy lors des mises à jour. [HTTPS automatique de Caddy](https://caddyserver.com/docs/automatic-https)

```bash
compose_prod config --quiet && compose_prod up -d --build
compose_prod ps
compose_prod logs --tail=80 caddy app
```

**PowerShell.** Vérifie la réponse HTTPS `200`, puis `404` pour l’espace local. Recherche ensuite un tag réel et vérifie dans les logs du serveur que le profil et le journal ont été reçus.

```powershell
curl.exe -fsS -o NUL -w "HTTP %{http_code}\n" "https://$site/"
curl.exe -sS -o NUL -w "HTTP %{http_code}\n" "https://$site/local/tableau-de-bord"
```

Pour installer les sauvegardes automatiques, conditionner un déploiement à une sauvegarde vérifiée ou tester une restauration privée, suis le [guide des sauvegardes OVHcloud](sauvegardes-ovh.md).

## Mettre à jour un site déjà en ligne

Avant la bascule, compare la configuration Caddy en service avec `Caddyfile` et `compose.prod.yaml` sur une instance de préproduction. Reprends les domaines, les redirections, les certificats et les éventuels autres sites du proxy. Un seul proxy doit écouter sur 80 et 443 pour ce déploiement.

Le Compose versionné sert `BRAWL_HOSTNAME` comme nom canonique. Pour Brawliprout, configure `BRAWL_HOSTNAME=brawliprout.fr` et `BRAWL_CADDY_ALIASES=www.brawliprout.fr`. Si le domaine OVH doit rester accessible, ajoute son nom DNS exact dans `BRAWL_CADDY_ALIASES`, séparé par un espace. Chaque alias doit pointer vers le proxy et disposer de son certificat avant que la redirection HTTPS vers le domaine canonique puisse fonctionner. Les chemins et les paramètres sont conservés. Versionne les règles propres au site et conserve la liste des noms sans secret dans la configuration de déploiement. [Adresses et variables du Caddyfile](https://caddyserver.com/docs/caddyfile/concepts)

Compose fixe l’adresse de Caddy à `172.31.240.2` dans le sous-réseau `172.31.240.0/28`. Docker attribue les adresses dynamiques, dont celle de l’application, dans `172.31.240.8/29`. Uvicorn accepte les en-têtes de proxy de la seule adresse `BRAWL_CADDY_IP`. Si tu conserves un Caddy installé hors de Compose, vérifie son adresse source effective et adapte l’autorisation Uvicorn dans ta configuration versionnée. Contrôle les quotas depuis deux adresses clientes distinctes en préproduction. [IPAM Docker Compose](https://docs.docker.com/reference/compose-file/networks/#ipam) · [Réglages HTTP d’Uvicorn](https://uvicorn.dev/settings/#http)

Si ce sous-réseau chevauche un réseau de la machine, choisis ensemble `BRAWL_PROXY_SUBNET`, `BRAWL_PROXY_IP_RANGE` et `BRAWL_CADDY_IP` dans `.env`. La plage dynamique doit être incluse dans le sous-réseau. L’adresse de Caddy doit être une adresse hôte libre, distincte de la passerelle et située hors de cette plage. L’application refuse de démarrer si le plan est incohérent.

Renseigne `BRAWL_EMAIL_PROVIDER=resend`, `BRAWL_EMAIL_FROM`, `RESEND_API_KEY` et `BRAWL_EMAIL_CODE_SECRET` dans le `.env` de l’application. Les deux clés doivent être distinctes. Compose fournit ces variables uniquement au conteneur `app`. Les envois réels se valident avec un compte fictif et un destinataire de test sur une instance privée. Vérifie aussi les cookies `Secure`, `HttpOnly` et `SameSite=Lax`, et la désactivation de `/local`.

Crée un instantané avant la mise à jour et restaure-le sur un volume de test. L’ouverture des comptes et des paramètres applique les migrations SQLite de façon relançable. Vérifie `PRAGMA integrity_check` et `PRAGMA foreign_key_check` sur la copie avant et après. Répète le parcours avec un compte historique, un compte vérifié et un administrateur.

En cas de retour à une version d’avant la vérification email, garde l’accès au site privé pendant le retour arrière. Cette version expose son ancien formulaire d’inscription sans vérification et ne permet pas de gérer les nouveaux parcours. Revenir au binaire précédent avec la base migrée est différent de restaurer un instantané ancien. Une restauration remplace les écritures intervenues depuis la sauvegarde et peut réintroduire des comptes supprimés depuis.

### Migrer un réseau Docker existant

Prévois une courte interruption pendant la recréation du réseau. Fais d’abord une [sauvegarde SQLite vérifiée](sauvegardes-ovh.md). Dans le terminal SSH du serveur, garde le même nom de projet et la même configuration de volumes. Si le site utilise une base restaurée, conserve aussi la surcharge `compose.restore.yaml` et la valeur de `BRAWL_RESTORE_VOLUME` utilisées par l’instance active.

Depuis la racine du dépôt, vérifie le plan avec les trois valeurs prévues dans `.env`. L’exemple utilise les valeurs par défaut.

```bash
python3 -m app.proxy_network 172.31.240.0/28 172.31.240.8/29 172.31.240.2
compose_prod config --quiet
```

Recrée ensuite le réseau du projet. `down` conserve les volumes nommés de SQLite et de Caddy, ainsi que tout volume externe. [Comportement de docker compose down](https://docs.docker.com/reference/cli/docker/compose/down/)

```bash
compose_prod down && compose_prod up -d --build
sudo docker network inspect brawliprout-prod_proxy \
    --format '{{range .IPAM.Config}}{{println .Subnet .IPRange}}{{end}}'
compose_prod ps
```

Vérifie le sous-réseau et la plage affichés, puis retrouve l’historique sur le tableau de bord. Contrôle HTTPS et les alias, le certificat, les cookies `Secure` et le retour `404` sur `/local/tableau-de-bord`.
