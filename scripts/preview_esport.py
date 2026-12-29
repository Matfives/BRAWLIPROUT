"""Recette jetable. Depuis la racine, python -m scripts.preview_esport."""
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

def main():
    if Path(".env").exists():
        raise SystemExit("Utiliser un checkout sans .env")
    for key in list(os.environ):
        if key.startswith(("BRAWL_", "BSTRACKER_", "RESEND_", "DISCORD_")):
            del os.environ[key]


    def offline(event, args):
        if event == "socket.connect" and args[1] and isinstance(args[1], tuple) and args[1][0] not in ("127.0.0.1", "::1"):
            raise PermissionError("Recette hors ligne")


    sys.addaudithook(offline)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "site.sqlite3"
        os.environ.update(BRAWL_DB_PATH=str(path), BRAWL_ESPORT_BETA="0")
        from app import main, accounts, esport
        from app.account_pages import AccountSession
        from app.admin_access import set_admin
        from app.battle_archive import save_battles
        from app.collection import Collector, CollectionResult
        from app.sqlite_backup import verify_database
        from scripts.bench_esport import sample

        main.app.state.collector = Collector(path)
        password = "Soleil-Recette-42"
        sessions = {}
        for name in ("Nova", "CoachMax", "AdminSite", "Visiteur"):
            token = accounts.create_account(path, name, password)
            sessions[name] = AccountSession(accounts.read_account(path, token), token)
        set_admin(path, "AdminSite", enabled=True)

        def change(slug, action, **params):
            return esport.change(path, sessions["Nova"], slug, dict(action=action, **params))

        slug = change(None, "create", name="Éclipse").split("/")[-1]
        change(slug, "invite", username="CoachMax")
        esport.change(path, sessions["CoachMax"], None, dict(action="accept", invite="1", confirm="yes"))
        players = ["#AX7", "#KYO", "#LUX", "#MIO", "#RAY"]
        now = datetime.now(timezone.utc)
        for i, (name, tags) in enumerate([("Alpha", players), ("Espoirs", ["#P0", "#P1", "#P2"])], 1):
            change(slug, "create_roster", name=name)
            for j, tag in enumerate(tags):
                change(slug, "add", tag=tag, role="captain" if not j else "starter", roster=str(i))
                profile = dict(name=tag[1:].title(), tag=tag, trophies=28500+j*1275, rankedRank=10+j,
                               icon={"id": 28000000+j})
                main.app.state.collector._latest[tag] = CollectionResult(profile=profile, fetched_at=now)
        change(slug, "add", staff="Max", role="coach", roster="2")
        change(slug, "request", roster="1", member="1", confirm="yes")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE esport_members SET joined_at=strftime('%s','now')-26*86400")

        maps = [("gemGrab", "Hard Rock Mine", 15000007), ("brawlBall", "Backyard Bowl", 15000024),
                ("heist", "Bridge Too Far", 15000072), ("bounty", "Shooting Star", 15000005)]
        lineups = [("012", (0, 1, 2), 8), ("013", (4, 5, 6), 2), ("024", (7, 8, 9), 9),
                   ("012", (1, 0, 2), 7), ("123", (10, 11, 12), 1), ("134", (2, 4, 5), 5),
                   ("234", (13, 14, 15), 6), ("034", (16, 17, 18), 4)]
        journals = {tag: [] for tag in players + ["#P0", "#P1", "#P2"]}
        for i in range(430):
            group, ids, wins = lineups[i % 8]
            tags = [players[int(k)] for k in group]
            if i >= 400:
                tags = ["#P0", "#P1", "#P2"]
            if i % 53 == 0:
                ids = (20, 21, 22)
            mode, arena, ident = maps[(i + i//16) % 4]
            item = sample(0, now - timedelta(minutes=45 + i*90))
            item["event"] = dict(id=ident, mode=mode, map=arena)
            battle = item["battle"]
            battle["mode"] = mode
            if i % 11 == 0:
                battle["type"] = "teamRanked"
            battle["result"] = "victory" if (i//8) % 10 < wins else "defeat"
            if i % 37 == 0:
                battle["result"] = "draw"
            if i % 41 == 0:
                battle["result"] = None
            battle["teams"][0] = [dict(tag=t, brawler={"id": 16000000+k}) for t, k in zip(tags, ids)]
            for t in tags:
                journals[t].append(item)
        for j, tag in enumerate(players):
            for i in range(12):
                item = sample(0, now - timedelta(minutes=10 + i*64, seconds=j+1))
                item["battle"]["teams"][0][0]["tag"] = tag
                item["battle"]["result"] = "defeat" if j % 2 else "victory"
                journals[tag].append(item)
        for tag, items in journals.items():
            save_battles(path, tag, items)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("UPDATE battles SET archived_at=strftime('%s',battle_time)+300")
        verify_database(path, quarantine=True)
        uvicorn.run(main.app, host="127.0.0.1", port=18774, lifespan="off", access_log=False)


if __name__ == "__main__":
    main()
