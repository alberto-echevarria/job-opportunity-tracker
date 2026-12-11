"""Search settings: what to look for. Edited from the web Settings page
(`python -m jobtracker serve`) or by hand in search.yaml.

Level and keyword changes apply to the list immediately (the level of each job
is computed when you view it). Search-term changes apply from the next run.
"""
from __future__ import annotations

from pathlib import Path

import yaml

LEVELS = ["intern", "entry", "junior", "mid", "senior"]

DEFAULTS: dict = {
    # Which seniority levels to show and alert on.
    "levels": ["entry", "junior"],
    # Keep roles with no stated experience and no level in the title.
    "include_unclear": True,
    # Year bands, by the experience a posting asks for:
    #   entry  = 0..entry_max_years   (plus new-grad / associate / "I" titles)
    #   junior = ..junior_max_years   (plus "II" / junior titles)
    #   mid    = ..mid_max_years
    #   senior = above that, or senior/staff/principal/lead/manager titles
    "entry_max_years": 1,
    "junior_max_years": 3,
    "mid_max_years": 6,
    "us_only": True,
    # US states to include (two-letter codes, plus "REMOTE" and "US" for US roles with no
    # state given). Empty = all states.
    "states": [],
    # Typed into company search boxes (Workday, Amazon).
    "search_keywords": [
        "network engineer",
        "network development engineer",
        "network deployment engineer",
        "network operations engineer",
        "datacenter network",
        "network automation",
    ],
    # Typed into search boxes of browser sources (each one loads real pages, keep short).
    "browser_keywords": ["network engineer"],
    # A title must contain one of these (plus an engineering word) to count.
    "title_keywords": [
        "network", "networking", "noc", "infiniband", "backbone", "peering",
        "sd-wan", "wan", "lan", "routing", "data center interconnect",
    ],
    # Titles containing any of these are dropped.
    "title_exclude": [
        "sales", "account executive", "account manager", "recruiter", "marketing",
        "product manager", "program manager", "project manager", "technical program",
        "technician", "counsel", "attorney", "accountant", "finance", "asic", "silicon",
        "physical design", "rf design", "analog", "mechanical", "electrical engineer",
        "solutions architect", "customer success", "support specialist", "social network",
    ],
    # Titles containing these count even without a network word.
    "title_force_include": ["infrastructure engineer, data center", "datacenter infrastructure engineer"],
    "disabled_companies": [],
    # Companies whose numbered titles (I/II/III, 2/3/4) don't match the usual seniority;
    # for these the experience years in the posting decide the level instead.
    "ignore_title_numbers": ["JPMorgan Chase"],
}

HEADER = """\
# Search settings for netjob-tracker.
# Easiest way to edit: `python -m jobtracker serve` -> Settings.
# levels: any of intern, entry, junior, mid, senior.
# Level/keyword/company changes show in the list right away; search_keywords and
# browser_keywords are used from the next run.
"""

# keys that used to live in config.yaml (v0.1) and are picked up once if present
_LEGACY = {"queries": "search_keywords", "browser_queries": "browser_keywords"}


def load(path: Path, legacy_config: dict | None = None) -> dict:
    data: dict = {}
    if path.exists():
        data = yaml.safe_load(path.read_text()) or {}
    elif legacy_config:
        for old, new in _LEGACY.items():
            if legacy_config.get(old):
                data[new] = legacy_config[old]
    merged = {**DEFAULTS, **{k: v for k, v in data.items() if k in DEFAULTS}}
    merged["levels"] = [lv for lv in merged["levels"] if lv in LEVELS]
    if not path.exists():
        save(path, merged)
    return merged


def save(path: Path, data: dict) -> None:
    clean = {k: data.get(k, DEFAULTS[k]) for k in DEFAULTS}
    path.write_text(HEADER + yaml.safe_dump(clean, sort_keys=False, allow_unicode=True))


def validate(data: dict) -> dict:
    """Coerce a settings dict coming from the web form."""
    out = dict(DEFAULTS)
    out["levels"] = [lv for lv in data.get("levels", []) if lv in LEVELS]
    out["include_unclear"] = bool(data.get("include_unclear"))
    out["us_only"] = bool(data.get("us_only"))
    e, j, m = (int(data.get(k, DEFAULTS[k])) for k in ("entry_max_years", "junior_max_years", "mid_max_years"))
    if not (0 <= e <= j <= m <= 30):
        raise ValueError("year bands must satisfy 0 ≤ entry ≤ junior ≤ mid ≤ 30")
    out.update(entry_max_years=e, junior_max_years=j, mid_max_years=m)
    from .filters import STATE_CODES
    st = data.get("states") or []
    out["states"] = sorted({x.strip().upper() for x in st if x.strip().upper() in STATE_CODES | {"REMOTE", "US"}})
    for k in ("search_keywords", "browser_keywords", "title_keywords", "title_exclude",
              "title_force_include", "disabled_companies", "ignore_title_numbers"):
        v = data.get(k, [])
        if isinstance(v, str):
            v = v.splitlines()
        out[k] = [s.strip() for s in v if s and s.strip()]
    if not out["title_keywords"]:
        raise ValueError("title keywords cannot be empty")
    return out
