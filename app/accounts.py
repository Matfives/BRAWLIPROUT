"""Comptes Brawliprout et sessions dans la base locale."""

import hmac
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from functools import cache
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from time import time
from unicodedata import normalize

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.config import ConfigurationError, normalize_tag, withdrawn

SESSION_SECONDS = 7 * 24 * 60 * 60
ACTIVITY_INTERVAL_SECONDS = 5 * 60
ATTEMPT_WINDOW_SECONDS = 15 * 60
PASSWORD_MIN, PASSWORD_MAX = 12, 128
PASSWORDS = PasswordHasher()  # Argon2id, profil RFC 9106 faible mémoire.
SCHEMA = """
    CREATE TABLE IF NOT EXISTS brawliprout_accounts (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL,
        username_key TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        primary_tag TEXT,
        primary_name TEXT,
        created_at INTEGER
    );
    CREATE TABLE IF NOT EXISTS brawliprout_sessions (
        token_hash TEXT PRIMARY KEY NOT NULL,
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        expires_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS brawliprout_sessions_expiry ON brawliprout_sessions(expires_at);
    CREATE TABLE IF NOT EXISTS brawliprout_attempt_limits (
        subject TEXT PRIMARY KEY NOT NULL,
        attempts INTEGER NOT NULL,
        expires_at INTEGER NOT NULL
    );
    CREATE INDEX IF NOT EXISTS brawliprout_attempts_expiry ON brawliprout_attempt_limits(expires_at);
    CREATE TABLE IF NOT EXISTS brawliprout_favorites (
        account_id INTEGER NOT NULL REFERENCES brawliprout_accounts(id) ON DELETE CASCADE,
        player_tag TEXT NOT NULL,
        player_name TEXT NOT NULL,
        PRIMARY KEY (account_id, player_tag)
    );
"""
_SESSION_DEVICE_COLUMNS = (
    ("public_id", "TEXT"),
    ("created_at", "INTEGER"),
    ("last_activity_at", "INTEGER"),
    ("browser", "TEXT"),
    ("operating_system", "TEXT"),
    ("device_type", "TEXT"),
)


class AccountError(ValueError):
    pass


class AccountScopeExpired(AccountError):
    pass


@dataclass(frozen=True)
class Account:
    id: int
    username: str
    primary_tag: str | None
    primary_name: str | None

    def visible(self):
        return Account(self.id, self.username, None, None) if withdrawn(self.primary_tag) else self


@dataclass(frozen=True)
class FavoritePlayer:
    tag: str
    name: str


@dataclass(frozen=True)
class SessionDevice:
    browser: str | None = None
    operating_system: str | None = None
    device_type: str | None = None


@dataclass(frozen=True)
class ConnectedDevice:
    public_id: str
    created_at: int | None
    last_activity_at: int | None
    browser: str | None
    operating_system: str | None
    device_type: str | None
    is_current: bool


def session_device(user_agent: str) -> SessionDevice:
    """Ne conserve que les catégories indicatives détectées à la connexion."""
    agent = user_agent[:1024].lower()
    browser = next((name for tokens, name in (
        (("edg/", "edge/", "edga/", "edgios/"), "Edge"),
        (("firefox/", "fxios/"), "Firefox"),
        (("chrome/", "chromium/", "crios/"), "Chrome"),
        (("safari/",), "Safari"),
    ) if any(token in agent for token in tokens)), None)
    if "ipad" in agent or ("macintosh" in agent and "mobile/" in agent):
        return SessionDevice(browser, "iOS", "tablet")
    if "iphone" in agent or "ipod" in agent:
        return SessionDevice(browser, "iOS", "phone")
    if "android" in agent:
        return SessionDevice(browser, "Android", "phone" if "mobile" in agent else "tablet")
    system = next((name for token, name in (
        ("windows", "Windows"), ("mac os", "macOS"), ("linux", "Linux"),
    ) if token in agent), None)
    return SessionDevice(browser, system, "desktop" if system else None)


def new_token() -> str:
    return token_urlsafe(32)


