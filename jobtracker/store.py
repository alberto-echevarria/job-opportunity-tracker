"""SQLite storage. Rows hold *facts* about each posting (title, location, years
required...). Seniority level and relevance are derived from those facts at view
time (see view.py), so changing search settings never needs a rescan."""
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
  region TEXT DEFAULT '',        -- us | non_us | unknown
  req_years INTEGER,
  evidence TEXT,
  dfw INTEGER DEFAULT 0,
  remote INTEGER DEFAULT 0,
  clearance INTEGER DEFAULT 0,
  details_done INTEGER DEFAULT 0, -- posting text was read
  first_seen TEXT,
  last_seen TEXT,
  active INTEGER DEFAULT 1,
  status TEXT DEFAULT 'new',      -- new | interested | applied | rejected | not_a_fit
  notes TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS jobs_company ON jobs(company);
CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT, company TEXT, ok INTEGER, listed INTEGER, new_matches INTEGER, error TEXT
);
"""

STATUSES = ("new", "interested", "applied", "rejected", "not_a_fit")


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self._migrate()
        # v0.3 had an "ignored" status; it is now "not_a_fit" (Not a good match).
        # Always commit: in Python's sqlite3 even a 0-row UPDATE opens a write
        # transaction, and leaving it open locks the database for other connections.
        self.db.execute("UPDATE jobs SET status='not_a_fit' WHERE status='ignored'")
        self.db.commit()
        self._repair_titles()

    def _repair_titles(self) -> None:
        """v0.4 stored some browser titles as 'Learn more about <title>' (Google) and the
        title again at the start of the location. Clean those rows once."""
        from .filters import clean_location, clean_title
        bad = self.db.execute(
            "SELECT key, title, location FROM jobs WHERE title LIKE 'Learn more%' OR title LIKE 'Read more%' "
            "OR title LIKE 'See details%' OR title LIKE 'View job%' OR title LIKE 'Job details%' "
            "OR title LIKE 'Apply %'").fetchall()
        for r in bad:
            t = clean_title(r["title"])
            if t and t != r["title"]:
                loc = clean_location((r["location"] or "").replace(r["title"], " "), t)
                self.db.execute("UPDATE jobs SET title=?, location=? WHERE key=?", (t, loc, r["key"]))
        if bad:
            self.db.commit()

    def _migrate(self) -> None:
        """Upgrade a v0.1 database (which stored include/exclude decisions)."""
        cols = {r["name"] for r in self.db.execute("PRAGMA table_info(jobs)")}
        if "details_done" in cols:
            return
        self.db.execute("ALTER TABLE jobs ADD COLUMN region TEXT DEFAULT ''")
        self.db.execute("ALTER TABLE jobs ADD COLUMN details_done INTEGER DEFAULT 0")
        if "level" in cols:
            self.db.execute(
                "UPDATE jobs SET details_done=1 WHERE level IN ('entry','unclear') "
                "OR reason LIKE 'asks%' OR reason LIKE 'junior title%'"
            )
            self.db.execute("UPDATE jobs SET region='non_us' WHERE reason='outside US'")
        self.db.commit()

    def has_company(self, company: str) -> bool:
        return self.db.execute("SELECT 1 FROM jobs WHERE company=? LIMIT 1", (company,)).fetchone() is not None

    def get(self, key: str):
        return self.db.execute("SELECT * FROM jobs WHERE key=?", (key,)).fetchone()

    def touch(self, key: str) -> None:
        self.db.execute("UPDATE jobs SET last_seen=?, active=1 WHERE key=?", (now(), key))

    def insert(self, job: Job, region: str = "", dfw: bool = False, remote: bool = False) -> None:
        t = now()
        self.db.execute(
            """INSERT OR REPLACE INTO jobs
               (key, company, title, url, location, posted, region, dfw, remote,
                first_seen, last_seen, active, status, details_done)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,1,'new',0)""",
            (job.key, job.company, job.title, job.url, job.location[:300], job.posted, region,
             int(dfw), int(remote), t, t),
        )

    def save_details(self, job: Job, years, evidence: str, region: str, dfw: bool, remote: bool,
                     clearance: bool) -> None:
        self.db.execute(
            """UPDATE jobs SET req_years=?, evidence=?, region=?, dfw=?, remote=?, clearance=?,
               location=?, url=?, details_done=1 WHERE key=?""",
            (years, (evidence or "")[:300], region, int(dfw), int(remote), int(clearance),
             job.location[:300], job.url, job.key),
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

    def all_rows(self, include_closed: bool = True) -> list[dict]:
        q = "SELECT * FROM jobs" + ("" if include_closed else " WHERE active=1")
        return [dict(r) for r in self.db.execute(q + " ORDER BY first_seen DESC, company").fetchall()]

    def last_runs(self):
        q = """SELECT r.* FROM runs r JOIN (SELECT company, MAX(id) AS id FROM runs GROUP BY company) m
               ON r.id = m.id ORDER BY r.company"""
        return [dict(r) for r in self.db.execute(q).fetchall()]

    def commit(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.close()
