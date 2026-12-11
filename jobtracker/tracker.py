from __future__ import annotations

import logging
from dataclasses import dataclass, field

from . import filters as F
from .http import make_session
from .models import Job
from . import progress as P
from .progress import LiveState, Progress, status
from .sources import make_source
from .store import Store
from .view import annotate

log = logging.getLogger("jobtracker")


@dataclass
class RunResult:
    new_matches: list[dict] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)  # company -> (listed, relevant)


def read_posting(job: Job, flag_clearance: bool = True) -> dict:
    """Facts from a posting's text (call after fetch_details)."""
    region = F.location_region(job.location)
    if region == "unknown":
        region = F.location_region(job.description[:3000])
    years, evidence = F.parse_required_years(job.description)
    head = job.location + "\n" + job.description[:3000]
    return {
        "years": years,
        "evidence": evidence,
        "region": region,
        "dfw": F.is_dfw(head),
        "remote": job.remote or F.is_remote(job.location),
        "clearance": flag_clearance and F.needs_clearance(job.description),
    }


def selected_companies(companies: list[dict], search: dict, config: dict, only: str | None) -> list[dict]:
    disabled = set(search.get("disabled_companies") or [])
    out = []
    for cfg in companies:
        if cfg.get("enabled", True) is False or cfg["name"] in disabled:
            continue
        if only and only.lower() not in cfg["name"].lower():
            continue
        if cfg["type"] == "browser" and not (config.get("browser") or {}).get("enabled", True):
            continue
        out.append(cfg)
    return out


def run(config: dict, search: dict, companies: list[dict], store: Store, only: str | None = None,
        on_company_done=None, progress_path=None) -> RunResult:
    """config = infrastructure settings (config.yaml); search = what to look for (search.yaml)."""
    res = RunResult()
    session = make_session()
    src_settings = {**config, "queries": search["search_keywords"], "browser_queries": search["browser_keywords"]}
    detail_budget = int((config.get("browser") or {}).get("max_detail_pages_per_company", 40))
    flag_clear = config.get("flag_clearance", True)
    selected = selected_companies(companies, search, config, only)
    live = LiveState(progress_path, selected) if progress_path else None
    P.LIVE = live

    for idx, cfg in enumerate(selected, 1):
        name = cfg["name"]
        tag = f"[{idx}/{len(selected)}] {name}"
        status(f"{tag} ({cfg['type']}): listing jobs...")
        P.CURRENT = name
        if live:
            live.begin(name)
        alert = store.has_company(name)  # first run for a company seeds silently
        src = None
        bar = None
        new_for_company = 0
        try:
            src = make_source(cfg, session, src_settings)
            src.tag = tag
            stubs = src.list_jobs()
            seen: set[str] = set()
            relevant = 0
            budget = detail_budget if cfg["type"] == "browser" else 10_000

            # pass 1: store every listed job; queue relevant ones whose text we still need
            todo: list[Job] = []
            fresh: set[str] = set()
            for job in stubs:
                if job.key in seen:
                    continue
                seen.add(job.key)
                row = store.get(job.key)
                region = F.location_region(job.location)
                if row is None:
                    store.insert(job, region, F.is_dfw(job.location), job.remote or F.is_remote(job.location))
                    fresh.add(job.key)
                else:
                    store.touch(job.key)
                tv = F.classify_title(job.title, search, name)
                if not tv.keep:
                    continue
                relevant += 1
                if row is not None and row["details_done"]:
                    continue
                if search["us_only"] and region == "non_us":
                    continue
                if not F.title_needs_details(tv.signal):
                    # intern/senior: the title decides the level, no need to open the posting
                    if job.key in fresh:
                        a = annotate(dict(store.get(job.key)), search)
                        if a["match"] and a["state_ok"]:
                            new_for_company += 1
                            if alert:
                                res.new_matches.append(a)
                    continue
                if src.needs_details and budget <= 0:
                    continue  # picked up next run
                budget -= 1
                todo.append(job)

            # pass 2: read each queued posting, store the facts
            bar = Progress(f"{tag}: reading new postings", len(todo))
            for job in todo:
                if src.needs_details:
                    try:
                        src.fetch_details(job)
                    except Exception as e:  # keep going; store what we have
                        log.warning("%s: could not read %s: %s", name, job.url, e)
                bar.step(job.title)
                f = read_posting(job, flag_clear)
                store.save_details(job, f["years"], f["evidence"], f["region"], f["dfw"], f["remote"],
                                   f["clearance"])
                a = annotate(dict(store.get(job.key)), search)
                if a["match"] and a["state_ok"]:
                    new_for_company += 1
                    if alert:
                        res.new_matches.append(a)
            bar.done()
            if stubs:
                closed = store.mark_closed(name, seen)
                status(f"{tag}: done. {len(stubs)} listed, {relevant} relevant titles, "
                       f"{new_for_company} new matches, {closed} closed")
            else:
                log.warning("%s: 0 jobs listed (check the config with `check`)", tag)
            res.counts[name] = (len(stubs), relevant)
            store.log_run(name, True, len(stubs), new_for_company)
            if live:
                live.end(name, True, listed=len(stubs), relevant=relevant, new=new_for_company,
                         closed=closed if stubs else 0)
        except Exception as e:
            if bar is not None:
                bar.done()
            status(f"{tag}: FAILED {e}")
            res.errors[name] = str(e)
            store.log_run(name, False, 0, 0, str(e))
            if live:
                live.end(name, False, error=str(e)[:200])
        finally:
            store.commit()
            if src is not None:
                src.close()
            if on_company_done:
                on_company_done()
    P.LIVE = P.CURRENT = None
    if live:
        total_new = sum(c["new"] for c in live.state["companies"])
        failed = sum(c["state"] == "failed" for c in live.state["companies"])
        live.finish(f"{total_new} new match{'' if total_new == 1 else 'es'}"
                    + (f", {failed} compan{'y' if failed == 1 else 'ies'} failed" if failed else ""))
    return res


def check(config: dict, search: dict, companies: list[dict], only: str | None = None):
    """Dry run: list jobs per company without touching the database.
    Returns (name, status, listed, relevant, sample_titles)."""
    session = make_session()
    src_settings = {**config, "queries": search["search_keywords"], "browser_queries": search["browser_keywords"]}
    rows = []
    for cfg in companies:
        name = cfg["name"]
        if only and only.lower() not in name.lower():
            continue
        src = None
        try:
            src = make_source(cfg, session, src_settings)
            stubs = src.list_jobs()
            hits = [j.title for j in stubs if F.classify_title(j.title, search, name).keep]
            rows.append((name, "OK" if stubs else "EMPTY", len(stubs), len(hits), hits[:5]))
        except Exception as e:
            rows.append((name, f"FAIL: {str(e)[:160]}", 0, 0, []))
        finally:
            if src is not None:
                src.close()
    return rows
