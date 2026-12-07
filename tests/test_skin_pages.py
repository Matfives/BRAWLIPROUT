import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

from app import config, main
from app.skin_catalog import SKINS_PER_PAGE, skin_catalog
from app.skin_collection import set_manual_skin


def test_catalogue_and_its_links_are_available_without_env_or_database(client_factory, archive_path, monkeypatch):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    assert not config.ENV_FILE.exists() and not archive_path.exists()

    with client:
        home = client.get("/local/tableau-de-bord")
        collection = home.text.split('aria-labelledby="collection-title">', 1)[1].split("</section>", 1)[0]
        assert 'href="/local/skins">Catalogue des skins</a>' in collection

        page = client.get("/skins")
        assert page.status_code == 200 and "Catalogue des skins" in page.text
        assert page.text.count('class="skin-card"') == SKINS_PER_PAGE
        assert "Renseigne BRAWL_PLAYER_TAG" not in page.text and "Je possède ce skin" not in page.text
        assert all(source.startswith("/") for source in re.findall(r' src="([^"]+)"', page.text))

        unavailable_profile = client.get("/local/brawlers/16000001")
        assert 'href="/local/skins?brawler=16000001">Voir les skins</a>' in unavailable_profile.text
        assert client.get("/skins?brawler=16000001").status_code == 200
        image = client.get("/skins/illustration/29000002.webp")
        assert image.status_code == 200 and image.headers["content-type"] == "image/webp"
        assert image.content.startswith(b"RIFF")
        assert client.get("/skins/illustration/29999999.webp").status_code == 404

    assert requests == [] and not archive_path.exists()


def test_catalogue_combines_the_three_filters_and_renders_the_correct_local_assets(client_factory):
    client, requests = client_factory()
    page = client.get("/skins", params={"q": "rOckEUR", "brawler": "16000001", "rarity": "rare"})
    assert page.status_code == 200
    assert 'name="q" value="rOckEUR"' in page.text
    assert '<option value="16000001" selected>Colt</option>' in page.text
    assert '<option value="rare" selected>Rare</option>' in page.text
    assert 'id="skin-results">1 résultat</p>' in page.text
    assert ">COLT LE ROCKEUR</h2>" in page.text
    assert 'src="/skins/illustration/29000002.webp"' in page.text
    assert 'src="/static/brawler-portraits/16000001.webp"' in page.text
    assert requests == []


def test_unknown_rarity_and_no_results_are_visible(client_factory):
    client, _ = client_factory()
    unknown = client.get("/skins", params={"q": "star", "brawler": "16000000", "rarity": "unknown"})
    assert ">SHELLY STAR</h2>" in unknown.text
    assert '<option value="unknown" selected>Rareté inconnue</option>' in unknown.text
    assert "<p>Rareté inconnue</p>" in unknown.text

    no_result = client.get("/skins", params={"q": "introuvable999"})
    assert 'id="skin-results">0 résultat</p>' in no_result.text
    assert "Aucun skin ne correspond aux filtres" in no_result.text
    assert 'href="/skins">Réinitialiser</a>' in no_result.text


def test_pagination_keeps_the_filters(client_factory):
    client, _ = client_factory()
    first = client.get("/skins", params={"q": "colt", "brawler": "16000001"})
    link = re.search(r'href="([^"]+)">Suivante</a>', first.text)
    assert link
    target = unescape(link[1])
    assert parse_qs(urlsplit(target).query) == {"q": ["colt"], "brawler": ["16000001"], "page": ["2"]}
    second = client.get(target)
    assert 'aria-current="page">Page 2 sur 2</span>' in second.text
    assert '<option value="16000001" selected>Colt</option>' in second.text


def test_missing_image_pack_keeps_the_skin_name_and_brawler_visible(client_factory, tmp_path, monkeypatch):
    client, _ = client_factory()
    monkeypatch.setattr(main, "SKIN_IMAGES_PATH", tmp_path / "images_absentes.zip")
    page = client.get("/skins", params={"q": "rockeur", "brawler": "16000001"})
    assert page.status_code == 200
    assert ">COLT LE ROCKEUR</h2>" in page.text and "<strong>Colt</strong>" in page.text
    assert "Illustration indisponible" in page.text and 'src="/skins/illustration/' not in page.text


def test_brawler_detail_presets_the_same_id_in_the_skin_catalogue(client_factory):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    detail = client.get("/local/brawlers/16000000")
    assert detail.status_code == 200
    link = re.search(r'href="([^"]+)">Voir les skins</a>', detail.text)
    assert link and link[1] == "/local/skins?brawler=16000000"
    catalogue = client.get(link[1])
    assert '<option value="16000000" selected>Shelly</option>' in catalogue.text
    assert len(requests) == 2  # La collecte du tableau de bord fournit le profil et le journal.


