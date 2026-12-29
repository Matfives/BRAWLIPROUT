"""Projections du même instantané autorisé. Aucun journal ni cache supplémentaire."""
from collections import defaultdict
from hashlib import blake2s
from urllib.parse import urlencode

from fastapi import HTTPException

from app.brawler_catalog import brawler_display_name
from app.esport_advice import PAGE_SIZE, volume, wilson
from app.esport_matches import FORMATS, results
from app.presentation import present_mode

LEVELS = {"exact": "Joueur + brawler", "picks": "Brawlers", "trio": "Joueurs"}
OUTCOMES = {"victory": "Victoire", "defeat": "Défaite", "draw": "Égalité", "unknown": "Inconnu"}


def fighter(ident):
    return brawler_display_name(ident, f"Brawler {ident}") if ident else "Non identifié"


def composition(match, level):
    if len(match.players) != 3 or FORMATS[match.mode][1] != 3:
        return ()
    if level == "trio":
        return tuple((tag, None) for tag in sorted(match.players))
    if len(match.picks) != 3 or {t for t, _ in match.picks} != set(match.players):
        return ()
    if level == "picks":
        return tuple((None, ident) for ident in sorted(i for _, i in match.picks))
    return tuple(sorted(match.picks))


def groups(rows, key):
    buckets = defaultdict(list)
    for row in rows:
        k = key(row)
        if k:
            buckets[k].append(row)
    return buckets


def ranked(buckets, limit):
    rows = []
    for key, items in buckets.items():
        score = results(items)
        low, high = wilson(score)
        rows.append(dict(key=key, score=score, low=low, high=high))
    rows.sort(key=lambda r: (-r["score"].total, r["key"]))
    enough = [r for r in rows if r["score"].decisive >= 10]
    # Les deux palmarès sont disjoints. Une seule victoire ne crée aucun record.
    best = sorted((r for r in enough if r["low"] > 50), key=lambda r: -r["low"])
    weak = sorted((r for r in enough if r["high"] < 50), key=lambda r: r["high"])
    return dict(best=best[:limit], weak=weak[:limit],
                frequent=[r for r in rows if r["score"].total >= 10][:limit], all=rows)


