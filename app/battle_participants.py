"""Sélections de brawlers du joueur dans un objet du journal Brawl Stars."""

from collections.abc import Iterator

from app.config import ConfigurationError, normalize_tag


def player_brawler_groups(battle: dict, player_tag: str) -> Iterator[list[dict]]:
    """Duels, solo et équipes, dans l'ordre utilisé pour afficher le journal."""
    candidates = []
    if isinstance(battle.get("players"), list):
        candidates.extend(battle["players"])
    if isinstance(battle.get("teams"), list):
        for team in battle["teams"]:
            if isinstance(team, list):
                candidates.extend(team)
    candidates.append(battle.get("starPlayer"))

    for player in candidates:
        if not isinstance(player, dict) or not isinstance(player.get("tag"), str):
            continue
        try:
            candidate_tag = normalize_tag(player["tag"])
        except ConfigurationError:
            continue
        if candidate_tag != player_tag:
            continue
        brawlers = player.get("brawlers")
        if isinstance(brawlers, list):
            yield [brawler for brawler in brawlers if isinstance(brawler, dict)]
        brawler = player.get("brawler")
        if isinstance(brawler, dict):
            yield [brawler]
