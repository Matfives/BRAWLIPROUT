import re
from collections import Counter

import httpx
import pytest
from fastapi.testclient import TestClient

from app import accounts, main
from app.account_pages import FORM_COOKIE, SESSION_COOKIE
from app.battle_archive import read_archive

MATHIS, FRIEND = "/joueurs/MATHIS", "/joueurs/8JADE"
PASSWORD = "phrase-secrète-pour-tests"


def _reply(request):
    tag = request.url.path.split("/")[3]
    name = {"#MATHIS": "Mathis", "#8JADE": "Jade"}[tag]
    if request.url.path.endswith("/battlelog"):
        return httpx.Response(200, json={"items": [{
            "battleTime": "20261204T150000.000Z",
            "event": {"mode": "brawlBall", "map": f"Arène de {name}"},
            "battle": {"type": "ranked", "trophyChange": 0},
        }]})
    return httpx.Response(200, json={"tag": tag, "name": name, "trophies": 10400, "brawlers": []})


def _csrf(response):
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match is not None
    return match[1]


def _enter(client, username, *, path="/inscription", tag=""):
    params = {"joueur": tag} if tag else {}
    form = client.get(path, params=params)
    return client.post(path, data={
        "username": username, "password": PASSWORD, "csrf_token": _csrf(form), **params,
    }, follow_redirects=False)


def _set_primary(client, path):
    page = client.get(path)
    assert "Définir comme profil principal</button>" in page.text
    response = client.post(
        path + "/profil-principal", data={"csrf_token": _csrf(page)}, follow_redirects=False,
    )
    assert response.status_code == 303 and response.headers["location"] == path