def trend(rows):
    n = len(rows)
    steps = min(8, n // 10)
    if steps < 2:
        return []
    ordered = rows[::-1]
    chunks = [ordered[i*n//steps:(i+1)*n//steps] for i in range(steps)]
    return [dict(start=block[0].when, end=block[-1].when, score=results(block)) for block in chunks]


def locations(rows):
    by_mode = groups(rows, lambda m: m.mode)
    by_map = groups(rows, lambda m: (m.mode, m.event_id))
    modes = sorted(((k, results(v)) for k, v in by_mode.items()),
                   key=lambda r: (-r[1].total, present_mode(r[0])))
    maps = []
    for (mode, ident), items in by_map.items():
        names = {m.arena for m in items if m.arena}
        name = next(iter(names)) if len(names) == 1 else "Carte non identifiée"
        maps.append(dict(mode=mode, ident=ident, name=name, score=results(items)))
    maps.sort(key=lambda r: (-r["score"].total, r["name"], r["mode"], r["ident"]))
    return modes, maps


def paginate(items, number):
    pages = max(1, (len(items)+PAGE_SIZE-1)//PAGE_SIZE)
    number = min(number, pages)
    return dict(rows=items[(number-1)*PAGE_SIZE:number*PAGE_SIZE], number=number, pages=pages)


def dashboard(matches, tags, current, filters, session, roles, personal):
    # Identifiants opaques limités à la session. Jamais de tag dans les URL.
    def code(key):
        return blake2s(repr(key).encode(), key=session.csrf_token.encode()[:32], digest_size=12).hexdigest()

    players = {code(t): t for t in sorted(tags)}
    player, mode, arena, level, focus = (filters[k] for k in ("player", "mode", "arena", "level", "focus"))
    if level not in LEVELS or (player and player not in players) or (mode and mode not in FORMATS):
        raise HTTPException(422, "Filtre expiré. Rouvre le Coach Center.")
    member = players.get(player)
    modes, maps = locations(matches)
    selected = [m for m in matches if (not member or member in m.players)
                and (not mode or m.mode == mode) and (not arena or m.event_id == arena)]
    buckets = groups(selected, lambda m: composition(m, level))
    ranks = ranked(buckets, 5)
    complete = sum(len(v) for v in buckets.values())
    chosen = None
    for row in ranks["all"]:
        row["code"] = code(row["key"])
        row["frequency"] = 100 * row["score"].total / complete
        if row["code"] == focus:
            chosen = row
    if focus:
        selected = buckets[chosen["key"]] if chosen else []
    visible_modes, visible_maps = locations(selected) if member or mode or arena or focus else (modes, maps)
    by_player = defaultdict(list)
    for match in selected:
        for tag in match.players:
            by_player[tag].append(match)
    people = []
    for tag in sorted(tags, key=lambda t: (t != member, t not in current, t)):
        items = by_player[tag]
        choices = groups(items, lambda m: dict(m.picks).get(tag))
        pool = ranked(choices, 3)
        top_modes, top_maps = locations(items)
        favorite = (top_modes[0][0], top_modes[0][1].total, top_maps[0]) if items else None
        people.append(dict(favorite=favorite, tag=tag, code=code(tag), role=roles.get(tag) if tag in current else None,
                           score=results(items), personal=personal[tag], pool=pool,
                           last=items[0].when if items else None, trend=trend(items)))
    return selected, dict(people=people, players=players, member=member, filters=filters,
                          modes=modes, maps=maps, visible_modes=visible_modes,
                          places=paginate(visible_maps, filters["places"]),
                          history_page=paginate(selected, filters["games"]),
                          people_page=paginate(people, filters["members"]),
                          focus_row=chosen, ranks=ranks, complete=complete, curve=trend(selected),
                          compositions=paginate(ranks["all"], filters["comps"]))


def links(period, kind, filters):
    def link(anchor="global", **params):
        values = {**filters, "period": period, "kind": kind}
        if params.keys() & {"period", "kind", "player", "level", "focus"}:
            values.update(focus="", games=1, members=1, places=1, comps=1)
        elif params.keys() & {"mode", "arena"}:
            values.update(games=1, members=1, places=1, comps=1)
        values.update(params)
        return "?" + urlencode({k: v for k, v in values.items() if v}) + ("#" + anchor if anchor else "")
    return link


def composition_tip(data):
    ranks = data["ranks"]
    if data["filters"]["focus"] or not ranks["all"] or data["filters"]["level"] != "exact":
        return
    if ranks["weak"]:
        row = ranks["weak"][0]
        title, action = "Revoir ce trio", "Regardez une défaite ensemble. Où pouviez-vous vous regrouper ?"
    elif ranks["best"]:
        row = ranks["best"][0]
        title, action = "Une réussite à confirmer", "Revoyez une victoire et répétez votre premier mouvement."
    else:
        row = ranks["all"][0]
        title, action = "À tester ensemble", "Rejouez cette composition pour mieux comprendre vos automatismes."
    score = row["score"]
    clear = (row["low"] > 50 or row["high"] < 50) and score.decisive >= 30 and not data["warnings"]
    confidence = ("Bonne" if score.decisive >= 100 else "Modérée") if clear else "Exploratoire"
    card = dict(category="Composition", title=title, action=action, lineup=row["key"],
                confidence=confidence, period=data["periods"][data["period"]], decisive=score.decisive,
                metric=f"{score.victories} victoires · {score.defeats} défaites",
                why=f"Cette composition apparaît dans {score.total} parties. Volume {volume(score.decisive).lower()}.",
                reference="Une victoire sur deux. Comparaison prudente avec la fourchette de Wilson.",
                limit="Les cartes et les adversaires peuvent varier.",
                link="&focus=" + row["code"] + "#historique")
    data["advice"].insert(0 if clear else 1, card)
