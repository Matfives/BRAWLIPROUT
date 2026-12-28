"""Jeu de données déterministe et fictif, réservé aux aperçus et aux tests."""

import json
from collections import Counter
from datetime import datetime, timedelta
from math import sin

from .provider import Missing, Unavailable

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
                    club="Éclipse", victories_3v3=6240, prestige=1320, unlocked=88,
                    rank="Diamant II", elo=5120, solo_wins=812, duo_wins=428, avatar_id=16000007)
    if tag == OTHER:
        return dict(public(tag, "Orion"), trophies=42350, record=42350, level=171,
                    club="Éclipse", victories_3v3=5900, prestige=1170, unlocked=81,
                    rank="Diamant I", elo=4890, avatar_id=16000005)
    raise Missing


def series(days, end=STAMP):
    stop = datetime.fromisoformat(end)
    # Une chronologie commune à toutes les périodes et au récap.
    def points(base, slope, swing):
        return [dict(at=(stop - timedelta(days=i)).isoformat(),
                     value=base - round(slope*i + swing*sin(i*1.6) + swing*1.2*sin(i*.36)))
                for i in range(days, -1, -1)]
    trend = dict(trophies=points(45600, 37, 73), elo=points(5120, 7, 94), prestige=points(1320, 3, 5))
    trend["elo"][-8]["value"] = 5000
    week = [45150, 45172, 45159, 45194, 45210, 45190, 45228]
    for i, point in enumerate(reversed(trend["trophies"])):
        if 6 <= i <= 12:
            point["value"] = week[12-i]
    return trend


def highlights():
    fighters = [dict(name=name, trophies=t, delta=d, results=results(v, l, 1)) for name, t, d, v, l in [
        ("Jessie", 1124, 87, 124, 86), ("Poco", 1082, 102, 98, 76), ("Spike", 1010, 62, 84, 37),
        ("Colt", 992, -12, 72, 54), ("Mortis", 956, 23, 55, 39), ("Brock", 889, 8, 41, 32),
        ("Shelly", 828, 5, 2, 0)]]
    return dict(fighters=fighters,
                modes=[dict(name="Brawl Ball", results=results(218, 112)),
                       dict(name="Razzia de gemmes", results=results(172, 97)),
                       dict(name="Braquage", results=results(92, 83))],
                maps=[dict(name="Stade", results=results(127, 62)),
                      dict(name="Mine rocheuse", results=results(89, 49)),
                      dict(name="Crique", results=results(74, 53))])


def battle(i):
    if i < 6:
        at = datetime.fromisoformat(STAMP) - timedelta(minutes=10+i*7)
    elif i < 23:
        at = datetime.fromisoformat("2026-12-20T08:00:00Z") + timedelta(hours=(22-i)*8)
    else:
        at = datetime.fromisoformat("2026-12-19T16:00:00Z") - timedelta(minutes=(min(i, 1860)-23)*135, seconds=max(i-1860, 0))
    j = i % 6
    if i < 6:
        outcome = ["victory", "draw", "unknown", "defeat", "victory", "victory"][j]
    elif i < 23:
        outcome = "unknown" if i == 22 else "defeat" if i % 3 == 1 else "victory"
    else:
        index = ((i-23)*137) % 1838
        outcome = "victory" if index < 1066 else "defeat" if index < 1780 else "draw"
    return dict(at=at.isoformat(), outcome=outcome,
                mode="Survivant" if j == 2 else "Brawl Ball",
                map="Crique" if j == 2 else "Stade", placement=3 if j == 2 else None,
                brawler="Jessie" if i % 2 else "Poco", delta={"victory": 8, "draw": 0, "defeat": -6}.get(outcome))


def period_metrics(days):
    # Agrégats des 1 861 parties de la démonstration standard, sans tableau d'archive.
    cutoff = datetime.fromisoformat(STAMP) - timedelta(days=days)
    counts = Counter()
    gains = losses = 0
    for i in range(1861):
        row = battle(i)
        if datetime.fromisoformat(row["at"]) < cutoff:
            break
        counts[row["outcome"]] += 1
        delta = row["delta"] or 0
        gains += max(0, delta)
        losses += max(0, -delta)
    return dict(gains=gains, losses=losses,
                results=results(counts["victory"], counts["defeat"], counts["draw"], counts["unknown"]))


class Demo:
    def __init__(self, total=1861):
        self.withdrawn = {"#RETIRE"}
        self.total = total

    async def read(self, command, tags, **params):
        return json.dumps(self.payload(command, tags, **params)).encode()

    def payload(self, command, tags, page="1", period="7", limit="5"):
        tag = tags[0]
        if "#PANNE" in tags:
            raise Unavailable
        members = [dict(public(t, n), trophies=v) for t, n, v in MEMBERS if t not in self.withdrawn]
        if command in {"club", "classement"}:
            if tag != CLUB:
                raise Missing
            base = public(tag, "Éclipse")
            if command == "club":
                return dict(base, trophies=233870, required=30000, members=6, active=5, leaders=members[:3], delta_7d=420)
            return dict(base, members=members)
        if self.withdrawn.intersection(tags):
            raise Missing
        if command == "comparer":
            return {"players": [profile(t) for t in tags]}
        player = profile(tag)
        if command == "profil":
            return player
        base = public(tag, player["name"])
        rich = tag == PLAYER
        if command == "historique":
            offset, total = (int(page)-1)*5, self.total if rich else 0
            if int(limit) != 5 or offset < 0 or offset >= max(1, total):
                raise Missing
            return dict(base, page=int(page), total=total,
                        battles=[battle(i) for i in range(offset, min(offset+5, total))])
        if command == "progression":
            if not rich:
                return dict(base, period=period)
            days = 180 if period == "all" else int(period)
            trend = series(days)
            first = trend["trophies"][0]
            return dict(base, period=period, first=first["at"], trend=trend, **period_metrics(days))
        if command == "brawlers":
            return dict(base, fighters=highlights()["fighters"] if rich else [],
                        first="2026-06-29T17:00:00Z" if rich else None)
        if command == "profil-complet":
            if not rich:
                return player
            allies = [dict(m, results=results(v, l, 1)) for m, v, l in
                      zip([m for m in members if m["tag"] != tag], [66, 42, 30], [30, 27, 24])]
            return dict(player, first="2026-06-29T17:00:00Z", trend=series(180),
                        results=results(1080, 720, 59, 2), top=highlights(), allies=allies,
                        recent=[battle(i) for i in range(5)])
        if tag == OTHER:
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
                        since="2026-12-19T17:00:00Z", first="2026-06-29T17:00:00Z",
                        results=results(720, 480, 36), top=highlights())
        if command == "recap":
            return dict(base, monday="2026-12-14", results=results(19, 11, 2, 1),
                        trophy_delta=78, streak=5, favorite="Jessie",
                        trend={"trophies": series(12)["trophies"][:7]})
        raise Missing
