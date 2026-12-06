"""Bilan local par carte et comparaison des brawlers joués à trophées."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.battle_archive import read_trophy_battles
from app.battle_stats import BattleResults, battle_outcome, brawler_choices, brawler_key, brawler_picks, selected_brawler_key
from app.battle_time import parse_battle_time
from app.battle_types import SHOWDOWN_FORMATS, trophy_battle_mode
from app.brawler_catalog import brawler_name_key
from app.config import normalize_tag
from app.presentation import as_dict, integer_or_none, present_mode, text_or
from app.showdown_placements import ShowdownPlacements, showdown_rank, summarize_showdown_placements

TROPHY_MAP_PERIODS = {"7": ("7 jours", 7), "30": ("30 jours", 30), "all": ("Tout le suivi", None)}
SURVIVOR_FORMATS = {"": "Tous", "solo": "Solo", "duo": "Duo", "trio": "Trio"}
MODE_LABELS = {"showdown": "Survivant", "airHockey": "Hockey Brawl"}


@dataclass(frozen=True)
class TrophyMapFilters:
    period: str = "all"
    mode: str = ""
    brawler: str = ""
    showdown_format: str = ""
    map_name: str = ""


@dataclass(frozen=True)
class _MapBattle:
    name: str
    map_id: int | None
    mode: str
    showdown_format: str
    date: datetime | None
    change: int | None
    outcome: str
    picks: list[tuple[str, str]]
    rank: int | None


@dataclass
class TrophyMapTotals:
    entries: int = 0
    known_changes: int = 0
    _change_sum: int = 0
    _outcomes: Counter[str] = field(default_factory=Counter)

    @property
    def net_trophies(self) -> int | None:
        return self._change_sum if self.known_changes else None

    @property
    def results(self) -> BattleResults:
        return BattleResults.from_counts(self._outcomes)

    def add(self, battle: _MapBattle, *, attribute_trophies: bool = True) -> None:
        self.entries += 1
        if battle.mode != "showdown":
            self._outcomes[battle.outcome] += 1
        if attribute_trophies and battle.change is not None:
            self.known_changes += 1
            self._change_sum += battle.change


@dataclass(frozen=True)
class TrophyMapRow:
    name: str
    totals: TrophyMapTotals


@dataclass(frozen=True)
class TrophyBrawlerRow:
    key: str
    name: str
    totals: TrophyMapTotals


@dataclass(frozen=True)
class TrophyMapReport:
    archive_has_trophy_maps: bool
    maps: list[TrophyMapRow]
    modes: dict[str, str]
    brawlers: dict[str, str]
    selected_brawler: str
    selected_map: str
    selected_map_ids: tuple[int, ...]
    comparison: list[TrophyBrawlerRow]
    comparison_has_duels: bool
    showdown_placements: list[ShowdownPlacements]
    showdown_unknown_format: int


def _map_battles(path: Path, player_tag: str) -> list[_MapBattle]:
    entries = []
    for item in read_trophy_battles(path, player_tag):
        battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
        name = text_or(event.get("map"), "")
        if not name:
            continue
        mode = trophy_battle_mode(battle, event)
        showdown_format = SHOWDOWN_FORMATS.get(mode, "")
        entries.append(_MapBattle(
            name,
            integer_or_none(event.get("id")),
            "showdown" if showdown_format else mode,
            showdown_format,
            parse_battle_time(item.get("battleTime")),
            integer_or_none(battle.get("trophyChange")),
            battle_outcome(battle),
            brawler_picks(battle, player_tag),
            showdown_rank(battle, showdown_format),
        ))
    return entries


def _sorted_options(options: dict[str, str]) -> dict[str, str]:
    return dict(sorted(options.items(), key=lambda item: (brawler_name_key(item[1]), item[0])))


def read_trophy_map_report(
    path: Path, player_tag: str, filters: TrophyMapFilters, *, now: datetime | None = None
) -> TrophyMapReport:
    """Applique les filtres à toutes les entrées, depuis la même lecture locale."""
    player_tag = normalize_tag(player_tag)
    entries = _map_battles(path, player_tag)
    brawlers, aliases = brawler_choices(entry.picks for entry in entries)
    selected_brawler = selected_brawler_key(filters.brawler, brawlers, aliases)
    modes = {entry.mode: MODE_LABELS.get(entry.mode) or present_mode(entry.mode) for entry in entries if entry.mode}
    map_names = {}
    for entry in entries:
        map_names.setdefault(entry.name.casefold(), entry.name)
    selected_map_key = filters.map_name.casefold()

    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    days = TROPHY_MAP_PERIODS.get(filters.period, TROPHY_MAP_PERIODS["all"])[1]
    cutoff = now_utc - timedelta(days=days) if days is not None else None
    by_map: dict[str, TrophyMapTotals] = defaultdict(TrophyMapTotals)
    by_brawler: dict[str, TrophyMapTotals] = defaultdict(TrophyMapTotals)
    showdown_ranks: dict[str, list[int | None]] = defaultdict(list)
    comparison_has_duels = False
    selected_map_ids: dict[int, None] = {}
    for entry in entries:
        if filters.mode and entry.mode != filters.mode:
            continue
        if filters.showdown_format and entry.showdown_format != filters.showdown_format:
            continue
        if cutoff is not None and (entry.date is None or not cutoff <= entry.date <= now_utc):
            continue

        map_key = entry.name.casefold()
        keys = {brawler_key(brawler_id, name, aliases) for brawler_id, name in entry.picks}
        if selected_map_key == map_key:
            # Un Duel compte pour chaque sélection côté volume et résultat. Son gain concerne le match.
            is_duel = entry.mode == "duels"
            comparison_has_duels |= is_duel
            for key in keys:
                by_brawler[key].add(entry, attribute_trophies=not is_duel and len(keys) == 1)
        if selected_brawler and selected_brawler not in keys:
            continue
        by_map[map_key].add(entry)
        if selected_map_key == map_key and entry.map_id is not None and entry.map_id > 0:
            selected_map_ids[entry.map_id] = None
        if entry.mode == "showdown" and (not selected_map_key or selected_map_key == map_key):
            showdown_ranks[entry.showdown_format].append(entry.rank)

    maps = [TrophyMapRow(map_names[key], totals) for key, totals in by_map.items()]
    comparison = [TrophyBrawlerRow(key, brawlers[key], totals) for key, totals in by_brawler.items()]
    return TrophyMapReport(
        archive_has_trophy_maps=bool(entries),
        maps=sorted(maps, key=lambda row: (-row.totals.entries, row.name.casefold())),
        modes=_sorted_options(modes),
        brawlers=_sorted_options(brawlers),
        selected_brawler=selected_brawler,
        selected_map=map_names.get(selected_map_key, filters.map_name),
        selected_map_ids=tuple(selected_map_ids),
        comparison=sorted(comparison, key=lambda row: (-row.totals.entries, brawler_name_key(row.name), row.key)),
        comparison_has_duels=comparison_has_duels,
        showdown_placements=summarize_showdown_placements(showdown_ranks),
        showdown_unknown_format=len(showdown_ranks.get("", ())),
    )
