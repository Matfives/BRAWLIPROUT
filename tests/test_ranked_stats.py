from datetime import datetime, timedelta, timezone

import pytest

from app.battle_archive import save_battles
from app.ranked_stats import RankedFilters, RankedTotals, read_ranked_report

NOW = datetime(2026, 12, 5, 12, tzinfo=timezone.utc)
PLAYER = "#2ABC123"
COLT = {"id": 16000001, "name": "COLT"}
SHELLY = {"id": 16000000, "name": "SHELLY"}
SPIKE = {"id": 16000005, "name": "SPIKE"}
NITA = {"id": 16000008, "name": "NITA"}


def _entry(
    date, result, *, brawler=None, mode="brawlBall", map_name="Backyard Bowl", battle_type="soloRanked",
):
    item = {
        "event": {"mode": mode, "map": map_name},
        "battle": {
            "type": battle_type,
            "teams": [
                [{"tag": "#OTHER", "brawler": COLT}],
                [{"tag": " 2abc123 ", "brawler": brawler if brawler is not None else COLT}],
            ],
        },
    }
    if date is not None:
        item["battleTime"] = date.isoformat()
    if result is not None:
        item["battle"]["result"] = result
    return item


def test_complete_ranked_journal_with_filters(archive_path):
    items = [_entry(NOW - timedelta(minutes=i), "victory" if i % 2 else "defeat",
                    mode="heist" if i % 3 else "brawlBall") for i in range(251)]
    save_battles(archive_path, PLAYER, items[::-1])
    for mode in ("", "heist"):
        expected = [item for i, item in enumerate(items) if not mode or i % 3]
        pages = (len(expected) + 19) // 20
        seen = []
        for n in range(1, pages + 1):
            report = read_ranked_report(archive_path, PLAYER, RankedFilters(mode=mode),
                                        page=n, comparison_sort="wins", now=NOW)
            assert report.page_count == pages and report.totals.total == len(expected)
            seen.extend(report.recent)
        assert seen == expected


def test_totals_and_filter_choices_include_entries_beyond_the_twenty_visible_rows(archive_path):
    results = ["defeat"] * 20 + ["victory"] * 6 + ["draw"] * 2 + [None, "inconnu"]
    items = [_entry(NOW - timedelta(minutes=i), result) for i, result in enumerate(results)]
    items[-1] = _entry(
        NOW - timedelta(days=65), "inconnu", brawler=SHELLY, mode="heist", map_name="Safe Zone",
    )
    save_battles(archive_path, PLAYER, items[::-1])
    save_battles(archive_path, "#OTHER", [_entry(NOW, "victory", map_name="Autre joueur")])

    report = read_ranked_report(archive_path, "2abc123", RankedFilters(), now=NOW)

    assert report.archive_has_ranked
    assert report.totals == RankedTotals(victories=6, defeats=20, draws=2, unknown=2)
    assert report.totals.total == 30
    assert report.totals.decisive == 26
    assert report.totals.winrate == pytest.approx(100 * 6 / 26)
    assert report.recent == items[:20]
    assert report.brawlers == {"16000001": "Colt", "16000000": "Shelly"}
    assert report.modes == {"heist": "Braquage", "brawlBall": "Brawl Ball"}
    assert report.maps == ["Backyard Bowl", "Safe Zone"]


def test_combines_all_four_filters_using_the_players_own_brawler(archive_path):
    win = _entry(NOW - timedelta(days=2), "victory", brawler={"id": COLT["id"], "name": "Colt"}, battle_type="teamRanked")
    draw = _entry(NOW - timedelta(days=3), "draw", brawler={"name": "colt"})
    items = [
        _entry(NOW - timedelta(minutes=5), "defeat", brawler=SHELLY),
        win,
        draw,
        _entry(NOW - timedelta(days=4), "defeat", map_name="Autre carte"),
        _entry(NOW - timedelta(days=5), "defeat", mode="heist"),
        _entry(NOW - timedelta(days=6), "defeat", battle_type="ranked"),
        _entry(NOW - timedelta(days=8), "defeat"),
    ]
    save_battles(archive_path, PLAYER, items)

    report = read_ranked_report(
        archive_path, PLAYER, RankedFilters(period="7", brawler="16000001", mode="brawlBall", map_name="Backyard Bowl"), now=NOW
    )

    assert report.recent == [win, draw]
    assert report.totals == RankedTotals(victories=1, defeats=0, draws=1, unknown=0)
    assert report.totals.winrate == 100
    assert report.brawlers == {"16000001": "Colt", "16000000": "Shelly"}
    assert report.modes == {"heist": "Braquage", "brawlBall": "Brawl Ball"}
    assert report.maps == ["Autre carte", "Backyard Bowl"]


@pytest.mark.parametrize(("period", "days"), [("7", 7), ("30", 30)])
def test_period_includes_its_exact_boundary_and_excludes_older_or_undated_entries(archive_path, period, days):
    recent = _entry(NOW, "victory")
    on_boundary = _entry(NOW - timedelta(days=days), "defeat")
    before_boundary = _entry(NOW - timedelta(days=days, microseconds=1), "defeat", map_name="Carte ancienne")
    undated = _entry(None, "draw", map_name="Carte sans date")
    future = _entry(NOW + timedelta(seconds=1), "victory")
    save_battles(archive_path, PLAYER, [before_boundary, recent, undated, future, on_boundary])

    report = read_ranked_report(archive_path, PLAYER, RankedFilters(period=period), now=NOW)
    assert report.recent == [recent, on_boundary]
    assert report.totals == RankedTotals(victories=1, defeats=1, draws=0, unknown=0)
    assert report.maps == ["Backyard Bowl", "Carte ancienne", "Carte sans date"]

    all_time = read_ranked_report(archive_path, PLAYER, RankedFilters(), now=NOW)
    assert all_time.totals.total == 5
    assert all_time.recent[-1] == undated


