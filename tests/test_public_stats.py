import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from app import main
from app.account_prestige_trophies import save_account_prestige_trophies
from app.battle_archive import save_battles
from test_account_pages import _csrf, _enter, _set_primary
from test_account_trophy_history import _seed as _seed_account_trophy_history

JADE, MATFIVES = "#8JADE", "#MATFIVES"
JADE_PROFILE, MATFIVES_PROFILE = "/joueurs/8JADE", "/joueurs/MATFIVES"
COLT = {"id": 16000001, "name": "COLT"}
BULL = {"id": 16000002, "name": "BULL"}
SPIKE = {"id": 16000005, "name": "SPIKE"}
MAYA = {"tag": "#TEAM1", "name": "Maya"}


def _showdown(tag, date, mode, map_id, change, rank, brawler):
    return {
        "battleTime": date.isoformat(),
        "event": {"mode": mode, "id": map_id, "map": "Skull Creek"},
        "battle": {
            "type": "ranked", "mode": mode, "rank": rank, "trophyChange": change,
            "teams": [[{"tag": "#RIVAL", "brawler": SPIKE}], [{"tag": tag, "brawler": brawler}]],
        },
    }


def _ranked(tag, date, result, *, ally=True):
    player = {"tag": tag, "brawler": COLT}
    rival = {"tag": "#RIVAL", "brawler": SPIKE}
    teams = [[rival], [MAYA, player]] if ally else [[rival, MAYA], [player]]
    return {
        "battleTime": date.isoformat(),
        "event": {"mode": "brawlBall", "map": "Backyard Bowl"},
        "battle": {"type": "soloRanked", "mode": "brawlBall", "result": result, "teams": teams},
    }


def _seed_archive(path):
    now = datetime.now(timezone.utc)
    shared = [_ranked(JADE, now - timedelta(minutes=i + 1), "victory" if i < 21 else "defeat") for i in range(22)]
    save_battles(path, JADE, [
        _showdown(JADE, now - timedelta(hours=4), "duoShowdown", 15000945, 9, 1, COLT),
        _showdown(JADE, now - timedelta(hours=5), "soloShowdown", 15000944, -4, 8, SPIKE),
        _showdown(JADE, now - timedelta(days=8), "duoShowdown", 15000945, 12, 2, COLT),
        _ranked(JADE, now, "defeat", ally=False),
        *shared,
    ])
    save_battles(path, MATFIVES, [
        _showdown(MATFIVES, now - timedelta(hours=4), "duoShowdown", 15000945, -6, 4, COLT),
        _showdown(MATFIVES, now - timedelta(hours=5), "soloShowdown", 15000944, 7, 2, SPIKE),
        _ranked(MATFIVES, now, "defeat"),
    ])
    return shared


@pytest.fixture
def shared_ranked_entries(archive_path):
    return _seed_archive(archive_path)


@pytest.fixture
def shared_trophy_histories(archive_path):
    now = datetime.now(timezone.utc)
    first, middle, last = (now - timedelta(days=age) for age in (41, 18, 1))
    _seed_account_trophy_history(archive_path, [
        (MATFIVES, last, 31200),
        (JADE, first, 40000), (JADE, middle, 40080), (JADE, last, 40050),
    ])
    save_account_prestige_trophies(
        archive_path, MATFIVES, {"brawlers": [{**COLT, "trophies": 950, "prestigeLevel": 0}]}, recorded_at=last,
    )
    for date, brawler in (
        (first, {**BULL, "trophies": 700, "prestigeLevel": 2}),
        (middle, {**BULL, "trophies": 300}),
        (last, {**BULL, "trophies": 720, "prestigeLevel": 2}),
    ):
        save_account_prestige_trophies(archive_path, JADE, {"brawlers": [brawler]}, recorded_at=date)


def _reply(request):
    tag = request.url.path.split("/")[3]
    if request.url.path.endswith("/battlelog"):
        return httpx.Response(200, json={"items": []})
    names = {JADE: "Jade", MATFIVES: "Matfives"}
    return httpx.Response(200, json={"tag": tag, "name": names[tag], "trophies": 10400, "brawlers": []})


def _link(page, label):
    match = re.search(r'href="([^"]+)"[^>]*>\s*' + re.escape(label) + r'\s*</a>', page.text)
    assert match is not None, label
    return unescape(match[1])


