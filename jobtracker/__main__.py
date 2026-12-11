"""CLI.

  python -m jobtracker run            scan all companies, store, alert on new matches, rebuild the page
  python -m jobtracker serve          web app: job list, Settings page, Run now button
  python -m jobtracker check          test each source without saving
  python -m jobtracker report         rebuild output/index.html and output/jobs.csv
  python -m jobtracker list           print current matches with links
  python -m jobtracker mark KEY applied
  python -m jobtracker test-notify    send a sample alert through every enabled channel
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import yaml

from . import notify, report, runlock, settings, tracker
from .store import STATUSES, Store
from .view import matches

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path) -> None:
    """Minimal .env loader so secrets work under cron/launchd as well as systemd."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _abs(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else ROOT / p


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jobtracker", description="Job Opportunity Tracker")
    p.add_argument("--config", default=str(ROOT / "config.yaml"))
    p.add_argument("--companies", default=str(ROOT / "companies.yaml"))
    p.add_argument("--search", help="search settings file (default: search.yaml next to config)")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run")
    r.add_argument("--company", help="only companies whose name contains this text")
    r.add_argument("--no-notify", action="store_true")
    c = sub.add_parser("check")
    c.add_argument("--company")
    sub.add_parser("report")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8088)
    ls = sub.add_parser("list")
    ls.add_argument("--level", help="only this level (intern, entry, junior, mid, senior, unclear)")
    m = sub.add_parser("mark")
    m.add_argument("key")
    m.add_argument("status", choices=STATUSES)
    m.add_argument("--notes")
    sub.add_parser("test-notify")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    load_env(ROOT / ".env")

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        logging.warning("%s not found, using config.example.yaml", cfg_path)
        cfg_path = ROOT / "config.example.yaml"
    config = yaml.safe_load(cfg_path.read_text()) or {}
    companies_path = Path(args.companies)
    companies = (yaml.safe_load(companies_path.read_text()) or {}).get("companies", [])
    search_path = Path(args.search) if args.search else Path(args.config).resolve().parent / "search.yaml"
    search = settings.load(search_path, legacy_config=config)

    off = set(search.get("disabled_companies") or [])
    names = [c["name"] for c in companies if c.get("enabled", True) is not False and c["name"] not in off]
    data_dir = _abs(config.get("data_dir", "data"))
    out_dir = _abs(config.get("output_dir", "output"))
    db_path = data_dir / "jobs.db"
    config["debug_dir"] = str(data_dir / "debug")  # browser sources save screenshots here when a site fails
    lock = data_dir / "run.lock"

    if args.cmd == "check":
        for name, st, listed, hits, sample in tracker.check(config, search, companies, args.company):
            print(f"{name:<22} {st:<10} listed={listed:<5} relevant_titles={hits}")
            for t in sample:
                print(f"{'':<24}- {t}")
        return 0

    if args.cmd == "serve":
        from .server import Ctx, serve
        serve(Ctx(root=ROOT, db_path=db_path, progress_path=data_dir / "progress.json", search_path=search_path, companies_path=companies_path.resolve(),
                  config=config, lock=lock, log_path=ROOT / "logs" / "run.log", config_path=cfg_path.resolve()),
              args.host, args.port)
        return 0

    store = Store(db_path)

    if args.cmd == "run":
        if not runlock.acquire(lock):
            print(f"Another run is in progress (pid {runlock.running_pid(lock)}). Exiting.")
            return 1
        try:
            res = tracker.run(config, search, companies, store, args.company,
                              on_company_done=lambda: report.build(store, out_dir, search, names),
                              progress_path=data_dir / "progress.json")
            path = report.build(store, out_dir, search, names)
            logging.info("results page: %s", path)
            if res.errors:
                logging.warning("failed sources: %s", ", ".join(res.errors))
            if not args.no_notify:
                notify.notify(config, res.new_matches, res.errors)
            print(f"{len(res.new_matches)} new matches alerted, {len(res.errors)} sources failed")
        finally:
            runlock.release(lock)
        return 0
    if args.cmd == "report":
        print(report.build(store, out_dir, search, names))
        return 0
    if args.cmd == "list":
        for j in matches(store.all_rows(include_closed=False), search, names):
            if args.level and j["level"] != args.level:
                continue
            flag = "DFW " if j["dfw"] else "    "
            yrs = f"{j['req_years']}+y" if j["req_years"] is not None else ""
            print(f"{flag}{j['level']:<8}{yrs:<5}{j['status']:<11}{j['company']:<14}{j['title'][:58]:<58} {j['key']}")
            print(f"{'':<42}{j['url']}")
        return 0
    if args.cmd == "mark":
        ok = store.set_status(args.key, args.status, args.notes)
        print("updated" if ok else "no job with that key")
        return 0 if ok else 1
    if args.cmd == "test-notify":
        sample = [{"company": "Example", "title": "Network Engineer I (test alert)", "location": "Dallas, TX",
                   "url": "https://example.com", "dfw": 1, "remote": 0, "level": "entry", "req_years": 1,
                   "clearance": 0}]
        notify.notify(config, sample)
        print("sent through every enabled channel (check logs for errors)")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
