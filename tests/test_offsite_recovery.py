import gzip
import hashlib
import io
import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest
from botocore.response import StreamingBody
from botocore.stub import Stubber

from scripts import brawliprout_backup as backup
from scripts import brawliprout_offsite as offsite
from scripts import brawliprout_recovery as recovery
from scripts.offsite_s3_fixture import IDENTITY, READER, certificate, serve_s3
from test_automated_backup import read_database, source_database
from test_encrypted_backup import age_keys, encrypted_backup


@pytest.fixture
def vault(tmp_path, encrypted_backup, monkeypatch):
    monkeypatch.setattr(recovery, "monotonic", lambda: 0)
    root, _, bundle = encrypted_backup
    try:
        cert, key = certificate(tmp_path)
    except FileNotFoundError:
        pytest.skip("OpenSSL est nécessaire au simulateur HTTPS.")
    with serve_s3(cert, key) as (server, endpoint):
        settings = recovery.RecoverySettings(endpoint, "test-region", "offsite-test", "brawliprout/tests", str(cert),
                                            connect_timeout=1, read_timeout=2, reserve=1)
        sender = offsite.Settings(endpoint, settings.region, settings.bucket, settings.prefix,
                                  root / "encrypted", tmp_path / "receipts", settings.ca_file, 1, 2, 1)
        with closing(offsite.create_client(sender, IDENTITY)) as upload:
            assert offsite.send_pending(sender, upload) == 0
        lot = recovery.Lot.parse(f"pre-deploy/{bundle.directory.name}/{bundle.expected_digest()}")
        with closing(offsite.create_client(settings, READER, read_only=True)) as reader:
            yield server, reader, settings, lot


def store_path(settings, lot, name):
    return f"/{settings.bucket}/{lot.object_key(settings.prefix, name)}"


def test_ranked_history_survives_encrypted_offsite_quarantine(vault, tmp_path, age_keys, source_database):
    _, client, settings, lot = vault
    downloaded = recovery.download_lot(client, settings, lot, tmp_path / "download")
    recovered = backup.recover_backup(downloaded, age_keys[0][0], tmp_path / "recovered", reserve=1, timeout=15)
    restored = tmp_path / "restored.sqlite3"
    backup.unpack_verified(recovered, restored, 1)
    query = "SELECT * FROM ranked_profile_points ORDER BY player_tag, recorded_at"
    expected = read_database(source_database[0].path, query)
    assert len(expected) == 3 and read_database(restored, query) == expected
    clubs = "SELECT * FROM club_snapshots"
    assert read_database(restored, clubs) == read_database(source_database[0].path, clubs)
    assert read_database(restored, "SELECT favorite,tracking FROM club_preferences") == [(1, 0)]
    assert read_database(restored, "SELECT COUNT(*) FROM brawliprout_sessions") == [(0,)]
    assert read_database(restored, "SELECT COUNT(*) FROM brawliprout_admins") == [(0,)]
    for table in ("retention_accounts", "retention_players"):
        assert read_database(source_database[0].path, f"SELECT COUNT(*) FROM {table}") == [(1,)]
        assert read_database(restored, f"SELECT COUNT(*) FROM {table}") == [(0,)]


def test_inventory_complete_incomplete_and_exact_version_after_both_objects_change(vault, tmp_path, capsys):
    server, client, settings, lot = vault
    archive_path = store_path(settings, lot, lot.archive_name)
    manifest_path = store_path(settings, lot, lot.manifest_name)
    incomplete = replace(lot, tier="daily")
    original = server.objects[archive_path]
    new = offsite.AGE_HEADER + b"incompatible"
    with server.lock:
        server.store(store_path(settings, incomplete, incomplete.archive_name), original)
        server.store(f"/{settings.bucket}/{settings.prefix}/../inattendu", b"invalide")
        server.store(archive_path, new)
        server.store(manifest_path, f"{hashlib.sha256(new).hexdigest()}  {lot.archive_name}\n".encode())

    lots = dict(recovery.remote_lots(client, settings))
    assert set(lots) == {lot, incomplete}
    recovery.display_lots(lots.items())
    assert f"{lot.identifier} · complet" in capsys.readouterr().out
    recovery.display_lots({incomplete: lots[incomplete]}.items())
    assert f"{incomplete.identifier} · incomplet" in capsys.readouterr().out
    versions = dict(recovery.remote_lots(client, settings, versions=True, tier="pre-deploy"))[lot]
    assert {(file.name, file.version, file.latest) for file in versions} == {
        (name, version, current) for name in (lot.archive_name, lot.manifest_name)
        for version, current in (("fixture-1", False), ("fixture-2", True))
    }
    with pytest.raises(backup.InvalidBackup, match="manifeste"):
        recovery.download_lot(client, settings, lot, tmp_path / "download")
    with pytest.raises(backup.InvalidBackup, match="versions"):
        recovery.download_lot(client, settings, lot, tmp_path / "download", archive_version="fixture-1")
    with pytest.raises(backup.InvalidBackup, match="empreinte indépendante"):
        recovery.download_lot(client, settings, lot, tmp_path / "download", expected_sha256="0" * 64)
    local = recovery.download_lot(client, settings, lot, tmp_path / "download", archive_version="fixture-1",
                                  manifest_version="fixture-1", expected_sha256=lot.sha256)
    assert local.read_bytes() == original
    backup.Bundle.read(local.parent, encrypted=True).verify_digest()
    with pytest.raises(backup.InvalidBackup, match="existe déjà"):
        recovery.download_lot(client, settings, lot, tmp_path / "download")
    assert local.read_bytes() == original


