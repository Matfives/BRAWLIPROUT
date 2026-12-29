"""Vérifie la persistance et la restauration de la bêta avec des projets Compose isolés."""

import argparse
import os
import re
import signal
import subprocess
import time
from contextlib import contextmanager
from http.cookiejar import CookieJar
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, ProxyHandler, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DB = "/data/battles.sqlite3"
SNAPSHOT = "/tmp/brawliprout-beta.sqlite3"
USERNAME = "MathisBeta"
LEGACY_USERNAME = "HistoriqueBeta"
PASSWORD = "phrase-test-brawliprout"
PLAYER_TAG = "#8JADE"
MAP_NAME = "Terrain de test"

SEED = f"""
import os
from secrets import token_hex

from app import accounts
from app.admin_access import set_admin
from app.battle_archive import save_battles
from app.config import load_database_path
from app.email_verification import RegistrationEmailVerification

class TestMailbox:
    def send_code(self, email, code):
        self.code = code

assert not os.environ.get("BRAWL_API_TOKEN"), "La validation doit tourner sans jeton Supercell."
assert not os.environ.get("RESEND_API_KEY"), "La validation doit tourner sans clé Resend."
path = load_database_path()
from app.map_center import cache_path, writer_lock
cache = cache_path(path)
with writer_lock(cache) as acquired:
    assert acquired
    cache.write_bytes(b"fixture-only")
mailbox = TestMailbox()
os.environ["BRAWL_EMAIL_CODE_SECRET"] = token_hex(32)
registration = RegistrationEmailVerification(path, mailbox)
context, ip = accounts.new_token(), "192.0.2.1"
request = registration.request_code("compte-beta@example.net", context=context, ip=ip)
session = registration.complete_registration(
    request.token, mailbox.code, context=context, ip=ip, username={USERNAME!r}, password={PASSWORD!r},
)
assert session is not None, "Le compte vérifié n'a pas été créé."
set_admin(path, {USERNAME!r}, enabled=True)
legacy_session = accounts.create_account(path, {LEGACY_USERNAME!r}, {PASSWORD!r})
accounts.end_session(path, legacy_session)
assert accounts.save_primary_profile(path, session, {PLAYER_TAG!r}, "Jade")
assert accounts.set_favorite(path, session, {PLAYER_TAG!r}, name="Jade")
assert save_battles(path, {PLAYER_TAG!r}, [{{
    "battleTime": "20261208T114500.000Z",
    "event": {{"mode": "brawlBall", "map": {MAP_NAME!r}}},
    "battle": {{"type": "ranked", "result": "victory", "trophyChange": 8}},
}}]) == 1
accounts.end_session(path, session)
"""


def require(condition, message):
    if not condition:
        raise AssertionError(message)


class ComposeProject:
    def __init__(self, name, restore_volume=None):
        self.name = name
        self.volume = restore_volume or f"{name}_data"
        self.files = ["-f", "compose.yaml"]
        self.environment = dict(
            os.environ, BRAWL_API_TOKEN="", BRAWL_PLAYER_TAG="",
            BRAWL_SECURE_COOKIES="0", BRAWL_HTTP_PORT="0",
            BRAWL_EMAIL_PROVIDER="", BRAWL_EMAIL_CODE_SECRET="", RESEND_API_KEY="", BRAWL_EMAIL_FROM="",
            BRAWL_UMAMI_WEBSITE_ID="", BRAWL_UMAMI_DOMAINS="",
        )
        if restore_volume is not None:
            self.environment["BRAWL_RESTORE_VOLUME"] = restore_volume
            self.files.extend(("-f", "compose.restore.yaml"))

    def run(self, *args, script=None, capture=False, check=True, timeout=300):
        result = subprocess.run(
            ["docker", "compose", "--env-file", ".env.example", *self.files, "-p", self.name, *args],
            cwd=ROOT, env=self.environment, input=script, text=True, encoding="utf-8",
            stdout=subprocess.PIPE if capture else None, check=check, timeout=timeout,
        )
        return result.stdout.strip() if capture else None

    def url(self):
        address = self.run("port", "app", "8000", capture=True)
        require(re.fullmatch(r"127\.0\.0\.1:[1-9]\d*", address), f"Adresse de test inattendue pour {self.name} ({address}).")
        return f"http://{address}"

    def container_and_volume(self):
        containers = self.run("ps", "--quiet", "app", capture=True).splitlines()
        require(len(containers) == 1, f"Un seul conteneur doit tourner pour {self.name}.")
        container = containers[0]
        volume = subprocess.check_output(
            ["docker", "inspect", "--format", '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Name}}{{end}}{{end}}', container],
            encoding="utf-8", timeout=15,
        ).strip()
        require(volume == self.volume, f"Volume inattendu pour {self.name} ({volume}).")
        return container, volume


