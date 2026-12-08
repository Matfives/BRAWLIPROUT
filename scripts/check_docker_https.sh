#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
project="brawliprout-https-$$-$RANDOM"
scratch="$(mktemp -d)"
export BRAWL_HOSTNAME=brawliprout.localhost BRAWL_API_TOKEN= BRAWL_PLAYER_TAG=
export BRAWL_LOCAL_DASHBOARD_ENABLED=1 BRAWL_SECURE_COOKIES=0
url="https://$BRAWL_HOSTNAME"

compose() {
    docker compose --env-file .env.example -p "$project" -f compose.yaml -f compose.prod.yaml "$@"
}

cleanup() {
    local status=$?
    if (( status != 0 )); then
        compose logs --no-color --tail 80 >&2 || true
    fi
    compose down --volumes --rmi local || status=1
    rm -f -- "$scratch/root.crt" "$scratch/home.html" "$scratch/headers"
    rmdir -- "$scratch"
    exit "$status"
}
trap cleanup EXIT

https() {
    curl --silent --show-error --noproxy '*' --max-time 5 \
        --cacert "$scratch/root.crt" --resolve "$BRAWL_HOSTNAME:443:127.0.0.1" "$@"
}

wait_for_home() {
    local status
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

compose up -d --build
wait_for_home
app="$(compose ps -q app)"
caddy="$(compose ps -q caddy)"
test "$(docker inspect --format '{{len .HostConfig.PortBindings}} {{.HostConfig.PublishAllPorts}}' "$app")" = '0 false'
test "$(docker inspect --format '{{len .HostConfig.PortBindings}}' "$caddy")" = '2'

test "$(curl --silent --show-error --noproxy '*' --max-time 5 \
    --resolve "$BRAWL_HOSTNAME:80:127.0.0.1" -o /dev/null -w '%{http_code} %{redirect_url}' \
    "http://$BRAWL_HOSTNAME/")" = "308 $url/"
test "$(https -o /dev/null -w '%{http_code}' "$url/local/tableau-de-bord")" = 404
https --fail -D "$scratch/headers" -o /dev/null "$url/connexion"
grep -Eiq '^set-cookie: __Host-.*;[[:space:]]*secure([;[:space:]]|$)' "$scratch/headers"
printf 'Accueil HTTPS 200, redirection HTTP 308, espace local 404 et cookies Secure. Uvicorn ne publie aucun port.\n'

compose up -d --force-recreate --no-deps caddy
wait_for_home
printf 'Le même certificat racine est approuvé après recréation de Caddy.\n'
