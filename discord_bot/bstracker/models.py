"""Données publiques acceptées sur le fil. Aucun objet de compte ni JSON de partie brut."""

from datetime import UTC, date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Instant = Annotated[AwareDatetime, Field(ge=datetime(2000, 1, 1, tzinfo=UTC),
                                         lt=datetime(2100, 1, 1, tzinfo=UTC))]
Count = Annotated[int, Field(ge=0, le=10**12)]
Delta = Annotated[int, Field(ge=-(10**12), le=10**12)]
Tag = Annotated[str, Field(pattern=r"^#[A-Z0-9]{1,32}$")]
Label = Annotated[str, Field(min_length=1, max_length=128, pattern=r"^[^@\r\n]+$")]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Results(Model):
    wins: Count
    losses: Count
    draws: Count
    unknown: Count

    @property
    def decisive(self):
        return self.wins + self.losses

    @property
    def total(self):
        return self.decisive + self.draws + self.unknown

    @property
    def winrate(self):
        return 100 * self.wins / self.decisive if self.decisive else None


class Public(Model):
    visibility: Literal["public"]
    tag: Tag
    name: Label | None = None
    observed_at: Instant | None = None


class Profile(Public):
    trophies: Count | None = None
    record: Count | None = None
    level: Count | None = None
    club: Label | None = None
    victories_3v3: Count | None = None


class Pick(Model):
    name: Label
    games: Count


class Mode(Model):
    name: Label
    results: Results


class Stats(Public):
    results: Results | None = None
    first: Instant | None = None
    last: Instant | None = None
    picks: list[Pick] = Field(default_factory=list, max_length=3)
    modes: list[Mode] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def check_period(self):
        if (self.first is None) != (self.last is None) or self.first and self.first > self.last:
            raise ValueError("Période incohérente")
        if self.first and (not self.results or not self.results.total):
            raise ValueError("Période sans partie")
        if self.results and (any(p.games > self.results.total for p in self.picks)
                             or sum(m.results.total for m in self.modes) > self.results.total):
            raise ValueError("Volumes incohérents")
        return self


class Ranked(Public):
    rank: Label | None = None
    elo: Count | None = None
    elo_delta: Delta | None = None
    since: Instant | None = None
    results: Results | None = None

    @model_validator(mode="after")
    def check_delta(self):
        if self.elo_delta is not None and (self.elo is None or self.since is None
                                           or self.observed_at is None or self.since >= self.observed_at):
            raise ValueError("Évolution sans deux relevés")
        return self


class Battle(Model):
    at: Instant | None = None
    mode: Label | None = None
    map: Label | None = None
    brawler: Label | None = None
    outcome: Literal["victory", "defeat", "draw", "unknown"]
    placement: Count | None = None
    delta: Delta | None = None


class History(Public):
    battles: list[Battle] = Field(max_length=25)


class Recap(Public):
    monday: date = Field(ge=date(2000, 1, 1), lt=date(2100, 1, 1))
    results: Results | None = None
    trophy_delta: Delta | None = None
    streak: Count | None = None
    favorite: Label | None = None

    @model_validator(mode="after")
    def check_week(self):
        if self.monday.weekday() or (self.results and (self.streak or 0) > self.results.wins):
            raise ValueError("Semaine incohérente")
        return self


class Club(Public):
    trophies: Count | None = None
    required: Count | None = None
    members: Count | None = None
    delta_7d: Delta | None = None


class Member(Public):
    trophies: Count | None = None


class Board(Public):
    members: list[Member] = Field(max_length=50)

    @model_validator(mode="after")
    def check_unique(self):
        if len({member.tag for member in self.members}) != len(self.members):
            raise ValueError("Doublon dans le classement")
        return self


class Comparison(Model):
    players: list[Profile] = Field(min_length=2, max_length=2)


SCHEMAS = {
    "profil": Profile, "stats": Stats, "ranked": Ranked, "historique": History,
    "recap": Recap, "club": Club, "classement": Board, "comparer": Comparison,
}
