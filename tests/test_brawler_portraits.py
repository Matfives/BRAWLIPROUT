import re
from html import unescape

from PIL import Image

from app.battle_archive import save_battles
from app.brawler_catalog import APP_PATH, PORTRAIT_DIRECTORY, brawler_catalog, brawler_portrait_path
from app.prestige_goals import save_prestige_goal

CROW = 16000012
UNKNOWN_ID = 16000999
PLAYER = "#2ABC123"


def test_catalogued_portraits_are_valid_local_webp_images():
    filenames = set()
    for key, row in brawler_catalog().items():
        assert row["name_fr"]
        if not row.get("portrait_source"):
            continue
        assert brawler_portrait_path(int(key)) == f"brawler-portraits/{key}.webp"
        filename = f"{key}.webp"
        filenames.add(filename)
        with Image.open(APP_PATH / "static" / PORTRAIT_DIRECTORY / filename) as image:
            assert image.format == "WEBP"
            image.load()
            assert 0 < image.width <= 240 and image.height > 0
            assert image.convert("RGBA").getchannel("A").getbbox() is not None
    assert filenames and filenames == {path.name for path in (APP_PATH / "static" / PORTRAIT_DIRECTORY).glob("*.webp")}


def test_roster_searches_french_and_api_names_and_keeps_detail_filters(client_factory, profile):
    profile["brawlers"].append({"id": CROW, "name": "CROW", "trophies": 800})
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    for query in ("corb", "crow"):
        roster = client.get("/local/brawlers", params={"q": query, "sort": "prestige"})
        assert roster.status_code == 200
        assert (
            f'src="/static/brawler-portraits/{CROW}.webp" width="112" height="112" alt="" '
            'decoding="async">' in roster.text
        )
        link = re.search(r'aria-label="Voir la fiche de Corbac" href="([^"]+)"', roster.text)
        assert link is not None
        detail = client.get(unescape(link[1]))
        assert detail.status_code == 200
        assert "<h1><span>Corbac</span></h1>" in detail.text
        assert f'src="/static/brawler-portraits/{CROW}.webp" width="112" height="112" alt=""' in detail.text
        assert f'href="/local/brawlers?q={query}&amp;sort=prestige">Retour aux brawlers</a>' in detail.text

    image = client.get(f"/static/brawler-portraits/{CROW}.webp")
    assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
    assert len(requests) == 2


def test_an_unknown_id_keeps_its_name_and_uses_a_neutral_portrait(client_factory, profile):
    profile["brawlers"].append({"id": UNKNOWN_ID, "name": "Nouveau brawler"})
    client, _ = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    roster = client.get("/local/brawlers?q=Nouveau")
    assert f'aria-label="Voir la fiche de Nouveau brawler" href="/local/brawlers/{UNKNOWN_ID}?q=Nouveau"' in roster.text
    assert 'class="brawler-portrait brawler-portrait-missing brawler-portrait-large" aria-hidden="true"' in roster.text
    # Les logos de la navigation sont indépendants du catalogue de portraits.
    assert "<img" not in roster.text.split("<main ", 1)[1].split("</main>", 1)[0]
    detail = client.get(f"/local/brawlers/{UNKNOWN_ID}")
    assert "<h1><span>Nouveau brawler</span></h1>" in detail.text
    assert 'class="brawler-portrait brawler-portrait-missing brawler-portrait-large" aria-hidden="true"' in detail.text


def test_duels_keep_all_the_players_picks_in_order_on_home_and_detail(client_factory, profile, battlelog):
    profile["brawlers"].append({"id": CROW, "name": "CORBAC", "trophies": 810})
    battlelog["items"] = [{
        "battleTime": "20261205T160000.000Z",
        "event": {"mode": "duels", "map": "Carte des duels"},
        "battle": {"result": "victory", "trophyChange": 8, "players": [
            {"tag": "#OTHER", "brawlers": [{"id": 16000010, "name": "EL PRIMO"}]},
            {"tag": "2abc123", "brawlers": [{"id": CROW}, {"id": 16000026, "name": "BIBI"}, {"name": "PIPER"}]},
        ]},
    }, {
        "battleTime": "20261205T150000.000Z",
        "event": {"mode": "duels", "map": "Ancienne carte"},
        "battle": {"players": [{"tag": PLAYER, "brawlers": [{"name": "CROW"}]}]},
    }]
    client, requests = client_factory()

    for url in ("/local/tableau-de-bord", f"/local/brawlers/{CROW}"):
        page = client.get(url)
        assert page.status_code == 200
        row = page.text.split('<li class="battle-row">', 1)[1].split("</li>", 1)[0]
        assert re.findall(r'src="/static/brawler-portraits/(\d+)\.webp"', row) == [str(CROW), "16000026"]
        assert re.findall(r'<span>(Corbac|Billie|Polly)</span>', row) == ["Corbac", "Billie", "Polly"]
        assert 'class="brawler-portrait brawler-portrait-missing"' in row
        assert "El Costo" not in row and "Variation du match" in row
        assert "Ancienne carte" in page.text
    assert len(requests) == 2


def test_goals_and_ranked_comparison_render_local_portraits_without_profile_fetch(client_factory, archive_path):
    save_prestige_goal(archive_path, PLAYER, CROW, "CROW", 2)
    save_battles(archive_path, PLAYER, [{
        "battleTime": "20261205T160000.000Z",
        "event": {"mode": "brawlBall", "map": "Carte classée"},
        "battle": {"type": "soloRanked", "result": "victory", "teams": [
            [{"tag": "#OTHER", "brawler": {"id": 16000001, "name": "COLT"}}],
            [{"tag": PLAYER, "brawler": {"id": CROW, "name": "CROW"}}],
        ]},
    }])
    client, requests = client_factory()
    asset = f'src="/static/brawler-portraits/{CROW}.webp"'

    goals = client.get("/local/objectifs")
    assert goals.status_code == 200 and asset in goals.text
    assert f'href="/local/brawlers/{CROW}#objectif-prestige">Corbac</a>' in goals.text

    ranked = client.get("/local/ranked", params={"map": "Carte classée"})
    assert ranked.status_code == 200
    comparison = ranked.text.split('id="comparaison-brawlers"', 1)[1].split("</section>", 1)[0]
    assert asset in comparison and ">Corbac</a>" in comparison
    assert 'src="/static/brawler-portraits/16000001.webp"' not in ranked.text
    assert requests == []
