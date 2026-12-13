import base64
import hashlib
import io
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from botocore.exceptions import EndpointConnectionError, ReadTimeoutError
from botocore.stub import ANY, Stubber

from scripts import brawliprout_backup as backups
from scripts import brawliprout_offsite as offsite
from scripts.offsite_s3_fixture import IDENTITY, certificate, serve_s3
from test_automated_backup import PLAN, WHEN, source_database
from test_encrypted_backup import age_keys, encrypted_backup, sealed_bundle


@pytest.fixture
def settings(tmp_path, encrypted_backup):
    root, _, _ = encrypted_backup
    return offsite.Settings("https://127.0.0.1:1", "test-region", "offsite-test", "brawliprout/tests",
                            root / "encrypted", tmp_path / "state", None, 1, 2, 3)


@pytest.fixture
def s3(tmp_path, settings):
    try:
        cert, key = certificate(tmp_path)
    except FileNotFoundError:
        pytest.skip("OpenSSL est nécessaire au simulateur TLS.")
    with serve_s3(cert, key) as (server, endpoint):
        yield server, replace(settings, endpoint=endpoint, ca_file=str(cert))


def test_real_sdk_puts_only_two_conditional_objects_over_tls_and_reuses_receipts(s3, encrypted_backup):
    server, configured = s3
    _, plain, sealed = encrypted_backup
    with closing(offsite.create_client(configured, IDENTITY)) as client:
        assert offsite.send_pending(configured, client) == 0
    with closing(offsite.create_client(configured, IDENTITY)) as restarted:
        assert offsite.send_pending(configured, restarted) == 0
    prefix = f"/{configured.bucket}/{configured.prefix}/pre-deploy/{sealed.directory.name}/{sealed.expected_digest()}"
    assert server.calls == [("PUT", f"{prefix}/{name}") for name in (sealed.archive.name, sealed.checksum.name)]
    assert server.objects == {
        f"{prefix}/{sealed.archive.name}": sealed.archive.read_bytes(),
        f"{prefix}/{sealed.checksum.name}": sealed.checksum.read_bytes(),
    }
    assert plain.is_file()
    sealed.verify_digest()


def test_certificate_verification_cannot_be_bypassed(s3, capsys):
    server, configured = s3
    untrusted = replace(configured, ca_file=None)
    with closing(offsite.create_client(untrusted, IDENTITY)) as client:
        assert offsite.send_pending(untrusted, client) == 69
    assert "certificat TLS" in capsys.readouterr().err and not server.calls


def test_sdk_never_follows_a_redirect_or_checks_a_bucket_by_head(s3, capsys):
    server, configured = s3
    server.redirect = True
    with closing(offsite.create_client(configured, IDENTITY)) as client:
        assert offsite.send_pending(configured, client) == 69
    assert [method for method, _ in server.calls] == ["PUT"]
    assert "Redirection S3 refusée" in capsys.readouterr().err


def test_lost_response_then_412_is_reported_as_unconfirmed(s3, encrypted_backup, monkeypatch, capsys):
    server, configured = s3
    _, plain, sealed = encrypted_backup
    monkeypatch.setattr(offsite, "sleep", lambda _: None)
    with closing(offsite.create_client(configured, IDENTITY)) as client:
        normal_put = client.put_object

        def lose_response(**kwargs):
            normal_put(**kwargs)
            raise ReadTimeoutError(endpoint_url=configured.endpoint)

        monkeypatch.setattr(client, "put_object", lose_response)
        assert offsite.send_pending(configured, client) == 76
    assert len(server.calls) == 2 and len(server.objects) == 1
    assert "vérification indépendante" in capsys.readouterr().err
    assert plain.is_file()
    sealed.verify_digest()


def test_interrupted_pair_resumes_only_the_object_without_a_receipt(s3, encrypted_backup, monkeypatch):
    server, configured = s3
    _, plain, sealed = encrypted_backup
    with closing(offsite.create_client(configured, IDENTITY)) as client:
        normal_put = client.put_object

        def interrupt_manifest(**kwargs):
            if kwargs["Key"].endswith(".sha256"):
                raise KeyboardInterrupt
            return normal_put(**kwargs)

        monkeypatch.setattr(client, "put_object", interrupt_manifest)
        with pytest.raises(KeyboardInterrupt):
            offsite.send_pending(configured, client)
    assert len(server.objects) == 1 and plain.is_file()
    with closing(offsite.create_client(configured, IDENTITY)) as restarted:
        assert offsite.send_pending(configured, restarted) == 0
    assert [path.rsplit("/", 1)[1] for _, path in server.calls] == [sealed.archive.name, sealed.checksum.name]


