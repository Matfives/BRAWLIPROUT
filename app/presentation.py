"""Conversion des réponses API en données d'affichage tolérantes aux champs absents."""

import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.config import ConfigurationError, normalize_tag

PARIS = ZoneInfo("Europe/Paris")
MODES = {
    "gemGrab": "Razzia de gemmes",
    "brawlBall": "Brawlball",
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


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def text_or(value, fallback: str) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def integer_or_none(value) -> int | None:
    return value if type(value) is int else None


def format_number(value: int) -> str:
    return f"{value:,}".replace(",", "\u202f")


def parse_battle_time(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    # Format officiel : 20261205T142530.000Z. Accepte aussi une date ISO avec fuseau.
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            return None
        return date.astimezone(timezone.utc)
    except ValueError:
        return None


def find_brawler(battle: dict, player_tag: str) -> str:
    candidates = []
    if isinstance(battle.get("players"), list):
        candidates.extend(battle["players"])
    if isinstance(battle.get("teams"), list):
        for team in battle["teams"]:
            if isinstance(team, list):
                candidates.extend(team)
    candidates.append(battle.get("starPlayer"))

    for candidate in candidates:
        player = as_dict(candidate)
        try:
            candidate_tag = normalize_tag(text_or(player.get("tag"), ""))
        except ConfigurationError:
            continue
        if candidate_tag != player_tag:
            continue
        # En Duels, plusieurs brawlers peuvent être fournis pour le même joueur.
        brawlers = player.get("brawlers")
        if isinstance(brawlers, list):
            names = [
                name for brawler in brawlers
                if (name := text_or(as_dict(brawler).get("name"), ""))
            ]
            if names:
                return " / ".join(names)
        name = text_or(as_dict(player.get("brawler")).get("name"), "")
        if name:
            return name
    return "Brawler non renseigné"


def present_profile(data: dict) -> dict:
    trophies = integer_or_none(data.get("trophies"))
    return {
        "name": text_or(data.get("name"), "Pseudo non renseigné"),
        "tag": text_or(data.get("tag"), "Tag non renseigné"),
        "trophies": format_number(trophies) if trophies is not None else "Non renseigné",
    }


def present_battles(items: list, player_tag: str) -> list[dict]:
    # Les dates absentes restent à la fin, dans l'ordre de réception de l'API.
    dated_items = [(as_dict(item), parse_battle_time(as_dict(item).get("battleTime"))) for item in items]
    dated_items.sort(
        key=lambda item: item[1] or datetime.min.replace(tzinfo=timezone.utc),
        reverse=True,
    )
    battles = []
    for item, date in dated_items[:5]:
        battle = as_dict(item.get("battle"))
        event = as_dict(item.get("event"))
        mode = text_or(battle.get("mode"), text_or(event.get("mode"), ""))
        mode_label = MODES.get(mode) or (
            re.sub(r"(?<=[a-z])(?=[A-Z0-9])", " ", mode).capitalize()
            if mode else "Mode non renseigné"
        )
        rank = integer_or_none(battle.get("rank"))
        if rank is not None and rank > 0:
            result, result_kind = f"{rank}{'re' if rank == 1 else 'e'} place", "rank"
        else:
            result, result_kind = RESULTS.get(
                text_or(battle.get("result"), ""), ("Résultat non renseigné", "unknown")
            )
        change = integer_or_none(battle.get("trophyChange"))
        battles.append({
            "datetime": date.astimezone(PARIS).isoformat() if date else None,
            "date": date.astimezone(PARIS).strftime("%d/%m/%Y") if date else "Date non renseignée",
            "time": date.astimezone(PARIS).strftime("%H:%M") if date else None,
            "mode": mode_label,
            "map": text_or(event.get("map"), "Carte non renseignée"),
            "brawler": find_brawler(battle, player_tag),
            "result": result,
            "result_kind": result_kind,
            "trophy_change": f"{change:+d}" if change is not None else "Non fournie",
            "trophy_kind": "positive" if change is not None and change > 0 else (
                "negative" if change is not None and change < 0 else "neutral"
            ),
        })
    return battles
