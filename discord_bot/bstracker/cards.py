"""Composition en mémoire des cartes et du rapport. Les données sont déjà filtrées."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from .canvas import Canvas, GOLD, GREEN, MUTED, PANEL, RED, WHITE, day, delta_color
from .render import NA, OUTCOMES, PARIS, number, rate, stamp
from .service import Failure, Saturated

MAX_IMAGE = 2_000_000
MAX_REPORT = 6_000_000
MIN_GAMES = 10
SORT = {"trophees": "Trophées", "progression": "Progression", "parties": "Parties", "taux": "Taux de victoire"}


def measured(row):
    return row.results and row.results.decisive >= MIN_GAMES


def leaders(rows, sort):
    values = []
    for row in rows:
        result = row.results
        value = {"trophees": row.trophies, "progression": row.delta,
                 "parties": result.total if result else None,
                 "taux": result.winrate if measured(row) else None}[sort]
        if value is not None:
            values.append((row, value))
    return sorted(values, key=lambda pair: (-pair[1], pair[0].name))[:6]


def record(result):
    if not result:
        return NA
    return f"{result.wins} V   {result.losses} D   ·   {rate(result)}"


def result_tiles(c, result, y=283):
    c.metrics(y, [("Parties", number(result.total) if result else NA),
                  ("Victoires", number(result.wins) if result else NA, GREEN),
                  ("Défaites", number(result.losses) if result else NA, RED),
                  ("Taux", rate(result) if result else NA, GOLD)], 130)


def hint(c, y=600):
    c.text(540, y, "Pas assez de relevés pour ce bilan", 38, 940, WHITE, 800, "m")
    c.text(540, y+63, "Active ton suivi sur bstracker.fr", 32, 900, GOLD, 650, "m")


def identity(c, p):
    c.box(52, 282, 976, 193, "#292318")
    c.icon("logo-192.webp", 78, 312, 127)
    c.text(233, 334, "TROPHÉES", 25, 378, GOLD)
    c.text(230, 407, number(p.trophies), 72, 420, GOLD, 850)
    c.text(987, 335, "RECORD", 25, 300, MUTED, 700, "r")
    c.text(987, 408, number(p.record), 50, 320, WHITE, 800, "r")
    c.metrics(498, [("Prestige", number(p.prestige)), ("Niveau", number(p.level)),
                    ("Brawlers", number(p.unlocked))], 121)
    c.row(680, "Classé", f"{p.rank or NA}   ·   {number(p.elo)} ELO", color=GOLD)
    c.line(728)
    c.text(55, 777, "VICTOIRES EN CARRIÈRE", 24, 800, MUTED)
    c.metrics(816, [("3 contre 3", number(p.victories_3v3)), ("Solo", number(p.solo_wins)),
                    ("Duo", number(p.duo_wins))], 125)


def highlights(c, top, y):
    for i, (name, rows) in enumerate([("BRAWLER", top.fighters), ("MODE", top.modes), ("CARTE", top.maps)]):
        best = max((row for row in rows if measured(row)),
                   key=lambda r: (r.results.winrate, r.results.decisive), default=None)
        yy = y+i*104
        c.text(54, yy-38, name, 21, 290, MUTED)
        c.row(yy+10, best.name if best else NA, record(best.results) if best else NA,
              best.name if best else None, GOLD)


def breakdown(c, top):
    for i, (name, rows) in enumerate([("BRAWLERS", top.fighters), ("MODES", top.modes), ("CARTES", top.maps)]):
        y = 287 + 229*i
        c.text(54, y, f"{name}   /   VOLUME OBSERVÉ", 23, 604, GOLD)
        c.text(1022, y, "PARTIES   /   TAUX", 22, 350, MUTED, 700, "r")
        valid = sorted((r for r in rows if r.results), key=lambda r: -r.results.total)[:3]
        for j, r in enumerate(valid):
            yy = y+57+55*j
            if name != "CARTES":
                c.portrait(r.name, 55, yy-23, 46)
            c.text(123 if name != "CARTES" else 55, yy, r.name, 29, 525)
            c.text(1022, yy, f"{number(r.results.total)}  /  {rate(r.results) if measured(r) else NA}",
                   28, 347, WHITE, 700, "r")
        if not valid:
            c.text(54, y+64, "Données indisponibles", 27, 820, MUTED)


def detail(c, r):
    c.text(55, 300, "COÉQUIPIERS FRÉQUENTS   /   PARTIES COMMUNES", 24, 940, GOLD)
    for i, m in enumerate(r.allies[:3]):
        c.row(361+i*65, f"{m.name or NA}   {m.tag}", record(m.results))
    if not r.allies:
        c.row(375, "Aucun bilan visible", NA)
    c.line(548)
    c.text(55, 598, "DERNIÈRES PARTIES   /   HEURE DE PARIS", 24, 940, GOLD)
    for i, b in enumerate(r.recent[:4]):
        when = b.at.astimezone(PARIS).strftime("%d/%m/%y à %Hh%M") if b.at else NA
        c.row(673+i*78, f"{b.mode or NA}  ·  {b.brawler or NA}",
              f"{OUTCOMES[b.outcome]}  ·  {when}", b.brawler)
    if not r.recent:
        c.row(682, "Aucune partie archivée", NA)


def render_cards(query, data, page=0, demo=False):
    cmd = query.command
    if cmd in ("aide", "historique"):
        return []
    p = data
    compare = cmd == "comparer"
    subtitle = "" if compare else p.tag
    name = "Face à face" if compare else p.name or p.tag
    collected = "Relevés en heure de Paris" if compare else f"Relevé · {stamp(p.observed_at)} (Paris)"
    if hasattr(p, "first"):
        end = getattr(p, "last", p.observed_at)
        subtitle += f"    /    {day(p.first)} – {day(end)}"
    sheets = []

    def sheet(title, sub=None, avatar=None):
        c = Canvas(title, name, sub or subtitle, collected, demo, avatar)
        sheets.append(c)
        return c

    if cmd in ("profil", "profil-complet"):
        full = cmd == "profil-complet"
        identity(sheet("Identité   1/5" if full else "Profil", f"{p.tag}    /    {p.club or NA}", p.avatar_id), p)
        if full:
            c = sheet("Suivi   2/5")
            for i, (key, title, color) in enumerate([("trophies", "Trophées", GOLD),
                                                      ("prestige", "Prestige", GREEN), ("elo", "ELO", "#acb4ff")]):
                c.chart(281+i*225, title, getattr(p.trend, key), color)
            c = sheet("Archives   3/5")
            result_tiles(c, p.results)
            if p.results:
                c.text(54, 469, f"Égalités   {p.results.draws}     /     Résultats inconnus   {p.results.unknown}",
                       29, 950, MUTED)
                c.text(54, 557, "MEILLEURS TAUX   /   10 DÉCISIVES MIN.", 25, 930, GOLD)
                highlights(c, p.top, 647)
            else:
                hint(c)
            breakdown(sheet("Détail   4/5"), p.top)
            detail(sheet("Équipe   5/5"), p)
    elif cmd == "progression":
        title = "Tout le suivi" if p.period == "all" else p.period + " jours"
        c = sheet(title)
        if p.trend.trophies or p.trend.elo or p.results:
            c.chart(282, "Trophées", p.trend.trophies)
            c.chart(503, "ELO", p.trend.elo, "#acb4ff")
            c.metrics(728, [("Gains", number(p.gains), GREEN), ("Pertes", number(p.losses), RED),
                            ("Parties", number(p.results.total) if p.results else NA),
                            ("Taux", rate(p.results) if p.results else NA, GOLD)], 133)
            c.text(54, 913, "Gains et pertes en trophées sur les parties renseignées", 25, 965, MUTED)
        else:
            hint(c)
    elif cmd == "stats":
        c = sheet("7 derniers jours")
        result_tiles(c, p.results)
        if p.results and p.results.total:
            c.text(54, 461, f"Égalités   {p.results.draws}    /    Résultats inconnus   {p.results.unknown}",
                   28, 960, MUTED)
            c.text(54, 543, "BRAWLERS À TROPHÉES", 25, 925, GOLD)
            for i, pick in enumerate(p.picks[:2]):
                c.row(611+i*78, pick.name, f"{pick.games} parties", pick.name)
            c.line(748)
            c.text(54, 790, "MODES À TROPHÉES", 25, 940, GOLD)
            for i, m in enumerate(p.modes[:2]):
                c.row(848+i*74, m.name, record(m.results), m.name)
        else:
            hint(c)
    elif cmd == "ranked":
        c = sheet("Classé")
        c.metrics(281, [("Dernier rang", p.rank or NA), ("ELO", number(p.elo), GOLD),
                        ("Évolution", number(p.elo_delta, True), delta_color(p.elo_delta))], 122)
        result_tiles(c, p.results, 422)
        if p.results:
            c.text(55, 604, f"Évolution depuis le {day(p.since)}   /   Tops dès 10 décisives", 24, 965, MUTED)
            highlights(c, p.top, 694)
        else:
            hint(c, 690)
    elif cmd == "brawlers":
        c = sheet("Brawlers")
        rows = leaders(p.fighters, query.sort)
        c.text(55, 307, "TOP BRAWLERS", 25, 459, MUTED)
        c.text(1024, 307, SORT[query.sort].upper(), 25, 489, GOLD, 750, "r")
        if not rows:
            hint(c)
        for i, (row, value) in enumerate(rows):
            y = 388+i*93
            c.box(52, y-40, 976, 81, "#2c2518" if i == 0 else "#191c22", 16)
            c.text(85, y, f"{i+1:02d}", 28, 65, GOLD)
            c.portrait(row.name, 160, y-34, 68)
            c.text(252, y, row.name, 33, 325)
            text = (f"{rate(row.results)}   /   {row.results.decisive} déc." if query.sort == "taux"
                    else number(value, query.sort == "progression"))
            c.text(994, y, text, 34, 399, GOLD if not i else WHITE, 800, "r")
        c.text(54, 934, "Taux classés dès 10 parties décisives" if query.sort == "taux" else
               "Données disponibles depuis le début du suivi", 24, 937, MUTED)
    elif cmd == "recap":
        end = p.monday + timedelta(days=6)
        c = sheet("Récap trophées", f"{p.tag}    /    {p.monday:%d/%m/%Y} – {end:%d/%m/%Y}")
        c.chart(283, "Trophées", p.trend.trophies, GOLD, 244)
        result_tiles(c, p.results, 552)
        c.row(758, "Variation", number(p.trophy_delta, True), color=delta_color(p.trophy_delta))
        c.row(836, "Série de victoires", number(p.streak))
        c.row(914, p.favorite or NA, "Brawler le plus joué", p.favorite, GOLD)
    elif cmd == "club":
        c = sheet("Club", subtitle+"    /    Activité sur 7 jours")
        c.metrics(284, [("Trophées", number(p.trophies), GOLD), ("Membres", number(p.members)),
                        ("Actifs", number(p.active))])
        c.row(489, "Seuil d’entrée", number(p.required))
        c.row(567, "Évolution sur 7 jours", number(p.delta_7d, True), color=delta_color(p.delta_7d))
        c.line(621)
        c.text(55, 676, "MEMBRES EN TÊTE   /   TROPHÉES", 25, 971, GOLD)
        for i, m in enumerate(p.leaders):
            c.row(752+i*78, f"{m.name or NA}   {m.tag}", number(m.trophies))
        if not p.leaders:
            c.row(751, "Aucun membre visible", NA)
    elif cmd == "classement":
        c = sheet("Classement", subtitle+f"    /    Page {page+1}    /    Trophées")
        ordered = sorted(p.members, key=lambda m: (m.trophies is None, -(m.trophies or 0), m.tag))
        if not ordered:
            c.row(510, "Aucun membre visible", NA)
        for i, m in enumerate(ordered[page*5:page*5+5]):
            y = 349+134*i
            c.box(52, y-57, 976, 114, "#312818" if not page and not i else "#191c22")
            c.text(82, y, f"{page*5+i+1:02d}", 43, 95, GOLD, 850)
            c.text(210, y-17, m.name or NA, 36, 471)
            c.text(210, y+24, m.tag, 24, 471, MUTED)
            c.text(989, y, number(m.trophies), 42, 290, GOLD if not i and not page else WHITE, 800, "r")
    elif compare:
        c = sheet("Comparaison", "Derniers profils observés    /    Totaux de carrière")
        for i, player in enumerate(p.players):
            x = 278+524*i
            c.text(x, 336, player.name or NA, 44, 454, GOLD, 850, "m")
            c.text(x, 394, player.tag, 26, 457, MUTED, 700, "m")
            c.text(x, 910, stamp(player.observed_at), 25, 437, MUTED, 650, "m")
        for i, (attr, title) in enumerate([("trophies", "Trophées"), ("record", "Record"),
                                            ("victories_3v3", "Victoires 3c3"), ("unlocked", "Brawlers"),
                                            ("prestige", "Prestige")]):
            y = 481+83*i
            c.box(52, y-35, 976, 70, PANEL, 14)
            c.text(540, y, title, 26, 264, MUTED, 650, "m")
            for j, player in enumerate(p.players):
                c.text(230+620*j, y, number(getattr(player, attr)), 35, 301, WHITE, 800, "m")
    return [sheet.png() for sheet in sheets]


class Renderer:
    def __init__(self, workers=2, timeout=5):
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="png")
        self.free = workers
        self.timeout = timeout

    async def create(self, query, data, page=0, demo=False):
        if not self.free:
            raise Saturated("Générateur occupé. Réessaie dans quelques secondes.")
        self.free -= 1
        loop = asyncio.get_running_loop()
        job = loop.run_in_executor(self.pool, render_cards, query, data, page, demo)

        def release(future):
            self.free += 1
            if not future.cancelled():
                future.exception()

        job.add_done_callback(release)
        try:
            # Aucun créneau n'est rendu avant la fin effective du travail.
            images = await asyncio.wait_for(asyncio.shield(job), timeout=self.timeout)
            if (len(images) > 5 or any(len(img) > MAX_IMAGE for img in images)
                    or sum(map(len, images)) > MAX_REPORT):
                raise ValueError
            return images
        except Exception:
            raise Failure("Génération du PNG impossible. Réessaie plus tard.") from None

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
