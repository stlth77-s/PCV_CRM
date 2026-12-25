/* PCV CRM browser side. Modules add screens with PCV.page(name, fn) from their own ui.js. */
(function () {
'use strict';
const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
const raw = s => ({ __h: String(s) });
const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const part = v => v == null || v === false ? '' : Array.isArray(v) ? v.map(part).join('') : v.__h !== undefined ? v.__h : esc(v);
/* Everything placed in a template is escaped unless it came from another template. */
const html = (s, ...v) => raw(s.reduce((o, x, i) => o + x + (i < v.length ? part(v[i]) : ''), ''));
const put = (el, h) => { el.innerHTML = part(h); return el; };

const P = window.PCV = { $, $$, html, raw, put, pages: {}, acts: {}, extras: {}, me: null };
P.page = (n, f) => P.pages[n] = f;
P.act = (n, f) => P.acts[n] = f;
P.extra = (t, f) => P.extras[t] = f;           // more to show on a record's page

/* ---------- talking to the server ---------- */
P.api = async (url, body, method) => {
  let r;
  try {
    r = await fetch(url, { method: method || (body ? 'POST' : 'GET'), headers: { 'X-Requested-With': 'pcv', ...(body ? { 'Content-Type': 'application/json' } : {}) }, body: body ? JSON.stringify(body) : undefined });
  } catch (e) { throw Object.assign(new Error("Can't reach the CRM server. Check that it's running, then try again."), { data: {} }); }
  const d = await r.json().catch(() => ({ error: 'The server sent something unreadable.' }));
  if (r.status === 401 && P.me && P.me.user) { location.reload(); }
  if (!r.ok) throw Object.assign(new Error(d.error), { data: d, status: r.status });
  return d;
};
P.toast = (m, bad) => { const d = document.createElement('div'); d.textContent = m; if (bad) d.className = 'bad'; $('#toast').append(d); setTimeout(() => d.remove(), bad ? 7000 : 3200); };
const oops = e => { console.error(e); P.toast(e.message, true); };

/* ---------- showing values ---------- */
P.date = (s, long) => { if (!s) return ''; const d = new Date(s.slice(0, 10) + 'T12:00'); return d.toLocaleDateString('en-US', long ? { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' } : { month: 'short', day: 'numeric', year: 'numeric' }); };
P.money = n => n == null ? '' : (n < 0 ? '−$' : '$') + Math.abs(n).toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
P.addDays = (s, n) => { const d = new Date(s + 'T12:00'); d.setDate(d.getDate() + n); return iso(d); };
const iso = P.iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
P.days = (a, b) => Math.round((new Date(b + 'T12:00') - new Date(a + 'T12:00')) / 864e5);
const TONE = { ok: 'Active Confirmed Done Recorded Open Live Good Placed Approved', info: 'Shareholder Storage Resort Scheduled Requested Offered Waiting New', warn: 'Pending|Waiting for owner OK|Waiting for parts|Worn|Soon|Draft|Reserved|Documents in|Out|Offline|Lost certificate|On the road|In the shop|Cracking', bad: 'Do not rent|Unsafe|Unsafe to tow|Closed|Closed for repair|Declined' };
P.pill = (v, tone) => { if (!v) return ''; if (!tone) for (const k in TONE) if (TONE[k].split(TONE[k].includes('|') ? '|' : ' ').includes(v)) tone = k; if (v === 'Checked in') tone = 'info'; return html`<span class="pill ${tone || ''}">${v}</span>`; };
P.show = (f, r, plain) => {
  const v = r[f.name];
  if (v == null || v === '') return '';
  if (f.type === 'ref') return plain ? r[f.name + '__label'] : html`<a href="#/r/${f.ref}/${v}">${r[f.name + '__label'] || '#' + v}</a>`;
  if (f.type === 'date') return P.date(v);
  if (f.type === 'datetime') return P.date(v) + ' ' + v.slice(11, 16);
  if (f.type === 'money') return P.money(v);
  if (f.type === 'bool') return v ? 'Yes' : plain ? 'No' : '';
  if (plain) return String(v);
  if (f.type === 'select') return P.pill(v);
  if (f.type === 'phone') return html`<a href="tel:${v}">${v}</a>`;
  if (f.type === 'email') return html`<a href="mailto:${v}">${v}</a>`;
  if (f.type === 'text' && /^https:\/\//.test(v)) return html`<a href="${v}" target="_blank" rel="noopener noreferrer">Open photo</a>`;
  return String(v);
};
const LOGO = window.PCV_LOGO || '/static/logo.svg';
const T = P.T = n => P.me.tables[n];
P.go = h => { location.hash = '#/' + h; };

/* ---------- dialogs ---------- */
const dlg = $('#dlg');
P.dialog = h => { put(dlg, h); if (!dlg.open) dlg.showModal(); dlg.scrollTop = 0; return dlg; };
P.close = () => dlg.close();
P.confirm = (msg, yes = 'Yes', danger) => new Promise(res => {
  P.dialog(html`<div class="in"><h2>${msg}</h2><div class="acts"><button class="btn" value="0">Go back</button><button class="btn ${danger ? 'danger' : 'go'}" value="1">${yes}</button></div></div>`);
  let r = false; $$('button', dlg).forEach(b => b.onclick = () => { r = b.value === '1'; P.close(); });
  dlg.addEventListener('close', () => res(r), { once: true });
});
/* Small one-off forms: fields use the same shapes as table fields. */
P.ask = (title, fields, row, onSave, opt = {}) => {
  P.dialog(html`<form novalidate><h2>${title}</h2><div class="err"></div>${opt.intro || ''}<div class="fields">${fields.map(f => input(f, row))}</div>${opt.after || ''}
    <div class="acts"><button type="button" class="btn" data-do="close">Cancel</button><button class="btn go">${opt.save || 'Save'}</button></div></form>`);
  const form = $('form', dlg);
  wire(form); if (opt.wire) opt.wire(form);
  form.onsubmit = async e => {
    e.preventDefault(); const b = $('.btn.go', form); b.disabled = true;
    try { await onSave(collect(form, fields)); if (dlg.contains(form)) P.close(); } catch (x) { put($('.err', form), P.problem(x)); dlg.scrollTop = 0; } finally { b.disabled = false; }
  };
  const first = $('input:not([type=hidden]),select,textarea', form); if (first && innerWidth > 860) first.focus();
  return form;
};
P.problem = x => html`<div class="note bad" role="alert">${x.message}${x.data && (x.data.errors || (x.data.rules && x.data.rules.length > 1 && x.data.rules)) ? html`<ul>${(x.data.errors || x.data.rules).map(r => html`<li>${r}</li>`)}</ul>` : ''}</div>`;

/* ---------- form inputs ---------- */
function input(f, r = {}) {
  const v = r[f.name] ?? (r.id ? null : f.default) ?? '', n = f.name, req = f.required ? raw('required') : '', help = f.help ? html`<span class="small">${f.help}</span>` : '';
  const head = f.section ? html`<h3>${f.section}</h3>` : '', lab = html`<span>${f.label}${f.required ? ' *' : ''}</span>`;
  if (f.type === 'bool') return html`${head}<label class="check"><input type="checkbox" name="${n}" ${v && v !== '0' ? raw('checked') : ''}> ${f.label}</label>`;
  if (f.type === 'multi') { const on = String(v).split(', '); return html`${head}<div class="f full"><span>${f.label}</span><div class="multi" data-multi="${n}">${f.options.map(o => html`<label><input type="checkbox" value="${o}" ${on.includes(o) ? raw('checked') : ''}>${o}</label>`)}</div></div>`; }
  if (f.type === 'select') return html`${head}<label>${lab}<select name="${n}" ${req}>${v && f.options.includes(v) || f.default ? '' : html`<option value=""></option>`}${f.options.map(o => html`<option ${o === v ? raw('selected') : ''}>${o}</option>`)}</select>${help}</label>`;
  if (f.type === 'long') return html`${head}<label class="full">${lab}<textarea name="${n}">${v}</textarea>${help}</label>`;
  if (f.type === 'ref') return html`${head}<label class="combo">${lab}<input type="search" autocomplete="off" role="combobox" aria-expanded="false" data-ref="${f.ref}" data-for="${n}" placeholder="Type to find" value="${v ? r[n + '__label'] || '' : ''}"><input type="hidden" name="${n}" value="${v}">${help}</label>`;
  const ty = { date: 'date', phone: 'tel', email: 'email', password: 'password' }[f.type] || 'text';
  return html`${head}<label>${lab}<input name="${n}" type="${ty}" ${['int', 'num', 'money'].includes(f.type) ? raw('inputmode="decimal"') : ''} value="${v}" ${req}>${help}</label>`;
}
P.input = input;
function collect(form, fields) {
  const o = {};
  for (const f of fields) {
    if (f.type === 'multi') o[f.name] = $$(`[data-multi="${f.name}"] input:checked`, form).map(i => i.value);
    else { const el = form.elements[f.name]; if (el) o[f.name] = f.type === 'bool' ? el.checked : el.value; }
  }
  return o;
}
function wire(root) {
  $$('input[data-ref]', root).forEach(i => {
    const hid = i.nextElementSibling; let t, seq = 0, picked = i.value;
    const shut = () => { const p = $('.pop', i.parentNode); if (p) p.remove(); i.setAttribute('aria-expanded', 'false'); };
    const open = async () => {
      const my = ++seq; let rs = [];
      try { rs = (await P.api(`/api/lookup/${i.dataset.ref}?q=${encodeURIComponent(i.value === picked ? '' : i.value)}`)).rows; } catch (e) { return oops(e); }
      if (my !== seq || document.activeElement !== i) return;
      shut(); const p = document.createElement('div'); p.className = 'pop'; i.setAttribute('aria-expanded', 'true');
      put(p, rs.length ? rs.map(r => html`<button type="button" tabindex="-1" data-id="${r.id}">${r.label}</button>`) : html`<div class="empty small">Nothing matches</div>`);
      p.onmousedown = e => { e.preventDefault(); const b = e.target.closest('button'); if (b) pick(b); };
      i.parentNode.append(p);
    };
    const pick = b => { seq++; hid.value = b.dataset.id; i.value = picked = b.textContent; shut(); hid.dispatchEvent(new Event('change', { bubbles: true })); };
    i.onfocus = () => { i.select(); open(); };
    i.oninput = e => { e.stopPropagation(); hid.value = ''; if (!i.value) { picked = ''; hid.dispatchEvent(new Event('change', { bubbles: true })); } clearTimeout(t); t = setTimeout(open, 160); };
    i.onkeydown = e => {
      const bs = $$('.pop button', i.parentNode); let k = bs.findIndex(b => b.classList.contains('on'));
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (!bs.length) return open(); bs[k] && bs[k].classList.remove('on'); k = (k + (e.key === 'ArrowDown' ? 1 : bs.length - 1) + (k < 0 && e.key === 'ArrowUp' ? 1 : 0)) % bs.length; bs[k].classList.add('on'); bs[k].scrollIntoView({ block: 'nearest' }); }
      else if (e.key === 'Enter' && bs.length) { e.preventDefault(); pick(bs[Math.max(k, 0)]); }
      else if (e.key === 'Escape' && bs.length) { e.preventDefault(); e.stopPropagation(); shut(); }
    };
    i.onblur = () => { seq++; setTimeout(shut, 120); if (!hid.value) i.value = picked = ''; };
  });
}
P.wire = wire;

P.edit = async (tn, id, preset, done) => {
  const t = T(tn), fs = t.fields.filter(f => !f.readonly);
  const row = id ? (await P.api(`/api/t/${tn}/${id}`)).row : { ...preset };
  if (!id && preset) for (const f of fs) if (f.type === 'ref' && row[f.name] && !row[f.name + '__label']) row[f.name + '__label'] = (await P.api(`/api/t/${f.ref}/${row[f.name]}`)).row._title;
  P.ask(id ? `Edit ${t.label.toLowerCase()}` : `New ${t.label.toLowerCase()}`, fs, row, async d => {
    if (id) for (const f of fs) if (String(d[f.name] ?? '') === String(f.type === 'bool' ? !!row[f.name] : row[f.name] ?? '')) delete d[f.name];
    const r = await P.api(`/api/t/${tn}${id ? '/' + id : ''}`, d, id ? 'PUT' : 'POST');
    P.toast('Saved'); P.close(); done ? done(r.id) : render();
  });
};
P.act('close', () => P.close());
P.act('new', el => { if (el.dataset.t === 'reservations') return P.acts.newres(el); P.edit(el.dataset.t, null, el.dataset.p ? JSON.parse(el.dataset.p) : null); });
P.act('edit', el => el.dataset.t === 'reservations' ? P.acts.changeres(el) : P.edit(el.dataset.t, +el.dataset.id));
P.act('open', el => P.go(`r/${el.dataset.t}/${el.dataset.id}`));
P.act('print', () => print());
P.act('delete', async el => {
  const t = T(el.dataset.t);
  if (!await P.confirm(`Delete this ${t.label.toLowerCase()}? This can't be undone.`, 'Delete', true)) return;
  await P.api(`/api/t/${el.dataset.t}/${el.dataset.id}`, null, 'DELETE'); P.toast('Deleted'); history.back();
});

/* ---------- lists ---------- */
P.csv = (name, cols, rows) => {
  // A leading = + - @ would run as a formula in Excel
  const q = v => { v = v == null ? '' : String(v); if (/^[=+@\t]|^-(?![\d.])/.test(v)) v = "'" + v; return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; };
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['\ufeff' + [cols.map(c => q(c.label)).join(','), ...rows.map(r => cols.map(c => q(c.csv ? c.csv(r) : c.get(r))).join(','))].join('\r\n')], { type: 'text/csv' }));
  a.download = name.replace(/[^\w -]/g, '') + '.csv'; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
};
/* A sortable, searchable table. cols: {label, get(row) for sorting, view(row) for display, num} */
P.grid = (box, cols, rows, o = {}) => {
  const st = { sort: null, dir: 1, q: '', max: 100, cards: false, ...o.state };
  const view = c => r => c.view ? c.view(r) : c.get(r);
  const draw = () => {
    let rs = rows;
    if (st.q) { const w = st.q.toLowerCase().split(/\s+/); rs = rs.filter(r => { const s = (r.__s ||= cols.map(c => part(c.get(r))).join(' ').toLowerCase()); return w.every(x => s.includes(x)); }); }
    if (st.sort != null) { const g = cols[st.sort].get, E = v => v == null || v === ''; rs = [...rs].sort((a, b) => { a = g(a); b = g(b); return E(a) ? (E(b) ? 0 : 1) : E(b) ? -1 : (typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'en', { numeric: true })) * st.dir; }); }
    st.shown = rs;
    const open = r => o.table ? html`data-do="open" data-t="${o.table}" data-id="${o.id ? o.id(r) : r.id}" tabindex="0"` : '';
    put(box, !rs.length ? html`<div class="card empty">${st.q ? 'Nothing matches that search.' : o.empty || 'Nothing here yet.'}</div>` : html`${st.cards
      ? html`<div class="cards">${rs.slice(0, st.max).map(r => html`<div class="card" ${open(r)}><b>${view(cols[0])(r)}</b>${cols.slice(1, 7).map(c => { const v = part(view(c)(r)); return v ? html`<div class="small"><span class="soft">${c.label}</span> ${raw(v)}</div>` : ''; })}</div>`)}</div>`
      : html`<div class="scroll"><table class="rows"><thead><tr>${cols.map((c, i) => html`<th class="${c.num ? 'num' : ''}" aria-sort="${st.sort === i ? (st.dir > 0 ? 'ascending' : 'descending') : 'none'}"><button data-s="${i}">${c.label}${st.sort === i ? (st.dir > 0 ? ' ▲' : ' ▼') : ''}</button></th>`)}</tr></thead>
        <tbody>${rs.slice(0, st.max).map(r => html`<tr ${open(r)}>${cols.map(c => html`<td class="${c.num ? 'num' : ''}" data-l="${c.label}">${view(c)(r)}</td>`)}</tr>`)}</tbody></table></div>`}
      <p class="soft small">${rs.length > st.max ? html`Showing ${st.max} of ${rs.length.toLocaleString()}. <button class="link" data-more>Show more</button>` : html`${rs.length.toLocaleString()} ${rs.length === 1 ? 'row' : 'rows'}`}</p>`);
    $$('[data-s]', box).forEach(b => b.onclick = () => { const i = +b.dataset.s; st.dir = st.sort === i ? -st.dir : 1; st.sort = i; draw(); });
    const m = $('[data-more]', box); if (m) m.onclick = () => { st.max += 400; draw(); };
  };
  draw();
  return { st, draw, set: r => { rows = r; draw(); } };
};
P.cols = (tn, all) => T(tn).fields.filter(f => all || f.list).map(f => ({ label: f.label, num: ['money', 'num', 'int'].includes(f.type), get: r => f.type === 'ref' ? r[f.name + '__label'] : f.type === 'bool' ? (r[f.name] ? 'Yes' : '') : r[f.name], view: r => P.show(f, r), csv: r => f.type === 'ref' ? r[f.name + '__label'] : f.type === 'bool' ? (r[f.name] ? 'Yes' : 'No') : r[f.name], f }));

async function listPage(box, tn, params) {
  const t = T(tn); if (!t) return put(box, html`<div class="card empty">That list isn't available.</div>`);
  const all = (await P.api('/api/t/' + tn)).rows, role = params.get('roles');
  const sel = t.fields.filter(f => ['select', 'multi'].includes(f.type) && f.list);
  const title = role ? role + 's' : t.plural, cols = P.cols(tn);
  if (tn === 'reservations') cols.push({ label: 'Balance', num: true, get: r => r.balance, view: r => r.balance ? html`<b>${P.money(r.balance)}</b>` : P.money(r.balance) });
  put(box, html`<div class="head"><h1>${title}</h1>
      ${t.can_write && (!t.no_create || tn === 'reservations') ? html`<button class="btn go" data-do="new" data-t="${tn}" data-p="${role ? JSON.stringify({ roles: role }) : ''}">New ${role ? role.toLowerCase() : t.label.toLowerCase()}</button>` : ''}</div>
    <div class="bar"><input type="search" id="q" placeholder="Filter this list" aria-label="Filter this list">
      ${sel.filter(f => !(role && f.name === 'roles')).map(f => html`<select data-f="${f.name}" aria-label="${f.label}"><option value="">${f.label}: all</option>${f.options.map(o => html`<option ${params.get(f.name) === o ? raw('selected') : ''}>${o}</option>`)}</select>`)}
      <button class="btn" id="cards" aria-pressed="false">Card view</button><button class="btn" id="csv">Export</button><button class="btn" data-do="print">Print</button>
      ${t.board ? html`<a class="btn" href="#/b/${tn}">Board</a>` : ''}${t.can_write && !t.no_create ? html`<a class="btn hide-s" href="#/p/import?t=${tn}">Import</a>` : ''}</div><div id="g"></div>`);
  const pick = () => all.filter(r => (!role || String(r.roles || '').split(', ').includes(role)) && $$('[data-f]', box).every(s => !s.value || String(r[s.dataset.f] || '').split(', ').includes(s.value)));
  const g = P.grid($('#g', box), cols, pick(), { table: tn });
  $('#q', box).oninput = e => { g.st.q = e.target.value.trim(); g.st.max = 100; g.draw(); };
  $$('[data-f]', box).forEach(s => s.onchange = () => g.set(pick()));
  $('#cards', box).onclick = e => { g.st.cards = !g.st.cards; e.target.setAttribute('aria-pressed', g.st.cards); g.draw(); };
  $('#csv', box).onclick = () => P.csv(title, P.cols(tn, true), g.st.shown);
}

/* ---------- one record ---------- */
async function recordPage(box, tn, id) {
  const t = T(tn); if (!t) return put(box, html`<div class="card empty">That record isn't available.</div>`);
  const { row: r, related, history } = await P.api(`/api/t/${tn}/${id}`);
  const secs = [[t.label, []]];
  for (const f of t.fields) { if (f.section) secs.push([f.section, []]); if (f.name !== 'spec') secs[secs.length - 1][1].push(f); }
  const rel = related.filter(x => T(x.table) && (x.rows.length || (T(x.table).can_write && !T(x.table).no_create)) && !(x.table === 'payments' && x.field === 'account_id' && !x.rows.length));
  put(box, html`<div class="head"><h1>${r._title}</h1>
      ${t.can_write ? html`<button class="btn" data-do="edit" data-t="${tn}" data-id="${id}">${tn === 'reservations' ? 'Change stay' : 'Edit'}</button>` : ''}
      ${t.can_write && !t.no_delete ? html`<button class="btn danger" data-do="delete" data-t="${tn}" data-id="${id}">Delete</button>` : ''}</div>
    <div id="extra"></div>
    <div class="grid">${secs.map(([n, fs]) => { const has = fs.filter(f => r[f.name] != null && r[f.name] !== ''); return has.length ? html`<section class="card"><h2>${n}</h2><dl>${has.map(f => html`<dt>${f.label}</dt><dd>${P.show(f, r)}</dd>`)}</dl></section>` : ''; })}</div>
    <div class="tabs" role="tablist">${rel.map((x, i) => html`<button class="btn" role="tab" data-tab="${i}" aria-pressed="false">${T(x.table).plural}${x.field === 'from_id' ? ' out' : x.field === 'to_id' ? ' in' : ''} ${x.rows.length || ''}</button>`)}<button class="btn" role="tab" data-tab="h" aria-pressed="false">History</button></div><div id="rel"></div>`);
  const tab = k => {
    $$('[data-tab]', box).forEach(b => b.setAttribute('aria-pressed', b.dataset.tab === String(k)));
    const el = $('#rel', box);
    if (k === 'h') return put(el, html`<div class="card"><ul class="list">${history.length ? history.map(h => html`<li><span>${h.user} ${h.action} ${h.action === 'changed' && h.detail ? changes(t, h.detail) : 'this'}</span><span class="soft small">${P.date(h.at)} ${h.at.slice(11, 16)}</span></li>`) : html`<li class="soft">No changes recorded.</li>`}</ul></div>`);
    const x = rel[k], ot = T(x.table); if (!x) return;
    put(el, html`${ot.can_write && !ot.no_create ? html`<div class="bar"><button class="btn" data-do="new" data-t="${x.table}" data-p="${JSON.stringify({ [x.field]: id })}">Add ${ot.label.toLowerCase()}</button></div>` : ''}<div></div>`);
    P.grid(el.lastElementChild, P.cols(x.table).filter(c => c.f.name !== x.field), x.rows, { table: x.table });
  };
  $$('[data-tab]', box).forEach(b => b.onclick = () => tab(b.dataset.tab === 'h' ? 'h' : +b.dataset.tab));
  const first = rel.findIndex(x => x.rows.length); tab(first < 0 ? 'h' : first);
  if (P.extras[tn]) await P.extras[tn]($('#extra', box), r);
}
const changes = (t, d) => { try { d = JSON.parse(d); } catch (e) { return ''; } return Object.keys(d).map(k => (t.fields.find(f => f.name === k) || { label: k }).label.toLowerCase()).join(', '); };

/* ---------- boards ---------- */
async function boardPage(box, tn) {
  const t = T(tn); if (!t || !t.board) return put(box, html`<div class="card empty">That board isn't available.</div>`);
  const b = t.board, sf = t.fields.find(f => f.name === b.field), rows = (await P.api('/api/t/' + tn)).rows, F = n => t.fields.find(f => f.name === n);
  const cut = P.addDays(P.me.today, -14), last = sf.options.filter(o => ['Done', 'Cancelled', 'Declined', 'Recorded'].includes(o));
  const live = b.hide_old ? rows.filter(r => !last.includes(r[b.field]) || (r[b.hide_old] || '') >= cut) : rows;
  put(box, html`<div class="head"><h1>${t.plural}</h1>${t.can_write ? html`<button class="btn go" data-do="new" data-t="${tn}">New ${t.label.toLowerCase()}</button>` : ''}<a class="btn" href="#/t/${tn}">List</a></div>
    <div class="bar"><input type="search" id="q" placeholder="Filter cards" aria-label="Filter cards"></div><div class="board"></div>`);
  const draw = () => {
    const q = $('#q', box).value.toLowerCase();
    put($('.board', box), sf.options.filter(o => o !== 'Cancelled').map(o => {
      const rs = live.filter(r => r[b.field] === o && (!q || JSON.stringify(r).toLowerCase().includes(q)));
      return html`<section class="col" data-col="${o}"><h2>${o}<span class="soft">${rs.length}</span></h2>${rs.slice(0, 60).map(r => { const lead = r.title || r.subject || r.name || r[b.cards[0] + '__label'];
        return html`<div class="tk" draggable="${t.can_write}" data-id="${r.id}" data-do="open" data-t="${tn}" tabindex="0"><b>${lead}</b>${b.cards.map(n => F(n)).filter(f => f && P.show(f, r, true) !== lead).map(f => { const v = P.show(f, r, true); if (!v) return ''; const late = f.name === 'due' && r.due < P.me.today && !last.includes(o); return html`<div class="small ${late ? '' : 'soft'}">${late ? P.pill('Due ' + v, 'bad') : f.type === 'select' && f.name === 'priority' ? (v === 'Normal' ? '' : P.pill(v)) : v}</div>`; })}
          ${t.can_write ? html`<button class="more" aria-label="Move or edit" data-menu="${r.id}">⋯</button>` : ''}</div>`; })}${rs.length > 60 ? html`<p class="soft small">${rs.length - 60} more in the list</p>` : ''}</section>`;
    }));
  };
  const move = async (id, to) => {
    const r = live.find(x => x.id === id); if (!r || r[b.field] === to) return;
    if (to === 'Recorded' && !await P.confirm("Record this transfer? The share moves to the new owner and this can't be undone.", 'Record transfer')) return;
    try { await P.api(`/api/t/${tn}/${id}`, { [b.field]: to }, 'PUT'); P.toast('Moved to ' + to); render(); } catch (e) { oops(e); }
  };
  const menu = (id, x, y) => {
    $$('.ctx').forEach(m => m.remove());
    const m = document.createElement('div'); m.className = 'ctx';
    put(m, html`<button data-k="open">Open</button><button data-k="edit">Edit</button><p>Move to</p>${sf.options.map(o => html`<button data-to="${o}">${o}</button>`)}`);
    document.body.append(m); m.style.left = Math.max(6, Math.min(x, innerWidth - m.offsetWidth - 8)) + 'px'; m.style.top = Math.max(6, Math.min(y, innerHeight - m.offsetHeight - 8)) + 'px';
    m.onclick = e => { const k = e.target.dataset; m.remove(); if (k.k === 'open') P.go(`r/${tn}/${id}`); if (k.k === 'edit') P.edit(tn, id).catch(oops); if (k.to) move(id, k.to); };
    setTimeout(() => addEventListener('click', () => m.remove(), { once: true }));
    $('button', m).focus();
  };
  const bd = $('.board', box); $('#q', box).oninput = draw; draw();
  bd.addEventListener('click', e => { const m = e.target.closest('[data-menu]'); if (m) { e.stopPropagation(); menu(+m.dataset.menu, e.clientX, e.clientY); } });
  if (t.can_write) {
    bd.oncontextmenu = e => { const c = e.target.closest('.tk'); if (c) { e.preventDefault(); menu(+c.dataset.id, e.clientX, e.clientY); } };
    let drag; bd.ondragstart = e => { drag = +e.target.dataset.id; e.dataTransfer.effectAllowed = 'move'; };
    bd.ondragover = e => { const c = e.target.closest('.col'); if (c && drag) { e.preventDefault(); $$('.col', bd).forEach(x => x.classList.toggle('over', x === c)); } };
    bd.ondragend = () => { drag = 0; $$('.col', bd).forEach(x => x.classList.remove('over')); };
    bd.ondrop = e => { const c = e.target.closest('.col'); if (c && drag) { e.preventDefault(); move(drag, c.dataset.col); } };
  }
}

/* ---------- settings, people, import, history ---------- */
P.page('settings', async box => {
  const d = await P.api('/api/settings'), admin = P.me.user.role === 'Admin', groups = [...new Set(d.settings.map(s => s.group))];
  put(box, html`<div class="head"><h1>Settings and rules</h1>${admin ? html`<a class="btn" href="/api/backup" download>Download a backup</a>` : ''}</div>
    ${admin ? html`<section class="card" style="margin-bottom:14px"><h2>Modules</h2><p class="soft">Turn off what isn't needed. The data stays, and anything that depends on a module goes off with it.</p>
      <div class="multi" id="mods">${d.modules.map(m => html`<label title="${m.requires.length ? 'Needs ' + m.requires.join(', ') : ''}"><input type="checkbox" value="${m.key}" ${m.on ? raw('checked') : ''} ${m.key === 'contacts' ? raw('disabled') : ''}>${m.label}${m.on && !m.live ? ' (waiting on another module)' : ''}</label>`)}</div>
      <p><button class="btn" id="savemods">Save modules</button></p></section>` : ''}
    <form id="sf"><div class="grid">${groups.map(g => html`<section class="card"><h2>${g}</h2><div class="fields" style="grid-template-columns:1fr">${d.settings.filter(s => s.group === g).map(s => input({ ...s, name: s.key, default: null }, { id: 1, [s.key]: s.type === 'bool' ? (s.value ? 1 : 0) : s.value }))}</div></section>`)}</div>
    <p><button class="btn go">Save settings</button></p></form>`);
  $('#sf', box).onsubmit = async e => { e.preventDefault(); const v = collect(e.target, d.settings.map(s => ({ name: s.key, type: s.type }))), ch = {}; for (const s of d.settings) if (String(v[s.key]) !== String(s.value)) ch[s.key] = v[s.key]; try { await P.api('/api/settings', { settings: ch }); P.toast('Settings saved'); render(); } catch (x) { oops(x); } };
  if (admin) $('#savemods', box).onclick = async () => { try { await P.api('/api/settings', { modules_off: $$('#mods input:not(:checked)', box).map(i => i.value) }); location.reload(); } catch (x) { oops(x); } };
});
P.page('users', async box => {
  const d = await P.api('/api/users');
  put(box, html`<div class="head"><h1>Staff logins</h1><button class="btn go" id="add">New login</button></div><div id="g"></div>
    <section class="card" style="margin-top:14px"><h2>What each role can do</h2><dl><dt>Admin</dt><dd>Everything, including logins, modules and backups</dd><dt>Manager</dt><dd>All records and rules, publish calendars, override a booking rule</dd><dt>Front desk</dt><dd>People, shares, reservations, payments, storage and trailer care</dd><dt>Storage yard</dt><dd>Storage, tows, trailer care and contacts</dd><dt>Read only</dt><dd>Look, but change nothing</dd></dl></section>`);
  const ed = u => P.ask(u ? 'Edit login' : 'New login', [{ name: 'username', label: 'User name', type: 'text', required: 1 }, { name: 'name', label: 'Full name', type: 'text' }, { name: 'role', label: 'Role', type: 'select', options: d.roles, default: 'Front desk' }, { name: 'password', label: u ? 'New password' : 'Password', type: 'password', help: u ? 'Leave blank to keep the current one' : 'At least 10 characters' }, { name: 'active', label: 'Can sign in', type: 'bool', default: 1 }], u || {}, async v => { await P.api('/api/users', { ...v, id: u && u.id }); P.toast('Saved'); P.close(); render(); });
  $('#add', box).onclick = () => ed();
  P.grid($('#g', box), [{ label: 'User name', get: r => r.username, view: r => html`<button class="link" data-u="${r.id}">${r.username}</button>` }, { label: 'Name', get: r => r.name }, { label: 'Role', get: r => r.role }, { label: 'Can sign in', get: r => r.active ? 'Yes' : 'No' }], d.rows);
  $('#g', box).onclick = e => { const b = e.target.closest('[data-u]'); if (b) ed(d.rows.find(r => r.id === +b.dataset.u)); };
});
P.page('audit', async box => {
  const d = await P.api('/api/audit');
  put(box, html`<div class="head"><h1>Change history</h1></div><div id="g"></div>`);
  P.grid($('#g', box), [{ label: 'When', get: r => r.at }, { label: 'Who', get: r => r.user }, { label: 'What', get: r => r.action }, { label: 'Where', get: r => (T(r.tname) || { label: r.tname }).label, view: r => T(r.tname) && r.rid ? html`<a href="#/r/${r.tname}/${r.rid}">${T(r.tname).label}</a>` : r.tname }, { label: 'Detail', get: r => r.detail }], d.rows);
});
P.parseCsv = s => { const out = []; let r = [], c = '', q = false; s = s.replace(/^\ufeff/, ''); for (let i = 0; i < s.length; i++) { const ch = s[i]; if (q) { if (ch === '"') { if (s[i + 1] === '"') { c += '"'; i++; } else q = false; } else c += ch; } else if (ch === '"') q = true; else if (ch === ',') { r.push(c); c = ''; } else if (ch === '\n' || ch === '\r') { if (ch === '\r' && s[i + 1] === '\n') i++; r.push(c); c = ''; if (r.some(x => x.trim())) out.push(r); r = []; } else c += ch; } r.push(c); if (r.some(x => x.trim())) out.push(r); return out; };
P.page('import', async (box, params) => {
  const can = Object.values(P.me.tables).filter(t => t.can_write && !t.no_create && t.name !== 'saved_reports'), tn = params.get('t') || 'accounts', t = T(tn), fs = t.fields.filter(f => !f.readonly);
  put(box, html`<div class="head"><h1>Import from a spreadsheet</h1></div><section class="card"><p>Save the sheet as CSV first, with column names in the first row. Either every row goes in or none do.</p>
    <div class="fields"><label>Import into<select id="t">${can.map(x => html`<option value="${x.name}" ${x.name === tn ? raw('selected') : ''}>${x.plural}</option>`)}</select></label><label>CSV file<input type="file" id="file" accept=".csv,text/csv"></label></div>
    <p class="soft small">Bring in accounts first, then lots and spaces, then RVs. Linked columns such as Owner match on the account number or the exact name.</p><p><button class="btn" id="tpl">Download a blank sheet</button></p></section><div id="map" style="margin-top:14px"></div>`);
  $('#t', box).onchange = e => P.go('p/import?t=' + e.target.value);
  $('#tpl', box).onclick = () => P.csv(t.plural, fs.map(f => ({ label: f.label, get: () => '' })), []);
  $('#file', box).onchange = async e => {
    if (!e.target.files[0]) return; const g = P.parseCsv(await e.target.files[0].text()), hd = g.shift() || [], N = s => s.toLowerCase().replace(/[^a-z0-9]/g, '');
    if (!g.length) return P.toast('That file has no rows under the column names.', true);
    put($('#map', box), html`<section class="card"><h2>Match the columns</h2><div class="err"></div><div class="fields">${fs.map(f => html`<label>${f.label}${f.required ? ' *' : ''}<select data-m="${f.name}"><option value="">Leave out</option>${hd.map((h, i) => html`<option value="${i}" ${N(h) === N(f.label) || N(h) === N(f.name) ? raw('selected') : ''}>${h} (${(g[0][i] || '').slice(0, 20)})</option>`)}</select></label>`)}</div><p><button class="btn go">Import ${g.length} rows</button></p></section>`);
    const b = $('#map .btn.go', box); b.onclick = async () => {
      const m = $$('[data-m]', box).filter(s => s.value !== ''); b.disabled = true;
      try { const r = await P.api('/api/import/' + tn, { rows: g.map(x => Object.fromEntries(m.map(s => [s.dataset.m, x[+s.value] ?? '']))) }); P.toast(r.count + ' rows imported'); P.go('t/' + tn); } catch (x) { put($('#map .err', box), P.problem(x)); } finally { b.disabled = false; }
    };
  };
});

const dot = l => { P.newer = l && l.newer ? l.version : null; const g = $('#gear'); if (g) { g.classList.toggle('dot', !!P.newer); g.setAttribute('aria-label', P.newer ? 'Settings, an update is ready' : 'Settings'); } };
P.page('updates', async (box, params) => {
  const d = await P.api('/api/updates' + (params.get('fresh') ? '?fresh=1' : '')), l = d.latest; dot(l);
  put(box, html`<div class="head"><h1>Updates</h1><button class="btn" id="chk">Check now</button></div>
    ${d.last && !d.last.ok ? html`<div class="note bad">Version ${d.last.version} wouldn't start on ${d.last.at}, so the CRM went back to ${d.last.was}. No records were lost.</div>` : ''}${d.error ? html`<div class="note bad">${d.error}</div>` : ''}
    <section class="card"><h2>${!l ? `You have version ${d.version}` : l.newer ? `Version ${l.version} is ready` : `Version ${d.version} is the newest`}</h2>
      ${l && l.newer ? html`<p class="soft">You have ${d.version}. This one was posted ${P.date(l.date)}.</p>${l.notes.map(n => html`<p style="margin-bottom:4px"><b>What's new in ${n.version}</b></p><ul style="margin-top:0">${n.items.map(x => html`<li>${x}</li>`)}</ul>`)}<div class="err"></div><p><button class="btn go" id="up">Update to ${l.version}</button></p>
      <p class="soft small">The CRM backs up your records and tries the new version on a copy first. Everyone, and the online booking page, is offline for a few seconds while it restarts. Any program files you changed yourself are replaced.</p>` : l ? html`<p class="soft">Posted ${P.date(l.date)}.</p>` : ''}</section>
    <section class="card" style="margin-top:14px"><h2>Where updates come from</h2><p><a href="https://github.com/${d.repo}" target="_blank" rel="noopener">github.com/${d.repo}</a></p><p class="soft">${d.token ? 'A GitHub access token is saved on the server.' : 'The repository is public, so no token is needed. If you make it private, add a token that can read it.'}</p><div class="bar"><button class="btn" id="tok">${d.token ? 'Replace token' : 'Add a token'}</button>${d.token ? html`<button class="btn danger" id="rmt">Remove token</button>` : ''}</div></section>`);
  $('#chk', box).onclick = async e => { e.target.disabled = true; e.target.textContent = 'Checking…'; if (params.get('fresh')) return render(); P.go('p/updates?fresh=1'); };
  $('#tok', box).onclick = () => P.ask('GitHub access token', [{ name: 'token', label: 'Token', type: 'password', help: 'Use a fine-grained token with read-only access to Contents, for this repository only. It stays on the server and is never shown again.' }], {}, async v => { await P.api('/api/updates/token', v); P.toast('Saved'); P.close(); P.go('p/updates?fresh=1'); render(); });
  const rm = $('#rmt', box); if (rm) rm.onclick = async () => { await P.api('/api/updates/token', { token: '' }); render(); };
  const up = $('#up', box); if (up) up.onclick = async () => {
    if (!await P.confirm(`Update to version ${l.version}? Anyone using the CRM is interrupted for a few seconds.`, 'Update')) return;
    up.disabled = true; up.textContent = 'Downloading and testing…';
    try { await P.api('/api/updates/install', { sha: l.sha, version: l.version }); } catch (x) { put($('.err', box), P.problem(x)); up.disabled = false; up.textContent = 'Update to ' + l.version; return; }
    up.textContent = 'Restarting…';
    for (let i = 0; i < 60; i++) { await new Promise(r => setTimeout(r, 2000)); try { const m = await (await fetch('/api/me', { cache: 'no-store' })).json(); if (i > 0) { try { sessionStorage.pcvUpdated = m.version === l.version ? l.version : ''; } catch (e) {} return location.reload(); } } catch (e) {} }
    put($('.err', box), html`<div class="note bad">The CRM hasn't come back after two minutes. Check the window or app log where it runs.</div>`);
  };
});

/* ---------- frame ---------- */
function frame() {
  const m = P.me, order = ['Desk', 'Reservations', 'People', 'Shareholders', 'RV storage', 'Trailer care', 'Setup'], gs = {};
  for (const x of m.modules) for (const n of x.nav) (gs[n.group] ||= []).push(n);
  if (gs.Desk) gs.Desk.sort((a, b) => (b.page === 'p/today') - (a.page === 'p/today'));
  const names = [...order.filter(g => gs[g]), ...Object.keys(gs).filter(g => !order.includes(g))];
  put($('#root'), html`<div id="app"><nav id="side" aria-label="Main"><a class="brand" href="#/p/today"><img src="${LOGO}" alt="${m.resort}"></a>${names.map(g => html`<h3>${g}</h3>${gs[g].map(n => n.page === 'portal' ? html`<a href="${m.portal_url || `//${location.hostname}:${m.portal_port}/`}" target="_blank" rel="noopener">${n.label} ↗</a>` : html`<a href="#/${n.page}">${n.label}</a>`)}`)}</nav>
    <div id="main"><header id="top"><button class="btn" id="menu" aria-label="Menu">☰</button><button class="btn" id="back" aria-label="Back to the previous page"><span aria-hidden="true">←</span><span class="hide-s">Back</span></button><div class="find"><input type="search" id="find" placeholder="Search people, RVs, plates, reservations" aria-label="Search everything" autocomplete="off"></div>
      ${T('reservations') && T('reservations').can_write ? html`<button class="btn go" data-do="newres"><span aria-hidden="true">+</span><span class="hide-s">New reservation</span></button>` : ''}<button class="btn" id="gear" aria-label="Settings"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" aria-hidden="true"><path d="M10.3 2.5h3.4l.5 2.7 1.9.8 2.3-1.6 2.4 2.4-1.6 2.3.8 1.9 2.7.5v3.4l-2.7.5-.8 1.9 1.6 2.3-2.4 2.4-2.3-1.6-1.9.8-.5 2.7h-3.4l-.5-2.7-1.9-.8-2.3 1.6-2.4-2.4 1.6-2.3-.8-1.9-2.7-.5v-3.4l2.7-.5.8-1.9-1.6-2.3 2.4-2.4 2.3 1.6 1.9-.8z" transform="translate(.6 -.4) scale(.95)"/><circle cx="12" cy="12" r="3.3"/></svg></button></header><img id="plogo" src="${LOGO}" alt=""><main id="page"></main></div></div>`);
  const nr = $('[data-do=newres]'); if (nr) nr.setAttribute('aria-label', 'New reservation');
  $('#back').onclick = goBack;
  $('#menu').onclick = e => { e.stopPropagation(); $('#app').classList.toggle('open'); };
  $('#app').addEventListener('click', e => { if ($('#app').classList.contains('open') && (!e.target.closest('#side') || e.target.closest('a'))) $('#app').classList.remove('open'); });
  const admin = m.user.role === 'Admin';
  $('#gear').onclick = () => {
    const L = (h, a, b) => html`<li><a href="#/${h}" data-x>${a}</a><span class="small soft">${b}</span></li>`;
    P.dialog(html`<div class="in"><h2>Settings</h2><ul class="list">${admin ? html`<li><a href="#/p/updates" data-x>Updates</a>${P.newer ? P.pill('Version ' + P.newer + ' is ready', 'info') : html`<span class="small soft">Version ${m.version}</span>`}</li>` : ''}
      ${m.manager ? html`${L('p/settings', 'Settings and rules', admin ? 'Rules, fees, taxes, modules, backup' : 'Rules, fees and taxes')}${L('p/audit', 'Change history', 'Who changed what')}` : ''}${admin ? L('p/users', 'Staff logins', 'People and roles') : ''}${m.user.role !== 'Read only' ? L('p/import', 'Import', 'Bring in a spreadsheet') : ''}</ul>
      <h2 style="margin-top:18px">${m.user.name || m.user.username}</h2><p class="soft">${m.user.role}${admin ? '' : ' · version ' + m.version}</p><div class="bar"><button class="btn" id="th">Switch to ${document.documentElement.dataset.theme === 'night' ? 'day' : 'night'} colors</button><button class="btn" id="pw">Change password</button><button class="btn" id="so">Sign out</button></div><div class="acts"><button class="btn" data-do="close">Close</button></div></div>`);
    $$('[data-x]', dlg).forEach(a => a.addEventListener('click', () => P.close()));
    $('#th').onclick = () => { const n = document.documentElement.dataset.theme === 'night' ? 'coast' : 'night'; document.documentElement.dataset.theme = n; try { localStorage.pcvTheme = n; } catch (e) {} P.close(); };
    $('#so').onclick = async () => { await P.api('/api/logout', {}); location.reload(); };
    $('#pw').onclick = () => P.ask('Change password', [{ name: 'old', label: 'Current password', type: 'password' }, { name: 'new', label: 'New password', type: 'password', help: 'At least 10 characters' }], {}, async v => { await P.api('/api/password', v); P.toast('Password changed'); });
  };
  // A dot on the gear when GitHub has something newer. Quiet if GitHub can't be reached.
  if (admin) P.api('/api/updates').then(d => dot(d.latest)).catch(() => {});
  let t, seq = 0; const f = $('#find'), shut = () => { const p = $('.find .pop'); if (p) p.remove(); };
  f.oninput = () => { clearTimeout(t); t = setTimeout(async () => { const my = ++seq; if (f.value.trim().length < 2) return shut(); try { const d = await P.api('/api/search?q=' + encodeURIComponent(f.value)); if (my !== seq) return; shut(); const p = document.createElement('div'); p.className = 'pop'; put(p, d.rows.length ? d.rows.map(r => html`<button data-go="r/${r.table}/${r.id}">${r.label} <span class="soft small">${r.kind}</span></button>`) : html`<div class="empty small">Nothing found</div>`); p.onmousedown = e => { const b = e.target.closest('button'); if (b) { e.preventDefault(); f.value = ''; shut(); P.go(b.dataset.go); } }; f.parentNode.append(p); } catch (e) { oops(e); } }, 180); };
  f.onblur = () => setTimeout(shut, 150);
  f.onkeydown = e => { if (e.key === 'Enter') { const b = $('.find .pop button'); if (b) { f.value = ''; P.go(b.dataset.go); shut(); f.blur(); } } };
}
/* Back: each page visited gets a number, so the button never leaves the CRM. Filters and scroll come back too. */
let at = 0; const kept = {};
const place = () => { const s = history.state; if (s && Number.isInteger(s.i)) return s.i; const i = render.last == null ? 0 : at + 1; try { history.replaceState({ i }, ''); } catch (e) {} return i; };
const fields = b => $$('.bar input[id],.bar select[id],.bar select[data-f]', b).filter(x => !['date', 'file', 'checkbox'].includes(x.type));
const keep = () => { const b = $('#page').firstElementChild; if (!b) return; const t = $('.facts [data-i][aria-pressed=true]', b); kept[at] = { hash: render.last, y: scrollY, v: fields(b).map(x => [x.id || x.dataset.f, x.value]), tile: t && t.dataset.i }; };
const recall = (b, k) => {
  const t = k.tile != null && $(`.facts [data-i="${k.tile}"]`, b); if (t && t.getAttribute('aria-pressed') !== 'true') t.click();
  for (const x of fields(b)) { const v = k.v.find(z => z[0] === (x.id || x.dataset.f)); if (v && v[1] !== x.value) { x.value = v[1]; for (const n of ['input', 'change']) x.dispatchEvent(new Event(n, { bubbles: true })); } }
};
const goBack = () => { if (at > 0) return history.back(); try { history.replaceState({ i: 0 }, '', '#/p/today'); render(); } catch (e) { P.go('p/today'); } };
let turn = 0;
async function render() {
  if (render.last != null) keep();
  at = place();
  const my = ++turn, box = document.createElement('div'), pg = $('#page'), [path, qs] = (location.hash.slice(2) || 'p/today').split('?'), a = path.split('/'), params = new URLSearchParams(qs || '');
  $$('#side a').forEach(x => x.classList.toggle('on', x.getAttribute('href') === '#/' + path + (qs ? '?' + qs : '')));
  try {
    if (a[0] === 't') await listPage(box, a[1], params); else if (a[0] === 'r') await recordPage(box, a[1], +a[2]); else if (a[0] === 'b') await boardPage(box, a[1]);
    else if (P.pages[a[1]]) await P.pages[a[1]](box, params, a.slice(2)); else put(box, html`<div class="card empty">That page isn't available.</div>`);
  } catch (e) { console.error(e); put(box, html`<div class="note bad">${e.message}</div>`); }
  if (my !== turn) return;
  render.last = location.hash; const k = kept[at];
  pg.replaceChildren(box); if (k && k.hash === location.hash) { recall(box, k); scrollTo(0, k.y); } else scrollTo(0, 0);
  $('#back').disabled = at === 0 && path === 'p/today'; if (box.after) box.after();
  const h = $('h1', box); document.title = (h ? h.textContent + ' · ' : '') + 'PCV CRM';
}
P.render = render;
function login() {
  const fr = P.me.first_run;
  put($('#root'), html`<div id="login"><h1 class="band"><img src="${LOGO}" alt="${P.me.resort}"></h1><form class="card" style="margin-top:16px"><h2>${fr ? 'Set up the CRM' : 'Sign in'}</h2>${fr ? html`<p class="soft">Make the first administrator login. You can add the rest of the staff later.</p>` : ''}<div class="err"></div>
    <div class="fields">${fr ? input({ name: 'name', label: 'Your name', type: 'text' }) : ''}<label>User name<input name="username" autocomplete="username" autocapitalize="none" required></label><label>Password<input name="password" type="password" autocomplete="${fr ? 'new-password' : 'current-password'}" required>${fr ? html`<span class="small">At least 10 characters</span>` : ''}</label>
    ${fr ? html`<label class="check"><input type="checkbox" name="sample"> Fill it with made-up people and RVs to try out</label>` : ''}</div><button class="btn go">${fr ? 'Create login' : 'Sign in'}</button></form></div>`);
  $('#login form').onsubmit = async e => { e.preventDefault(); const el = e.target.elements; try { await P.api(fr ? '/api/setup' : '/api/login', { username: el.username.value, password: el.password.value, name: el.name && el.name.value, sample: !!(el.sample && el.sample.checked) }); location.reload(); } catch (x) { put($('.err'), P.problem(x)); } };
}
document.addEventListener('click', e => { const el = e.target.closest('[data-do]'); if (!el || (e.target.closest('a,button,input,select,label') && e.target.closest('a,button,input,select,label') !== el)) return; const f = P.acts[el.dataset.do]; if (f) { e.preventDefault(); Promise.resolve().then(() => f(el, e)).catch(oops); } });
document.addEventListener('keydown', e => { if (e.key === 'Enter' && e.target.matches && e.target.matches('[data-do][tabindex]')) e.target.click(); });
addEventListener('hashchange', () => P.me && P.me.user && render());
P.start = async () => {
  try { document.documentElement.dataset.theme = localStorage.pcvTheme || 'coast'; } catch (e) {}
  try { P.me = await P.api('/api/me'); } catch (e) { return put($('#root'), html`<div id="login"><div class="note bad">${e.message}</div></div>`); }
  if (!P.me.user) return login();
  if (!window.PCV_BUNDLED) for (const m of P.me.modules) if (m.js) await new Promise(r => { const s = document.createElement('script'); s.src = `/modules/${m.key}/ui.js`; s.onload = s.onerror = r; document.head.append(s); });
  frame(); render();
  try { if (sessionStorage.pcvUpdated) { P.toast('Updated to version ' + sessionStorage.pcvUpdated); delete sessionStorage.pcvUpdated; } } catch (e) {}
};
document.addEventListener('DOMContentLoaded', P.start);
})();
