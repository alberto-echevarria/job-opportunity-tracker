from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Job:
    company: str
    source_id: str
    title: str
    url: str
    location: str = ""
    posted: str = ""
    description: str = ""  # transient: used for classification, not stored in full
    remote: bool = False
    extra: dict = field(default_factory=dict)  # source-specific data (e.g. Workday path)

    @property
    def key(self) -> str:
        return f"{self.company}:{self.source_id}"
