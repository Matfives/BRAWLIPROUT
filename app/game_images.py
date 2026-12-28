"""Identités de jeu publiques issues des profils et compositions déjà collectés."""

import json
import re
import sqlite3
from contextlib import closing

from app.config import withdrawn, ConfigurationError, normalize_tag
from app.presentation import as_dict
from app.sqlite_backup import open_read_only

CDN = "https://cdn.brawlify.com"
LEAGUES = {
    "Bronze": "Bronze", "Silver": "Argent", "Gold": "Or", "Diamond": "Diamant",
    "Mythic": "Mythique", "Legendary": "Légendaire", "Masters": "Maîtres", "Pro": "Pro",
}
DIVISIONS = ("I", "II", "III")
ROLES = {"president": "Président", "vicePresident": "Vice-président", "senior": "Aîné", "member": "Membre"}


def rank_info(raw):
    name = (raw or "").strip()
    numeric = re.fullmatch(r"Rang ([0-9]{1,2})", name)
    if numeric and 1 <= int(numeric[1]) <= 22:
        level = int(numeric[1]) - 1
        league = list(LEAGUES)[level // 3]
        division = DIVISIONS[level % 3] if level < 21 else ""
    else:
        parts = name.replace("_", " ").casefold().split()
        if not parts:
            return "", ""
        league = next((key for key, fr in LEAGUES.items()
                       if parts[0] in (key.casefold(), fr.casefold())), None)
        if not league or len(parts) > 2:
            return name, ""
        division = parts[1].upper() if len(parts) == 2 else ""
        if division in ("1", "2", "3"):
            division = DIVISIONS[int(division)-1]
        if division and division not in DIVISIONS:
            return name, ""
    return f"{LEAGUES[league]} {division}".strip(), f"{CDN}/ranked/regular/{league}.png"


def game_image(folder, ident):
    if type(ident) is int and ident > 0:
        return f"{CDN}/{folder}/regular/{ident}.png"
    return ""


def player_icon(profile):
    return game_image("profile-icons", as_dict(profile.get("icon")).get("id"))


def cached_club_tag(request, tag):
    """Destination du lien de club, uniquement depuis un profil déjà en mémoire."""
    snapshot = request.app.state.collector.latest(tag)
    club = as_dict(as_dict(snapshot.profile).get("club")) if snapshot else {}
    raw = club.get("tag")
    if not isinstance(raw, str):
        return None
    try:
        key = normalize_tag(raw)
    except ConfigurationError:
        return None
    return key if 3 <= len(key) <= 16 else None


def cached_icon(request, tag):
    collector = request.app.state.collector
    snapshot = collector.latest(tag)
    return player_icon(snapshot.profile if snapshot and snapshot.profile else {}) or member_icon(collector, tag)


def member_icon(collector, tag):
    if withdrawn(tag):
        return None
    return game_image("profile-icons", collector.clubs.member_icons.get(tag))


def profile_club(collector, profile, tag):
    club = profile.get("club")
    if club == {}:
        return {}
    if not isinstance(club, dict) or not club.get("name") or not isinstance(club.get("tag"), str):
        return None
    try:
        key = normalize_tag(club["tag"])
    except ConfigurationError:
        return None
    if not 3 <= len(key) <= 16:
        return None
    cached = collector.clubs.cache.get(key)
    data = cached[1][0] if cached else {}
    if not data and collector.archive_path.is_file():
        try:
            with closing(open_read_only(collector.archive_path)) as db:
                row = db.execute("SELECT payload FROM club_snapshots WHERE tag=? ORDER BY observed DESC LIMIT 1",
                                 (key,)).fetchone()
                if row:
                    data = json.loads(row[0])
        except (sqlite3.Error, ValueError):
            pass
    member = next((m for m in data.get("members", []) if m["tag"] == tag), {})
    role = club.get("role") or member.get("role")
    return dict(name=club["name"], tag=key, role=ROLES.get(role),
                badge=game_image("club-badges", club.get("badgeId") or data.get("badgeId")))
