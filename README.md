# netjob-tracker

Tracks entry-level network engineer openings (roles asking for 3 years of experience or less) at big tech and telecom companies. It reads each company's own careers site rather than LinkedIn or Indeed. It stores what it sees in SQLite, alerts you about new matches by email, Discord or Telegram, and keeps a filterable list you can open in a browser.

## How it works

Every company publishes jobs through an ATS (Applicant Tracking System), and each ATS exposes jobs differently, so the tracker has one adapter per backend:

| Adapter | Companies (default list) | How |
|---|---|---|
| `greenhouse`, `ashby`, `lever` | SpaceX, OpenAI, Anthropic, xAI, CoreWeave, Cloudflare, Databricks, Roblox | Public job-board JSON APIs, whole board downloaded and filtered locally |
| `workday` | NVIDIA, AT&T (+ early-career portal), Comcast, Intel, Salesforce, Equinix, HPE/Juniper | The JSON API behind each Workday careers page |
| `amazon` | Amazon / AWS | amazon.jobs search JSON |
| `browser` | Google, Meta, Apple, Microsoft, Tesla, Netflix, Oracle, Cisco, Verizon, T-Mobile, Nokia, Ericsson | Headless Chromium (Playwright) loads the public search page and job pages |

For each new job the pipeline does this:

1. Title filter. The title must be a network engineering role. Senior, staff, principal, lead, manager, architect and level III+ titles are dropped, and so are sales, technician and intern roles. Titles with junior, associate, I, II or new-grad signals are marked as entry level straight away.
2. Location. Clearly non-US postings are dropped. DFW (Dallas–Fort Worth) locations get a purple DFW tag and sort first in alerts.
3. Experience. The tracker reads the required-qualifications section and takes the lowest "N+ years of experience" figure. A figure of `max_required_years` (default 3) or less marks the job as entry. A higher figure excludes it. If no figure is found, the job is marked unclear and kept, because many big-tech "Network Engineer" postings state no level.

Jobs are only fetched in full the first time they're seen. Later runs only check that they're still listed. A job that disappears is marked closed.

## Setup (Ubuntu server or Mac)

```bash
git clone <your repo> ~/netjob-tracker   # or unzip it there
cd ~/netjob-tracker
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install --with-deps chromium   # only needed for browser sources
cp config.example.yaml config.yaml
cp .env.example .env && chmod 600 .env             # fill in the alert secrets you use
```

Check every source once before the first real run:

```bash
python -m jobtracker check                 # all companies
python -m jobtracker check --company nokia # one company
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

## Schedule it (systemd, twice a day)

```bash
mkdir -p ~/.config/systemd/user
cp deploy/jobtracker.service deploy/jobtracker.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now jobtracker.timer
loginctl enable-linger $USER          # keep user timers running when you're logged out
journalctl --user -u jobtracker -f    # logs
```

Cron works too: `40 7,17 * * * cd ~/netjob-tracker && .venv/bin/python -m jobtracker run >> run.log 2>&1`

## Browse and track applications

```bash
python -m jobtracker serve --host <tailscale-ip> --port 8088
```

This page reads live from the database, and each row has a status menu (new, interested, applied, ignored) that saves as you change it. `deploy/jobtracker-web.service` keeps it running. The server has no login, so bind it to localhost or your Tailscale IP, never to a public address.

Terminal alternatives:

```bash
python -m jobtracker list --entry-only
python -m jobtracker mark "AT&T:R-123456" applied --notes "referral from X"
```

`output/jobs.csv` is rewritten after every run if you prefer a spreadsheet.

## Tuning

- `max_required_years`: raise it to 4 to catch roles that ask for "3–5 years", where recruiters are often flexible.
- `include_unclear: false` shows only roles that are clearly entry level.
- `notify.only_dfw: true` alerts only for DFW or remote roles while still tracking the whole US.
- `title.extra_exclude: ["\\(government\\)"]` drops government-contract roles. Many of AT&T's network roles are government roles that require a security clearance, and they get a `clearance` tag.
- To add search terms, edit `queries`. These affect Workday and Amazon, which search on their side.

## Adding a company or fixing a source

- Greenhouse / Ashby / Lever: open the company's job board. The slug is the name in the URL (`boards.greenhouse.io/<slug>`, `jobs.ashbyhq.com/<slug>`, `jobs.lever.co/<slug>`).
- Workday: if the careers URL looks like `https://<tenant>.wd5.myworkdayjobs.com/<site>`, then `host` is `<tenant>.wd5.myworkdayjobs.com` and `site` is `<site>`.
- Browser: search the careers site for "network engineer" and copy the results URL, replacing the search term with `{query}` (and the page number with `{page}` if the URL has one). Open one job and write a regex that matches its URL as `link_pattern`. If the site loads results while you scroll, leave `{page}` out and set `scrolls`.

Run `check --company <name>` after any change.

## Known limits

- Browser sources depend on each site's page layout. They're slower and break more easily than the API sources, so look at "Source health" at the bottom of the web page now and then.
- Tesla often blocks headless browsers with HTTP 403. If `check --company tesla` fails, set `browser.headless: false` and run under a virtual display (`xvfb-run python -m jobtracker run`). If that also fails, disable Tesla and check its site by hand.
- The years-of-experience parser is a heuristic. The evidence quote under each role shows what it read, so you can check it quickly.
- Keep the volume polite. The defaults (twice a day, about 1.5 s between requests) are personal-use levels. Some careers sites restrict automated access in their terms of use.

## Tests

```bash
python -m pytest -q
```