def test_other_sender_cannot_overwrite_and_412_does_not_confirm_its_batch(s3, tmp_path):
    server, configured = s3
    other = replace(configured, state=tmp_path / "other-state")
    with closing(offsite.create_client(configured, IDENTITY)) as first, closing(offsite.create_client(other, IDENTITY)) as second:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(offsite.send_pending, config, client) for config, client in
                       ((configured, first), (other, second))]
            assert sorted(result.result(timeout=15) for result in results) == [0, 76]
    assert len(server.objects) == 2 and len(server.calls) == 3


def test_second_local_worker_cannot_transfer_the_same_lot_at_once(s3, monkeypatch):
    server, configured = s3
    entered, release = Event(), Event()
    sync = """
import sys
from pathlib import Path
from scripts.brawliprout_backup import BackupError, backup_lock
try:
    with backup_lock(Path(sys.argv[1])):
        raise SystemExit(0)
except BackupError as error:
    raise SystemExit(error.code) from None
"""
    with closing(offsite.create_client(configured, IDENTITY)) as client:
        normal_put = client.put_object

        def hold(**kwargs):
            entered.set()
            assert release.wait(10)
            return normal_put(**kwargs)

        monkeypatch.setattr(client, "put_object", hold)
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(offsite.send_pending, configured, client)
            try:
                assert entered.wait(10)
                blocked = subprocess.run(
                    [sys.executable, "-c", sync, str(configured.state)], capture_output=True, timeout=10,
                )
                assert blocked.returncode == 75
                assert not server.calls
            finally:
                release.set()
            assert first.result(timeout=15) == 0
    assert len(server.objects) == 2


@pytest.mark.parametrize("damage", ["gzip", "sqlite", "corrupt", "symlink", "unexpected"])
def test_invalid_local_archives_never_reach_s3(settings, encrypted_backup, damage, capsys):
    _, plain, sealed = encrypted_backup
    if damage == "symlink":
        sealed.archive.unlink()
        try:
            sealed.archive.symlink_to(plain)
        except OSError:
            pytest.skip("La création de liens symboliques n’est pas disponible.")
    elif damage == "unexpected":
        (sealed.directory / "unexpected.bin").touch()
    elif damage in ("gzip", "sqlite"):
        sealed.archive.write_bytes(plain.read_bytes() if damage == "gzip" else b"SQLite format 3\x00")
        sealed.checksum.unlink()
        backups.write_checksum(sealed)
    else:
        with sealed.archive.open("ab") as archive:
            archive.write(b"alteration de test")
    assert offsite.send_pending(settings, object()) == 65
    assert "lot non confirmé" in capsys.readouterr().err and plain.is_file()


@pytest.mark.parametrize(("status", "code", "reason"), [
    (403, "InvalidAccessKeyId", "identifiants"),
    (403, "AccessDenied", "autorisation"),
    (404, "NoSuchBucket", "bucket"),
    (501, "NotImplemented", "écriture conditionnelle"),
])
def test_sdk_errors_keep_local_data_and_hide_provider_messages(settings, encrypted_backup, monkeypatch, capsys,
                                                          status, code, reason):
    _, plain, sealed = encrypted_backup
    monkeypatch.setattr(offsite, "sleep", lambda _: None)
    with closing(offsite.create_client(settings, IDENTITY)) as client, Stubber(client) as simulator:
        simulator.add_client_error("put_object", code, IDENTITY["secret_access_key"], http_status_code=status)
        assert offsite.send_pending(settings, client) == 69
        simulator.assert_no_pending_responses()
    log = capsys.readouterr().err
    assert reason in log and all(value not in log for value in IDENTITY.values())
    assert plain.is_file()
    sealed.verify_digest()


def test_rate_limit_and_server_error_backoff_are_bounded(settings, monkeypatch):
    delays = []
    monkeypatch.setattr(offsite, "sleep", delays.append)
    body = b"fixture"
    checksum = base64.b64encode(hashlib.sha256(body).digest()).decode()
    args = {"Bucket": settings.bucket, "Key": "fixture.age", "Body": ANY, "ContentLength": len(body),
            "IfNoneMatch": "*", "ChecksumAlgorithm": "SHA256", "ChecksumSHA256": checksum}
    with closing(offsite.create_client(settings, IDENTITY)) as client, Stubber(client) as simulator:
        simulator.add_client_error("put_object", "SlowDown", http_status_code=429, expected_params=args)
        simulator.add_client_error("put_object", "ServiceUnavailable", http_status_code=503, expected_params=args)
        simulator.add_response("put_object", {"ChecksumSHA256": checksum, "ResponseMetadata": {"HTTPStatusCode": 200}}, args)
        offsite.put_object(client, settings, "fixture.age", io.BytesIO(body), len(body), checksum)
        simulator.assert_no_pending_responses()
    assert delays == [1, 2]


