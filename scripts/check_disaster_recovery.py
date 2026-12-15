"""Exerce la perte d’une instance fictive et la reprise HTTPS privée avec Docker, age et S3 simulé."""

import json
import os
import re
import shutil
import signal
import subprocess
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from uuid import uuid4

from scripts import brawliprout_backup as backup
from scripts import brawliprout_offsite as offsite
from scripts import brawliprout_recovery as recovery
from scripts.check_docker_beta import (
    DB, LEGACY_USERNAME, PASSWORD, PLAYER_TAG, ROOT, SEED, USERNAME, ComposeProject, isolated_project, require, wait_for_home,
)
from scripts.offsite_s3_fixture import IDENTITY, READER, certificate, serve_s3


OLD_COOKIE = "T" * 43
REPLACEMENT_ADMIN = "SecoursBeta"
PRIVATE_HOST = "brawliprout-recovery.localhost"
FIXTURE_ARGS = (USERNAME, LEGACY_USERNAME, PASSWORD, PLAYER_TAG)


def container_fixture(project, operation, *, password=PASSWORD, capture=False):
    script = (ROOT / "scripts/recovery_test_fixture.py").read_text(encoding="utf-8")
    return project.run("exec", "-T", "app", "python", "-", operation, DB, USERNAME, password, PLAYER_TAG,
                       script=script, capture=capture)


def local_docker():
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = "unix:///var/run/docker.sock"


def publish_source(settings, recipient):
    name = f"brawliprout-dr-source-{uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)
    report = {}
    with TemporaryDirectory(prefix="brawliprout-dr-source-") as temporary, isolated_project(name) as source:
        workspace = Path(temporary)
        source.environment["BRAWL_EMAIL_CODE_SECRET"] = token_hex(32)
        source.run("up", "-d", "--build")
        wait_for_home(source.url())
        source.run("exec", "-T", "app", "python", "-", script=SEED)
        security = (ROOT / "scripts/backup_test_fixture.py").read_text(encoding="utf-8")
        for action in ("seed", "source"):
            source.run("exec", "-T", "app", "python", "-", action, DB, *FIXTURE_ARGS, script=security)
        container_fixture(source, "seed")
        _, volume = source.container_and_volume()
        engine = backup.DockerVolume(name, volume, 120)
        root = workspace / "archives"
        retention = backup.Retention(min_free_bytes=1)
        for label, date in (("ancien", now - timedelta(hours=5)), ("recent", now)):
            if label == "recent":
                container_fixture(source, "extend")
            inventory = json.loads(container_fixture(source, "inventory", capture=True))
            [archive] = backup.create_backup(root, "pre-deploy", retention, engine, now=date, age_recipient=recipient)
            stamp = archive.parent.name
            encrypted = backup.Bundle.read(root / "encrypted" / "pre-deploy" / stamp, encrypted=True)
            report[label] = {"lot": f"pre-deploy/{stamp}/{encrypted.expected_digest()}", "inventaire": inventory}

        sender = offsite.Settings(settings.endpoint, settings.region, settings.bucket, settings.prefix,
                                  root / "encrypted", workspace / "receipts", settings.ca_file, 5, 15, 2)
        with closing(offsite.create_client(sender, IDENTITY)) as client:
            require(offsite.send_pending(sender, client) == 0, "Les deux lots chiffrés doivent être externalisés.")
    require(not workspace.exists() and not engine.docker("volume", "inspect", volume, check=False),
            "La simulation exige la disparition du volume source, des lots locaux et des reçus.")
    report["ancien_volume"] = volume
    require(report["recent"]["inventaire"]["conservees"]["parties"]["nombre"] == 2, "Deux parties doivent être dans le lot récent.")
    return report


def corrupt_latest(server, settings, report):
    latest = recovery.Lot.parse(report["recent"]["lot"])
    key = f"/{settings.bucket}/{latest.object_key(settings.prefix, latest.archive_name)}"
    with server.lock:
        server.store(key, server.objects[key][:-32])