@contextmanager
def isolated_project(name, restore_volume=None):
    project = ComposeProject(name, restore_volume)
    try:
        yield project
    except Exception:
        project.run("logs", "--no-color", "--tail", "80", check=False, timeout=20)
        raise
    finally:
        project.run("down", "--volumes", "--rmi", "local", timeout=60)


def page(browser, url, path, form=None):
    data = urlencode(form).encode() if form is not None else None
    try:
        response = browser.open(url + path, data=data, timeout=5)
    except HTTPError as error:
        response = error
    with response:
        return response.status, response.read().decode("utf-8")


def wait_for_home(url):
    browser = build_opener(ProxyHandler({}))
    deadline = time.monotonic() + 45
    last_result = "aucune réponse"
    while time.monotonic() < deadline:
        try:
            status, _ = page(browser, url, "/")
        except OSError as error:
            last_result = str(error)
        else:
            if status == 200:
                status, _ = page(browser, url, "/local/tableau-de-bord")
                require(status == 404, f"La route historique doit renvoyer 404 sur {url} (HTTP {status}).")
                print(f"Accueil disponible et espace historique fermé sur {url}.", flush=True)
                return
            last_result = f"HTTP {status}"
        time.sleep(0.5)
    raise AssertionError(f"L’accueil de {url} n’a pas répondu en HTTP 200 ({last_result}).")


def sign_in(url, username):
    browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()))
    status, form = page(browser, url, "/connexion")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', form)
    require(status == 200 and csrf, f"Formulaire de connexion indisponible sur {url}.")
    status, home = page(browser, url, "/connexion", {
        "username": username, "password": PASSWORD, "csrf_token": csrf[1],
    })
    require(status == 200 and f"Menu du compte {username}" in home,
            f"Connexion au compte de test impossible sur {url} (HTTP {status}).")
    return browser, home


def check_saved_data(url):
    browser, _ = sign_in(url, USERNAME)
    status, home = page(browser, url, "/")
    require(
        status == 200
        and 'id="favorites-title">Mes favoris' in home
        and f'href="/joueurs/{PLAYER_TAG[1:]}"' in home
        and "<strong>Jade</strong>" in home,
        f"Jade manque dans les favoris du compte de test sur {url}.",
    )
    status, dashboard = page(browser, url, "/tableau-de-bord")
    require(
        status == 200 and '<p class="archive-count">1 partie archivée</p>' in dashboard and MAP_NAME in dashboard,
        f"Le tableau de bord sur {url} doit contenir exactement une partie sur {MAP_NAME}.",
    )
    status, admin = page(browser, url, "/admin")
    require(status == 200 and "Administration" in admin, "Les droits du compte vérifié ont été perdus.")
    legacy, _ = sign_in(url, LEGACY_USERNAME)
    status, settings = page(legacy, url, "/parametres")
    require(status == 200 and "Adresse email non renseignée" in settings, "Le compte historique est inaccessible.")
    other_device, _ = sign_in(url, USERNAME)
    status, settings = page(browser, url, "/parametres?modifier=appareils")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', settings)
    require(status == 200 and csrf and "Confirmer la déconnexion" in settings and "Vérifiée" in settings,
            "La session active ou l'adresse vérifiée manque dans les paramètres.")
    form = {"action": "revoke_devices", "confirmation": "1", "csrf_token": "invalide"}
    require(page(browser, url, "/parametres", form)[0] == 403, "La révocation doit refuser un formulaire sans CSRF valide.")
    form["csrf_token"] = csrf[1]
    status, settings = page(browser, url, "/parametres", form)
    require(status == 200 and "Les autres appareils ont été déconnectés." in settings,
            "La révocation doit conserver la session actuelle.")
    status, login = page(other_device, url, "/parametres")
    require(status == 200 and 'name="username"' in login and "Appareils connectés" not in login,
            "Une session révoquée a encore accès aux paramètres.")
    print(f"Comptes ancien et vérifié, droits, sessions, favori et partie vérifiés sur {url}.", flush=True)


