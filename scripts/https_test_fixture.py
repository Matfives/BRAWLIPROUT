"""Vérifie les données fictives et les requêtes du scénario Compose HTTPS."""

import json
import ssl
import sys
from contextlib import closing
from hashlib import sha256
from http.client import HTTPConnection, HTTPSConnection
from urllib.parse import urlencode

CA_FILE = "/test-ca.crt"
# Valeur déterministe réservée au réseau Compose jetable.
FIXTURE_BEARER = sha256(b"compose-https-overlay").hexdigest()[:43]
PROBE_USER = "ProxyFictif"
TAG = "#8HTTPS"
BATTLE = {
    "battleTime": "20261208T114500.000Z",
    "event": {"mode": "brawlBall", "map": "Terrain fictif HTTPS"},
    "battle": {"type": "ranked", "result": "victory", "trophyChange": 8},
}


def seed_archive():
    import secrets
    from app import accounts, stream_engine, stream_policy
    from app.admin_access import set_admin
    from app.sqlite_backup import STREAM_SCHEMA
    from app.battle_archive import save_battles
    from app.config import load_database_path

    path = load_database_path()
    login = accounts.create_account(path, "StudioTest", secrets.token_urlsafe(24))
    assert accounts.save_primary_profile(path, login, TAG, "Fictif")
    account = set_admin(path, "StudioTest", enabled=True)
    config = dict(model="goal", layout="banner", align="center", motion="off", bar="gold",
                  metric="trophies", caption="TemoinHTTPSStudio", start=0, target=100, size=100,
                  font=20, gap=12, border=1, radius=18, opacity=92, color="#ffca48", endColor="#ff7237",
                  fields=["goal"], hours="4")
    with stream_engine.transaction(path) as db:
        stream_policy.migrate(db)
        db.execute(STREAM_SCHEMA)
        db.execute("INSERT INTO stream_overlays VALUES(?,?,?,?)",
                   (account, TAG, json.dumps(config), sha256(FIXTURE_BEARER.encode()).hexdigest()))
    assert save_battles(path, TAG, [BATTLE]) == 1, "La partie fictive n’a pas été archivée."


def check_archive():
    from app.battle_archive import read_archive
    from app.config import load_database_path

    assert read_archive(load_database_path(), TAG) == (1, [BATTLE]), "La partie fictive a changé après redémarrage."


class FixtureTLSConnection(HTTPSConnection):
    def __init__(self, hostname, address, ca_file, port=443):
        super().__init__(hostname, port=port, context=ssl.create_default_context(cafile=ca_file), timeout=5)
        self.address = address

    def connect(self):
        raw_socket = self._create_connection((self.address, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)


def check_origins(ca_file, port, *hostnames):
    for hostname in hostnames:
        with closing(FixtureTLSConnection(hostname, "127.0.0.1", ca_file, int(port))) as connection:
            connection.request("GET", "/overlay/state", headers={"Authorization": "Bearer " + FIXTURE_BEARER})
            with connection.getresponse() as response:
                assert response.status == 200 and not response.getheader("Location")
                assert response.getheader("Cache-Control") == "no-store"
                assert response.getheader("Referrer-Policy") == "no-referrer"
                assert response.getheader("X-Robots-Tag") == "noindex, nofollow"
                assert json.loads(response.read())["config"]["caption"] == "TemoinHTTPSStudio"


def print_fingerprints(ca_file, port, *hostnames):
    for hostname in hostnames:
        with closing(FixtureTLSConnection(hostname, "127.0.0.1", ca_file, int(port))) as connection:
            connection.connect()
            print(sha256(connection.sock.getpeercert(binary_form=True)).hexdigest())


def login_probe(connection):
    from http.cookies import SimpleCookie
    from re import search

    headers = {"X-Forwarded-For": "192.0.2.90"}
    connection.request("GET", "/connexion", headers=headers)
    with connection.getresponse() as response:
        assert response.status == 200, "Le formulaire de connexion est inaccessible."
        cookie = SimpleCookie(response.getheader("Set-Cookie"))["__Host-brawliprout_csrf"]
        csrf = search(rb'name="csrf_token" value="([^"]+)"', response.read())
    assert csrf is not None, "Le jeton CSRF manque au formulaire."
    headers["Cookie"] = f"{cookie.key}={cookie.value}"
    headers["Content-Type"] = "application/x-www-form-urlencoded"
    for token, status in (("incorrect", 403), (csrf[1].decode(), 401)):
        form = urlencode({"csrf_token": token, "username": PROBE_USER, "password": "mot-de-passe-fictif"})
        connection.request("POST", "/connexion", form, headers)
        with connection.getresponse() as response:
            assert response.status == status, "Résultat inattendu du contrôle CSRF ou du login fictif."
            response.read()


def probe_client(hostname, caddy_ip, backend_ip=None):
    with closing(FixtureTLSConnection(hostname, caddy_ip, CA_FILE)) as connection:
        login_probe(connection)
        connection.request("GET", "/overlay/state", headers={"Authorization": "Bearer " + FIXTURE_BEARER})
        with connection.getresponse() as response:
            assert response.status == 200 and response.getheader("Cache-Control") == "no-store"
            assert response.getheader("Referrer-Policy") == "no-referrer"
            assert json.loads(response.read())["config"]["caption"] == "TemoinHTTPSStudio"
    if backend_ip:
        with closing(HTTPConnection(backend_ip, 8000, timeout=5)) as connection:
            login_probe(connection)


def check_attempts(first_client, second_client):
    from app.config import load_database_path
    from app.sqlite_backup import open_read_only

    expected = {
        f"connexion:ip:{first_client}": 2,
        f"connexion:ip:{second_client}": 1,
        f"connexion:pseudo:{PROBE_USER.casefold()}": 3,
    }
    with closing(open_read_only(load_database_path())) as db:
        recorded = dict(db.execute("SELECT subject, attempts FROM brawliprout_attempt_limits"))
    assert recorded == {sha256(key.encode()).hexdigest(): count for key, count in expected.items()}, (
        "Les quotas doivent distinguer les deux clients et ignorer l’en-tête injecté."
    )


if __name__ == "__main__":
    operation, *args = sys.argv[1:]
    actions = {
        "seed": seed_archive, "archive": check_archive, "fingerprints": print_fingerprints,
        "origins": check_origins, "probe": probe_client, "attempts": check_attempts,
    }
    actions[operation](*args)