def prepare_recovery(settings, identity, report, workspace):
    started = monotonic()
    older = recovery.Lot.parse(report["ancien"]["lot"])
    latest = recovery.Lot.parse(report["recent"]["lot"])
    downloads = workspace / "encrypted-download"
    timings = {}
    with closing(offsite.create_client(settings, READER, read_only=True)) as client:
        inventory = dict(recovery.remote_lots(client, settings, versions=True))
        require({older, latest} <= inventory.keys(), "L’inventaire distant doit contenir les deux lots.")
        try:
            recovery.download_lot(client, settings, latest, downloads)
        except backup.InvalidBackup:
            require(not (downloads / latest.stamp).exists(), "Le lot corrompu ne doit pas être publié.")
        else:
            raise AssertionError("Le lot récent corrompu a été accepté.")
        versions = {file.name: file.version for file in inventory[older] if file.latest}
        stage = monotonic()
        archive = recovery.download_lot(client, settings, older, downloads, archive_version=versions[older.archive_name],
                                        manifest_version=versions[older.manifest_name], expected_sha256=older.sha256)
        timings["telechargement"] = monotonic() - stage
    require(not (downloads / "receipts.sqlite3").exists(), "Le téléchargement doit fonctionner sans reçus d’envoi.")
    recovered = backup.recover_backup(archive, identity, workspace / "quarantine", reserve=1, timeout=60, timings=timings)
    timings["reprise_machine_de_confiance"] = monotonic() - started
    timings["anciennete_donnees_heures"] = (datetime.now(timezone.utc) - datetime.strptime(
        older.stamp, backup.STAMP,
    ).replace(tzinfo=timezone.utc)).total_seconds() / 3600
    return recovered, timings


@contextmanager
def private_project(name, volume):
    project = ComposeProject(name, volume)
    project.files.extend(("-f", "compose.prod.yaml", "-f", "compose.recovery.yaml"))
    project.environment.update(BRAWL_HOSTNAME=PRIVATE_HOST, BRAWL_RECOVERY_HTTPS_PORT="0",
                               BRAWL_CADDY_IP="", BRAWL_PROXY_SUBNET="", BRAWL_PROXY_IP_RANGE="",
                               BRAWL_EMAIL_CODE_SECRET=token_hex(32))
    try:
        yield project
    finally:
        project.run("down", "--volumes", "--rmi", "local", timeout=60)


def check_private_https(project, directory):
    address = project.run("port", "caddy", "443", capture=True)
    require(re.fullmatch(r"127\.0\.0\.1:[1-9]\d*", address), "Caddy doit écouter sur la boucle locale.")
    port = address.split(":")[-1]
    root = directory / "caddy-root.crt"
    base = f"https://{PRIVATE_HOST}:{port}"

    def curl(route, *options):
        return subprocess.check_output(
            ["curl", "--silent", "--show-error", "--noproxy", "*", "--max-time", "8", "--cacert", str(root),
             "--resolve", f"{PRIVATE_HOST}:{port}:127.0.0.1", *options, base + route],
            text=True, encoding="utf-8", timeout=12, stderr=subprocess.PIPE,
        )

    deadline = monotonic() + 90
    while monotonic() < deadline:
        try:
            if not root.is_file():
                project.run("cp", "caddy:/data/caddy/pki/authorities/local/root.crt", str(root), check=False, timeout=15)
            if root.is_file():
                body, _, status = curl("/", "--write-out", "\n%{http_code}").rpartition("\n")
                require(status != "500", "L’accueil répond HTTP 500 via Caddy.")
                if status == "200" and "Rechercher <span>un joueur</span>" in body:
                    break
        except (OSError, subprocess.SubprocessError):
            pass
        sleep(0.5)
    else:
        raise AssertionError("L’accueil ne répond pas via Caddy en HTTPS privé.")
    require(curl("/local/tableau-de-bord", "-o", "/dev/null", "-w", "%{http_code}") == "404", "La route locale est ouverte.")
    chart = curl(f"/joueurs/{PLAYER_TAG[1:]}/trophees", "--fail")
    require("Évolution <span>du compte</span>" in chart and re.search(r"<dd>40\s?000</dd>", chart),
            "Le relevé archivé manque dans la vue publique.")
    cookies = directory / "private-https-cookies"
    form = curl("/connexion", "--cookie-jar", str(cookies), "--dump-header", str(directory / "headers"))
    headers = (directory / "headers").read_text(encoding="utf-8").lower()
    require("set-cookie: __host-brawliprout_csrf=" in headers and "; secure" in headers, "Le cookie CSRF doit être Secure.")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', form)
    require(csrf is not None, "Formulaire de connexion indisponible.")
    login_options = ("--location", "--cookie", str(cookies), "--cookie-jar", str(cookies),
                     "--data-urlencode", f"csrf_token={csrf[1]}")
    response = curl("/connexion", *login_options, "--data-urlencode", f"username={USERNAME}",
                    "--data-urlencode", f"password={PASSWORD}")
    require(f"Menu du compte {USERNAME}" not in response, "Un ancien mot de passe ouvre encore le compte.")
    page = curl("/parametres", "--location", "--cookie", f"__Host-brawliprout_session={OLD_COOKIE}")
    require('name="username"' in page, "Une ancienne session ouvre encore les paramètres.")

    new_password = token_hex(24)
    container_fixture(project, "register-admin", password=new_password)
    project.run("exec", "-T", "app", "python", "-m", "app.admin_access", "grant", "--", REPLACEMENT_ADMIN)
    form = curl("/connexion", "--cookie", str(cookies), "--cookie-jar", str(cookies))
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', form)
    require(csrf is not None, "Formulaire de connexion du nouvel administrateur indisponible.")
    curl("/connexion", "--location", "--cookie", str(cookies), "--cookie-jar", str(cookies),
         "--data-urlencode", f"csrf_token={csrf[1]}", "--data-urlencode", f"username={REPLACEMENT_ADMIN}",
         "--data-urlencode", f"password={new_password}")
    require("Administration" in curl("/admin", "--fail", "--cookie", str(cookies)),
            "Le nouvel administrateur vérifié doit accéder à son espace.")