def test_missing_manifest_truncated_archive_and_size_limit_leave_no_partial_lot(vault, tmp_path):
    server, client, settings, lot = vault
    archive_path = store_path(settings, lot, lot.archive_name)
    manifest_path = store_path(settings, lot, lot.manifest_name)
    output = tmp_path / "downloads"
    with pytest.raises(backup.InvalidBackup, match="taille"):
        recovery.download_lot(client, replace(settings, archive_limit=80), lot, output)
    with server.lock:
        complete = server.objects[archive_path]
        server.objects[archive_path] = complete[:-20]
    with pytest.raises(backup.InvalidBackup, match="archive"):
        recovery.download_lot(client, settings, lot, output)
    with server.lock:
        server.objects[archive_path] = complete
        del server.objects[manifest_path]
    with pytest.raises(backup.InvalidBackup, match="absent"):
        recovery.download_lot(client, settings, lot, output)
    assert not (output / lot.stamp).exists() and not list(output.glob(".pending-*"))


def test_short_response_is_refused_even_when_storage_announces_full_size(vault, tmp_path):
    _, client, settings, lot = vault
    destination = tmp_path / "object.age"
    with Stubber(client) as stub:
        stub.add_response("get_object", {"ContentLength": 24, "Body": StreamingBody(io.BytesIO(b"partiel"), 24)},
                          {"Bucket": settings.bucket, "Key": lot.object_key(settings.prefix, lot.archive_name)})
        with pytest.raises(backup.BackupError, match="incomplète"):
            recovery.get_file(client, settings, lot, lot.archive_name, None, destination, 30, float("inf"))


def test_total_download_deadline_refuses_requests_after_the_budget(vault, tmp_path, monkeypatch):
    server, client, settings, lot = vault
    now = iter((0, 3))
    monkeypatch.setattr(recovery, "monotonic", lambda: next(now))
    before = len(server.calls)
    with pytest.raises(backup.BackupError, match="Délai total"):
        recovery.download_lot(client, replace(settings, deadline_seconds=2), lot, tmp_path / "download")
    assert len(server.calls) == before


def test_a_matching_manifest_and_age_header_alone_do_not_make_an_archive(vault, tmp_path):
    server, client, settings, lot = vault
    empty = replace(lot, sha256=hashlib.sha256(offsite.AGE_HEADER).hexdigest())
    with server.lock:
        server.store(store_path(settings, empty, empty.archive_name), offsite.AGE_HEADER)
        server.store(store_path(settings, empty, empty.manifest_name),
                     f"{empty.sha256}  {empty.archive_name}\n".encode())
    output = tmp_path / "download"
    with pytest.raises(backup.InvalidBackup, match="archive"):
        recovery.download_lot(client, settings, empty, output)
    assert not (output / empty.stamp).exists()


def test_wrong_s3_identity_unavailable_storage_and_redirect_are_refused(vault, tmp_path, monkeypatch, capsys):
    server, client, settings, lot = vault
    with closing(offsite.create_client(settings, IDENTITY, read_only=True)) as writer:
        with pytest.raises(backup.BackupError, match="identité de lecture"):
            recovery.remote_lots(writer, settings)
    with Stubber(client) as stub:
        stub.add_client_error("get_object", "ServiceUnavailable", IDENTITY["secret_access_key"], http_status_code=503)
        with pytest.raises(backup.BackupError, match="stockage") as failed:
            recovery.download_lot(client, settings, lot, tmp_path / "download")
        assert IDENTITY["secret_access_key"] not in str(failed.value)
    server.redirect = True
    with pytest.raises(backup.BackupError, match="Redirection"):
        recovery.remote_lots(client, settings)
    assert not list((tmp_path / "download").glob(".pending-*"))
    for key, value in zip(("ENDPOINT", "REGION", "BUCKET", "PREFIX", "CA_FILE"),
                          (settings.endpoint, settings.region, settings.bucket, settings.prefix, settings.ca_file)):
        monkeypatch.setenv(f"BRAWL_RECOVERY_{key}", value)
    credentials = tmp_path / "reader.json"
    credentials.write_text(json.dumps(READER))
    credentials.chmod(0o600)
    assert recovery.main(["--credentials", str(credentials), "list"]) == 69
    error = capsys.readouterr().err
    assert all(value not in error for value in READER.values())


