"""Vérifie les unités de sauvegarde et peut démarrer une copie isolée du timer."""

import os
import re
import shutil
import subprocess
import time
from configparser import ConfigParser
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
UNITS = ROOT / "deploy" / "systemd"
SERVICE = UNITS / "brawliprout-backup@.service"
TIMER = UNITS / "brawliprout-backup.timer"
RUNTIME_UNITS = Path("/run/systemd/system")


def read_unit(path):
    unit = ConfigParser(interpolation=None)
    unit.optionxform = str
    with path.open(encoding="utf-8") as file:
        unit.read_file(file)
    return unit


def check_units():
    subprocess.run(
        ["systemd-analyze", "--recursive-errors=no", "verify", str(SERVICE), str(TIMER),
         str(UNITS / "brawliprout-offsite.service"), str(UNITS / "brawliprout-offsite.timer")],
        check=True, timeout=30,
    )
    timer = read_unit(TIMER)["Timer"]
    schedule = timer["OnCalendar"]
    assert schedule == "*-*-* 04:00:00 Europe/Paris", "Le timer doit viser 04 h heure de Paris."
    assert timer.getboolean("Persistent"), "Le timer doit prévoir le rattrapage après un arrêt."
    assert timer["Unit"] == "brawliprout-backup@scheduled.service", "L’unité déclenchée est inattendue."
    for day, hour in (("2026-03-28", "03"), ("2026-03-29", "02"), ("2026-10-24", "02"), ("2026-10-25", "03")):
        calendar = subprocess.check_output(
            ["systemd-analyze", "calendar", f"--base-time={day} 00:00:00 UTC", schedule],
            env=dict(os.environ, LC_ALL="C", TZ="UTC"), text=True, timeout=15,
        )
        next_elapse = next((line for line in calendar.splitlines() if "Next elapse:" in line), "")
        assert next_elapse.endswith(f"{day} {hour}:00:00 UTC"), f"Échéance inattendue le {day}."
    print("Syntaxe des unités, rattrapage configuré et échéances de 04 h à Paris vérifiés (contrôles statiques).")


def install_unit(config, path, stack):
    with path.open("x", encoding="utf-8") as file:
        stack.callback(path.unlink)
        config.write(file, space_around_delimiters=False)


def systemctl(*args, capture=False):
    return subprocess.run(
        ["systemctl", "--system", *args], check=True, timeout=60, capture_output=capture, text=True,
    ).stdout


def wait_for_backup(instance, archives, *, encrypted=False):
    from scripts.brawliprout_backup import Bundle

    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        output = systemctl("show", instance, "--property=ActiveState,Result", capture=True)
        status = dict(line.split("=", 1) for line in output.splitlines())
        if status["ActiveState"] == "failed":
            break
        bundles = list((archives / "daily").glob("brawliprout-*"))
        if bundles and status == {"ActiveState": "inactive", "Result": "success"}:
            for directory in bundles:
                Bundle.read(directory).verify_digest()
                if encrypted:
                    Bundle.read(archives / "encrypted" / "daily" / directory.name, encrypted=True).verify_digest()
            return
        time.sleep(0.5)
    subprocess.run(["journalctl", "--no-pager", "-n", "25", "-u", instance], check=False, timeout=15)
    raise AssertionError("Le timer temporaire n’a pas produit de sauvegarde quotidienne vérifiée.")


def check_runtime(project, volume, *, age_recipient=None):
    if not re.fullmatch(r"brawliprout-beta-[0-9a-f]{12}", project) or volume != f"{project}_data":
        raise ValueError("Seul le nouveau projet Compose fictif est utilisable avec systemd.")
    pid_one = Path("/proc/1/comm")
    if not RUNTIME_UNITS.is_dir() or not pid_one.is_file() or pid_one.read_text().strip() != "systemd":
        print("Démarrage systemd ignoré. Aucun gestionnaire systemd isolé ne tourne comme PID 1.", flush=True)
        return

    # PrivateTmp isole /tmp. Le service et le moteur Docker voient ce dossier sous /run.
    with TemporaryDirectory(prefix=f"{project}-", dir="/run") as workspace, ExitStack() as stack:
        directory = Path(workspace)
        archives = directory / "archives"
        archives.mkdir(mode=0o700)
        (directory / "app").mkdir(mode=0o700)
        (directory / "app" / "__init__.py").touch(mode=0o600)
        shutil.copyfile(ROOT / "app" / "sqlite_backup.py", directory / "app" / "sqlite_backup.py")
        shutil.copyfile(ROOT / "scripts" / "brawliprout_backup.py", directory / "brawliprout_backup.py")
        env_file = directory / "backup.conf"
        settings = (
            f"BRAWL_BACKUP_PROJECT={project}\nBRAWL_BACKUP_VOLUME={volume}\nBRAWL_BACKUP_ROOT={archives}\n"
            "BRAWL_BACKUP_TIMEOUT_SECONDS=45\nBRAWL_BACKUP_MIN_FREE_MIB=1\n"
        )
        if age_recipient is not None:
            settings += f"BRAWL_BACKUP_AGE_ENABLED=1\nBRAWL_BACKUP_AGE_RECIPIENT={age_recipient}\n"
        env_file.write_text(settings, encoding="utf-8")
        instance = f"{project}-backup@scheduled.service"
        timer_name = f"{project}-backup.timer"
        service = read_unit(SERVICE)
        service["Service"].update({
            "WorkingDirectory": str(directory),
            "EnvironmentFile": str(env_file),
            "ExecStart": f"/usr/bin/python3 -Es {directory}/brawliprout_backup.py %i",
            "ReadWritePaths": str(archives),
        })
        timer = read_unit(TIMER)
        timer["Timer"].update({"OnActiveSec": "1s", "Persistent": "false", "Unit": instance})
        stack.callback(systemctl, "daemon-reload")
        install_unit(service, RUNTIME_UNITS / f"{project}-backup@.service", stack)
        install_unit(timer, RUNTIME_UNITS / timer_name, stack)
        systemctl("daemon-reload")
        stack.callback(systemctl, "stop", timer_name, instance)
        systemctl("start", timer_name)
        wait_for_backup(instance, archives, encrypted=age_recipient is not None)

    print("Timer et service temporaires démarrés avec systemd. La sauvegarde planifiée a été vérifiée.", flush=True)


if __name__ == "__main__":
    check_units()
