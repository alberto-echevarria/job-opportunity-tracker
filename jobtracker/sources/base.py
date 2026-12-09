from __future__ import annotations

from ..models import Job
from ..progress import Progress


class Source:
    """One company's careers backend.

    list_jobs() returns light stubs (title/location/url). fetch_details() is only
    called for new jobs whose title already passed the filter, so heavy pages are
    fetched sparingly.
    """

    needs_details = True

    def __init__(self, cfg: dict, session, settings: dict):
        self.cfg = cfg
        self.name = cfg["name"]
        self.s = session
        self.settings = settings
        self.delay = float(settings.get("request_delay_seconds", 1.5))
        self.tag = self.name

    def search_bar(self) -> Progress:
        return Progress(f"{self.tag}: searching", len(self.queries))

    @property
    def queries(self) -> list[str]:
        return self.cfg.get("queries") or self.settings.get("queries") or ["network engineer"]

    def list_jobs(self) -> list[Job]:
        raise NotImplementedError

    def fetch_details(self, job: Job) -> Job:
        return job

    def close(self) -> None:
        pass
