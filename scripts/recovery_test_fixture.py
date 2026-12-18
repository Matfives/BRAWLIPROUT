"""Données fictives et comparaison SQLite exécutées dans les conteneurs de reprise."""

import hashlib
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from time import time

from app import accounts
from app.account_prestige_trophies import save_account_prestige_trophies
from app.battle_archive import save_battles
from app.email_verification import RegistrationEmailVerification
from app.prestige_goals import save_prestige_goal
from app.ranked_history import save_ranked_profile
from app.skin_collection import save_profile_skins, set_manual_skin
from app.sqlite_backup import SAVED_AUTH_TABLES, open_read_only, verify_database
from app.trophy_history import save_trophy_points


OLD_COOKIE = "T" * 43
REPLACEMENT_ADMIN = "SecoursBeta"
PRESERVED = {
    "comptes": "SELECT id, username, username_key FROM brawliprout_accounts",
    "parties": "SELECT * FROM battles",
    "classe": "SELECT * FROM ranked_profile_points",
    "trophees_compte": "SELECT * FROM account_trophy_points",
    "trophees_brawlers": "SELECT * FROM brawler_trophy_points",
    "trophees_prestige": "SELECT * FROM account_prestige_trophy_points_v2",
    "favoris": "SELECT * FROM brawliprout_favorites",
    "objectifs_personnels": "SELECT * FROM account_prestige_goals",
    "skins_declares": "SELECT * FROM account_skin_declarations",
    "skins_observes": "SELECT * FROM player_skins",
}
COLT = 16000001


def archive_profile(path, tag, change):
    profile = {"tag": tag, "trophies": 40000 + change, "brawlers": [
        {"id": COLT, "name": "COLT", "trophies": 300 + change, "prestigeLevel": 1, "skin": {"id": 29000069}},
    ]}
    save_ranked_profile(path, tag, {"rankedRankName": "Or I", "rankedElo": 3000 + change, "rankedSeasonId": 2},
                        datetime.now(timezone.utc))
    save_trophy_points(path, tag, profile)
    save_account_prestige_trophies(path, tag, profile, recorded_at=datetime.now(timezone.utc))
    save_profile_skins(path, tag, profile)


def seed(path, username, password, tag):
    session = accounts.authenticate(path, username, password)
    account = accounts.read_account(path, session)
    assert account.primary_tag == tag
    archive_profile(path, tag, 0)
    save_prestige_goal(path, tag, COLT, "Colt", 2, account_id=account.id, session_token=session)
    set_manual_skin(path, tag, 29000002, owned=True, account_id=account.id, session_token=session)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("INSERT INTO brawliprout_sessions (token_hash, account_id, expires_at) VALUES (?, ?, ?)",
                   (accounts._digest(OLD_COOKIE), account.id, int(time()) + 7200))
    assert accounts.read_account(path, OLD_COOKIE).id == account.id


def extend(path, tag):
    assert save_battles(path, tag, [{
        "battleTime": "20261208T114600.000Z", "event": {"mode": "brawlBall", "map": "Terrain récent de test"},
        "battle": {"type": "ranked", "result": "victory", "trophyChange": 8},
    }]) == 2, "Deux parties distinctes doivent figurer dans le lot récent."
    archive_profile(path, tag, 8)


def inventory(path):
    verify_database(path)
    with closing(open_read_only(path)) as db:
        preserved = {}
        for label, sql in PRESERVED.items():
            rows = sorted(json.dumps(row, ensure_ascii=True) for row in db.execute(sql))
            preserved[label] = {"nombre": len(rows), "sha256": hashlib.sha256("\n".join(rows).encode()).hexdigest()}
        assert all(item["nombre"] for item in preserved.values()), "Jeu de test incomplet."
        neutralized = {table.removeprefix("brawliprout_"): db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                       for table in (*SAVED_AUTH_TABLES, "brawliprout_admins")}
        for column in ("email", "primary_tag"):
            neutralized[column] = db.execute(f"SELECT COUNT({column}) FROM brawliprout_accounts").fetchone()[0]
        neutralized["passwords"] = db.execute(
            "SELECT COUNT(*) FROM brawliprout_accounts WHERE password_hash <> '!restauration-bloquee'"
        ).fetchone()[0]
        ids = db.execute("SELECT id, username FROM brawliprout_accounts ORDER BY id").fetchall()
        assert db.execute("PRAGMA foreign_key_check").fetchone() is None
    return {"conservees": preserved, "neutralisees": neutralized, "identifiants": ids}


def register_admin(path, password):
    class Mailbox:
        def send_code(self, _email, code):
            self.code = code

    mailbox = Mailbox()
    service = RegistrationEmailVerification(path, mailbox)
    user_context = accounts.new_token()
    ip = "192.0.2.3"
    request = service.request_code("secours-beta@example.net", context=user_context, ip=ip)
    assert service.complete_registration(request.token, mailbox.code, context=user_context, ip=ip,
                                         username=REPLACEMENT_ADMIN, password=password)


if __name__ == "__main__":
    operation, filename, username, password, tag = sys.argv[1:]
    path = Path(filename)
    assert not os.environ.get("BRAWL_API_TOKEN") and not os.environ.get("RESEND_API_KEY")
    if operation == "seed":
        seed(path, username, password, tag)
    elif operation == "extend":
        extend(path, tag)
    elif operation == "register-admin":
        register_admin(path, password)
    else:
        assert operation == "inventory"
        print(json.dumps(inventory(path), sort_keys=True))
