import re
from html import unescape
from urllib.parse import parse_qs, urlsplit

from app import config, main
from app.skin_catalog import SKINS_PER_PAGE


def test_catalogue_and_its_links_are_available_without_env_or_database(client_factory, archive_path, monkeypatch):
    monkeypatch.delenv("BRAWL_PLAYER_TAG")
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    assert not config.ENV_FILE.exists() and not archive_path.exists()

    with client:
        home = client.get("/")
        collection = home.text.split('aria-labelledby="collection-title">', 1)[1].split("</section>", 1)[0]
        assert 'href="/skins">Catalogue des skins</a>' in collection

        page = client.get("/skins")
        assert page.status_code == 200 and "Catalogue des skins" in page.text
        assert page.text.count('class="skin-card"') == SKINS_PER_PAGE
        assert all(source.startswith("/") for source in re.findall(r' src="([^"]+)"', page.text))

        unavailable_profile = client.get("/brawlers/16000001")
        assert 'href="/skins?brawler=16000001">Voir les skins</a>' in unavailable_profile.text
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
    assert '<p class="skin-result-count">1 résultat</p>' in page.text
    assert "<h2>COLT LE ROCKEUR</h2>" in page.text
    assert 'src="/skins/illustration/29000002.webp"' in page.text
    assert 'src="/static/brawler-portraits/16000001.webp"' in page.text
    assert requests == []


def test_unknown_rarity_and_no_results_are_visible(client_factory):
    client, _ = client_factory()
    unknown = client.get("/skins", params={"q": "star", "brawler": "16000000", "rarity": "unknown"})
    assert "<h2>SHELLY STAR</h2>" in unknown.text
    assert '<option value="unknown" selected>Rareté inconnue</option>' in unknown.text
    assert "<p>Rareté inconnue</p>" in unknown.text

    no_result = client.get("/skins", params={"q": "introuvable999"})
    assert '<p class="skin-result-count">0 résultat</p>' in no_result.text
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
    assert "<h2>COLT LE ROCKEUR</h2>" in page.text and "<strong>Colt</strong>" in page.text
    assert "Illustration indisponible" in page.text and 'src="/skins/illustration/' not in page.text


def test_brawler_detail_presets_the_same_id_in_the_skin_catalogue(client_factory):
    client, requests = client_factory()
    assert client.get("/").status_code == 200
    detail = client.get("/brawlers/16000000")
    assert detail.status_code == 200
    link = re.search(r'href="([^"]+)">Voir les skins</a>', detail.text)
    assert link and link[1] == "/skins?brawler=16000000"
    catalogue = client.get(link[1])
    assert '<option value="16000000" selected>Shelly</option>' in catalogue.text
    assert len(requests) == 2  # La collecte de l’accueil fournit le profil et le journal.