def test_interrupt_and_disk_shortage_can_be_retried_without_receipts(vault, tmp_path, monkeypatch):
    _, client, settings, lot = vault
    output = tmp_path / "download"
    actual = recovery.get_file

    def interrupt(*args, **kwargs):
        if args[3] == lot.archive_name:
            args[5].write_bytes(b"interrompu")
            raise KeyboardInterrupt
        return actual(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(recovery, "get_file", interrupt)
        with pytest.raises(KeyboardInterrupt):
            recovery.download_lot(client, settings, lot, output)
    assert not (output / lot.stamp).exists() and not list(output.glob(".pending-*"))
    with pytest.raises(backup.BackupError, match="disque insuffisant"):
        recovery.download_lot(client, replace(settings, reserve=10**30), lot, output)
    assert not list(output.glob(".pending-*"))
    assert recovery.download_lot(client, settings, lot, output).is_file()
    assert not (output / "receipts.sqlite3").exists()


@pytest.mark.parametrize("identifier", ["../autres/donnees", "daily/../" + "0" * 64, "daily\\chemin\\invalide"])
def test_an_inventory_identifier_cannot_be_a_path(identifier):
    with pytest.raises(backup.InvalidBackup, match="invalide"):
        recovery.Lot.parse(identifier)


def test_download_refuses_a_link_as_its_target(vault, tmp_path):
    _, client, settings, lot = vault
    existing = tmp_path / "existing"
    existing.mkdir()
    link = tmp_path / "destination"
    try:
        link.symlink_to(existing, target_is_directory=True)
    except OSError:
        pytest.skip("La création de liens symboliques n’est pas disponible.")
    with pytest.raises(backup.InvalidBackup, match="lien"):
        recovery.download_lot(client, settings, lot, link)
    assert not list(existing.iterdir())


@pytest.mark.parametrize(("alteration", "message"), [
    ("ALTER TABLE ranked_profile_points ADD COLUMN secret TEXT", "relevés Classé"),
    ("ALTER TABLE ranked_profile_points RENAME COLUMN elo TO score", "relevés Classé"),
    ("ALTER TABLE ranked_profile_points ADD COLUMN x INTEGER AS (elo + 1)", "générée ou masquée"),
    ("PRAGMA user_version=9", "version du schéma"),
    ("CREATE TABLE configuration_vps (secret TEXT)", "non reconnue"),
    ("CREATE VIEW faux_compte AS SELECT * FROM brawliprout_accounts", "non reconnue"),
    ("CREATE TRIGGER injection AFTER DELETE ON brawliprout_sessions BEGIN SELECT 1; END", "déclencheur"),
    ("sqlite corrompu", "SQLite"),
])
def test_recover_refuses_incompatible_or_invalid_sqlite_before_publishing(tmp_path, encrypted_backup, age_keys,
                                                                   alteration, message):
    _, clear, encrypted = encrypted_backup
    identity, recipient = age_keys[0]
    raw = tmp_path / "test.sqlite3"
    raw.write_bytes(gzip.decompress(clear.read_bytes()))
    if alteration == "sqlite corrompu":
        raw.write_bytes(b"pas du SQLite")
    else:
        with closing(sqlite3.connect(raw)) as db, db:
            db.execute(alteration)
    compressed = tmp_path / "test.gz"
    compressed.write_bytes(gzip.compress(raw.read_bytes()))
    forged = backup.Bundle(tmp_path / encrypted.directory.name, encrypted.date, encrypted=True)
    forged.directory.mkdir(mode=0o700)
    backup.run_age(compressed, forged.archive, ["--encrypt", "--recipient", recipient], timeout=10, failure="fixture")
    backup.write_checksum(forged)
    output = tmp_path / "unpublished"
    with pytest.raises(backup.InvalidBackup, match=message):
        backup.recover_backup(forged.archive, identity, output, reserve=1, timeout=10)
    assert not (output / forged.directory.name).exists() and not list(output.glob(".pending-*"))
