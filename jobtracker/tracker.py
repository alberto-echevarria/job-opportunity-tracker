from __future__ import annotations

import logging
from dataclasses import dataclass, field

from . import filters as F
from .http import make_session
from .models import Job
from .sources import make_source
from .store import Store

log = logging.getLogger("jobtracker")


@dataclass
class RunResult:
    new_matches: list[dict] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)  # company -> (listed, title matches)


def classify(job: Job, settings: dict) -> dict:
    """Run the location + experience classification on a job that has its description."""
    max_years = int(settings.get("max_required_years", 3))
    tcfg = settings.get("title") or {}
    tv = F.classify_title(job.title, tcfg.get("extra_include", []), tcfg.get("extra_exclude", []))
    head = job.location + "\n" + job.description[:3000]
    region = F.location_region(job.location)
    if region == "unknown":
        region = F.location_region(job.description[:3000])
    if region == "non_us":
        return {"level": "excluded", "reason": "outside US", "years": None, "evidence": ""}
    years, evidence = F.parse_required_years(job.description)
    level, reason = F.decide_level(tv.signal, years, max_years)
    if level == "unclear" and not settings.get("include_unclear", True):
        level = "excluded"
    return {
        "level": level,
        "reason": reason,
        "years": years,
        "evidence": evidence,
        "dfw": F.is_dfw(head),
        "remote": job.remote or F.is_remote(job.location),
        "clearance": settings.get("flag_clearance", True) and F.needs_clearance(job.description),
    }


def run(settings: dict, companies: list[dict], store: Store, only: str | None = None) -> RunResult:
    res = RunResult()
    session = make_session()
    tcfg = settings.get("title") or {}
    detail_budget = int((settings.get("browser") or {}).get("max_detail_pages_per_company", 40))

    for cfg in companies:
        if cfg.get("enabled", True) is False:
            continue
        name = cfg["name"]
        if only and only.lower() not in name.lower():
            continue
        if cfg["type"] == "browser" and not (settings.get("browser") or {}).get("enabled", True):
            continue

        alert = store.has_company(name)  # first run for a company seeds silently
        src = None
        new_for_company = 0
        try:
            src = make_source(cfg, session, settings)
            stubs = src.list_jobs()
            seen: set[str] = set()
            title_hits = 0
            budget = detail_budget if cfg["type"] == "browser" else 10_000
            for job in stubs:
                if job.key in seen:
                    continue
                seen.add(job.key)
                if store.get(job.key) is not None:
                    store.touch(job.key)
                    continue
                tv = F.classify_title(job.title, tcfg.get("extra_include", []), tcfg.get("extra_exclude", []))
                if not tv.keep:
                    store.insert(job, "excluded", tv.reason)
                    continue
                title_hits += 1
                if F.location_region(job.location) == "non_us":
                    store.insert(job, "excluded", "outside US")
                    continue
                if src.needs_details:
                    if budget <= 0:
                        seen.discard(job.key)  # not stored: retried next run
                        continue
                    budget -= 1
                    try:
                        src.fetch_details(job)
                    except Exception as e:  # keep going; classify on what we have
                        log.warning("%s: detail fetch failed for %s: %s", name, job.url, e)
                c = classify(job, settings)
                store.insert(job, c["level"], c["reason"], c["years"], c["evidence"],
                             c.get("dfw", False), c.get("remote", False), c.get("clearance", False))
                if c["level"] in ("entry", "unclear"):
                    new_for_company += 1
                    if alert:
                        row = store.get(job.key)
                        res.new_matches.append(dict(row))
            if stubs:
                closed = store.mark_closed(name, seen)
                log.info("%s: %d listed, %d title matches, %d new matches, %d closed",
                         name, len(stubs), title_hits, new_for_company, closed)
            else:
                log.warning("%s: 0 jobs listed (check the config with `check`)", name)
            res.counts[name] = (len(stubs), title_hits)
            store.log_run(name, True, len(stubs), new_for_company)
        except Exception as e:
            log.error("%s: %s", name, e)
            res.errors[name] = str(e)
            store.log_run(name, False, 0, 0, str(e))
        finally:
            store.commit()
            if src is not None:
                src.close()
    return res


def check(settings: dict, companies: list[dict], only: str | None = None) -> list[tuple[str, str, int, int, list[str]]]:
    """Dry run: list jobs per company without touching the database."""
    session = make_session()
    tcfg = settings.get("title") or {}
    rows = []
    for cfg in companies:
        name = cfg["name"]
        if only and only.lower() not in name.lower():
            continue
        src = None
        try:
            src = make_source(cfg, session, settings)
            stubs = src.list_jobs()
            hits = [j.title for j in stubs
                    if F.classify_title(j.title, tcfg.get("extra_include", []), tcfg.get("extra_exclude", [])).keep]
            rows.append((name, "OK" if stubs else "EMPTY", len(stubs), len(hits), hits[:5]))
        except Exception as e:
            rows.append((name, f"FAIL: {str(e)[:120]}", 0, 0, []))
        finally:
            if src is not None:
                src.close()
    return rows
