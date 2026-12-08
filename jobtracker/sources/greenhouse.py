from __future__ import annotations

from ..http import html_to_text, polite_sleep
from ..models import Job
from .base import Source

API = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"


class GreenhouseSource(Source):
    """Public Greenhouse job board API (SpaceX, Anthropic, Cloudflare, xAI, ...)."""

    def list_jobs(self) -> list[Job]:
        slug = self.cfg["slug"]
        r = self.s.get(API.format(slug=slug), timeout=60)
        r.raise_for_status()
        out = []
        for j in r.json().get("jobs", []):
            loc = (j.get("location") or {}).get("name", "")
            offices = ", ".join(o.get("name", "") for o in j.get("offices") or [] if o.get("name"))
            out.append(
                Job(
                    company=self.name,
                    source_id=str(j["id"]),
                    title=(j.get("title") or "").strip(),
                    url=j.get("absolute_url") or "",
                    location="; ".join(x for x in (loc, offices) if x),
                    posted=(j.get("first_published") or j.get("updated_at") or "")[:10],
                )
            )
        return out

    def fetch_details(self, job: Job) -> Job:
        polite_sleep(self.delay / 2)
        r = self.s.get(f"{API.format(slug=self.cfg['slug'])}/{job.source_id}", timeout=30)
        r.raise_for_status()
        job.description = html_to_text(r.json().get("content", ""))
        return job
