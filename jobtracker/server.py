"""Local web app: the job list, a Settings page, and a 'Run now' button.

No authentication: bind it to localhost or a private interface such as your
Tailscale IP, never to a public address.
"""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import yaml

from . import runlock, settings, tracker
from .report import render_html
from .store import Store
from .view import matches

TYPES = {
    "greenhouse": ["slug"],
    "ashby": ["slug"],
    "lever": ["slug"],
    "workday": ["host", "site"],
    "browser": ["search_url", "link_pattern"],
    "amazon": [],
}


@dataclass
class Ctx:
    root: Path
    db_path: Path
    search_path: Path
    companies_path: Path
    config: dict
    lock: Path
    log_path: Path
    config_path: Path
    progress_path: Path


def _companies(ctx: Ctx) -> list[dict]:
    return (yaml.safe_load(ctx.companies_path.read_text()) or {}).get("companies", [])


def tracked_names(ctx: Ctx, s: dict) -> list[str]:
    off = set(s.get("disabled_companies") or [])
    return [c["name"] for c in _companies(ctx) if c.get("enabled", True) is not False and c["name"] not in off]


def run_state(ctx: Ctx) -> dict:
    """Is a run going, and the live per-company progress (or the last run's result)."""
    try:
        prog = json.loads(ctx.progress_path.read_text())
    except (FileNotFoundError, ValueError):
        prog = None
    running = bool(runlock.running_pid(ctx.lock))
    if not running and prog and prog.get("starting") and time.time() - prog.get("t", 0) < 30:
        running = True  # just clicked: the run process is still starting up
    if prog and prog.get("running") and not running and not prog.get("starting"):
        prog["interrupted"] = True  # process died or was stopped mid-run
    return {"running": running, "progress": prog}


def append_company(ctx: Ctx, entry: dict) -> dict:
    name = (entry.get("name") or "").strip()
    kind = entry.get("type")
    if not name or kind not in TYPES:
        raise ValueError("name and a valid type are required")
    if any(c["name"].lower() == name.lower() for c in _companies(ctx)):
        raise ValueError(f"{name} is already in the list")
    clean = {"name": name, "type": kind}
    for f in TYPES[kind]:
        v = (entry.get(f) or "").strip()
        if not v:
            raise ValueError(f"{f} is required for {kind}")
        clean[f] = v
    if kind == "browser":
        if "{query}" not in clean["search_url"]:
            raise ValueError("search_url must contain {query} where the search words go")
        re.compile(clean["link_pattern"])
    block = "\n  - " + "\n    ".join(f"{k}: {json.dumps(v)}" for k, v in clean.items()) + "\n"
    with open(ctx.companies_path, "a", encoding="utf-8") as f:
        f.write(block)
    return clean


