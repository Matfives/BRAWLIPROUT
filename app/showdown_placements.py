"""Classements du joueur ou de son équipe dans les formats Survivant standards."""

from dataclasses import dataclass

from app.presentation import integer_or_none

SHOWDOWN_PLACEMENT_LIMITS = {"solo": 10, "duo": 5, "trio": 4}


@dataclass(frozen=True)
class ShowdownPlacements:
    format: str
    entries: int
    counts: tuple[int, ...]

    @property
    def known(self) -> int:
        return sum(self.counts)

    @property
    def top_one(self) -> int:
        return self.counts[0]

    @property
    def top_four(self) -> int:
        return sum(self.counts[:4])

    @property
    def trio_wins(self) -> int | None:
        return sum(self.counts[:3]) if self.format == "trio" else None

    @property
    def trio_losses(self) -> int | None:
        return self.counts[3] if self.format == "trio" else None


def showdown_rank(battle: dict, showdown_format: str) -> int | None:
    limit = SHOWDOWN_PLACEMENT_LIMITS.get(showdown_format)
    rank = integer_or_none(battle.get("rank"))
    if limit is None or rank is None or not 1 <= rank <= limit:
        return None
    teams = battle.get("teams")
    if showdown_format == "trio" and isinstance(teams, list) and len(teams) > limit:
        # Cet effectif contredit le trio standard, même si le rang se situe entre 1 et 4.
        return None
    return rank


def summarize_showdown_placements(ranks: dict[str, list[int | None]]) -> list[ShowdownPlacements]:
    distributions = []
    for showdown_format, limit in SHOWDOWN_PLACEMENT_LIMITS.items():
        observed = ranks.get(showdown_format)
        if not observed:
            continue
        counts = [0] * limit
        for rank in observed:
            if rank is not None:
                counts[rank - 1] += 1
        distributions.append(ShowdownPlacements(showdown_format, len(observed), tuple(counts)))
    return distributions
