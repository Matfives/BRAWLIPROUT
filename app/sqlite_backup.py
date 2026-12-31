"""Copie cohérente vers un nouveau fichier SQLite, pour sauvegarder ou restaurer."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


class InvalidBackup(ValueError):
    pass


# Les autres tables, dont celles des trophées, des objectifs et des skins,
# sont créées à la première utilisation de leurs fonctionnalités.
REQUIRED_COLUMNS = {
    "brawliprout_accounts": {"id", "username", "username_key", "password_hash", "primary_tag", "primary_name"},
    "brawliprout_sessions": {"token_hash", "account_id", "expires_at"},
    "brawliprout_favorites": {"account_id", "player_tag", "player_name"},
    "battles": {"player_tag", "battle_key", "battle_time", "payload"},
}
# Définitions communes à la création et à la validation autonome sur l’hôte.
SESSION_SCHEMA = """CREATE TABLE stream_sessions (
 id INTEGER PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 player_tag TEXT NOT NULL,
 started_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL CHECK(expires_at > started_at AND expires_at <= started_at + 28800),
 ended_at INTEGER,
 reason TEXT,
 active INTEGER UNIQUE CHECK(active IS NULL OR active = 1),
 state_json TEXT NOT NULL,
 CHECK((active IS 1 AND ended_at IS NULL AND reason IS NULL) OR (active IS NULL AND ended_at IS NOT NULL AND ended_at BETWEEN started_at AND expires_at AND reason IS NOT NULL AND reason IN ('stop','expired','reset','interrupted','revoked','restored')))
)"""
SESSION_INDEX = "CREATE INDEX stream_history ON stream_sessions(account_id, id DESC)"


STREAM_OBJECTS = {
    "stream_sessions": """CREATE TABLE stream_sessions (
 id INTEGER PRIMARY KEY,
 account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 player_tag TEXT NOT NULL,
 started_at INTEGER NOT NULL,
 expires_at INTEGER NOT NULL CHECK(expires_at > started_at AND expires_at <= started_at + 28800),
 ended_at INTEGER,
 reason TEXT,
 active INTEGER CHECK(active IS NULL OR active = 1),
 state_json TEXT NOT NULL,
 CHECK((active IS 1 AND ended_at IS NULL AND reason IS NULL) OR (active IS NULL AND ended_at IS NOT NULL AND ended_at BETWEEN started_at AND expires_at AND reason IS NOT NULL AND reason IN ('stop','expired','reset','interrupted','revoked','restored')))
)""",
    "stream_history": """CREATE INDEX stream_history ON stream_sessions(account_id, id DESC)""",
    "stream_active_account": """CREATE UNIQUE INDEX stream_active_account ON stream_sessions(account_id) WHERE active=1""",
    "stream_active_tag": """CREATE UNIQUE INDEX stream_active_tag ON stream_sessions(player_tag) WHERE active=1""",
    "stream_tag_time": """CREATE INDEX stream_tag_time ON stream_sessions(player_tag, started_at)""",
    "stream_settings": """CREATE TABLE stream_settings (
 id INTEGER PRIMARY KEY CHECK(id=1),
 mode TEXT NOT NULL DEFAULT 'admin' CHECK(mode IN ('off','admin','beta','verified')),
 capacity INTEGER NOT NULL DEFAULT 10 CHECK(capacity BETWEEN 1 AND 50),
 hours INTEGER NOT NULL DEFAULT 8 CHECK(hours IN (2,4,6,8)),
 interval_s INTEGER NOT NULL DEFAULT 60 CHECK(interval_s IN (60,90,120)),
 salt BLOB NOT NULL CHECK(length(salt)=32)
)""",
    "stream_access": """CREATE TABLE stream_access (
 account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 beta INTEGER NOT NULL DEFAULT 0 CHECK(beta IN (0,1)),
 suspended INTEGER NOT NULL DEFAULT 0 CHECK(suspended IN (0,1))
)""",
    "stream_quota": """CREATE TABLE stream_quota (
 identity_hash BLOB NOT NULL CHECK(length(identity_hash)=32),
 started_at INTEGER NOT NULL,
 ended_at INTEGER NOT NULL CHECK(ended_at BETWEEN started_at AND started_at+28800)
)""",
    "stream_quota_end": """CREATE INDEX stream_quota_end ON stream_quota(ended_at)""",
}
LEGACY_STREAM = {"stream_sessions": SESSION_SCHEMA, "stream_history": SESSION_INDEX}


def stream_version(db):
    markers = ",".join("?" for _ in STREAM_OBJECTS)
    actual = {name: (sql or "").split() for name, sql in db.execute(
        f"SELECT name,sql FROM sqlite_schema WHERE name COLLATE NOCASE IN ({markers})", tuple(STREAM_OBJECTS))}
    if not actual:
        return 0
    for version, expected in ((2, LEGACY_STREAM), (3, STREAM_OBJECTS)):
        if actual == {k: v.split() for k, v in expected.items()}:
            if version == 3 and db.execute("SELECT COUNT(*) FROM stream_settings WHERE id=1").fetchone()[0] != 1:
                raise InvalidBackup("Paramètres Streaming absents.")
            return version
    raise InvalidBackup("Schéma des sessions de streaming incompatible.")


def interrupt_stream(db, reason, account=None):
    if db.execute("SELECT 1 FROM sqlite_schema WHERE name='stream_sessions'").fetchone():
        db.execute("""UPDATE stream_sessions SET active=NULL, reason=?,
                      ended_at=max(started_at,min(expires_at,CAST(strftime('%s','now') AS INTEGER)))
                      WHERE active=1 AND (? IS NULL OR account_id=?)""", (reason, account, account))


STREAM_SCHEMA = """
    CREATE TABLE stream_overlays (
        account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        player_tag TEXT NOT NULL, config_json TEXT NOT NULL, token_hash TEXT UNIQUE
    )"""
CLUB_SCHEMA = {
    "club_preferences": """
        CREATE TABLE club_preferences (
            account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
            tag TEXT NOT NULL, name TEXT NOT NULL,
            favorite INTEGER NOT NULL CHECK(favorite IN (0,1)),
            tracking INTEGER NOT NULL CHECK(tracking IN (0,1)),
            PRIMARY KEY(account_id, tag)
        ) WITHOUT ROWID""",
    "club_snapshots": """
        CREATE TABLE club_snapshots (
            tag TEXT NOT NULL, observed TEXT NOT NULL, payload TEXT NOT NULL,
            PRIMARY KEY(tag, observed)
        ) WITHOUT ROWID""",
}


CLUB_RANK_SCHEMA = {
    "club_rank_runs": """CREATE TABLE club_rank_runs (
        zone TEXT NOT NULL, stamp INTEGER NOT NULL, state TEXT NOT NULL,
        PRIMARY KEY(zone, stamp)
    ) WITHOUT ROWID""",
    "club_rank_points": """CREATE TABLE club_rank_points (
        tag TEXT NOT NULL, zone TEXT NOT NULL, stamp INTEGER NOT NULL,
        rank INTEGER NOT NULL, trophies INTEGER NOT NULL,
        PRIMARY KEY(tag, zone, stamp)
    ) WITHOUT ROWID""",
}


def verify_club_rank_schema(db: sqlite3.Connection) -> bool:
    """Les deux tables apparaissent ensemble dans une transaction, ou sont absentes."""
    objects = db.execute("""
        SELECT name, type, sql FROM main.sqlite_schema
        WHERE name COLLATE NOCASE IN (?, ?)
    """, tuple(CLUB_RANK_SCHEMA)).fetchall()
    if not objects:
        return False
    if len(objects) != len(CLUB_RANK_SCHEMA) or {row[0] for row in objects} != CLUB_RANK_SCHEMA.keys():
        raise InvalidBackup("Schéma des classements de clubs incomplet ou incompatible.")
    for name, kind, sql in objects:
        if kind != "table" or not sql or sql.split() != CLUB_RANK_SCHEMA[name].split():
            raise InvalidBackup("Schéma des classements de clubs incompatible.")
    return True


RETENTION_TABLES = {
    "retention_accounts": """CREATE TABLE retention_accounts (
 account_id INTEGER PRIMARY KEY REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
 activity_at INTEGER NOT NULL,
 notice_key TEXT UNIQUE,
 notified_at INTEGER,
 CHECK(notified_at IS NULL OR notice_key IS NOT NULL)
)""",
    "retention_players": """CREATE TABLE retention_players (
 player_tag TEXT PRIMARY KEY NOT NULL,
 stopped_at INTEGER
)""",
}


def retention_installed(db: sqlite3.Connection) -> bool:
    found = {name: (sql or "").split() for name, sql in db.execute(
        "SELECT name,sql FROM sqlite_schema WHERE name COLLATE NOCASE IN (?,?)", tuple(RETENTION_TABLES))}
    if not found:
        return False
    if found != {name: sql.split() for name, sql in RETENTION_TABLES.items()}:
        raise InvalidBackup("Schéma de conservation incomplet ou modifié.")
    return True


# Conserver ces définitions dans le module autonome installé sur l’hôte de sauvegarde.
ESPORT_TABLES = {
    "esport_organizations": """CREATE TABLE esport_organizations (
        id INTEGER PRIMARY KEY,
        slug TEXT NOT NULL UNIQUE,
        owner_id INTEGER REFERENCES brawliprout_accounts(id) ON DELETE SET NULL,
        name TEXT NOT NULL, description TEXT NOT NULL, region TEXT NOT NULL, links TEXT NOT NULL,
        visibility TEXT NOT NULL CHECK(visibility IN ('public','private')),
        created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL, archived_at INTEGER
    )""",
    "esport_admins": """CREATE TABLE esport_admins (
        org_id INTEGER NOT NULL REFERENCES esport_organizations(id) ON DELETE CASCADE,
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        PRIMARY KEY(org_id, account_id)
    )""",
    "esport_invites": """CREATE TABLE esport_invites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        org_id INTEGER NOT NULL REFERENCES esport_organizations(id) ON DELETE CASCADE,
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL, accepted_at INTEGER, revoked_at INTEGER,
        CHECK(accepted_at IS NULL OR revoked_at IS NULL)
    )""",
    "esport_rosters": """CREATE TABLE esport_rosters (
        id INTEGER PRIMARY KEY,
        org_id INTEGER NOT NULL REFERENCES esport_organizations(id) ON DELETE CASCADE,
        name TEXT NOT NULL, description TEXT NOT NULL, category TEXT NOT NULL,
        visibility TEXT NOT NULL CHECK(visibility IN ('public','private')),
        created_at INTEGER NOT NULL, archived_at INTEGER,
        UNIQUE(org_id, name COLLATE NOCASE)
    )""",
    "esport_members": """CREATE TABLE esport_members (
        id INTEGER PRIMARY KEY,
        roster_id INTEGER NOT NULL REFERENCES esport_rosters(id) ON DELETE CASCADE,
        player_tag TEXT, staff_name TEXT, staff_key TEXT,
        role TEXT NOT NULL CHECK(role IN ('captain','starter','substitute','coach')),
        joined_at INTEGER NOT NULL, left_at INTEGER, requested_at INTEGER,
        CHECK((player_tag IS NOT NULL AND staff_name IS NULL AND staff_key IS NULL)
           OR (player_tag IS NULL AND staff_name IS NOT NULL AND staff_key IS NOT NULL
               AND role='coach' AND requested_at IS NULL))
    )""",
    "esport_audit": """CREATE TABLE esport_audit (
        id INTEGER PRIMARY KEY,
        actor_id INTEGER REFERENCES brawliprout_accounts(id) ON DELETE SET NULL,
        org_id INTEGER REFERENCES esport_organizations(id) ON DELETE SET NULL,
        event TEXT NOT NULL, happened_at INTEGER NOT NULL, target_id INTEGER
    )""",
}
ESPORT_INDEXES = {
    "esport_owner": "CREATE INDEX esport_owner ON esport_organizations(owner_id)",
    "esport_manager": "CREATE INDEX esport_manager ON esport_admins(account_id)",
    "esport_invitee": "CREATE INDEX esport_invitee ON esport_invites(account_id, expires_at)",
    "esport_pending": """CREATE UNIQUE INDEX esport_pending ON esport_invites(org_id,account_id)
                         WHERE accepted_at IS NULL AND revoked_at IS NULL""",
    "esport_player": """CREATE UNIQUE INDEX esport_player ON esport_members(roster_id,player_tag)
                        WHERE left_at IS NULL""",
    "esport_staff": """CREATE UNIQUE INDEX esport_staff ON esport_members(roster_id,staff_key)
                       WHERE left_at IS NULL""",
    "esport_tag": "CREATE INDEX esport_tag ON esport_members(player_tag, left_at)",
    "esport_log": "CREATE INDEX esport_log ON esport_audit(org_id, happened_at)",
}


# Extension facultative de V1.3, autonome pour les outils de reprise sur l’hôte.
COACH_TABLES = {
    "coach_roles": """CREATE TABLE coach_roles (
        audit_id INTEGER PRIMARY KEY REFERENCES esport_audit(id) ON DELETE CASCADE,
        member_id INTEGER NOT NULL REFERENCES esport_members(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('captain','starter','substitute','coach'))
    )""",
    "coach_admissions": """CREATE TABLE coach_admissions (
        member_id INTEGER PRIMARY KEY REFERENCES esport_members(id) ON DELETE CASCADE,
        state TEXT NOT NULL CHECK(state IN ('approved','denied','suspended')),
        revision INTEGER NOT NULL CHECK(revision>0), updated_at INTEGER NOT NULL
    )""",
}
COACH_INDEXES = {
    "coach_role_member": "CREATE INDEX coach_role_member ON coach_roles(member_id,audit_id)",
    "coach_member_events": """CREATE INDEX coach_member_events ON esport_audit(target_id,id)
                              WHERE event IN ('add','role')""",
    "coach_decisions": "CREATE INDEX coach_decisions ON coach_admissions(state,member_id)",
}


def verify_coach(db):
    expected = COACH_TABLES | COACH_INDEXES
    found = {name: (sql or "").split() for name, sql in db.execute(
        "SELECT name,sql FROM sqlite_schema WHERE lower(name) GLOB 'coach_*'")}
    if found and (not verify_esport(db) or found != {name: sql.split() for name, sql in expected.items()}):
        raise InvalidBackup("Schéma Coach Center incomplet ou incompatible.")
    return bool(found)


def verify_esport(db):
    expected = ESPORT_TABLES | ESPORT_INDEXES
    found = {name: (sql or "").split() for name, sql in db.execute(
        "SELECT name,sql FROM sqlite_schema WHERE lower(name) GLOB 'esport_*'")}
    if found and found != {name: sql.split() for name, sql in expected.items()}:
        raise InvalidBackup("Schéma Esport incomplet ou incompatible.")
    return bool(found)


def verify_optional_tables(db: sqlite3.Connection) -> None:
    verify_esport(db)
    verify_coach(db)
    retention_installed(db)
    stream_version(db)
    overlay = db.execute("SELECT sql FROM sqlite_schema WHERE name='stream_overlays' COLLATE NOCASE").fetchone()
    if overlay and (not overlay[0] or overlay[0].split() != STREAM_SCHEMA.split()):
        raise InvalidBackup("Schéma des overlays incompatible.")
    verify_club_rank_schema(db)
    for name, sql in CLUB_SCHEMA.items():
        row = db.execute("SELECT sql FROM sqlite_schema WHERE name=? COLLATE NOCASE", (name,)).fetchone()
        if row and (not row[0] or row[0].split() != sql.split()):
            raise InvalidBackup("Schéma de club incompatible.")


APPLICATION_TABLES = CLUB_RANK_SCHEMA.keys() | COACH_TABLES.keys() | ESPORT_TABLES.keys() | RETENTION_TABLES.keys() | CLUB_SCHEMA.keys() | REQUIRED_COLUMNS.keys() | {
    "stream_sessions", "stream_access", "stream_settings", "stream_quota", "stream_overlays", "ranked_profile_points", "account_trophy_points", "brawler_trophy_points", "account_prestige_trophy_points",
    "account_prestige_trophy_points_v2", "prestige_goals", "account_prestige_goals",
    "player_skins", "account_skin_declarations", "brawliprout_admins", "brawliprout_attempt_limits",
    "brawliprout_account_email_changes", "brawliprout_account_deletions", "brawliprout_email_verifications",
    "brawliprout_email_rate_events", "brawliprout_email_delivery_backoff",
}
SQLITE_TABLES = {"sqlite_schema", "sqlite_sequence", "sqlite_stat1", "sqlite_stat4"}
RETIRE_DELETION_CODE = """
    CREATE TRIGGER IF NOT EXISTS brawliprout_account_deletions_retire_code
    AFTER DELETE ON brawliprout_account_deletions
    BEGIN
        UPDATE brawliprout_email_verifications SET state = 'retired'
        WHERE context_hash = OLD.context_hash AND purpose = 'account_deletion';
    END
