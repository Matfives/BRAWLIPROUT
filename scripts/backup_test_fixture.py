"""Données fictives et assertions exécutées dans les conteneurs de validation."""

import os
import sys
from contextlib import closing
from pathlib import Path
from secrets import token_hex
from time import time

from argon2.exceptions import InvalidHashError, VerificationError

from app import accounts, email_verification as codes
from app.account_deletion import AccountDeletion
from app.account_security import EMAIL_OLD, AccountSecurity
from app.admin_access import set_admin
from app.sqlite_backup import open_read_only, verify_database


def discard_email(_email, _code):
    pass


class TestMailbox:
    send_code = staticmethod(discard_email)
    send_password_reset_code = staticmethod(discard_email)


def seed_security(path, username, legacy_username, password):
    assert not os.environ.get("BRAWL_API_TOKEN") and not os.environ.get("RESEND_API_KEY")
    os.environ["BRAWL_EMAIL_CODE_SECRET"] = token_hex(32)
    session = accounts.authenticate(path, username, password)
    assert session, "La session de test manque."
    set_admin(path, legacy_username, enabled=True)
    with closing(open_read_only(path)) as db:
        (email,) = db.execute(
            "SELECT email FROM brawliprout_accounts WHERE username = ? AND email_verified_at IS NOT NULL", (username,),
        ).fetchone()
    assert email.endswith("@example.net"), "La validation exige une adresse fictive."

    start = int(time()) + codes.RESEND_SECONDS
    ip = "192.0.2.1"
    mailbox = TestMailbox()
    registration = codes.RegistrationEmailVerification(path, mailbox, clock=lambda: start)
    registration.request_code("inscription-beta@example.net", context=accounts.new_token(), ip=ip)
    recovery = codes.PasswordResetVerification(path, mailbox, clock=lambda: start)
    recovery.deliver(recovery.prepare(email, context=accounts.new_token(), ip=ip))
    deletion = AccountDeletion(path, clock=lambda: start + codes.RESEND_SECONDS)
    deletion.security.deliver(deletion.start(session, password, ip=ip), discard_email)
    security = AccountSecurity(path, clock=lambda: start + 2 * codes.RESEND_SECONDS)
    security.deliver(security.start_email(session, "nouvelle-beta@example.net", password, ip=ip), discard_email)


def accepts_password(password_hash, password):
    try:
        return accounts.PASSWORDS.verify(password_hash, password)
    except (InvalidHashError, VerificationError):
        return False


def check_database(path, mode, username, legacy_username, password, player_tag):
    verify_database(path)
    with closing(open_read_only(path)) as db:
        rows = db.execute(
            "SELECT username, id, password_hash, email, email_key, email_verified_at, primary_tag, primary_name "
            "FROM brawliprout_accounts"
        )
        players = {name: fields for name, *fields in rows}
        assert players.keys() == {username, legacy_username}, "Les deux comptes fictifs doivent être présents."
        assert db.execute("SELECT player_tag FROM battles").fetchall() == [(player_tag,)], "La partie fictive manque."
        assert db.execute(
            "SELECT account_id, player_tag FROM brawliprout_favorites"
        ).fetchall() == [(players[username][0], player_tag)], "Le favori fictif manque."

        admins = {row[0] for row in db.execute("SELECT account_id FROM brawliprout_admins")}
        if mode == "quarantine":
            assert not admins, "Les droits administrateur ont survécu à la quarantaine."
            for _, password_hash, *profile in players.values():
                assert all(value is None for value in profile), "Un email ou profil principal subsiste en quarantaine."
                assert not accepts_password(password_hash, password), "Un ancien mot de passe ouvre encore le compte."
        else:
            assert admins == {player[0] for player in players.values()}, "Les droits fictifs ont changé."
            assert all(accepts_password(player[1], password) for player in players.values()), "Un compte est bloqué."
            _, _, email, email_key, verified, primary_tag, _ = players[username]
            assert email and email.endswith("@example.net") and email == email_key and verified, "L’email vérifié manque."
            assert primary_tag == player_tag, "Le profil principal fictif manque."

        for table in (
            "brawliprout_sessions", "brawliprout_account_email_changes", "brawliprout_account_deletions",
            "brawliprout_email_verifications",
        ):
            present = db.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone() is not None
            assert present == (mode == "source"), f"État inattendu des lignes de sécurité dans {table}."
        if mode == "source":
            active = {row[0] for row in db.execute(
                "SELECT purpose FROM brawliprout_email_verifications WHERE state = 'sent'"
            )}
            assert active == {codes.REGISTRATION, codes.PASSWORD_RESET, codes.ACCOUNT_DELETION, EMAIL_OLD}, (
                "Les quatre usages de code doivent figurer dans le scénario."
            )


if __name__ == "__main__":
    mode, raw_path, username, legacy_username, password, player_tag = sys.argv[1:]
    path = Path(raw_path)
    if mode == "seed":
        seed_security(path, username, legacy_username, password)
    else:
        assert mode in {"source", "restored", "quarantine"}
        check_database(path, mode, username, legacy_username, password, player_tag)
