#!/usr/bin/env bash
set -Eeuo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
# Les deux scénarios vérifient des sous-réseaux fixes. Sérialiser les exécutions
# sur un même hôte Linux, y compris depuis des copies distinctes du dépôt.
exec 9>>/tmp/brawliprout-check-docker-https.lock
flock 9
project="brawliprout-https-$$-$RANDOM"
scratch="$(mktemp -d)"
network="${project}_proxy"
fixture="scripts/https_test_fixture.py"
export BRAWL_HOSTNAME=brawliprout.localhost BRAWL_API_TOKEN= BRAWL_PLAYER_TAG=
export BRAWL_EMAIL_PROVIDER= BRAWL_EMAIL_CODE_SECRET= RESEND_API_KEY= BRAWL_EMAIL_FROM=
export BRAWL_UMAMI_ENABLED=0 BRAWL_UMAMI_WEBSITE_ID= BRAWL_UMAMI_DOMAINS=
export BRAWL_LOCAL_DASHBOARD_ENABLED=1 BRAWL_SECURE_COOKIES=0
export BRAWL_CADDY_IP= BRAWL_PROXY_SUBNET= BRAWL_PROXY_IP_RANGE=
aliases=(www.brawliprout.localhost bstracker.localhost www.bstracker.localhost)
export BRAWL_PUBLIC_REDIRECTS=0 BRAWL_SITEMAP_ENABLED=0
export BRAWL_CADDY_ALIASES="${aliases[*]}"
url="https://$BRAWL_HOSTNAME"

compose() {
    docker compose --env-file .env.example -p "$project" -f compose.yaml -f compose.prod.yaml \
        -f scripts/compose.https-test.yaml "$@"
}

cleanup() {
    local status=$?
    if (( status != 0 )); then
        compose ps >&2 || true  # Ne jamais imprimer les journaux bruts de requêtes OBS.
    fi
    docker rm -f "$project-client-a" "$project-client-b" >/dev/null 2>&1 || true
    compose down --volumes --rmi local || status=1
    rm -f -- "$scratch/root.crt" "$scratch/home.html" "$scratch/headers"
    rmdir -- "$scratch"
    exit "$status"
}
trap cleanup EXIT
trap 'printf "Échec du contrôle HTTPS à la ligne %s.\n" "$LINENO" >&2' ERR
trap 'exit 130' INT
trap 'exit 143' TERM

host_port() {
    local binding
    binding="$(compose port caddy "$1")" || return 1
    if [[ ! "$binding" =~ ^127\.0\.0\.1:([1-9][0-9]{0,4})$ ]]; then
        printf 'Publication Caddy inattendue pour le port %s : %s\n' "$1" "$binding" >&2
        return 1
    fi
    printf '%s\n' "${BASH_REMATCH[1]}"
}

https() {
    # Garder les URL, Host et SNI de production pour vérifier les redirections.
    curl --silent --show-error --noproxy '*' --max-time 5 \
        --cacert "$scratch/root.crt" --connect-to ":443:127.0.0.1:$https_port" "$@"
}

wait_for_home() {
    local status
    # Docker peut réattribuer les ports au redémarrage ou à la recréation.
    http_port="$(host_port 80)"
    https_port="$(host_port 443)"
    for _ in {1..30}; do
        if [[ ! -s "$scratch/root.crt" ]]; then
            compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$scratch/root.crt" 2>/dev/null || true
        fi
        status="$(https -o "$scratch/home.html" -w '%{http_code}' "$url/" 2>/dev/null)" || true
        if [[ "$status" == 200 ]] && grep -Fq 'Rechercher <span>un joueur</span>' "$scratch/home.html"; then
            return 0
        fi
        sleep 1
    done
    printf 'L’accueil ne répond pas en HTTPS via Caddy.\n' >&2
    return 1
}

container_ip() {
    docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$1"
}

check_network() {
    local subnet=$1 ip_range=$2 caddy_ip=$3 app caddy caddy_env
    app="$(compose ps -q app)"
    caddy="$(compose ps -q caddy)"
    test "$(docker network inspect --format '{{range .IPAM.Config}}{{println .Subnet .IPRange}}{{end}}' "$network")" \
        = "$subnet $ip_range"
    test "$(container_ip "$caddy")" = "$caddy_ip"
    test "$(compose exec -T app printenv FORWARDED_ALLOW_IPS)" = "$caddy_ip"
    python3 - "$(container_ip "$app")" "$ip_range" "$caddy_ip" <<'PY'
import sys
from ipaddress import IPv4Address, IPv4Network

app, pool, proxy = sys.argv[1:]
assert IPv4Address(app) in IPv4Network(pool), "L’application doit recevoir une adresse de la plage dynamique."
assert app != proxy and IPv4Address(proxy) not in IPv4Network(pool), "La plage dynamique doit exclure Caddy."
PY
    test "$(docker inspect --format '{{len .HostConfig.PortBindings}} {{.HostConfig.PublishAllPorts}}' "$app")" = '0 false'
    test "$(docker inspect --format '{{len .HostConfig.PortBindings}}' "$caddy")" = '2'
    caddy_env="$(docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$caddy")"
    if grep -Eq '^(BRAWL_API_TOKEN|RESEND_API_KEY|BRAWL_EMAIL_CODE_SECRET)=' <<< "$caddy_env"; then
        printf 'Une variable secrète est transmise au proxy.\n' >&2
        return 1
    fi
}