def valid_token(token: str) -> bool:
    return re.fullmatch(r"[a-zA-Z0-9_-]{43}", token) is not None


def _digest(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def _username(value: str) -> str:
    return normalize("NFKC", value).strip()


def _session_devices_ready(connection: sqlite3.Connection) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type = 'index' AND name = 'brawliprout_sessions_public_id'",
    ).fetchone() is not None


def _migrate_session_devices(connection: sqlite3.Connection) -> None:
    # Une version antérieure peut avoir ajouté des sessions après la migration.
    if _session_devices_ready(connection) and connection.execute(
        "SELECT 1 FROM brawliprout_sessions WHERE public_id IS NULL LIMIT 1",
    ).fetchone() is None:
        return
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if not _session_devices_ready(connection):
            columns = {row[1] for row in connection.execute("PRAGMA table_info(brawliprout_sessions)")}
            for column, definition in _SESSION_DEVICE_COLUMNS:
                if column not in columns:
                    connection.execute(f"ALTER TABLE brawliprout_sessions ADD COLUMN {column} {definition}")
            connection.execute("CREATE UNIQUE INDEX brawliprout_sessions_public_id ON brawliprout_sessions(public_id)")
        history = connection.execute("SELECT token_hash FROM brawliprout_sessions WHERE public_id IS NULL").fetchall()
        connection.executemany(
            "UPDATE brawliprout_sessions SET public_id = ? WHERE token_hash = ?",
            ((token_urlsafe(16), token_hash) for (token_hash,) in history),
        )


@contextmanager
def _write_accounts(path: Path, *, timeout: float = 5.0):
    with closing(sqlite3.connect(path, timeout=timeout)) as connection, connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        _migrate_session_devices(connection)
        yield connection


def _read_accounts(path: Path):
    return closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True))


def reserve_attempt(path: Path, ip: str, *, username: str | None = None) -> int:
    """Réserve une tentative avant le hachage. Renvoie le délai de reprise, ou zéro."""
    if username is None:
        limits = {f"inscription:ip:{ip}": 10}
    else:
        limits = {f"connexion:ip:{ip}": 20, f"connexion:pseudo:{_username(username).casefold()}": 5}
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        return _reserve_attempts(connection, limits, int(time()))


def _reserve_attempts(connection: sqlite3.Connection, limits: dict[str, int], now: int) -> int:
    subjects = {_digest(subject): limit for subject, limit in limits.items()}
    connection.execute("DELETE FROM brawliprout_attempt_limits WHERE expires_at <= ?", (now,))
    retry_after = 0
    for subject, limit in subjects.items():
        row = connection.execute(
            "SELECT attempts, expires_at FROM brawliprout_attempt_limits WHERE subject = ?", (subject,),
        ).fetchone()
        if row is not None and row[0] >= limit:
            retry_after = max(retry_after, row[1] - now)
    if retry_after:
        return retry_after
    connection.executemany(
        """
        INSERT INTO brawliprout_attempt_limits (subject, attempts, expires_at) VALUES (?, 1, ?)
        ON CONFLICT(subject) DO UPDATE SET attempts = attempts + 1
        """,
        ((subject, now + ATTEMPT_WINDOW_SECONDS) for subject in subjects),
    )
    return 0


