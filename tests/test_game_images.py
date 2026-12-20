from app.game_images import rank_info
from app.collection import CollectionResult


def test_rank_translations():
    assert rank_info("MASTERS III") == rank_info("Rang 21")
    assert rank_info("Rang 22")[0] == "Pro"
    assert rank_info("Gold 2")[0] == "Or II"
    assert rank_info("Diamond I")[1].endswith("/Diamond.png")
    assert rank_info("unknown") == ("unknown", "")


def test_cached_profile_changes(client_factory, profile):
    client, calls = client_factory()
    collector = client.app.state.collector
    profile["icon"] = {"id": 28000014}
    collector._latest[profile["tag"]] = CollectionResult(profile=profile, cached_at=float("inf"))
    url = "/joueurs/2ABC123"
    assert "Club indisponible" in client.get(url).text
    profile["club"] = {}
    assert "Sans club" in client.get(url).text
    for tag in ("ABC", "DEF"):
        profile["club"] = dict(tag="#"+tag, name="Orage", badgeId=8000000)
        page = client.get(url)
        assert f'href="/clubs/{tag}"' in page.text and "/8000000.png" in page.text
        assert "/28000014.png" in page.text
    assert "/28000014.png" in client.get(url+"/ranked").text
    assert not calls
