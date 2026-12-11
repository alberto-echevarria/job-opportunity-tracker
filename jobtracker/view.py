"""Turn stored facts into what you see: level, states, and whether a job matches
the current search settings."""
from __future__ import annotations

from . import filters as F

REMOTE, UNSPECIFIED = "REMOTE", "US"  # pseudo-states for the state filter


def annotate(row: dict, s: dict) -> dict:
    """Add level, states, match (level + US) and state_ok (state filter) to a stored row."""
    tv = F.classify_title(row["title"], s, row["company"])
    loc = row.get("location") or ""
    states = F.extract_states(loc)
    stored_region = row.get("region") or ""
    if states or F.is_us(loc) or stored_region == "us":
        region = "us"
    elif F.location_region(loc) == "non_us" or stored_region == "non_us":
        region = "non_us"
    else:
        region = "unknown"
    if not tv.keep:
        level, match = "", False
    else:
        if F.title_needs_details(tv.signal) and not row.get("details_done"):
            years = None  # not read yet: title decides until the next run reads it
        else:
            years = row.get("req_years")
        level = F.band(tv.signal, years, s)
        wanted = level in s["levels"] or (level == "unclear" and s["include_unclear"])
        # US only means the location must be recognisably in the US, not merely "not obviously abroad"
        match = wanted and (region == "us" or not s["us_only"])
    tags = list(states) or ([UNSPECIFIED] if region == "us" else [])
    if row.get("remote") or F.is_remote(loc):
        tags.append(REMOTE)
    chosen = set(s.get("states") or [])
    row = dict(row)
    row.update(level=level, match=match, region=region, states=tags,
               state_ok=not chosen or bool(chosen.intersection(tags)))
    return row


def matches(rows: list[dict], s: dict, allowed: list[str] | set[str] | None = None,
            apply_states: bool = True) -> list[dict]:
    """Rows matching the settings. `allowed` = company names still configured (removed
    companies' old jobs are hidden). apply_states=False leaves the state filter to the page,
    which filters client-side so it can show counts for every state."""
    disabled = set(s.get("disabled_companies") or [])
    allowed = set(allowed) if allowed is not None else None
    out = []
    for r in rows:
        if r["company"] in disabled or (allowed is not None and r["company"] not in allowed):
            continue
        a = annotate(r, s)
        if a["match"] and (a["state_ok"] or not apply_states):
            out.append(a)
    return out
