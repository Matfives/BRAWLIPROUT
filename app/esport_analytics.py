"""Coach Center privé, en lecture seule. Les agrégations ont lieu après fermeture de SQLite."""
import heapq
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timedelta, timezone
from itertools import combinations
from threading import BoundedSemaphore
from time import monotonic

from fastapi import HTTPException

from app.battle_stats import BattleResults
from app.battle_time import parse_battle_time
from app.brawler_catalog import brawler_display_name
from app.admin_access import admin_granted
from app.esport import NOT_FOUND, actor, organization, audit, transaction
from app.esport_advice import recommend, volume
from app.esport_history import history, players_at
from app.esport_matches import KINDS, REASONS, attribute, results
from app.esport_visual import dashboard
from app.presentation import present_mode
from app.sqlite_backup import open_read_only

PERIODS = {"7": "7 jours", "30": "30 jours", "90": "90 jours", "all": "Tout l’historique"}
MAX_ROWS = 6000
MAX_BYTES = 12 * 1024 * 1024
MAX_ITEM = 32768
MAX_INTERVALS = 128
MAX_RIVALS = 25000
SLOTS = BoundedSemaphore(2)
TOO_LARGE = "Historique trop volumineux. Essaie une période plus courte."


def _utc(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat(timespec="microseconds")


def _archive(db, intervals, since, now):
    if not intervals or not db.execute("SELECT 1 FROM sqlite_schema WHERE name='battles'").fetchone():
        return [], False, 0
    # L'index primaire (player_tag, battle_key) évite un tri de toute l'archive.
    # Fusionner les intervalles en ordre décroissant sans favoriser un membre.
    fields = {r[1] for r in db.execute("PRAGMA table_info(battles)")}
    archived = "archived_at" if "archived_at" in fields else "NULL"
    streams = []
    for span in intervals:
        start = _utc(max(span.start, since))
        end = _utc(span.end) if span.end is not None and span.end <= now else _utc(now) + "~"
        streams.append(db.execute(f"""
            SELECT substr(battle_key,6),player_tag,
                   CASE WHEN battle_key='time:'||battle_time AND length(CAST(payload AS BLOB))<=?
                        THEN CAST(payload AS BLOB) END, {archived}
            FROM battles WHERE player_tag=? AND battle_key>=? AND battle_key<?
            ORDER BY battle_key DESC LIMIT ?
        """, (MAX_ITEM, span.tag, "time:" + start, "time:" + end, MAX_ROWS + 1)))
    rows, size, partial = [], 0, False
    for row in heapq.merge(*streams, key=lambda x: x[0], reverse=True):
        size += len(row[2] or b"")
        if len(rows) >= MAX_ROWS or size > MAX_BYTES:
            partial = True
            # Une perspective contradictoire pourrait se trouver au-delà de la borne.
            while rows and rows[-1][0] == row[0]:
                rows.pop()
            break
        rows.append(tuple(row))
    # Les clés json: ne permettent pas de situer les lignes sur la période.
    undated = sum(bool(db.execute("""SELECT 1 FROM battles WHERE player_tag=?
                                    AND battle_key>='json:' AND battle_key<'json;' LIMIT 1""",
                                  (tag,)).fetchone()) for tag in {span.tag for span in intervals})
    return rows, partial, undated


def _rivals(db, roster_id, since, now):
    # Aucune identité d'organisation tierce ne sort du service.
    rivals = defaultdict(list)
    rows = db.execute("""
        SELECT m.player_tag,r.id,m.joined_at,m.left_at,r.archived_at,o.archived_at
        FROM esport_members m JOIN esport_rosters r ON m.roster_id=r.id
        JOIN esport_organizations o ON o.id=r.org_id
        WHERE r.id<>? AND m.player_tag IS NOT NULL AND m.joined_at<=?
          AND (m.left_at IS NULL OR m.left_at>?) AND (r.archived_at IS NULL OR r.archived_at>?)
          AND (o.archived_at IS NULL OR o.archived_at>?) AND o.owner_id IS NOT NULL LIMIT ?
    """, (roster_id, now, since, since, since, MAX_RIVALS + 1))
    for i, (tag, rid, start, *ends) in enumerate(rows):
        if i >= MAX_RIVALS:
            raise HTTPException(503, TOO_LARGE)
        rivals[tag].append((rid, start, min((v for v in ends if v is not None), default=None)))
    return rivals


def _scope(db, user, slug, roster_id, supervision):
    if not 0 < roster_id < 2**63:
        raise HTTPException(404, NOT_FOUND)
    if supervision:
        if not admin_granted(db, user):
            raise HTTPException(403, "Accès réservé.")
        org = db.execute("SELECT id,name FROM esport_organizations WHERE slug=? AND owner_id IS NOT NULL",
                         (slug,)).fetchone()
        if not org:
            raise HTTPException(404, NOT_FOUND)
    else:
        org, _, manager = organization(db, slug, user)
        if not manager:
            raise HTTPException(404, NOT_FOUND)
    roster = db.execute("SELECT name FROM esport_rosters WHERE org_id=? AND id=?",
                        (org["id"], roster_id)).fetchone()
    if not roster:
        raise HTTPException(404, NOT_FOUND)
    return org, roster


def _snapshot(path, session, slug, roster_id, since, now, supervision):
    if supervision:
        with transaction(path, session) as (db, user, stamp):
            org, _ = _scope(db, user, slug, roster_id, True)
            audit(db, user, org["id"], "admin_coach", stamp, roster_id)
    with closing(open_read_only(path)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=500")
        deadline = monotonic() + 1.5
        db.set_progress_handler(lambda: monotonic() > deadline, 5000)
        db.execute("BEGIN")
        user = actor(db, session, int(now))
        if not db.execute("SELECT 1 FROM sqlite_schema WHERE name='esport_organizations'").fetchone():
            raise HTTPException(404, NOT_FOUND)
        org, roster = _scope(db, user, slug, roster_id, supervision)
        try:
            intervals = list(history(db, org["id"], roster_id, since=since, until=now, limit=MAX_INTERVALS))
        except OverflowError:
            raise HTTPException(503, TOO_LARGE) from None
        rows, partial, undated = _archive(db, intervals, since, now)
        rivals = _rivals(db, roster_id, since, now) if rows else {}
        roles = dict(db.execute("""SELECT player_tag,role FROM esport_members
                                  WHERE roster_id=? AND left_at IS NULL AND player_tag IS NOT NULL LIMIT 50""",
                                (roster_id,)))
        return org["id"], org["name"], roster["name"], intervals, rows, partial, undated, rivals, roles


def _table(groups, label=str, keys=None):
    rows = [(label(key), results(items), key) for key, items in groups.items()]
    rows.sort(key=lambda row: (-row[1].total, row[0]))
    if keys is not None:
        keys.extend(row[2] for row in rows)
    return [(name, score) for name, score, _ in rows]


def _summary(matches, tags, current):
    modes, maps, players, pairs, picks = (defaultdict(list) for _ in range(5))
    trios, personal = defaultdict(list), defaultdict(list)
    active_days = Counter()
    for match in matches:
        modes[match.mode].append(match)
        maps[match.mode, match.event_id].append(match)
        active_days[match.when.date()] += 1
        for tag in match.players:
            players[tag].append(match)
        for duo in combinations(match.players, 2):
            pairs[duo].append(match)
        for trio in combinations(match.players, 3):
            trios[trio].append(match)
        for tag, brawler in match.picks:
            personal[tag, brawler].append(match)
            picks[brawler].append(match)
    for tag in tags:
        players.setdefault(tag, [])

    def arena(key):
        mode, ident = key
        names = {m.arena for m in maps[key] if m.arena}
        name = next(iter(names)) if len(names) == 1 else "Carte non identifiée"
        return f"{name} · {present_mode(mode)} · {ident}"

    player_rows = _table(players, lambda t: t + (" · Actuel" if t in current else " · Ancien"))
    pools, by_player = {}, []
    artwork = {i: [] for i in (0, 1, 4, 6)}
    for (tag, ident), items in sorted(personal.items(), key=lambda row: (row[0][0], -len(row[1]), row[0][1])):
        name = brawler_display_name(ident, f"Brawler {ident}")
        record = results(items)
        pool = pools.setdefault(tag, dict(ident=ident, name=name, top=record, index=len(by_player), count=0, total=0, decisive=0))
        pool["count"] += 1
        pool["total"] += record.total
        pool["decisive"] += record.decisive
        artwork[6].append(ident)
        by_player.append((f"{tag} · {name}", record))
    tables = [
        ("Modes", _table(modes, present_mode, artwork[0]), "parties"),
        ("Cartes", _table(maps, arena, artwork[1]), "parties"),
        ("Joueurs", player_rows, "participations"),
        ("Duos", _table(pairs, " + ".join), "parties par binôme"),
        ("Brawlers", _table(picks, lambda ident: brawler_display_name(ident, f"Brawler {ident}"), artwork[4]),
         "sélections documentées"),
        ("Trios", _table(trios, " + ".join), "parties par trio"),
        ("Par joueur", by_player, "choix de brawlers"),
    ]
    total = results(matches)
    # Deux blocs disjoints de même taille, classés du plus récent au plus ancien.
    half = len(matches) // 2
    recent = results(matches[:half])
    previous = results(matches[-half:]) if half else results([])
    delta = None
    if min(recent.decisive, previous.decisive) >= 10:
        delta = recent.winrate - previous.winrate
    notes = []
    for mode, record in tables[0][1]:
        if record.decisive >= 10 and (record.winrate < 40 or record.winrate > 60):
            notes.append((mode, record))
    return dict(total=total, pools=pools, current=current,
                artwork=artwork,
                blocks=[(block[-1].when, block[0].when, score) for block, score in
                        ((matches[-half:], previous), (matches[:half], recent)) if half],
                tables=tables, active_days=len(active_days),
                latest=matches[0].when if matches else None, recent=recent, previous=previous, delta=delta,
                notes=notes, selections=sum(len(m.picks) for m in matches),
                participations=sum(len(m.players) for m in matches),
                corroborated=sum(m.sources > 1 for m in matches))


def continuity(intervals, since, now, writes):
    """Trous visibles seulement quand deux membres au moins pouvaient jouer ensemble."""
    changes = Counter()
    for span in intervals:
        start = max(since, span.start)
        end = min(now, span.end if span.end is not None else now)
        if start < end:
            changes[start] += 1
            changes[end] -= 1
    gaps, active = [], 0
    last = since
    for stamp in sorted(set(changes) | {t for t in writes if since <= t <= now}):
        after = active + changes[stamp]
        if active >= 2 and (after < 2 or stamp in writes) and stamp - last >= 48*3600:
            gaps.append((datetime.fromtimestamp(last, timezone.utc), datetime.fromtimestamp(stamp, timezone.utc)))
        if active < 2 or stamp in writes:
            last = stamp
        active = after
    return gaps


def report(path, session, slug, roster_id, period="30", kind="trophy", *, supervision=False, filters=None):
    if period not in PERIODS or kind not in KINDS:
        raise HTTPException(422, "Période ou catégorie invalide.")
    if not SLOTS.acquire(blocking=False):
        raise HTTPException(503, "Deux analyses sont en cours. Réessaie dans un instant.")
    try:
        now = datetime.now(timezone.utc)
        since = (now - timedelta(days=int(period))).timestamp() if period != "all" else 0
        org_id, org, roster, intervals, rows, partial, undated, rivals, roles = _snapshot(
            path, session, slug, roster_id, since, now.timestamp(), supervision)
        personal = defaultdict(Counter)
        matches, excluded = attribute((r[:3] for r in rows), intervals, rivals, personal)
        tags = {span.tag for span in intervals}
        current = players_at(intervals, now.timestamp())
        counts = Counter(m.kind for m in matches)
        selected = [m for m in matches if m.kind == kind]
        visual = {}
        if filters is not None:
            selected, visual = dashboard(selected, tags, current, filters, session, roles,
                                         {t: BattleResults.from_counts(personal[kind, t]) for t in tags})
        summary = _summary(selected, tags, current)
        oldest = parse_battle_time(rows[-1][0]) if rows else None
        writes = {r[3] for r in rows if type(r[3]) is int and 0 < r[3] <= now.timestamp()}
        latest_write = max(writes, default=None)
        gaps = continuity(intervals, oldest.timestamp() if partial and oldest else since, now.timestamp(), writes)
        warnings = []
        if partial:
            warnings.append("Historique partiel.")
        if gaps and writes:
            warnings.append("Au moins 48 h sans nouvel enregistrement visible.")
        if rows and (not writes or any(r[3] not in writes for r in rows)):
            warnings.append("Certaines dates de collecte manquent.")
        if summary["total"].total and summary["corroborated"] * 2 < summary["total"].total:
            warnings.append("Moins de la moitié des parties sont confirmées par plusieurs journaux.")
        if excluded["ambiguous"]:
            warnings.append("Certaines parties sont impossibles à attribuer.")
        return dict(**visual, org_id=org_id, gaps=gaps if writes else [], warnings=warnings,
                    advice=recommend(summary, PERIODS[period], warnings), org_name=org, roster_name=roster,
                    period=period, periods=PERIODS, kinds=KINDS,
                    kind=kind, counts=counts, now=now, volume=volume, summary=summary,
                    archived=datetime.fromtimestamp(latest_write, timezone.utc) if latest_write else None,
                    observed=len(rows), supported=sum(m.sources for m in matches),
                    unique=len(matches), duplicates=sum(m.sources-1 for m in matches),
                    excluded=excluded, reasons=REASONS, rejected=sum(excluded.values())-excluded["ambiguous"],
                    partial=partial, undated=undated, eligible=len(tags),
                    observed_players=len({r[1] for r in rows}),
                    newest=parse_battle_time(rows[0][0]) if rows else None,
                    oldest=oldest)
    finally:
        SLOTS.release()
