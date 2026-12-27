"""Jeu de données déterministe et fictif, réservé aux aperçus et aux tests."""

import json

from .provider import Missing

STAMP = "2026-12-26T17:00:00Z"
PLAYER = "#2ABC123"
OTHER = "#8XYZ456"
CLUB = "#2CLUB"
MEMBERS = [(PLAYER, "Nova", 45600), (OTHER, "Orion", 42350), ("#A1", "Silex", 39000),
           ("#A2", "Mango", 38000), ("#A3", "Vega", 36420), ("#A4", "Azul", 32500)]


def public(tag, name):
    return dict(tag=tag, name=name, observed_at=STAMP, visibility="public")


def results(wins, losses, draws=0, unknown=0):
    return dict(wins=wins, losses=losses, draws=draws, unknown=unknown)


def profile(tag):
    if tag == PLAYER:
        return dict(public(tag, "Nova"), trophies=45600, record=45910, level=178,
                    club="Éclipse", victories_3v3=6240)
    if tag == OTHER:
        return dict(public(tag, "Orion"), trophies=42350, record=42350, level=171,
                    club="Éclipse", victories_3v3=5900)
    raise Missing


class Demo:
    def __init__(self):
        self.withdrawn = set()

    async def read(self, command, tags):
        return json.dumps(self.payload(command, tags)).encode()

    def payload(self, command, tags):
        tag = tags[0]
        if command in {"club", "classement"}:
            if tag != CLUB:
                raise Missing
            base = public(tag, "Éclipse")
            if command == "club":
                return dict(base, trophies=233870, required=30000, members=6, delta_7d=420)
            return dict(base, members=[dict(public(t, n), trophies=v)
                                       for t, n, v in MEMBERS if t not in self.withdrawn])
        if self.withdrawn.intersection(tags):
            raise Missing
        if command == "comparer":
            return {"players": [profile(t) for t in tags]}
        player = profile(tag)
        if command == "profil":
            return player
        base = public(tag, player["name"])
        if tag == OTHER:
            if command == "historique":
                return dict(base, battles=[])
            if command == "recap":
                return dict(base, monday="2026-12-14")
            return base
        if command == "stats":
            return dict(base, first="2026-12-20T08:00:00Z", last="2026-12-26T16:50:00Z",
                        results=results(14, 6, 1, 2),
                        picks=[dict(name="Jessie", games=9), dict(name="Poco", games=6)],
                        modes=[dict(name="Brawl Ball", results=results(6, 2, 1)),
                               dict(name="Razzia de gemmes", results=results(4, 2))])
        if command == "ranked":
            return dict(base, rank="Diamant II", elo=5120, elo_delta=120,
                        since="2026-12-19T17:00:00Z", results=results(36, 24, 2))
        if command == "recap":
            return dict(base, monday="2026-12-14", results=results(19, 11, 2, 1),
                        trophy_delta=78, streak=5, favorite="Jessie")
        if command == "historique":
            battles = []
            for i, outcome in enumerate(["victory", "draw", "unknown", "defeat", "victory", "victory"]):
                battles.append(dict(at=f"2026-12-26T16:{50-i*7:02}:00Z", outcome=outcome,
                                    mode="Survivant" if i == 2 else "Brawl Ball",
                                    map="Crique" if i == 2 else "Stade",
                                    placement=3 if i == 2 else None,
                                    brawler="Jessie" if i % 2 else "Poco",
                                    delta=[8, 0, None, -6, 8, 8][i]))
            return dict(base, battles=battles)
        raise Missing
