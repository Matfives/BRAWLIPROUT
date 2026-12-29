"""Recette enregistrée sur une base temporaire, liée uniquement à localhost."""

import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from app.map_center import cache_path, normalize, save_cache


def seed(db):
    now = int(datetime.now(timezone.utc).timestamp())

    def stamp(offset):
        return datetime.fromtimestamp(now + offset, timezone.utc).isoformat()

    rows = [dict(startTime=stamp(start), endTime=stamp(end), slotId=slot,
                 event=dict(id=key, mode=mode, map=name))
            for slot, key, mode, name, start, end in [
                (1, 15000007, "gemGrab", "Hard Rock Mine", -3600, 3600),
                (2, 15000024, "brawlBall", "Backyard Bowl", -3500, 7100),
                (3, 15000367, "knockout", "Goldarm Gulch", -3400, 9300),
                (4, 15000053, "heist", "Hot Potato", -3300, 9800),
                (5, 15000005, "bounty", "Shooting Star", 3600, 7200),
                (1, 15000007, "gemGrab", "Hard Rock Mine", -14400, -7200)]]
    save_cache(cache_path(db), dict(rows=normalize(rows), updated=now, retry=now + 900))


def configure(folder):
    db = Path(folder) / "fixture.sqlite3"
    os.environ.update(BRAWL_DB_PATH=str(db), BRAWL_API_TOKEN="", BRAWL_PLAYER_TAG="",
                      BRAWL_MAP_CENTER_AUTO_ENABLED="0", BRAWL_ESPORT_BETA="0", BRAWL_UMAMI_ENABLED="0",
                      BRAWL_PUBLIC_REDIRECTS="0", BRAWL_SECURE_COOKIES="0")
    return db


if __name__ == "__main__":
    import uvicorn

    with TemporaryDirectory() as folder:
        db = configure(folder)
        seed(db)
        print("Recette fictive sur http://127.0.0.1:8765/map-center", flush=True)
        uvicorn.run("app.main:app", host="127.0.0.1", port=8765, lifespan="off")
