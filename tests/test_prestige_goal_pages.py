import pytest

from app.prestige_goals import read_prestige_goals, save_prestige_goal
from app.trophy_history import read_brawler_history, save_trophy_points

PLAYER = "#2ABC123"
OTHER_PLAYER = "#OTHER"
COLT = 16000001
SHELLY = 16000000
SPIKE = 16000005


def test_goal_lifecycle_from_brawler_detail_keeps_trophy_history(client_factory, archive_path, profile):
    profile["brawlers"].append({"id": COLT, "name": "COLT", "trophies": 760, "prestigeLevel": 1})
    client, requests = client_factory()
    home = client.get("/local/tableau-de-bord")
    assert '<a href="/local/objectifs">Mes objectifs</a>' in home.text
    before = read_brawler_history(archive_path, PLAYER, COLT, days=None)
    assert len(before.points) == 1

    detail = client.get(f"/local/brawlers/{COLT}")
    assert detail.status_code == 200
    assert "Suivre un objectif" in detail.text
    assert 'name="target_prestige" min="2" step="1" required value="2"' in detail.text
    assert 'method="post" action="/local/objectifs/16000001"' in detail.text
    assert client.get(f"/local/objectifs/{COLT}").status_code == 405

    for _ in range(2):
        created = client.post(f"/local/objectifs/{COLT}", data={"target_prestige": "2"}, follow_redirects=False)
        assert created.status_code == 303
        assert created.headers["location"] == "/local/objectifs"
    original, = read_prestige_goals(archive_path, PLAYER)
    goals = client.get("/local/objectifs")
    assert 'href="/local/brawlers/16000001#objectif-prestige">Colt</a>' in goals.text
    assert "<dt>Prestige actuel</dt><dd>1</dd>" in goals.text
    assert "<dt>Prestige cible</dt><dd>2</dd>" in goals.text

    edited = client.post(f"/local/objectifs/{COLT}", data={"target_prestige": "4"})
    assert edited.status_code == 200
    assert "<dt>Prestige cible</dt><dd>4</dd>" in edited.text
    updated, = read_prestige_goals(archive_path, PLAYER)
    assert updated.created_at == original.created_at
    assert "Modifier la cible" in client.get(f"/local/brawlers/{COLT}").text

    removed = client.post(f"/local/objectifs/{COLT}", data={"action": "remove"})
    assert "Aucun objectif de prestige" in removed.text
    assert read_prestige_goals(archive_path, PLAYER) == []
    assert read_brawler_history(archive_path, PLAYER, COLT, days=None) == before
    assert len(requests) == 2


def test_reached_goal_and_detail_are_available_after_restart_without_any_api_request(
    client_factory, profile, monkeypatch
):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    created = client.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "2"})
    assert "Atteint" not in created.text

    profile["brawlers"][0].update(prestigeLevel=2, trophies=12)
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    assert len(requests) == 4
    assert ">Atteint</span>" in client.get("/local/objectifs").text

    # Un autre collecteur repart avec la même base et aucun profil en mémoire.
    monkeypatch.delenv("BRAWL_API_TOKEN")
    restarted, restart_requests = client_factory()
    archived = restarted.get("/local/objectifs")
    assert "<dt>Prestige actuel</dt><dd>2</dd>" in archived.text
    assert "<dt>Prestige cible</dt><dd>2</dd>" in archived.text
    assert ">Atteint</span>" in archived.text

    detail = restarted.get(f"/local/brawlers/{SHELLY}")
    assert detail.status_code == 200
    assert "<h1><span>Shelly</span></h1>" in detail.text
    assert "Retirer l’objectif" in detail.text
    assert 'name="target_prestige" min="3" step="1" required value="3"' in detail.text
    assert ">Atteint</span>" in detail.text

    changed = restarted.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "3"})
    assert "<dt>Prestige cible</dt><dd>3</dd>" in changed.text
    assert "Atteint" not in changed.text
    assert restart_requests == []


def test_unknown_prestige_can_follow_a_positive_target_without_inventing_a_value(client_factory, archive_path, profile):
    profile["brawlers"][1].pop("trophies")
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    detail = client.get(f"/local/brawlers/{SPIKE}")

    assert "Prestige actuel inconnu" in detail.text
    assert 'name="target_prestige" min="1" step="1" required>' in detail.text
    created = client.post(f"/local/objectifs/{SPIKE}", data={"target_prestige": "1"})
    assert "<dt>Prestige actuel</dt><dd><span class=\"muted\">Inconnu</span></dd>" in created.text
    assert "<dt>Prestige cible</dt><dd>1</dd>" in created.text
    assert ">Atteint</span>" not in created.text
    assert read_prestige_goals(archive_path, PLAYER)[0].brawler_name == "SPIKE"
    assert len(requests) == 2


def test_reached_goal_keeps_its_status_after_a_lower_reading(client_factory, profile, monkeypatch):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200
    assert client.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "2"}).status_code == 200

    shelly = profile["brawlers"][0]
    shelly["prestigeLevel"] = 2
    trophies = shelly.pop("trophies")
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200

    shelly.update(prestigeLevel=1, trophies=trophies)
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    assert len(requests) == 6

    monkeypatch.delenv("BRAWL_API_TOKEN")
    restarted, restart_requests = client_factory()
    goals = restarted.get("/local/objectifs")
    assert "<dt>Prestige actuel</dt><dd>1</dd>" in goals.text
    assert ">Atteint</span>" in goals.text
    assert ">Atteint</span>" in restarted.get(f"/local/brawlers/{SHELLY}").text
    modified = restarted.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "3"})
    assert "<dt>Prestige cible</dt><dd>3</dd>" in modified.text
    assert ">Atteint</span>" not in modified.text
    assert restart_requests == []


