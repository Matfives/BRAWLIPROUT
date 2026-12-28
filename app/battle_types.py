"""Indices du journal permettant de reconnaître les parties à trophées."""

from app.api_values import as_dict, integer_or_none, text_or

SHOWDOWN_FORMATS = {"soloShowdown": "solo", "duoShowdown": "duo", "trioShowdown": "trio"}
TROPHY_MODES = {
    "gemGrab", "brawlBall", "bounty", "heist", "hotZone", "knockout", "wipeout",
    "showdown", *SHOWDOWN_FORMATS, "duels", "airHockey", "basketBrawl", "volleyBrawl",
    "hunters", "takedown", "loneStar", "payload", "siege", "trophyEscape", "paintBrawl", "brawlArena",
    "gemGrab5V5", "brawlBall5V5", "knockout5V5", "wipeout5V5",
}
NON_TROPHY_MODES = {"freePlay", "mapMaker", "training", "bigGame", "roboRumble", "bossFight"}


def trophy_battle_mode(battle: dict, event: dict) -> str:
    event_mode = text_or(event.get("mode"), "")
    battle_mode = text_or(battle.get("mode"), "")
    # Le type d’événement peut être plus précis que le mode du match (Hockey, Duels, formats Survivant).
    if event_mode in {"", "unknown"} or (event_mode == "showdown" and battle_mode in SHOWDOWN_FORMATS):
        event_mode = battle_mode
    return "duels" if event_mode == "tagTeam" else event_mode


def grouped_trophy_mode(battle: dict, event: dict) -> str:
    """Regrouper les formats pour l’affichage sans perdre le mode source du résultat."""
    mode = trophy_battle_mode(battle, event)
    return "showdown" if mode in SHOWDOWN_FORMATS else mode


def is_trophy_battle(item: dict) -> bool:
    battle, event = as_dict(item.get("battle")), as_dict(item.get("event"))
    # Le type générique ranked couvre les trophées et peut aussi désigner une partie sans enjeu.
    if battle.get("type") != "ranked":
        return False
    if any(text_or(section.get("mode"), "") in NON_TROPHY_MODES for section in (battle, event)):
        return False
    map_id = integer_or_none(event.get("id"))
    if map_id is not None and map_id <= 0:
        return False

    change = integer_or_none(battle.get("trophyChange"))
    if change is not None and change != 0:
        return True
    # Une valeur nulle ou absente exige aussi une carte du jeu identifiée et un mode compatible.
    return (
        map_id is not None and 15_000_000 <= map_id < 16_000_000
        and bool(text_or(event.get("map"), ""))
        and trophy_battle_mode(battle, event) in TROPHY_MODES
    )