def test_favorite_opens_tagged_modes_and_a_shareable_duo_map(
    client_factory, shared_ranked_entries, monkeypatch,
):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    monkeypatch.setenv("BRAWL_PLAYER_TAG", MATFIVES)
    mathis, requests = client_factory(_reply)
    assert _enter(mathis, "Mathis").status_code == 303
    _set_primary(mathis, MATFIVES_PROFILE)
    jade = mathis.get(JADE_PROFILE)
    assert mathis.post(JADE_PROFILE + "/favori", data={"action": "add", "csrf_token": _csrf(jade)}).status_code == 200
    assert f'href="{JADE_PROFILE}"' in mathis.get("/").text

    requests.clear()
    monkeypatch.delenv("BRAWL_API_TOKEN")
    modes = mathis.get(_link(jade, "Ses modes"))
    assert modes.url.path == JADE_PROFILE + "/modes"
    assert _link(modes, "Retour au profil") == JADE_PROFILE
    assert _link(modes, "Bilan global par carte") == JADE_PROFILE + "/cartes"
    global_maps = mathis.get(JADE_PROFILE + "/cartes", params={"mode": "showdown", "format": "duo", "period": 7})
    assert global_maps.context["report"].totals.net_trophies == 9

    mode = mathis.get(JADE_PROFILE + "/modes/showdown")
    card = re.search(r'class="mode-map-link" href="([^"]+)"', mode.text)
    assert card is not None and "Skull Creek" in mode.text
    detail = mathis.get(unescape(card[1]))
    assert detail.context["report"].totals.net_trophies == 17
    path = detail.url.path
    filters = {"map": "Skull Creek", "format": "duo", "period": "7", "brawler": str(COLT["id"])}
    copied_link = f"{path}?{urlencode(filters)}"
    anonymous = TestClient(main.app)
    shared = anonymous.get(copied_link)
    assert shared.status_code == 200 and path == JADE_PROFILE + "/modes/showdown/carte"
    assert "Joueur <strong>#8JADE</strong>" in shared.text
    assert '<option value="duo" selected>Duo</option>' in shared.text
    assert '<option value="16000001" selected>Colt</option>' in shared.text
    assert f'method="get" action="{path}"' in shared.text
    assert 'src="/cartes/apercu/15000945.webp"' in shared.text and "Ses brawlers sur Skull Creek" in shared.text
    assert "Mes objectifs" not in shared.text and 'method="post"' not in shared.text
    report = shared.context["report"]
    assert (report.totals.entries, report.totals.net_trophies) == (1, 9)
    assert report.showdown_placements[0].counts == (1, 0, 0, 0, 0)
    assert [row.name for row in report.comparison] == ["Colt"]
    back = urlsplit(_link(shared, "Survivant"))
    assert back.path == JADE_PROFILE + "/modes/showdown"
    assert parse_qs(back.query) == {"format": ["duo"], "period": ["7"], "brawler": ["16000001"]}
    assert anonymous.get("/cartes/apercu/15000945.webp").headers["content-type"] == "image/webp"

    personal = mathis.get(path.replace(JADE_PROFILE, MATFIVES_PROFILE), params=filters)
    assert personal.context["report"].totals.net_trophies == -6
    assert 'href="/tableau-de-bord">Mon profil</a>' in modes.text
    assert "<h2>Matfives</h2>" in mathis.get("/tableau-de-bord").text
    assert requests == []


