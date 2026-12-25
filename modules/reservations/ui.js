(function () {
const { html, raw, put, $, $$, api } = PCV, P = PCV;
const ft = s => s.max_length ? `${s.max_length}${s.longer_ok ? '+' : ''} ft` : 'length not set';

/* What a stay costs and which rules it touches */
P.quoteView = q => html`${q.stop.length ? html`<div class="note bad"><ul>${q.stop.map(x => html`<li>${x}</li>`)}</ul></div>` : ''}
  ${q.rules.length ? html`<div class="note warn"><b>Booking rules</b><ul>${q.rules.map(x => html`<li>${x}</li>`)}</ul></div>` : ''}
  ${(q.notes || []).length ? html`<div class="note"><b>About this site</b><ul>${q.notes.map(x => html`<li>${x}</li>`)}</ul></div>` : ''}
  <dl><dt>Nights</dt><dd>${q.nights} <span class="soft">(${q.free_prime + q.paid_prime} prime, ${q.free_nonprime + q.paid_nonprime} non-prime)</span></dd>
  ${q.free_prime + q.free_nonprime ? html`<dt>Free nights used</dt><dd>${q.free_prime} prime, ${q.free_nonprime} non-prime</dd>` : ''}
  ${(q.balances || []).filter(b => b.shares).map(b => html`<dt>Left in ${b.year} before this</dt><dd>${b.prime_left} prime, ${b.nonprime_left} non-prime</dd>`)}
  ${q.subtotal ? html`<dt>Site charges</dt><dd>${P.money(q.subtotal)}</dd>${q.taxes.map(t => html`<dt>${t.label} ${t.pct}%</dt><dd>${P.money(t.amount)}</dd>`)}` : ''}<dt>Total</dt><dd><b>${P.money(q.total)}</b></dd></dl>`;

async function dialog(r = {}) {
  const id = r.id || 0, F = (name, label, type, o) => ({ name, label, type, ...o });
  const fs = [F('account_id', 'Who is it for', 'ref', { ref: 'accounts', required: 1 }), F('trailer_id', 'RV on file', 'ref', { ref: 'trailers' }), F('arrive', 'Arrive', 'date', { required: 1 }), F('depart', 'Depart', 'date', { required: 1 }),
    F('use_free', 'Use shareholder free nights', 'bool'), F('deliver', 'Tow it from storage and back', 'bool'), F('rv_length', 'RV length (ft)', 'num', { help: 'If the RV isn\'t on file' }), F('rv_kind', 'RV type', 'select', { options: ['', 'Travel trailer', 'Fifth wheel', 'Toy hauler', 'Motorhome', 'Tent trailer', 'Boat trailer', 'Other'], default: '' }), F('rv_slides', 'Slide-outs', 'select', { options: ['', 'None', 'Driver side', 'Passenger side', 'Both sides'], default: '' }), F('rv_desc', 'RV description', 'text'), F('guests', 'Guests', 'int', { default: 2 }), F('pets', 'Pets', 'int', { default: 0 })];
  const more = [F('notes', 'Notes', 'long')];
  if (id) more.unshift(F('charge_fee', 'Charge the date-change fee', 'bool'));
  if (P.me.manager) more.push(F('override', 'Reason for overriding a rule', 'text', { help: 'Managers only. Leave blank to keep the rules.' }));
  const all = [...fs, F('site_id'), ...more];
  const form = P.ask(id ? 'Change ' + r.conf_no : 'New reservation', fs, r, async v => {
    if (v.override === undefined) delete v.override;
    const el = form.elements; Object.assign(v, { site_id: +el.site_id.value || null, account_id: +v.account_id || null, trailer_id: +v.trailer_id || null, notes: el.notes.value, override: el.override ? el.override.value : '', charge_fee: el.charge_fee && el.charge_fee.checked });
    const d = await api('/api/reservations' + (id ? '/' + id : ''), v, id ? 'PUT' : 'POST');
    P.toast(id ? 'Stay changed' : 'Reserved'); P.close(); const h = '#/r/reservations/' + d.id; location.hash === h ? P.render() : location.hash = h;
  }, { save: id ? 'Save changes' : 'Reserve', after: html`<div class="fields" style="margin-top:12px"><label class="full">Site *<select name="site_id"><option value="">Pick the dates first</option></select></label><div class="full"><button type="button" class="btn" id="mapb">Pick on the site map</button><div id="mapx" style="--smh:52vh;margin-top:8px" hidden></div></div></div><div id="qv" style="margin:14px 0" aria-live="polite"></div><div class="fields">${more.map(f => P.input(f, r))}</div>`,
    wire: f => {
      let t, last = '', sm = null, open = null;
      const mx = $('#mapx', f), S = f.elements.site_id;
      $('#mapb', f).onclick = () => {
        mx.hidden = !mx.hidden; $('#mapb', f).textContent = mx.hidden ? 'Pick on the site map' : 'Hide the map'; if (mx.hidden) return;
        sm = SiteMap.mount(mx, { zoom: innerWidth < 860 ? 3 : 1.5, state: n => { const s = open && open.get(n); return !open ? { off: 1, t: 'Pick the dates first' } : s ? { c: (s.broken || []).length ? 'small' : '', t: `Site ${n}, ${ft(s)}, ${(s.broken || []).length ? s.broken.join(' ') : ['open', ...(s.notes || [])].join('; ')}` } : { c: 'taken', off: 1, t: `Site ${n} isn't open for this stay` }; },
          pick: (n, off) => { if (off) return P.toast(open ? `Site ${n} is booked, closed or too short for this stay.` : 'Pick the dates first.', true); S.value = open.get(n).id; sm.mark(n); S.dispatchEvent(new Event('change', { bubbles: true })); P.toast('Site ' + n + ' picked'); } });
        const cur = open && [...open.values()].find(s => String(s.id) === S.value); if (cur) setTimeout(() => sm.mark(cur.number, true), 200);
      };
      const go = () => { clearTimeout(t); t = setTimeout(look, 200); };
      async function look() {
        const e = f.elements, a = e.arrive.value, b = e.depart.value, sel = e.site_id;
        if (!a || !b || b <= a) return put($('#qv', f), a && b ? html`<div class="note bad">Departure has to be after arrival.</div>` : '');
        try {
          let len = +e.rv_length.value || 0;
          let kind = e.rv_kind.value, slides = e.rv_slides.value;
          if (e.trailer_id.value) { const tr = (await api('/api/t/trailers/' + e.trailer_id.value)).row; len ||= tr.length || 0; kind = tr.kind || kind; slides = tr.slides || slides; e.rv_kind.value = kind; if (tr.slides) e.rv_slides.value = slides; }
          const key = [a, b, len, kind, slides].join();
          if (key !== last) {
            const keep = sel.value || r.site_id || '', s = (await api(`/api/open-sites?arrive=${a}&depart=${b}&length=${len}&id=${id}&kind=${encodeURIComponent(kind)}&slides=${encodeURIComponent(slides)}`)).rows; last = key; open = new Map(s.map(x => [x.number, x])); if (sm) sm.draw();
            put(sel, html`<option value="">${s.length ? `${s.length} sites are open` : 'No sites are open for these dates'}</option>${s.map(x => html`<option value="${x.id}" ${String(x.id) === String(keep) ? raw('selected') : ''}>Site ${x.number} · ${x.max_length}${x.longer_ok ? '+' : ''} ft${x.rate_add ? ' · +' + P.money(x.rate_add) : ''}${(x.broken || []).length ? ' · breaks a site rule' : (x.notes || []).length ? ' · ' + x.notes[0] : ''}</option>`)}`);
          }
          const q = await api('/api/quote', { id, account_id: +e.account_id.value || null, trailer_id: +e.trailer_id.value || null, site_id: +sel.value || null, arrive: a, depart: b, use_free: e.use_free.checked, rv_length: len, rv_kind: kind, rv_slides: slides });
          put($('#qv', f), html`<div class="card">${P.quoteView(q)}</div>`);
        } catch (x) { put($('#qv', f), P.problem(x)); }
      }
      f.addEventListener('change', async e => {
        if (e.target.name === 'account_id' && e.target.value && !id) {
          const d = await api('/api/t/accounts/' + e.target.value), sh = (d.related.find(x => x.table === 'shares') || { rows: [] }).rows.some(s => s.status === 'Active'), rv = (d.related.find(x => x.table === 'trailers') || { rows: [] }).rows.filter(t => t.status === 'Active');
          f.elements.use_free.checked = sh;
          if (rv.length === 1) { f.elements.trailer_id.value = rv[0].id; $('[data-for=trailer_id]', f).value = rv[0]._title; }
        }
        go();
      });
      f.addEventListener('input', e => { if (['rv_length'].includes(e.target.name)) go(); });
      if (r.arrive) look();
    } });
}
P.act('newres', async el => { const p = el.dataset.p ? JSON.parse(el.dataset.p) : {}; if (p.account_id && !p.account_id__label) p.account_id__label = (await api('/api/t/accounts/' + p.account_id)).row.name; return dialog(p); });
P.act('changeres', async el => { const d = await api('/api/t/reservations/' + el.dataset.id), r = d.row; if (!['Pending', 'Confirmed', 'Checked in'].includes(r.status)) throw new Error(`A ${r.status.toLowerCase()} reservation can't be changed.`); r.use_free = r.use_type === 'Shareholder'; r.deliver = (d.related.find(x => x.table === 'moves') || { rows: [] }).rows.some(m => m.status !== 'Cancelled'); return dialog(r); });

P.extra('reservations', async (box, r) => {
  const w = P.T('reservations').can_write, B = (to, l, c = '') => html`<button class="btn ${c}" data-st="${to}">${l}</button>`;
  put(box, html`<div class="bar">${w && r.status === 'Pending' ? B('Confirmed', 'Confirm without payment') : ''}${w && r.status === 'Confirmed' && r.arrive <= P.me.today ? B('Checked in', 'Check in', 'go') : ''}${w && r.status === 'Checked in' ? B('Checked out', 'Check out', 'go') : ''}
    ${w && !['Cancelled'].includes(r.status) || r.balance < 0 ? html`<button class="btn" id="pay">${r.balance < 0 ? 'Record refund' : 'Take payment'}</button>` : ''}${w && ['Pending', 'Confirmed'].includes(r.status) ? html`<button class="btn danger" id="cx">Cancel reservation</button>` : ''}<a class="btn" href="#/p/map?a=${r.arrive}&b=${r.depart}&s=${(r.site_id__label || '').replace('Site ', '')}">See it on the map</a><button class="btn" data-do="print">Print</button></div>
    <div class="facts"><div>Stay<b>${r.nights} nights</b>${P.date(r.arrive, 1)} to ${P.date(r.depart, 1)}</div><div>Total<b>${P.money(r.total)}</b>${r.free_prime + r.free_nonprime ? `${r.free_prime} prime and ${r.free_nonprime} non-prime nights free` : 'Paid stay'}</div><div>Paid<b>${P.money(r.paid)}</b></div><div class="${r.balance ? 'bad' : ''}">${r.balance < 0 ? 'Refund due' : 'Balance'}<b>${P.money(Math.abs(r.balance))}</b></div></div>`);
  $$('[data-st]', box).forEach(b => b.onclick = async () => { try { if (b.dataset.st === 'Checked out' && r.depart > P.me.today && !await P.confirm('They\'re leaving early. Free up the remaining nights?', 'Check out')) return; await api(`/api/reservations/${r.id}/status`, { status: b.dataset.st }); P.toast(b.dataset.st); P.render(); } catch (e) { P.toast(e.message, true); } });
  const pay = $('#pay', box); if (pay) pay.onclick = () => P.edit('payments', null, { reservation_id: r.id, amount: Math.abs(r.balance) || '', kind: r.balance < 0 ? 'Refund' : 'Payment', date: P.me.today });
  const cx = $('#cx', box); if (cx) cx.onclick = async () => {
    const t = await api(`/api/reservations/${r.id}/cancel-terms`);
    P.ask('Cancel ' + r.conf_no, [{ name: 'note', label: 'Reason', type: 'text' }], {}, async v => { await api(`/api/reservations/${r.id}/status`, { status: 'Cancelled', ...v }); P.toast('Cancelled'); P.close(); P.render(); },
      { save: 'Cancel reservation', intro: html`<p>${t.paid ? t.in_time ? `Arrival is ${t.days} days away, so ${P.money(t.refund)} is due back after the ${P.money(t.fee)} fee.` : `Arrival is ${t.days} days away, which is too late for a refund.` : 'Nothing has been paid.'} Free nights go back to the shareholder, and any tows are cancelled.</p>` });
  };
});

/* Site map: who is where, for any dates */
P.page('map', async (box, params) => {
  const a = params.get('a') || P.me.today, b = params.get('b') > a ? params.get('b') : P.addDays(a, 1), len = +params.get('len') || 0, n = Math.min(45, P.days(a, b)), d = await api(`/api/tape?start=${a}&days=${n}`), by = {}, sites = new Map(d.sites.map(s => [s.number, s]));
  for (const r of d.reservations) if (r.status !== 'Checked out' || r.depart > a) (by[r.site_id] ||= []).push(r);
  const st = k => { const s = sites.get(k); if (!s) return { off: 1, t: `Site ${k} isn't in the list` }; const rs = by[s.id], T = `Site ${k}, ${ft(s)}`;
    if (rs) return { c: rs.some(r => r.status === 'Pending') ? 'hold' : rs[0].use_type === 'Shareholder' ? 'sh' : 'paid', t: `${T}: ${rs.map(r => `${r.name}, ${P.date(r.arrive)} to ${P.date(r.depart)}`).join('; ')}` };
    if (s.status !== 'Open') return { c: 'shut', t: `${T}: ${s.status.toLowerCase()}` };
    return len && s.max_length && len > s.max_length && !s.longer_ok ? { c: 'small', t: `${T}: too short for ${len} ft` } : { t: `${T}: open` }; };
  const all = [...sites.keys()].map(k => st(k).c), C = c => all.filter(x => x === c).length, sw = c => html`<i style="background:${c}"></i>`;
  put(box, html`<div class="head"><h1>Site map</h1><button class="btn" data-do="print">Print</button></div>
    <div class="bar"><label>From <input type="date" id="a" value="${a}"></label><label>to <input type="date" id="b" value="${b}"></label><input id="len" inputmode="decimal" size="12" placeholder="RV length (ft)" aria-label="RV length in feet" value="${len || ''}"><input type="search" id="find1" inputmode="numeric" size="11" placeholder="Find site no." aria-label="Find a site number"></div>
    <div class="key" style="margin:0 0 10px"><span><b>${all.filter(x => !x).length}</b> open (shown in the map's own size colors)</span><span>${sw('#083f49')}Shareholder nights, ${C('sh')}</span><span>${sw('#7a4a8c')}Paid stay, ${C('paid')}</span><span>${sw('#8a5a00')}Waiting for payment, ${C('hold')}</span>${C('shut') ? html`<span>${sw('#a82020')}Closed, ${C('shut')}</span>` : ''}${len ? html`<span>${sw('#4d5b5f')}Too short, ${C('small')}</span>` : ''}</div><div id="m" style="--smh:calc(100vh - 235px)"></div>`);
  const go = () => { const A = $('#a', box).value || a; let B = $('#b', box).value; if (!(B > A)) B = P.addDays(A, 1); const L = parseFloat($('#len', box).value) || 0; P.go(`p/map?a=${A}&b=${B}${L ? '&len=' + L : ''}`); };
  ['a', 'b', 'len'].forEach(i => $('#' + i, box).onchange = go);
  const pick = k => { const s = sites.get(k), rs = s && by[s.id]; if (!s) return; map.mark(k);
    P.dialog(html`<div class="in"><h2>Site ${k}</h2><p>${ft(s)}${s.status === 'Open' ? '' : ', ' + s.status.toLowerCase()}</p>${rs ? html`<ul class="list">${rs.map(r => html`<li><span><b>${r.name}</b><br><span class="small soft">${P.date(r.arrive)} to ${P.date(r.depart)} · ${r.conf_no}</span></span><button class="btn" data-res="${r.id}">Open</button></li>`)}</ul>` : html`<p>Nothing booked ${P.date(a)} to ${P.date(b)}.</p>`}<div class="acts"><button class="btn" data-do="close">Close</button><button class="btn" data-site>Site record</button>${!rs && s.status === 'Open' && P.T('reservations').can_write ? html`<button class="btn go" data-book>Reserve this site</button>` : ''}</div></div>`);
    const D = $('#dlg'); $$('[data-res]', D).forEach(x => x.onclick = () => { P.close(); P.go('r/reservations/' + x.dataset.res); }); $('[data-site]', D).onclick = () => { P.close(); P.go('r/sites/' + s.id); };
    const bk = $('[data-book]', D); if (bk) bk.onclick = () => dialog({ site_id: s.id, arrive: a, depart: b, rv_length: len || null }); };
  const map = SiteMap.mount($('#m', box), { state: st, pick, focus: params.get('s') });
  $('#find1', box).oninput = e => { const k = e.target.value.trim(); if (sites.has(k)) map.mark(k, true); }; $('#find1', box).onkeydown = e => { if (e.key === 'Enter' && sites.has(e.target.value.trim())) pick(e.target.value.trim()); };
});
P.extra('sites', (box, r) => { put(box, html`<div class="bar"><a class="btn" href="#/p/map?s=${r.number}">See it on tonight's map</a></div>`); });

/* Site chart */
P.page('tape', async (box, params) => {
  const start = params.get('d') || P.me.today, days = innerWidth < 860 ? 14 : 28, d = await api(`/api/tape?start=${start}&days=${days}`);
  const loops = [...new Set(d.sites.map(s => s.loop).filter(Boolean))], D = Array.from({ length: d.days }, (_, i) => P.addDays(d.start, i)), by = {};
  for (const r of d.reservations) (by[r.site_id] ||= []).push(r);
  put(box, html`<div class="head"><h1>Site chart</h1><button class="btn" data-g="${-7}" aria-label="Back a week">◀</button><button class="btn" data-g="0">Today</button><button class="btn" data-g="7" aria-label="Ahead a week">▶</button></div>
    <div class="bar"><input type="date" id="d" value="${d.start}" aria-label="Start date"><select id="l" aria-label="Sites"><option value="">All sites</option>${loops.map(l => html`<option>${l}</option>`)}</select><select id="o" aria-label="Show"><option value="">Booked and open</option><option value="open">Open the whole time</option><option value="booked">With bookings</option></select><input type="search" id="q" placeholder="Guest or site" aria-label="Guest or site"></div>
    <div class="tape" tabindex="0" aria-label="Site chart"></div><div class="key"><span><i style="background:var(--free)"></i>Shareholder nights</span><span><i style="background:var(--paid)"></i>Paid stay</span><span><i style="background:var(--warnbg);border:1px solid var(--warn)"></i>Waiting for payment</span><span><i style="background:var(--prime)"></i>Prime night</span><span><i style="background:var(--non)"></i>Non-prime night</span><span>Tap an open night to book it</span></div>`);
  const tp = $('.tape', box);
  const draw = () => {
    const l = $('#l', box).value, o = $('#o', box).value, q = $('#q', box).value.toLowerCase().trim();
    const ss = d.sites.filter(s => (!l || s.loop === l) && (!o || (o === 'open' ? !by[s.id] && s.status === 'Open' : by[s.id])) && (!q || s.number === q || (by[s.id] || []).some(r => (r.name + r.conf_no).toLowerCase().includes(q))));
    put(tp, html`<div class="r h"><div class="s small">Site</div>${D.map(n => { const i = d.nights[n] || {}, dt = new Date(n + 'T12:00'); return html`<div class="dh ${i.cls === 'Prime' ? 'prime' : ''} ${n === P.me.today ? 'now' : ''}" title="${i.label || i.cls || 'Non-prime'}">${dt.getDate() === 1 || n === d.start ? dt.toLocaleDateString('en-US', { month: 'short' }) : dt.toLocaleDateString('en-US', { weekday: 'short' })}<b>${dt.getDate()}</b></div>`; })}</div>
      ${ss.map(s => html`<div class="r"><div class="s" title="${ft(s)}">${s.number} <span class="soft small">${s.max_length || ''}${s.longer_ok ? '+' : ''}</span></div><div class="days ${s.status === 'Open' ? '' : 'shut'}" data-s="${s.id}" style="width:calc(var(--d)*${d.days})">${(by[s.id] || []).map(r => { const a = Math.max(0, P.days(d.start, r.arrive)), b = Math.min(d.days, P.days(d.start, r.depart)), cl = r.arrive < d.start ? 0 : .5, cr = P.days(d.start, r.depart) >= d.days ? 0 : .5;
        return html`<button class="bk ${r.status === 'Pending' ? 'pend' : r.use_type === 'Shareholder' ? 'sh' : ''} ${r.status === 'Checked out' ? 'out' : ''}" data-id="${r.id}" style="left:calc(var(--d)*${a + cl} + 1px);width:calc(var(--d)*${Math.max(.5, b + cr - a - cl)} - 3px)" title="${r.name}, ${P.date(r.arrive)} to ${P.date(r.depart)}, ${r.status}">${r.name}</button>`; })}</div></div>`)}${ss.length ? '' : html`<div class="empty">No sites match.</div>`}`);
  };
  draw(); ['l', 'o', 'q'].forEach(i => $('#' + i, box).oninput = draw);
  $('#d', box).onchange = e => e.target.value && P.go('p/tape?d=' + e.target.value);
  $$('[data-g]', box).forEach(b => b.onclick = () => P.go('p/tape?d=' + (b.dataset.g === '0' ? P.me.today : P.addDays(d.start, +b.dataset.g))));
  tp.onclick = e => {
    const b = e.target.closest('.bk'); if (b) return P.go('r/reservations/' + b.dataset.id);
    const row = e.target.closest('.days'); if (!row || row.classList.contains('shut') || !P.T('reservations').can_write) return;
    const i = Math.floor((e.clientX - row.getBoundingClientRect().left) / (row.offsetWidth / d.days)), a = P.addDays(d.start, i), wd = new Date(a + 'T12:00').getDay();
    dialog({ site_id: +row.dataset.s, arrive: a, depart: P.addDays(a, wd === 4 ? 3 : 2) });
  };
});
})();
