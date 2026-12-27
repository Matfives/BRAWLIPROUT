"""Régressions produit sur des comptes, clubs et parties synthétiques."""
import re
from datetime import datetime, timedelta, timezone

import httpx

from app import accounts
from app.battle_participants import player_teammates, visible_entry
from test_account_pages import _csrf
from test_clubs import sample
from test_stream_multi import lab
from test_streaming import state


def test_withdrawal_cached_club_and_nested_players(client_factory, monkeypatch):
    client, calls = client_factory(lambda request: httpx.Response(200, json=sample()))
    assert "Joueur 1" in client.get("/clubs/ABC").text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "abc1")
    html = client.get("/clubs/ABC").text
    assert "Joueur 1" not in html and "ABC1" not in html and "Joueur 0" in html
    assert len(calls) == 1
    members = sample()["members"]
    item = dict(teams=[members], starPlayer=members[1], players=members)
    assert player_teammates(item, "#ABC0") == {"#ABC2": "Joueur 2"}
    assert "Joueur 1" not in str(visible_entry(item))
    assert "Joueur 1" in str(item)
    assert client.get("/joueurs/ABC0/ranked?teammate=abc1").status_code == 404


def test_confirm_exact_stream_impact(lab):
    studio, _ = lab
    studio.settings()
    user = studio.user(1)
    path = "/joueurs/OTHER"
    post = path + "/profil-principal"
    page = user.client.get(path)
    assert "stream_confirm" not in page.text
    data = dict(csrf_token=_csrf(page), confirm_replace=user.tag)
    token = user.act("issue").json()["token"]
    assert user.client.post(post, data=data).status_code == 409
    preview = user.client.get(path)
    assert "source OBS sera révoquée" in preview.text and "sera interrompu" not in preview.text
    data["stream_confirm"] = preview.context["impact"]["proof"]
    user.act("start")
    assert user.client.post(post, data=data).status_code == 409
    assert state(user.client, token).status_code == 200
    live = user.client.get(path)
    assert "live Streaming en cours sera interrompu" in live.text
    data["stream_confirm"] = re.search(r'name="stream_confirm" value="([^"]+)"', live.text)[1]
    assert user.client.post(post, data=data, follow_redirects=False).status_code == 303
    assert state(user.client, token).status_code == 404
    assert accounts.read_account(studio.db, user.token).primary_tag == "#OTHER"


def test_private_favorites_and_hidden_primary(lab, monkeypatch):
    studio, calls = lab
    user = studio.user(3)
    client = user.client
    assert accounts.set_favorite(studio.db, user.token, "#OTHER", name="Discret")
    assert accounts.set_favorite(studio.db, user.token, "#VISIBLE", name="Orage")
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "other,nova3")
    for path in ("/", "/parametres", "/tableau-de-bord", "/joueurs/VISIBLE"):
        page = client.get(path)
        assert page.status_code == 200 and "#NOVA3" not in page.text and "Discret" not in page.text
    before = len(calls)
    home = client.get("/")
    assert "Orage" in home.text and 'value="favoris"' in home.text
    result = client.post("/joueurs/VISIBLE/favori", data=dict(
        csrf_token=_csrf(home), action="remove", retour="favoris"), follow_redirects=False)
    assert result.headers["location"] == "/#favoris"
    assert "Aucun favori pour le moment" in client.get("/").text and len(calls) == before
    monkeypatch.delenv("BRAWL_WITHDRAWN_TAGS")
    assert "Discret" in client.get("/").text


