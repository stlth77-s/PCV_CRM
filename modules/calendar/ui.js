(function () {
const { html, put, $, $$, api } = PCV, P = PCV;
P.page('calendar', async (box, params) => {
  const y = +(params.get('y') || P.me.today.slice(0, 4)), d = await api('/api/calendar/' + y), w = P.me.manager, sel = new Set();
  const count = c => { let n = 0; for (let t = `${y}-01-01`; t < `${y + 1}-01-01`; t = P.addDays(t, 1)) if (((d.nights[t] || {}).cls || 'Non-prime') === c) n++; return n; };
  const made = d.status !== 'Not made', groups = {};
  for (const [n, i] of Object.entries(d.nights).sort()) if (i.label) { const g = (groups[i.label] ||= []), l = g[g.length - 1]; if (l && P.addDays(l.b, 1) === n && l.cls === i.cls && l.m === i.min_nights) l.b = n; else g.push({ a: n, b: n, cls: i.cls, m: i.min_nights }); }
  put(box, html`<div class="head"><h1>${y} prime calendar</h1>${P.pill(d.status, d.status === 'Published' ? 'ok' : 'warn')}<button class="btn" data-y="${y - 1}">◀ ${y - 1}</button><button class="btn" data-y="${y + 1}">${y + 1} ▶</button><button class="btn" data-do="print">Print</button></div>
    ${w ? html`<div class="bar">${d.status !== 'Published' ? html`<button class="btn ${made ? '' : 'go'}" id="mk">${made ? 'Rebuild from the usual pattern' : 'Build from the usual pattern'}</button>` : ''}${made ? html`<button class="btn ${d.status === 'Published' ? '' : 'go'}" id="pub">${d.status === 'Published' ? 'Unpublish' : 'Publish for booking'}</button><span class="soft">Drag or tap nights to select them, then change them.</span>` : ''}</div>` : ''}
    <div id="tools"></div><div class="key" style="margin:0 0 14px"><span><i style="background:var(--prime)"></i>Prime, ${count('Prime')} nights</span><span><i style="background:var(--nonbg);border:1px solid var(--line)"></i>Non-prime, ${count('Non-prime')} nights</span><span>A dot marks a holiday minimum stay</span></div>
    <div class="card year">${Array.from({ length: 12 }, (_, m) => { const f = new Date(y, m, 1), n = new Date(y, m + 1, 0).getDate(); return html`<section class="month"><h2>${f.toLocaleDateString('en-US', { month: 'long' })}</h2><div class="mg">${'SMTWTFS'.split('').map(x => html`<span>${x}</span>`)}${Array.from({ length: f.getDay() }, () => html`<i></i>`)}${Array.from({ length: n }, (_, i) => { const k = P.iso(new Date(y, m, i + 1)), v = d.nights[k] || {}; return html`<button data-n="${k}" class="${v.cls === 'Prime' ? 'prime' : ''} ${v.min_nights ? 'min' : ''}" title="${[v.cls || 'Non-prime', v.label, v.min_nights ? v.min_nights + '-night minimum' : '', d.booked[k] ? d.booked[k] + ' sites booked' : ''].filter(Boolean).join(', ')}" aria-label="${P.date(k, 1)}, ${v.cls || 'Non-prime'}">${i + 1}</button>`; })}</div></section>`; })}</div>
    <section class="card" style="margin-top:14px"><h2>Named dates</h2>${Object.keys(groups).length ? html`<ul class="list">${Object.entries(groups).map(([l, g]) => html`<li><span><b>${l}</b> ${P.pill(g[0].cls, g[0].cls === 'Prime' ? 'prime' : 'info')}</span><span>${g.length > 4 ? `${g.length} separate dates, ${P.date(g[0].a)} to ${P.date(g[g.length - 1].b)}` : g.map(x => (x.a === x.b ? P.date(x.a) : `${P.date(x.a)} to ${P.date(x.b)}`) + (x.m ? ` (${x.m}-night minimum)` : '')).join('; ')}</span></li>`)}</ul>` : html`<p class="soft">Nothing yet. Build the year to start.</p>`}</section>`);
  $$('[data-y]', box).forEach(b => b.onclick = () => P.go('p/calendar?y=' + b.dataset.y));
  if (!w) return;
  const run = async (u, b, m) => { try { await api(u, b); P.toast(m); P.render(); } catch (e) { P.toast(e.message, true); } };
  const mk = $('#mk', box), pub = $('#pub', box);
  if (mk) mk.onclick = async () => { if (made && !await P.confirm(`Rebuild ${y}? Any nights changed by hand go back to the pattern.`, 'Rebuild')) return; run(`/api/calendar/${y}/build`, {}, 'Calendar built'); };
  if (pub) pub.onclick = () => run(`/api/calendar/${y}/status`, { publish: d.status !== 'Published' }, d.status === 'Published' ? 'Back to draft' : 'Published');
  if (!made) return;
  const tools = () => {
    $$('[data-n]', box).forEach(b => b.classList.toggle('sel', sel.has(b.dataset.n)));
    if (!sel.size) return put($('#tools', box), '');
    if (!$('#lab', box)) {
      put($('#tools', box), html`<div class="note"><div class="bar" style="margin:0"><b id="cnt"></b><input id="lab" placeholder="Name, like Clam Festival" aria-label="Name"><input id="mn" inputmode="numeric" placeholder="Minimum nights" aria-label="Minimum nights" size="14"><button class="btn go" data-c="Prime">Make prime</button><button class="btn" data-c="Non-prime">Make non-prime</button><button class="btn" id="clr">Clear</button></div></div>`);
      $$('[data-c]', box).forEach(b => b.onclick = () => run(`/api/calendar/${y}/paint`, { nights: [...sel], cls: b.dataset.c, label: $('#lab', box).value.trim(), min_nights: $('#mn', box).value }, 'Calendar changed'));
      $('#clr', box).onclick = () => { sel.clear(); tools(); };
    }
    $('#cnt', box).textContent = sel.size + (sel.size === 1 ? ' night' : ' nights');
  };
  let from = null; const g = $('.year', box);
  g.onpointerdown = e => { const b = e.target.closest('[data-n]'); if (b && e.pointerType === 'mouse') { from = b.dataset.n; e.preventDefault(); } };
  g.onpointerover = e => { const b = e.target.closest('[data-n]'); if (!from || !b || b.dataset.n === from && !sel.size) return; const [a, z] = [from, b.dataset.n].sort(); for (let t = a; t <= z; t = P.addDays(t, 1)) sel.add(t); g.moved = true; tools(); };
  addEventListener('pointerup', () => { from = null; }, { passive: true });
  g.onclick = e => { const b = e.target.closest('[data-n]'); if (g.moved) { g.moved = false; return; } if (!b) return; const n = b.dataset.n; sel.has(n) ? sel.delete(n) : sel.add(n); tools(); };
});
})();
