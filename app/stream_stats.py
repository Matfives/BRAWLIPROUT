"""Bilan borné d'un live, reconstruit depuis les clés uniques de l'archive."""
import json
from datetime import datetime, timezone

from app.battle_archive import RANKED_BATTLE_TYPES
from app.battle_stats import battle_outcome
from app.battle_types import is_trophy_battle
from app.game_images import player_icon, rank_info
from app.presentation import integer_or_none, prestige_level_total, text_or


def measures(raw):
    rank = text_or(raw.get("rankedRankName"), "")
    level = integer_or_none(raw.get("rankedRank"))
    if not rank and level is not None and level >= 0:
        rank = f"Rang {level}"
    label, emblem = rank_info(rank)
    return dict(name=text_or(raw.get("name"), ""), avatar=player_icon(raw),
                trophies=integer_or_none(raw.get("trophies")), prestige=prestige_level_total(raw),
                rank=label, emblem=emblem, elo=integer_or_none(raw.get("rankedElo")))


def matches(db, tag, start, now):
    def stamp(t):
        return "time:" + datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="microseconds")

    # La clé primaire (tag, time:...) déduplique et borne le parcours.
    for key, raw in db.execute("""SELECT battle_key,payload FROM battles
        WHERE player_tag=? AND battle_key>=? AND battle_key<? ORDER BY battle_key""",
                               (tag, stamp(start), stamp(now + 1))):
        item = json.loads(raw)
        battle = item.get("battle")
        if not isinstance(battle, dict):
            continue
        if battle.get("type") in RANKED_BATTLE_TYPES:
            mode = "ranked"
        elif is_trophy_battle(item):
            mode = "trophies"
        else:
            continue
        yield key, mode, battle_outcome(battle, item.get("event"))


def summarize(rows, mode, cursor, emit):
    stats = dict(games=0, wins=0, losses=0, draws=0, unknown=0, streak=0, best=0)
    for key, category, outcome in rows:
        if mode not in ("mixed", category):
            continue
        stats["games"] += 1
        field = {"victory": "wins", "defeat": "losses", "draw": "draws"}.get(outcome, "unknown")
        stats[field] += 1
        stats["streak"] = stats["streak"] + 1 if field == "wins" else 0
        stats["best"] = max(stats["best"], stats["streak"])
        if key > cursor and field in ("wins", "losses"):
            won = field == "wins"
            emit(mode, "win" if won else "loss", "Victoire" if won else "Défaite", field)
            if stats["streak"] >= 2:
                emit(mode, "streak", f"Série ×{stats['streak']}", "streak")
    decisive = stats["wins"] + stats["losses"]
    stats["rate"] = round(100 * stats["wins"] / decisive, 1) if decisive else None
    return stats


def display(state, model):
    category = "mixed" if model == "goal" else model
    return {**state.get("values", {}), **state.get(category, {})}


def update_stats(db, row, state, result, config, now):
    events = []

    def emit(mode, kind, text, field):
        if mode == config.get("model") and field in config.get("fields", []):
            state["seq"] += 1
            events.append(dict(id=state["seq"], kind=kind, text=text, field=field, mode=mode))

    model = config.get("model")
    metric = config.get("metric")
    before = display(state, model).get(metric)
    values = state.setdefault("values", {})
    initial = state.setdefault("initial", {})
    raw = result.profile or {}
    if raw:
        state["profileAt"] = now
    season = integer_or_none(raw.get("rankedSeasonId"))
    changed = season is not None and state.get("season", season) != season
    if changed:
        state["seasonChange"] = True
        for key in ("elo", "rank", "emblem", "eloGain"):
            values.pop(key, None)
    if season is not None:
        state["season"] = season
    for key, value in measures(raw).items():
        if value is None or value == "":
            continue
        old = values.get(key)
        values[key] = value
        if key in ("name", "avatar", "emblem"):
            continue
        if key not in initial:
            initial[key] = value
            if state.get("attempt") or now > row["started_at"] + 60:
                state.setdefault("late", []).append(key)
        if key == "rank":
            if not rank_info(value)[1]:
                values.pop("emblem", None)
            continue
        gain = {"trophies": "gain", "elo": "eloGain", "prestige": "prestigeGain"}[key]
        if key != "elo" or not state.get("seasonChange"):
            values[gain] = value - initial[key]
        if old is not None and value != old and key in ("trophies", "elo"):
            delta = value - old
            unit = "ELO" if key == "elo" else "trophées"
            field = key if key in config.get("fields", []) else gain
            emit(model, "win" if delta > 0 else "loss", f"{delta:+} {unit} entre relevés", field)

    if result.items is not None and not result.archive_error:
        rows = list(matches(db, row["player_tag"], row["started_at"], now))
        cursor = state.get("cursor", "")
        for category in ("trophies", "ranked", "mixed"):
            state[category] = summarize(rows, category, cursor, emit)
        if rows:
            state["cursor"] = rows[-1][0]
        if result.coverage_warning or result.inserted >= 25:
            state["gap"] = True

    after = display(state, model).get(metric)
    if (not (changed and metric == "elo") and "goal" in config.get("fields", [])
            and before is not None and after is not None):
        start, target = config["start"], config["target"]
        for level in (100, 75, 50, 25):
            if (before - start)*100 < level*(target - start) <= (after - start)*100:
                emit(model, "celebrate" if level == 100 else "milestone",
                     "Objectif atteint !" if level == 100 else f"Palier {level} %", "goal")
                break
    # Le numéro progresse même si plusieurs changements surviennent en un seul relevé.
    state["events"] = events[-8:]
    state["attempt"] = now
    if result.complete:
        state["success"] = now
        state.pop("error", None)
    else:
        state["error"] = result.profile_error or result.battles_error or "Archivage incomplet."
        state["partial"] = True