def test_winrate_counts_only_victories_and_defeats(archive_path):
    results = ["victory"] * 6 + ["defeat"] * 4 + ["draw"] * 2
    save_battles(archive_path, PLAYER, [_entry(NOW - timedelta(minutes=i), result) for i, result in enumerate(results)])

    totals = read_ranked_report(archive_path, PLAYER, RankedFilters(), now=NOW).totals
    assert totals.total == 12
    assert totals.decisive == 10
    assert totals.winrate == 60


def test_winrate_is_unknown_if_every_result_is_drawn_or_unknown(archive_path):
    save_battles(archive_path, PLAYER, [
        _entry(NOW, "draw"),
        _entry(NOW - timedelta(minutes=1), None),
        _entry(NOW - timedelta(minutes=2), "inconnu"),
    ])

    totals = read_ranked_report(archive_path, PLAYER, RankedFilters(), now=NOW).totals
    assert totals == RankedTotals(victories=0, defeats=0, draws=1, unknown=2)
    assert totals.decisive == 0
    assert totals.winrate is None


def test_zero_wins_in_a_decisive_entry_give_a_known_zero_percent(archive_path):
    save_battles(archive_path, PLAYER, [_entry(NOW, "defeat")])

    totals = read_ranked_report(archive_path, PLAYER, RankedFilters(), now=NOW).totals
    assert totals.decisive == 1
    assert totals.winrate == 0


def test_comparison_combines_map_mode_and_period_but_keeps_all_the_players_brawlers(archive_path):
    results = ["victory"] * 6 + ["defeat"] * 4 + ["draw"] * 2
    colt = [_entry(NOW - timedelta(hours=i + 1), result) for i, result in enumerate(results)]
    colt[-1]["battle"]["teams"][1][0]["brawler"] = {"name": "colt"}
    spike = _entry(NOW, "victory", brawler=SPIKE)
    spike["battle"]["starPlayer"] = {"tag": PLAYER, "brawler": SPIKE}
    save_battles(archive_path, PLAYER, [
        *colt,
        spike,
        _entry(NOW - timedelta(days=1), "defeat", map_name="Safe Zone"),
        _entry(NOW - timedelta(days=2), "defeat", mode="heist"),
        _entry(NOW - timedelta(days=8), "defeat", brawler=SHELLY),
        _entry(NOW - timedelta(days=3), "defeat", battle_type="ranked"),
        _entry(NOW - timedelta(days=4), "defeat", brawler={}),
    ])
    save_battles(archive_path, "#OTHER", [_entry(NOW, "defeat")])
    scope = {"period": "7", "mode": "brawlBall", "map_name": "Backyard Bowl"}

    volume = read_ranked_report(archive_path, PLAYER, RankedFilters(**scope), now=NOW)
    assert [row.name for row in volume.comparison] == ["Colt", "Spike"]
    colt_row, spike_row = volume.comparison
    assert colt_row.key == "16000001"
    assert colt_row.totals == RankedTotals(victories=6, defeats=4, draws=2, unknown=0)
    assert (colt_row.totals.winrate, colt_row.totals.decisive) == (60, 10)
    assert spike_row.totals == RankedTotals(victories=1, defeats=0, draws=0, unknown=0)
    assert (spike_row.totals.winrate, spike_row.totals.decisive) == (100, 1)

    selected = read_ranked_report(
        archive_path, PLAYER, RankedFilters(brawler="colt", **scope), comparison_sort="winrate", now=NOW,
    )
    assert selected.selected_brawler == colt_row.key
    assert selected.comparison == [spike_row, colt_row]
    assert selected.totals == colt_row.totals
    assert selected.recent == colt
    assert volume.totals.total == 14  # L'entrée sans sélection identifiable reste dans le bilan général.
    assert read_ranked_report(archive_path, PLAYER, RankedFilters(), now=NOW).comparison


def test_comparison_uses_older_rows_and_breaks_equal_winrates_by_decisive_volume(archive_path):
    sequence = (
        [(SPIKE, "victory"), (SPIKE, "defeat"), (SHELLY, "defeat"), (NITA, "draw"), (NITA, None)]
        + [(COLT, "defeat")] * 12
        + [(COLT, "victory")] * 12
    )
    save_battles(archive_path, PLAYER, [
        _entry(NOW - timedelta(minutes=i), result, brawler=brawler)
        for i, (brawler, result) in enumerate(sequence)
    ])

    report = read_ranked_report(
        archive_path, PLAYER, RankedFilters(map_name="Backyard Bowl"), comparison_sort="winrate", now=NOW,
    )

    assert len(report.recent) == 20
    assert report.totals.total == 29
    assert [row.name for row in report.comparison] == ["Colt", "Spike", "Shelly", "Nita"]
    assert [row.totals.winrate for row in report.comparison] == [50, 50, 0, None]
    assert [row.totals.decisive for row in report.comparison] == [24, 2, 1, 0]
    assert report.comparison[-1].totals == RankedTotals(victories=0, defeats=0, draws=1, unknown=1)
