"""Participants et sélections de brawlers dans le journal Brawl Stars."""

from collections.abc import Iterator

from app.config import ConfigurationError, normalize_tag


def _participant_tag(player: object) -> str | None:
    tag = player.get("tag") if isinstance(player, dict) else None
    if isinstance(tag, str):
        try:
            return normalize_tag(tag)
        except ConfigurationError:
            pass
    return None


def player_teammates(battle: dict, player_tag: str) -> dict[str, str]:
    """Renvoie les tags et les noms de l’équipe qui contient le tag suivi."""
    teams = battle.get("teams")
    if not isinstance(teams, list):
        return {}
    own_team: dict[str, str] | None = None
    for team in teams:
        if not isinstance(team, list):
            continue
        members: dict[str, str] = {}
        for player in team:
            tag = _participant_tag(player)
            if tag is not None:
                name = player.get("name")
                members[tag] = members.get(tag) or (name.strip() if isinstance(name, str) else "")
        if player_tag in members:
            if own_team is not None:
                return {}  # Le tag suivi apparaît dans plusieurs équipes.
            own_team = members
    if own_team is None:
        return {}
    del own_team[player_tag]
    return own_team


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
        if _participant_tag(player) != player_tag:
            continue
        brawlers = player.get("brawlers")
        if isinstance(brawlers, list):
            yield [brawler for brawler in brawlers if isinstance(brawler, dict)]
        brawler = player.get("brawler")
        if isinstance(brawler, dict):
            yield [brawler]
