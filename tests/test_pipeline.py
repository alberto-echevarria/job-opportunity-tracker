"""Adapter + pipeline tests against recorded-shape payloads (no network)."""
import json

from jobtracker import settings, tracker
from jobtracker.report import render_html
from jobtracker.store import Store
from jobtracker.sources import make_source
from jobtracker.view import matches

SETTINGS = {"request_delay_seconds": 0, "queries": ["network engineer"]}
SEARCH = {**settings.DEFAULTS, "search_keywords": ["network engineer"]}


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code = data, status

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeSession:
    """Routes GET/POST by URL substring to canned payloads."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def _hit(self, url, **kw):
        self.calls.append((url, kw))
        for frag, data in self.routes.items():
            if frag in url:
                return Resp(data(kw) if callable(data) else data)
        return Resp({}, 404)

    get = post = _hit


GH_LIST = {"jobs": [
    {"id": 1, "title": "Network Engineer, Starlink", "absolute_url": "https://x/1",
     "location": {"name": "Redmond, WA"}, "updated_at": "2026-12-01T00:00:00"},
    {"id": 2, "title": "Senior Network Engineer", "absolute_url": "https://x/2",
     "location": {"name": "Hawthorne, CA"}},
    {"id": 3, "title": "Accountant", "absolute_url": "https://x/3", "location": {"name": "Austin, TX"}},
    {"id": 4, "title": "Network Engineer", "absolute_url": "https://x/4", "location": {"name": "London, UK"}},
]}
GH_DETAIL = {"content": "&lt;h3&gt;Basic qualifications&lt;/h3&gt;&lt;ul&gt;&lt;li&gt;2+ years of "
                        "experience with BGP&lt;/li&gt;&lt;/ul&gt;"}


def test_greenhouse_pipeline(tmp_path):
    s = FakeSession({"/jobs/1": GH_DETAIL, "/boards/spacex/jobs": GH_LIST})
    store = Store(tmp_path / "j.db")
    cfg = [{"name": "SpaceX", "type": "greenhouse", "slug": "spacex"}]

    import jobtracker.tracker as t
    t.make_session = lambda: s
    res = tracker.run(SETTINGS, SEARCH, cfg, store)
    assert res.errors == {}
    m = matches(store.all_rows(), SEARCH)
    assert [j["title"] for j in m] == ["Network Engineer, Starlink"]
    assert m[0]["req_years"] == 2 and m[0]["level"] == "junior"
    assert res.new_matches == []  # first run seeds silently
    # the senior role was stored without opening it, and shows once "senior" is selected
    assert not any("/jobs/2" in c[0] for c in s.calls)
    senior = matches(store.all_rows(), {**SEARCH, "levels": ["senior"]})
    assert [j["title"] for j in senior] == ["Senior Network Engineer"]

    # second run: a new posting appears and should alert; job 2 disappears -> closed
    GH_LIST["jobs"].append({"id": 5, "title": "Network Development Engineer", "absolute_url": "https://x/5",
                            "location": {"name": "Dallas, TX"}})
    GH_LIST["jobs"] = [j for j in GH_LIST["jobs"] if j["id"] != 2]
    s.routes = {"/jobs/5": {"content": "no years stated"}, "/jobs/1": GH_DETAIL, "/boards/spacex/jobs": GH_LIST}
    res = tracker.run(SETTINGS, SEARCH, cfg, store)
    assert [j["title"] for j in res.new_matches] == ["Network Development Engineer"]
    assert res.new_matches[0]["dfw"] == 1 and res.new_matches[0]["level"] == "unclear"
    assert store.get("SpaceX:2")["active"] == 0
    html = render_html(matches(store.all_rows(), SEARCH), store.last_runs(), SEARCH)
    assert "Network Development Engineer" in html and "</script>" in html

    # widening keywords later: a stored-but-irrelevant title gets read on the next run
    wide = {**SEARCH, "title_exclude": []}
    s.routes["/jobs/3"] = {"content": "1 year of experience"}
    GH_LIST["jobs"].append({"id": 6, "title": "Network Sales Engineer", "absolute_url": "https://x/6",
                            "location": {"name": "Austin, TX"}})
    tracker.run(SETTINGS, SEARCH, cfg, store)  # stored, not relevant
    s.routes["/jobs/6"] = {"content": "1 year of experience"}
    res = tracker.run(SETTINGS, wide, cfg, store)
    assert [j["title"] for j in res.new_matches] == ["Network Sales Engineer"]


def test_workday_adapter_paging_and_details():
    page1 = {"total": 25, "jobPostings": [
        {"title": f"Network Engineer {i}", "externalPath": f"/job/US-TX-Dallas/Network-Engineer_R-{i}",
         "locationsText": "Dallas, TX", "postedOn": "Posted Today"} for i in range(20)]}
    page2 = {"total": 0, "jobPostings": [
        {"title": "Network Engineer X", "externalPath": "/job/US-TX-Dallas/Network-Engineer_R-99",
         "locationsText": "2 Locations"}]}

    def jobs(kw):
        return page1 if kw["json"]["offset"] == 0 else page2

    detail = {"jobPostingInfo": {"jobDescription": "<p>Qualifications</p><p>3+ years of experience</p>",
                                 "location": "Dallas, TX", "additionalLocations": ["Plano, TX"],
                                 "externalUrl": "https://att.wd1.myworkdayjobs.com/x"}}
    s = FakeSession({"/jobs": jobs, "Network-Engineer_R-99": detail})
    src = make_source({"name": "AT&T", "type": "workday", "host": "att.wd1.myworkdayjobs.com",
                       "site": "ATTGeneral"}, s, SETTINGS)
    out = src.list_jobs()
    assert len(out) == 21
    assert s.calls[0][0] == "https://att.wd1.myworkdayjobs.com/wday/cxs/att/ATTGeneral/jobs"
    j = [x for x in out if x.source_id == "R-99"][0]
    src.fetch_details(j)
    assert j.location == "Dallas, TX; Plano, TX" and "3+ years" in j.description


def test_amazon_adapter():
    data = {"hits": 1, "jobs": [{"id_icims": "3194636", "title": "Network Development Engineer",
                                 "job_path": "/en/jobs/3194636/network-development-engineer",
                                 "normalized_location": "Seattle, Washington, USA",
                                 "posted_date": "March  3, 2026",
                                 "basic_qualifications": "- 3+ years of networking experience<br/>- Python"}]}
    src = make_source({"name": "Amazon", "type": "amazon"}, FakeSession({"search.json": data}), SETTINGS)
    (j,) = src.list_jobs()
    assert j.url == "https://www.amazon.jobs/en/jobs/3194636/network-development-engineer"
    assert j.posted == "March 3, 2026"
    assert tracker.read_posting(j)["years"] == 3


def test_ashby_adapter():
    data = {"jobs": [{"id": "a1", "title": "Network Engineer, Data Center", "location": "San Francisco",
                      "secondaryLocations": [{"location": "Abilene, TX"}], "isListed": True, "isRemote": False,
                      "jobUrl": "https://jobs.ashbyhq.com/openai/a1", "publishedAt": "2026-11-30T10:00:00Z",
                      "descriptionPlain": "You might thrive if you have 4+ years of experience"},
                     {"id": "a2", "title": "Hidden", "isListed": False}]}
    src = make_source({"name": "OpenAI", "type": "ashby", "slug": "openai"}, FakeSession({"openai": data}), SETTINGS)
    (j,) = src.list_jobs()
    assert j.location == "San Francisco; Abilene, TX"
    assert tracker.read_posting(j)["years"] == 4


def test_status_roundtrip(tmp_path):
    from jobtracker.models import Job
    st = Store(tmp_path / "j.db")
    st.insert(Job("Meta", "123", "Network Engineer", "https://m/123", "Menlo Park, CA"), "us")
    assert st.set_status("Meta:123", "applied")
    assert matches(st.all_rows(), SEARCH)[0]["status"] == "applied"
    assert json.dumps(st.last_runs()) == "[]"


def test_migrates_v01_database(tmp_path):
    import sqlite3
    db = sqlite3.connect(tmp_path / "old.db")
    db.executescript("""CREATE TABLE jobs (key TEXT PRIMARY KEY, company TEXT NOT NULL, title TEXT NOT NULL,
      url TEXT, location TEXT, posted TEXT, level TEXT, reason TEXT, req_years INTEGER, evidence TEXT,
      dfw INTEGER DEFAULT 0, remote INTEGER DEFAULT 0, clearance INTEGER DEFAULT 0, first_seen TEXT,
      last_seen TEXT, active INTEGER DEFAULT 1, status TEXT DEFAULT 'new', notes TEXT DEFAULT '');
      INSERT INTO jobs (key, company, title, location, level, reason, req_years, active)
      VALUES ('A:1','A','Network Engineer','Dallas, TX','entry','asks 3+ yrs',3,1),
             ('A:2','A','Senior Network Engineer','Dallas, TX','excluded','senior title',NULL,1);""")
    db.commit(); db.close()
    st = Store(tmp_path / "old.db")
    lv = {r["key"]: r["level"] for r in matches(st.all_rows(), {**SEARCH, "levels": settings.LEVELS})}
    assert lv == {"A:1": "junior", "A:2": "senior"}


def test_settings_roundtrip(tmp_path):
    path = tmp_path / "search.yaml"
    s = settings.load(path, legacy_config={"queries": ["noc engineer"]})
    assert path.exists() and s["search_keywords"] == ["noc engineer"]
    v = settings.validate({**s, "levels": ["intern", "bogus"], "title_keywords": "network\n\nwan\n"})
    assert v["levels"] == ["intern"] and v["title_keywords"] == ["network", "wan"]
    settings.save(path, v)
    assert settings.load(path)["levels"] == ["intern"]
    import pytest
    with pytest.raises(ValueError):
        settings.validate({**s, "entry_max_years": 5, "junior_max_years": 2})


def test_live_progress_file(tmp_path):
    s = FakeSession({"/jobs/1": GH_DETAIL, "/boards/spacex/jobs": GH_LIST})
    import jobtracker.tracker as t
    t.make_session = lambda: s
    prog = tmp_path / "progress.json"
    cfg = [{"name": "SpaceX", "type": "greenhouse", "slug": "spacex"},
           {"name": "Broken", "type": "greenhouse", "slug": "nope"}]
    tracker.run(SETTINGS, SEARCH, cfg, Store(tmp_path / "j.db"), progress_path=prog)
    p = json.loads(prog.read_text())
    assert p["running"] is False and p["finished"]
    by = {c["name"]: c for c in p["companies"]}
    assert by["SpaceX"]["state"] == "done" and by["SpaceX"]["listed"] > 0
    assert by["Broken"]["state"] == "failed" and by["Broken"]["error"]


def test_ignore_title_numbers():
    from jobtracker import filters as F
    t = "Infrastructure Engineer III - Network Services"
    assert F.classify_title(t, SEARCH, "AT&T").signal == "senior"
    assert F.classify_title(t, SEARCH, "JPMorgan Chase").signal == "neutral"
    assert F.classify_title("Senior Network Engineer", SEARCH, "JPMorgan Chase").signal == "senior"


def test_new_statuses_and_migration(tmp_path):
    import sqlite3
    from jobtracker.models import Job
    st = Store(tmp_path / "j.db")
    st.insert(Job("Meta", "1", "Network Engineer", "https://m/1", "Menlo Park, CA"), "us")
    st.commit()
    st.db.execute("UPDATE jobs SET status='ignored'")  # a v0.3 status
    st.commit()
    st = Store(tmp_path / "j.db")
    assert st.get("Meta:1")["status"] == "not_a_fit"
    for s in ("rejected", "applied", "not_a_fit"):
        assert st.set_status("Meta:1", s)
    import pytest
    with pytest.raises(ValueError):
        st.set_status("Meta:1", "ignored")


def test_company_dropdown_gets_all_companies():
    html = render_html([], [], SEARCH, ["Zeta Corp", "Acme"])
    assert '"companies": ["Zeta Corp", "Acme"]' in html


def test_open_store_does_not_lock_others(tmp_path):
    """Regression: opening a Store used to leave a write transaction open, so the
    web server's status updates (a second connection) hung and failed."""
    from jobtracker.models import Job
    a = Store(tmp_path / "j.db")
    a.insert(Job("Meta", "1", "Network Engineer", "https://m/1", "Menlo Park, CA"), "us")
    a.commit()
    b = Store(tmp_path / "j.db")  # stays open, like a page load in another thread
    c = Store(tmp_path / "j.db")
    c.db.execute("PRAGMA busy_timeout = 500")
    assert c.set_status("Meta:1", "rejected")
    assert b.get("Meta:1")["status"] == "rejected"


