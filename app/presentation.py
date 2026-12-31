"""Conversion des réponses API en données d'affichage tolérantes aux champs absents."""

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.api_values import as_dict, integer_or_none, text_or
from app.battle_participants import player_brawler_groups
from app.battle_stats import battle_outcome
from app.battle_time import parse_battle_time
from app.battle_types import SHOWDOWN_FORMATS, trophy_battle_mode
from app.brawler_catalog import brawler_display_name, brawler_name_key, catalog_names
from app.trophy_history import BrawlerProgress

PARIS = ZoneInfo("Europe/Paris")
MODES = {
    "gemGrab": "Razzia de gemmes",
    "brawlBall": "Brawl Ball",
    "bounty": "Prime",
    "heist": "Braquage",
    "hotZone": "Zone réservée",
    "knockout": "Hors-jeu",
    "wipeout": "Élimination",
    "soloShowdown": "Survivant solo (Showdown)",
    "duoShowdown": "Survivant duo (Showdown)",
    "trioShowdown": "Survivant trio (Showdown)",
    "showdown": "Survivant (Showdown)",
    "duels": "Duels",
    "basketBrawl": "Basket Brawl",
    "volleyBrawl": "Volley Brawl",
    "bigGame": "Mégabrawl",
    "roboRumble": "Robots à gogo",
    "bossFight": "Combat de boss",
    "hunters": "Chasseurs",
    "takedown": "Chasse au boss",
    "loneStar": "Star solitaire",
    "payload": "Convoi",
    "siege": "Siège",
    "trophyEscape": "Évasion de trophées",
    "paintBrawl": "Brawl peinture",
    "unknown": "Mode inconnu",
}
RESULTS = {
    "victory": ("Victoire", "victory"),
    "defeat": ("Défaite", "defeat"),
    "draw": ("Égalité", "draw"),
}
BRAWLER_SORT_OPTIONS = {
    "trophies": "Trophées actuels",
    "prestige": "Prestige",
    "current_streak": "Série actuelle",
    "record_streak": "Record de série",
    "progression": "Progression récente",
}


def format_number(value: int) -> str:
    return f"{value:,}".replace(",", "\u202f")


def format_percent(value: float) -> str:
    return f"{value:.1f}".removesuffix(".0").replace(".", ",") + " %"


def present_battle_brawlers(battle: dict, player_tag: str) -> list[dict]:
    for group in player_brawler_groups(battle, player_tag):
        picks = [
            {"id": integer_or_none(brawler.get("id")), "name": text_or(brawler.get("name"), "")}
            for brawler in group
        ]
        if any(pick["id"] is not None or pick["name"] for pick in picks):
            return picks
    return [{"id": None, "name": ""}]


def battle_mode(battle: dict, event: dict) -> str:
    return text_or(battle.get("mode"), text_or(event.get("mode"), ""))


def present_mode(mode: str) -> str:
    return MODES.get(mode) or (
        re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", mode).capitalize() if mode else "Mode non renseigné"
    )


def present_profile(data: dict) -> dict:
    trophies = integer_or_none(data.get("trophies"))
    return {
        "name": text_or(data.get("name"), "Pseudo non renseigné"),
        "tag": text_or(data.get("tag"), "Tag non renseigné"),
        "trophies": format_number(trophies) if trophies is not None else "Non renseigné",
    }


def prestige_level_total(profile: dict | None) -> int | None:
    brawlers = as_dict(profile).get("brawlers")
    if not isinstance(brawlers, list):
        return None

    total = 0
    for brawler in brawlers:
        level = integer_or_none(as_dict(brawler).get("prestigeLevel"))
        if level is None or level < 0:
            return None
        total += level
    return total


