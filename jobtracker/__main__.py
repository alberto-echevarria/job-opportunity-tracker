"""CLI.

  python -m jobtracker run            scrape all companies, store, alert on new matches, rebuild report
  python -m jobtracker check          test each source without saving (use after editing companies.yaml)
  python -m jobtracker report         rebuild output/index.html and output/jobs.csv
  python -m jobtracker serve          browse the list and mark applied/ignored in a browser
  python -m jobtracker list           print current matches in the terminal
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

from . import notify, report, tracker
from .store import STATUSES, Store

ROOT = Path(__file__).resolve().parent.parent


def load_env(path: Path) -> None:
    """Minimal .env loader so secrets work under cron as well as systemd."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def load_config(args) -> tuple[dict, list[dict]]:
    cfg_path = Path(args.config)
    if not cfg_path.exists():
        cfg_path = ROOT / "config.example.yaml"
        logging.warning("config.yaml not found, using config.example.yaml")
    settings = yaml.safe_load(cfg_path.read_text()) or {}
    companies = (yaml.safe_load(Path(args.companies).read_text()) or {}).get("companies", [])
    return settings, companies


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="jobtracker", description="Entry-level network engineer job tracker")
    p.add_argument("--config", default=str(ROOT / "config.yaml"))
    p.add_argument("--companies", default=str(ROOT / "companies.yaml"))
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
    ls.add_argument("--entry-only", action="store_true")
    m = sub.add_parser("mark")
    m.add_argument("key")
    m.add_argument("status", choices=STATUSES)
    m.add_argument("--notes")
    sub.add_parser("test-notify")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    load_env(ROOT / ".env")
    settings, companies = load_config(args)
    data_dir = Path(settings.get("data_dir", "data"))
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    db_path = data_dir / "jobs.db"
    out_dir = Path(settings.get("output_dir", "output"))
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir

    if args.cmd == "check":
        for name, status, listed, hits, sample in tracker.check(settings, companies, args.company):
            print(f"{name:<22} {status:<10} listed={listed:<5} title_matches={hits}")
            for t in sample:
                print(f"{'':<24}- {t}")
        return 0

    store = Store(db_path)

    if args.cmd == "run":
        res = tracker.run(settings, companies, store, args.company)
        path = report.build(store, out_dir)
        logging.info("report: %s", path)
        if res.errors:
            logging.warning("failed sources: %s", ", ".join(res.errors))
        if not args.no_notify:
            notify.notify(settings, res.new_matches, res.errors)
        print(f"{len(res.new_matches)} new matches alerted, {len(res.errors)} sources failed")
        return 0
    if args.cmd == "report":
        print(report.build(store, out_dir))
        return 0
    if args.cmd == "serve":
        from .server import serve
        serve(db_path, args.host, args.port)
        return 0
    if args.cmd == "list":
        for j in store.matches(include_unclear=not args.entry_only):
            flag = "DFW " if j["dfw"] else "    "
            yrs = f"{j['req_years']}+y" if j["req_years"] is not None else " ?  "
            print(f"{flag}{yrs:<5} {j['status']:<10} {j['company']:<14} {j['title'][:60]:<60} {j['key']}")
        return 0
    if args.cmd == "mark":
        ok = store.set_status(args.key, args.status, args.notes)
        print("updated" if ok else "no job with that key")
        return 0 if ok else 1
    if args.cmd == "test-notify":
        sample = [{"company": "Example", "title": "Network Engineer I (test alert)", "location": "Dallas, TX",
                   "url": "https://example.com", "dfw": 1, "remote": 0, "level": "entry", "req_years": 2,
                   "clearance": 0}]
        notify.notify(settings, sample)
        print("sent through every enabled channel (check logs for errors)")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
