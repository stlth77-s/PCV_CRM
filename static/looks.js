/* Colors and side menu: the samples, the menu itself, and the two pages that change them. */
(function () {
'use strict';
const P = window.PCV, { html, raw, put, $, $$ } = P;

/* ---------- color arithmetic ---------- */
const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)), hex = a => '#' + a.map(v => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('');
const mix = (a, b, t) => { a = rgb(a); b = rgb(b); return hex(a.map((v, i) => v + (b[i] - v) * t)); };
const lum = h => { const [r, g, b] = rgb(h).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
const ratio = (a, b) => { a = lum(a); b = lum(b); return (Math.max(a, b) + .05) / (Math.min(a, b) + .05); };
/* Push a color toward black or white just far enough to be readable on every background given */
const fit = (c, on, min = 4.5) => { on = [].concat(on); const ok = x => on.every(b => ratio(x, b) >= min); if (ok(c)) return c; const far = ['#000000', '#ffffff'].map(to => { for (let t = .04; t <= 1.001; t += .04) if (ok(mix(c, to, Math.min(1, t)))) return [t, mix(c, to, Math.min(1, t))]; return [9, to]; }); return far.sort((a, b) => a[0] - b[0])[0][1]; };
const HEX = /^#[0-9a-f]{6}$/i;

/* ---------- color schemes ---------- */
const GROUPS = [
  ['Pages', [['bg', 'Page background'], ['card', 'Cards and tables'], ['mute', 'Row highlight'], ['line', 'Lines and borders'], ['ink', 'Main text'], ['soft', 'Quiet text']]],
  ['Side menu', [['side', 'Menu background'], ['side2', 'Selected page'], ['sideink', 'Page names'], ['sideon', 'Selected page name'], ['sidehead', 'Headings and version']]],
  ['Buttons and links', [['accent', 'Buttons and links'], ['onaccent', 'Text on buttons']]],
  ['Calendar and site chart', [['prime', 'Prime nights'], ['primebg', 'Prime, light'], ['non', 'Non-prime nights'], ['nonbg', 'Non-prime, light'], ['free', 'Shareholder nights'], ['paid', 'Paid stays']]],
  ['Status labels', [['ok', 'Good, text'], ['okbg', 'Good, behind'], ['warn', 'Watch out, text'], ['warnbg', 'Watch out, behind'], ['bad', 'Problem, text'], ['badbg', 'Problem, behind'], ['watch', 'Keep an eye on, text'], ['watchbg', 'Keep an eye on, behind']]],
  ['Storage lot maps', [['fwatch', 'Watch'], ['fwarn', 'Look soon'], ['fbad', 'Act now']]]];
const VARS = GROUPS.flatMap(g => g[1].map(v => v[0])), NAMES = Object.fromEntries(GROUPS.flatMap(g => g[1].map(v => [v[0], g[0] + ': ' + v[1].toLowerCase()])));
/* Text and background pairs that have to stay readable */
const PAIRS = [['ink', 'bg'], ['ink', 'card'], ['ink', 'mute'], ['soft', 'card'], ['soft', 'bg'], ['sideink', 'side'], ['sidehead', 'side'], ['sideon', 'side2'], ['onaccent', 'accent'], ['accent', 'card'], ['accent', 'nonbg'], ['ink', 'nonbg'], ['prime', 'primebg'], ['card', 'prime', 'prime'], ['card', 'free', 'free'], ['card', 'paid', 'paid'], ['ok', 'okbg'], ['warn', 'warnbg'], ['bad', 'badbg'], ['bad', 'card'], ['watch', 'watchbg']];

/* A whole scheme from three picks */
function make(name, side, accent, prime, dark, o = {}) {
  const card = o.card || (dark ? mix(side, '#ffffff', .07) : '#ffffff'), bg = o.bg || (dark ? mix(side, '#000000', .25) : mix(accent, '#ffffff', .92)), ink = o.ink || (dark ? '#eef2f3' : mix(side, '#101418', .72)), T = dark ? .8 : .86;
  const tint = c => mix(c, card, T), lightSide = lum(side) > .35, c = { bg, card, ink: fit(ink, [bg, card], 9) };
  c.mute = mix(accent, card, .92); c.line = mix(c.ink, card, .82); c.soft = fit(mix(c.ink, card, .38), [card, bg]);
  c.side = side; c.side2 = mix(side, lightSide ? '#000000' : '#ffffff', .11); c.sideink = fit(mix(side, lightSide ? '#000000' : '#ffffff', .82), side, 7); c.sideon = lightSide ? '#000000' : '#ffffff'; c.sidehead = fit(mix(side, lightSide ? '#000000' : '#ffffff', .55), side);
  c.nonbg = tint(accent); c.accent = fit(accent, [card, c.nonbg]); c.onaccent = ratio('#ffffff', c.accent) >= 4.5 ? '#ffffff' : '#101418';
  c.primebg = tint(prime); c.prime = fit(prime, [card, c.primebg]); c.non = mix(accent, card, .4); c.free = fit(accent, card); c.paid = fit(o.paid || (dark ? '#c39ad4' : '#7a4a8c'), card);
  for (const [k, v] of [['ok', dark ? '#7fd49a' : '#24703f'], ['warn', dark ? '#f1c25c' : '#8a5a00'], ['bad', dark ? '#ff9a94' : '#ad2525'], ['watch', dark ? '#aebcf5' : '#4d5fa3']]) { c[k + 'bg'] = tint(v); c[k] = fit(v, [c[k + 'bg'], card]); }
  c.fwarn = '#e2a52b'; c.fbad = '#c8393b'; c.fwatch = '#7f8fd0';
  return { name, dark: !!dark, c };
}
const S = (name, dark, s) => ({ name, dark, c: Object.fromEntries(s.trim().split(/\s+/).map(x => x.split(':'))) });
const COAST = S('Coast', false, `bg:#eaf0ef card:#ffffff ink:#14292f soft:#55696e line:#cfdbda mute:#eef3f2 side:#0f3843 side2:#184b58 sideink:#d5e6e6 sidehead:#8fb3b8 sideon:#ffffff accent:#0b6b78 onaccent:#ffffff prime:#b0410e primebg:#fbe3d5 non:#5f9ea3 nonbg:#e2f0f0 free:#0b6b78 paid:#7a4a8c
  ok:#24703f okbg:#dff1e4 warn:#855600 warnbg:#fdeec9 bad:#ad2525 badbg:#fbdedd watch:#4d5fa3 watchbg:#e4e8f8 fwarn:#e2a52b fbad:#c8393b fwatch:#7f8fd0`);
const NIGHT = S('Night', true, `bg:#0d1a1e card:#15272d ink:#e6f0ef soft:#9cb3b5 line:#2a4249 mute:#1b3037 side:#091419 side2:#17333c sideink:#c0d4d5 sidehead:#8fb3b8 sideon:#ffffff accent:#5cc3cc onaccent:#06262b prime:#f59a68 primebg:#4a2817 non:#5f9ea3 nonbg:#1a363b free:#4fb3bd paid:#b98bcb
  ok:#7fd49a okbg:#17392a warn:#f1c25c warnbg:#40310f bad:#ff9a94 badbg:#4b1d1f watch:#aebcf5 watchbg:#252f55 fwarn:#e2a52b fbad:#c8393b fwatch:#7f8fd0`);
const SAMPLES = [COAST, NIGHT,
  make('Pismo Sunset', '#43203a', '#b23a48', '#c26a00'), make('Dunes', '#54422e', '#8a5a1f', '#b8401a'), make('Monarch Grove', '#2a201b', '#b85000', '#7b3f98', false, { paid: '#2f6f73' }),
  make('Kelp Forest', '#1d3a2a', '#2c7446', '#bd5a14'), make('Harbor Blue', '#14305c', '#1f5fbf', '#c4511c'), make('Lupine', '#352c57', '#6547b0', '#b84f1c', false, { paid: '#8a3a62' }),
  make('Morning Fog', '#dbe4e6', '#35616d', '#ad4c17'), make('Beach Sand', '#eee1ca', '#7a5526', '#b4431a', false, { bg: '#faf6ee' }),
  make('Midnight Harbor', '#0d1628', '#74aaff', '#ff9d63', true), make('Campfire', '#1c1311', '#ff9166', '#ffc85a', true, { paid: '#9fc3e8' }),
  make('High Contrast', '#000000', '#0033b8', '#a83200', false, { bg: '#ffffff', ink: '#000000' })];
P.colorSamples = SAMPLES; P.colorPairs = PAIRS; P.ratio = ratio;

const goodColors = b => { if (!b || !b.c || !VARS.every(v => HEX.test(b.c[v] || ''))) return null; return { name: String(b.name || 'Custom').slice(0, 60), dark: !!b.dark, c: Object.fromEntries(VARS.map(v => [v, b.c[v].toLowerCase()])) }; };
P.paint = b => {
  b = goodColors(b) || COAST; const r = document.documentElement;
  for (const v of VARS) r.style.setProperty('--' + v, b.c[v]); r.style.colorScheme = b.dark ? 'dark' : 'light';
  r.classList.toggle('lightside', lum(b.c.side) > .35);   // the white logo turns black on a light menu
};
const L = () => (P.me && P.me.look) || {}, nowColors = () => goodColors(L().colors) || COAST;
P.repaint = () => { P.paint(nowColors()); try { localStorage.pcvColors = JSON.stringify(nowColors()); } catch (e) {} };
try { P.paint(JSON.parse(localStorage.pcvColors || 'null')); } catch (e) { P.paint(COAST); }

/* ---------- the side menu ---------- */
const copy = o => JSON.parse(JSON.stringify(o)), base = p => p.split('?')[0];
const ORDER = ['Desk', 'Reservations', 'People', 'Shareholders', 'Grounds', 'RV storage', 'Trailer care', 'Setup'];
const GEAR = { 'p/settings': ['Settings and rules', 'm'], 'p/audit': ['Change history', 'm'], 'p/users': ['Staff logins', 'a'], 'p/updates': ['Updates', 'a'], 'p/import': ['Import', 'w'], 'p/colors': ['Colors', ''], 'p/menu': ['Side menu', ''] };
const navPages = () => P.me.modules.flatMap(m => m.nav);
function builtIn() {
  const gs = {}; for (const n of navPages()) (gs[n.group] ||= []).push({ page: n.page });
  if (gs.Desk) gs.Desk.sort((a, b) => (b.page === 'p/today') - (a.page === 'p/today'));
  return { name: 'Standard', open: 'hover', width: 'normal', space: 'roomy', hidden: [], groups: [...ORDER.filter(g => gs[g]), ...Object.keys(gs).filter(g => !ORDER.includes(g))].map(g => ({ name: g, style: 'open', items: gs[g] })) };
}
const nameOf = p => { const n = navPages().find(x => x.page === p); if (n) return n.label; if (GEAR[p]) return GEAR[p][0]; const [a, t] = base(p).split('/'), d = P.T(t); return d && a !== 'p' ? d.plural + (a === 'b' ? ' board' : '') : null; };
const allowed = p => { const g = GEAR[p], m = P.me; if (g) return !g[1] || (g[1] === 'm' ? m.manager : g[1] === 'a' ? m.user.role === 'Admin' : m.user.role !== 'Read only'); if (navPages().some(n => n.page === p)) return true; const [a, t] = base(p).split('/'); return a === 'p' ? navPages().some(n => n.page === base(p)) : !!P.T(t) && (a !== 'b' || !!P.T(t).board); };
const each = (m, f) => m.groups.forEach(g => g.items.forEach(i => { f(i, g.items, g); if (i.items) i.items.forEach(k => f(k, i.items, g)); }));
/* A page added by a later update shows up under its usual heading instead of going missing */
function whole(m) {
  m = copy(m); m.hidden ||= []; const have = new Set(m.hidden); each(m, i => i.page && have.add(i.page));
  for (const n of navPages()) if (!have.has(n.page)) { let g = m.groups.find(x => x.name === n.group); if (!g) m.groups.push(g = { name: n.group, style: 'open', items: [] }); g.items.push({ page: n.page }); have.add(n.page); }
  return m;
}
const byPage = (list, name) => { const out = []; for (const p of list) if (nameOf(p)) out.push({ page: p }); return out; };
const LAYOUTS = {
  Standard: builtIn,
  'All flyouts': () => { const m = builtIn(); m.groups.forEach((g, i) => { if (i) g.style = 'flyout'; }); return m; },
  'Folding headings': () => { const m = builtIn(); m.groups.forEach((g, i) => { if (i) g.style = 'folds'; }); return m; },
  'Front desk': () => pickFirst('Front desk', ['p/today', 'p/map', 'p/tape', 't/reservations', 't/payments', 'p/shareholders', 't/accounts?roles=Customer', 'b/moves', 'b/activities']),
  'Storage yard': () => pickFirst('Storage yard', ['p/today', 'p/yards', 't/trailers', 'b/moves', 'p/care', 'p/tires', 'p/registration', 'b/work_orders', 'p/activity']),
};
function pickFirst(name, pages) { const m = builtIn(), top = byPage(pages); m.groups.forEach(g => { g.items = g.items.filter(i => !pages.includes(i.page)); g.style = 'flyout'; }); m.groups = [{ name, style: 'open', items: top }, ...m.groups.filter(g => g.items.length)]; return m; }
P.menuSamples = LAYOUTS;

let shown = null;   // the layout on screen right now
const itemView = i => {
  if (i.url) return html`<a href="${/^https?:\/\//.test(i.url) ? i.url : '#'}" target="_blank" rel="noopener noreferrer">${i.label} ↗</a>`;
  const n = i.label || nameOf(i.page);
  return !allowed(i.page) || !n ? '' : i.page === 'portal' ? html`<a href="${P.me.portal_url || `//${location.hostname}:${P.me.portal_port}/`}" target="_blank" rel="noopener">${n} ↗</a>` : html`<a href="#/${i.page}">${n}</a>`;
};
const has = i => i.items ? i.items.some(has) : i.url || (allowed(i.page) && nameOf(i.page));
const fly = (name, body) => html`<div class="flyw"><button type="button" class="fly" aria-expanded="false"><span>${name}</span><span aria-hidden="true">›</span></button><div class="flyout" hidden><b>${name}</b>${body}</div></div>`;
let folded = {}; try { folded = JSON.parse(localStorage.pcvFolds || '{}'); } catch (e) {}
P.drawMenu = m => {
  const nav = $('#nav'); if (!nav) return; shown = m = whole(m || L().menu || builtIn());
  const app = $('#app'); app.dataset.width = m.width; app.dataset.space = m.space;
  put(nav, m.groups.map((g, k) => {
    const items = g.items.filter(has); if (!items.length) return '';
    if (g.style === 'flyout') return fly(g.name || 'More', items.map(i => i.items ? html`<h4>${i.label}</h4>${i.items.map(itemView)}` : itemView(i)));
    const body = items.map(i => i.items ? fly(i.label, i.items.map(itemView)) : itemView(i));
    if (g.style === 'folds') return html`<h3><button type="button" class="fold" data-fold="${g.name}" aria-expanded="${String(!folded[g.name])}"><span>${g.name || 'More'}</span><span aria-hidden="true">›</span></button></h3><div ${folded[g.name] ? raw('hidden') : ''}>${body}</div>`;
    return html`${g.name ? html`<h3>${g.name}</h3>` : k ? html`<hr>` : ''}${body}`;
  }));
  P.markMenu();
  $$('.fold', nav).forEach(b => b.onclick = () => { const d = b.parentNode.nextElementSibling; d.hidden = !d.hidden; b.setAttribute('aria-expanded', String(!d.hidden)); folded[b.dataset.fold] = d.hidden; try { localStorage.pcvFolds = JSON.stringify(folded); } catch (e) {} });
  const small = () => innerWidth <= 860, shut = w => { $('.flyout', w).hidden = true; $('.fly', w).setAttribute('aria-expanded', 'false'); };
  const open = w => {
    $$('.flyw', nav).forEach(x => x !== w && shut(x)); const f = $('.flyout', w), b = $('.fly', w); f.hidden = false; b.setAttribute('aria-expanded', 'true'); f.style.cssText = '';
    if (!small()) { const r = b.getBoundingClientRect(); f.style.left = $('#side').getBoundingClientRect().right - 6 + 'px'; f.style.top = Math.max(8, Math.min(r.top - 6, innerHeight - f.offsetHeight - 8)) + 'px'; }
  };
  $$('.flyw', nav).forEach(w => {
    let t; const b = $('.fly', w), hov = e => e.pointerType === 'mouse' && m.open === 'hover' && !small();
    w.onpointerenter = e => { if (hov(e)) { clearTimeout(t); t = setTimeout(() => open(w), 70); } }; w.onpointerleave = e => { if (hov(e)) { clearTimeout(t); t = setTimeout(() => shut(w), 260); } };
    b.onclick = e => { clearTimeout(t); $('.flyout', w).hidden || (e.detail && m.open === 'hover' && !small() && w.matches(':hover')) ? open(w) : shut(w); };
    w.onkeydown = e => { if (e.key === 'Escape') { shut(w); b.focus(); } else if (e.key === 'ArrowRight' && e.target === b) { open(w); const a = $('.flyout a', w); if (a) a.focus(); } else if (e.key === 'ArrowLeft' && e.target !== b) { shut(w); b.focus(); } };
    w.addEventListener('focusout', e => { if (!small() && e.relatedTarget && !w.contains(e.relatedTarget)) shut(w); });
    $('.flyout', w).onclick = e => { if (e.target.closest('a')) shut(w); };
  });
  nav.shut = () => { if (!small()) $$('.flyw', nav).forEach(shut); };
};
P.markMenu = () => {
  const h = '#/' + (location.hash.slice(2) || 'p/today');
  $$('#nav a').forEach(a => a.classList.toggle('on', a.getAttribute('href') === h)); $$('#nav .flyw').forEach(w => $('.fly', w).classList.toggle('has', !!$('a.on', w)));
  $$('#nav .fold').forEach(b => { const d = b.parentNode.nextElementSibling; if (d.hidden && $('a.on', d)) { d.hidden = false; b.setAttribute('aria-expanded', 'true'); } });
};
document.addEventListener('pointerdown', e => { const n = $('#nav'); if (n && n.shut && !e.target.closest('.flyw')) n.shut(); });
/* A renamed page carries its new name to the top of the page too */
P.pageName = path => { let n = null; if (shown && !['p/today', 'p/calendar'].includes(base(path))) each(shown, i => { if (i.page === path && i.label && i.label !== nameOf(path)) n = i.label; }); return n; };

/* ---------- shared by both pages: use, save, export, import ---------- */
const draft = { colors: null, menu: null };
P.leaveLooks = path => { if (path !== 'p/colors') P.repaint(); if (path !== 'p/menu' && shown && shown.trial) P.drawMenu(); };
const WORD = { colors: ['color scheme', 'colors'], menu: ['menu layout', 'side menu'] };
async function tools(el, kind, get, load, info) {
  const [one, it] = WORD[kind], mgr = P.me.manager, mine = !!info.mine[kind], ro = P.me.user.role === 'Read only';
  put(el, html`<div class="lookbar card"><div class="bar"><button class="btn go" data-k="me">Use for me</button>${mgr ? html`<button class="btn" data-k="all">Use for everyone</button>` : ''}${ro ? '' : html`<button class="btn" data-k="save">Save to library</button>`}<button class="btn" data-k="out">Export</button><button class="btn" data-k="in">Import</button>${mine ? html`<button class="btn" data-k="drop">Go back to everyone's</button>` : ''}${mgr && info.everyone[kind] ? html`<button class="btn" data-k="reset">Reset everyone to built-in</button>` : ''}</div>
    <p class="soft small" style="margin:0">You're looking at a preview. ${mine ? `You have your own ${it} now.` : info.everyone[kind] ? `You're using everyone's ${it} now.` : `You're using the built-in ${it} now.`}${mgr ? ' "Everyone" doesn\'t replace what people picked for themselves.' : ''}</p></div>`);
  const use = async (who, body, msg) => { await P.api('/api/looks/use', { kind, who, body }); draft[kind] = null; const l = await P.api('/api/looks'); P.me.look = { colors: l.mine.colors || l.everyone.colors, menu: l.mine.menu || l.everyone.menu }; P.repaint(); P.drawMenu(); P.toast(msg); P.render(); };
  const go = {
    me: () => use('me', get(), kind === 'colors' ? 'These are your colors now' : 'This is your side menu now'), all: async () => { if (await P.confirm(`Make this the ${it} for everyone who hasn't picked their own?`, 'Use for everyone')) await use('everyone', get(), `Changed the ${it} for everyone`); },
    drop: () => use('me', null, `Back to everyone's ${it}`), reset: async () => { if (await P.confirm(`Go back to the built-in ${it} for everyone?`, 'Reset')) await use('everyone', null, 'Back to built-in'); },
    save: () => P.ask(`Save this ${one}`, [{ name: 'name', label: 'Name', type: 'text', required: 1, help: 'Using the same name again replaces it' }], { name: get().name }, async v => { const r = await P.api('/api/looks', { kind, name: v.name, body: get() }); draft[kind] = r.body; P.toast('Saved to the library'); P.close(); P.render(); }),
    out: () => { const b = get(), a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify({ pcv: kind, ...b }, null, 1)], { type: 'application/json' })); a.download = `${b.name.replace(/[^\w -]/g, '') || 'Custom'} ${one}.json`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); },
    in: () => { const i = document.createElement('input'); i.type = 'file'; i.accept = '.json,application/json'; i.onchange = async () => { try { const b = JSON.parse(await i.files[0].text()); if (b.pcv !== kind || load(b) === false) throw 0; P.toast('Loaded. Nothing changes until you use it.'); } catch (e) { P.toast(`That file isn't a ${one}.`, true); } }; i.click(); },
  };
  $$('[data-k]', el).forEach(b => b.onclick = async () => { b.disabled = true; try { await go[b.dataset.k](); } catch (e) { P.toast(e.message, true); } b.disabled = false; });
}
const library = (list, view) => html`<div class="looks">${list.map(view)}</div>`;
const wireDelete = (box, info) => $$('[data-del]', box).forEach(b => b.onclick = async e => { e.stopPropagation(); const s = info.saved.find(x => x.id === +b.dataset.del); if (await P.confirm(`Delete "${s.name}" from the library? Anyone already using it keeps it.`, 'Delete', true)) { await P.api('/api/looks/' + s.id, null, 'DELETE'); P.render(); } });

