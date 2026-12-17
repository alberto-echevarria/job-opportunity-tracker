# Job Opportunity Tracker

Tracks network engineer openings, by default entry-level and junior roles (asking for 3 years of experience or less), at big tech, telecom, defense and finance companies. It reads each company's own careers site rather than LinkedIn or Indeed. It stores what it sees in SQLite, alerts you about new matches by email, Discord or Telegram, and keeps a filterable list you can open in a browser.

## How it works

Every company publishes jobs through an ATS (Applicant Tracking System), and each ATS exposes jobs differently, so the tracker has one adapter per backend:

| Adapter | Companies (default list) | How |
|---|---|---|
| `greenhouse`, `ashby`, `lever` | SpaceX, OpenAI, Anthropic, xAI, CoreWeave, Cloudflare | Public job-board JSON APIs, whole board downloaded and filtered locally |
| `workday` | NVIDIA, AT&T (+ early-career portal), Comcast, Capital One, Intel, Salesforce, HPE/Juniper | The JSON API behind each Workday careers page |
| `amazon` | Amazon / AWS | amazon.jobs search JSON |
| `browser` | Google, Meta, Apple, Microsoft, Tesla, Netflix, Oracle, Cisco, Verizon, T-Mobile, Nokia, Ericsson, Lockheed Martin, AMD, Citi, JPMorgan Chase | Headless Chromium (Playwright) loads the public search page and job pages |

For each listed job the tracker stores facts: the title, location, and the years of experience the posting asks for. It reads the required-qualifications section and keeps the lowest "N+ years" figure, so it errs toward including roles. Postings with intern or senior titles aren't opened, because the title already decides their level. The seniority level and whether a job matches are worked out from those facts when you view the list. That's why changing levels or keywords updates the list instantly, with no new scan.

Levels (year ranges are editable):

| Level | Rule |
|---|---|
| intern | intern, internship or co-op titles |
| entry | new grad, associate or "I" titles, or asks for 0–1 years |
| junior | junior or "II" titles, or asks for up to 3 years |
| mid | asks for up to 6 years |
| senior | senior, staff, principal, lead, manager or III+ titles, or more years |
| unclear | no level in the title and no years stated (optional) |

When the title and the years disagree (for example "Network Engineer II" asking for 5 years), the lower level wins.

## Setup (Ubuntu server or Mac)

```bash
git clone <your repo> ~/netjob-tracker   # or unzip it there
cd ~/netjob-tracker
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install --with-deps chromium   # only needed for browser sources
cp config.example.yaml config.yaml        # infrastructure + alerts; search.yaml is created on first run
cp .env.example .env && chmod 600 .env             # fill in the alert secrets you use
```

Check every source once before the first real run:

```bash
python -m jobtracker check                 # all companies
python -m jobtracker check --company nokia # one company (or the Test buttons in Settings)
```

`OK` means jobs were listed. `EMPTY` or `FAIL` means that entry in `companies.yaml` needs fixing (see "Fixing a source"). Entries marked `verify` in that file weren't confirmed when this was written.

Then do the first run:

```bash
python -m jobtracker run
```

The first run seeds the database without sending alerts, so you don't get a few hundred notifications at once. Open `output/index.html` to see everything it found. From the second run on, only new matches are alerted.

## Alerts

Enable channels in `config.yaml` under `notify:` and put the secrets in `.env`:

- Email uses SMTP (Simple Mail Transfer Protocol). With Gmail, create an app password (Google Account → Security → App passwords) and use it as `JT_SMTP_PASSWORD`.
- Discord: in a server you own, go to Channel settings → Integrations → Webhooks → New webhook, then copy the URL.
- Telegram: create a bot with @BotFather to get the token. Message the bot once, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` to read your chat id.

Run `python -m jobtracker test-notify` to confirm each channel works.

## Schedule it on macOS (launchd)

```bash
sh deploy/macos/install.sh
```

This installs two agents for the current folder: a scan at 07:40, 17:40 and at login, and the web app always on at http://127.0.0.1:8088. Remove them with `sh deploy/macos/install.sh uninstall`.

## Schedule it on Linux (systemd, twice a day)

```bash
mkdir -p ~/.config/systemd/user
cp deploy/jobtracker.service deploy/jobtracker.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jobtracker.timer
loginctl enable-linger $USER          # keep user timers running when you're logged out
journalctl --user -u jobtracker -f    # logs
```

Cron works too: `40 7,17 * * * cd ~/netjob-tracker && .venv/bin/python -m jobtracker run >> run.log 2>&1`

## The web app: list, Refresh, keywords

```bash
python -m jobtracker serve            # then open http://127.0.0.1:8088
```

- **Refresh** starts a scan and opens a live panel showing every company: waiting, searching, reading postings (with a progress bar), done (listed / relevant / new), or failed (with the error). The list below fills in as each company finishes.
- **What I'm tracking** (on the same page) shows the seniority levels and keyword lists. Click a level to turn it on or off. Remove a keyword with ×, or type one and press Enter. Level and title-keyword changes update the list immediately. Search-term changes apply from the next Refresh.
- **States** (in the filter bar) lets you tick the US states to include, plus "Remote" and "US, no state given", with the number of matches for each. The choice is saved and also applies to alerts and the CSV export. With nothing ticked, all states are shown.
- **US only** (on by default) keeps only jobs whose location is recognisably in the US. Postings that say just "Remote" with no country are left out.
- **Settings** has the rest: year ranges, US only, companies on/off with a Test button, and an "Add a company" form.
- Each row has a status menu (New, Interested, Applied, Rejected, Not a good match) that saves as you change it. Applied rows turn pale green, and Rejected or Not a good match rows turn pale red.

Everything you change is saved to `search.yaml`, which you can also edit by hand. The server has no login, so keep it on localhost or your Tailscale IP (`--host 100.x.y.z`).

Terminal alternatives:

```bash
python -m jobtracker run                  # scan with a live progress bar
python -m jobtracker list                 # current matches with links
python -m jobtracker list --level entry
python -m jobtracker mark "AT&T:R-123456" applied --notes "referral from X"
```

`output/index.html` (a read-only snapshot) and `output/jobs.csv` are rebuilt after each company finishes.

## Tuning

- To search more broadly, add title keywords in Settings (for example `cloud`, `infrastructure`, `sre`). Jobs already seen with those titles are read on the next run.
- `notify.only_dfw: true` in `config.yaml` alerts only for DFW or remote roles while still tracking the whole US.
- Some companies number their titles differently. JPMorgan Chase's "Engineer III" asks for about 3 years, so `ignore_title_numbers` in `search.yaml` makes the posting's stated years decide the level for the companies listed there (JPMorgan Chase by default).
- To skip government-contract roles, add `(government)` to "Drop titles containing". Many of AT&T's network roles are government contracts, and roles that need a security clearance get a `clearance` tag.

## Adding a company or fixing a source

The Settings page has an "Add a company" form that does this for you and tests the result. By hand, in `companies.yaml`:


- Greenhouse / Ashby / Lever: open the company's job board. The slug is the name in the URL (`boards.greenhouse.io/<slug>`, `jobs.ashbyhq.com/<slug>`, `jobs.lever.co/<slug>`).
- Workday: if the careers URL looks like `https://<tenant>.wd5.myworkdayjobs.com/<site>`, then `host` is `<tenant>.wd5.myworkdayjobs.com` and `site` is `<site>`.
- Browser: search the careers site for "network engineer" and copy the results URL, replacing the search term with `{query}` (and the page number with `{page}` if the URL has one). Open one job and write a regex that matches its URL as `link_pattern`. If the site loads results while you scroll, leave `{page}` out and set `scrolls`.

Run `check --company <name>` after any change.

## When a browser source fails

If Source health shows "no job links found", the error includes the HTTP status and page title, and a screenshot plus the page HTML are saved in `data/debug/<company>.png` / `.html`. Open the screenshot:

- **"Access Denied" or a bot check:** the site blocks automated browsers. Try `channel: chrome` under `browser:` in `config.yaml` (uses your installed Chrome). If it still fails, disable that company in Settings.
- **A normal results page with jobs:** the site changed its layout. Its `link_pattern` in `companies.yaml` needs updating (copy a job URL from that page).
- **A cookie banner or a blank page:** raise `wait_for_links_s` for that company.

## Known limits

- Browser sources depend on each site's page layout. They're slower and break more easily than the API sources, so look at "Source health" at the bottom of the web page now and then.
- Tesla often blocks headless browsers with HTTP 403. If `check --company tesla` fails, set `browser.headless: false` and run under a virtual display (`xvfb-run python -m jobtracker run`). If that also fails, disable Tesla and check its site by hand.
- The years-of-experience parser is a heuristic. The evidence quote under each role shows what it read, so you can check it quickly.
- Keep the volume polite. The defaults (twice a day, about 1.5 s between requests) are personal-use levels. Some careers sites restrict automated access in their terms of use.

## Tests

```bash
python -m pytest -q
```