def serve(ctx: Ctx, host: str, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def _json(self, code: int, obj) -> None:
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _html(self, html: str) -> None:
            body = html.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length", 0))
            return json.loads(self.rfile.read(n) or b"{}")

        def _search(self) -> dict:
            return settings.load(ctx.search_path)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path in ("/", "/index.html"):
                st, s = Store(ctx.db_path), self._search()
                try:
                    names = tracked_names(ctx, s)
                    html = render_html(matches(st.all_rows(), s, names, apply_states=False), st.last_runs(), s, names)
                finally:
                    st.close()
                return self._html(html)
            if path == "/settings":
                return self._html(SETTINGS_PAGE)
            if path == "/api/settings":
                s = self._search()
                comps = [{"name": c["name"], "type": c["type"],
                          "enabled": c.get("enabled", True) is not False and c["name"] not in s["disabled_companies"]}
                         for c in _companies(ctx)]
                return self._json(200, {"search": s, "companies": comps, "levels": settings.LEVELS})
            if path == "/api/run":
                return self._json(200, run_state(ctx))
            if path == "/api/jobs":
                st, s = Store(ctx.db_path), self._search()
                try:
                    names = tracked_names(ctx, s)
                    data = {"jobs": matches(st.all_rows(), s, names, apply_states=False), "runs": st.last_runs(),
                            "companies": names, "states": s["states"],
                            "levels": s["levels"], "include_unclear": s["include_unclear"]}
                finally:
                    st.close()
                return self._json(200, data)
            self.send_error(404)

        def do_POST(self):
            try:
                data = self._body()
                if self.path == "/api/status":
                    st = Store(ctx.db_path)
                    try:
                        ok = st.set_status(data["key"], data["status"], data.get("notes"))
                    finally:
                        st.close()
                    return self._json(200 if ok else 400, {"ok": ok, "error": "" if ok else "unknown job"})
                if self.path == "/api/settings":
                    current = settings.load(ctx.search_path)
                    settings.save(ctx.search_path, settings.validate({**current, **data}))
                    return self._json(200, {"ok": True})
                if self.path == "/api/companies":
                    return self._json(200, {"ok": True, "company": append_company(ctx, data)})
                if self.path == "/api/check":
                    comps = [c for c in _companies(ctx) if c["name"] == data.get("name")]
                    if not comps:
                        return self._json(404, {"error": "unknown company"})
                    (row,) = tracker.check(ctx.config, self._search(), comps)
                    return self._json(200, {"name": row[0], "status": row[1], "listed": row[2],
                                            "relevant": row[3], "sample": row[4]})
                if self.path == "/api/run":
                    if runlock.running_pid(ctx.lock):
                        return self._json(409, {"error": "a run is already in progress"})
                    ctx.log_path.parent.mkdir(parents=True, exist_ok=True)
                    ctx.progress_path.parent.mkdir(parents=True, exist_ok=True)
                    ctx.progress_path.write_text(json.dumps({"running": True, "starting": True, "t": time.time(),
                                                             "companies": []}))
                    log = open(ctx.log_path, "a")
                    subprocess.Popen([sys.executable, "-m", "jobtracker", "--config", str(ctx.config_path),
                                      "--companies", str(ctx.companies_path), "run"],
                                     cwd=ctx.root, stdout=log, stderr=log, start_new_session=True)
                    return self._json(202, {"ok": True})
            except (ValueError, KeyError, re.error) as e:
                return self._json(400, {"error": str(e)})
            except sqlite3.Error as e:  # e.g. database busy during a scan: report it instead of dropping the request
                return self._json(503, {"error": f"database busy, try again ({e})"})
            self.send_error(404)

        def log_message(self, *args):
            pass

    print(f"Serving on http://{host}:{port}  (Ctrl+C to stop)")
    ThreadingHTTPServer((host, port), Handler).serve_forever()


SETTINGS_PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Tracker settings</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1c1c1a;--mute:#6b6b66;--line:#e4e4df;--accent:#1f5eff;--good:#0f7b4a;--bad:#b3261e}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:980px;margin:0 auto;padding:28px 24px 80px}
.top{display:flex;justify-content:space-between;align-items:center}h1{margin:0;font-size:22px;font-weight:650}
a{color:var(--accent);text-decoration:none}
section{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin-top:18px}
h2{font-size:15px;margin:0 0 4px}.hint{color:var(--mute);margin:0 0 14px;font-size:13px}
.levels{display:grid;grid-template-columns:repeat(5,1fr);gap:10px}
.lv{border:1px solid var(--line);border-radius:8px;padding:10px;cursor:pointer;user-select:none}
.lv input{margin-right:6px}.lv small{display:block;color:var(--mute);margin-top:4px}
.row{display:flex;gap:18px;flex-wrap:wrap;margin-top:14px;align-items:center}
input[type=number]{width:64px;padding:6px;border:1px solid var(--line);border-radius:6px;font:inherit}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
textarea{width:100%;min-height:150px;padding:8px;border:1px solid var(--line);border-radius:8px;font:13px/1.5 ui-monospace,Menlo,monospace}
label.t{display:block;font-weight:560;margin-bottom:4px}label.t span{font-weight:400;color:var(--mute)}
.comps{display:grid;grid-template-columns:repeat(3,1fr);gap:6px 14px}
.comp{display:flex;align-items:center;gap:6px;padding:4px 0}.comp .type{color:var(--mute);font-size:12px}
.comp button{margin-left:auto;font-size:12px;padding:2px 8px}
.res{font-size:12px;color:var(--mute);grid-column:1/-1;padding:2px 0 6px 22px}.res.ok{color:var(--good)}.res.bad{color:var(--bad)}
button{padding:8px 14px;border:1px solid var(--line);border-radius:8px;background:#fff;font:inherit;cursor:pointer}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff}
.add{display:grid;grid-template-columns:160px 130px 1fr;gap:8px;align-items:end}.add input,.add select{width:100%;padding:7px;border:1px solid var(--line);border-radius:6px;font:inherit}
.add .f{grid-column:1/-1;display:grid;grid-template-columns:1fr 1fr;gap:8px}
.bar{position:fixed;bottom:0;left:0;right:0;background:#fff;border-top:1px solid var(--line);padding:12px 24px;display:flex;gap:10px;justify-content:center;align-items:center}
#msg{color:var(--mute);min-width:260px}
</style></head><body><div class="wrap">
<div class="top"><h1>Search settings</h1><a href="./">← Back to the list</a></div>

<section><h2>Seniority levels</h2>
<p class="hint">A posting's level comes from its title (intern, associate, II, senior…) and the experience it asks for. Changing levels or year ranges updates the list immediately, with no new scan.</p>
<div class="levels" id="levels"></div>
<div class="row">
 <span>Entry: up to <input type="number" id="entry_max_years" min="0" max="30"> yrs</span>
 <span>Junior: up to <input type="number" id="junior_max_years" min="0" max="30"> yrs</span>
 <span>Mid: up to <input type="number" id="mid_max_years" min="0" max="30"> yrs</span>
 <span class="hint" style="margin:0">Senior: anything above</span>
</div>
<div class="row">
 <label><input type="checkbox" id="include_unclear"> Include roles with no stated level ("unclear")</label>
 <label><input type="checkbox" id="us_only"> US only</label>
</div></section>

<section><h2>Keywords</h2><p class="hint">One per line.</p>
<div class="grid2">
 <div><label class="t">Search terms <span>· typed into company search boxes; used from the next run</span></label><textarea id="search_keywords"></textarea></div>
 <div><label class="t">Browser search terms <span>· for Google, Meta, Apple…; keep this short, each term loads real pages</span></label><textarea id="browser_keywords"></textarea></div>
 <div><label class="t">Title must contain one of <span>· plus an engineering word</span></label><textarea id="title_keywords"></textarea></div>
 <div><label class="t">Drop titles containing</label><textarea id="title_exclude"></textarea></div>
 <div><label class="t">Always include titles containing <span>· skips the keyword rule</span></label><textarea id="title_force_include" style="min-height:70px"></textarea></div>
</div></section>

<section><h2>Companies</h2><p class="hint">Unticked companies are skipped in runs and hidden from the list. "Test" lists that company's jobs now without saving anything (browser sources take up to a minute).</p>
<div class="comps" id="comps"></div></section>

<section><h2>Add a company</h2><p class="hint">Find the type from the careers page URL: boards.greenhouse.io/&lt;slug&gt;, jobs.ashbyhq.com/&lt;slug&gt;, jobs.lever.co/&lt;slug&gt;, &lt;host&gt;.myworkdayjobs.com/&lt;site&gt;. Anything else is "browser": paste the search results URL with {query} in place of the search words, and a regex matching one job's URL.</p>
<div class="add">
 <div><label class="t">Name</label><input id="n_name"></div>
 <div><label class="t">Type</label><select id="n_type"><option>greenhouse</option><option>ashby</option><option>lever</option><option>workday</option><option>browser</option></select></div>
 <div><button onclick="addCompany()">Add and test</button></div>
 <div class="f" id="n_fields"></div>
</div><div id="n_res" class="res" style="padding-left:0"></div></section>
</div>
<div class="bar"><span id="msg"></span><button class="primary" onclick="save()">Save settings</button><button onclick="save(true)">Save and run now</button></div>
<script>
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const LISTS = ['search_keywords','browser_keywords','title_keywords','title_exclude','title_force_include'];
const FIELDS = {greenhouse:['slug'], ashby:['slug'], lever:['slug'], workday:['host','site'], browser:['search_url','link_pattern']};
const PH = {slug:'e.g. cloudflare', host:'e.g. att.wd1.myworkdayjobs.com', site:'e.g. ATTGeneral',
  search_url:'https://careers.example.com/search?q={query}', link_pattern:'careers\\.example\\.com/job/\\d+'};
let S, C;
function desc(l){ return {intern:'Internship / co-op titles', entry:`New grad, associate, "I" titles, or ≤ ${S.entry_max_years} yrs`,
  junior:`"II" / junior titles, or ≤ ${S.junior_max_years} yrs`, mid:`≤ ${S.mid_max_years} yrs`, senior:'Senior, staff, lead, manager titles or more years'}[l]; }
function drawLevels(){
  $('levels').innerHTML = ['intern','entry','junior','mid','senior'].map(l =>
    `<label class="lv"><input type="checkbox" value="${l}" ${S.levels.includes(l) ? 'checked' : ''}>${l[0].toUpperCase() + l.slice(1)}<small>${esc(desc(l))}</small></label>`).join('');
}
async function load(){
  const r = await (await fetch('api/settings')).json(); S = r.search; C = r.companies;
  ['entry_max_years','junior_max_years','mid_max_years'].forEach(k => $(k).value = S[k]);
  $('include_unclear').checked = S.include_unclear; $('us_only').checked = S.us_only;
  LISTS.forEach(k => $(k).value = S[k].join('\n'));
  drawLevels();
  $('comps').innerHTML = C.map((c, i) => `<div class="comp"><input type="checkbox" id="c${i}" ${c.enabled ? 'checked' : ''}>
    <label for="c${i}">${esc(c.name)}</label><span class="type">${c.type}</span><button onclick="test(${i})">Test</button></div>
    <div class="res" id="r${i}" hidden></div>`).join('');
}
function collect(){
  const d = {levels: [...document.querySelectorAll('#levels input:checked')].map(x => x.value),
    include_unclear: $('include_unclear').checked, us_only: $('us_only').checked,
    disabled_companies: C.filter((c, i) => !$('c' + i).checked).map(c => c.name)};
  ['entry_max_years','junior_max_years','mid_max_years'].forEach(k => d[k] = +$(k).value);
  LISTS.forEach(k => d[k] = $(k).value);
  return d;
}
async function save(run){
  const r = await fetch('api/settings', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(collect())});
  if (!r.ok) { $('msg').textContent = '⚠ ' + (await r.json()).error; return; }
  $('msg').textContent = 'Saved.';
  if (run) { const q = await fetch('api/run', {method:'POST'}); $('msg').textContent = q.ok ? 'Saved. Run started, follow it on the list page.' : 'Saved. ' + (await q.json()).error; }
  S = {...S, ...collect()}; drawLevels();
}
async function test(i){
  const el = $('r' + i); el.hidden = false; el.className = 'res'; el.textContent = 'Testing…';
  const r = await (await fetch('api/check', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({name: C[i].name})})).json();
  el.className = 'res ' + (r.status === 'OK' ? 'ok' : 'bad');
  el.textContent = `${r.status} · ${r.listed} listed · ${r.relevant} relevant titles` + (r.sample && r.sample.length ? ' · e.g. ' + r.sample.slice(0, 3).join(' | ') : '');
}
function drawFields(){ $('n_fields').innerHTML = FIELDS[$('n_type').value].map(f => `<div><label class="t">${f}</label><input id="n_${f}" placeholder="${esc(PH[f])}"></div>`).join(''); }
$('n_type').onchange = drawFields; drawFields();
async function addCompany(){
  const d = {name: $('n_name').value, type: $('n_type').value};
  FIELDS[d.type].forEach(f => d[f] = $('n_' + f).value);
  $('n_res').className = 'res'; $('n_res').textContent = 'Adding…';
  const r = await fetch('api/companies', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(d)});
  const j = await r.json();
  if (!r.ok) { $('n_res').className = 'res bad'; $('n_res').textContent = '⚠ ' + j.error; return; }
  await load(); const i = C.findIndex(c => c.name === d.name); $('n_res').textContent = 'Added. Testing below…'; if (i >= 0) test(i);
}
load();
</script></body></html>
"""