def check_managed_backup(primary, directory, primary_url, *, test_systemd, test_age):
    # Import différé pour garder le lancement historique du script inchangé.
    from scripts.check_managed_backup import managed_restore

    fixture_args = (USERNAME, LEGACY_USERNAME, PASSWORD, PLAYER_TAG)
    with managed_restore(primary, Path(directory), fixture_args, test_systemd=test_systemd, test_age=test_age) as volume:
        with isolated_project(f"{primary.name}-restore", volume) as restored:
            restored.run("up", "-d", "--build")
            url = restored.url()
            _, actual_volume = restored.container_and_volume()
            require(actual_volume == volume and volume != primary.volume and url != primary_url,
                    "Volume ou port de restauration non isolé.")
            wait_for_home(url)
            check_saved_data(url)
    print("Volume source intact après contrôle des deux volumes restaurés.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--managed-backup", action="store_true", help="Teste le gzip et les restaurations isolées.")
    parser.add_argument("--test-systemd", action="store_true", help="Teste un timer temporaire avec le volume fictif.")
    parser.add_argument("--test-age", action="store_true", help="Teste le chiffrement avec une identité age temporaire.")
    args = parser.parse_args()
    if (args.test_systemd or args.test_age) and not args.managed_backup:
        parser.error("--test-systemd et --test-age s’utilisent avec --managed-backup.")
    if args.managed_backup:
        if os.name == "nt" or os.geteuid() != 0:
            parser.error("Utilise sudo python3 -m scripts.check_docker_beta --managed-backup sous Linux.")
        # Compose et le service de sauvegarde doivent utiliser le même moteur local.
        os.environ.pop("DOCKER_CONTEXT", None)
        os.environ["DOCKER_HOST"] = "unix:///var/run/docker.sock"
    subprocess.run(["docker", "compose", "version"], check=True, timeout=15)
    project_name = f"brawliprout-beta-{uuid4().hex[:12]}"
    with TemporaryDirectory(prefix="brawliprout-beta-") as directory, isolated_project(project_name) as primary:
        primary.run("up", "-d", "--build")
        wait_for_home(primary.url())
        primary.run("exec", "-T", "app", "python", "-", script=SEED)
        original_container, original_volume = primary.container_and_volume()

        primary.run("up", "-d", "--force-recreate")
        recreated, volume = primary.container_and_volume()
        require(recreated != original_container, "Le conteneur n’a pas été recréé.")
        require(volume == original_volume, "Le volume d’origine a changé après la recréation.")
        print(f"Conteneur recréé ({original_container[:12]} → {recreated[:12]}) avec le volume {volume}.", flush=True)
        primary_url = primary.url()
        wait_for_home(primary_url)
        check_saved_data(primary_url)
        primary.run("exec", "-T", "app", "python", "-", script="""
from app.config import load_database_path
from app.map_center import cache_path, writer_lock
cache = cache_path(load_database_path())
assert cache.read_bytes() == b"fixture-only"
assert cache.with_suffix(".guard").exists()
with writer_lock(cache) as acquired:
    assert acquired
print("Map Center : cache persistant, verrou disponible après recréation.")
""")

        if args.managed_backup:
            check_managed_backup(primary, directory, primary_url, test_systemd=args.test_systemd, test_age=args.test_age)
        else:
            snapshot = Path(directory) / "backup.sqlite3"
            primary.run("exec", "-T", "app", "python", "-m", "app.sqlite_backup", DB, SNAPSHOT)
            primary.run("cp", f"app:{SNAPSHOT}", str(snapshot))
            with isolated_project(f"{project_name}-restore") as restored:
                restored.run(
                    "run", "--rm", "--build", "--no-deps", "-T", "--user", "0:0",
                    "-v", f"{snapshot}:/backup.sqlite3:ro", "app", "sh", "-c",
                    f"python -m app.sqlite_backup /backup.sqlite3 {DB} && chown 10001:10001 {DB}",
                )
                restored.run("up", "-d")
                restored_url = restored.url()
                _, restored_volume = restored.container_and_volume()
                require(restored_url != primary_url and restored_volume != original_volume,
                        "La restauration doit utiliser un volume et un port distincts.")
                wait_for_home(restored_url)
                check_saved_data(restored_url)
                restored.run("exec", "-T", "app", "python", "-", script="""
from pathlib import Path
assert not list(Path("/data").glob("*.rotations.*"))
print("Map Center : restauration SQLite sans cache ni verrou.")
""")

        require(primary.container_and_volume() == (recreated, original_volume), "Le projet d’origine a été modifié.")
        check_saved_data(primary_url)
    print("Validation réussie. Les projets et les volumes de test ont été supprimés.", flush=True)


def interrupt(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Validation interrompue.") from None
