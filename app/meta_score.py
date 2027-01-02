"""Score BSTracker sur les seules sélections documentées par le journal."""

from collections import Counter
from dataclasses import dataclass, field
from math import sqrt

from app.battle_stats import BattleResults

MIN_GAMES = 30
MIN_PLAYERS = 5
MIN_PERSONAL = 10
MIN_COVERAGE = 0.70
MAX_PLAYER_SHARE = 0.40
PERFORMANCE_SHARE = 0.70

TIERS = {"": "Tous les trophées", "0": "Moins de 1 000", "1": "1 000 à 1 999",
         "2": "2 000 à 2 999", "3": "3 000 à 3 999", "4+": "4 000 et plus"}


def trophy_weight(trophies: int) -> float:
    level = trophies // 1000
    return (0.5, 1.0, 1.5)[level] if level < 3 else 1 + level / 4


def trophy_tier(trophies: int) -> str:
    return str(trophies // 1000) if trophies < 4000 else "4+"


def wilson_lower(p: float, n: float) -> float:
    """Approximation de Wilson, n peut être non entier."""
    if p == 0:
        return 0.0
    z = 1.96
    correction = z**2 / n
    return (p + correction / 2 - z * sqrt((p * (1 - p) + correction / 4) / n)) / (1 + correction)


def meta_score(lower: float, usage: float, performance=PERFORMANCE_SHARE) -> float:
    return 100 * (performance * lower + (1 - performance) * usage)


@dataclass(slots=True)
class Weighted:
    known: int = 0
    decisions: int = 0
    total: float = 0
    wins: float = 0
    decisive: float = 0
    squares: float = 0
    by_player: Counter = field(default_factory=Counter)

    def record(self, picks):
        # Un match commun ne doit pas apporter plusieurs observations indépendantes.
        match_weight = 0
        for pick in picks:
            if pick.trophies is None:
                continue
            weight = trophy_weight(pick.trophies)
            self.known += 1
            self.total += weight
            if pick.outcome in ("victory", "defeat"):
                self.decisions += 1
                match_weight += weight
                self.by_player[pick.source] += weight
                if pick.outcome == "victory":
                    self.wins += weight
        self.decisive += match_weight
        self.squares += match_weight**2

    def add(self, other):
        self.known += other.known
        self.decisions += other.decisions
        self.total += other.total
        self.wins += other.wins
        self.decisive += other.decisive
        self.squares += other.squares
        self.by_player.update(other.by_player)

    @property
    def effective(self):
        return self.decisive**2 / self.squares if self.squares else 0

    @property
    def winrate(self):
        return 100 * self.wins / self.decisive if self.decisive else None

    @property
    def lower(self):
        if self.decisive:
            return wilson_lower(self.wins / self.decisive, self.effective)

    @property
    def concentration(self):
        return max(self.by_player.values()) / self.decisive if self.decisive else 0


@dataclass(frozen=True)
class Row:
    key: str
    name: str
    games: int
    decisive_games: int
    community: BattleResults
    personal: BattleResults
    weighted: Weighted
    usage: float | None
    reason: str

    @property
    def eligible(self):
        return not self.reason

    @property
    def reliability(self):
        if not self.eligible:
            return "Insuffisante"
        if self.weighted.effective >= 100 and len(self.weighted.by_player) >= 10:
            return "Élevée"
        return "Modérée"

    @property
    def gap(self):
        if self.personal.decisive and self.community.decisive:
            return self.personal.winrate - self.community.winrate

    @property
    def score(self):
        if self.eligible:
            return meta_score(self.weighted.lower, self.usage)

    @property
    def recommended(self):
        return (self.eligible and self.personal.decisive >= MIN_PERSONAL
                and self.personal.winrate > 50 and self.weighted.winrate > 50)


def exclusion(weighted, raw, coverage):
    if not weighted.known:
        return "Trophées absents"
    if not weighted.decisions:
        return "Aucune décision pondérable"
    if coverage < MIN_COVERAGE or weighted.decisions / raw.decisive < MIN_COVERAGE:
        return "Couverture inférieure à 70 %"
    if weighted.effective < MIN_GAMES:
        return "Moins de 30 parties effectives"
    if len(weighted.by_player) < MIN_PLAYERS:
        return "Moins de 5 profils"
    if weighted.concentration > MAX_PLAYER_SHARE:
        return "Un profil dépasse 40 % du poids"
    return ""
