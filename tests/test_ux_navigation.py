import httpx

from test_account_pages import _enter, _set_primary
from test_clubs import sample

from app.main import templates


def test_guest_shell_and_fallback(client_factory, monkeypatch):
    client, calls = client_factory()
    page = client.get("/")
    assert 'id="ux-search"' in page.text and 'class="ux-bottom"' in page.text
    assert 'href="/admin"' not in page.text
    monkeypatch.setitem(templates.env.globals, "ux_v2", False)
    old = client.get("/")
    assert 'class="site-header shell"' in old.text and "ux-v2.js" not in old.text
    assert not calls


def test_public_navigation_keeps_tag_and_does_not_collect(client_factory):
    client, calls = client_factory()
    for path in ["/joueurs/2ABC123/ranked", "/recaps?tag=2ABC123", "/joueurs/2ABC123/modes"]:
        page = client.get(path)
        assert page.status_code == 200
        for suffix in ["ranked", "trophees", "modes", "brawlers"]:
            assert f'href="/joueurs/2ABC123/{suffix}"' in page.text
        assert 'href="/recaps?tag=2ABC123"' in page.text
        assert 'data-roster="/joueurs/2ABC123/brawlers"' in page.text
    club = client.get("/recaps?type_bilan=club&tag=2ABC123")
    assert 'href="/clubs/2ABC123"' in club.text
    assert '/joueurs/2ABC123' not in club.text
    assert not calls


def test_dashboard_and_public_player_have_distinct_destinations(client_factory, profile, battlelog):
    def reply(request):
        if "/clubs/" in request.url.path:
            return httpx.Response(200, json=sample())
        if request.url.path.endswith("/battlelog"):
            return httpx.Response(200, json=battlelog)
        tag = request.url.path.split("/")[3]
        return httpx.Response(200, json=dict(profile, tag=tag, club={"tag": "#ABC", "name": "Orage"}))

    client, calls = client_factory(reply)
    _enter(client, "Orion")
    assert "Sans profil principal" in client.get("/tableau-de-bord").text
    _set_primary(client, "/joueurs/2ABC123")
    home = client.get("/tableau-de-bord")
    assert 'class="ux-metrics"' in home.text and 'href="/clubs/ABC"' in home.text
    assert 'data-roster="/brawlers"' in home.text
    assert 'href="/parametres"' in home.text and 'href="/admin"' not in home.text
    club = client.get("/clubs/ABC")
    assert 'href="/joueurs/ABC0"' in club.text
    friend = client.get("/joueurs/ABC0")
    assert 'href="/joueurs/ABC0/ranked"' in friend.text
    before = len(calls)
    ranked = client.get("/joueurs/ABC0/ranked")
    assert 'href="/clubs/ABC"' in ranked.text
    assert 'href="/recaps?tag=ABC0"' in ranked.text
    assert ranked.context["signed_in_account"].primary_tag == "#2ABC123"
    assert len(calls) == before
