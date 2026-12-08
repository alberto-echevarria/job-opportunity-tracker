"""Adapter + pipeline tests against recorded-shape payloads (no network)."""
import json

from jobtracker import tracker
from jobtracker.report import render_html
from jobtracker.store import Store
from jobtracker.sources import make_source

SETTINGS = {"request_delay_seconds": 0, "max_required_years": 3, "queries": ["network engineer"]}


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
    res = tracker.run(SETTINGS, cfg, store)
    assert res.errors == {}
    m = store.matches()
    assert [j["title"] for j in m] == ["Network Engineer, Starlink"]
    assert m[0]["req_years"] == 2 and m[0]["level"] == "entry"
    assert res.new_matches == []  # first run seeds silently

    # second run: a new posting appears and should alert; job 2 disappears -> closed
    GH_LIST["jobs"].append({"id": 5, "title": "Network Development Engineer", "absolute_url": "https://x/5",
                            "location": {"name": "Dallas, TX"}})
    s.routes = {"/jobs/5": {"content": "no years stated"}, "/jobs/1": GH_DETAIL, "/boards/spacex/jobs": GH_LIST}
    res = tracker.run(SETTINGS, cfg, store)
    assert [j["title"] for j in res.new_matches] == ["Network Development Engineer"]
    assert res.new_matches[0]["dfw"] == 1 and res.new_matches[0]["level"] == "unclear"
    html = render_html(store.matches(include_closed=True), store.last_runs())
    assert "Network Development Engineer" in html and "</script>" in html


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
    assert tracker.classify(j, SETTINGS)["years"] == 3


def test_ashby_adapter():
    data = {"jobs": [{"id": "a1", "title": "Network Engineer, Data Center", "location": "San Francisco",
                      "secondaryLocations": [{"location": "Abilene, TX"}], "isListed": True, "isRemote": False,
                      "jobUrl": "https://jobs.ashbyhq.com/openai/a1", "publishedAt": "2026-11-30T10:00:00Z",
                      "descriptionPlain": "You might thrive if you have 4+ years of experience"},
                     {"id": "a2", "title": "Hidden", "isListed": False}]}
    src = make_source({"name": "OpenAI", "type": "ashby", "slug": "openai"}, FakeSession({"openai": data}), SETTINGS)
    (j,) = src.list_jobs()
    assert j.location == "San Francisco; Abilene, TX"
    assert tracker.classify(j, SETTINGS)["level"] == "excluded"


def test_status_roundtrip(tmp_path):
    from jobtracker.models import Job
    st = Store(tmp_path / "j.db")
    st.insert(Job("Meta", "123", "Network Engineer", "https://m/123", "Menlo Park, CA"), "unclear", "")
    assert st.set_status("Meta:123", "applied")
    assert st.matches()[0]["status"] == "applied"
    assert json.dumps(st.last_runs()) == "[]"
