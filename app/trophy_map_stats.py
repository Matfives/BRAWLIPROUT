"""Bilans locaux par mode et par carte des parties à trophées."""

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.daily import DAILY, calendar_day
from app.battle_archive import iter_trophy_battles
from app.battle_stats import BattleResults, battle_outcome, brawler_choices, brawler_key, brawler_picks, selected_brawler_key
from app.battle_time import parse_battle_time
from app.battle_types import SHOWDOWN_FORMATS, trophy_battle_mode
from app.brawler_catalog import brawler_name_key
from app.config import normalize_tag
from app.presentation import as_dict, integer_or_none, present_mode, text_or
from app.showdown_placements import ShowdownPlacements, showdown_rank, summarize_showdown_placements

TROPHY_MAP_PERIODS = {**DAILY, "7": ("7 jours", 7), "30": ("30 jours", 30), "all": ("Tout le suivi", None)}
SURVIVOR_FORMATS = {"": "Tous", "solo": "Solo", "duo": "Duo", "trio": "Trio"}
MODE_ICONS = {path.stem for path in (Path(__file__).parent / "static" / "mode-icons").glob("*.webp")}
MODE_LABELS = {
    "showdown": "Survivant",
    "airHockey": "Hockey Brawl",
    "brawlArena": "Brawl Arena",
    "brawlBall5V5": "Brawl Ball 5c5",
    "gemGrab5V5": "Razzia de gemmes 5c5",
    "knockout5V5": "Hors-jeu 5c5",
    "wipeout5V5": "Chasse ouverte 5c5",
}


@dataclass(frozen=True)
class TrophyMapFilters:
    period: str = "all"
    mode: str = ""
    brawler: str = ""
    showdown_format: str = ""
    map_name: str = ""


@dataclass(frozen=True, slots=True)
class _TrophyBattle:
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

    def add(self, battle: _TrophyBattle, *, attribute_trophies: bool = True) -> None:
        self.entries += 1
        self._outcomes[battle.outcome] += 1
        if attribute_trophies and battle.change is not None:
            self.known_changes += 1
            self._change_sum += battle.change


@dataclass(frozen=True)
class TrophyModeRow:
    key: str
    name: str
    entries: int
    map_count: int
    results: BattleResults
    first_places: int

    @property
    def has_icon(self) -> bool:
        return self.key in MODE_ICONS


@dataclass(frozen=True)
class TrophyMapRow:
    name: str
    totals: TrophyMapTotals
    map_ids: tuple[int, ...]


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
    mode_rows: list[TrophyModeRow]
    totals: TrophyMapTotals
    brawlers: dict[str, str]
    selected_brawler: str
    selected_map: str
    selected_map_exists: bool
    selected_map_ids: tuple[int, ...]
    comparison: list[TrophyBrawlerRow]
    comparison_has_duels: bool
    showdown_placements: list[ShowdownPlacements]
    showdown_unknown_format: int


@dataclass(frozen=True)
class TrophyModeIndex:
    mode_rows: list[TrophyModeRow]


def _trophy_battles(path: Path, player_tag: str, *, index_only=False, day=None) -> Iterator[_TrophyBattle]:
    for item in iter_trophy_battles(path, player_tag, window=day.window if day else None):
        battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
        name = text_or(event.get("map"), "")
        mode = trophy_battle_mode(battle, event) or "unknown"
        showdown_format = SHOWDOWN_FORMATS.get(mode, "")
        yield _TrophyBattle(
            name,
            integer_or_none(event.get("id")),
            "showdown" if showdown_format else mode,
            showdown_format,
            None if index_only else parse_battle_time(item.get("battleTime")),
            integer_or_none(battle.get("trophyChange")),
            battle_outcome(battle, event),
            [] if index_only else brawler_picks(battle, player_tag),
            showdown_rank(battle, showdown_format),
        )


def read_mode_index(path: Path, player_tag: str, filters: TrophyMapFilters = TrophyMapFilters(), *, day=None, now=None) -> TrophyModeIndex:
    """Conserve la lecture légère pour l’index sans filtre."""
    days = TROPHY_MAP_PERIODS[filters.period][1]
    day = day or calendar_day(filters.period, now=now)
    if not days and not day and not filters.brawler and not filters.showdown_format:
        return TrophyModeIndex(_mode_rows(_trophy_battles(path, player_tag, index_only=True)))
    entries = _trophy_battles(path, player_tag, day=day)
    now = now or datetime.now(timezone.utc)
    if filters.brawler:
        entries = list(entries)
        choices, aliases = brawler_choices(entry.picks for entry in entries)
        selected = selected_brawler_key(filters.brawler, choices, aliases)

    def matches(entry):
        if days and (not entry.date or not now - timedelta(days=days) <= entry.date <= now):
            return False
        if entry.mode == "showdown" and filters.showdown_format and filters.showdown_format != entry.showdown_format:
            return False
        return not filters.brawler or any(brawler_key(i, name, aliases) == selected for i, name in entry.picks)

    return TrophyModeIndex(_mode_rows(entry for entry in entries if matches(entry)))