"""
SAVED_AUTH_TABLES = (
    "brawliprout_account_deletions", "brawliprout_account_email_changes",
    "brawliprout_email_verifications", "brawliprout_sessions",
)


def open_read_only(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


ROTATION_SCHEMA = (
    """CREATE TABLE occurrence(
        id INTEGER PRIMARY KEY, slot INTEGER, event_id INTEGER, mode TEXT NOT NULL,
        mode_id INTEGER, name TEXT NOT NULL, season TEXT,
        start TEXT NOT NULL, end TEXT NOT NULL, first_seen INTEGER NOT NULL,
        last_seen INTEGER NOT NULL, source TEXT NOT NULL,
        CHECK(start < end AND first_seen <= last_seen))""",
    "CREATE INDEX lane ON occurrence(slot,mode,event_id,start)",
    "CREATE INDEX lane_end ON occurrence(slot,mode,event_id,end)",
    """CREATE TABLE revision(
        occurrence_id INTEGER NOT NULL REFERENCES occurrence(id),
        observed INTEGER NOT NULL, old_start TEXT NOT NULL, old_end TEXT NOT NULL,
        PRIMARY KEY(occurrence_id,observed))""",
    """CREATE TABLE coverage(
        first_seen INTEGER PRIMARY KEY, last_seen INTEGER NOT NULL,
        batches INTEGER NOT NULL, CHECK(first_seen <= last_seen AND batches>0))""",
)


def check_rotation_schema(db):
    objects = {row[0] for row in db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL")}
    if db.execute("PRAGMA user_version").fetchone()[0] != 1 or objects != set(ROTATION_SCHEMA):
        raise InvalidBackup("Schéma des rotations incompatible.")


def verify_rotations(path):
    with closing(open_read_only(path)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        check_rotation_schema(db)
        if (db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or db.execute("PRAGMA foreign_key_check").fetchone() is not None
                or not db.execute("SELECT 1 FROM occurrence LIMIT 1").fetchone()):
            raise InvalidBackup("Historique des rotations vide ou invalide.")


def backup_database(source: Path, destination: Path) -> None:
    if destination.exists():
        raise FileExistsError(destination)

    with closing(open_read_only(source)) as live_db:
        with TemporaryDirectory(dir=destination.parent) as temp_dir:
            snapshot = Path(temp_dir) / "snapshot.sqlite3"
            snapshot.touch(mode=0o600)
            with closing(sqlite3.connect(snapshot)) as backup:
                live_db.backup(backup, pages=256)
                backup.execute("PRAGMA journal_mode = DELETE")

            # Publie le fichier complet sans écraser une sauvegarde créée entre-temps.
            destination.hardlink_to(snapshot)


def verify_ranked_schema(db: sqlite3.Connection) -> None:
    """Table facultative, y compris après restauration d’une archive antérieure à Classé V2."""
    table = db.execute("PRAGMA main.table_list('ranked_profile_points')").fetchone()
    if table is None:
        return
    # Nom, type, NOT NULL, défaut, position dans la clé primaire et colonne cachée.
    expected = [
        ("player_tag", "TEXT", 1, None, 1, 0),
        ("recorded_at", "TEXT", 1, None, 2, 0),
        ("last_seen", "TEXT", 1, None, 0, 0),
        ("rank_name", "TEXT", 1, None, 0, 0),
        ("elo", "INTEGER", 0, None, 0, 0),
        ("season", "INTEGER", 0, None, 0, 0),
    ]
    columns = [row[1:] for row in db.execute("PRAGMA main.table_xinfo(ranked_profile_points)")]
    foreign_key = db.execute("PRAGMA main.foreign_key_list(ranked_profile_points)").fetchone()
    _, name, kind, _, without_rowid, _ = table
    if (name != "ranked_profile_points" or kind != "table" or not without_rowid
            or foreign_key is not None or columns != expected):
        raise InvalidBackup("Le schéma des relevés Classé est incompatible.")


def verify_quarantine_schema(db: sqlite3.Connection) -> None:
    if db.execute("PRAGMA user_version").fetchone() != (0,):
        raise InvalidBackup("La version du schéma SQLite est incompatible avec cette version du dépôt.")
    for schema, table, kind, *_ in db.execute("PRAGMA table_list"):
        if schema != "main":
            continue
        if kind != "table" or table not in APPLICATION_TABLES | SQLITE_TABLES:
            raise InvalidBackup("Le schéma de reprise contient une table ou une vue non reconnue.")
        if table in APPLICATION_TABLES and any(row[-1] for row in db.execute(f"PRAGMA table_xinfo({table})")):
            raise InvalidBackup("Le schéma de reprise contient une colonne générée ou masquée.")
    verify_ranked_schema(db)
    verify_optional_tables(db)
    known_trigger = " ".join(RETIRE_DELETION_CODE.replace(" IF NOT EXISTS", "", 1).split())
    for (definition,) in db.execute("SELECT sql FROM sqlite_schema WHERE type = 'trigger'"):
        if not isinstance(definition, str) or " ".join(definition.split()) != known_trigger:
            raise InvalidBackup("Le schéma de reprise contient un déclencheur non reconnu.")


def verify_database(path: Path, *, quarantine: bool = False) -> None:
    """Exige un instantané Brawliprout exploitable, sans renvoyer ses données."""
    try:
        with closing(open_read_only(path)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("BEGIN")
            if quarantine:
                verify_quarantine_schema(db)
            else:
                verify_ranked_schema(db)
                verify_optional_tables(db)
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise InvalidBackup("Le contrôle d’intégrité SQLite a échoué.")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise InvalidBackup("Des relations SQLite sont incohérentes.")
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            if not REQUIRED_COLUMNS.keys() <= tables:
                raise InvalidBackup("Des tables Brawliprout sont manquantes.")
            for table, required in REQUIRED_COLUMNS.items():
                columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
                if not required <= columns:
                    raise InvalidBackup("Le schéma attendu de Brawliprout est incomplet.")
            if not any(db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
                       for table in ("brawliprout_accounts", "battles")):
                raise InvalidBackup("La base Brawliprout ne contient ni compte ni partie.")
    except sqlite3.Error:
        raise InvalidBackup("La base SQLite est absente ou illisible.") from None


def prepare_restored_database(path: Path, *, quarantine: bool = False) -> None:
    """Neutralise les accès issus de la sauvegarde sur une copie de travail."""
    verify_database(path, quarantine=quarantine)
    try:
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("PRAGMA trusted_schema = OFF")
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            tables = {name for (name,) in db.execute("SELECT name FROM sqlite_schema WHERE type = 'table'")}
            interrupt_stream(db, "restored")
            if "coach_admissions" in tables:
                # Ne jamais réactiver une autorisation à partir d'une copie ancienne.
                if quarantine:
                    db.execute("DELETE FROM coach_admissions")
                else:
                    db.execute("""UPDATE coach_admissions SET state='suspended', revision=revision+1,
                                  updated_at=CAST(strftime('%s','now') AS INTEGER) WHERE state='approved'""")
            if "esport_invites" in tables:
                db.execute("""UPDATE esport_invites SET revoked_at=CAST(strftime('%s','now') AS INTEGER)
                              WHERE accepted_at IS NULL AND revoked_at IS NULL""")
                if quarantine:
                    db.execute("DELETE FROM esport_admins")
                    db.execute("UPDATE esport_organizations SET visibility='private', owner_id=NULL")
                    db.execute("UPDATE esport_members SET requested_at=NULL")
            if "stream_quota" in tables:
                db.execute("DELETE FROM stream_quota WHERE ended_at<=CAST(strftime('%s','now') AS INTEGER)-86400")
            # Une ancienne sauvegarde pourrait réactiver une URL révoquée depuis.
            if "stream_overlays" in tables:
                db.execute("UPDATE stream_overlays SET token_hash=NULL")
            for table in SAVED_AUTH_TABLES:
                if table in tables:
                    db.execute(f"DELETE FROM {table}")
            # Une copie ancienne ne peut pas prouver l'absence de reconnexion ou de reprise du suivi.
            for table in RETENTION_TABLES.keys() & tables:
                db.execute(f"DELETE FROM {table}")
            if quarantine:
                columns = {row[1] for row in db.execute("PRAGMA table_info(brawliprout_accounts)")}
                assignments = ["password_hash = ?"]
                assignments.extend(f"{name} = NULL" for name in (
                    "email_verified_at", "email", "email_key", "primary_tag", "primary_name",
                ) if name in columns)
                db.execute(f"UPDATE brawliprout_accounts SET {', '.join(assignments)}", ("!restauration-bloquee",))
                if "club_preferences" in tables:
                    db.execute("UPDATE club_preferences SET tracking=0")
                if "brawliprout_admins" in tables:
                    db.execute("DELETE FROM brawliprout_admins")
                db.commit()
                db.execute("VACUUM")
    except sqlite3.Error:
        raise InvalidBackup("La neutralisation des accès restaurés a échoué.") from None
    verify_database(path, quarantine=quarantine)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        backup_database(args.source, args.destination)
    except FileExistsError:
        parser.exit(1, f"Le fichier de destination {args.destination} existe déjà.\n")
    except (OSError, sqlite3.Error) as error:
        parser.exit(1, f"Impossible de copier la base SQLite ({error}).\n")


if __name__ == "__main__":
    main()
