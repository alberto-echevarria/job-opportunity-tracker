from __future__ import annotations

from ..http import html_to_text, polite_sleep
from ..models import Job
from .base import Source

API = "https://www.amazon.jobs/en/search.json"


class AmazonSource(Source):
    """amazon.jobs search endpoint (Amazon + AWS). Qualifications come with the list."""

    needs_details = False

    def list_jobs(self) -> list[Job]:
        out: dict[str, Job] = {}
        max_results = int(self.cfg.get("max_results_per_query", 300))
        bar = self.search_bar()
        for q in self.queries:
            offset = 0
            while offset < max_results:
                params = {
                    "base_query": q,
                    "country": self.cfg.get("country", "USA"),
                    "result_limit": 100,
                    "offset": offset,
                    "sort": "recent",
                }
                r = self.s.get(API, params=params, timeout=45)
                r.raise_for_status()
                data = r.json()
                jobs = data.get("jobs") or []
                for j in jobs:
                    sid = str(j.get("id_icims") or j.get("id"))
                    desc = (
                        "BASIC QUALIFICATIONS\n"
                        + html_to_text(j.get("basic_qualifications") or "")
                        + "\nPREFERRED QUALIFICATIONS\n"
                        + html_to_text(j.get("preferred_qualifications") or "")
                        + "\n"
                        + html_to_text(j.get("description") or "")
                    )
                    out[sid] = Job(
                        company=self.name,
                        source_id=sid,
                        title=(j.get("title") or "").strip(),
                        url="https://www.amazon.jobs" + (j.get("job_path") or ""),
                        location=j.get("normalized_location") or j.get("location") or "",
                        posted=" ".join((j.get("posted_date") or "").split()),
                        description=desc,
                    )
                hits = int(data.get("hits") or 0)
                offset += 100
                if not jobs or offset >= hits:
                    break
                polite_sleep(self.delay)
            bar.step(f"'{q}' ({len(out)} jobs so far)")
            polite_sleep(self.delay)
        bar.done()
        return list(out.values())
