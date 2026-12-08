from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .models import Job

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  key TEXT PRIMARY KEY,
  company TEXT NOT NULL,
  title TEXT NOT NULL,
  url TEXT,
  location TEXT,
  posted TEXT,
  level TEXT,            -- entry | unclear | excluded
  reason TEXT,
  req_years INTEGER,
  evidence TEXT,
  dfw INTEGER DEFAULT 0,
  remote INTEGER DEFAULT 0,
  clearance INTEGER DEFAULT 0,
  first_seen TEXT,
  last_seen TEXT,
  active INTEGER DEFAULT 1,
  status TEXT DEFAULT 'new',   -- new | interested | applied | ignored
  notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS jobs_company ON jobs(company);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT, company TEXT, ok INTEGER, listed INTEGER, new_matches INTEGER, error TEXT
);
"""

STATUSES = ("new", "interested", "applied", "ignored")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def has_company(self, company: str) -> bool:
        return self.db.execute("SELECT 1 FROM jobs WHERE company=? LIMIT 1", (company,)).fetchone() is not None

    def get(self, key: str):
        return self.db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()

    def touch(self, key: str) -> None:
        self.db.execute("UPDATE jobs SET last_seen=?, active=1 WHERE key=?", (now(), key))

    def insert(self, job: Job, level: str, reason: str, years=None, evidence="",
               dfw=False, remote=False, clearance=False) -> None:
        t = now()
        self.db.execute(
            """INSERT OR REPLACE INTO jobs
               (key, company, title, url, location, posted, level, reason, req_years, evidence,
                dfw, remote, clearance, first_seen, last_seen, active, status)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'new')""",
            (job.key, job.company, job.title, job.url, job.location[:300], job.posted, level, reason,
             years, evidence[:300], int(dfw), int(remote), int(clearance), t, t),
        )

    def mark_closed(self, company: str, seen_keys: set[str]) -> int:
        rows = self.db.execute("SELECT key FROM jobs WHERE company=? AND active=1", (company,)).fetchall()
        gone = [r["key"] for r in rows if r["key"] not in seen_keys]
        self.db.executemany("UPDATE jobs SET active=0 WHERE key=?", [(k,) for k in gone])
        return len(gone)

    def set_status(self, key: str, status: str, notes: str | None = None) -> bool:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        if notes is None:
            cur = self.db.execute("UPDATE jobs SET status=? WHERE key=?", (status, key))
        else:
            cur = self.db.execute("UPDATE jobs SET status=?, notes=? WHERE key=?", (status, notes, key))
        self.db.commit()
        return cur.rowcount > 0

    def log_run(self, company: str, ok: bool, listed: int, new_matches: int, error: str = "") -> None:
        self.db.execute(
            "INSERT INTO runs (at, company, ok, listed, new_matches, error) VALUES (?,?,?,?,?,?)",
            (now(), company, int(ok), listed, new_matches, error[:500]),
        )

    def matches(self, include_unclear=True, include_closed=False):
        levels = ("entry", "unclear") if include_unclear else ("entry",)
        q = f"SELECT * FROM jobs WHERE level IN ({','.join('?' * len(levels))})"
        if not include_closed:
            q += " AND active=1"
        q += " ORDER BY first_seen DESC, company"
        return [dict(r) for r in self.db.execute(q, levels).fetchall()]

    def last_runs(self):
        q = """SELECT r.* FROM runs r JOIN (SELECT company, MAX(id) AS id FROM runs GROUP BY company) m
               ON r.id = m.id ORDER BY r.company"""
        return [dict(r) for r in self.db.execute(q).fetchall()]

    def commit(self) -> None:
        self.db.commit()
