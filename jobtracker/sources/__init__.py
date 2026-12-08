from __future__ import annotations

from .amazon import AmazonSource
from .ashby import AshbySource
from .base import Source
from .browser import BrowserSource
from .greenhouse import GreenhouseSource
from .lever import LeverSource
from .workday import WorkdaySource

REGISTRY: dict[str, type[Source]] = {
    "greenhouse": GreenhouseSource,
    "ashby": AshbySource,
    "lever": LeverSource,
    "workday": WorkdaySource,
    "amazon": AmazonSource,
    "browser": BrowserSource,
}


def make_source(cfg: dict, session, settings: dict) -> Source:
    kind = cfg.get("type")
    if kind not in REGISTRY:
        raise ValueError(f"{cfg.get('name')}: unknown source type {kind!r}")
    return REGISTRY[kind](cfg, session, settings)
