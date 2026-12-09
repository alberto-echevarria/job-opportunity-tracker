from __future__ import annotations

from ..http import html_to_text, polite_sleep
from ..models import Job
from .base import Source


class WorkdaySource(Source):
    """Workday 'cxs' JSON API used by the public careers page (NVIDIA, AT&T, Comcast, ...).

    Config: host (e.g. nvidia.wd5.myworkdayjobs.com), tenant (nvidia),
    site (NVIDIAExternalCareerSite). All three appear in the careers page URL:
    https://<host>/<site>  and the tenant is the first label of the host.
    """

    PAGE = 20  # Workday caps page size at 20

    @property
    def base(self) -> str:
        c = self.cfg
        tenant = c.get("tenant") or c["host"].split(".")[0]
        return f"https://{c['host']}/wday/cxs/{tenant}/{c['site']}"

    def list_jobs(self) -> list[Job]:
        out: dict[str, Job] = {}
        max_results = int(self.cfg.get("max_results_per_query", 200))
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        bar = self.search_bar()
        for q in self.queries:
            offset, total = 0, None
            while True:
                body = {
                    "appliedFacets": self.cfg.get("facets", {}),
                    "limit": self.PAGE,
                    "offset": offset,
                    "searchText": q,
                }
                r = self.s.post(f"{self.base}/jobs", json=body, headers=headers, timeout=45)
                r.raise_for_status()
                data = r.json()
                if total is None:  # Workday only reports total on the first page
                    total = int(data.get("total") or 0)
                posts = data.get("jobPostings") or []
                for p in posts:
                    path = p.get("externalPath")
                    if not path:
                        continue
                    sid = path.rsplit("_", 1)[-1] if "_" in path else path
                    out[sid] = Job(
                        company=self.name,
                        source_id=sid,
                        title=(p.get("title") or "").strip(),
                        url=f"https://{self.cfg['host']}/en-US/{self.cfg['site']}{path}",
                        location=p.get("locationsText") or "",
                        posted=p.get("postedOn") or "",
                        extra={"path": path},
                    )
                offset += self.PAGE
                if not posts or offset >= total or offset >= max_results:
                    break
                polite_sleep(self.delay)
            bar.step(f"'{q}' ({len(out)} jobs so far)")
            polite_sleep(self.delay)
        bar.done()
        return list(out.values())

    def fetch_details(self, job: Job) -> Job:
        polite_sleep(self.delay / 2)
        r = self.s.get(f"{self.base}{job.extra['path']}", headers={"Accept": "application/json"}, timeout=30)
        r.raise_for_status()
        info = (r.json() or {}).get("jobPostingInfo") or {}
        job.description = html_to_text(info.get("jobDescription") or "")
        locs = [info.get("location") or ""] + list(info.get("additionalLocations") or [])
        locs = [x for x in locs if x]
        if locs:
            job.location = "; ".join(locs)
        if info.get("remoteType"):
            job.remote = "remote" in str(info["remoteType"]).lower()
        job.url = info.get("externalUrl") or job.url
        return job
