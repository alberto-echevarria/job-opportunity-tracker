from __future__ import annotations

from ..models import Job
from .base import Source

API = "https://api.ashbyhq.com/posting-api/job-board/{slug}"


class AshbySource(Source):
    """Public Ashby posting API (OpenAI, ...). Descriptions come with the list."""

    needs_details = False

    def list_jobs(self) -> list[Job]:
        r = self.s.get(API.format(slug=self.cfg["slug"]), timeout=90)
        r.raise_for_status()
        out = []
        for j in r.json().get("jobs", []):
            if j.get("isListed") is False:
                continue
            locs = [j.get("location") or ""]
            for sl in j.get("secondaryLocations") or []:
                locs.append(sl.get("location") or "")
            out.append(
                Job(
                    company=self.name,
                    source_id=str(j.get("id")),
                    title=(j.get("title") or "").strip(),
                    url=j.get("jobUrl") or j.get("applyUrl") or "",
                    location="; ".join(x for x in locs if x),
                    posted=(j.get("publishedAt") or "")[:10],
                    description=j.get("descriptionPlain") or "",
                    remote=bool(j.get("isRemote")),
                )
            )
        return out
