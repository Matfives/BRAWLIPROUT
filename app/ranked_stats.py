"""Filtres et bilan des entrées classées de l'archive locale."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.battle_archive import RANKED_HISTORY_LIMIT, read_ranked_battles
from app.battle_participants import player_teammates, visible_entry
from app.battle_stats import BattleResults as RankedTotals
from app.battle_stats import battle_outcome, brawler_choices, brawler_key, brawler_picks, selected_brawler_key
from app.battle_time import parse_battle_time
from app.battle_types import grouped_trophy_mode
from app.brawler_catalog import brawler_name_key
from app.config import withdrawn, ConfigurationError, normalize_tag
from app.daily import DAILY, calendar_day
from app.ranked_history import RankedHistory, read_ranked_history
from app.presentation import as_dict, battle_mode, integer_or_none, present_mode, text_or

RANKED_PERIODS = {
    "all": ("Tout l’historique", None),
    **DAILY,
    "7": ("7 jours", 7),
    "30": ("30 jours", 30),
}
COMPARISON_SORTS = {
    "volume": "Entrées décisives",
    "games": "Parties",
    "wins": "Victoires",
    "winrate": "Taux de victoire",
}


@dataclass(frozen=True)
class RankedFilters:
    period: str = "all"
    brawler: str = ""
    mode: str = ""
    map_name: str = ""
    teammate: str = ""


@dataclass(frozen=True)
class RankedBrawler:
    key: str
    name: str
    totals: RankedTotals


@dataclass(frozen=True)
class RankedTeammate:
    tag: str
    name: str
    totals: RankedTotals


@dataclass(frozen=True)
class RankedLocation:
    mode: str
    name: str
    totals: RankedTotals
    map_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class RankedReport:
    history: RankedHistory
    archive_has_ranked: bool
    totals: RankedTotals
    recent: list[dict]
    brawlers: dict[str, str]
    modes: dict[str, str]
    maps: list[str]
    selected_brawler: str
    comparison: list[RankedBrawler]
    mode_rows: list[RankedLocation]
    map_rows: list[RankedLocation]
    teammate_options: dict[str, str]
    teammates: list[RankedTeammate]
    selected_teammate: str
    selected_teammate_name: str
    page: int
    page_count: int


def _sorted_options(options: dict[str, str]) -> dict[str, str]:
    return dict(sorted(options.items(), key=lambda option: (option[1].casefold(), option[0])))


def read_ranked_report(
    path: Path,
    player_tag: str,
    filters: RankedFilters,
    *,
    comparison_sort: str = "volume",
    page: int = 1,
    day=None, now: datetime | None = None,
) -> RankedReport:
    """Construit choix, bilan, comparaison et lignes récentes depuis la même lecture SQLite."""
    player_tag = normalize_tag(player_tag)
    day = day or calendar_day(filters.period, now=now)
    items = read_ranked_battles(path, player_tag, limit=None, window=day.window if day else None)
    return summarize_entries(items, player_tag, filters, comparison_sort=comparison_sort, page=page,
                             now=now, day=day, history_path=path)


def summarize_entries(
    items: list[dict], player_tag: str, filters: RankedFilters, *,
    comparison_sort: str = "volume", page: int = 1,
    day=None, now: datetime | None = None, history_path: Path | None = None, trophy_modes: bool = False,
) -> RankedReport:
    """Agrège aussi une sélection calendaire déjà bornée, sans relire le journal."""
    modes: dict[str, str] = {}
    maps: set[str] = set()
    entries = []

    for item in items:
        battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
        picks = brawler_picks(battle, player_tag)
        mode = grouped_trophy_mode(battle, event) if trophy_modes else battle_mode(battle, event)
        map_name = text_or(event.get("map"), "")
        entries.append((item, picks, mode, map_name))
        if mode and mode not in modes:
            modes[mode] = present_mode(mode)
        if map_name:
            maps.add(map_name)

    brawlers, aliases = brawler_choices(picks for _, picks, _, _ in entries)
    selected_brawler = selected_brawler_key(filters.brawler, brawlers, aliases)
    selected_teammate = filters.teammate.strip()
    if selected_teammate:
        try:
            selected_teammate = normalize_tag(selected_teammate)
            if withdrawn(selected_teammate):
                selected_teammate = ""
        except ConfigurationError:
            pass  # Une valeur invalide laisse le filtre actif sans correspondance.

    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    days = RANKED_PERIODS.get(filters.period, RANKED_PERIODS["all"])[1]
    cutoff = now_utc - timedelta(days=days) if days is not None else None
    day = day or calendar_day(filters.period, now=now)
    if day:
        cutoff, now_utc = day.window
    counts: Counter[str] = Counter()
    brawler_counts: dict[str, Counter[str]] = defaultdict(Counter)
    teammate_counts: dict[str, Counter[str]] = defaultdict(Counter)
    teammate_names: dict[str, str] = {}
    mode_counts: dict[str, Counter[str]] = defaultdict(Counter)
    map_counts: dict[tuple[str, str], Counter[str]] = defaultdict(Counter)
    map_ids: dict[tuple[str, str], dict[int, None]] = defaultdict(dict)
    teammate_options = {}
    matching = []
    for item, picks, mode, map_name in entries:
        if filters.mode and mode != filters.mode:
            continue
        if filters.map_name and map_name != filters.map_name:
            continue
        if cutoff is not None:
            date = parse_battle_time(item.get("battleTime"))
            if date is None or not cutoff <= date <= now_utc:
                continue
        battle = as_dict(item.get("battle"))
        outcome = battle_outcome(battle, item.get("event"))
        allies = player_teammates(battle, player_tag)
        matches_teammate = not selected_teammate or selected_teammate in allies
        keys = {brawler_key(brawler_id, name, aliases) for brawler_id, name in picks}
        # Sur une carte, conserver la comparaison des autres choix du joueur.
        if matches_teammate and (filters.map_name or not selected_brawler or selected_brawler in keys):
            for key in keys:
                brawler_counts[key][outcome] += 1
        if selected_brawler and selected_brawler not in keys:
            continue
        for tag, name in allies.items():
            teammate_options[tag] = tag
            if matches_teammate:
                teammate_counts[tag][outcome] += 1
            if name:
                teammate_names.setdefault(tag, name)
        if not matches_teammate:
            continue
        counts[outcome] += 1
        if mode:
            mode_counts[mode][outcome] += 1
        if map_name:
            pair = (mode, map_name)
            map_counts[pair][outcome] += 1
            event_id = integer_or_none(as_dict(item.get("event")).get("id"))
            if event_id and event_id > 0:
                map_ids[pair][event_id] = None
        matching.append(item)

    comparison = [
        RankedBrawler(key, brawlers[key], RankedTotals.from_counts(outcomes))
        for key, outcomes in brawler_counts.items()
    ]
    teammates = [
        RankedTeammate(tag, teammate_names.get(tag, ""), RankedTotals.from_counts(outcomes))
        for tag, outcomes in teammate_counts.items()
    ]

    mode_rows = [
        RankedLocation(mode, modes[mode], RankedTotals.from_counts(results))
        for mode, results in mode_counts.items()
    ]
    map_rows = [
        RankedLocation(mode, name, RankedTotals.from_counts(results), tuple(map_ids[mode, name]))
        for (mode, name), results in map_counts.items()
    ]
    for tag, name in teammate_names.items():
        teammate_options[tag] = f"{name} · {tag}"

    def location_order(row: RankedLocation):
        return -row.totals.total, row.name.casefold(), row.mode

    def comparison_order(row: RankedBrawler):
        by_volume = (-row.totals.decisive, brawler_name_key(row.name), row.key)
        if comparison_sort == "games":
            return (-row.totals.total, *by_volume)
        if comparison_sort == "wins":
            return (-row.totals.victories, *by_volume)
        if comparison_sort == "winrate":
            winrate = row.totals.winrate
            return (winrate is None, -(winrate or 0), *by_volume)
        return by_volume

    page_count = max(1, (len(matching) + RANKED_HISTORY_LIMIT - 1) // RANKED_HISTORY_LIMIT)
    current_page = min(max(1, page), page_count)
    start = (current_page - 1) * RANKED_HISTORY_LIMIT
    return RankedReport(
        history=read_ranked_history(history_path, player_tag, cutoff, day=day) if history_path else RankedHistory(),
        archive_has_ranked=bool(items),
        totals=RankedTotals.from_counts(counts),
        recent=[visible_entry(item) for item in matching[start:start + RANKED_HISTORY_LIMIT]],
        brawlers=_sorted_options(brawlers),
        modes=_sorted_options(modes),
        maps=sorted(maps, key=lambda name: (name.casefold(), name)),
        selected_brawler=selected_brawler,
        comparison=sorted(comparison, key=comparison_order),
        mode_rows=sorted(mode_rows, key=location_order),
        map_rows=sorted(map_rows, key=location_order),
        teammate_options=_sorted_options(teammate_options),
        teammates=sorted(teammates, key=lambda row: (-row.totals.total, row.name.casefold(), row.tag)),
        selected_teammate=selected_teammate,
        selected_teammate_name=teammate_names.get(selected_teammate, ""),
        page=current_page,
        page_count=page_count,
    )
