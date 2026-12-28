"""Check the combined gateway and authenticated API heartbeat in Docker's tmpfs."""

import time
from pathlib import Path


def healthy():
    try:
        return 0 <= time.time() - Path("/tmp/bstracker-ready").stat().st_mtime <= 30
    except OSError:
        return False


if __name__ == "__main__":
    raise SystemExit(0 if healthy() else 1)
