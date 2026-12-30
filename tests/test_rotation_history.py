from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import gzip
import json
import shutil
import sqlite3
import subprocess
import sys
import time

import httpx
import pytest

from app import map_center as mc, rotation_history as history
from app.api_pause import ApiPause, writer_lock
from app.sqlite_backup import backup_database, verify_rotations, verify_database, InvalidBackup
from scripts import brawliprout_backup as backup
from test_automated_backup import source_database, PLAN
from test_map_center import NOW, ROW


def rows(**changes):
    return mc.normalize([dict(ROW, slotId=1) | changes])


def ingest(db, batch, at, season=None):
    return history.observe(db, batch, at, source="fixture", season=season)


def populate(db):
    ingest(db, rows()*2, NOW)
    ingest(db, rows(endTime="20261025T040000Z"), NOW+900)
    ingest(db, rows(startTime="20261025T003500Z", endTime="20261025T040000Z"), NOW+1800)


def test_conflicting_numeric_modes_are_retained():
    variants = [dict(ROW, event=dict(ROW["event"], modeId=n)) for n in (1, 2, 1)]
    assert len(mc.normalize(variants)) == 2


def test_lanes_and_ambiguity(archive_path):
    with closing(history.connect(history.history_path(archive_path))) as db:
        populate(db)
        assert not ingest(db, rows(), NOW)
        assert db.execute("SELECT COUNT(*) FROM revision").fetchone()[0] == 2
        a = rows(event=dict(ROW["event"], id=None))
        b = rows(event=dict(ROW["event"], id=None), endTime="20261025T040000Z")
        ingest(db, a+b+rows(slotId=None)+rows(event=dict(ROW["event"], mode="heist")), NOW+3600)
        ingest(db, a+b+rows(slotId=2), NOW+4500)
        ingest(db, rows(), NOW+7200, "test-season")
        ingest(db, rows(), NOW+8100, "next-season")
    stats = history.summary(archive_path)
    assert stats["Occurrences"] == 8 and stats["Slots distincts"] == 2
    assert stats["Interruptions terminées"] == 1 and stats["Lots"] == 7


def test_concurrency_and_crash(archive_path):
    path = history.history_path(archive_path)
    history.connect(path).close()

    def replay(_):
        with closing(history.connect(path)) as db:
            return ingest(db, rows(), NOW)

    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(replay, range(16))) == 1
    script = """import os,sqlite3,sys
db=sqlite3.connect(sys.argv[1])
db.execute('BEGIN IMMEDIATE')
db.execute("UPDATE occurrence SET name='interrupted'")
os._exit(27)"""
    assert subprocess.run([sys.executable, "-c", script, str(path)], timeout=10).returncode == 27
    with closing(history.connect(path)) as db:
        assert db.execute("SELECT name FROM occurrence").fetchone()[0] == ROW["event"]["map"]
        db.execute("PRAGMA max_page_count=8")
        with pytest.raises(sqlite3.OperationalError, match="full"):
            ingest(db, [dict(rows()[0], slotId=i) for i in range(500)], NOW+900)
        assert db.execute("SELECT batches FROM coverage").fetchone()[0] == 1
    verify_rotations(path)


@pytest.mark.parametrize("failure", ["disabled", "locked", "corrupt", "ok"])
def test_cache_first(archive_path, monkeypatch, caplog, failure):
    cache = mc.cache_path(archive_path)
    path = history.history_path(archive_path)
    if failure != "disabled":
        monkeypatch.setenv("BRAWL_MAP_CENTER_HISTORY_ENABLED", "1")
    if failure == "corrupt":
        path.write_bytes(b"bad database")
    calls = []

    def fixture(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=rows())

    with closing(history.connect(path) if failure == "locked" else sqlite3.connect(":memory:")) as db:
        db.execute("BEGIN IMMEDIATE")
        with httpx.Client(transport=httpx.MockTransport(fixture)) as client:
            assert mc.refresh(cache, client, "fixture-secret", NOW, archive=archive_path) == "updated"
            assert mc.refresh(cache, client, "fixture-secret", NOW+1, archive=archive_path) == "waiting"
    assert calls == ["/v1/events/rotation"] and mc.read_cache(cache)["updated"] == NOW
    assert not archive_path.exists() and "fixture-secret" not in caplog.text
    if failure == "disabled":
        assert not path.exists()
    elif failure == "ok":
        assert history.summary(archive_path)["Occurrences"] == 1
    else:
        assert archive_path in history.LAST_FAILURE


