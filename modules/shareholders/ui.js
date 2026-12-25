(function () {
const { html, put, $, api } = PCV, P = PCV;
P.page('shareholders', async (box, params) => {
  const d = await api('/api/shareholders/balances' + (params.get('y') ? '?year=' + params.get('y') : '')), S = k => d.rows.reduce((a, r) => a + r[k], 0);
  put(box, html`<div class="head"><h1>Shareholders</h1><button class="btn" id="py">◀ ${d.year - 1}</button><button class="btn" id="ny">${d.year + 1} ▶</button></div>
    <div class="facts"><div>Shareholders<b>${d.rows.length}</b>${S('shares')} shares</div><div>Prime nights used in ${d.year}<b>${S('prime_used').toLocaleString()}</b>of ${S('prime').toLocaleString()}</div><div>Non-prime nights used<b>${S('nonprime_used').toLocaleString()}</b>of ${S('nonprime').toLocaleString()}</div><div>Set up for online booking<b>${d.rows.filter(r => r.online).length}</b></div></div>
    <div class="bar"><input type="search" id="q" placeholder="Find a shareholder" aria-label="Find a shareholder"><button class="btn" id="csv">Export</button><button class="btn" data-do="print">Print</button></div><div id="g"></div>`);
  const left = (r, a) => html`<b>${r[a + '_left']}</b> <span class="soft">of ${r[a]}</span>`;
  const cols = [{ label: 'Shareholder', get: r => r.name }, { label: 'Account no.', get: r => r.account_no }, { label: 'Shares', num: 1, get: r => r.shares }, { label: 'Prime left', num: 1, get: r => r.prime_left, view: r => left(r, 'prime') }, { label: 'Non-prime left', num: 1, get: r => r.nonprime_left, view: r => left(r, 'nonprime') }, { label: 'Phone', get: r => r.phone }, { label: 'Online', get: r => r.online ? 'Yes' : '' }];
  const g = P.grid($('#g', box), cols, d.rows, { table: 'accounts', empty: 'No active shares yet. Add them under Share register.' });
  $('#q', box).oninput = e => { g.st.q = e.target.value.trim(); g.draw(); };
  $('#csv', box).onclick = () => P.csv('Shareholder nights ' + d.year, cols, g.st.shown);
  $('#py', box).onclick = () => P.go('p/shareholders?y=' + (d.year - 1)); $('#ny', box).onclick = () => P.go('p/shareholders?y=' + (d.year + 1));
});
P.extra('accounts', async (box, r) => {
  const sh = String(r.roles || '').includes('Shareholder'), w = P.T('shares').can_write, bal = sh ? (await api(`/api/shareholders/${r.id}/balance`)).years.filter(b => b.shares) : [];
  put(box, html`<div class="bar">${P.T('reservations') && P.T('reservations').can_write ? html`<button class="btn go" data-do="newres" data-p="${JSON.stringify({ account_id: r.id, account_id__label: r.name, use_free: sh })}">Reserve a site</button>` : ''}${sh && w ? html`<button class="btn" data-do="new" data-t="night_trades" data-p="${JSON.stringify({ account_id: r.id, account_id__label: r.name })}">Trade prime nights</button><button class="btn" id="pin">Set online PIN</button>` : ''}${r.email ? html`<a class="btn" href="mailto:${r.email}">Email</a>` : ''}</div>
    ${bal.length ? html`<div class="facts">${bal.map(b => html`<div>${b.year} prime nights left<b>${b.prime_left}</b>${b.prime_used} used of ${b.prime}</div><div>${b.year} non-prime nights left<b>${b.nonprime_left}</b>${b.nonprime_used} used of ${b.nonprime}</div>`)}</div>` : ''}`);
  const p = $('#pin', box); if (p) p.onclick = () => P.ask('Set online PIN for ' + r.name, [{ name: 'pin', label: 'New PIN', type: 'text', help: '6 to 12 digits. They sign in with account number ' + r.account_no + '.' }], {}, async v => { await api(`/api/shareholders/${r.id}/pin`, v); P.toast('PIN set'); });
});
})();