def test_recap_errors_calendar_and_withdrawn_partner(client_factory, archive_path, monkeypatch):
    from app.weekly import WEEK, bounds, monday
    from app.battle_archive import save_battles
    from test_weekly import TAG, game
    client, calls = client_factory()
    current = monday(datetime.now(timezone.utc))
    start, _ = bounds(current)
    save_battles(archive_path, TAG, [game(start + timedelta(microseconds=i), "teamRanked") for i in range(7)])
    url = f"/recaps?tag={TAG[1:]}&type_bilan=classe"
    error = client.get(url + "&semaine=jamais")
    assert error.status_code == 422 and 'role="alert"' in error.text and "<form" in error.text
    page = client.get(url)
    assert page.context["day"] == current and "Luna" in page.text
    assert not client.get(url + f"&semaine={current-WEEK}").context.get("available")
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "#Y22")
    for path in (url, f"/joueurs/{TAG[1:]}/ranked"):
        page = client.get(path)
        assert page.status_code == 200 and "Luna" not in page.text and "Y22" not in page.text
    assert not calls


def test_product_destinations(lab):
    studio, _ = lab
    client = studio.user(5).client
    assert client.get("/connexion", follow_redirects=False).headers["location"] == "/tableau-de-bord"
    assert client.get("/connexion?club=abc&days=30", follow_redirects=False).headers["location"] == "/clubs/ABC?days=30"
    assert client.get("/connexion?club=//bad", follow_redirects=False).headers["location"] == "/tableau-de-bord"
    own = client.get("/joueurs/NOVA5").text
    assert "Mes brawlers" in own and "Retour au profil" not in own
    assert "Ses brawlers" in client.get("/joueurs/NOVA4").text
    board = client.get("/tableau-de-bord").text
    assert board.index('id="history-title"') < board.index('id="db-curve-heading"')
    assert "Écart indisponible" not in board and "Premier total enregistré" in board


def test_previous_reference_uses_real_time_and_does_not_invent_a_week(archive_path):
    import sqlite3
    from app.weekly import WEEK, recap
    from test_weekly import DAY, END, START, TAG, seed
    seed(archive_path)
    earlier = START - timedelta(days=19)
    with sqlite3.connect(archive_path) as db:
        db.execute("INSERT INTO account_trophy_points VALUES(NULL,?,?,?)",
                   (TAG, earlier.isoformat(timespec="microseconds"), 40500))
    curve = recap(archive_path, TAG, "trophees", DAY, END)["curve"]
    assert curve["first"] == 40500 and curve["delta"] == 784
    assert "antérieure" in curve["coverage"] and "10/12/2025" in curve["span"]
    assert not recap(archive_path, TAG, "trophees", DAY - WEEK, END)["available"]


def test_withdrawn_members_never_reach_club_recap_or_canvas(client_factory, archive_path, monkeypatch):
    from test_weekly import DAY, seed
    seed(archive_path)
    client, calls = client_factory()
    url = f"/recaps?tag=BPP&type_bilan=club&semaine={DAY}"
    assert "Léo" in client.get(url).text
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "yyy,old")
    page = client.get(url)
    assert page.status_code == 200 and "<canvas" in page.text and "Léo" not in page.text
    assert page.context["count"] == 3 and not calls


def test_withdrawal_limits_stream_history_and_keeps_other_sources(lab, monkeypatch):
    studio, _ = lab
    studio.settings()
    first, other = studio.user(7), studio.user(8)
    token = first.act("issue").json()["token"]
    second = other.act("issue").json()["token"]
    first.act("start")
    monkeypatch.setenv("BRAWL_WITHDRAWN_TAGS", "nova7")
    assert state(first.client, token).status_code == 404
    assert state(other.client, second).status_code == 200
    assert "NOVA7" not in first.client.get("/streaming/sessions?history=true").text
    assert "#NOVA7" not in studio.admin.get("/admin/streaming/pilotage").text


def test_old_success_stays_visible_during_outage(lab):
    studio, _ = lab
    user = studio.user(9)
    client = user.client
    client.get("/tableau-de-bord")
    last = client.app.state.collector.latest(user.tag)
    last.last_success_at = datetime.now(timezone.utc) - timedelta(days=10)
    last.fetched_at = None
    last.profile = last.items = None
    last.profile_error = last.battles_error = "Indisponible"
    page = client.get("/tableau-de-bord")
    assert "Données anciennes" in page.text and "La dernière collecte a échoué" in page.text
    assert last.last_success_at.isoformat() in page.text
