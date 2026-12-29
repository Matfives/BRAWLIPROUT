import asyncio
import re
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass
from time import monotonic

from .models import SCHEMAS, Model
from .provider import Busy, Missing, Source, Unavailable, fetch

CLUB = {"club", "classement"}


class UserError(Exception):
    """Message français sans valeur fournie par le joueur ou l'API."""


class Saturated(UserError):
    pass


class Failure(UserError):
    pass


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
        self.metrics = Counter(commands=0, clicks=0, joins=0, leaves=0, errors=0, limits=0,
                               saturated=0, denied=0)
        self.reads = deque()

    def limit(self, guild, user):
        now = self.clock()
        # Ordre du dernier accès pour les quotas, de l'insertion pour les absences.
        while self.windows and next(iter(self.windows.values()))[-1] <= now - 10:
            self.windows.popitem(last=False)
        while self.misses and next(iter(self.misses.values())) <= now:
            self.misses.popitem(last=False)
        # Valider avant de débiter pour ne pas pénaliser les autres serveurs.
        keys = [(None, 80), ((guild, None), 40), ((guild, user), 6)]
        for key, limit in keys:
            times = self.windows.get(key)
            while times and times[0] <= now - 10:
                times.popleft()
            if times and len(times) >= limit:
                self.metrics["limits"] += 1
                raise UserError("Trop de demandes. Réessaie dans 10 secondes.")
        # Au plus 161 clés vivantes, même avec 80 serveurs différents.
        for key, _ in keys:
            self.windows.setdefault(key, deque()).append(now)
            self.windows.move_to_end(key)

    async def execute(self, guild: int, user: int, query: Query, page=1, *, recheck=False, admitted=False) -> Model | None:
        if not recheck and not admitted:
            self.limit(guild, user)
        if query.command == "aide":
            return None
        key = (guild, query, page)
        missing = ("Club introuvable ou indisponible." if query.command in CLUB
                   else "Joueur introuvable ou indisponible.")
        if self.misses.get(key, 0) > self.clock():
            raise UserError(missing)
        try:
            if self.slots.locked():
                raise Saturated("BSTracker est occupé. Réessaie bientôt.")
            async with asyncio.timeout(5), self.slots:
                now = self.clock()
                while self.reads and self.reads[0] <= now - 60:
                    self.reads.popleft()
                if len(self.reads) >= 120:
                    self.metrics["limits"] += 1
                    raise Saturated("Limite globale atteinte. Réessaie dans une minute.")
                self.reads.append(now)
                return await fetch(self.source, query.command, query.tags, page=page, period=query.period)
        except Missing:
            self.misses[key] = self.clock() + 15
            self.misses.move_to_end(key)
            if len(self.misses) > 512:
                self.misses.popitem(last=False)
            raise UserError(missing) from None
        except TimeoutError:
            raise Failure("BSTracker met trop de temps à répondre. Réessaie bientôt.") from None
        except Busy:
            self.metrics["limits"] += 1
            raise Saturated("BSTracker reçoit trop de demandes. Réessaie plus tard.") from None
        except Unavailable:
            raise Failure("Données indisponibles pour le moment. Réessaie plus tard.") from None
