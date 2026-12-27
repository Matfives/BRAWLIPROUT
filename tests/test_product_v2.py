"""Régressions produit sur des comptes, clubs et parties synthétiques."""
import re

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