def test_manual_collection_works_with_only_a_tag_after_restart(client_factory, monkeypatch):
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    with client:
        detail = client.get("/local/brawlers/16000001")
        link = re.search(r'href="([^"]+)">Voir les skins</a>', detail.text)
        assert link and link[1] == "/local/skins?brawler=16000001"
        catalogue = client.get(link[1] + "&q=rockeur")
        assert '<option value="16000001" selected>Colt</option>' in catalogue.text
        add = re.search(r'action="(/local/skins/29000002/collection[^"]+)"', catalogue.text)
        assert add and "Je possède ce skin" in catalogue.text
        for _ in range(2):
            saved = client.post(unescape(add[1]), data={"action": "add"}, follow_redirects=False)
            assert saved.status_code == 303
        assert urlsplit(saved.headers["location"]).fragment == "skin-29000002"
        assert "Déclaré manuellement" in client.get(saved.headers["location"]).text
    assert requests == []

    client, requests = client_factory()
    filters = {"collection": "1", "brawler": "16000001", "q": "rockeur", "rarity": "rare", "page": "1"}
    with client:
        page = client.get("/local/skins", params=filters)
        assert page.headers["cache-control"] == "no-store"
        assert 'name="collection" value="1" checked' in page.text
        assert 'id="skin-results">1 résultat</p>' in page.text
        assert "Déclaré manuellement" in page.text and "Vu sur mon compte" not in page.text
        assert 'value="remove"' in page.text

        monkeypatch.setenv("BRAWL_PLAYER_TAG", "#8RIVAL")
        rival = client.get("/local/skins", params=filters)
        assert 'id="skin-results">0 résultat</p>' in rival.text
        monkeypatch.setenv("BRAWL_PLAYER_TAG", "#2ABC123")

        remove = re.search(r'action="(/local/skins/29000002/collection[^"]+)"', page.text)
        assert remove
        result = client.post(unescape(remove[1]), data={"action": "remove"})
        target = urlsplit(result.history[0].headers["location"])
        assert parse_qs(target.query) == {key: [value] for key, value in filters.items()}
        assert target.fragment == "skin-results"
        assert 'id="skin-results">0 résultat</p>' in result.text
        assert "Ta collection est vide" in result.text
        assert "Je possède ce skin" in client.get("/local/skins?q=rockeur").text
    assert requests == []


def test_collection_filter_paginates_personal_results_only(client_factory, archive_path):
    colt_skins = [skin for skin in skin_catalog() if skin.brawler_id == 16000001 and "colt" in skin.name.lower()]
    for skin in colt_skins[: SKINS_PER_PAGE + 1]:
        set_manual_skin(archive_path, "#2ABC123", skin.id, owned=True)
    client, requests = client_factory()
    first = client.get("/local/skins", params={"q": "colt", "brawler": "16000001", "collection": "1"})
    assert 'id="skin-results">25 résultats</p>' in first.text
    link = re.search(r'href="([^"]+)">Suivante</a>', first.text)
    assert link
    target = unescape(link[1])
    assert parse_qs(urlsplit(target).query) == {
        "q": ["colt"], "brawler": ["16000001"], "collection": ["1"], "page": ["2"],
    }
    second = client.get(target)
    assert 'aria-current="page">Page 2 sur 2</span>' in second.text
    assert second.text.count('class="skin-card"') == 1
    assert f'id="skin-{colt_skins[SKINS_PER_PAGE].id}"' in second.text
    assert requests == []


def test_observed_skin_has_its_own_status_and_outlasts_manual_removal(client_factory, profile):
    profile["brawlers"].append({"id": 16000001, "name": "COLT", "trophies": 760, "skin": {"id": 29000002}})
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    catalogue = "/local/skins?collection=1&q=rockeur"
    observation = client.get(catalogue)
    assert 'id="skin-results">1 résultat</p>' in observation.text
    assert "Vu sur mon compte" in observation.text and "Déclaré manuellement" not in observation.text
    assert "Je possède ce skin" in observation.text
    action = "/local/skins/29000002/collection?collection=1&q=rockeur"
    declared = client.post(action, data={"action": "add"})
    assert "Vu sur mon compte" in declared.text and "Déclaré manuellement" in declared.text
    removed = client.post(action, data={"action": "remove"})
    assert 'id="skin-results">1 résultat</p>' in removed.text
    assert "Vu sur mon compte" in removed.text and "Déclaré manuellement" not in removed.text
    assert len(requests) == 2


def test_collection_mutation_rejects_another_origin_and_unknown_skin(client_factory, archive_path):
    client, _ = client_factory()
    refused = client.post(
        "/local/skins/29000002/collection", data={"action": "add"}, headers={"Origin": "https://example.com"},
    )
    assert refused.status_code == 403
    missing = client.post("/local/skins/29999999/collection", data={"action": "add"})
    assert missing.status_code == 404
    assert client.post("/local/skins/29000002/collection", data={"action": "toggle"}).status_code == 422
    assert not archive_path.exists()
