from __future__ import annotations

from datetime import datetime, timezone

from ..http import html_to_text
from ..models import Job
from .base import Source

API = "https://api.lever.co/v0/postings/{slug}?mode=json"


class LeverSource(Source):
    """Public Lever postings API. No company in the default list uses it yet,
    but many mid-size infra companies do, so it is here for additions."""

    needs_details = False

    def list_jobs(self) -> list[Job]:
        r = self.s.get(API.format(slug=self.cfg["slug"]), timeout=60)
        r.raise_for_status()
        out = []
        for j in r.json():
            cats = j.get("categories") or {}
            parts = [j.get("descriptionPlain") or ""]
            for lst in j.get("lists") or []:
                parts.append(lst.get("text", ""))
                parts.append(lst.get("content", ""))
            parts.append(j.get("additionalPlain") or "")
            created = j.get("createdAt")
            posted = (
                datetime.fromtimestamp(created / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
                if created
                else ""
            )
            out.append(
                Job(
                    company=self.name,
                    source_id=str(j.get("id")),
                    title=(j.get("text") or "").strip(),
                    url=j.get("hostedUrl") or "",
                    location=cats.get("location") or "",
                    posted=posted,
                    description=html_to_text("\n".join(parts)),
                    remote=(j.get("workplaceType") == "remote"),
                )
            )
        return out
