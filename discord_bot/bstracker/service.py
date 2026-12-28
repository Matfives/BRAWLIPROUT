import asyncio
import re
from collections import OrderedDict, deque
from dataclasses import dataclass
from time import monotonic

from .models import SCHEMAS, Model
from .provider import Busy, Missing, Source, Unavailable, fetch

CLUB = {"club", "classement"}


class UserError(Exception):
    """Message français sans valeur fournie par le joueur ou l'API."""


def normalize(value: str, club=False):
    # app.config.normalize_tag + app.club_pages.club_tag
    tag = value.strip().upper()
    if not tag.startswith("#"):
        tag = "#" + tag
    if not re.fullmatch(r"#[A-Z0-9]+", tag):
        raise UserError("Tag invalide. Exemple · #2ABC123, sans espace intérieur.")
    if club and not 3 <= len(tag) <= 16:
        raise UserError("Le tag du club doit contenir 2 à 15 lettres ou chiffres.")
    if len(tag) > 33:
        raise UserError("Tag trop long pour le bot (32 caractères maximum hors #).")
    return tag


@dataclass(frozen=True)
class Query:
    command: str
    tags: tuple[str, ...]
    period: str = "7"
    sort: str = "trophees"

    @classmethod
    def parse(cls, command, args, period="7", sort="trophees"):
        if period not in ("7", "30", "90", "all") or sort not in ("trophees", "progression", "parties", "taux"):
            raise UserError("Période ou tri invalide.")
        if command not in SCHEMAS and command != "aide":
            raise UserError("Commande inconnue. Consulte /aide.")
        count = {"aide": 0, "comparer": 2}.get(command, 1)
        if len(args) != count:
            raise UserError("Nombre de tags incorrect. Consulte /aide.")
        tags = tuple(normalize(arg, command in CLUB) for arg in args)
        if count == 2 and tags[0] == tags[1]:
            raise UserError("Choisis deux joueurs différents.")
        return cls(command, tags, period, sort)


class Service:
    def __init__(self, source: Source, clock=monotonic):
        self.source = source
        self.clock = clock
        self.windows = OrderedDict()
        self.misses = OrderedDict()
        self.slots = asyncio.Semaphore(8)

    def limit(self, guild, user):
        now = self.clock()
        # Ordre du dernier accès pour les quotas, de l'insertion pour les absences.
        while self.windows and next(iter(self.windows.values()))[-1] <= now - 10:
            self.windows.popitem(last=False)
        while self.misses and next(iter(self.misses.values())) <= now:
            self.misses.popitem(last=False)
        for key, limit in [((guild, user), 6), ((guild, None), 40)]:
            times = self.windows.setdefault(key, deque())
            self.windows.move_to_end(key)
            while times and times[0] <= now - 10:
                times.popleft()
            if len(times) >= limit:
                raise UserError("Trop de demandes. Réessaie dans 10 secondes.")
            times.append(now)
            if len(self.windows) > 4096:
                self.windows.popitem(last=False)

    async def execute(self, guild: int, user: int, query: Query, page=1, *, recheck=False) -> Model | None:
        if not recheck:
            self.limit(guild, user)
        if query.command == "aide":
            return None
        key = (guild, query, page)
        missing = ("Club introuvable ou indisponible." if query.command in CLUB
                   else "Joueur introuvable ou indisponible.")
        if self.misses.get(key, 0) > self.clock():
            raise UserError(missing)
        try:
            async with asyncio.timeout(5), self.slots:
                return await fetch(self.source, query.command, query.tags, page=page, period=query.period)
        except Missing:
            self.misses[key] = self.clock() + 15
            self.misses.move_to_end(key)
            if len(self.misses) > 512:
                self.misses.popitem(last=False)
            raise UserError(missing) from None
        except TimeoutError:
            raise UserError("BSTracker met trop de temps à répondre. Réessaie bientôt.") from None
        except Busy:
            raise UserError("BSTracker reçoit trop de demandes. Réessaie plus tard.") from None
        except Unavailable:
            raise UserError("Données indisponibles pour le moment. Réessaie plus tard.") from None