def _mode_rows(entries: Iterable[_TrophyBattle]) -> list[TrophyModeRow]:
    outcomes: dict[str, Counter[str]] = defaultdict(Counter)
    first_places = Counter()
    map_names: dict[str, set[str]] = defaultdict(set)
    for entry in entries:
        outcomes[entry.mode][entry.outcome] += 1
        if entry.mode == "showdown" and entry.rank == 1:
            first_places[entry.mode] += 1
        if entry.name:
            map_names[entry.mode].add(entry.name.casefold())
    rows = [
        TrophyModeRow(
            mode, MODE_LABELS.get(mode) or present_mode(mode), counts.total(), len(map_names[mode]),
            BattleResults.from_counts(counts), first_places[mode],
        )
        for mode, counts in outcomes.items()
    ]
    return sorted(rows, key=lambda row: (-row.entries, brawler_name_key(row.name), row.key))


def _sorted_options(options: dict[str, str]) -> dict[str, str]:
    return dict(sorted(options.items(), key=lambda item: (brawler_name_key(item[1]), item[0])))


def read_trophy_map_report(
    path: Path, player_tag: str, filters: TrophyMapFilters, *, day=None, now: datetime | None = None
) -> TrophyMapReport:
    """Applique les filtres à toutes les entrées, depuis la même lecture locale."""
    player_tag = normalize_tag(player_tag)
    day = day or calendar_day(filters.period, now=now)
    entries = list(_trophy_battles(path, player_tag, day=day))
    mode_rows = _mode_rows(entries)
    brawlers, aliases = brawler_choices(entry.picks for entry in entries)
    selected_brawler = selected_brawler_key(filters.brawler, brawlers, aliases)
    map_names = {}
    selected_map_key = filters.map_name.casefold()

    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    days = TROPHY_MAP_PERIODS.get(filters.period, TROPHY_MAP_PERIODS["all"])[1]
    cutoff = now_utc - timedelta(days=days) if days is not None else None
    scope_totals = TrophyMapTotals()
    by_map: dict[str, TrophyMapTotals] = defaultdict(TrophyMapTotals)
    by_map_ids: dict[str, dict[int, None]] = defaultdict(dict)
    by_brawler: dict[str, TrophyMapTotals] = defaultdict(TrophyMapTotals)
    showdown_ranks: dict[str, list[int | None]] = defaultdict(list)
    comparison_has_duels = False
    archived_selected_map_ids: dict[int, None] = {}
    for entry in entries:
        if filters.mode and entry.mode != filters.mode:
            continue
        map_key = entry.name.casefold()
        if map_key:
            map_names.setdefault(map_key, entry.name)
        on_selected_map = bool(selected_map_key) and map_key == selected_map_key
        if filters.showdown_format and entry.showdown_format != filters.showdown_format:
            continue
        if on_selected_map and entry.map_id is not None:
            # Garde l’aperçu du format choisi même si la période ou le brawler écarte la partie.
            archived_selected_map_ids[entry.map_id] = None
        if cutoff is not None and (entry.date is None or not cutoff <= entry.date <= now_utc):
            continue

        if selected_brawler or on_selected_map:
            keys = {brawler_key(brawler_id, name, aliases) for brawler_id, name in entry.picks}
        if on_selected_map:
            # Un Duel compte pour chaque sélection côté volume et résultat. Son gain concerne le match.
            is_duel = entry.mode == "duels"
            comparison_has_duels |= is_duel
            for key in keys:
                by_brawler[key].add(entry, attribute_trophies=not is_duel and len(keys) == 1)
        if selected_brawler and selected_brawler not in keys:
            continue
        if not selected_map_key or on_selected_map:
            scope_totals.add(entry)
        if not map_key:
            continue
        by_map[map_key].add(entry)
        if entry.map_id is not None:
            by_map_ids[map_key][entry.map_id] = None
        if entry.mode == "showdown" and (not selected_map_key or on_selected_map):
            showdown_ranks[entry.showdown_format].append(entry.rank)

    maps = [TrophyMapRow(map_names[key], totals, tuple(by_map_ids.get(key, ()))) for key, totals in by_map.items()]
    comparison = [TrophyBrawlerRow(key, brawlers[key], totals) for key, totals in by_brawler.items()]
    return TrophyMapReport(
        archive_has_trophy_maps=any(entry.name for entry in entries),
        maps=sorted(maps, key=lambda row: (-row.totals.entries, row.name.casefold())),
        modes=_sorted_options({row.key: row.name for row in mode_rows}),
        mode_rows=mode_rows,
        totals=scope_totals,
        brawlers=_sorted_options(brawlers),
        selected_brawler=selected_brawler,
        selected_map=map_names.get(selected_map_key, filters.map_name),
        selected_map_exists=selected_map_key in map_names,
        selected_map_ids=tuple(by_map_ids.get(selected_map_key) or archived_selected_map_ids),
        comparison=sorted(comparison, key=lambda row: (-row.totals.entries, brawler_name_key(row.name), row.key)),
        comparison_has_duels=comparison_has_duels,
        showdown_placements=summarize_showdown_placements(showdown_ranks),
        showdown_unknown_format=len(showdown_ranks.get("", ())),
    )
