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
  wait_for_links_s  how long to wait for job links to appear (default 20; slow sites need it)

When a page yields no job links, a screenshot and the HTML are saved to
data/debug/<company>.png/.html and the error says what page loaded (bot check,
cookie wall, changed layout...).
"""
from __future__ import annotations

import re
from urllib.parse import quote

from pathlib import Path

from ..filters import clean_location, clean_title
from ..http import BROWSER_UA, polite_sleep
from ..models import Job
from ..progress import Progress
from .base import Source

COLLECT_JS = r"""
([src, flags]) => {
  // For every job link, find its "card": walk up from the link while the box still
  // contains no *other* job's link. Read the title from the link, its aria-label, or
  // the card's heading / "title" element (Oracle uses an empty overlay link).
  const re = new RegExp(src, flags);
  const base = h => h.split(/[?#]/)[0];
  const jobLinks = [...document.querySelectorAll('a[href]')].filter(a => re.test(a.href));
  return jobLinks.map(a => {
    let card = a, up = a.parentElement;
    for (let i = 0; i < 8 && up && up !== document.body; i++, up = up.parentElement) {
      const others = [...up.querySelectorAll('a[href]')].some(x => re.test(x.href) && base(x.href) !== base(a.href));
      if (others) break;
      card = up;
    }
    const h = card.querySelector('h1,h2,h3,h4,[role="heading"],[class*="title" i]');
    return {
      href: a.href,
      text: (a.innerText || '').trim(),
      aria: (a.getAttribute('aria-label') || a.getAttribute('title') || '').trim(),
      heading: h ? (h.innerText || '').trim() : '',
      card: (card.innerText || '').trim().slice(0, 500)
    };
  });
}
"""

GENERIC = {"learn more", "apply", "apply now", "view job", "see details", "details", "more", "read more"}


def _usable(t: str) -> bool:
    # icon fonts put names like "arrow_forward" in the link text
    return 4 <= len(t) <= 160 and t.lower() not in GENERIC and not re.fullmatch(r"[a-z]+(_[a-z]+)+", t)


def _pick_title(item: dict) -> str:
    """Links are often 'Learn more about <title>' (Google), icon-only, or 'View job'."""
    text = clean_title((item.get("text") or "").split("\n")[0])
    aria = clean_title(item.get("aria") or "")
    head = clean_title((item.get("heading") or "").split("\n")[0])
    if head and any(c and head in c for c in (text, aria)):
        return head  # the card heading agrees with the link: most reliable
    for c in (text, aria, head):
        if _usable(c):
            return c
    card = (item.get("card") or "").split("\n")
    return clean_title(card[0]) if card else ""


def _js_regex(pattern: str) -> tuple[str, str]:
    """Python regex -> (JS source, flags); handles a leading (?i)."""
    if pattern.startswith("(?i)"):
        return pattern[4:], "i"
    return pattern, ""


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
            # channel "chrome" uses your installed Google Chrome instead of the bundled Chromium
            self._browser = self._pw.chromium.launch(headless=bcfg.get("headless", True),
                                                     channel=bcfg.get("channel") or None)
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
        self._status = resp.status if resp is not None else None
        if resp is not None and resp.status in (401, 403, 429):
            shot = self._save_debug(page)
            raise RuntimeError(f"HTTP {resp.status} from {url}: the site is blocking automated browsers"
                               + (f" (screenshot: {shot})" if shot else ""))
        return page

    def _wait_for_links(self, page, pattern: str) -> None:
        src, flags = _js_regex(pattern)
        try:
            page.wait_for_function(
                "([src, flags]) => { const re = new RegExp(src, flags);"
                " return [...document.querySelectorAll('a[href]')].some(a => re.test(a.href)); }",
                arg=[src, flags], timeout=int(float(self.cfg.get("wait_for_links_s", 20)) * 1000))
        except Exception:
            pass  # handled by the caller: no links -> diagnostics

    def _save_debug(self, page) -> str:
        d = self.settings.get("debug_dir")
        if not d:
            return ""
        try:
            Path(d).mkdir(parents=True, exist_ok=True)
            slug = "".join(ch if ch.isalnum() else "-" for ch in self.name.lower()).strip("-")
            png = Path(d) / f"{slug}.png"
            page.screenshot(path=str(png), full_page=False)
            (Path(d) / f"{slug}.html").write_text(page.content(), encoding="utf-8")
            return str(png)
        except Exception:
            return ""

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
        first_failure = ""
        linked = 0
        bar = Progress(f"{self.tag}: loading search pages", len(self.queries) * pages)
        for q in self.queries:
            for p in range(start, start + pages):
                bar.step(f"'{q}' page {p} ({len(out)} jobs so far)")
                url = tmpl.format(query=quote(q), page=p)
                page = self._load(url)
                self._wait_for_links(page, self.cfg["link_pattern"])
                if not paged:
                    for _ in range(int(self.cfg.get("scrolls", 4))):
                        page.mouse.wheel(0, 4000)
                        page.wait_for_timeout(900)
                before = len(out)
                for item in page.evaluate(COLLECT_JS, list(_js_regex(self.cfg["link_pattern"]))):
                    href = item.get("href") or ""
                    m = pattern.search(href)
                    if not m:
                        continue
                    linked += 1
                    sid = _job_id(href, m)
                    title = _pick_title(item)
                    if not title:
                        continue
                    card = " ".join((item.get("card") or "").split())
                    anchor = " ".join((item.get("text") or "").split())
                    # drop link wording like "Learn more" / icon names, but not a link that
                    # wraps the whole card (Meta) - that text holds the location
                    if anchor and not _usable(clean_title(anchor)):
                        card = card.replace(anchor, " ")
                    if self.name:
                        card = card.replace(self.name, " ")
                    loc = clean_location(card, title)
                    if sid not in out or len(title) > len(out[sid].title):
                        out[sid] = Job(
                            company=self.name,
                            source_id=sid,
                            title=title,
                            url=href.split("#")[0],
                            location=loc,
                        )
                if not out and not first_failure:
                    title = (page.title() or "").strip()[:80]
                    shot = self._save_debug(page)
                    what = (f"found {linked} job links but could not read their titles" if linked else
                            f"no job links matching {self.cfg['link_pattern']!r}")
                    first_failure = (f"{what} (HTTP {self._status}, page title: {title!r})"
                                     + (f"; screenshot: {shot}" if shot else "") + f"; url: {url}")
                if paged and len(out) == before:
                    break  # no new links on this page: stop paging
                polite_sleep(self.delay)
        bar.done()
        if not out and first_failure:
            raise RuntimeError(first_failure)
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
