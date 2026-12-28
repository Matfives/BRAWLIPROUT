"""Résultats et identités utilisés par les statistiques du journal."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_participants import player_brawler_groups
from app.battle_types import SHOWDOWN_FORMATS, trophy_battle_mode
from app.brawler_catalog import brawler_display_name
from app.showdown_placements import placement_outcome, showdown_rank


@dataclass(frozen=True)
class BattleResults:
    victories: int
    defeats: int
    draws: int
    unknown: int

    @classmethod
    def from_counts(cls, counts: Counter[str]) -> "BattleResults":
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


def battle_outcome(battle: dict, event: dict | None = None) -> str:
    """Classer la partie brute avant tout regroupement des modes, sans utiliser les trophées."""
    showdown = SHOWDOWN_FORMATS.get(trophy_battle_mode(battle, as_dict(event)))
    if showdown:
        rank = showdown_rank(battle, showdown)
        return placement_outcome(showdown, rank) if rank is not None else "unknown"

    result = text_or(battle.get("result"), "")
    return result if result in ("victory", "defeat", "draw") else "unknown"


def brawler_picks(battle: dict, player_tag: str) -> list[tuple[str, str]]:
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


def brawler_choices(selections: Iterable[list[tuple[str, str]]]) -> tuple[dict[str, str], dict[str, str]]:
    named_ids: dict[str, str] = {}
    legacy_names: dict[str, str] = {}
    ids_by_name: dict[str, set[str]] = defaultdict(set)
    for picks in selections:
        for brawler_id, name in picks:
            if brawler_id:
                named_ids[brawler_id] = named_ids.get(brawler_id) or name
                if name:
                    ids_by_name[name.casefold()].add(brawler_id)
            else:
                legacy_names.setdefault(name.casefold(), name)

    # Une entrée sans ID rejoint les entrées avec ID si son nom est sans ambiguïté dans l’archive.
    aliases = {name: next(iter(ids)) for name, ids in ids_by_name.items() if len(ids) == 1}
    names = {key: brawler_display_name(int(key), name or f"Brawler #{key}") for key, name in named_ids.items()}
    names.update({
        f"name:{key}": brawler_display_name(None, name) for key, name in legacy_names.items() if key not in aliases
    })
    return names, aliases


def brawler_key(brawler_id: str, name: str, aliases: dict[str, str]) -> str:
    folded = name.casefold()
    return brawler_id or aliases.get(folded, f"name:{folded}")


def selected_brawler_key(selected: str, names: dict[str, str], aliases: dict[str, str]) -> str:
    if selected and selected not in names:
        key = brawler_key("", selected.removeprefix("name:"), aliases)
        if key in names:
            return key
    return selected
