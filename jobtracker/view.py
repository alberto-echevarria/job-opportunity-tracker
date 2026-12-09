"""Turn stored facts into what you see: level per job, and whether it matches
the current search settings."""
from __future__ import annotations

from . import filters as F


def annotate(row: dict, s: dict) -> dict:
    """Add `level` and `match` to a stored job row."""
    tv = F.classify_title(row["title"], s, row["company"])
    region = row.get("region") or F.location_region(row.get("location") or "")
    if not tv.keep:
        level, match = "", False
    else:
        if F.title_needs_details(tv.signal) and not row.get("details_done"):
            years = None  # not read yet: title decides until the next run reads it
        else:
            years = row.get("req_years")
        level = F.band(tv.signal, years, s)
        wanted = level in s["levels"] or (level == "unclear" and s["include_unclear"])
        match = wanted and not (s["us_only"] and region == "non_us")
    row = dict(row)
    row["level"], row["match"] = level, match
    return row


def matches(rows: list[dict], s: dict, disabled: set[str] | None = None) -> list[dict]:
    disabled = disabled if disabled is not None else set(s.get("disabled_companies") or [])
    out = []
    for r in rows:
        if r["company"] in disabled:
            continue
        a = annotate(r, s)
        if a["match"]:
            out.append(a)
    return out
