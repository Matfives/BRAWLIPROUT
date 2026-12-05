"""Lecture des horodatages du journal Brawl Stars."""

from datetime import datetime, timezone


def parse_battle_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    # Format officiel : 20261205T142530.000Z. Accepte aussi une date ISO avec fuseau.
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if date.tzinfo is None:
            return None
        return date.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
