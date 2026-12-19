import re
from datetime import datetime, timedelta, timezone
from html import unescape
from urllib.parse import parse_qs, urlsplit

import pytest

from app.battle_archive import save_battles
from app.battle_participants import player_teammates
from app.ranked_stats import RankedFilters, RankedTotals, read_ranked_report

PLAYER = "#2ABC123"
MAYA = {"tag": "#TEAM1", "name": "Maya"}
OTHER_MAYA = {"tag": "#TEAM2", "name": "Maya"}
COLT = {"id": 16000001, "name": "COLT"}
SPIKE = {"id": 16000005, "name": "SPIKE"}


def _entry(date, result, *, allies=(), opponents=(), pick=COLT, mode="brawlBall",
           map_name="Backyard Bowl", kind="soloRanked"):
    player = {"tag": " 2abc123 ", "name": "Joueur suivi", "brawler": pick}
    rival = {"tag": "#RIVAL", "name": "Rival", "brawler": COLT}
    return {
        "battleTime": date.isoformat(),
        "event": {"mode": mode, "map": map_name},
        "battle": {
            "type": kind, "result": result,
            "teams": [[rival, *opponents], [*allies, player]],
        },
    }


@pytest.fixture
def shared_entries(archive_path):
    now = datetime.now(timezone.utc)
    wins_and_loss = [
        _entry(now - timedelta(minutes=1), "victory", allies=[MAYA, {"tag": " team1 ", "name": "Doublon"}]),
        _entry(now - timedelta(minutes=2), "victory", allies=[{"tag": " #team1 ", "name": "Ancien pseudo"}]),
        _entry(now - timedelta(minutes=3), "defeat", allies=[MAYA], kind="teamRanked"),
    ]
    rival = _entry(now, "victory", allies=[OTHER_MAYA], opponents=[MAYA])
    save_battles(archive_path, PLAYER, [rival, *wins_and_loss])
    return wins_and_loss, rival


def test_counts_allies_by_tag_and_keeps_two_identical_names_separate(archive_path, shared_entries):
    wins_and_loss, rival = shared_entries
    report = read_ranked_report(archive_path, PLAYER, RankedFilters())
    maya, other_maya = report.teammates
    assert (maya.tag, maya.name, maya.totals) == ("#TEAM1", "Maya", RankedTotals(2, 1, 0, 0))
    assert maya.totals.total == 3 and maya.totals.winrate == pytest.approx(100 * 2 / 3)
    assert (other_maya.tag, other_maya.name, other_maya.totals) == ("#TEAM2", "Maya", RankedTotals(1, 0, 0, 0))

    together = read_ranked_report(archive_path, PLAYER, RankedFilters(teammate=" team1 "))
    assert together.selected_teammate == "#TEAM1" and together.selected_teammate_name == "Maya"
    assert together.recent == wins_and_loss and together.totals == maya.totals
    assert together.teammates == [maya]
    assert together.teammate_options == report.teammate_options
    other = read_ranked_report(archive_path, PLAYER, RankedFilters(teammate="#TEAM2"))
    assert other.recent == [rival]


def test_teammate_stats_apply_all_four_filters_and_keep_draws_and_unknown_results(archive_path):
    now = datetime.now(timezone.utc)
    draw = _entry(now - timedelta(days=7), "draw", allies=[MAYA])
    unknown = _entry(now, None, allies=[{"tag": "#TEAM1"}])
    save_battles(archive_path, PLAYER, [
        draw, unknown,
        _entry(now - timedelta(days=7, seconds=1), "victory", allies=[MAYA]),
        _entry(now - timedelta(minutes=1), "victory", allies=[MAYA], pick=SPIKE),
        _entry(now - timedelta(minutes=2), "victory", allies=[MAYA], mode="heist"),
        _entry(now - timedelta(minutes=3), "victory", allies=[MAYA], map_name="Autre carte"),
        _entry(now - timedelta(minutes=4), "victory", allies=[MAYA], kind="ranked"),
    ])
    save_battles(archive_path, "#OTHER", [_entry(now, "defeat", allies=[MAYA])])

    filters = RankedFilters(period="7", brawler=str(COLT["id"]), mode="brawlBall", map_name="Backyard Bowl")
    report = read_ranked_report(archive_path, PLAYER, filters, now=now)
    row, = report.teammates
    assert row.name == "Maya" and row.totals == RankedTotals(0, 0, 1, 1)
    assert row.totals.total == 2 and row.totals.winrate is None
    assert report.recent == [unknown, draw]