/* ---------- Colors page ---------- */
P.page('colors', async box => {
  const info = await P.api('/api/looks'), saved = info.saved.filter(s => s.kind === 'colors' && goodColors(s.body)); let d = draft.colors = goodColors(draft.colors) || copy(nowColors());
  const mini = c => html`<span class="mini" style="background:${c.bg}"><i style="background:${c.side}"><u style="background:${c.side2}"></u></i><span style="background:${c.card};border-color:${c.line}"><b style="background:${c.ink}"></b><em style="background:${c.accent}"></em><em style="background:${c.prime}"></em><em style="background:${c.non}"></em></span></span>`;
  const tile = (b, attr, del) => html`<div class="look"><button type="button" ${raw(attr)} aria-pressed="false">${mini(b.c)}<span>${b.name}</span></button>${del ? html`<button type="button" class="x" data-del="${del}" aria-label="Delete ${b.name}">×</button>` : ''}</div>`;
  put(box, html`<div class="head"><h1>Colors</h1></div><div id="tools"></div>
    <section class="card"><h2>Samples</h2>${library(SAMPLES, (b, i) => tile(b, `data-s="${i}"`))}${saved.length ? html`<h2 style="margin-top:18px">Saved here</h2>${library(saved, (s, i) => tile(s.body, `data-l="${i}"`, s.can_delete && s.id))}` : ''}</section>
    <section class="card gap"><h2>Build one from three colors</h2><p class="soft">Pick these and the rest is worked out to match and stay readable.</p><div class="bar"><label>Menu <input type="color" id="k1"></label><label>Buttons <input type="color" id="k2"></label><label>Prime nights <input type="color" id="k3"></label><label><input type="checkbox" id="k4"> Dark pages</label><button class="btn" id="mk">Build it</button></div></section>
    <div id="warn"></div><div class="grid gap">${GROUPS.map(([g, vs]) => html`<section class="card"><h2>${g}</h2>${vs.map(([v, l]) => html`<div class="crow"><label for="c-${v}">${l}</label><input type="color" id="c-${v}" data-v="${v}"><input data-x="${v}" size="8" maxlength="7" spellcheck="false" aria-label="${l}, color code"></div>`)}</section>`)}
      <section class="card"><h2>How it looks</h2><div class="bar"><button class="btn go">Main button</button><button class="btn">Button</button><a href="#/p/colors">A link</a></div><p>Main text and <span class="soft">quiet text</span></p><p>${P.pill('Good', 'ok')} ${P.pill('Watch out', 'warn')} ${P.pill('Problem', 'bad')} ${P.pill('Keep an eye on', 'watch')} ${P.pill('Prime', 'prime')} ${P.pill('Info', 'info')}</p><div class="key"><span><i style="background:var(--free)"></i>Shareholder</span><span><i style="background:var(--paid)"></i>Paid</span><span><i style="background:var(--prime)"></i>Prime</span><span><i style="background:var(--non)"></i>Non-prime</span></div></section></div>`);
  const fill = () => {
    P.paint(d); for (const v of VARS) { $(`[data-v="${v}"]`, box).value = d.c[v]; const x = $(`[data-x="${v}"]`, box); if (x !== document.activeElement) x.value = d.c[v]; }
    $('#k1', box).value = d.c.side; $('#k2', box).value = d.c.accent; $('#k3', box).value = d.c.prime; $('#k4', box).checked = d.dark;
    const same = b => VARS.every(v => b.c[v] === d.c[v]); $$('[data-s]', box).forEach(b => b.setAttribute('aria-pressed', same(SAMPLES[b.dataset.s]))); $$('[data-l]', box).forEach(b => b.setAttribute('aria-pressed', same(goodColors(saved[b.dataset.l].body))));
    const bad = PAIRS.filter(([a, b]) => ratio(d.c[a], d.c[b]) < 4.5);
    put($('#warn', box), bad.length ? html`<div class="note warn gap"><b>Hard to read</b><ul>${bad.map(([a, b]) => html`<li>${NAMES[a]} on ${NAMES[b].split(': ')[1]}</li>`)}</ul><p style="margin:8px 0 0"><button class="btn" id="fix">Fix these for me</button></p></div>` : '');
    const f = $('#fix', box); if (f) f.onclick = () => { for (let i = 0; i < 3; i++) for (const [a, b, ch] of PAIRS) if (ratio(d.c[a], d.c[b]) < 4.5) { const k = ch || a, on = PAIRS.filter(p => (p[2] || p[0]) === k).map(p => d.c[p[2] === k ? p[0] : p[1]]); d.c[k] = fit(d.c[k], on); } fill(); };
  };
  const load = b => { b = goodColors(b); if (!b) return false; d = draft.colors = copy(b); fill(); };
  const touch = () => { if (SAMPLES.some(s => s.name === d.name)) d.name = 'My ' + d.name; };
  $$('[data-s]', box).forEach(b => b.onclick = () => load(SAMPLES[b.dataset.s])); $$('[data-l]', box).forEach(b => b.onclick = () => load(saved[b.dataset.l].body));
  $$('[data-v]', box).forEach(i => i.oninput = () => { d.c[i.dataset.v] = i.value; touch(); fill(); });
  $$('[data-x]', box).forEach(i => { i.oninput = () => { const v = '#' + i.value.trim().replace(/^#/, ''); if (HEX.test(v)) { d.c[i.dataset.x] = v.toLowerCase(); touch(); fill(); } }; i.onblur = () => { i.value = d.c[i.dataset.x]; }; });
  $('#mk', box).onclick = () => load(make('My colors', $('#k1', box).value, $('#k2', box).value, $('#k3', box).value, $('#k4', box).checked));
  await tools($('#tools', box), 'colors', () => d, load, info); wireDelete(box, info); box.after = fill;
});

/* ---------- Side menu page ---------- */
P.page('menu', async box => {
  const info = await P.api('/api/looks'), saved = info.saved.filter(s => s.kind === 'menu'), reports = P.T('saved_reports') ? (await P.api('/api/t/saved_reports')).rows : [];
  let d = draft.menu = whole(draft.menu || L().menu || builtIn());
  put(box, html`<div class="head"><h1>Side menu</h1></div><div id="tools"></div>
    <section class="card"><h2>Samples</h2><div class="bar">${Object.keys(LAYOUTS).map(n => html`<button class="btn" data-s="${n}">${n}</button>`)}</div>${saved.length ? html`<h2 style="margin-top:14px">Saved here</h2><div class="bar">${saved.map((s, i) => html`<span class="look row"><button class="btn" data-l="${i}">${s.name}</button>${s.can_delete ? html`<button class="x" data-del="${s.id}" aria-label="Delete ${s.name}">×</button>` : ''}</span>`)}</div>` : ''}
      <div class="bar" style="margin:14px 0 0"><label>Flyouts open on <select id="open"><option value="hover">pointing</option><option value="click">clicking</option></select></label><label>Width <select id="width"><option value="narrow">narrow</option><option value="normal">normal</option><option value="wide">wide</option></select></label><label>Spacing <select id="space"><option value="roomy">roomy</option><option value="tight">tight</option></select></label></div></section>
    <div id="ed" class="gap"></div>`);
  const ed = $('#ed', box), at = s => s.split('.').map(Number);
  // A spot is "heading.item" or "heading.flyout.item"
  const list = s => { const a = at(s); return a.length === 3 ? d.groups[a[0]].items[a[1]].items : d.groups[a[0]].items; }, idx = s => at(s).pop(), get = s => list(s)[idx(s)];
  const places = () => d.groups.flatMap((g, i) => [[`${i}`, g.name || '(no heading)'], ...g.items.flatMap((x, k) => x.items ? [[`${i}.${k}`, `${g.name || '(no heading)'} › ${x.label}`]] : [])]);
  const into = p => { const a = at(p); return a.length === 2 ? d.groups[a[0]].items[a[1]].items : d.groups[a[0]].items; };
  const live = () => { P.drawMenu(d); shown.trial = true; };
  const change = () => { draw(); live(); };
  const B = (k, s, t, l, off) => html`<button type="button" class="btn sm" data-${raw(k)}="${s}" aria-label="${l}" title="${l}" ${off ? raw('disabled') : ''}>${t}</button>`;
  const row = (i, s, n) => { const k = idx(s), nm = i.items ? null : i.url ? i.url : nameOf(i.page), off = !i.items && !i.url && !allowed(i.page);
    return html`<div class="mrow ${i.items ? 'isfly' : ''}" draggable="true" data-spot="${s}"><span class="grip" aria-hidden="true">⠿</span><input data-name="${s}" value="${i.label || nm || i.page}" maxlength="60" aria-label="Name"><span class="soft small was">${i.items ? 'flyout menu' : i.url ? 'web link' : off ? 'not available to you' : i.label && i.label !== nm ? 'was ' + nm : ''}</span><span class="mb">${B('up', s, '▲', 'Move up', !k)}${B('dn', s, '▼', 'Move down', k === n - 1)}${B('more', s, '⋯', 'More choices')}</span></div>
      ${i.items ? html`<div class="msub" data-into="${s}">${i.items.length ? i.items.map((x, j) => row(x, s + '.' + j, i.items.length)) : html`<p class="soft small">Empty. Drag pages here, or use Move to.</p>`}</div>` : ''}`; };
  function draw() {
    ['open', 'width', 'space'].forEach(k => { $('#' + k, box).value = d[k]; });
    put(ed, html`${d.groups.map((g, i) => html`<section class="card mgroup"><div class="bar"><input class="gname" data-g="${i}" value="${g.name}" maxlength="60" placeholder="No heading" aria-label="Heading"><select data-style="${i}" aria-label="How this heading works">${[['open', 'Always open'], ['folds', 'Folds up'], ['flyout', 'Flyout menu']].map(([v, l]) => html`<option value="${v}" ${g.style === v ? raw('selected') : ''}>${l}</option>`)}</select><span class="mb">${B('gup', i, '▲', 'Move heading up', !i)}${B('gdn', i, '▼', 'Move heading down', i === d.groups.length - 1)}${B('gx', i, '×', 'Remove heading', d.groups.length === 1)}</span></div>
      <div class="mlist" data-into="${i}">${g.items.length ? g.items.map((x, k) => row(x, i + '.' + k, g.items.length)) : html`<p class="soft small">Empty. This heading stays hidden until it has a page.</p>`}</div><div class="bar" style="margin:8px 0 0"><button class="btn sm" data-addp="${i}">Add a page or link</button><button class="btn sm" data-addf="${i}">Add a flyout</button></div></section>`)}
      <p><button class="btn go" id="addg">Add a heading</button></p>${d.hidden.length ? html`<section class="card"><h2>Hidden pages</h2><p class="soft">These still work from search and links.</p><div class="bar">${d.hidden.filter(nameOf).map(p => html`<button class="btn" data-back="${p}">+ ${nameOf(p)}</button>`)}</div></section>` : ''}`);
  }
  const swap = (a, i, j) => { [a[i], a[j]] = [a[j], a[i]]; };
  const defGroup = p => { const n = navPages().find(x => x.page === p); return Math.max(0, d.groups.findIndex(g => n && g.name === n.group)); };
  const hide = i => { if (i.items) i.items.forEach(hide); else if (i.page && navPages().some(n => n.page === i.page)) d.hidden.push(i.page); };
  const mark = o => { if (LAYOUTS[d.name]) d.name = 'My menu'; };
  ed.onchange = e => { const t = e.target.dataset; mark();
    if (t.name !== undefined) { const i = get(t.name), v = e.target.value.trim(); if (i.page) { if (!v || v === nameOf(i.page)) delete i.label; else i.label = v; } else i.label = v || i.label; change(); }
    if (t.g !== undefined) { d.groups[t.g].name = e.target.value.trim(); change(); } if (t.style !== undefined) { d.groups[t.style].style = e.target.value; live(); } };
  ed.onkeydown = e => { if (e.key === 'Enter' && e.target.matches('input')) e.target.blur(); };
  const act = {
    up: s => swap(list(s), idx(s), idx(s) - 1), dn: s => swap(list(s), idx(s), idx(s) + 1), gup: i => swap(d.groups, +i, i - 1), gdn: i => swap(d.groups, +i, +i + 1),
    gx: i => { const [g] = d.groups.splice(+i, 1); if (g.items.length) { d.groups[Math.max(0, i - 1)].items.push(...g.items); P.toast(`Its pages moved to ${d.groups[Math.max(0, i - 1)].name || 'the heading above'}.`); } },
    back: p => { d.hidden = d.hidden.filter(x => x !== p); d.groups[defGroup(p)].items.push({ page: p }); },
    addf: i => { d.groups[i].items.push({ label: 'New flyout', items: [] }); },
  };
  ed.onclick = e => {
    if (e.target.id === 'addg') { d.groups.push({ name: 'New heading', style: 'open', items: [] }); mark(); change(); const x = $$('.gname', ed).pop(); x.focus(); x.select(); return; }
    const b = e.target.closest('button'); if (!b) return; const [k, v] = Object.entries(b.dataset)[0] || []; if (act[k]) { mark(); act[k](v); return change(); }
    if (k === 'more') menu(b, v); if (k === 'addp') addPage(+v);
  };
  function menu(b, s) {
    $$('.ctx').forEach(m => m.remove()); const i = get(s), m = document.createElement('div'), here = at(s).slice(0, -1).join('.'), r = b.getBoundingClientRect(); m.className = 'ctx';
    put(m, html`${i.label && i.page ? html`<button data-k="orig">Use its original name</button>` : ''}${i.items ? html`<button data-k="flat">Turn into plain pages</button>` : at(s).length === 2 ? html`<button data-k="wrap">Start a flyout with this</button>` : ''}<button data-k="hide">${i.url || i.items ? 'Remove' : 'Hide from menu'}</button><p>Move to</p>${places().filter(([p]) => p !== here && !(i.items && p.includes('.'))).map(([p, l]) => html`<button data-to="${p}">${l}</button>`)}`);
    document.body.append(m); m.style.left = Math.max(6, Math.min(r.right - m.offsetWidth, innerWidth - m.offsetWidth - 8)) + 'px'; m.style.top = Math.max(6, Math.min(r.bottom + 4, innerHeight - m.offsetHeight - 8)) + 'px';
    m.onclick = e => { const k = e.target.dataset; if (!k.k && !k.to) return; m.remove(); const L = list(s), n = idx(s); mark();
      if (k.k === 'orig') delete i.label; if (k.k === 'flat') L.splice(n, 1, ...i.items); if (k.k === 'wrap') L.splice(n, 1, { label: 'New flyout', items: [i] }); if (k.k === 'hide') { hide(i); L.splice(n, 1); } if (k.to) { const to = into(k.to); L.splice(n, 1); to.push(i); } change(); };
    setTimeout(() => addEventListener('click', () => m.remove(), { once: true })); $('button', m).focus();
  }
  function addPage(gi) {
    const used = new Set(); each(d, i => i.page && used.add(i.page));
    const opts = [...navPages().map(n => n.page), ...Object.keys(GEAR).filter(allowed), ...reports.map(r => 'p/reports?id=' + r.id), ...Object.values(P.me.tables).flatMap(t => ['t/' + t.name, ...(t.board ? ['b/' + t.name] : [])])].filter((p, i, a) => a.indexOf(p) === i && !used.has(p)), nm = p => { const r = p.startsWith('p/reports?id=') && reports.find(x => 'p/reports?id=' + x.id === p); return r ? 'Report: ' + r.name : nameOf(p); }, L = Object.fromEntries(opts.filter(nm).map(p => [nm(p), p]));
    P.ask('Add to ' + (d.groups[gi].name || 'the menu'), [{ name: 'page', label: 'Page', type: 'select', options: Object.keys(L) }, { name: 'url', label: 'Or a web address', type: 'text', help: 'Starts with https://' }, { name: 'label', label: 'Name in the menu', type: 'text', help: 'Blank keeps the page\'s own name' }], {}, async v => {
      const u = v.url.trim(); if (u && !/^https?:\/\/[^\s"'<>]+$/.test(u)) throw Object.assign(new Error('Web addresses have to start with https://.'), { data: {} }); if (!u && !v.page) throw Object.assign(new Error('Pick a page or enter a web address.'), { data: {} });
      const p = L[v.page], lab = v.label.trim() || (p && p.startsWith('p/reports?id=') ? v.page.replace('Report: ', '') : ''); d.groups[gi].items.push(u ? { url: u, label: v.label.trim() || u.replace(/^https?:\/\//, '') } : { page: p, ...(lab ? { label: lab } : {}) }); if (p) d.hidden = d.hidden.filter(x => x !== p); mark(); change(); P.close(); }, { save: 'Add' });
  }
  // Mouse dragging. On a phone, the arrows and "Move to" do the same.
  let drag = null; const clear = () => $$('.over,.below', ed).forEach(x => x.classList.remove('over', 'below'));
  ed.ondragstart = e => { const r = e.target.closest && e.target.closest('.mrow'); if (!r || e.target.matches('input')) return; drag = r.dataset.spot; e.dataTransfer.effectAllowed = 'move'; e.dataTransfer.setData('text/plain', ''); };
  const spot = e => { const r = e.target.closest('.mrow'), z = e.target.closest('[data-into]'); if (!drag) return null; const it = get(drag); if (r && r.dataset.spot !== drag && !r.dataset.spot.startsWith(drag + '.')) { if (it.items && at(r.dataset.spot).length === 3) return null; const b = r.getBoundingClientRect(); return { el: r, s: r.dataset.spot, after: e.clientY > b.top + b.height / 2 }; } if (!r && z && !(z.dataset.into === drag) && !(it.items && z.dataset.into.includes('.'))) return { el: z, z: z.dataset.into }; return null; };
  ed.ondragover = e => { const t = spot(e); clear(); if (t) { e.preventDefault(); t.el.classList.add(t.after ? 'below' : 'over'); } };
  ed.ondrop = e => { const t = spot(e); clear(); if (!t) return; e.preventDefault(); const from = list(drag), it = get(drag), to = t.s ? list(t.s) : into(t.z), ref = t.s ? get(t.s) : null; from.splice(from.indexOf(it), 1); ref ? to.splice(to.indexOf(ref) + (t.after ? 1 : 0), 0, it) : to.push(it); drag = null; mark(); change(); };
  ed.ondragend = () => { drag = null; clear(); };
  const load = b => { if (!b || !Array.isArray(b.groups) || !b.groups.length) return false; try { d = draft.menu = whole({ ...builtIn(), ...b, groups: b.groups.map(g => ({ name: String(g.name || ''), style: g.style || 'open', items: (g.items || []).filter(i => i && (i.page || i.url || Array.isArray(i.items))) })) }); } catch (e) { return false; } change(); };
  $$('[data-s]', box).forEach(b => b.onclick = () => { d = draft.menu = whole({ ...LAYOUTS[b.dataset.s](), name: b.dataset.s }); change(); }); $$('[data-l]', box).forEach(b => b.onclick = () => load(saved[b.dataset.l].body));
  ['open', 'width', 'space'].forEach(k => $('#' + k, box).onchange = e => { d[k] = e.target.value; mark(); live(); });
  await tools($('#tools', box), 'menu', () => d, load, info); wireDelete(box, info); draw(); box.after = live;
});
})();
