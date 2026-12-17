# Job Opportunity Tracker — notes for Claude Code

Personal tool for its author, Alberto (network engineering student based in
Dallas–Fort Worth). It scans the careers sites of ~31 big tech, telecom, defense and
finance companies for **entry-level / junior network engineering roles in the US**,
stores them in SQLite, alerts on new matches, and serves a local web app to browse,
filter and track applications. It is also a public portfolio project on GitHub
(`alberto-echevarria/job-opportunity-tracker`), so keep code and README presentable.

## Commands

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium     # browser sources
source .venv/bin/activate
python -m pytest -q                                  # must stay green (87 tests)
python -m jobtracker serve                           # web app, http://127.0.0.1:8088
python -m jobtracker run                             # one scan (live progress bar in a TTY)
python -m jobtracker check --company meta            # dry-run one source, saves nothing
python -m jobtracker list --level entry              # matches with links
sh deploy/macos/install.sh                           # launchd: scans 07:40/17:40 + always-on web app
```

Local, untracked files (never commit): `config.yaml` (infra + alert settings),
`.env` (SMTP/Discord/Telegram secrets), `search.yaml` (levels, keywords, states,
disabled companies — written by the web UI), `data/jobs.db`, `data/progress.json`,
`data/debug/`, `logs/`, `output/`.

## Architecture

```
jobtracker/
  __main__.py   CLI (run, serve, check, report, list, mark, test-notify); loads config/search/companies
  tracker.py    scan loop: list jobs per company -> store facts -> read new postings -> alert
  sources/      one adapter per backend; all return models.Job stubs, fetch_details() fills text
    greenhouse.py ashby.py lever.py   public job-board JSON APIs (whole board, filter locally)
    workday.py                        Workday "cxs" JSON API (20 per page; total only on page 1)
    amazon.py                         amazon.jobs search.json
    browser.py                        Playwright for sites without an API (Google, Meta, Apple, ...)
  filters.py    title relevance + seniority signal, years-of-experience parser, US states,
                location cleanup ("Learn more about ..." titles, icon names)
  view.py       derives level / match / states from stored facts at view time
  store.py      SQLite; small idempotent migrations run on every open
  settings.py   search.yaml defaults + validation
  server.py     http.server web app + JSON API (/api/jobs, /api/run, /api/settings, /api/status, ...)
  report.py     the single-page HTML/JS UI (template string) + CSV export
  progress.py   terminal bar + data/progress.json for the web Refresh panel
  notify.py     email / Discord / Telegram alerts
  runlock.py    pid lock so scheduled run, "Refresh" and terminal runs never overlap
companies.yaml  the company list (type + slug/host/site or search_url/link_pattern)
```

## Design decisions (keep them unless Alberto asks otherwise)

- **Store facts, derive decisions.** Rows hold title, location, region, req_years,
  evidence, flags. Level (intern/entry/junior/mid/senior/unclear) and "match" are
  computed in `view.annotate` from current settings, so changing levels, keywords or
  states updates the list without rescanning.
- **Inclusive experience parsing.** `parse_required_years` takes the *lowest* "N+ years
  of experience" in the required-qualifications section. Title vs years disagreement ->
  the lower level wins. Known weakness: "5+ yrs networking, 1+ yr Python" reads as 1.
- **Strict US-only:** a job must have a recognisably US location (state, US city, "USA",
  "Remote - US"); bare "Remote" is dropped. State filter pseudo-tags: `REMOTE`, `US`
  (US but no state given).
- **ignore_title_numbers** (search.yaml): companies whose I/II/III titles don't match
  usual seniority (JPMorgan Chase "III" ~ 3 yrs) — years decide instead.
- **First scan of a company seeds silently** (no alerts); later scans alert on new matches.
- Intern/senior titles are not opened (title decides); others are read once, ever.
- Companies removed from companies.yaml are hidden (their old rows stay in the DB).
- **Browser sources** find job cards by walking up from each job link until just before
  the element that contains another job's link; titles come from link text, aria-label,
  or the card's heading/`[class*=title]`. They wait up to 20 s for links, and on failure
  raise with HTTP status + page title and save `data/debug/<company>.png/.html`.
- SQLite + Python's sqlite3: always commit after DML (even 0-row UPDATEs open a write
  transaction and lock other connections — this caused a real bug). Close Stores
  opened per web request.
- Row tints: Applied = pale green, Rejected / Not a good match = pale red, with a 4px
  colored left edge. Keep fills pale for readability.

## Status of sources (Dec 2026)

- Working/verified: Amazon, NVIDIA, SpaceX, OpenAI, xAI, CoreWeave, AT&T (+ Early
  Career), Comcast, Capital One, Lockheed Martin, AMD, Citi, Google (title/location fix).
- Fixed from debug pages, re-check with `check`: **Meta** (links are
  `/profile/job_details/<id>`), **Oracle** (empty overlay link, title in separate element).
- **Tesla:** HTTP 403 (bot protection). Option tried: `browser.channel: chrome` in
  config.yaml. If still 403, disable it rather than evading their protection.
- Marked `verify` in companies.yaml (never confirmed live): Anthropic, Cloudflare, Intel,
  Salesforce, HPE, Microsoft, Apple, Netflix, Cisco, Verizon, T-Mobile, Nokia, Ericsson,
  JPMorgan Chase. Use Settings -> Test or `check --company`.

## Open ideas / backlog

- Amazon matched 91/112 titles on the first run — likely the lowest-figure rule; consider
  per-source or "max in required section" parsing after reviewing evidence quotes.
- Portfolio polish: MIT LICENSE, README screenshots of the list and Settings pages.

## Maintainer preferences

- He runs macOS with zsh: commands given to him must not contain `#` comments (zsh
  doesn't treat them as comments in pasted input), and file names with spaces need quotes.
- Expand acronyms on first use; concise, technically precise answers with honest
  trade-offs; don't oversize solutions.
- Git: feature branch -> he fast-forwards main (`git merge --ff-only`) -> push. Run
  `git pull --rebase` before pushing if he edited on github.com. Never force-push.
- Run the tests before every commit; for UI changes, check the page in a real browser.