@pytest.mark.parametrize("teams", [None, [[MAYA]], [[{"tag": PLAYER}, MAYA], [{"tag": PLAYER}, OTHER_MAYA]]])
def test_teammate_extraction_requires_an_identifiable_team(teams):
    battle = {"teams": teams, "players": [{"tag": PLAYER}, MAYA], "starPlayer": OTHER_MAYA}
    assert player_teammates(battle, PLAYER) == {}


def test_teammate_options_preserve_filters_and_open_only_the_selected_tags_entries(client_factory, shared_entries):
    wins_and_loss, rival = shared_entries
    client, requests = client_factory()
    filters = {
        "period": "7", "brawler": str(COLT["id"]), "mode": "brawlBall",
        "map": "Backyard Bowl", "comparison_sort": "winrate",
    }
    response = client.get("/local/ranked", params=filters)
    assert response.status_code == 200 and "Mes coéquipiers" in response.text
    assert 'id="ranked-teammates-title" data-sortable' not in response.text
    for tag in ("#TEAM1", "#TEAM2"):
        assert f'<option value="{tag}">Maya · {tag}</option>' in response.text
    selected = client.get("/local/ranked", params=filters | {"teammate": "#TEAM1"})
    assert selected.status_code == 200 and '<option value="#TEAM1" selected>' in selected.text
    assert selected.text.count('class="battle-row"') == 3
    assert selected.text.count('class="result result-victory"') == 2
    assert selected.text.count('class="result result-defeat"') == 1
    assert selected.context["report"].recent == wins_and_loss
    assert client.get("/local/ranked", params=filters | {"teammate": "#TEAM2"}).context["report"].recent == [rival]
    sort = re.search(r'<a href="([^"]+)"[^>]*>Entrées décisives</a>', selected.text)
    assert sort and parse_qs(urlsplit(unescape(sort[1])).query)["teammate"] == ["#TEAM1"]

    clear = re.search(r'href="([^"]+)">Retirer le filtre coéquipier</a>', selected.text)
    assert clear
    clear_url = unescape(clear[1])
    assert parse_qs(urlsplit(clear_url).query) == {key: [value] for key, value in filters.items()}
    assert client.get(clear_url).text.count('class="battle-row"') == 4
    assert requests == []


def test_old_shared_entries_count_and_can_be_reached_on_the_next_page(client_factory, archive_path):
    now = datetime.now(timezone.utc)
    opposing = [_entry(now - timedelta(minutes=i), "defeat", opponents=[MAYA]) for i in range(22)]
    shared = [_entry(now - timedelta(hours=1, minutes=i), "victory", allies=[MAYA]) for i in range(22)]
    save_battles(archive_path, PLAYER, opposing + shared)
    client, requests = client_factory()

    overall = client.get("/local/ranked")
    assert overall.context["report"].recent == opposing[:20]
    assert "<strong>100 % · 22/22</strong>" in overall.text
    first = client.get("/local/ranked", params={"teammate": "#TEAM1"})
    assert first.context["report"].recent == shared[:20]
    assert "Page 1 sur 2" in first.text
    link = re.search(r'href="([^"]+)">Suivante</a>', first.text)
    assert link
    second = client.get(unescape(link[1]))
    assert second.context["report"].recent == shared[20:]
    assert "<dt>Entrées classées</dt><dd>22</dd>" in second.text
    assert "Page 2 sur 2" in second.text and "Précédente" in second.text
    assert second.text.count('class="battle-row"') == 2
    assert requests == []


@pytest.mark.parametrize("games", [4, 5, 6])
def test_teammate_profile_threshold_in_filtered_window(client_factory, archive_path, games):
    now = datetime.now(timezone.utc)
    entries = [_entry(now - timedelta(minutes=i), "victory", allies=[MAYA]) for i in range(games)]
    entries.append(_entry(now - timedelta(days=8), "victory", allies=[MAYA]))
    save_battles(archive_path, PLAYER, entries)
    client, calls = client_factory()
    page = client.get("/local/ranked?period=7")
    table = page.text.split('id="coequipiers"')[1].split("</section>")[0]
    assert ('href="/joueurs/TEAM1"' in table) == (games >= 5)
    assert ("Maya" in table) == (games >= 5)
    assert "teammate=" not in table and 'value="#TEAM1"' in page.text
    filtered = client.get("/local/ranked?period=7&teammate=%23team1")
    assert filtered.context["report"].totals.total == games
    assert client.get("/local/ranked").context["report"].totals.total == games + 1
    assert not calls