check_https() {
    local alias cookie attribute
    test "$(curl --silent --show-error --noproxy '*' --max-time 5 \
        --connect-to ":80:127.0.0.1:$http_port" -o /dev/null -w '%{http_code} %{redirect_url}' \
        "http://$BRAWL_HOSTNAME/")" = "308 $url/"
    test "$(https -o /dev/null -w '%{http_code}' "$url/local/tableau-de-bord")" = 404
    for alias in "${aliases[@]}"; do
        test "$(https -o /dev/null -w '%{http_code}' "https://$alias/connexion?retour=profil")" \
            = 200
        test "$(https -o /dev/null -w '%{http_code}' "https://$alias/overlay")" = 200
        test "$(https -o /dev/null -w '%{http_code}' "https://$alias/overlay/state")" = 404
        test "$(https -o /dev/null -w '%{http_code}' "https://$alias/static/overlay.js")" = 200
    done
    https --fail -D "$scratch/headers" -o /dev/null "$url/connexion"
    cookie="$(grep -Ei '^set-cookie: __Host-brawliprout_csrf=' "$scratch/headers")"
    for attribute in 'HttpOnly' 'SameSite=lax' 'Secure' 'Path=/'; do
        grep -Eiq ";[[:space:]]*$attribute([;[:space:]]|$)" <<< "$cookie"
    done
    grep -Eiq '^cache-control: no-store' "$scratch/headers"
}

fingerprints() {
    python3 "$fixture" fingerprints "$scratch/root.crt" "$https_port" "$BRAWL_HOSTNAME" "${aliases[@]}"
}

mounts() {
    docker inspect --format '{{range .Mounts}}{{if eq .Type "volume"}}{{println .Destination .Name}}{{end}}{{end}}' \
        "$(compose ps -q app)" "$(compose ps -q caddy)" | sort
}

check_restart() {
    wait_for_home
    check_network "$subnet" "$ip_range" "$caddy_ip"
    test "$(fingerprints)" = "$original_certificates"
    test "$(mounts)" = "$original_mounts"
    compose exec -T app python - archive < "$fixture"
}

probe_client() {
    local name=$1 address=$2
    shift 2
    docker run --rm -i --pull=never --name "$name" --network "$network" --ip "$address" \
        --mount "type=bind,source=$scratch/root.crt,target=/test-ca.crt,readonly" \
        --entrypoint python "$app_image" - probe "$BRAWL_HOSTNAME" "$caddy_ip" "$@" < "$fixture"
}

subnet=172.31.240.0/28
ip_range=172.31.240.8/29
caddy_ip=172.31.240.2
compose up -d --build
wait_for_home
check_network "$subnet" "$ip_range" "$caddy_ip"
check_https
app="$(compose ps -q app)"
caddy="$(compose ps -q caddy)"
app_image="$(docker inspect --format '{{.Image}}' "$app")"
original_network="$(docker network inspect --format '{{.Id}}' "$network")"
original_mounts="$(mounts)"
original_certificates="$(fingerprints)"
compose exec -T app python - seed < "$fixture"
# Une seule application doit retrouver le même jeton sur les quatre origines.
test "$(compose ps -q app | wc -l)" = 1
python3 "$fixture" origins "$scratch/root.crt" "$https_port" "$BRAWL_HOSTNAME" "${aliases[@]}"
# Les clients de test tournent sous le même UID non privilégié que l’application.
chmod a+r "$scratch/root.crt"
probe_client "$project-client-a" 172.31.240.4 "$(container_ip "$app")"
probe_client "$project-client-b" 172.31.240.5
compose exec -T app python - attempts 172.31.240.4 172.31.240.5 < "$fixture"
# Contrôler les deux marqueurs fictifs sans réimprimer les journaux.
compose logs --no-color app caddy | python3 -c '
import hashlib, sys
data = sys.stdin.buffer.read()
marker = hashlib.sha256(b"compose-https-overlay").hexdigest()[:43].encode()
assert marker not in data and b"TemoinHTTPSStudio" not in data
'
printf 'Réseau neuf, HTTPS et alias, port privé, cookies, CSRF et quotas de deux adresses vérifiés.\n'

for _ in 1 2; do
    compose up -d
    test "$(compose ps -q app)" = "$app"
    test "$(compose ps -q caddy)" = "$caddy"
    check_restart
done
printf 'Deux démarrages successifs ont conservé les conteneurs et leurs données.\n'

compose up -d --force-recreate --no-deps caddy
check_restart
test "$(compose ps -q app)" = "$app"
test "$(compose ps -q caddy)" != "$caddy"
caddy="$(compose ps -q caddy)"
printf 'Recréation de Caddy seul avec les mêmes certificats.\n'

compose up -d --force-recreate --no-deps app
check_restart
test "$(compose ps -q caddy)" = "$caddy"
test "$(compose ps -q app)" != "$app"
app="$(compose ps -q app)"
printf 'Recréation de l’application seule avec la partie SQLite conservée.\n'

compose restart
check_restart
test "$(compose ps -q app)" = "$app"
test "$(compose ps -q caddy)" = "$caddy"
printf 'Redémarrage complet sans collision.\n'

compose down
export BRAWL_PROXY_SUBNET=172.30.246.32/27 BRAWL_PROXY_IP_RANGE=172.30.246.48/28 BRAWL_CADDY_IP=172.30.246.39
subnet=$BRAWL_PROXY_SUBNET ip_range=$BRAWL_PROXY_IP_RANGE caddy_ip=$BRAWL_CADDY_IP
compose up -d
check_restart
check_https
test "$(docker network inspect --format '{{.Id}}' "$network")" != "$original_network"
test "$(compose ps -q app)" != "$app"
test "$(compose ps -q caddy)" != "$caddy"
printf 'Réseau personnalisé avec volumes SQLite et Caddy, certificats et protections conservés.\n'