def _row(company, title, loc, **kw):
    r = {"key": f"{company}:{title}", "company": company, "title": title, "location": loc, "region": "",
         "details_done": 1, "req_years": 2, "remote": 0, "active": 1}
    r.update(kw)
    return r


def test_us_only_is_strict_and_states_filter():
    rows = [_row("A", "Network Engineer", "Plano, TX"), _row("A", "Network Engineer 2", "Bangalore, India"),
            _row("A", "Network Engineer 3x", "Remote"), _row("B", "Network Engineer", "Seattle, WA"),
            _row("B", "Network Engineer x", "Remote - US")]
    got = {r["location"] for r in matches(rows, SEARCH)}
    assert got == {"Plano, TX", "Seattle, WA", "Remote - US"}  # India and bare "Remote" dropped
    tx = {r["location"] for r in matches(rows, {**SEARCH, "states": ["TX"]})}
    assert tx == {"Plano, TX"}
    remote = {r["location"] for r in matches(rows, {**SEARCH, "states": ["REMOTE"]})}
    assert remote == {"Remote - US"}
    page = matches(rows, {**SEARCH, "states": ["TX"]}, apply_states=False)  # page filters itself
    assert len(page) == 3 and {tuple(r["states"]) for r in page} == {("TX",), ("WA",), ("US", "REMOTE")}


def test_removed_company_hidden():
    rows = [_row("Roblox", "Network Engineer", "San Mateo, CA"), _row("Meta", "Network Engineer", "Menlo Park, CA")]
    assert [r["company"] for r in matches(rows, SEARCH, ["Meta", "Google"])] == ["Meta"]


def test_repairs_learn_more_titles(tmp_path):
    from jobtracker.models import Job
    st = Store(tmp_path / "j.db")
    t = "Learn more about Network Engineer, Edge"
    st.insert(Job("Google", "9", t, "https://g/9", t + " corporate_fare placeAustin, TX, USA"), "us")
    st.commit(); st.close()
    r = Store(tmp_path / "j.db").get("Google:9")
    assert r["title"] == "Network Engineer, Edge" and r["location"] == "Austin, TX, USA"


def test_settings_states_validation():
    v = settings.validate({**SEARCH, "states": ["tx", "ZZ", "remote", "CA"]})
    assert v["states"] == ["CA", "REMOTE", "TX"]