def test_public_ranked_pagination_keeps_the_player_and_teammate(client_factory, shared_ranked_entries, monkeypatch):
    monkeypatch.setenv("BRAWL_PLAYER_TAG", MATFIVES)
    monkeypatch.delenv("BRAWL_API_TOKEN")
    anonymous, requests = client_factory(lambda _: httpx.Response(503))
    path = JADE_PROFILE + "/ranked"
    filters = {"period": "7", "brawler": "16000001", "mode": "brawlBall", "map": "Backyard Bowl"}
    first = anonymous.get(path, params=filters)
    assert first.context["report"].totals.total == 23
    assert "Page 1 sur 2" in first.text and "Ses coéquipiers" in first.text
    teammate = re.search(r'href="([^"]+)"[^>]*>\s*Maya\s*<small class="roster-period">#TEAM1</small>', first.text)
    assert teammate is not None
    filtered_link = unescape(teammate[1])
    assert urlsplit(filtered_link).path == path
    selected = anonymous.get(filtered_link)
    assert selected.context["report"].totals.total == 22 and selected.context["report"].totals.victories == 21
    assert selected.context["report"].recent == shared_ranked_entries[:20]
    assert 'name="teammate" value="#TEAM1"' in selected.text
    following = _link(selected, "Suivante")
    next_page = urlsplit(following)
    assert next_page.path == path and next_page.fragment == "ranked-recent"
    expected = filters | {"teammate": "#TEAM1", "page": "2", "comparison_sort": "volume"}
    assert parse_qs(next_page.query) == {key: [value] for key, value in expected.items()}

    private_window = TestClient(main.app)
    direct = private_window.get(following.replace(JADE_PROFILE, "/joueurs/%238jade"))
    assert direct.url.path == path and direct.history[0].status_code == 303
    assert "Joueur <strong>#8JADE</strong>" in direct.text and "Page 2 sur 2" in direct.text
    assert direct.context["report"].recent == shared_ranked_entries[20:]
    assert _link(direct, "Retour au profil") == JADE_PROFILE
    assert urlsplit(_link(direct, "Précédente")).path == path
    other = private_window.get(MATFIVES_PROFILE + "/ranked", params=expected)
    assert other.context["report"].totals.victories == 0 and other.context["report"].totals.defeats == 1
    assert requests == []


def test_trophy_history_stays_on_the_searched_player_while_signed_in(
    client_factory, shared_trophy_histories, archive_path, monkeypatch,
):
    monkeypatch.setenv("BRAWL_LOCAL_DASHBOARD_ENABLED", "0")
    monkeypatch.setenv("BRAWL_PLAYER_TAG", MATFIVES)

    def reply(request):
        response = _reply(request)
        if request.url.path.endswith("/battlelog"):
            return response
        profile = response.json()
        if profile["tag"] == JADE:
            profile.update(trophies=40050, brawlers=[
                {**COLT, "trophies": 950, "prestigeLevel": 0},
                {**SPIKE, "trophies": 420, "prestigeLevel": 1},
                {**BULL, "trophies": 300, "prestigeLevel": 2},
                {"id": 16000000, "name": "SHELLY", "trophies": 600},
            ])
        else:
            profile.update(trophies=31200, brawlers=[{**COLT, "trophies": 950, "prestigeLevel": 0}])
        return httpx.Response(200, json=profile)

    mathis, requests = client_factory(reply)
    assert _enter(mathis, "Mathis").status_code == 303
    _set_primary(mathis, MATFIVES_PROFILE)
    requests.clear()

    profile = mathis.get("/joueurs", params={"tag": " #8jade "})
    assert profile.url.path == JADE_PROFILE
    public_history = JADE_PROFILE + "/trophees"
    link = re.search(r'<a class="trophy-history-link" href="([^"]+)">(.*?)</a>', profile.text, re.S)
    assert link is not None and link[1] == public_history
    assert "<strong>40\u202f050</strong>" in link[2] and "Évolution des trophées" in link[2]
    prestige_link = re.search(r'<a class="trophy-history-link" href="([^"]+\?series=prestige)">(.*?)</a>', profile.text, re.S)
    assert prestige_link is not None and prestige_link[1] == public_history + "?series=prestige"
    assert "<strong>1\u202f720</strong>" in prestige_link[2] and "Trophées de prestige" in profile.text
    archive_before = archive_path.read_bytes()

    assert mathis.get(prestige_link[1]).context["history"].latest.trophies == 1720
    recent = mathis.get(link[1])
    assert '<strong class="negative">−30 trophées</strong>' in recent.text
    monthly = mathis.get(recent.url.join(_link(recent, "30 jours")))
    assert monthly.url.params["period"] == "30"
    assert '<strong class="positive">+50 trophées</strong>' in monthly.text
    assert [point.trophies for point in monthly.context["history"].points] == [40000, 40080, 40050]

    prestige = mathis.get(monthly.url.join(_link(monthly, "Trophées de prestige")))
    assert dict(prestige.url.params) == {"series": "prestige", "period": "30"}
    assert '<td>Relevé incomplet</td>' in prestige.text
    assert '<line class="chart-gap"' in prestige.text and "<dd>1\u202f720</dd>" in prestige.text
    assert '<strong class="positive">+20 trophées</strong>' in prestige.text
    full_prestige = mathis.get(prestige.url.join(_link(prestige, "Tout le suivi")))
    assert dict(full_prestige.url.params) == {"series": "prestige", "period": "all"}
    for page in (recent, monthly, prestige, full_prestige):
        assert page.status_code == 200 and page.url.path == public_history
        assert "Joueur <strong>#8JADE</strong>" in page.text
        assert _link(page, "Retour au profil") == JADE_PROFILE

    anonymous = TestClient(main.app)
    direct = anonymous.get(str(prestige.url).replace(JADE_PROFILE, "/joueurs/%238jade"))
    assert direct.status_code == 200 and direct.history[0].status_code == 303
    assert direct.url == prestige.url and direct.context["history"] == prestige.context["history"]
    assert _link(direct, "Retour au profil") == JADE_PROFILE
    assert 'href="/connexion">Se connecter</a>' in direct.text

    dashboard = mathis.get(_link(prestige, "Mon profil"))
    assert "<h2>Matfives</h2>" in dashboard.text
    own_link = re.search(r'class="trophy-history-link" href="([^"]+)"', dashboard.text)
    assert own_link is not None and own_link[1] == "/trophees"
    own_history = mathis.get(own_link[1])
    assert own_history.context["history"].latest.trophies == 31200
    assert _link(own_history, "Retour au tableau de bord") == "/tableau-de-bord"
    own_prestige_link = re.search(r'href="/trophees\?series=prestige">(.*?)</a>', dashboard.text, re.S)
    assert own_prestige_link is not None and "<strong>0</strong>" in own_prestige_link[1]
    assert mathis.get("/trophees?series=prestige").context["history"].latest.trophies == 0
    assert archive_path.read_bytes() == archive_before
    assert len(requests) == 2 and all(request.url.path.split("/")[3] == JADE for request in requests)


