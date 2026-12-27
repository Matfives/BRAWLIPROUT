import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256

import httpx
import pytest
from fastapi.testclient import TestClient

from app import account_pages, accounts, main
from app.account_pages import CHALLENGE_COOKIE, REGISTRATION_COOKIE, SESSION_COOKIE
from app.battle_archive import read_archive
from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.skin_collection import SkinStatus, read_skin_collection, set_manual_skin
from app.trophy_history import save_trophy_points

MATHIS, FRIEND = "/joueurs/MATHIS", "/joueurs/8JADE"
PASSWORD = "phrase-secrète-pour-tests"
COLT, ROCKSTAR_COLT = 16000001, 29000002
PLAYERS = {"#MATHIS": ("Mathis", 600, 10400), "#8JADE": ("Jade", 780, 12000)}
BATTLE_TIME = datetime.now(timezone.utc).replace(second=0, microsecond=0)


def _reply(request):
    tag = request.url.path.split("/")[3]
    name, trophies, total = PLAYERS[tag]
    if request.url.path.endswith("/battlelog"):
        items = []
        for index, (kind, title) in enumerate((("ranked", "Arène"), ("soloRanked", "Classé"))):
            battle = {
                "type": kind, "mode": "brawlBall", "result": "victory",
                "teams": [[{"tag": tag, "brawler": {"id": COLT, "name": "COLT"}}]],
            }
            if kind == "ranked":
                battle["trophyChange"] = 8
            items.append({
                "battleTime": (BATTLE_TIME - timedelta(minutes=index)).isoformat(),
                "event": {"mode": "brawlBall", "map": f"{title} de {name}"}, "battle": battle,
            })
        return httpx.Response(200, json={"items": items})
    return httpx.Response(200, json={
        "tag": tag, "name": name, "trophies": total,
        "brawlers": [{"id": COLT, "name": "COLT", "trophies": trophies, "prestigeLevel": 0}],
    })


def _csrf(response):
    match = re.search(r'name="csrf_token" value="([^"]+)"', response.text)
    assert match is not None
    return match[1]


def _enter(client, username, *, path="/inscription", tag="", dashboard=False):
    params = {"joueur": tag} if tag else {}
    if dashboard:
        params["retour"] = "profil"
    form = client.get(path, params=params)
    if path == "/inscription":
        email = sha256(username.encode()).hexdigest()[:20] + "@example.com"
        sent = client.post(path, data={
            "action": "send", "age_15": "yes", "email": email, "csrf_token": _csrf(form), **params,
        }, follow_redirects=False)
        assert sent.status_code == 303
        address, code = account_pages.ResendEmailSender().messages[-1]
        assert address == email
        return client.post(path, data={
            "action": "complete", "age_15": "yes", "username": username, "password": PASSWORD,
            "password_confirmation": PASSWORD, "code": code, "csrf_token": _csrf(form),
        }, follow_redirects=False)
    return client.post(path, data={
        "username": username, "password": PASSWORD, "csrf_token": _csrf(form), **params,
    }, follow_redirects=False)


def _set_primary(client, path):
    page = client.get(path)
    action = f'method="post" action="{path}/profil-principal"'
    assert action in page.text
    form = page.text.split(action, 1)[1].split("</form>", 1)[0]
    csrf = _csrf(page)
    assert f'name="csrf_token" value="{csrf}"' in form
    data = {"csrf_token": csrf}
    previous = page.context["signed_in_account"].primary_tag
    if previous:
        assert f'name="confirm_replace" value="{previous}"' in form
        assert "Confirmer le remplacement</button>" in form
        data["confirm_replace"] = previous
    else:
        assert "Activer le suivi automatique</button>" in form
        assert 'name="confirm_replace"' not in page.text
    response = client.post(
        path + "/profil-principal", data=data, follow_redirects=False,
    )
    assert response.status_code == 303 and response.headers["location"] == path