def _add_session(connection: sqlite3.Connection, account_id: int, device: SessionDevice | None = None) -> str:
    token = new_token()
    now = int(time())
    from app.retention_state import activity
    activity(connection, account_id, now)
    device = device or SessionDevice()
    connection.execute("DELETE FROM brawliprout_sessions WHERE expires_at <= ?", (now,))
    connection.execute(
        """
        INSERT INTO brawliprout_sessions
            (token_hash, account_id, expires_at, public_id, created_at, last_activity_at, browser, operating_system, device_type)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (_digest(token), account_id, now + SESSION_SECONDS, token_urlsafe(16), now, now,
         device.browser, device.operating_system, device.device_type),
    )
    return token


def _rotate_session(connection: sqlite3.Connection, account_id: int, device: SessionDevice | None = None) -> str:
    connection.execute("DELETE FROM brawliprout_sessions WHERE account_id = ?", (account_id,))
    return _add_session(connection, account_id, device)


def validate_registration(username: str, password: str) -> str:
    username = _username(username)
    if not re.fullmatch(r"[\w.-]{3,32}", username):
        raise AccountError("Choisis un pseudo de 3 à 32 caractères parmi les lettres, chiffres, points, tirets et tirets bas.")
    validate_password(password)
    return username


def validate_password(password: str) -> None:
    if not PASSWORD_MIN <= len(password) <= PASSWORD_MAX:
        raise AccountError(f"Choisis un mot de passe de {PASSWORD_MIN} à {PASSWORD_MAX} caractères.")


def create_account(path: Path, username: str, password: str) -> str:
    username = validate_registration(username, password)
    password_hash = PASSWORDS.hash(password)
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        ensure_account_created_at(connection)
        created = connection.execute(
            """
            INSERT INTO brawliprout_accounts (username, username_key, password_hash, created_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(username_key) DO NOTHING
            """,
            (username, username.casefold(), password_hash, int(time())),
        )
        if not created.rowcount:
            raise AccountError("Ce pseudo est déjà utilisé.")
        return _add_session(connection, created.lastrowid)


def ensure_account_created_at(connection: sqlite3.Connection) -> None:
    """À appeler dans une transaction d’écriture, sans dater les anciens comptes."""
    if "created_at" not in {row[1] for row in connection.execute("PRAGMA table_info(brawliprout_accounts)")}:
        connection.execute("ALTER TABLE brawliprout_accounts ADD COLUMN created_at INTEGER")


@cache
def _dummy_hash() -> str:
    return PASSWORDS.hash(new_token())


def authenticate(path: Path, username: str, password: str, *, device: SessionDevice | None = None) -> str | None:
    if not 1 <= len(password) <= PASSWORD_MAX:
        return None
    # La route réserve d'abord une tentative et initialise les tables si besoin.
    with _read_accounts(path) as connection:
        row = connection.execute(
            "SELECT id, password_hash FROM brawliprout_accounts WHERE username_key = ?",
            (_username(username).casefold(),),
        ).fetchone()
    try:
        PASSWORDS.verify(row[1] if row is not None else _dummy_hash(), password)
    except (VerificationError, InvalidHashError):
        return None
    if row is None:
        return None
    account_id, password_hash = row
    fresh_hash = PASSWORDS.hash(password) if PASSWORDS.check_needs_rehash(password_hash) else None
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        # Une réinitialisation peut avoir eu lieu pendant la vérification Argon2id.
        if connection.execute(
            "SELECT 1 FROM brawliprout_accounts WHERE id = ? AND password_hash = ?", (account_id, password_hash),
        ).fetchone() is None:
            return None
        if fresh_hash is not None:
            connection.execute(
                "UPDATE brawliprout_accounts SET password_hash = ? WHERE id = ?", (fresh_hash, account_id),
            )
        return _add_session(connection, account_id, device)


def read_account(path: Path, token: str) -> Account | None:
    if not valid_token(token) or not path.is_file():
        return None
    try:
        with _read_accounts(path) as connection:
            row = connection.execute(
                """
                SELECT brawliprout_accounts.id, username, primary_tag, primary_name
                FROM brawliprout_sessions JOIN brawliprout_accounts ON account_id = id
                WHERE token_hash = ? AND expires_at > ?
                """,
                (_digest(token), int(time())),
            ).fetchone()
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_sessions":
            return None
        raise
    return Account(*row) if row is not None else None


def record_session_activity(path: Path, token: str) -> None:
    if not valid_token(token) or not path.is_file():
        return
    digest, now = _digest(token), int(time())
    stale = "token_hash = ? AND expires_at > ? AND (last_activity_at IS NULL OR last_activity_at <= ?)"
    try:
        with _read_accounts(path) as connection:
            if connection.execute(f"SELECT 1 FROM brawliprout_sessions WHERE {stale}",
                                  (digest, now, now - ACTIVITY_INTERVAL_SECONDS)).fetchone() is None:
                return
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_sessions":
            return
        if str(error) != "no such column: last_activity_at":
            raise
    with _write_accounts(path, timeout=0.1) as connection:
        now = int(time())
        connection.execute(
            f"UPDATE brawliprout_sessions SET last_activity_at = ? WHERE {stale}",
            (now, digest, now, now - ACTIVITY_INTERVAL_SECONDS),
        )


def connected_devices(path: Path, token: str) -> list[ConnectedDevice]:
    if not valid_token(token) or not path.is_file():
        return []
    digest, now = _digest(token), int(time())
    with _read_accounts(path) as connection:
        return [ConnectedDevice(*row[:-1], is_current=bool(row[-1])) for row in connection.execute(
            """
            SELECT s.public_id, s.created_at, s.last_activity_at, s.browser, s.operating_system, s.device_type,
                   s.token_hash = caller.token_hash AS is_current
            FROM brawliprout_sessions s
            JOIN brawliprout_sessions caller ON caller.account_id = s.account_id
            WHERE caller.token_hash = ? AND caller.expires_at > ? AND s.expires_at > ?
            ORDER BY is_current DESC, s.last_activity_at DESC, s.created_at DESC, s.public_id
            """,
            (digest, now, now),
        )]


def revoke_devices(path: Path, token: str, public_id: str | None = None) -> int | None:
    """Révoque les autres sessions. None indique que la session appelante a expiré."""
    if not valid_token(token):
        return None
    if public_id is not None and not re.fullmatch(r"[a-zA-Z0-9_-]{22}", public_id):
        return 0
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        digest, now = _digest(token), int(time())
        current = connection.execute(
            "SELECT account_id FROM brawliprout_sessions WHERE token_hash = ? AND expires_at > ?", (digest, now),
        ).fetchone()
        if current is None:
            return None
        return connection.execute(
            """
            DELETE FROM brawliprout_sessions
            WHERE account_id = ? AND token_hash != ? AND expires_at > ? AND (? IS NULL OR public_id = ?)
            """,
            (current[0], digest, now, public_id, public_id),
        ).rowcount


def _begin_account_scope_write(connection: sqlite3.Connection, token: str, account_id: int, player_tag: str) -> None:
    connection.execute("BEGIN IMMEDIATE")
    if connection.execute(
        """
        SELECT 1 FROM brawliprout_sessions s JOIN brawliprout_accounts a ON a.id = s.account_id
        WHERE s.token_hash = ? AND s.expires_at > ? AND a.id = ? AND a.primary_tag = ?
        """,
        (_digest(token), int(time()), account_id, player_tag),
    ).fetchone() is None:
        raise AccountScopeExpired("Ta session ou ton profil a changé. Recharge la page et réessaie.")


def end_session(path: Path, token: str) -> None:
    with _write_accounts(path) as connection:
        connection.execute("DELETE FROM brawliprout_sessions WHERE token_hash = ?", (_digest(token),))


def _replacement(db, token, owner, previous, target):
    """Lier le consentement au changement précis, sans envoyer les identifiants OBS."""
    from app.stream_policy import exists
    live = source = None
    if exists(db, "stream_sessions"):
        live = db.execute("""SELECT id FROM stream_sessions
                             WHERE account_id=? AND active=1 AND expires_at>?""", (owner, int(time()))).fetchone()
    if exists(db, "stream_overlays"):
        source = db.execute("""SELECT token_hash FROM stream_overlays
                               WHERE account_id=? AND token_hash IS NOT NULL""", (owner,)).fetchone()
    hidden = withdrawn(previous)
    proof = ""
    if live or source or hidden:
        state = json.dumps([owner, previous, target, live, source, hidden]).encode()
        proof = hmac.new(token.encode(), state, sha256).hexdigest()
    return dict(live=bool(live), source=bool(source), hidden=hidden, proof=proof)


def replacement_preview(path, token, account, target):
    with _read_accounts(path) as db:
        db.execute("BEGIN")
        return _replacement(db, token, account.id, account.primary_tag, target)


def save_primary_profile(
    path: Path, token: str, tag: str, name: str, *, expected_tag: str | None = None,
    stream_confirm: str = "",
) -> bool:
    """Vérifie le profil confirmé dans la même écriture, y compris pour le premier choix."""
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        owner = connection.execute("SELECT account_id FROM brawliprout_sessions WHERE token_hash=?",
                                   (_digest(token),)).fetchone()
        if not owner or withdrawn(tag):
            return False
        if expected_tag != normalize_tag(tag):
            impact = _replacement(connection, token, owner[0], expected_tag, normalize_tag(tag))
            if not hmac.compare_digest(impact["proof"].encode(), stream_confirm.encode()):
                return False
        updated = connection.execute(
            """
            UPDATE brawliprout_accounts SET primary_tag = ?, primary_name = ?
            WHERE primary_tag IS ? AND id = (
                SELECT account_id FROM brawliprout_sessions WHERE token_hash = ? AND expires_at > ?
            )
            """,
            (normalize_tag(tag), name, expected_tag, _digest(token), int(time())),
        )
        if updated.rowcount and expected_tag != normalize_tag(tag):
            from app.stream_policy import disconnect
            disconnect(connection, owner[0])
            from app.retention_state import activity, tracking
            now = int(time())
            activity(connection, owner[0], now)
            tracking(connection, normalize_tag(tag), now)
            if expected_tag:
                tracking(connection, expected_tag, now)
        return updated.rowcount == 1


def read_primary_tags(path: Path) -> set[str]:
    """Lit les profils principaux enregistrés, indépendamment des sessions."""
    if not path.is_file():
        return set()
    try:
        with _read_accounts(path) as connection:
            return {tag for (tag,) in connection.execute(
                "SELECT DISTINCT primary_tag FROM brawliprout_accounts WHERE primary_tag IS NOT NULL"
            )}
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_accounts":
            return set()
        raise


def scheduled_player_tags(primary_tags, legacy: str | None) -> set[str]:
    """Profils inscrits à la collecte, indépendamment du dernier succès API."""
    tags = set()
    for raw in primary_tags:
        if not isinstance(raw, str):
            continue
        try:
            tags.add(normalize_tag(raw))
        except ConfigurationError:
            continue
    if legacy:
        tags.add(legacy)  # Déjà normalisé par la configuration.
    return {tag for tag in tags if not withdrawn(tag)}


def read_favorites(path: Path, account_id: int, *, tag: str | None = None) -> list[FavoritePlayer]:
    if not path.is_file():
        return []
    where = "account_id = ?"
    parameters = (account_id,)
    if tag is not None:
        where += " AND player_tag = ?"
        parameters += (normalize_tag(tag),)
    try:
        with _read_accounts(path) as connection:
            rows = connection.execute(
                f"""
                SELECT player_tag, player_name FROM brawliprout_favorites WHERE {where}
                ORDER BY player_name COLLATE NOCASE, player_tag
                """,
                parameters,
            )
            return [FavoritePlayer(*row) for row in rows if not withdrawn(row[0])]
    except sqlite3.OperationalError as error:
        if str(error) == "no such table: brawliprout_favorites":
            return []
        raise


def set_favorite(path: Path, token: str, tag: str, *, name: str | None) -> bool:
    """Ajoute un favori avec son pseudo observé, ou le retire si name vaut None."""
    player_tag = normalize_tag(tag)
    with _write_accounts(path) as connection:
        connection.execute("BEGIN IMMEDIATE")
        session = connection.execute(
            "SELECT account_id FROM brawliprout_sessions WHERE token_hash = ? AND expires_at > ?",
            (_digest(token), int(time())),
        ).fetchone()
        if session is None:
            return False
        key = (session[0], player_tag)
        if name is None:
            connection.execute(
                "DELETE FROM brawliprout_favorites WHERE account_id = ? AND player_tag = ?",
                key,
            )
        else:
            connection.execute(
                """
                INSERT INTO brawliprout_favorites (account_id, player_tag, player_name) VALUES (?, ?, ?)
                ON CONFLICT (account_id, player_tag) DO NOTHING
                """,
                (*key, name),
            )
        return True