def test_public_stats_are_read_only_with_a_clear_empty_archive(client_factory, archive_path):
    client, requests = client_factory()
    modes = client.get("/joueurs/8VIDE/modes")
    ranked = client.get("/joueurs/8VIDE/ranked")
    trophies = client.get("/joueurs/8VIDE/trophees")
    prestige = client.get("/joueurs/8VIDE/trophees?series=prestige")
    assert modes.status_code == ranked.status_code == 200
    assert "Aucun mode à trophées dans l’archive" in modes.text
    assert "Aucune entrée classée reconnue dans l’archive" in ranked.text
    assert "8VIDE" in modes.text and "8VIDE" in ranked.text and "Actualiser" not in modes.text + ranked.text
    assert trophies.status_code == prestige.status_code == 200
    assert "Aucun relevé de trophées" in trophies.text and "à partir du début du suivi" in trophies.text
    assert "Joueur <strong>#8VIDE</strong>" in trophies.text and _link(trophies, "Retour au profil") == "/joueurs/8VIDE"
    assert "La courbe corrigée commencera au premier relevé exploitable." in prestige.text
    assert 'class="trophy-chart"' not in trophies.text + prestige.text
    assert client.get("/joueurs/invalide!/modes").status_code == 400
    assert client.post("/joueurs/8VIDE/ranked").status_code == 405
    assert requests == [] and not archive_path.exists()


def test_profile_error_still_links_to_archived_stats(client_factory, shared_ranked_entries, shared_trophy_histories):
    client, requests = client_factory(lambda _: httpx.Response(503))
    profile = client.get(JADE_PROFILE)
    assert profile.status_code == 503
    modes = client.get(_link(profile, "Ses modes"))
    ranked = client.get(_link(profile, "Son classé"))
    history = client.get(_link(profile, "Évolution des trophées"))
    assert modes.status_code == ranked.status_code == history.status_code == 200
    assert modes.context["report"].mode_rows[0].name == "Survivant"
    assert ranked.context["report"].totals.total == 23
    assert history.url.path == JADE_PROFILE + "/trophees" and history.context["history"].latest.trophies == 40050
    assert len(requests) == 2  # Seule la fiche tente de collecter.
