"""Headless-Chromium adapter for careers sites without a usable public API
(Google, Meta, Apple, Microsoft, Tesla, Verizon, T-Mobile, ...).

It only relies on two things that change rarely: the public search URL and the
URL pattern of a job page. It loads the search page, collects every link that
matches `link_pattern`, then opens each *new* job page to read its text.

Config keys:
  search_url    with {query} and optionally {page} placeholders
  link_pattern  regex matched against each link's absolute href
  pages         how many result pages to load when {page} is in search_url (default 2)
  page_start    first page number (default 1; some sites start at 0)
  scrolls       times to scroll for infinite-scroll pages (default 4)
  wait_ms       extra wait after load for client-side rendering (default 2500)
"""
from __future__ import annotations

import re
from urllib.parse import quote

from ..http import BROWSER_UA, polite_sleep
from ..models import Job
from ..progress import Progress
from .base import Source

COLLECT_JS = r"""
() => Array.from(document.querySelectorAll('a[href]')).map(a => {
  const card = a.closest('li, article, [role="listitem"], [role="row"], tr, '
    + '[class*="card" i], [class*="result" i], [class*="job" i]') || a.parentElement;
  const h = card ? card.querySelector('h1,h2,h3,h4,[role="heading"]') : null;
  return {
    href: a.href,
    text: (a.innerText || a.getAttribute('aria-label') || '').trim(),
    heading: h ? h.innerText.trim() : '',
    card: card ? card.innerText.trim().slice(0, 500) : ''
  };
})
"""

GENERIC = {"learn more", "apply", "apply now", "view job", "see details", "details", "more", "read more"}


def _pick_title(item: dict) -> str:
    text = (item.get("text") or "").split("\n")[0].strip()
    if 4 <= len(text) <= 160 and text.lower() not in GENERIC:
        return text
    head = (item.get("heading") or "").split("\n")[0].strip()
    if head:
        return head
    card = (item.get("card") or "").split("\n")
    return card[0].strip() if card else ""


def _job_id(href: str, match: re.Match) -> str:
    ids = re.findall(r"[0-9A-Fa-f]{6,}|\d{5,}|r-\d+", match.group(0))
    return ids[-1] if ids else match.group(0)


class BrowserSource(Source):
    needs_details = True
    _pw = None
    _browser = None
    _ctx = None

    def _page(self):
        if self._ctx is None:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError as e:  # pragma: no cover
                raise RuntimeError(
                    "Playwright is not installed. Run: pip install playwright && "
                    "python -m playwright install --with-deps chromium"
                ) from e
            bcfg = self.settings.get("browser") or {}
            self._pw = sync_playwright().start()
            self._browser = self._pw.chromium.launch(headless=bcfg.get("headless", True))
            self._ctx = self._browser.new_context(
                user_agent=BROWSER_UA, locale="en-US", viewport={"width": 1366, "height": 900}
            )
            self._pg = self._ctx.new_page()
        return self._pg

    def _load(self, url: str):
        page = self._page()
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        try:
            page.wait_for_load_state("networkidle", timeout=12000)
        except Exception:
            pass
        page.wait_for_timeout(int(self.cfg.get("wait_ms", 2500)))
        if resp is not None and resp.status in (401, 403, 429):
            raise RuntimeError(f"HTTP {resp.status} from {url} (site is blocking automated browsers)")
        return page

    @property
    def queries(self) -> list[str]:
        return self.cfg.get("queries") or self.settings.get("browser_queries") or ["network engineer"]

    def list_jobs(self) -> list[Job]:
        pattern = re.compile(self.cfg["link_pattern"])
        tmpl = self.cfg["search_url"]
        paged = "{page}" in tmpl
        pages = int(self.cfg.get("pages", 2)) if paged else 1
        start = int(self.cfg.get("page_start", 1))
        out: dict[str, Job] = {}
        bar = Progress(f"{self.tag}: loading search pages", len(self.queries) * pages)
        for q in self.queries:
            for p in range(start, start + pages):
                bar.step(f"'{q}' page {p} ({len(out)} jobs so far)")
                url = tmpl.format(query=quote(q), page=p)
                page = self._load(url)
                if not paged:
                    for _ in range(int(self.cfg.get("scrolls", 4))):
                        page.mouse.wheel(0, 4000)
                        page.wait_for_timeout(900)
                before = len(out)
                for item in page.evaluate(COLLECT_JS):
                    href = item.get("href") or ""
                    m = pattern.search(href)
                    if not m:
                        continue
                    sid = _job_id(href, m)
                    title = _pick_title(item)
                    if not title:
                        continue
                    card = " ".join((item.get("card") or "").split())
                    loc = card.replace(title, " ", 1)
                    anchor = " ".join((item.get("text") or "").split())
                    if anchor and anchor != title:
                        loc = loc.replace(anchor, " ", 1)
                    loc = " ".join(loc.split())[:200]
                    if sid not in out or len(title) > len(out[sid].title):
                        out[sid] = Job(
                            company=self.name,
                            source_id=sid,
                            title=title,
                            url=href.split("#")[0],
                            location=loc,
                        )
                if paged and len(out) == before:
                    break  # no new links on this page: stop paging
                polite_sleep(self.delay)
        bar.done()
        return list(out.values())

    def fetch_details(self, job: Job) -> Job:
        polite_sleep(self.delay / 2)
        page = self._load(job.url)
        try:
            text = page.inner_text("main", timeout=3000)
        except Exception:
            text = page.inner_text("body")
        job.description = text[:40000]
        # The job page usually states the location near the top.
        if not job.location or len(job.location) < 3:
            job.location = " ".join(text[:600].split())
        return job

    def close(self) -> None:
        for obj, meth in ((self._ctx, "close"), (self._browser, "close"), (self._pw, "stop")):
            try:
                if obj is not None:
                    getattr(obj, meth)()
            except Exception:
                pass
        self._ctx = self._browser = self._pw = None
