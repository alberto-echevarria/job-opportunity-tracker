from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from .store import Store

FIELDS = ["key", "company", "title", "location", "level", "req_years", "reason", "dfw", "remote",
          "clearance", "status", "first_seen", "last_seen", "active", "posted", "url", "evidence", "notes"]


def write_csv(rows: list[dict], path: Path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def render_html(rows: list[dict], runs: list[dict]) -> str:
    payload = json.dumps({"jobs": rows, "runs": runs, "generated": datetime.now().strftime("%Y-%m-%d %H:%M")})
    payload = payload.replace("</", "<\\/")
    return TEMPLATE.replace("__DATA__", payload)


def build(store: Store, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = store.matches(include_unclear=True, include_closed=True)
    write_csv(rows, out_dir / "jobs.csv")
    path = out_dir / "index.html"
    path.write_text(render_html(rows, store.last_runs()), encoding="utf-8")
    return path


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Network engineer roles</title>
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1c1c1a;--mute:#6b6b66;--line:#e4e4df;--accent:#1f5eff;--good:#0f7b4a;--warn:#9a6700;--dfw:#7a2ff0}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{padding:28px 32px 8px}h1{margin:0;font-size:22px;font-weight:650;letter-spacing:-.01em}
.sub{color:var(--mute);margin-top:4px}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:14px 32px;position:sticky;top:0;background:var(--bg);border-bottom:1px solid var(--line);z-index:2}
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
.tag.entry{color:var(--good);border-color:#bfe3d1;background:#effaf4}.tag.unclear{color:var(--warn);border-color:#f0dca8;background:#fffaeb}
.tag.dfw{color:var(--dfw);border-color:#dccbfb;background:#f6f0ff}.tag.new{color:#fff;background:var(--accent);border-color:var(--accent)}
.ev{color:var(--mute);font-size:12px;margin-top:4px;max-width:420px}
details.runs{margin-top:28px;color:var(--mute)}details.runs table{margin-top:10px}.fail{color:#b3261e}
.empty{padding:40px;text-align:center;color:var(--mute)}
</style></head><body>
<header><h1>Entry-level network engineer roles</h1><div class="sub" id="sub"></div></header>
<div class="stats" id="stats"></div>
<div class="bar">
  <input type="search" id="q" placeholder="Search title, company, location">
  <select id="company"><option value="">All companies</option></select>
  <select id="level"><option value="">Entry + unclear</option><option value="entry">Entry only</option><option value="unclear">Unclear only</option></select>
  <select id="status"><option value="">Any status</option><option>new</option><option>interested</option><option>applied</option><option>ignored</option><option value="!ignored">Hide ignored</option></select>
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
const D = __DATA__;
const live = location.protocol.startsWith('http');
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let sortK = 'first_seen', sortDir = -1;
const days = s => s ? (Date.now() - Date.parse(s)) / 864e5 : 999;
[...new Set(D.jobs.map(j => j.company))].sort().forEach(c => $('company').insertAdjacentHTML('beforeend', `<option>${esc(c)}</option>`));
$('sub').textContent = `Updated ${D.generated}` + (live ? '' : ' · open through `python -m jobtracker serve` to change status');
function render(){
  const q = $('q').value.toLowerCase(), co = $('company').value, lv = $('level').value, st = $('status').value;
  let rows = D.jobs.filter(j =>
    (!q || `${j.title} ${j.company} ${j.location}`.toLowerCase().includes(q)) &&
    (!co || j.company === co) && (!lv || j.level === lv) &&
    (!st || (st === '!ignored' ? j.status !== 'ignored' : j.status === st)) &&
    (!$('dfw').checked || j.dfw || j.remote) && ($('closed').checked || j.active));
  rows.sort((a, b) => { const x = a[sortK] ?? '', y = b[sortK] ?? ''; return (x > y ? 1 : x < y ? -1 : 0) * sortDir; });
  $('rows').innerHTML = rows.map(j => {
    const tags = [
      days(j.first_seen) < 3 ? '<span class="tag new">new</span>' : '',
      `<span class="tag ${j.level}">${j.level === 'entry' ? (j.req_years != null ? j.req_years + '+ yrs' : 'junior title') : 'unclear'}</span>`,
      j.dfw ? '<span class="tag dfw">DFW</span>' : '', j.remote ? '<span class="tag">remote</span>' : '',
      j.clearance ? '<span class="tag">clearance</span>' : ''].join('');
    const sel = `<select data-key="${esc(j.key)}" ${live ? '' : 'disabled'}>` +
      ['new','interested','applied','ignored'].map(s => `<option ${s === j.status ? 'selected' : ''}>${s}</option>`).join('') + '</select>';
    return `<tr class="${j.active ? '' : 'closed'}"><td>${esc((j.first_seen || '').slice(0, 10))}</td><td>${esc(j.company)}</td>
      <td><a class="title" href="${esc(j.url)}" target="_blank" rel="noopener">${esc(j.title)}</a>${j.evidence ? `<div class="ev">“${esc(j.evidence)}”</div>` : ''}</td>
      <td class="loc">${esc(j.location)}</td><td>${tags}</td><td>${sel}</td></tr>`;
  }).join('');
  $('empty').hidden = rows.length > 0;
  const act = D.jobs.filter(j => j.active);
  $('stats').innerHTML = `<div><b>${act.length}</b>open matches</div><div><b>${act.filter(j => j.level === 'entry').length}</b>clearly entry-level</div>
    <div><b>${act.filter(j => j.dfw).length}</b>in DFW</div><div><b>${act.filter(j => days(j.first_seen) < 3).length}</b>new in 3 days</div>
    <div><b>${D.jobs.filter(j => j.status === 'applied').length}</b>applied</div>`;
}
document.addEventListener('change', async e => {
  const k = e.target.dataset && e.target.dataset.key;
  if (!k) return render();
  const r = await fetch('api/status', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: k, status: e.target.value})});
  if (r.ok) { D.jobs.find(j => j.key === k).status = e.target.value; render(); } else alert('Could not save status');
});
$('q').addEventListener('input', render);
document.querySelectorAll('th[data-k]').forEach(th => th.onclick = () => { sortDir = sortK === th.dataset.k ? -sortDir : 1; sortK = th.dataset.k; render(); });
$('runs').innerHTML = D.runs.map(r => `<tr><td>${esc(r.company)}</td><td>${esc((r.at || '').replace('T', ' ').slice(0, 16))}</td><td>${r.listed}</td>
  <td class="${r.ok ? '' : 'fail'}">${r.ok ? (r.listed ? 'ok' : 'ok but 0 jobs, check config') : esc(r.error)}</td></tr>`).join('');
render();
</script></body></html>
"""
