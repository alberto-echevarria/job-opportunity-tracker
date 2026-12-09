"""Progress reporting.

In an interactive terminal it draws a live bar on one line. Under launchd /
systemd / cron (output going to a log file) it writes plain log lines instead,
throttled so the log stays readable.
"""
from __future__ import annotations

import logging
import sys
import time

log = logging.getLogger("jobtracker")
TTY = sys.stderr.isatty()


class Progress:
    def __init__(self, label: str, total: int, every_s: float = 15.0):
        self.label, self.total, self.n = label, max(total, 0), 0
        self.every_s, self._last = every_s, 0.0
        self.start = time.time()
        if total:
            self._emit(force=True)

    def step(self, note: str = "") -> None:
        self.n += 1
        self._emit(note)
        if LIVE is not None and CURRENT is not None:
            # label looks like "[3/29] NVIDIA: searching" -> keep the part after the colon
            LIVE.step(CURRENT, self.label.split(": ", 1)[-1], self.n, self.total, note[:60])

    def _emit(self, note: str = "", force: bool = False) -> None:
        if TTY:
            width = 24
            done = int(width * self.n / self.total) if self.total else width
            bar = "█" * done + "░" * (width - done)
            sys.stderr.write(f"\r\033[K{self.label} {bar} {self.n}/{self.total} {note[:50]}")
            sys.stderr.flush()
        else:
            now = time.time()
            if force or now - self._last >= self.every_s or self.n == self.total:
                self._last = now
                log.info("%s %d/%d %s", self.label, self.n, self.total, note[:60])

    def done(self) -> None:
        if TTY and self.total:
            sys.stderr.write("\r\033[K")
            sys.stderr.flush()


def status(msg: str) -> None:
    """One-off status message that plays well with a live bar."""
    if TTY:
        sys.stderr.write("\r\033[K")
    log.info(msg)


# ------------------------------------------------------------------ live state for the web UI

import json as _json
import os as _os
from datetime import datetime as _dt, timezone as _tz
from pathlib import Path as _Path


def _now() -> str:
    return _dt.now(_tz.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class LiveState:
    """Writes the run's progress to data/progress.json so the web page can show
    every company's state. Writes are atomic and throttled to ~2 per second."""

    def __init__(self, path, companies: list[dict]):
        self.path = _Path(path)
        self.state = {
            "running": True, "started": _now(), "finished": None, "current": None,
            "companies": [{"name": c["name"], "type": c["type"], "state": "waiting", "step": "",
                           "n": 0, "total": 0, "listed": 0, "relevant": 0, "new": 0, "closed": 0,
                           "error": ""} for c in companies],
            "summary": "",
        }
        self._last = 0.0
        self.flush(force=True)

    def _c(self, name: str) -> dict:
        return next(c for c in self.state["companies"] if c["name"] == name)

    def begin(self, name: str) -> None:
        self.state["current"] = name
        self._c(name).update(state="listing", step="listing jobs", n=0, total=0)
        self.flush(force=True)

    def step(self, name: str, step: str, n: int, total: int, note: str = "") -> None:
        c = self._c(name)
        c.update(step=step + (f": {note}" if note else ""), n=n, total=total)
        if step.startswith("reading"):
            c["state"] = "reading"
        self.flush()

    def end(self, name: str, ok: bool, **counts) -> None:
        self._c(name).update(state="done" if ok else "failed", step="", **counts)
        self.flush(force=True)

    def finish(self, summary: str) -> None:
        self.state.update(running=False, finished=_now(), current=None, summary=summary)
        self.flush(force=True)

    def flush(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last < 0.5:
            return
        self._last = now
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(_json.dumps(self.state))
            _os.replace(tmp, self.path)
        except OSError:
            pass


LIVE: LiveState | None = None  # set by tracker.run for the duration of a run
CURRENT: str | None = None     # company currently being scanned