def present_brawlers(
    profile: dict,
    *,
    query: str = "",
    sort: str = "trophies",
    progress_by_id: dict[int, BrawlerProgress] | None = None,
) -> list[dict]:
    entries = profile.get("brawlers")
    if not isinstance(entries, list):
        return []

    search = brawler_name_key(query)
    progress_by_id = progress_by_id or {}
    brawlers = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        brawler_id = integer_or_none(entry.get("id"))
        name = text_or(entry.get("name"), "")
        if search:
            aliases = (name, brawler_display_name(brawler_id, name), *catalog_names(brawler_id))
            if not any(search in brawler_name_key(alias) for alias in aliases):
                continue
        brawlers.append({
            "id": brawler_id,
            "name": name or "—",
            "trophies": integer_or_none(entry.get("trophies")),
            "prestige": integer_or_none(entry.get("prestigeLevel")),
            "current_streak": integer_or_none(entry.get("currentWinStreak")),
            "record_streak": integer_or_none(entry.get("maxWinStreak")),
            "progression": progress_by_id.get(brawler_id) if brawler_id is not None else None,
        })

    def sort_key(brawler):
        value = brawler[sort]
        if sort == "progression" and value is not None:
            value = value.delta
        # Une valeur inconnue vient après les valeurs connues, y compris zéro.
        return value is None, -value if value is not None else 0, brawler_name_key(
            brawler_display_name(brawler["id"], brawler["name"])
        )

    return sorted(brawlers, key=sort_key)


def present_trophy_progress(delta: int, started_at: datetime, only_baseline: bool, *, public: bool = False) -> str:
    if only_baseline and started_at.astimezone(PARIS).date() == datetime.now(PARIS).date():
        return "Premier relevé aujourd’hui" if public else "Suivi commencé aujourd’hui"
    signed_delta = format_number(delta)
    if delta > 0:
        signed_delta = f"+{signed_delta}"
    unit = "trophée" if abs(delta) == 1 else "trophées"
    baseline = "le premier relevé" if public else "le début du suivi"
    return f"{signed_delta} {unit} depuis {baseline}"


def present_battles(items: list, player_tag: str, *, limit: int = 5, show_rank: bool = True, zone=PARIS) -> list[dict]:
    # Les dates absentes restent à la fin, dans l'ordre de réception de l'API.
    dated_items = [(as_dict(item), parse_battle_time(as_dict(item).get("battleTime"))) for item in items]
    dated_items.sort(
        key=lambda item: item[1] or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    battles = []
    for item, date in dated_items[:limit]:
        battle = as_dict(item.get("battle"))
        event = as_dict(item.get("event"))
        mode = trophy_battle_mode(battle, event)
        showdown = mode in SHOWDOWN_FORMATS
        if not showdown:
            mode = battle_mode(battle, event)
        outcome = battle_outcome(battle, event)
        result, result_kind = RESULTS.get(outcome, ("Résultat non renseigné", "unknown"))
        rank = integer_or_none(battle.get("rank"))
        if show_rank and rank is not None and rank > 0:
            place = f"{rank}{'re' if rank == 1 else 'e'} place"
            if not showdown:
                result, result_kind = place, "rank"
            elif outcome != "unknown":
                result = f"{result} · {place}"
        change = integer_or_none(battle.get("trophyChange"))
        battles.append({
            "datetime": date.astimezone(zone).isoformat() if date else None,
            "date": date.astimezone(zone).strftime("%d/%m/%Y") if date else "Date non renseignée",
            "time": date.astimezone(zone).strftime("%H:%M") if date else None,
            "mode": present_mode(mode),
            "map": text_or(event.get("map"), "Carte non renseignée"),
            "brawlers": present_battle_brawlers(battle, player_tag),
            "result": result,
            "result_kind": result_kind,
            "trophy_change": f"{change:+d}" if change is not None else "Non fournie",
            "trophy_change_is_match": mode == "duels" and change is not None,
            "trophy_kind": "positive" if change is not None and change > 0 else (
                "negative" if change is not None and change < 0 else "neutral"
            ),
        })
    return battles