def test_favorites_stay_private_and_survive_relogin_without_changing_primary(client_factory, monkeypatch):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    monkeypatch.setitem(PLAYERS, "#MATFIVES", ("Matfives", 601, 10400))
    monkeypatch.setitem(PLAYERS, "#9JADE", ("Jade", 732, 10900))
    mathis, requests = client_factory(_reply)
    camille = TestClient(main.app, client=("192.0.2.2", 50000))
    assert _enter(mathis, "Mathis").status_code == 303
    _set_primary(mathis, "/joueurs/MATFIVES")

    profile = mathis.get(FRIEND)
    assert "Ajouter aux favoris</button>" in profile.text
    fields = {"csrf_token": _csrf(profile), "action": "add"}
    for path in (FRIEND, "/joueurs/8jade"):
        added = mathis.post(path + "/favori", data=fields, follow_redirects=False)
        assert added.status_code == 303 and added.headers["location"] == FRIEND
    assert len(requests) == 4  # Deux appels par fiche, puis les actions réutilisent le profil.
    home = mathis.get("/")
    assert home.text.index("Rechercher <span>un joueur</span>") < home.text.index("Mes favoris")
    assert home.context["favorites"] == [accounts.FavoritePlayer("#8JADE", "Jade")]
    assert 'href="/joueurs/8JADE"' in home.text and "#8JADE" in home.text
    reopened = mathis.get(FRIEND)
    assert "<h1>Jade</h1>" in reopened.text and "Retirer des favoris</button>" in reopened.text
    assert 'href="/tableau-de-bord">Tableau de bord</a>' in reopened.text
    assert "<h2>Matfives</h2>" in mathis.get("/tableau-de-bord").text

    assert _enter(camille, "Camille").status_code == 303
    assert "Aucun favori pour le moment" in camille.get("/").text
    for path in (FRIEND, "/joueurs/9JADE"):
        profile = camille.get(path)
        assert "Ajouter aux favoris</button>" in profile.text
        assert camille.post(path + "/favori", data={
            "csrf_token": _csrf(profile), "action": "add",
        }, follow_redirects=False).status_code == 303
    same_name = camille.get("/")
    assert [favorite.tag for favorite in same_name.context["favorites"]] == ["#8JADE", "#9JADE"]
    for tag in ("8JADE", "9JADE"):
        assert f'href="/joueurs/{tag}"' in same_name.text and f"#{tag}" in same_name.text

    logged_out = mathis.post("/deconnexion", data={"csrf_token": _csrf(home)})
    assert "Mes favoris" not in logged_out.text
    # Un autre navigateur après redémarrage, sans profil en cache et avec l’API indisponible.
    fresh_browser, fresh_requests = client_factory(lambda _: httpx.Response(503))
    assert _enter(fresh_browser, "Mathis", path="/connexion").status_code == 303
    restored = fresh_browser.get("/")
    assert restored.context["favorites"] == [accounts.FavoritePlayer("#8JADE", "Jade")]
    for _ in range(2):
        removed = fresh_browser.post(FRIEND + "/favori", data={
            "csrf_token": _csrf(restored), "action": "remove",
        }, follow_redirects=False)
        assert removed.status_code == 303 and removed.headers["location"] == FRIEND
    assert "Aucun favori pour le moment" in fresh_browser.get("/").text
    assert [favorite.tag for favorite in camille.get("/").context["favorites"]] == ["#8JADE", "#9JADE"]
    assert fresh_requests == []
    assert "<h2>Matfives</h2>" in fresh_browser.get("/tableau-de-bord").text