def test_two_accounts_choose_the_same_profile_and_change_it_independently(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    mathis, requests = client_factory(_reply)
    camille = TestClient(main.app)

    anonymous = mathis.get("/")
    assert "Tag Brawl Stars" in anonymous.text and 'action="/joueurs"' in anonymous.text
    assert "Créer un compte" in anonymous.text and "Mon profil ·" not in anonymous.text
    assert requests == [] and not archive_path.exists()
    public = mathis.get("/joueurs", params={"tag": " #mathis "})
    assert public.url.path == MATHIS and "<h1>Mathis</h1>" in public.text
    assert 'href="/connexion?joueur=MATHIS">Définir comme profil principal</a>' in public.text
    login = mathis.get("/connexion?joueur=MATHIS")
    assert 'href="/inscription?joueur=MATHIS"' in login.text

    sign_up = _enter(mathis, "Mathis", tag=" #mathis ")
    assert sign_up.status_code == 303 and sign_up.headers["location"] == MATHIS
    assert "Mon profil ·" not in mathis.get("/").text  # Le choix attend la confirmation.
    _set_primary(mathis, MATHIS)
    assert len(requests) == 2  # La confirmation réutilise le profil déjà reçu.
    assert ">Profil principal</span>" in mathis.get(MATHIS).text
    assert "<h1>Jade</h1>" in mathis.get(FRIEND).text
    mathis_home = mathis.get("/")
    assert 'href="/joueurs/MATHIS">Mon profil · Mathis</a>' in mathis_home.text
    assert "Tag Brawl Stars" in mathis_home.text
    assert 'href="/tableau-de-bord"' not in mathis_home.text

    assert _enter(camille, "Camille").status_code == 303
    _set_primary(camille, MATHIS)
    assert 'href="/joueurs/MATHIS">Mon profil · Mathis</a>' in camille.get("/").text
    _set_primary(camille, FRIEND)
    assert 'href="/joueurs/8JADE">Mon profil · Jade</a>' in camille.get("/").text
    assert 'href="/joueurs/MATHIS">Mon profil · Mathis</a>' in mathis.get("/").text
    assert mathis.get("/tableau-de-bord").status_code == 404
    assert mathis.get("/objectifs").status_code == 404
    assert (mathis.post("/skins/29000002/collection", data={"action": "add"})).status_code == 404
    assert "Je possède ce skin" not in mathis.get("/skins?q=rockeur").text
    assert Counter(request.url.path.split("/")[3] for request in requests) == {"#MATHIS": 2, "#8JADE": 2}
    for tag in ("mathis", "#8jade"):
        assert read_archive(archive_path, tag)[0] == 1

    assert mathis.post("/deconnexion", data={"csrf_token": _csrf(mathis_home)}).status_code == 200
    assert "Mon profil ·" not in mathis.get("/").text
    fresh_browser = TestClient(main.app)
    log_in = _enter(fresh_browser, "mAtHiS", path="/connexion", tag="8jade")
    assert log_in.status_code == 303 and log_in.headers["location"] == FRIEND
    assert 'href="/joueurs/MATHIS">Mon profil · Mathis</a>' in fresh_browser.get("/").text
    assert 'href="/joueurs/8JADE">Mon profil · Jade</a>' in camille.get("/").text


def test_new_post_actions_require_csrf_and_logout_revokes_the_cookie(client_factory):
    client, _ = client_factory(_reply)
    credentials = {"username": "Mathis", "password": PASSWORD}
    assert client.post("/inscription", data=credentials).status_code == 403
    assert client.post("/connexion", data=credentials).status_code == 403
    assert _enter(client, "Mathis").status_code == 303
    old_cookie = client.cookies[SESSION_COOKIE]
    page = client.get(MATHIS)
    assert client.post(MATHIS + "/profil-principal", data={"csrf_token": "incorrect"}).status_code == 403
    assert "Mon profil ·" not in client.get("/").text
    assert client.post("/deconnexion", data={"csrf_token": "incorrect"}).status_code == 403
    assert client.cookies[SESSION_COOKIE] == old_cookie
    assert PASSWORD not in page.text and old_cookie not in page.text
    assert client.post("/deconnexion", data={"csrf_token": _csrf(page)}).status_code == 200
    assert SESSION_COOKIE not in client.cookies
    other = TestClient(main.app, cookies={SESSION_COOKIE: old_cookie})
    assert "Se connecter" in other.get("/").text
    redirect = other.post(MATHIS + "/profil-principal", data={"csrf_token": _csrf(page)}, follow_redirects=False)
    assert redirect.status_code == 303 and redirect.headers["location"] == "/connexion?joueur=MATHIS"


@pytest.mark.parametrize(("scheme", "force_secure"), [("https", "0"), ("http", "1")])
def test_secure_cookie_attributes(client_factory, monkeypatch, scheme, force_secure):
    monkeypatch.setenv("BRAWL_SECURE_COOKIES", force_secure)
    client_factory()
    client = TestClient(main.app, base_url=f"{scheme}://testserver")
    form = client.get("/inscription")
    form_cookie = form.headers["set-cookie"]
    assert form_cookie.startswith(f"__Host-{FORM_COOKIE}=")
    assert {"secure", "httponly", "samesite=lax", "path=/"} <= set(form_cookie.lower().split("; "))

    guest_token = _csrf(form)
    # Le proxy HTTPS transmet ce cookie à l'application même si son URL interne est HTTP.
    created = client.post("/inscription", headers={"cookie": f"__Host-{FORM_COOKIE}={guest_token}"}, data={
        "username": "Mathis", "password": PASSWORD, "csrf_token": guest_token,
    }, follow_redirects=False)
    assert created.status_code == 303
    session_cookie = created.headers.get_list("set-cookie")[0]
    assert session_cookie.startswith(f"__Host-{SESSION_COOKIE}=")
    assert {"secure", "httponly", "samesite=lax", "path=/", f"max-age={accounts.SESSION_SECONDS}"} <= set(
        session_cookie.lower().split("; ")
    )
    assert "domain=" not in session_cookie.lower()


def test_login_rate_limit_returns_a_delay_and_login_recovers(client_factory, archive_path, monkeypatch):
    now = 1234567
    monkeypatch.setattr(accounts, "time", lambda: now)
    accounts.create_account(archive_path, "Mathis", PASSWORD)
    client, _ = client_factory()
    fields = {"username": "mathis", "password": "un mauvais mot de passe", "csrf_token": _csrf(client.get("/connexion"))}
    for _ in range(5):
        response = client.post("/connexion", data=fields)
        assert response.status_code == 401 and "Pseudo ou mot de passe incorrect." in response.text

    fields["password"] = PASSWORD
    wait = client.post("/connexion", data=fields)
    assert wait.status_code == 429 and wait.headers["Retry-After"] == str(accounts.ATTEMPT_WINDOW_SECONDS)
    now += accounts.ATTEMPT_WINDOW_SECONDS
    success = client.post("/connexion", data=fields, follow_redirects=False)
    assert success.status_code == 303 and SESSION_COOKIE in client.cookies


def test_auth_return_is_limited_to_public_tags(client_factory):
    client, requests = client_factory()
    response = _enter(client, "Mathis", tag="//example.org")
    assert response.status_code == 303 and response.headers["location"] == "/"
    assert requests == []
