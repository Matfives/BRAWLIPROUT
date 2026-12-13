#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
project="brawliprout-https-$$-$RANDOM"
scratch="$(mktemp -d)"
export BRAWL_HOSTNAME=brawliprout.localhost BRAWL_API_TOKEN= BRAWL_PLAYER_TAG=
export BRAWL_EMAIL_PROVIDER= BRAWL_EMAIL_CODE_SECRET= RESEND_API_KEY= BRAWL_EMAIL_FROM=
export BRAWL_UMAMI_WEBSITE_ID= BRAWL_UMAMI_DOMAINS=
export BRAWL_LOCAL_DASHBOARD_ENABLED=1 BRAWL_SECURE_COOKIES=0
export BRAWL_CADDY_IP=172.31.240.2 BRAWL_PROXY_SUBNET=172.31.240.0/28
aliases=(www.brawliprout.localhost ancien-brawliprout.localhost)
export BRAWL_CADDY_ALIASES="${aliases[*]}"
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
        --cacert "$scratch/root.crt" --resolve "$BRAWL_HOSTNAME:443:127.0.0.1" \
        --resolve "${aliases[0]}:443:127.0.0.1" --resolve "${aliases[1]}:443:127.0.0.1" "$@"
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
test "$(docker inspect --format '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' "$caddy")" = "$BRAWL_CADDY_IP"
test "$(compose exec -T app printenv FORWARDED_ALLOW_IPS)" = "$BRAWL_CADDY_IP"

test "$(curl --silent --show-error --noproxy '*' --max-time 5 \
    --resolve "$BRAWL_HOSTNAME:80:127.0.0.1" -o /dev/null -w '%{http_code} %{redirect_url}' \
    "http://$BRAWL_HOSTNAME/")" = "308 $url/"
test "$(https -o /dev/null -w '%{http_code}' "$url/local/tableau-de-bord")" = 404
for alias in "${aliases[@]}"; do
    test "$(https -o /dev/null -w '%{http_code} %{redirect_url}' "https://$alias/connexion?retour=profil")" \
        = "308 $url/connexion?retour=profil"
done
https --fail -D "$scratch/headers" -o /dev/null "$url/connexion"
cookie="$(grep -Ei '^set-cookie: __Host-brawliprout_csrf=' "$scratch/headers")"
for attribute in 'HttpOnly' 'SameSite=lax' 'Secure' 'Path=/'; do
    grep -Eiq ";[[:space:]]*$attribute([;[:space:]]|$)" <<< "$cookie"
done
grep -Eiq '^cache-control: no-store' "$scratch/headers"
printf 'HTTPS, alias, port privé, proxy de confiance, cookies et fermeture de /local vérifiés.\n'

compose up -d --force-recreate --no-deps caddy
wait_for_home
printf 'Le même certificat racine est approuvé après recréation de Caddy.\n'