def test_favoriting_as_a_guest_returns_to_the_profile_to_confirm(client_factory, archive_path):
    client, requests = client_factory(_reply)
    profile = client.get(FRIEND)
    login_path = "/connexion?joueur=8JADE"
    assert f'href="{login_path}">Ajouter aux favoris</a>' in profile.text
    response = client.post(FRIEND + "/favori", data={"action": "add"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == login_path
    assert 'href="/inscription?joueur=8JADE"' in client.get(login_path).text

    sign_up = _enter(client, "Mathis", tag="8jade")
    assert sign_up.status_code == 303 and sign_up.headers["location"] == FRIEND
    assert "Aucun favori pour le moment" in client.get("/").text
    returned = client.get(FRIEND)
    assert "Ajouter aux favoris</button>" in returned.text
    assert client.post(FRIEND + "/favori", data={"action": "add"}).status_code == 403
    assert client.post(FRIEND + "/favori", data={"csrf_token": _csrf(returned), "action": "toggle"}).status_code == 422
    assert "Aucun favori pour le moment" in client.get("/").text
    confirmed = client.post(FRIEND + "/favori", data={"csrf_token": _csrf(returned), "action": "add"})
    assert "Retirer des favoris</button>" in confirmed.text and len(requests) == 2
    assert "sans activer son suivi automatique" in confirmed.text
    assert accounts.read_primary_tags(archive_path) == set()
    assert "Choisis ton profil principal" in client.get("/tableau-de-bord").text


def test_login_returns_to_activation_and_replacement_requires_the_current_tag(
    client_factory, archive_path, monkeypatch,
):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    client, requests = client_factory(_reply)
    accounts.create_account(archive_path, "Camille", PASSWORD)
    login = client.get("/connexion?joueur=mathis")
    assert 'name="joueur" value="MATHIS"' in login.text
    signed_in = _enter(client, "Camille", path="/connexion", tag="mathis")
    assert signed_in.headers["location"] == MATHIS
    pending = client.get(signed_in.headers["location"])
    assert "Active ton suivi automatique" in pending.text and "deviendra ton profil principal" in pending.text
    assert "Se connecter pour activer le suivi" not in pending.text
    assert accounts.read_primary_tags(archive_path) == set()
    home = client.get("/")
    assert "Active le suivi automatique" in home.text and "Crée ton compte" not in home.text
    _set_primary(client, MATHIS)
    previous_history = read_archive(archive_path, "#MATHIS")
    assert previous_history[0] == 2

    other = client.get(FRIEND)
    assert "un seul profil" in other.text and "Activer le suivi automatique" not in other.text
    assert '<details class="tracking-replace">' in other.text
    assert "Jade (#8JADE) remplacera Mathis (#MATHIS)" in other.text
    assert "L’historique sera conservé" in other.text and "Ton compte ne suivra plus #MATHIS" in other.text
    assert "un autre compte ou le serveur" in other.text
    path = FRIEND + "/profil-principal"
    assert client.post(path, data={"confirm_replace": "#MATHIS"}).status_code == 403
    for fields in ({}, {"confirm_replace": "#ANCIEN"}):
        conflict = client.post(path, data={"csrf_token": _csrf(other), **fields})
        assert conflict.status_code == 409 and "Remplacement non confirmé" in conflict.text
        assert accounts.read_primary_tags(archive_path) == {"#MATHIS"}
    _set_primary(client, FRIEND)
    assert accounts.read_primary_tags(archive_path) == {"#8JADE"}
    assert read_archive(archive_path, "#MATHIS") == previous_history
    assert len(requests) == 4
    active_home = client.get("/")
    assert "Suivi automatique activé pour" in active_home.text and "#8JADE" in active_home.text
    assert "Active le suivi automatique" not in active_home.text
    assert client.post("/deconnexion", data={"csrf_token": _csrf(active_home)}).status_code == 200
    assert accounts.read_primary_tags(archive_path) == {"#8JADE"}


def test_two_accounts_choose_the_same_profile_and_change_it_independently(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    mathis, requests = client_factory(_reply)
    camille = TestClient(main.app, client=("192.0.2.2", 50000))

    anonymous = mathis.get("/")
    assert "Tag Brawl Stars" in anonymous.text and 'action="/joueurs"' in anonymous.text
    assert 'href="/connexion">Se connecter</a>' in anonymous.text and 'class="account-menu"' not in anonymous.text
    assert requests == [] and not archive_path.exists()
    save_trophy_points(archive_path, "#MATHIS", {
        "trophies": 10360, "brawlers": [{"id": COLT, "name": "COLT", "trophies": 560, "prestigeLevel": 0}],
    })
    public = mathis.get("/joueurs", params={"tag": " #mathis "})
    assert public.url.path == MATHIS and "<h1>Mathis</h1>" in public.text
    assert 'href="/connexion?joueur=MATHIS">Se connecter pour activer le suivi</a>' in public.text
    login = mathis.get("/connexion?joueur=MATHIS")
    assert 'href="/inscription?joueur=MATHIS"' in login.text

    sign_up = _enter(mathis, "Mathis", tag=" #mathis ")
    assert sign_up.status_code == 303 and sign_up.headers["location"] == MATHIS
    assert "Choisis ton profil principal" in mathis.get("/tableau-de-bord").text
    _set_primary(mathis, MATHIS)
    assert len(requests) == 2  # La confirmation réutilise le profil déjà reçu.
    active = mathis.get(MATHIS)
    assert "Suivi automatique activé" in active.text and "ton profil principal" in active.text
    assert "/profil-principal" not in active.text and "Activer le suivi automatique" not in active.text
    friend_page = mathis.get(FRIEND)
    assert "<h1>Jade</h1>" in friend_page.text and 'href="/tableau-de-bord">Tableau de bord</a>' in friend_page.text
    mathis_home = mathis.get("/")
    assert 'href="/tableau-de-bord">Tableau de bord</a>' in mathis_home.text
    assert 'aria-label="Menu du compte Mathis"' in mathis_home.text
    assert "Tag Brawl Stars" in mathis_home.text
    assert 'href="/local/tableau-de-bord"' not in mathis_home.text

    dashboard = mathis.get("/tableau-de-bord")
    assert "<h2>Mathis</h2>" in dashboard.text and "Arène de Mathis" in dashboard.text and "Arène de Jade" not in dashboard.text
    assert 'href="/trophees"' in dashboard.text and 'href="/brawlers/16000001">Colt</a>' in dashboard.text
    assert "+40 trophées" in dashboard.text

    assert _enter(camille, "Camille").status_code == 303
    _set_primary(camille, MATHIS)
    assert camille.get("/tableau-de-bord").context["battles"] == dashboard.context["battles"]
    _set_primary(camille, FRIEND)
    assert "<h2>Jade</h2>" in camille.get("/tableau-de-bord").text
    assert "<h2>Mathis</h2>" in mathis.get("/tableau-de-bord").text
    assert mathis.get("/local/tableau-de-bord").status_code == 404
    assert mathis.get("/objectifs").status_code == 200
    assert "Je possède ce skin" in mathis.get("/skins?q=rockeur").text

    for client, tag in ((mathis, "#MATHIS"), (camille, "#8JADE")):
        name, trophies, total = PLAYERS[tag]
        history = client.get("/trophees?period=30")
        assert history.context["history"].latest.trophies == total
        assert 'href="/tableau-de-bord">Tableau de bord</a>' in history.text
        roster = client.get("/brawlers?q=col&sort=prestige")
        assert f"{trophies}</strong> trophées" in roster.text
        detail = client.get("/brawlers/16000001?q=col&sort=prestige&period=30")
        assert f"<dd>{trophies}</dd>" in detail.text and f"Arène de {name}" in detail.text
        assert 'href="/brawlers?q=col&amp;sort=prestige">Retour aux brawlers</a>' in detail.text
        mode = client.get("/modes/brawlBall", params={"period": "7", "brawler": COLT})
        assert [row.name for row in mode.context["report"].maps] == [f"Arène de {name}"]
        ranked = client.get("/ranked", params={"map": f"Classé de {name}"})
        assert ranked.context["report"].totals.total == 1 and f"Classé de {name}" in ranked.text

    assert Counter(request.url.path.split("/")[3] for request in requests) == {"#MATHIS": 2, "#8JADE": 2}
    assert camille.get("/tableau-de-bord", params={"refresh": 1, "player_tag": "#8JADE"}).status_code == 200
    assert Counter(request.url.path.split("/")[3] for request in requests) == {"#MATHIS": 2, "#8JADE": 4}
    for tag in ("mathis", "#8jade"):
        assert read_archive(archive_path, tag)[0] == 2

    assert mathis.post("/deconnexion", data={"csrf_token": _csrf(mathis_home)}).status_code == 200
    assert 'class="account-menu"' not in mathis.get("/").text
    assert mathis.get("/tableau-de-bord").url.path == "/connexion"
    fresh_browser = TestClient(main.app)
    log_in = _enter(fresh_browser, "mAtHiS", path="/connexion", tag="8jade")
    assert log_in.status_code == 303 and log_in.headers["location"] == FRIEND
    assert "<h2>Mathis</h2>" in fresh_browser.get("/tableau-de-bord").text
    assert "<h2>Jade</h2>" in camille.get("/tableau-de-bord").text


def test_dashboard_prompts_login_and_profile_selection_even_with_a_configured_tag(client_factory, monkeypatch):
    monkeypatch.setenv("BRAWL_PLAYER_TAG", "#MATHIS")
    client, requests = client_factory(_reply)
    login = client.get("/tableau-de-bord?refresh=1")
    assert login.url.path == "/connexion" and "Tu retrouveras ensuite ton tableau de bord." in login.text
    assert 'href="/inscription?retour=profil"' in login.text
    assert "#MATHIS" not in login.text and requests == []
    registration = _enter(client, "Camille", dashboard=True)
    assert registration.status_code == 303
    chosen = client.get(registration.headers["location"])
    assert chosen.url.path == "/tableau-de-bord"
    assert "Choisis ton profil principal" in chosen.text
    assert "Activer le suivi automatique" in chosen.text and 'action="/joueurs"' in chosen.text
    assert "Suivi automatique activé" not in chosen.text
    assert "#MATHIS" not in chosen.text and requests == []
    assert client.get("/brawlers").url.path == "/tableau-de-bord"


def test_goals_and_skin_forms_are_bound_to_the_session_and_selected_tag(client_factory, archive_path, monkeypatch):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    save_prestige_goal(archive_path, "#MATHIS", COLT, "COLT", 8)
    set_manual_skin(archive_path, "#MATHIS", ROCKSTAR_COLT, owned=True)
    first, _ = client_factory(_reply)
    second = TestClient(main.app, client=("192.0.2.2", 50000))
    goal_url = f"/objectifs/{COLT}"
    skin_url = f"/skins/{ROCKSTAR_COLT}/collection?q=rockeur"
    catalogue = "/skins?q=rockeur"
    for client, username in ((first, "Mathis"), (second, "Camille")):
        assert _enter(client, username).status_code == 303
        _set_primary(client, MATHIS)
        assert client.get("/objectifs").context["goals"] == []
        assert "Déclaré manuellement" not in client.get(catalogue).text
    first_fields = {"csrf_token": _csrf(first.get(f"/brawlers/{COLT}")), "player_tag": "#MATHIS"}
    second_fields = {"csrf_token": _csrf(second.get(catalogue)), "player_tag": "#MATHIS"}

    assert second.post(goal_url, data={**first_fields, "target_prestige": "2"}).status_code == 403
    assert first.post(goal_url, data={**first_fields, "target_prestige": "2"}).status_code == 200
    assert second.post(goal_url, data={**second_fields, "target_prestige": "3"}).status_code == 200
    target = "<dt>Prestige cible</dt><dd>{}</dd>"
    assert target.format(2) in first.get("/objectifs").text and target.format(3) in second.get("/objectifs").text
    assert "Déclaré manuellement" in first.post(skin_url, data={**first_fields, "action": "add"}).text
    assert "Déclaré manuellement" not in second.get(catalogue).text
    assert "Déclaré manuellement" in second.post(skin_url, data={**second_fields, "action": "add"}).text
    assert "Déclaré manuellement" not in first.post(skin_url, data={**first_fields, "action": "remove"}).text
    assert "Déclaré manuellement" in second.get(catalogue).text

    _set_primary(first, FRIEND)
    assert first.post(goal_url, data={**first_fields, "action": "remove"}).status_code == 409
    assert first.post(skin_url, data={**first_fields, "action": "add"}).status_code == 409
    assert first.get("/tableau-de-bord", params={"refresh": 1, "player_tag": "#MATHIS"}).status_code == 409
    assert first.get("/objectifs").context["goals"] == []
    _set_primary(first, MATHIS)
    assert target.format(2) in first.get("/objectifs").text
    assert target.format(3) in second.get("/objectifs").text
    assert read_prestige_goals(archive_path, "#MATHIS")[0].target_prestige == 8
    assert read_skin_collection(archive_path, "#MATHIS") == {ROCKSTAR_COLT: SkinStatus(True, False)}


def test_account_dashboard_reads_archived_stats_after_restart_during_an_api_outage(client_factory, monkeypatch):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    client, _ = client_factory(_reply)
    assert _enter(client, "Mathis").status_code == 303
    _set_primary(client, MATHIS)

    restarted, requests = client_factory(lambda _: httpx.Response(503))
    restarted.cookies.set(SESSION_COOKIE, client.cookies[SESSION_COOKIE])
    page = restarted.get("/tableau-de-bord")
    assert page.status_code == 200 and "DERNIER TOTAL RELEVÉ" in page.text
    assert "Suivi automatique activé" in page.text and "La dernière collecte a échoué" in page.text
    assert "Dernière collecte réussie" not in page.text and "Dernière récupération" not in page.text
    assert "<h2>Mathis</h2>" in page.text and "Arène de Mathis" in page.text
    assert page.context["profile"]["trophies"] == "10\u202f400"
    assert len(requests) == 2


def test_dashboard_only_dates_a_complete_collection_and_separates_tracking_from_availability(
    client_factory, archive_path, monkeypatch,
):
    client, requests = client_factory(_reply)
    token = accounts.create_account(archive_path, "Camille", PASSWORD)
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#MATHIS", "Mathis")
    collector = main.app.state.collector
    with monkeypatch.context() as patch:
        patch.delenv("BRAWL_API_TOKEN")
        unavailable = client.get("/tableau-de-bord")
        assert "Suivi automatique activé" in unavailable.text and "Collecte indisponible" in unavailable.text
        assert "Dernière collecte réussie" not in unavailable.text and "BRAWL_API_TOKEN" not in unavailable.text
    with monkeypatch.context() as patch:
        patch.setattr(collector, "is_collecting", lambda tag: tag == "#MATHIS")
        collecting = client.get("/tableau-de-bord")
        assert "Suivi automatique activé" in collecting.text and "Collecte en cours" in collecting.text
        assert "Dernière collecte réussie" not in collecting.text and not requests

    success = client.get("/tableau-de-bord")
    stamp = collector.latest("#MATHIS").fetched_at
    assert "Suivi automatique activé" in success.text and "Tu peux fermer le site" in success.text
    assert "Dernière collecte réussie" in success.text and f'datetime="{stamp.isoformat()}"' in success.text
    assert "Collecte en cours" not in success.text and "15 minutes" not in success.text
    assert len(requests) == 2


@pytest.mark.parametrize("failure", ["profile", "battlelog", "archive", "trophies", "missing_total"])
def test_dashboard_does_not_report_partial_results_as_success(client_factory, archive_path, monkeypatch, failure):
    def reply(request):
        section = "battlelog" if request.url.path.endswith("/battlelog") else "profile"
        if failure == "missing_total" and section == "profile":
            return httpx.Response(200, json={"tag": "#MATHIS", "name": "Mathis"})
        return httpx.Response(503) if failure == section else _reply(request)

    def fail_write(*args):
        raise sqlite3.OperationalError("Erreur simulée")

    client, _ = client_factory(reply)
    token = accounts.create_account(archive_path, "Camille", PASSWORD)
    client.cookies.set(SESSION_COOKIE, token)
    assert accounts.save_primary_profile(archive_path, token, "#MATHIS", "Mathis")
    if failure in ("archive", "trophies"):
        write = "save_battles" if failure == "archive" else "save_trophy_points"
        monkeypatch.setattr(f"app.collection.{write}", fail_write)
    page = client.get("/tableau-de-bord")
    assert main.app.state.collector.latest("#MATHIS").fetched_at is not None
    assert "Suivi automatique activé" in page.text and "Dernière collecte incomplète" in page.text
    assert "Dernière collecte réussie" not in page.text and "Dernière récupération" not in page.text


def test_new_post_actions_require_csrf_and_logout_revokes_the_cookie(client_factory):
    client, _ = client_factory(_reply)
    credentials = {"username": "Mathis", "password": PASSWORD}
    assert client.post("/inscription", data=credentials).status_code == 403
    assert client.post("/connexion", data=credentials).status_code == 403
    assert _enter(client, "Mathis").status_code == 303
    old_cookie = client.cookies[SESSION_COOKIE]
    page = client.get(MATHIS)
    assert client.post(MATHIS + "/profil-principal", data={"csrf_token": "incorrect"}).status_code == 403
    assert "Choisis ton profil principal" in client.get("/tableau-de-bord").text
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
def test_secure_cookie_attributes(client_factory, registration_mailer, monkeypatch, scheme, force_secure):
    monkeypatch.setenv("BRAWL_SECURE_COOKIES", force_secure)
    client_factory()
    client = TestClient(main.app, base_url=f"{scheme}://testserver", client=("192.0.2.1", 50000))
    form = client.get("/inscription")
    form_cookie = form.headers["set-cookie"]
    assert form_cookie.startswith(f"__Host-{REGISTRATION_COOKIE}=")
    assert {"secure", "httponly", "samesite=lax", "path=/"} <= set(form_cookie.lower().split("; "))

    guest_token = form.cookies[f"__Host-{REGISTRATION_COOKIE}"]
    # Le proxy HTTPS transmet ce cookie à l'application même si son URL interne est HTTP.
    cookie_header = f"__Host-{REGISTRATION_COOKIE}={guest_token}"
    sent = client.post("/inscription", headers={"cookie": cookie_header}, data={
        "action": "send", "age_15": "yes", "email": "mathis@example.com", "csrf_token": _csrf(form),
    }, follow_redirects=False)
    assert sent.status_code == 303
    [request_cookie] = [value for value in sent.headers.get_list("set-cookie") if value.startswith(f"__Host-{CHALLENGE_COOKIE}=")]
    assert {"secure", "httponly", "samesite=lax", "path=/"} <= set(request_cookie.lower().split("; "))
    request_token = sent.cookies[f"__Host-{CHALLENGE_COOKIE}"]
    created = client.post(
        "/inscription", headers={"cookie": f"{cookie_header}; __Host-{CHALLENGE_COOKIE}={request_token}"}, data={
            "action": "complete", "age_15": "yes", "username": "Mathis", "password": PASSWORD, "password_confirmation": PASSWORD,
            "code": registration_mailer.messages[-1][1], "csrf_token": _csrf(form),
    }, follow_redirects=False)
    assert created.status_code == 303
    session_cookie = created.headers.get_list("set-cookie")[0]
    assert session_cookie.startswith(f"__Host-{SESSION_COOKIE}=")
    assert {"secure", "httponly", "samesite=lax", "path=/", f"max-age={accounts.SESSION_SECONDS}"} <= set(
        session_cookie.lower().split("; ")
    )
    assert "domain=" not in session_cookie.lower()
    cleared = created.headers.get_list("set-cookie")[1:]
    assert all(any(name in cookie and "Max-Age=0" in cookie for cookie in cleared)
               for name in (REGISTRATION_COOKIE, CHALLENGE_COOKIE))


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
    assert response.status_code == 303 and response.headers["location"] == "/tableau-de-bord"
    assert requests == []