def rebuild(archive, report):
    started = monotonic()
    name = f"brawliprout-dr-target-{uuid4().hex[:12]}"
    existing = f"{name}-temoin"
    engine = backup.DockerVolume(name, existing, 120, f"{name}-app")
    require(not engine.docker("volume", "inspect", report["ancien_volume"], check=False),
            "Le volume A est encore accessible depuis la reprise.")
    with TemporaryDirectory(prefix="brawliprout-dr-target-") as directory:
        workspace = Path(directory)
        volume = None
        try:
            # L’image est reconstruite depuis le code de l’exercice, avant de créer le candidat.
            image = ComposeProject(name)
            image.run("build", "--no-cache", "app")
            require(engine.docker("volume", "create", "--label", f"brawliprout.dr={name}", existing) == existing,
                    "Le volume témoin de reprise manque.")
            volume = backup.restore_backup(workspace / "restore", archive, engine, min_free_bytes=1, quarantine=True)
            require(volume != existing and volume != report["ancien_volume"], "Le candidat doit avoir son propre volume.")
            with private_project(name, volume) as project:
                project.run("up", "-d", "--no-build")
                app, actual = project.container_and_volume()
                require(actual == volume, "Le candidat ne monte pas le volume restauré.")
                caddy = project.run("ps", "--quiet", "caddy", capture=True)
                ports = '{{len .HostConfig.PortBindings}}'
                require(engine.docker("inspect", "--format", ports, app, caddy).splitlines() == ["0", "1"],
                        "Caddy doit publier le seul port de contrôle.")
                after = json.loads(container_fixture(project, "inventory", capture=True))
                before = report["ancien"]["inventaire"]
                require(after["conservees"] == before["conservees"] and after["identifiants"] == before["identifiants"],
                        "Des lignes, des valeurs ou des identifiants n’ont pas été conservés.")
                require(all(before["neutralisees"].values()) and not any(after["neutralisees"].values()),
                        "Des données d’accès manquaient dans le scénario ou n’ont pas été neutralisées.")
                check_private_https(project, workspace)
            require(engine.docker("volume", "inspect", "--format", '{{index .Labels "brawliprout.dr"}}', existing) == name,
                    "Le volume témoin a été modifié.")
        finally:
            if volume:
                engine.docker("volume", "rm", volume)
            if engine.docker("volume", "inspect", "--format", '{{index .Labels "brawliprout.dr"}}', existing, check=False) == name:
                engine.docker("volume", "rm", existing)
            if engine.docker("image", "inspect", f"{name}-app", check=False):
                engine.docker("image", "rm", f"{name}-app")
    return {"avant": before, "apres": after, "reconstruction_et_validation": monotonic() - started}


def main():
    if os.name == "nt" or os.geteuid() != 0:
        raise SystemExit("L’exercice Docker s’exécute sous Linux avec sudo et le Python du venv de test.")
    exercise_started = monotonic()
    local_docker()
    with TemporaryDirectory(prefix="brawliprout-dr-confiance-") as directory:
        trusted = Path(directory)
        identity = trusted / "fixture.agekey"
        subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True, timeout=15)
        recipient = subprocess.check_output(["age-keygen", "-y", str(identity)], text=True, timeout=15).strip()
        cert, key = certificate(trusted)
        with serve_s3(cert, key) as (simulator, endpoint):
            settings = recovery.RecoverySettings(endpoint, "test-region", "offsite-test", "brawliprout/recovery", str(cert))
            reference = publish_source(settings, recipient)
            started = monotonic()
            corrupt_latest(simulator, settings, reference)
            recovered, timings = prepare_recovery(settings, identity, reference, trusted)
            with TemporaryDirectory(prefix="brawliprout-dr-import-") as imported:
                folder = Path(imported) / recovered.parent.name
                folder.mkdir(mode=0o700)
                for file in recovered.parent.iterdir():
                    shutil.copyfile(file, folder / file.name)
                results = rebuild(folder / recovered.name, reference)
            finished = monotonic()
            results["temps"] = dict(timings, total_depuis_perte=finished - started,
                                    total_exercice=finished - exercise_started)
            print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, backup.stop)
    main()
