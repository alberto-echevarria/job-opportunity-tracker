from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from .store import Store
from .view import matches

FIELDS = ["key", "company", "title", "location", "level", "req_years", "dfw", "remote",
          "clearance", "status", "first_seen", "last_seen", "active", "posted", "url", "evidence", "notes"]


def write_csv(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def render_html(rows: list[dict], runs: list[dict], search: dict, companies: list[str] | None = None) -> str:
    payload = json.dumps({
        "jobs": rows, "runs": runs, "levels": search["levels"], "companies": companies or [],
        "states": search.get("states") or [],
        "include_unclear": search["include_unclear"],
        "generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    payload = payload.replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", payload)


def build(store: Store, out_dir: Path, search: dict, companies: list[str] | None = None) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    all_rows = store.all_rows()
    write_csv(matches(all_rows, search, companies), out_dir / "jobs.csv")  # honours the state filter
    rows = matches(all_rows, search, companies, apply_states=False)       # page filters states itself
    path = out_dir / "index.html"
    path.write_text(render_html(rows, store.last_runs(), search, companies), encoding="utf-8")
    return path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Job Opportunity Tracker</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1c1c1a;--mute:#6b6b66;--line:#e4e4df;--accent:#1f5eff;--good:#0f7b4a;--warn:#9a6700;--bad:#b3261e;--dfw:#7a2ff0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:28px 32px 8px}h1{margin:0;font-size:22px;font-weight:650;letter-spacing:-.01em}
.sub{color:var(--mute);margin-top:4px}
.top{display:flex;justify-content:space-between;align-items:center;gap:12px}
nav{display:flex;gap:8px;align-items:center}
.btn{padding:8px 14px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font:inherit;cursor:pointer;text-decoration:none}
.btn.primary{background:var(--accent);color:#fff;border-color:var(--accent)}.btn:disabled{opacity:.55;cursor:default}
.panel{margin:12px 32px 0;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px 18px}
.panel h2{font-size:14px;margin:0;display:flex;justify-content:space-between;align-items:center;gap:10px}
.panel .hint{color:var(--mute);font-size:12.5px;font-weight:400}
.pbar{height:8px;background:#eeeeea;border-radius:99px;overflow:hidden;margin:12px 0 14px}.pbar i{display:block;height:100%;background:var(--accent);transition:width .4s}
.cgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:8px}
.co{border:1px solid var(--line);border-radius:8px;padding:8px 10px;font-size:13px;min-height:54px}
.co b{font-weight:600}.co .st{float:right;font-size:12px;color:var(--mute)}
.co .d{color:var(--mute);font-size:12px;margin-top:2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.co.active{border-color:var(--accent);background:#f4f7ff}.co.done .st{color:var(--good)}.co.failed .st{color:var(--bad)}.co.failed .d{color:var(--bad)}
.co .mini{height:4px;background:#e3e8ff;border-radius:99px;margin-top:6px;overflow:hidden}.co .mini i{display:block;height:100%;background:var(--accent)}
details.panel>summary{cursor:pointer;list-style:none}details.panel>summary::-webkit-details-marker{display:none}
details.panel>summary h2>span:first-child:before{content:"▸  ";color:var(--mute)}details.panel[open]>summary h2>span:first-child:before{content:"▾  "}
.trow{display:grid;grid-template-columns:190px 1fr;gap:10px;padding:10px 0;border-top:1px solid var(--line)}.trow:first-of-type{border-top:0;margin-top:8px}
.trow .lbl{font-weight:560;font-size:13px}.trow .lbl small{display:block;color:var(--mute);font-weight:400}
.chips{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.chip{display:inline-flex;align-items:center;gap:4px;padding:3px 4px 3px 10px;border:1px solid var(--line);border-radius:99px;background:#fafaf8;font-size:13px}
.chip button{border:0;background:none;color:var(--mute);cursor:pointer;font-size:14px;line-height:1;padding:0 4px}.chip button:hover{color:var(--bad)}
.chip.lv{padding:3px 10px;cursor:pointer;user-select:none}.chip.lv.on{background:#effaf4;border-color:#bfe3d1;color:var(--good)}
.chips input{border:1px dashed var(--line);border-radius:99px;padding:4px 10px;font:inherit;font-size:13px;width:150px;background:#fff}
#saved{color:var(--good);font-size:12.5px}
.stwrap{position:relative}
#stbtn{padding:7px 10px;border:1px solid var(--line);border-radius:8px;font:inherit;background:#fff;cursor:pointer;white-space:nowrap}
#stbtn.on{border-color:var(--accent);color:var(--accent)}
#stpop{position:absolute;top:40px;right:0;z-index:5;width:560px;max-width:90vw;background:#fff;border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 30px rgba(0,0,0,.12);padding:12px 14px}
#stpop .acts{display:flex;gap:8px;align-items:center;margin-bottom:10px;flex-wrap:wrap}
#stpop .acts button{padding:4px 10px;border:1px solid var(--line);border-radius:6px;background:#fff;font:inherit;font-size:12.5px;cursor:pointer}
#stpop .acts span{color:var(--mute);font-size:12px;margin-left:auto}
#stgrid{display:grid;grid-template-columns:repeat(3,1fr);gap:2px 10px;max-height:340px;overflow:auto}
#stgrid label{display:flex;gap:6px;align-items:center;font-size:13px;padding:2px 0;cursor:pointer}
#stgrid label small{color:var(--mute);margin-left:auto}#stgrid label.zero{color:#aaa}
#stgrid .sp{grid-column:1/-1;border-top:1px solid var(--line);margin:4px 0}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:14px 32px;position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);z-index:2;margin-top:12px}
.bar input[type=search]{flex:1;min-width:200px;padding:8px 10px;border:1px solid var(--line);border-radius:8px;font:inherit;background:#fff}
select{padding:7px 8px;border:1px solid var(--line);border-radius:8px;font:inherit;background:#fff}
label.chk{display:flex;gap:6px;align-items:center;color:var(--mute);user-select:none}
.stats{display:flex;gap:18px;padding:16px 32px 4px;color:var(--mute)}.stats b{color:var(--ink);font-size:18px;display:block}
main{padding:8px 32px 40px}
table{width:100%;border-collapse:separate;border-spacing:0;background:var(--card);border:1px solid var(--line);border-radius:10px;overflow:hidden}
th,td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:12px;text-transform:uppercase;letter-spacing:.04em;color:var(--mute);font-weight:600;cursor:pointer;background:#fbfbf9}
tr:last-child td{border-bottom:0}tr.closed td{opacity:.45}
a{color:var(--accent);text-decoration:none}a:hover{text-decoration:underline}
.title{font-weight:560}.loc{color:var(--mute);max-width:280px}
.tag{display:inline-block;padding:1px 7px;border-radius:999px;font-size:12px;margin:0 4px 3px 0;border:1px solid var(--line);color:var(--mute);white-space:nowrap}
.tag.intern,.tag.entry,.tag.junior{color:var(--good);border-color:#bfe3d1;background:#effaf4}.tag.mid,.tag.senior{color:#8a3b12;border-color:#f3cdb5;background:#fff4ec}.tag.unclear{color:var(--warn);border-color:#f0dca8;background:#fffaeb}
.tag.dfw{color:var(--dfw);border-color:#dccbfb;background:#f6f0ff}.tag.new{color:#fff;background:var(--accent);border-color:var(--accent)}
.ev{color:var(--mute);font-size:12px;margin-top:4px;max-width:420px}
tr.st-applied td{background:#eef8f1}tr.st-applied td:first-child{box-shadow:inset 4px 0 0 #2f9e5f}
tr.st-rejected td,tr.st-not_a_fit td{background:#fcf0ef}tr.st-rejected td:first-child,tr.st-not_a_fit td:first-child{box-shadow:inset 4px 0 0 #d0453a}
tr.st-applied select{border-color:#9fd4b4}tr.st-rejected select,tr.st-not_a_fit select{border-color:#ecb4ae}
details.runs{margin-top:28px;color:var(--mute)}details.runs table{margin-top:10px}.fail{color:var(--bad)}
.empty{padding:40px;text-align:center;color:var(--mute)}
</style></head><body>
<header><div class="top"><h1>Job Opportunity Tracker</h1><nav id="nav"></nav></div><div class="sub" id="sub"></div></header>

<section class="panel" id="scan" hidden>
  <h2><span id="scanTitle">Scanning…</span><span><span class="hint" id="scanTime"></span> <button class="btn" id="scanClose" hidden>Close</button></span></h2>
  <div class="pbar"><i id="scanBar" style="width:0"></i></div>
  <div class="cgrid" id="scanGrid"></div>
</section>

<details class="panel" id="track" hidden>
  <summary><h2><span>What I'm tracking <span class="hint" id="trackSummary"></span></span><span id="saved"></span></h2></summary>
  <div class="trow"><div class="lbl">Seniority levels<small>Click to turn on/off. Updates the list instantly.</small></div><div class="chips" id="t_levels"></div></div>
  <div class="trow"><div class="lbl">Search terms<small>Typed into company search boxes. Used from the next Refresh.</small></div><div class="chips" data-list="search_keywords"></div></div>
  <div class="trow"><div class="lbl">Browser search terms<small>For Google, Meta, Apple… Keep short.</small></div><div class="chips" data-list="browser_keywords"></div></div>
  <div class="trow"><div class="lbl">Title must contain one of<small>Plus an engineering word. Updates instantly.</small></div><div class="chips" data-list="title_keywords"></div></div>
  <div class="trow"><div class="lbl">Drop titles containing<small>Updates instantly.</small></div><div class="chips" data-list="title_exclude"></div></div>
</details>

<div class="stats" id="stats"></div>
<div class="bar">
  <input type="search" id="q" placeholder="Search title, company, location">
  <select id="company"><option value="">All companies</option></select>
  <select id="level"><option value="">All selected levels</option></select>
  <select id="status"></select>
  <div class="stwrap"><button id="stbtn" type="button">States: All</button>
    <div id="stpop" hidden><div class="acts"><button data-st="all">All states</button><button data-st="tx">Texas only</button><span id="stnote"></span></div><div id="stgrid"></div></div></div>
  <label class="chk"><input type="checkbox" id="dfw"> DFW / remote</label>
  <label class="chk"><input type="checkbox" id="closed"> Show closed</label>
</div>
<main><table><thead><tr>
<th data-k="first_seen">Seen</th><th data-k="company">Company</th><th data-k="title">Role</th><th data-k="location">Location</th><th data-k="req_years">Level</th><th data-k="status">Status</th>
</tr></thead><tbody id="rows"></tbody></table>
<div class="empty" id="empty" hidden>No roles match these filters.</div>
<details class="runs"><summary>Source health (last run per company)</summary><table><thead><tr><th>Company</th><th>Last run</th><th>Listed</th><th>Result</th></tr></thead><tbody id="runs"></tbody></table></details>
</main>
<script>
let D = __DATA__;
const live = location.protocol.startsWith('http');
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const cap = s => s[0].toUpperCase() + s.slice(1);
const LV = ['intern','entry','junior','mid','senior','unclear'];
const STATUS = [['new','New'], ['interested','Interested'], ['applied','Applied'], ['rejected','Rejected'], ['not_a_fit','Not a good match']];
const CLOSED_OUT = ['rejected', 'not_a_fit'];
const STATES = {AL:'Alabama',AK:'Alaska',AZ:'Arizona',AR:'Arkansas',CA:'California',CO:'Colorado',CT:'Connecticut',DE:'Delaware',
  DC:'District of Columbia',FL:'Florida',GA:'Georgia',HI:'Hawaii',ID:'Idaho',IL:'Illinois',IN:'Indiana',IA:'Iowa',KS:'Kansas',KY:'Kentucky',
  LA:'Louisiana',ME:'Maine',MD:'Maryland',MA:'Massachusetts',MI:'Michigan',MN:'Minnesota',MS:'Mississippi',MO:'Missouri',MT:'Montana',
  NE:'Nebraska',NV:'Nevada',NH:'New Hampshire',NJ:'New Jersey',NM:'New Mexico',NY:'New York',NC:'North Carolina',ND:'North Dakota',
  OH:'Ohio',OK:'Oklahoma',OR:'Oregon',PA:'Pennsylvania',RI:'Rhode Island',SC:'South Carolina',SD:'South Dakota',TN:'Tennessee',
  TX:'Texas',UT:'Utah',VT:'Vermont',VA:'Virginia',WA:'Washington',WV:'West Virginia',WI:'Wisconsin',WY:'Wyoming'};
const PSEUDO = {REMOTE: 'Remote', US: 'US, no state given'};
let SEL = new Set(D.states || []);
function stateLabel(){
  const n = SEL.size;
  $('stbtn').textContent = !n ? 'States: All' : n <= 3 ? 'States: ' + [...SEL].map(x => PSEUDO[x] ? PSEUDO[x] : x).join(', ') : `States: ${n} selected`;
  $('stbtn').classList.toggle('on', n > 0);
}
function drawStates(){
  const cnt = {};
  D.jobs.filter(j => j.active).forEach(j => (j.states || []).forEach(x => cnt[x] = (cnt[x] || 0) + 1));
  const box = (code, name) => `<label class="${cnt[code] ? '' : 'zero'}"><input type="checkbox" value="${code}" ${SEL.has(code) ? 'checked' : ''}>${esc(name)}<small>${cnt[code] || 0}</small></label>`;
  $('stgrid').innerHTML = Object.entries(PSEUDO).map(([c, n]) => box(c, n)).join('') + '<div class="sp"></div>' +
    Object.entries(STATES).sort((a, b) => a[1].localeCompare(b[1])).map(([c, n]) => box(c, n)).join('');
  $('stnote').textContent = live ? (SEL.size ? 'Saved. Alerts use this too.' : 'None ticked = all states') : 'Not saved (snapshot)';
  stateLabel();
}
async function saveStates(){
  drawStates(); render();
  if (!live) return;
  const r = await fetch('api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({states: [...SEL]})});
  if (!r.ok) alert('Could not save the state filter');
}
$('status').innerHTML = '<option value="">Any status</option>' + STATUS.map(([v, l]) => `<option value="${v}">${l}</option>`).join('') +
  '<option value="!closed">Hide rejected & not a good match</option>';
let sortK = 'first_seen', sortDir = -1;
const days = s => s ? (Date.now() - Date.parse(s)) / 864e5 : 999;

// ---------------------------------------------------------------- list
function fillSelects(){
  const co = $('company').value, lv = $('level').value;
  const counts = {};
  D.jobs.forEach(j => { if (j.active) counts[j.company] = (counts[j.company] || 0) + 1; });
  const names = [...new Set([...(D.companies || []), ...D.jobs.map(j => j.company)])].sort((a, b) => a.localeCompare(b));
  $('company').innerHTML = `<option value="">All companies (${names.length})</option>` +
    names.map(c => `<option value="${esc(c)}">${esc(c)} (${counts[c] || 0})</option>`).join('');
  const shown = LV.filter(l => D.levels.includes(l) || (l === 'unclear' && D.include_unclear));
  $('level').innerHTML = '<option value="">All selected levels</option>' + shown.map(l => `<option value="${l}">${cap(l)} only</option>`).join('');
  $('company').value = co; if (shown.includes(lv)) $('level').value = lv;
  $('sub').textContent = `Showing levels: ${shown.join(', ') || 'none'}` + (live ? '' : ` · snapshot from ${D.generated}; run \`python -m jobtracker serve\` for Refresh and settings`);
}
function render(){
  const q = $('q').value.toLowerCase(), co = $('company').value, lv = $('level').value, st = $('status').value;
  let rows = D.jobs.filter(j =>
    (!q || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q)) &&
    (!co || j.company === co) && (!lv || j.level === lv) &&
    (!st || (st === '!closed' ? !CLOSED_OUT.includes(j.status) : j.status === st)) &&
    (!$('dfw').checked || j.dfw || j.remote) && ($('closed').checked || j.active) &&
    (!SEL.size || (j.states || []).some(x => SEL.has(x))));
  rows.sort((a, b) => { const x = a[sortK] ?? '', y = b[sortK] ?? ''; return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
  $('rows').innerHTML = rows.map(j => {
    const tags = [
      days(j.first_seen) < 3 ? '<span class="tag new">new</span>' : '',
      `<span class="tag ${j.level}">${j.level}${j.req_years != null ? ' · ' + j.req_years + '+ yrs' : ''}</span>`,
      j.dfw ? '<span class="tag dfw">DFW</span>' : '', j.remote ? '<span class="tag">remote</span>' : '',
      j.clearance ? '<span class="tag">clearance</span>' : ''].join('');
    const sel = `<select data-key="${esc(j.key)}" ${live ? '' : 'disabled'}>` +
      STATUS.map(([v, label]) => `<option value="${v}" ${v === j.status ? 'selected' : ''}>${label}</option>`).join('') + '</select>';
    return `<tr class="st-${esc(j.status)} ${j.active ? '' : 'closed'}"><td>${j.first_seen ? new Date(j.first_seen).toLocaleDateString(undefined, {month: 'short', day: 'numeric'}) : ''}</td><td>${esc(j.company)}</td>
      <td><a class="title" href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a>${j.evidence ? `<div class="ev">“${esc(j.evidence)}”</div>` : ''}</td>
      <td class="loc">${esc(j.location)}</td><td>${tags}</td><td>${sel}</td></tr>`;
  }).join('');
  $('empty').hidden = rows.length > 0;
  const act = D.jobs.filter(j => j.active);
  $('stats').innerHTML = `<div><b>${act.length}</b>open matches</div><div><b>${act.filter(j => j.level !== 'unclear').length}</b>with a known level</div>
    <div><b>${act.filter(j => j.dfw).length}</b>in DFW</div><div><b>${act.filter(j => days(j.first_seen) < 3).length}</b>new in 3 days</div>
    <div><b>${D.jobs.filter(j => j.status === 'applied').length}</b>applied</div>
    <div><b>${D.jobs.filter(j => CLOSED_OUT.includes(j.status)).length}</b>rejected / not a fit</div>`;
  $('runs').innerHTML = D.runs.map(r => `<tr><td>${esc(r.company)}</td><td>${r.at ? new Date(r.at).toLocaleString(undefined, {month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'}) : ''}</td><td>${r.listed}</td>
    <td class="${r.ok ? '' : 'fail'}">${r.ok ? (r.listed ? 'ok' : 'ok but 0 jobs, check config') : esc(r.error)}</td></tr>`).join('');
}
async function reloadData(){ D = {...D, ...(await (await fetch('api/jobs')).json())}; SEL = new Set(D.states || []); fillSelects(); drawStates(); render(); }
document.addEventListener('change', async e => {
  const k = e.target.dataset && e.target.dataset.key;
  if (!k) return render();
  const job = D.jobs.find(j => j.key === k), value = e.target.value;
  e.target.closest('tr').className = `st-${value} ${job.active ? '' : 'closed'}`;  // color right away
  try {
    const r = await fetch('api/status', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: k, status: value})});
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `HTTP ${r.status}`);
    job.status = value;
  } catch (err) {
    alert('Could not save status: ' + err.message);
  }
  render();  // re-draws with the saved status (or the previous one if saving failed)
});
$('q').addEventListener('input', render);
document.querySelectorAll('th[data-k]').forEach(th => th.onclick = () => { sortDir = sortK === th.dataset.k ? -sortDir : 1; sortK = th.dataset.k; render(); });

// ---------------------------------------------------------------- refresh + progress
let doneSeen = -1, wasRunning = false;
async function refresh(){
  $('runbtn').disabled = true;
  const r = await fetch('api/run', {method: 'POST'});
  if (!r.ok && r.status !== 409) { alert((await r.json()).error); $('runbtn').disabled = false; return; }
  $('scan').hidden = false; $('scanClose').hidden = true; $('scanTitle').textContent = 'Starting scan…'; $('scanGrid').innerHTML = '';
  poll();
}
function fmtElapsed(start){ const s = Math.max(0, Math.round((Date.now() - Date.parse(start)) / 1000)); return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`; }
function drawProgress(p, running){
  const cs = p.companies || [], total = cs.length;
  const finished = cs.filter(c => c.state === 'done' || c.state === 'failed').length;
  const cur = cs.find(c => c.name === p.current);
  $('scanBar').style.width = total ? (100 * (finished + (cur && cur.total ? cur.n / cur.total : 0)) / total) + '%' : '0';
  if (running) {
    $('scanTitle').textContent = cur ? `Scanning ${finished + 1} of ${total}: ${cur.name}` : (p.starting ? 'Starting scan…' : 'Scanning…');
  } else if (p.interrupted) {
    $('scanTitle').textContent = `Scan stopped after ${finished} of ${total} companies`;
  } else {
    $('scanTitle').textContent = `Scan finished: ${p.summary || ''}`;
  }
  $('scanTime').textContent = p.started ? (running ? 'running ' : 'took ') + fmtElapsed(p.started) : '';
  $('scanGrid').innerHTML = cs.map(c => {
    const active = c.state === 'listing' || c.state === 'reading';
    const st = {waiting: 'waiting', listing: 'searching…', reading: 'reading postings…', done: '✓ done', failed: '✕ failed'}[c.state] || c.state;
    let d = '';
    if (active) d = esc(c.step || '') + (c.total ? ` (${c.n}/${c.total})` : '');
    else if (c.state === 'done') d = `${c.listed} listed · ${c.relevant} relevant · <b>${c.new} new</b>`;
    else if (c.state === 'failed') d = esc(c.error);
    const mini = active && c.total ? `<div class="mini"><i style="width:${100 * c.n / c.total}%"></i></div>` : '';
    return `<div class="co ${c.state}${active ? ' active' : ''}"><span class="st">${st}</span><b>${esc(c.name)}</b><div class="d">${d}</div>${mini}</div>`;
  }).join('');
  // refresh the list each time another company finishes, so results appear during the scan
  if (finished !== doneSeen) { if (doneSeen >= 0) reloadData(); doneSeen = finished; }
}
async function poll(){
  const r = await (await fetch('api/run')).json();
  $('runbtn').disabled = r.running;
  $('runbtn').textContent = r.running ? 'Scanning…' : 'Refresh';
  if (r.progress && (r.running || wasRunning)) { $('scan').hidden = false; drawProgress(r.progress, r.running); }
  if (r.running) { wasRunning = true; setTimeout(poll, 1500); }
  else if (wasRunning) { wasRunning = false; $('scanClose').hidden = false; reloadData(); }
}

// ---------------------------------------------------------------- tracking panel
let S = null, saveTimer = null;
async function loadSettings(){ S = (await (await fetch('api/settings')).json()).search; drawTrack(); }
function drawTrack(){
  $('t_levels').innerHTML = LV.map(l => {
    const on = l === 'unclear' ? S.include_unclear : S.levels.includes(l);
    const tip = {intern: 'internships', entry: `≤ ${S.entry_max_years} yrs or new grad / I`, junior: `≤ ${S.junior_max_years} yrs or II`,
      mid: `≤ ${S.mid_max_years} yrs`, senior: 'more, or senior titles', unclear: 'no level stated'}[l];
    return `<span class="chip lv ${on ? 'on' : ''}" data-lv="${l}" title="${esc(tip)}">${cap(l)}</span>`;
  }).join('') + '<a href="settings" class="hint" style="margin-left:6px">year ranges, companies…</a>';
  document.querySelectorAll('[data-list]').forEach(el => {
    const k = el.dataset.list;
    el.innerHTML = S[k].map((w, i) => `<span class="chip">${esc(w)}<button title="Remove" data-k="${k}" data-i="${i}">×</button></span>`).join('') +
      `<input placeholder="+ add, press Enter" data-add="${k}">`;
  });
  const lv = LV.filter(l => l === 'unclear' ? S.include_unclear : S.levels.includes(l));
  $('trackSummary').textContent = `· ${lv.join(', ')} · ${S.search_keywords.length} search terms · ${S.title_keywords.length} title keywords`;
}
async function saveSettings(msg){
  const r = await fetch('api/settings', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(S)});
  if (!r.ok) { $('saved').textContent = ''; alert((await r.json()).error); return loadSettings(); }
  $('saved').textContent = msg; clearTimeout(saveTimer); saveTimer = setTimeout(() => $('saved').textContent = '', 4000);
  drawTrack(); reloadData();
}
$('track').addEventListener('click', e => {
  const lv = e.target.dataset && e.target.dataset.lv;
  if (lv) {
    if (lv === 'unclear') S.include_unclear = !S.include_unclear;
    else S.levels = S.levels.includes(lv) ? S.levels.filter(x => x !== lv) : [...S.levels, lv];
    return saveSettings('Saved. List updated.');
  }
  if (e.target.matches('.chip button')) {
    const k = e.target.dataset.k; S[k] = S[k].filter((_, i) => i !== +e.target.dataset.i);
    saveSettings(k.endsWith('search_keywords') || k === 'browser_keywords' ? 'Saved. Applies on the next Refresh.' : 'Saved. List updated.');
  }
});
$('track').addEventListener('keydown', e => {
  const k = e.target.dataset && e.target.dataset.add;
  if (!k || e.key !== 'Enter') return;
  const v = e.target.value.trim(); if (!v) return;
  if (!S[k].some(x => x.toLowerCase() === v.toLowerCase())) S[k] = [...S[k], v];
  saveSettings(k === 'search_keywords' || k === 'browser_keywords' ? 'Saved. Applies on the next Refresh.' : 'Saved. List updated.');
  setTimeout(() => { const inp = document.querySelector(`[data-add="${k}"]`); if (inp) inp.focus(); }, 50);
});

// ---------------------------------------------------------------- state filter events
$('stbtn').onclick = e => { e.stopPropagation(); $('stpop').hidden = !$('stpop').hidden; };
document.addEventListener('click', e => { if (!$('stpop').hidden && !e.target.closest('.stwrap')) $('stpop').hidden = true; });
$('stpop').addEventListener('change', e => {
  if (e.target.type !== 'checkbox') return;
  e.stopPropagation();
  e.target.checked ? SEL.add(e.target.value) : SEL.delete(e.target.value);
  saveStates();
}, true);
$('stpop').addEventListener('click', e => {
  const a = e.target.dataset && e.target.dataset.st; if (!a) return;
  SEL = a === 'all' || a === 'none' ? new Set() : new Set(['TX']);
  saveStates();
});

// ---------------------------------------------------------------- start
fillSelects(); drawStates(); render();
if (live) {
  $('nav').innerHTML = '<button class="btn primary" id="runbtn">Refresh</button><a class="btn" href="settings">Settings</a>';
  $('runbtn').onclick = refresh;
  $('scanClose').onclick = () => { $('scan').hidden = true; };
  $('track').hidden = false;
  loadSettings(); poll();
}
</script></body></html>
"""
