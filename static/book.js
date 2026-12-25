/* Online reservations: pick dates, pick a site, reserve. Shareholders sign in to use their nights. */
(function () {
'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const raw = s => ({ __h: String(s) }), esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const part = v => v == null || v === false ? '' : Array.isArray(v) ? v.map(part).join('') : v.__h !== undefined ? v.__h : esc(v);
const html = (s, ...v) => raw(s.reduce((o, x, i) => o + x + (i < v.length ? part(v[i]) : ''), '')), put = (e, h) => { e.innerHTML = part(h); return e; };
const B = window.BOOK = {};
B.api = async (u, b) => {
  let r; try { r = await fetch(u, { method: b ? 'POST' : 'GET', headers: { 'X-Requested-With': 'pcv', ...(b ? { 'Content-Type': 'application/json' } : {}) }, body: b ? JSON.stringify(b) : undefined }); } catch (e) { throw new Error("We can't reach the reservation system. Please try again in a minute."); }
  const d = await r.json().catch(() => ({ error: 'Something went wrong. Please try again.' })); if (!r.ok) throw new Error(d.error); return d;
};
const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`, add = (s, n) => { const d = new Date(s + 'T12:00'); d.setDate(d.getDate() + n); return iso(d); };
const day = s => new Date(s.slice(0, 10) + 'T12:00').toLocaleDateString('en-US', { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }), usd = n => '$' + n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
let I, st = { a: '', b: '', len: '', free: true, rv: '', month: '', sites: [], q: null }, seq = 0;

function page() {
  const m = I.member;
  put($('#root'), html`<header><div class="in"><img class="logo" src="${window.PCV_LOGO || '/static/logo.svg'}" alt="${I.resort}"><span>${I.phone ? html`<a href="tel:${I.phone.replace(/\D/g, '')}">${I.phone}</a> ` : ''}${m ? html`<button class="btn" id="out">Sign out</button>` : html`<button class="btn" id="sin">Shareholder sign-in</button>`}</span></div></header>
    <main class="in"><h1>${m ? 'Welcome, ' + m.name.split(', ').reverse().join(' ') : 'Reserve an RV site'}</h1>${I.message ? html`<div class="note">${I.message}</div>` : ''}${I.live ? '' : html`<div class="note bad">Online booking isn't open yet. You can check dates here, then call ${I.phone || 'the office'} to reserve.</div>`}
    ${m ? html`<section class="card"><h2>Your free nights</h2><div class="left">${m.balances.filter(b => b.shares).map((b, i) => html`<div>${b.year} prime<b>${b.prime_left}</b><span class="small soft">of ${b.prime} left</span></div><div>${b.year} non-prime<b>${b.nonprime_left}</b><span class="small soft">of ${b.nonprime} left</span></div>`)}</div></section>` : ''}
    <div class="two"><section class="card"><h2>Pick your dates</h2><p class="soft" id="hint" aria-live="polite"></p><div class="cal" id="cal"></div><div class="key"><span><i style="background:var(--nonbg)"></i>Non-prime</span><span><i style="background:var(--primebg)"></i>Prime</span><span>Gray dates aren't open for booking</span></div></section>
      <section class="card" id="side"></section></div>
    ${m ? html`<section class="card"><h2>Your reservations</h2><ul class="list">${m.reservations.length ? m.reservations.map(r => html`<li><span><b>${r.conf_no}</b>, site ${r.site}<br>${day(r.arrive)} to ${day(r.depart)}<br><span class="small soft">${r.status}${r.free_prime + r.free_nonprime ? `, ${r.free_prime} prime and ${r.free_nonprime} non-prime nights free` : ''}${r.total - r.paid > 0 ? `, ${usd(r.total - r.paid)} due` : ''}</span></span>${['Pending', 'Confirmed'].includes(r.status) && r.arrive > I.today ? html`<button class="btn" data-cx="${r.id}">Cancel</button>` : ''}</li>`) : html`<li class="soft">None yet.</li>`}</ul></section>
      ${m.rvs.length ? html`<section class="card"><h2>Your stored RV${m.rvs.length > 1 ? 's' : ''}</h2><ul class="list">${m.rvs.map(v => html`<li><span><b>${v.rv}</b><br><span class="soft">${v.location === 'Storage' ? `In storage${v.lot ? ' at ' + v.lot : ''}` : v.location === 'Resort' ? 'At the resort' : v.location}</span></span><span class="small">Registration: ${v.reg_expires ? (v.reg === 'bad' ? 'expired ' : 'good through ') + day(v.reg_expires) : 'not on file, please send us a copy'}<br>Oldest tire: ${v.tire_age == null ? 'not recorded' : v.tire_age + ' years' + (v.tires === 'bad' ? ', due for replacement' : '')}${v.last_moved ? html`<br>Last moved: ${day(v.last_moved)}` : ''}</span></li>`)}</ul></section>` : ''}`
      : html`<section class="card"><h2>Check on a reservation</h2><form class="fs" id="lk"><label>Confirmation number<input name="conf_no" required></label><label>Email used to book<input name="email" type="email" required></label><div style="align-self:end"><button class="btn">Look it up</button></div></form><div id="lr" style="margin-top:12px" aria-live="polite"></div></section>`}</main><dialog></dialog>`);
  cal(); side();
  const on = (s, f) => { const e = $(s); if (e) e.onclick = f; };
  on('#out', async () => { await B.api('/api/signout', {}); load(); }); on('#sin', signin);
  $$('[data-cx]').forEach(b => b.onclick = () => { const r = m.reservations.find(x => x.id === +b.dataset.cx), d = $('dialog');
    put(d, html`<h2>Cancel ${r.conf_no}?</h2><p>The whole stay is cancelled and your free nights go back to your account. Paid amounts are refunded, less a ${usd(I.change_fee)} fee, if arrival is at least ${I.refund_days} days away.</p><div class="err"></div><button class="btn" id="no">Keep it</button> <button class="btn go" id="yes">Cancel reservation</button>`); d.showModal(); on('#no', () => d.close());
    on('#yes', async () => { try { await B.api('/api/cancel', { id: r.id }); d.close(); load(); } catch (e) { put($('.err', d), html`<div class="note bad">${e.message}</div>`); } }); });
  const lk = $('#lk'); if (lk) lk.onsubmit = async e => { e.preventDefault(); try { const r = (await B.api('/api/lookup', Object.fromEntries(new FormData(lk)))).reservation; put($('#lr'), html`<div class="note"><b>${r.conf_no}</b>: ${r.status.toLowerCase()}, site ${r.site}, ${day(r.arrive)} to ${day(r.depart)}, total ${usd(r.total)}.${r.hold_until ? ` Held until ${day(r.hold_until)}, ${r.hold_until.slice(11, 16)}.` : ''}</div>`); } catch (x) { put($('#lr'), html`<div class="note bad">${x.message}</div>`); } };
}
function signin() {
  const d = $('dialog');
  put(d, html`<h2>Shareholder sign-in</h2><form class="fs"><div class="err full"></div><label class="full">Account number<input name="account_no" inputmode="numeric" autocomplete="username" required></label><label class="full">PIN<input name="pin" type="password" inputmode="numeric" autocomplete="current-password" required></label><p class="small soft full" style="margin:0">Call the office if you need a PIN.</p><button type="button" class="btn">Go back</button><button class="btn go">Sign in</button></form>`);
  d.showModal(); $('button[type=button]', d).onclick = () => d.close();
  $('form', d).onsubmit = async e => { e.preventDefault(); try { await B.api('/api/signin', Object.fromEntries(new FormData(e.target))); d.close(); load(); } catch (x) { put($('.err', d), html`<div class="note bad" style="margin:0">${x.message}</div>`); } };
}
const isOpen = n => { const o = I.opens.find(x => x.month === n.slice(0, 7)); return n >= I.today && I.years.includes(+n.slice(0, 4)) && o && o.opens <= I.today; };
function cal() {
  st.month ||= I.today.slice(0, 7); const [y, m] = st.month.split('-').map(Number), last = I.opens[I.opens.length - 1].month;
  put($('#cal'), [0, 1].map(k => { const f = new Date(y, m - 1 + k, 1), n = new Date(f.getFullYear(), f.getMonth() + 1, 0).getDate(), key = iso(f).slice(0, 7); if (key > last) return ''; const o = I.opens.find(x => x.month === key);
    return html`<div><div class="mh">${k === 0 ? html`<button class="btn" data-m="-1" aria-label="Earlier months" ${st.month <= I.today.slice(0, 7) ? raw('disabled') : ''}>◀</button>` : ''}<b>${f.toLocaleDateString('en-US', { month: 'long', year: 'numeric' })}</b>${k === 1 || key === last ? html`<button class="btn" data-m="1" aria-label="Later months" ${key >= last ? raw('disabled') : ''}>▶</button>` : html`<span></span>`}</div>
      ${o && o.opens > I.today ? html`<p class="small soft" style="margin:0 0 6px">Opens ${day(o.opens)}</p>` : ''}<div class="mg">${'SMTWTFS'.split('').map(x => html`<span>${x}</span>`)}${Array.from({ length: f.getDay() }, () => html`<i></i>`)}${Array.from({ length: n }, (_, i) => { const d = iso(new Date(f.getFullYear(), f.getMonth(), i + 1)), v = I.nights[d] || {}, can = st.a && !st.b ? d > I.today : isOpen(d); return html`<button data-d="${d}" ${can ? '' : raw('disabled')} class="${v.cls === 'Prime' ? 'prime' : ''} ${d === st.a || d === st.b ? 'end' : st.a && st.b && d > st.a && d < st.b ? 'mid' : ''}" title="${v.label || ''}" aria-label="${day(d)}, ${v.cls || 'Non-prime'}${v.label ? ', ' + v.label : ''}">${i + 1}</button>`; })}</div></div>`; }));
  $('#hint').textContent = !st.a ? 'Tap the day you arrive.' : !st.b ? `Arriving ${day(st.a)}. Now tap the day you leave.` : `${day(st.a)} to ${day(st.b)}. Tap a new day to start over.`;
  $('#cal').onclick = e => { const mm = e.target.closest('[data-m]'), d = e.target.closest('[data-d]'); if (mm) { const t = new Date(y, m - 1 + +mm.dataset.m, 1); st.month = iso(t).slice(0, 7); return cal(); } if (!d) return; const v = d.dataset.d; if (!st.a || st.b || v <= st.a) { if (!isOpen(v)) return; st.a = v; st.b = ''; st.q = null; } else st.b = v; cal(); side(); if (st.b) look(); };
}
async function look() {
  const my = ++seq, len = st.rv ? (I.member.rvs.find(v => v.id === +st.rv) || {}).length : st.len;
  try { const d = await B.api(`/api/availability?arrive=${st.a}&depart=${st.b}&length=${+len || 0}&free=${I.member && st.free ? 1 : 0}`); if (my !== seq) return; st.q = d.quote; st.sites = d.sites; st.err = ''; } catch (e) { if (my !== seq) return; st.err = e.message; st.q = null; }
  quote();
}
function side() {
  const m = I.member, el = $('#side');
  if (!st.b) return put(el, html`<h2>Your stay</h2><p class="soft">Pick an arrival and a departure date to see open sites and the price.</p><p class="small soft">Check-in is 4 p.m. and check-out is noon. Weekend stays need both Friday and Saturday nights, and some holidays have a longer minimum.</p>`);
  if ($('#bk')) return;
  if (m && m.rvs.length === 1 && !st.rv) st.rv = String(m.rvs[0].id);
  put(el, html`<p style="margin:0 0 12px"><button type="button" class="btn" id="bb">← Back to dates</button></p><h2>Your stay</h2><form id="bk" class="fs">${m && m.balances.some(b => b.shares) ? html`<label class="ck full"><input type="checkbox" name="free" ${st.free ? raw('checked') : ''}> Use my free nights first</label>` : ''}
    ${m && m.rvs.length ? html`<label class="full">Which RV<select name="trailer_id">${m.rvs.map(v => html`<option value="${v.id}" ${String(v.id) === st.rv ? raw('selected') : ''}>${v.rv}</option>`)}<option value="">A different RV</option></select></label><label class="ck full"><input type="checkbox" name="deliver" checked> Tow it from storage and back for me</label>` : ''}
    <label id="ln">RV length in feet<input name="rv_length" inputmode="numeric" value="${st.len}"></label><label>Guests (up to ${I.max_guests})<input name="guests" inputmode="numeric" value="2"></label><label>Pets<input name="pets" inputmode="numeric" value="0"></label><label class="full">Site<select name="site_id"></select></label><div class="full"><button type="button" class="btn" id="mapb">Pick on the resort map</button><div id="mapx" style="--smh:60vh;margin-top:10px" hidden></div></div>
    <div class="full" id="qt" aria-live="polite"></div>${m ? '' : html`<label class="full">Name<input name="name" autocomplete="name"></label><label class="full">Email<input name="email" type="email" autocomplete="email"></label><label class="full">Phone<input name="phone" type="tel" autocomplete="tel"></label>`}
    <label class="full">Anything we should know?<textarea name="notes" rows="2"></textarea></label><div class="hp" aria-hidden="true"><input name="website" tabindex="-1" autocomplete="off"></div>
    <label class="ck full"><input type="checkbox" name="agree"><span>I understand that refunds need ${I.refund_days} days' notice before arrival, and that a ${usd(I.change_fee)} fee applies to cancellations and changes.</span></label><div class="err full"></div><button class="btn go full">Reserve</button><p class="small soft full" id="pn" style="margin:0"></p></form>`);
  $('#bb').onclick = () => { st.a = st.b = ''; st.q = null; cal(); side(); $('#cal').scrollIntoView({ block: 'center' }); };
  let sm = null; const mx = $('#mapx'), can = n => !st.err && st.q && !st.q.stop.length && !st.q.rules.length && st.sites.find(s => s.number === n);
  $('#mapb').onclick = () => { mx.hidden = !mx.hidden; $('#mapb').textContent = mx.hidden ? 'Pick on the resort map' : 'Hide the map'; if (mx.hidden) return;
    sm = SiteMap.mount(mx, { zoom: 3, state: n => { const s = can(n); return s ? { t: `Site ${n}, ${s.max_length}${s.longer_ok ? '+' : ''} ft, open` } : { c: 'taken', off: 1, t: `Site ${n} isn't available for this stay` }; }, pick: (n, off) => { if (off) return; $('#bk').elements.site_id.value = can(n).id; sm.mark(n); note(n); } });
    put(mx.appendChild(document.createElement('p')), html`Sites in color are open and fit your RV. Dark sites aren't available.`).className = 'small soft'; };
  const note = n => { let p = $('#mapn'); if (!p) { p = document.createElement('p'); p.id = 'mapn'; p.setAttribute('role', 'status'); mx.append(p); } p.textContent = `Site ${n} picked`; };
  B.redraw = () => { if (sm) { sm.draw(); const s = st.sites.find(x => String(x.id) === $('#bk').elements.site_id.value); sm.mark(s ? s.number : null); const p = $('#mapn'); if (p && !s) p.remove(); } };
  const f = $('#bk'), e = f.elements, own = () => { $('#ln').hidden = !!(e.trailer_id && e.trailer_id.value); $('#ln').style.display = $('#ln').hidden ? 'none' : ''; if (e.deliver) e.deliver.closest('label').style.display = e.trailer_id.value ? '' : 'none'; }; own();
  f.onchange = x => { if (x.target.name === 'site_id') B.redraw(); if (['free', 'trailer_id', 'rv_length'].includes(x.target.name)) { st.free = e.free ? e.free.checked : false; st.rv = e.trailer_id ? e.trailer_id.value : ''; st.len = e.rv_length.value; own(); look(); } };
  f.onsubmit = async x => {
    x.preventDefault(); const b = $('.btn.go', f); b.disabled = true;
    try { const d = Object.fromEntries(new FormData(f)); Object.assign(d, { arrive: st.a, depart: st.b, site_id: +e.site_id.value || null, free: !!(e.free && e.free.checked), deliver: !!(e.deliver && e.deliver.checked), agree: e.agree.checked, trailer_id: +d.trailer_id || null });
      const r = (await B.api('/api/book', d)).reservation; st = { ...st, a: '', b: '', q: null }; await load(true);
      put($('#side'), html`<h2>${r.status === 'Confirmed' ? "You're booked" : "Your site is on hold"}</h2><p>Confirmation number<br><b style="font-size:26px">${r.conf_no}</b></p><p>${day(r.arrive)} to ${day(r.depart)}</p>${r.status === 'Confirmed' ? html`<p>Your free nights cover the whole stay. There's nothing to pay.</p>` : html`<p>To keep it, pay <b>${usd(r.total)}</b> by ${day(r.hold_until)}, ${r.hold_until.slice(11, 16)}. Call ${I.phone || 'the office'} to pay.</p>`}<p class="small soft">Write this number down.</p><button class="btn" id="bb">← Back to booking</button>`); $('#bb').onclick = () => load(); $('#side').scrollIntoView({ block: 'center' });
    } catch (x) { put($('.err', f), html`<div class="note bad" role="alert" style="margin:0">${x.message}</div>`); } finally { b.disabled = false; }
  };
}
function quote() { const f = $('#bk'); if (!f) return; quoteIn(f); B.redraw(); }
function quoteIn(f) {
  const q = st.q, sel = f.elements.site_id, keep = sel.value, bad = st.err ? [st.err] : q ? [...q.stop, ...q.rules] : [];
  put(sel, bad.length || !st.sites.length ? html`<option value="">${bad.length ? 'Change your dates first' : 'No open sites fit these dates'}</option>` : html`<option value="">Choose from ${st.sites.length} open sites</option>${st.sites.map(s => html`<option value="${s.id}" ${String(s.id) === keep ? raw('selected') : ''}>Site ${s.number}, ${s.max_length}${s.longer_ok ? '+' : ''} ft long${s.rate_add ? `, +${usd(s.rate_add)} a night` : ''}</option>`)}`);
  if (bad.length) return put($('#qt'), html`<div class="note bad" style="margin:0"><ul>${bad.map(r => html`<li>${r}</li>`)}</ul></div>`);
  put($('#qt'), html`<dl>${q.free_prime ? html`<dt>${q.free_prime} prime nights, free</dt><dd>$0.00</dd>` : ''}${q.free_nonprime ? html`<dt>${q.free_nonprime} non-prime nights, free</dt><dd>$0.00</dd>` : ''}${['Prime', 'Non-prime'].map(c => { const p = q.plan.filter(x => x.cls === c && !x.free); return p.length ? html`<dt>${p.length} ${c.toLowerCase()} ${p.length === 1 ? 'night' : 'nights'}</dt><dd>${usd(p.reduce((a, x) => a + x.rate, 0))}</dd>` : ''; })}${q.tax ? html`<dt>Taxes and district fees</dt><dd>${usd(q.tax)}</dd>` : ''}<dt class="tot">Total</dt><dd class="tot">${usd(q.total)}</dd></dl>`);
  $('#pn').textContent = q.total ? `You won't pay on this page. We hold the site for ${I.hold_hours} hours while you call to pay.` : '';
}
async function load(quiet) { try { I = await B.api('/api/info'); if (!quiet) st = { a: '', b: '', len: '', free: true, rv: '', month: '', sites: [], q: null }; page(); } catch (e) { put($('#root'), html`<main class="in"><div class="note bad">${e.message}</div></main>`); } }
B.start = load; document.addEventListener('DOMContentLoaded', () => load());
})();
