"""Exercice CI exclusivement sur images locales et volumes éphémères."""
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from scripts import brawliprout_backup as backup

NEW = "bstracker-map-center"
OLD = "bstracker-before-rotations"
SEED = """
import json
from pathlib import Path
from app import accounts, rotation_history
from app.club_rankings import save
from app.battle_archive import save_battles
db = Path('/data/battles.sqlite3')
accounts.create_account(db, 'MapFixture', 'mot-de-passe-de-test')
save_battles(db, '#TEST', json.loads(Path('/tmp/log.json').read_text())['items'][:1])
save(db, "FR", 1767225600, "ok", [("#TEST", 1, 1500000)])
save(db, "global", 1767225600, "error", [])
history = rotation_history.connect(rotation_history.history_path(db))
for i, hour in enumerate((2,3,3)):
    row = dict(slotId=5, event=dict(id=42, mode='test', map='Fixture'),
               startTime='2026-01-01T00:00:00+00:00', endTime=f'2026-01-01T0{hour}:00:00+00:00')
    rotation_history.observe(history, [row], 1767225600+i*900, source='fixture')
history.close()
"""
CHECK = """
import sqlite3
from fastapi.testclient import TestClient
from app.main import app
assert TestClient(app).get('/map-center').status_code == 200
main = sqlite3.connect('file:/data/battles.sqlite3?mode=ro', uri=True)
assert main.execute('SELECT * FROM club_rank_runs ORDER BY zone').fetchall() == [
    ("FR", 1767225600, "ok"), ("global", 1767225600, "error")]
assert main.execute('SELECT * FROM club_rank_points').fetchall() == [("#TEST", "FR", 1767225600, 1, 1500000)]
main.close()
db = sqlite3.connect('file:/data/rotations.sqlite3?mode=ro', uri=True)
assert db.execute('SELECT first_seen,last_seen FROM occurrence').fetchall()==[(1767225600,1767227400)]
assert db.execute('SELECT count(*) FROM revision').fetchone()==(1,)
assert db.execute('SELECT batches FROM coverage').fetchall()==[(3,)]
assert db.execute('PRAGMA integrity_check').fetchall()==[('ok',)]
"""


def main():
    name = "map-test-" + uuid4().hex
    engine = backup.DockerVolume(name, name, 90)
    docker = engine.docker
    docker("volume", "create", name)
    restored = None
    try:
        log = Path("tests/fixtures/battlelog.json").resolve()
        docker("run", "--network=none", "--name", name, "--label", f"com.docker.compose.project={name}",
               "--label", "com.docker.compose.service=app", "-v", name + ":/data", "-v", f"{log}:/tmp/log.json:ro",
               NEW, "python", "-c", SEED)
        with TemporaryDirectory() as work:
            root = Path(work)
            key = root / "fixture.key"
            subprocess.run(["age-keygen", "-o", str(key)], check=True, capture_output=True)
            public = subprocess.check_output(["age-keygen", "-y", str(key)], text=True).strip()
            archive, = backup.create_backup(root, "pre-deploy", backup.Retention(), engine, age_recipient=public)
            encrypted = root / "encrypted" / archive.relative_to(root)
            recovered = backup.recover_backup(encrypted.with_name(encrypted.name+".age"), key,
                                              root/"quarantine", reserve=1, timeout=60)
            restored = backup.restore_backup(root, recovered, engine, min_free_bytes=1, quarantine=True)
            for image in (NEW, OLD, NEW):
                docker("run", "--rm", "--network=none", "-e", "BRAWL_DB_PATH=/data/battles.sqlite3",
                       "-v", restored + ":/data", image, "python", "-c", CHECK, timeout=60)
                print("Volume vérifié", image, flush=True)
    finally:
        docker("rm", "-f", name, check=False)
        docker("volume", "rm", name, check=False)
        if restored:
            docker("volume", "rm", restored)


if __name__ == "__main__":
    main()
