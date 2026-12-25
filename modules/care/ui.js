(function () {
const { html, put, $, $$, api } = PCV, P = PCV;
const rv = { label: 'RV', get: r => r.rv }, owner = { label: 'Owner', get: r => r.owner }, space = { label: 'Space', get: r => r.space }, plate = { label: 'Plate', get: r => r.plate };
/* A list with count buttons on top that filter it */
function screen(box, title, rows, tiles, cols, extra) {
  let on = tiles.findIndex(t => t.on); if (on < 0) on = 0;
  put(box, html`<div class="head"><h1>${title}</h1>${extra || ''}</div><div class="facts">${tiles.map((t, i) => html`<button class="${t.bad ? 'bad' : ''}" data-i="${i}" aria-pressed="${i === on}">${t.label}<b>${rows.filter(t.f).length}</b></button>`)}</div>
    <div class="bar"><input type="search" id="q" placeholder="Owner, plate or space" aria-label="Filter"><button class="btn" id="csv">Export</button><button class="btn" id="mail">Copy owner emails</button><button class="btn" data-do="print">Print</button></div><div id="g"></div>`);
  const g = P.grid($('#g', box), cols, rows.filter(tiles[on].f), { table: 'trailers', empty: 'None. Nice.' });
  $$('[data-i]', box).forEach(b => b.onclick = () => { on = +b.dataset.i; $$('[data-i]', box).forEach(x => x.setAttribute('aria-pressed', x === b)); g.set(rows.filter(tiles[on].f)); });
  $('#q', box).oninput = e => { g.st.q = e.target.value.trim(); g.draw(); };
  $('#csv', box).onclick = () => P.csv(title, [...cols, { label: 'Phone', get: r => r.phone }, { label: 'Email', get: r => r.email }], g.st.shown);
  $('#mail', box).onclick = async () => { const m = [...new Set(g.st.shown.map(r => r.email).filter(Boolean))]; try { await navigator.clipboard.writeText(m.join('; ')); P.toast(m.length + ' addresses copied. Paste them into Bcc.'); } catch (e) { P.dialog(html`<div class="in"><h2>${m.length} email addresses</h2><textarea style="width:100%;min-height:160px" readonly>${m.join('; ')}</textarea><div class="acts"><button class="btn" data-do="close">Close</button></div></div>`); } };
}
P.careScreen = screen; P.careCols = { rv, owner, space, plate };
P.page('care', async box => {
  const rows = (await api('/api/care/overview')).rows;
  screen(box, 'Trailer care', rows, [{ label: 'Need action now', bad: 1, f: r => r.health === 'bad' }, { label: 'Look at soon', f: r => r.health === 'warn' }, { label: 'Fine', f: r => r.health === 'ok' }, { label: 'All active RVs', f: () => true }],
    [rv, owner, space, { label: 'What needs attention', get: r => r.flags.join(', '), view: r => r.flags.map(f => html`${P.pill(f, /expired|too old|Unsafe/.test(f) || (r.idle === 'bad' && /Sitting/.test(f)) ? 'bad' : 'warn')} `) }, { label: 'Open repairs', num: 1, get: r => r.open_work || '' }, { label: 'Paid through', get: r => r.paid_through, view: r => r.rent === 'bad' ? P.pill(P.date(r.paid_through), 'bad') : P.date(r.paid_through) }]);
});
P.page('registration', async box => {
  const rows = (await api('/api/care/overview')).rows, d = r => r.reg_expires ? P.days(P.me.today, r.reg_expires) : null;
  const say = (v, t) => v ? html`${P.date(v)} ${t === 'bad' ? P.pill('Expired', 'bad') : t === 'warn' ? P.pill('Due soon', 'warn') : ''}` : P.pill('Not on file', 'warn');
  screen(box, 'Registration', rows, [{ label: 'Expired', bad: 1, f: r => r.reg === 'bad' }, { label: 'Next 30 days', f: r => d(r) != null && d(r) >= 0 && d(r) <= 30 }, { label: '31 to 90 days', f: r => d(r) > 30 && d(r) <= 90 }, { label: 'Not on file', f: r => r.reg === 'none' }, { label: 'Insurance expired', f: r => r.ins === 'bad' }, { label: 'All', f: () => true }],
    [rv, owner, plate, space, { label: 'Registration expires', get: r => r.reg_expires, view: r => html`${say(r.reg_expires, r.reg)}${r.non_op ? P.pill('PNO filed', 'info') : ''}` }, { label: 'Insurance expires', get: r => r.ins_expires, view: r => say(r.ins_expires, r.ins) }]);
});
P.page('tires', async box => {
  const rows = (await api('/api/care/overview')).rows, lim = P.addDays(P.me.today, 14);
  const soon = new Set((await api('/api/t/moves')).rows.filter(m => !['Done', 'Cancelled'].includes(m.status) && m.date >= P.me.today && m.date <= lim && /^Tow/.test(m.kind)).map(m => m.trailer_id));
  screen(box, 'Tire dates', rows, [{ label: 'Too old or unsafe', bad: 1, f: r => r.tires === 'bad' }, { label: 'Aging', f: r => r.tires === 'warn' }, { label: 'Fine', f: r => r.tires === 'ok' }, { label: 'Not recorded', f: r => r.tires === 'none' }, { label: 'Old tires, tow within 14 days', bad: 1, f: r => r.tires === 'bad' && soon.has(r.id) }, { label: 'All', f: () => true }],
    [rv, owner, space, { label: 'Oldest tire', num: 1, get: r => r.tire_age, view: r => r.tire_age == null ? P.pill('Not recorded', 'warn') : P.pill(r.tire_age + ' years', r.tires) }, { label: 'Made about', get: r => r.tire_made, view: r => P.date(r.tire_made) }, { label: 'Tires on file', num: 1, get: r => r.tire_count || '' }],
    html`<a class="btn" href="#/t/tires">Every tire</a>`);
});
})();