def test_pause_contention(tmp_path):
    pause = ApiPause(tmp_path/"shared.pause")
    with writer_lock(pause.path) as acquired:
        assert acquired
        start = time.monotonic()
        pause.defer(120)
        assert time.monotonic()-start < 1 and pause.remaining() > 118


@pytest.mark.skipif(not shutil.which("age-keygen"), reason="age requis")
@pytest.mark.parametrize("kind", ["scheduled", "pre-deploy"])
def test_age_pair_and_legacy(tmp_path, source_database, kind):
    source, _, _ = source_database
    identity = tmp_path/"test.key"
    subprocess.run(["age-keygen", "-o", str(identity)], check=True, capture_output=True)
    public = subprocess.check_output(["age-keygen", "-y", str(identity)], text=True).strip()
    path = history.history_path(source.path)
    for pair in (False, True):
        root = tmp_path/str(pair)
        with closing(history.connect(path)) as db:
            if pair:
                populate(db)

                def copy(output):
                    backup_database(path, output)
                    return True

                source.snapshot_rotations = copy
            archives = backup.create_backup(root, kind, PLAN, source, age_recipient=public)
        if pair:
            with gzip.open(archives[0]) as data:
                assert data.readline() == backup.MAGIC
                meta = json.loads(data.readline())
                assert [i["version"] for i in meta["files"]] == [0, 1]
            meta["files"][1]["sha256"] = "0"*64
            with pytest.raises(InvalidBackup), gzip.open(archives[0]) as data:
                data.readline()
                data.readline()
                import io
                backup.read_pair(io.BytesIO(json.dumps(meta).encode()+b"\n"+data.read()), None, 10**8)
        encrypted = root/"encrypted"/archives[0].relative_to(root)
        recovered = backup.recover_backup(encrypted.with_name(encrypted.name+".age"), identity,
                                           root/"quarantine", reserve=1, timeout=30)
        dest = root/"empty"
        dest.mkdir()
        backup.unpack_verified(recovered, dest/"battles.sqlite3", 1)
        verify_database(dest/"battles.sqlite3", quarantine=True)
        other = dest/"rotations.sqlite3"
        assert other.exists() == pair
        if pair:
            verify_rotations(other)
            with closing(history.connect(other)) as db:
                assert db.execute("SELECT count(*) FROM revision").fetchone()[0] == 2
                assert tuple(db.execute("SELECT first_seen,last_seen FROM occurrence").fetchone()) == (NOW,NOW+1800)
                assert db.execute("SELECT batches FROM coverage").fetchone()[0] == 3


@pytest.mark.parametrize("missing", [False, True])
def test_partial_is_not_published(tmp_path, source_database, monkeypatch, missing):
    monkeypatch.setenv("BRAWL_BACKUP_REQUIRE_ROTATIONS", "1")
    source, _, _ = source_database
    root = tmp_path/"backup"

    def broken(path):
        raise sqlite3.OperationalError("sensitive")

    source.snapshot_rotations = (lambda _: False) if missing else broken
    with pytest.raises(backup.BackupError, match="incomplet"):
        backup.create_backup(root, "scheduled", PLAN, source)
    assert not list((root/"daily").iterdir())
    archive, = (root/"partial").glob("*/*.gz")
    backup.unpack_verified(archive, tmp_path/"players.sqlite3", 1)
    verify_database(tmp_path/"players.sqlite3")
