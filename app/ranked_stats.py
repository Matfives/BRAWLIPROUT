"""Filtres et bilan des entrées classées de l'archive locale."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.battle_archive import RANKED_HISTORY_LIMIT, read_ranked_battles
from app.battle_participants import player_brawler_groups
from app.battle_time import parse_battle_time
from app.brawler_catalog import brawler_display_name, brawler_name_key
from app.config import normalize_tag
from app.presentation import RESULTS, as_dict, battle_mode, integer_or_none, present_mode, text_or

RANKED_PERIODS = {
    "all": ("Tout l’historique", None),
    "7": ("7 jours", 7),
    "30": ("30 jours", 30),
}
COMPARISON_SORTS = {
    "volume": "Entrées décisives",
    "winrate": "Taux de victoire",
}


@dataclass(frozen=True)
class RankedFilters:
    period: str = "all"
    brawler: str = ""
    mode: str = ""
    map_name: str = ""


@dataclass(frozen=True)
class RankedTotals:
    victories: int
    defeats: int
    draws: int
    unknown: int

    @classmethod
    def from_counts(cls, counts: Counter[str]) -> "RankedTotals":
        return cls(counts["victory"], counts["defeat"], counts["draw"], counts["unknown"])

    @property
    def total(self) -> int:
        return self.victories + self.defeats + self.draws + self.unknown

    @property
    def decisive(self) -> int:
        return self.victories + self.defeats

    @property
    def winrate(self) -> float | None:
        return 100 * self.victories / self.decisive if self.decisive else None


@dataclass(frozen=True)
class RankedBrawler:
    key: str
    name: str
    totals: RankedTotals


@dataclass(frozen=True)
class RankedReport:
    archive_has_ranked: bool
    totals: RankedTotals
    recent: list[dict]
    brawlers: dict[str, str]
    modes: dict[str, str]
    maps: list[str]
    selected_brawler: str
    comparison: list[RankedBrawler]


def _brawler_picks(battle: dict, player_tag: str) -> list[tuple[str, str]]:
    picks = []
    for group in player_brawler_groups(battle, player_tag):
        for brawler in group:
            brawler_id = integer_or_none(brawler.get("id"))
            name = text_or(brawler.get("name"), "")
            if brawler_id is not None and brawler_id > 0:
                picks.append((str(brawler_id), name))
            elif name:
                picks.append(("", name))
    return picks


def _sorted_options(options: dict[str, str]) -> dict[str, str]:
    return dict(sorted(options.items(), key=lambda option: (option[1].casefold(), option[0])))


def read_ranked_report(
    path: Path,
    player_tag: str,
    filters: RankedFilters,
    *,
    comparison_sort: str = "volume",
    now: datetime | None = None,
) -> RankedReport:
    """Construit choix, bilan, comparaison et lignes récentes depuis la même lecture SQLite."""
    player_tag = normalize_tag(player_tag)
    items = read_ranked_battles(path, player_tag, limit=None)
    named_ids: dict[str, str] = {}
    legacy_names: dict[str, str] = {}
    ids_by_name: dict[str, set[str]] = defaultdict(set)
    modes: dict[str, str] = {}
    maps: set[str] = set()
    entries = []

    for item in items:
        battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
        picks = _brawler_picks(battle, player_tag)
        mode = battle_mode(battle, event)
        map_name = text_or(event.get("map"), "")
        entries.append((item, picks, mode, map_name))
        if mode and mode not in modes:
            modes[mode] = present_mode(mode)
        if map_name:
            maps.add(map_name)
        for brawler_id, name in picks:
            if brawler_id:
                named_ids[brawler_id] = named_ids.get(brawler_id) or name
                if name:
                    ids_by_name[name.casefold()].add(brawler_id)
            else:
                legacy_names.setdefault(name.casefold(), name)

    # Les anciennes entrées sans ID rejoignent les entrées avec ID si le nom est sans ambiguïté.
    aliases = {name: next(iter(ids)) for name, ids in ids_by_name.items() if len(ids) == 1}
    brawlers = {key: brawler_display_name(int(key), name or f"Brawler #{key}") for key, name in named_ids.items()}
    brawlers.update({
        f"name:{key}": brawler_display_name(None, name) for key, name in legacy_names.items() if key not in aliases
    })

    def pick_key(brawler_id: str, name: str) -> str:
        folded = name.casefold()
        return brawler_id or aliases.get(folded, f"name:{folded}")

    selected_brawler = filters.brawler
    if selected_brawler and selected_brawler not in brawlers:
        key = pick_key("", selected_brawler.removeprefix("name:"))
        if key in brawlers:
            selected_brawler = key

    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    days = RANKED_PERIODS.get(filters.period, RANKED_PERIODS["all"])[1]
    cutoff = now_utc - timedelta(days=days) if days is not None else None
    counts: Counter[str] = Counter()
    brawler_counts: dict[str, Counter[str]] = defaultdict(Counter)
    recent = []
    for item, picks, mode, map_name in entries:
        if filters.mode and mode != filters.mode:
            continue
        if filters.map_name and map_name != filters.map_name:
            continue
        if cutoff is not None:
            date = parse_battle_time(item.get("battleTime"))
            if date is None or not cutoff <= date <= now_utc:
                continue
        result = text_or(as_dict(item.get("battle")).get("result"), "")
        outcome = result if result in RESULTS else "unknown"
        keys = {pick_key(*pick) for pick in picks} if filters.map_name or selected_brawler else set()
        if filters.map_name:
            for key in keys:
                brawler_counts[key][outcome] += 1
        if selected_brawler and selected_brawler not in keys:
            continue
        counts[outcome] += 1
        if len(recent) < RANKED_HISTORY_LIMIT:
            recent.append(item)

    comparison = [
        RankedBrawler(key, brawlers[key], RankedTotals.from_counts(outcomes))
        for key, outcomes in brawler_counts.items()
    ]

    def comparison_order(row: RankedBrawler):
        by_volume = (-row.totals.decisive, brawler_name_key(row.name), row.key)
        if comparison_sort == "winrate":
            winrate = row.totals.winrate
            return (winrate is None, -(winrate or 0), *by_volume)
        return by_volume

    return RankedReport(
        archive_has_ranked=bool(items),
        totals=RankedTotals.from_counts(counts),
        recent=recent,
        brawlers=_sorted_options(brawlers),
        modes=_sorted_options(modes),
        maps=sorted(maps, key=lambda name: (name.casefold(), name)),
        selected_brawler=selected_brawler,
        comparison=sorted(comparison, key=comparison_order),
    )