@pytest.mark.parametrize("target", ["0", "1", "2.5", "2e1", str(2**63), ""])
def test_post_rejects_an_invalid_or_too_low_target(client_factory, archive_path, target):
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    response = client.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": target})
    assert response.status_code == 422
    expected = "Choisis le prestige 2" if target == "1" else "entier positif"
    assert expected in response.text
    assert read_prestige_goals(archive_path, PLAYER) == []
    assert len(requests) == 2


def test_goal_actions_use_the_configured_tag_and_reject_cross_site_posts(client_factory, archive_path, monkeypatch):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 2)
    save_prestige_goal(archive_path, OTHER_PLAYER, SHELLY, "SHELLY", 5)
    client, requests = client_factory()
    monkeypatch.setenv("BRAWL_PLAYER_TAG", OTHER_PLAYER)

    assert "<dt>Prestige cible</dt><dd>5</dd>" in client.get("/local/objectifs").text
    blocked = client.post(
        f"/local/objectifs/{SHELLY}", data={"action": "remove"}, headers={"Origin": "https://example.invalid"},
    )
    assert blocked.status_code == 403
    assert len(read_prestige_goals(archive_path, OTHER_PLAYER)) == 1

    removed = client.post(f"/local/objectifs/{SHELLY}", data={"action": "remove", "player_tag": PLAYER})
    assert "Aucun objectif de prestige" in removed.text
    assert read_prestige_goals(archive_path, OTHER_PLAYER) == []
    assert read_prestige_goals(archive_path, PLAYER)[0].target_prestige == 2
    assert requests == []


def test_existing_goal_shows_the_same_progress_after_restart_and_target_edit(
    client_factory, archive_path, profile, monkeypatch
):
    # La cible et le relevé existent avant que le serveur ne charge la page.
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 1)
    profile["brawlers"][0].update(prestigeLevel=0, trophies=840)
    save_trophy_points(archive_path, PLAYER, profile)
    before = archive_path.read_bytes()
    monkeypatch.delenv("BRAWL_API_TOKEN")
    client, requests = client_factory()
    pages = ("/local/objectifs", f"/local/brawlers/{SHELLY}")

    for path in pages:
        response = client.get(path)
        assert response.status_code == 200
        assert "<strong>84 %</strong> · 160 trophées restants" in response.text
        assert '<progress max="100" value="84" aria-label="Progression vers le prestige 1 de Shelly"' in response.text
    assert archive_path.read_bytes() == before

    edited = client.post(f"/local/objectifs/{SHELLY}", data={"target_prestige": "3"}, follow_redirects=False)
    assert edited.status_code == 303
    for path in pages:
        response = client.get(path)
        assert "<strong>28 %</strong> · 2\u202f160 trophées restants" in response.text
        assert 'aria-label="Progression vers le prestige 3 de Shelly"' in response.text
    assert requests == []


def test_threshold_and_confirmed_prestige_have_distinct_status_on_both_pages(client_factory, archive_path, profile):
    client, requests = client_factory()
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 1)
    shelly = profile["brawlers"][0]
    shelly.update(prestigeLevel=0, trophies=1000)
    assert client.get("/local/tableau-de-bord").status_code == 200
    pages = ("/local/objectifs", f"/local/brawlers/{SHELLY}")

    for path in pages:
        pending = client.get(path)
        assert "Seuil atteint · prestige à confirmer" in pending.text
        assert ">Atteint</span>" not in pending.text

    # Le prestige peut être confirmé sans trophées, puis disparaître du profil.
    shelly["prestigeLevel"] = 1
    shelly.pop("trophies")
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    shelly.pop("prestigeLevel")
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    assert len(requests) == 6

    for path in pages:
        reached = client.get(path)
        assert ">Atteint</span>" in reached.text
        assert "<strong>100 %</strong> · 0 trophée restant" in reached.text
        assert "Seuil atteint · prestige à confirmer" not in reached.text
    assert len(requests) == 6


def test_progress_does_not_apply_an_old_prestige_to_a_new_trophy_count(
    client_factory, archive_path, profile, monkeypatch
):
    save_prestige_goal(archive_path, PLAYER, SHELLY, "SHELLY", 3)
    client, requests = client_factory()
    assert client.get("/local/tableau-de-bord").status_code == 200

    shelly = profile["brawlers"][0]
    shelly.pop("prestigeLevel")
    shelly["trophies"] = 12
    assert client.get("/local/tableau-de-bord?refresh=1").status_code == 200
    pages = ("/local/objectifs", f"/local/brawlers/{SHELLY}")

    for path in pages:
        response = client.get(path)
        assert "Progression indisponible" in response.text
        assert "<progress " not in response.text
    assert len(requests) == 4

    monkeypatch.delenv("BRAWL_API_TOKEN")
    restarted, restart_requests = client_factory()
    for path in pages:
        assert "Progression indisponible" in restarted.get(path).text
    assert restart_requests == []