def test_network_outage_and_missing_checksum_are_never_confirmed(settings, monkeypatch):
    delays, uploads = [], []
    monkeypatch.setattr(offsite, "sleep", delays.append)
    with closing(offsite.create_client(settings, IDENTITY)) as client:
        def fail(**_kwargs):
            uploads.append(1)
            raise EndpointConnectionError(endpoint_url=settings.endpoint)

        monkeypatch.setattr(client, "put_object", fail)
        with pytest.raises(backups.BackupError, match="tentatives réseau"):
            offsite.put_object(client, settings, "fixture.age", io.BytesIO(b"x"), 1, "checksum")
        assert len(uploads) == settings.attempts and delays == [1, 2]
        monkeypatch.setattr(client, "put_object", lambda **kwargs: {"ResponseMetadata": {"HTTPStatusCode": 200}, "ETag": '"checksum"'})
        with pytest.raises(backups.BackupError, match="SHA-256") as error:
            offsite.put_object(client, settings, "fixture.age", io.BytesIO(b"x"), 1, "checksum")
        assert error.value.code == 76


def test_disabled_and_insecure_configurations_open_no_connection(monkeypatch, capsys):
    monkeypatch.delenv("BRAWL_OFFSITE_ENABLED", raising=False)
    monkeypatch.setattr(offsite, "credentials", lambda: pytest.fail("Identifiants lus alors que l’envoi est désactivé."))
    assert offsite.main() == 0
    assert "désactivée" in capsys.readouterr().out
    monkeypatch.setenv("BRAWL_OFFSITE_ENABLED", "1")
    monkeypatch.setenv("BRAWL_OFFSITE_ENDPOINT", "http://127.0.0.1")
    assert offsite.main() == 2
    assert "HTTPS" in capsys.readouterr().err


def test_explicit_credentials_file_is_required_and_redacted(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", str(tmp_path))
    with pytest.raises(backups.BackupError, match="inaccessible"):
        offsite.credentials()
    credentials = tmp_path / "s3.json"
    credentials.write_text(json.dumps(IDENTITY))
    if os.name != "nt":
        for unsafe_mode in (0o644, 0o440):
            credentials.chmod(unsafe_mode)
            with pytest.raises(backups.BackupError, match="réservés"):
                offsite.credentials()
        credentials.chmod(0o400)
    assert offsite.credentials() == IDENTITY


@pytest.mark.skipif(sys.platform != "linux", reason="Ce contrôle concerne le montage LoadCredential de systemd.")
def test_systemd_credential_acl_requires_read_only_manager_mount(monkeypatch):
    directory = Path("/run/credentials/brawliprout-offsite.service")
    info = SimpleNamespace(st_uid=0, st_gid=0, st_mode=0o100440)
    flags = SimpleNamespace(f_flag=os.ST_RDONLY)
    monkeypatch.setattr(os, "statvfs", lambda path: flags)
    assert offsite.private_credential(directory, info)
    flags.f_flag = 0
    assert not offsite.private_credential(directory, info)


@pytest.mark.skipif(os.name == "nt", reason="Les groupes de lecture sont destinés à systemd sous Linux.")
def test_reader_group_can_see_old_and_new_ciphertext_only(encrypted_backup, age_keys, source_database):
    root, clear, encrypted = encrypted_backup
    _, recipient = age_keys[0]
    source, _, _ = source_database
    [latest] = backups.create_backup(root, "pre-deploy", PLAN, source, now=WHEN + timedelta(seconds=1),
                                     age_recipient=recipient, reader_gid=os.getegid())
    assert clear.stat().st_mode & 0o777 == latest.stat().st_mode & 0o777 == 0o600
    assert clear.parent.stat().st_mode & 0o777 == latest.parent.stat().st_mode & 0o777 == 0o700
    for shared in (encrypted, sealed_bundle(root, latest)):
        assert shared.directory.stat().st_mode & 0o777 == 0o750
        assert shared.archive.stat().st_mode & 0o777 == shared.checksum.stat().st_mode & 0o777 == 0o640
