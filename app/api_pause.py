"""Temporisation Supercell commune. Seule l'échéance UTC est persistée."""
import errno
import logging
import os
from contextlib import contextmanager
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from time import monotonic, sleep, time


@contextmanager
def writer_lock(path):
    """Le noyau libère le verrou à la fermeture. Ne jamais dissocier le fichier."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix(".guard").open("a+b") as handle:
        try:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in (errno.EACCES, errno.EAGAIN):
                raise
            yield False
        else:
            yield True


@contextmanager
def bounded_lock(path):
    for attempt in range(6):
        with writer_lock(path) as acquired:
            if acquired:
                yield
                return
        if attempt < 5:
            sleep(.01)
    raise OSError("Temporisation occupée")


class ApiPause:
    def __init__(self, path, clock=monotonic):
        self.path = path
        self.clock = clock
        self.lock = RLock()
        self.until = self.deadline = 0.0

    def _read(self):
        try:
            with self.path.open("rb") as file:
                value = float(file.read(64))
            if isfinite(value) and 0 <= value <= 253402300799:
                return value
        except FileNotFoundError:
            return 0
        except (ValueError, OSError):
            pass
        raise OSError("Échéance illisible")

    def remaining(self):
        with self.lock:
            try:
                until = self._read()
            except OSError:
                # Ne pas contourner une éventuelle limitation sur disque.
                return max(30, self.deadline - self.clock())
            if until > self.until:
                self.until = until
                self.deadline = max(self.deadline, self.clock() + (until - time()))
            return max(0, self.deadline - self.clock())

    def defer(self, seconds):
        with self.lock:
            self.deadline = max(self.deadline, self.clock() + seconds)
            try:
                with bounded_lock(self.path):
                    until = max(self._read(), min(time() + seconds, 253402300799))
                    if until > self.until:
                        self.until = until
                        self.deadline = max(self.deadline, self.clock() + (until - time()))
                    file = NamedTemporaryFile(dir=self.path.parent, delete=False)
                    tmp = Path(file.name)
                    try:
                        with file:
                            file.write(str(until).encode("ascii"))
                            file.flush()
                            os.fsync(file.fileno())
                        tmp.replace(self.path)
                    finally:
                        tmp.unlink(missing_ok=True)
            except OSError:
                logging.getLogger("uvicorn.error").warning("Temporisation Supercell non persistée.")
