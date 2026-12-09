"""Prevents two runs at once (scheduled run vs. 'Run now' vs. Terminal)."""
from __future__ import annotations

import os
from pathlib import Path


def running_pid(lock: Path) -> int | None:
    try:
        pid = int(lock.read_text().strip())
        os.kill(pid, 0)  # signal 0 = existence check only
        return pid
    except (FileNotFoundError, ValueError, ProcessLookupError):
        return None
    except PermissionError:  # exists, owned by someone else
        return pid


def acquire(lock: Path) -> bool:
    if running_pid(lock):
        return False
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()))
    return True


def release(lock: Path) -> None:
    try:
        if lock.read_text().strip() == str(os.getpid()):
            lock.unlink()
    except FileNotFoundError:
        pass
