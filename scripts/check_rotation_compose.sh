#!/usr/bin/env bash
# Recette sur runner Docker jetable, hors de tout dépôt de production.
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true
root=$PWD
guide=$root/docs/map-center-v1.2.2/exploitation.md
helper='prod() { sudo docker compose --env-file "$PWD/.env" -p brawliprout-prod -f compose.yaml -f compose.prod.yaml -f compose.discord.yaml --profile discord "$@"; }'
grep -Fxq "$helper" "$guide"
awk '/^```bash$/{inside=1; next} /^```$/{inside=0} inside' "$guide" | bash -n
grep -Fxq 'prod config --quiet' "$guide"
grep -Fxq 'prod up -d --no-deps --build --wait app' "$guide"
grep -Fxq '  prod up -d --no-deps --no-build --force-recreate --wait app' "$guide"
grep -Fxq 'prod -f "$override" up -d --no-deps --no-build --pull never --force-recreate --wait app' "$guide"
test "$(grep -c 'docker compose' "$guide")" = 1

for unit in brawliprout-backup@.service brawliprout-offsite.service; do
  grep -Fxq 'WorkingDirectory=/usr/local/libexec/brawliprout' "deploy/systemd/$unit"
done
for unit in brawliprout-backup.timer brawliprout-offsite.timer; do
  test -f "deploy/systemd/$unit"
  grep -Fq "$unit" "$guide"
done
test -f app/sqlite_backup.py && test -f scripts/brawliprout_backup.py
work=$(mktemp -d)
cp compose.yaml compose.prod.yaml compose.discord.yaml Caddyfile "$work/"
cd "$work"
mkdir discord_bot
openssl rand -hex 36 > api.fake
openssl rand -hex 36 > bot.fake
chmod 444 api.fake bot.fake
unset BRAWL_COMMUNITY_META_ENABLED
cat > .env <<EOF
BRAWL_HOSTNAME=fixture.invalid
DISCORD_API_FILE=$work/api.fake
DISCORD_BOT_FILE=$work/bot.fake
BRAWL_MAP_CENTER_AUTO_ENABLED=0
BRAWL_MAP_CENTER_HISTORY_ENABLED=0
EOF

# Nom de production réservé au rendu statique. Aucune commande de cycle de vie.
base=(docker compose --env-file "$PWD/.env" -p brawliprout-prod -f compose.yaml -f compose.prod.yaml -f compose.discord.yaml --profile discord)
"${base[@]}" config --quiet
"${base[@]}" config --format json > model.json
python3 - <<'PY'
import json
from pathlib import Path
model = json.loads(Path("model.json").read_text())
assert model["name"] == "brawliprout-prod"
services = model["services"]
assert set(services) == {"app", "discord", "caddy"}
app, bot, proxy = (services[n] for n in ("app", "discord", "caddy"))
assert "discord" in bot["profiles"]
assert set(app["networks"]) == {"proxy", "default", "discord_private"}
assert set(bot["networks"]) == {"discord_private", "discord_out"}
assert set(proxy["networks"]) == {"proxy"}
assert model["networks"]["discord_private"]["internal"]
assert not app.get("ports") and not bot.get("ports")
assert model["volumes"]["data"]["name"] == "brawliprout-prod_data"
assert any(v["target"] == "/data" and v["source"] == "data" for v in app["volumes"])
assert {s["source"] for s in app["secrets"]} == {"discord_api"}
assert {s["source"] for s in bot["secrets"]} == {"discord_api", "discord_bot"}
assert not proxy.get("secrets")
for service in (app, bot):
    assert service["environment"]["BSTRACKER_API_TOKEN_FILE"] == "/run/secrets/discord_api"
for flag in ("AUTO", "HISTORY"):
    assert app["environment"][f"BRAWL_MAP_CENTER_{flag}_ENABLED"] == "0"
for kind in ("api", "bot"):
    assert Path(model["secrets"]["discord_"+kind]["file"]).samefile(kind+".fake")
print("Configuration complète validée sur .env fictif")
PY

# Images locales du workflow. Aucun connecteur ni planificateur actif.
cat > isolated.yaml <<'YAML'
services:
  app:
    image: bstracker-map-center
    command: ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--lifespan", "off"]
  discord:
    image: bstracker-map-center
    entrypoint: ["sleep", "900"]
    command: []
    healthcheck:
      test: ["CMD", "sh", "-ec", "test -s /run/secrets/discord_api && test -s /run/secrets/discord_bot"]
      interval: 2s
      timeout: 2s
      retries: 5
      start_period: 2s
  caddy:
    image: bstracker-map-center
    entrypoint: ["sleep", "900"]
    command: []
    ports: !reset []
networks:
  proxy:
    internal: true
  default:
    internal: true
  discord_out:
    internal: true
YAML
project="rotations-ci-$(openssl rand -hex 6)"
dc() {
  docker compose --env-file "$PWD/.env" -p "$project" -f compose.yaml -f compose.prod.yaml -f compose.discord.yaml --profile discord -f isolated.yaml "$@"
}
trap 'dc down --volumes' EXIT
dc up -d --no-build --pull never --wait
bot=$(dc ps -q discord)
proxy=$(dc ps -q caddy)
test -n "$bot" && test -n "$proxy"
check() {
  test "$(dc ps -q discord)" = "$bot"
  test "$(dc ps -q caddy)" = "$proxy"
  dc exec -T app sh -ec 'test -s /run/secrets/discord_api && test ! -e /run/secrets/discord_bot'
  dc exec -T discord python - <<'PY'
import os, time
from pathlib import Path
from http.client import HTTPConnection, HTTPException
key = Path(os.environ["BSTRACKER_API_TOKEN_FILE"]).read_text().strip()
assert os.environ["BSTRACKER_API_ORIGIN"] == "http://app:8000"
for attempt in range(20):
    client = HTTPConnection("app", 8000, timeout=2)
    try:
        client.request("GET", "/internal/discord/v1/health",
                       headers={"Authorization": "Bearer " + key, "X-BSTracker-Internal": "discord-v1"})
        if client.getresponse().status == 204:
            break
    except (OSError, HTTPException):
        pass
    finally:
        client.close()
    time.sleep(2)
else:
    raise SystemExit("Liaison privée Discord indisponible")
PY
  echo "Liaison 204, bot et proxy inchangés"
}
check
test "$(dc exec -T app printenv BRAWL_COMMUNITY_META_ENABLED)" = 0
echo 'BRAWL_COMMUNITY_META_ENABLED=1' >> .env
dc up -d --no-deps --no-build --force-recreate --wait app
check
test "$(dc exec -T app printenv BRAWL_COMMUNITY_META_ENABLED)" = 1
sed -i 's/^BRAWL_COMMUNITY_META_ENABLED=1$/BRAWL_COMMUNITY_META_ENABLED=0/' .env
printf 'services:\n  app:\n    image: %s\n' bstracker-before-rotations > rollback.yaml
dc -f rollback.yaml config --quiet
dc -f rollback.yaml up -d --no-deps --no-build --pull never --force-recreate --wait app
test "$(docker inspect -f '{{.Image}}' "$(dc ps -q app)")" = "$(docker image inspect -f '{{.Id}}' bstracker-before-rotations)"
test "$(dc exec -T app printenv BRAWL_COMMUNITY_META_ENABLED)" = 0
check
