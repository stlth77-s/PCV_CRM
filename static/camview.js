/* Sample camera pictures and video, drawn on the spot so each one shows the right plate, RV, camera and time.
   <cam-view mode="still|plate|loop|clip" data='{"plate":..,"at":..,"cam":..,"dir":..,"rv":..,"conf":..}'></cam-view>
   Used only for made-up reads. Real reads use the photo and video links that come with them. */
(function () {
'use strict';
const HIT = 5, LEN = 10, TAU = Math.PI * 2, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), mix = (a, b, t) => a + (b - a) * t;
const seed = s => [...String(s)].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7), rnd = s => () => (s = (s * 1664525 + 1013904223) >>> 0) / 4294967296;
const pad = n => String(n).padStart(2, '0'), stamp = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
const NEAR = 1, CAM = 2.6;
/* A simple pinhole camera: x to the right, y up from the ground, z away from the camera, in meters */
const eye = (W, H) => { const f = W * .92, cx = W * .4, cy = H * .33; return (x, y, z) => { z = Math.max(NEAR, z); return [cx + f * x / z, cy + f * (CAM - y) / z]; }; };
const poly = (c, pts, fill) => { c.beginPath(); pts.forEach((p, i) => i ? c.lineTo(p[0], p[1]) : c.moveTo(p[0], p[1])); c.closePath(); c.fillStyle = fill; c.fill(); };
const shade = (hex, k) => { const n = parseInt(hex.slice(1), 16); return `rgb(${[n >> 16, n >> 8 & 255, n & 255].map(v => Math.round(clamp(v * k, 0, 255))).join()})`; };

/* A box standing on the ground: the end facing the camera, the side facing the camera, and the top if it's lower than the camera */
function box(c, P, x, w, y0, y1, z, L, col) {
  if (z + L <= NEAR + .1) return null; const zn = Math.max(NEAR, z), zf = z + L, l = x - w / 2, r = x + w / 2, sx = l > 0 ? l : r < 0 ? r : null;
  if (sx != null) poly(c, [P(sx, y0, zn), P(sx, y1, zn), P(sx, y1, zf), P(sx, y0, zf)], shade(col, .78));
  if (y1 < CAM) poly(c, [P(l, y1, zn), P(r, y1, zn), P(r, y1, zf), P(l, y1, zf)], shade(col, 1.06));
  if (z > NEAR) poly(c, [P(l, y0, z), P(r, y0, z), P(r, y1, z), P(l, y1, z)], col);
  return { side: (z0, z1, a, b, fill) => { if (sx == null) return; z0 = Math.max(NEAR, z0); if (z1 > z0) poly(c, [P(sx, a, z0), P(sx, b, z0), P(sx, b, z1), P(sx, a, z1)], fill); }, back: (u0, u1, a, b, fill) => z > NEAR && poly(c, [P(l + w * u0, a, z), P(l + w * u1, a, z), P(l + w * u1, b, z), P(l + w * u0, b, z)], fill),
    wheel: (zc, rad = .38) => { if (sx == null || zc - rad < NEAR) return; const ring = k => Array.from({ length: 18 }, (_, i) => P(sx - .02 * Math.sign(sx), rad + Math.sin(i / 18 * TAU) * rad * k, zc + Math.cos(i / 18 * TAU) * rad * k)); poly(c, ring(1.18), '#1b1d1f'); poly(c, ring(1), '#26292b'); poly(c, ring(.52), '#a9adb0'); } };
}
const KIND = { 'Fifth wheel': { L: 9.6, h: 3.75, w: 2.5 }, 'Toy hauler': { L: 9, h: 3.6, w: 2.55 }, Motorhome: { L: 10, h: 3.5, w: 2.5 }, 'Tent trailer': { L: 4, h: 1.55, w: 2.1 }, 'Travel trailer': { L: 7.8, h: 3.15, w: 2.45 } };
const BODY = ['#e9ebe8', '#dcd6c6', '#cfd6d9', '#f1eee4', '#d5d0cc'], BAND = ['#a2502f', '#2f5f78', '#5d7040', '#6a5590', '#94804f', '#2d2f33'], TRUCK = ['#e6e7e6', '#6d7377', '#1f2326', '#a9afb3', '#8d2626', '#27436b'];

function rig(c, P, o, z, dark) {
  const k = seed(o.plate), t = KIND[o.rv] || KIND['Travel trailer'], x = 2.25, body = BODY[k % 5], band = BAND[(k >>> 3) % 6], truck = TRUCK[(k >>> 6) % 6], motor = o.rv === 'Motorhome', tent = o.rv === 'Tent trailer', front = z + t.L + (motor ? 0 : o.rv === 'Fifth wheel' ? 5 : 7);
  if (front < NEAR) return null;
  const s = Math.max(NEAR, z); poly(c, [P(x - t.w / 2 - .25, 0, s), P(x + t.w / 2 + .5, 0, s), P(x + t.w / 2 + .5, 0, front), P(x - t.w / 2 - .25, 0, front)], 'rgba(10,14,16,.42)');
  if (!motor) { const tz = z + t.L + (o.rv === 'Fifth wheel' ? -1 : 1.2), b = box(c, P, x, 2, .45, 1.25, tz, 5.9, truck); if (b) { const cab = box(c, P, x, 1.85, 1.25, 1.95, tz + 2, 2.6, truck); if (cab) { cab.side(tz + 2.2, tz + 3.2, 1.35, 1.82, '#20282d'); cab.side(tz + 3.4, tz + 4.4, 1.35, 1.82, '#20282d'); cab.back(.12, .88, 1.35, 1.85, '#20282d'); } b.back(.02, .1, .8, 1.15, '#c5272b'); b.back(.9, .98, .8, 1.15, '#c5272b'); b.wheel(tz + 1.3, .42); b.wheel(tz + 4.8, .42); } }
  const b = box(c, P, x, t.w, .55, t.h, z, t.L, body); if (!b) return null;
  b.side(z, z + t.L, 1.05, 1.32, band); b.side(z, z + t.L, 1.4, 1.46, band); if (!tent) { b.side(z + 1, z + 2.5, 1.75, 2.5, '#27333a'); b.side(z + t.L * .42, z + t.L * .42 + .75, .7, 2.55, shade(body, .62)); b.side(z + t.L * .62, z + t.L * .62 + 1.7, 1.75, 2.5, '#27333a'); }
  const mid = z + t.L * (motor ? .2 : .42); b.wheel(mid); if (!tent && !motor) b.wheel(mid + .9); if (motor) { b.wheel(z + t.L - 1.6); b.side(z + t.L - 1.3, z + t.L - .2, 1.6, 2.7, '#1f2a30'); }
  b.back(0, 1, 1.05, 1.32, band); b.back(0, 1, 1.4, 1.46, band); b.back(0, 1, .5, .62, '#2a2d2f');
  if (!tent) { b.back(.26, .74, 1.85, 2.55, '#27333a'); b.back(.28, .5, 2.05, 2.52, dark ? '#33424b' : '#4d626d'); if (o.rv !== 'Toy hauler') b.back(.84, .9, .8, t.h - .3, '#8e9396'); else b.back(.06, .065, .62, t.h - .4, '#777'); b.back(.1, .16, t.h - .16, t.h - .08, '#c5272b'); b.back(.84, .9, t.h - .16, t.h - .08, '#c5272b'); }
  b.back(.03, .1, .72, 1, dark ? '#ff3b36' : '#c5272b'); b.back(.9, .97, .72, 1, dark ? '#ff3b36' : '#c5272b');
  if (z <= NEAR) return null;
  // The plate is drawn a little larger than life so it can be read
  const a = P(x - .37, 1.02, z), d = P(x + .37, .64, z), w = d[0] - a[0], h = d[1] - a[1]; plate(c, a[0], a[1], w, h, o.plate); return { x: a[0], y: a[1], w, h, z, lights: [P(x - t.w * .435, .86, z), P(x + t.w * .435, .86, z)], front };
}
function plate(c, x, y, w, h, n) { c.fillStyle = '#fbfbf7'; c.fillRect(x, y, w, h); c.strokeStyle = '#7d8790'; c.lineWidth = Math.max(.5, w * .02); c.strokeRect(x, y, w, h); c.fillStyle = '#1b3b78'; c.textAlign = 'center'; c.textBaseline = 'middle'; if (w > 60) { c.font = `600 ${h * .17}px system-ui,sans-serif`; c.fillText('SAMPLE', x + w / 2, y + h * .16); } c.font = `800 ${Math.min(h * .6, w * .215)}px ui-monospace,Menlo,Consolas,monospace`; c.fillText(n, x + w / 2, y + h * (w > 60 ? .59 : .55)); }

/* What doesn't move at each camera: sky, hills, road, fence, parked RVs or street */
const sets = new Map();
const light = h => h < 5.5 || h >= 19.5 ? 'night' : h < 7.5 || h >= 17 ? 'low' : 'day';
function backdrop(W, H, o, h) {
  const lt = light(h), key = [W, H, o.cam, o.dir, lt].join('|'); if (sets.has(key)) return sets.get(key); if (sets.size > 90) sets.clear();
  const cv = document.createElement('canvas'); cv.width = W; cv.height = H; const c = cv.getContext('2d'), P = eye(W, H), R = rnd(seed(o.cam)), hz = P(0, CAM, 100)[1];
  const g = c.createLinearGradient(0, 0, 0, hz); (lt === 'low' ? [['0', '#8fa9bd'], ['.6', '#e3c7a0'], ['1', '#f3d6ab']] : [['0', '#86aecb'], ['1', '#dbe6e8']]).forEach(s => g.addColorStop(+s[0], s[1])); c.fillStyle = g; c.fillRect(0, 0, W, hz + 2);
  for (const [a, col] of [[.11, lt === 'low' ? '#a9998a' : '#a3b3ae'], [.055, lt === 'low' ? '#7f7a62' : '#7e9279']]) { c.beginPath(); c.moveTo(0, hz + 2); const q = R() * 9; for (let x = 0; x <= W; x += W / 40) c.lineTo(x, hz - H * a * (.55 + .45 * Math.sin(x / W * 7 + q) * Math.sin(x / W * 3.1 + q * 2))); c.lineTo(W, hz + 2); c.fillStyle = col; c.fill(); }
  const dirt = o.dir === 'Seen' ? '#86995f' : o.dir === 'Leaving' ? '#a59b83' : '#a8a08c'; c.fillStyle = dirt; c.fillRect(0, hz, W, H - hz);
  for (let i = 0; i < 420; i++) { const z = 1.6 + R() * R() * 45, p = P((R() - .45) * z * 1.6, 0, z); c.fillStyle = R() < .5 ? 'rgba(255,255,255,.10)' : 'rgba(30,30,20,.12)'; c.fillRect(p[0], p[1], 34 / z, 12 / z); }
  poly(c, [P(-.4, 0, NEAR), P(5.2, 0, NEAR), P(5.2, 0, 170), P(-.4, 0, 170)], '#6b6d6b'); poly(c, [P(-.32, 0, NEAR), P(-.2, 0, NEAR), P(-.2, 0, 170), P(-.32, 0, 170)], 'rgba(255,255,255,.5)'); for (const s of [1, 2]) poly(c, [P(1.05 + s * .75, 0, NEAR), P(1.5 + s * .75, 0, NEAR), P(1.5 + s * .75, 0, 90), P(1.05 + s * .75, 0, 90)], 'rgba(20,20,20,.1)');
  const tree = (x, z, palm) => { const s = P(x, 0, z), t = P(x, palm ? 7.5 : 5.2, z), w = (s[1] - t[1]) * .03; c.fillStyle = '#5e4c38'; c.fillRect(s[0] - w, t[1], w * 2, s[1] - t[1]); const r = (s[1] - t[1]) * (palm ? .3 : .36); if (palm) { c.strokeStyle = '#4b6b38'; c.lineWidth = Math.max(1, r * .16); for (let i = 0; i < 9; i++) { const a = Math.PI + i / 8 * Math.PI; c.beginPath(); c.moveTo(t[0], t[1]); c.quadraticCurveTo(t[0] + Math.cos(a) * r * .7, t[1] + Math.sin(a) * r * .8, t[0] + Math.cos(a) * r * 1.15, t[1] + Math.sin(a) * r * .3 + r * .35); c.stroke(); } } else for (let i = 0; i < 9; i++) { c.beginPath(); c.arc(t[0] + (R() - .5) * r * 1.5, t[1] + (R() - .3) * r * 1.2, r * (.4 + R() * .3), 0, TAU); c.fillStyle = shade('#58703f', .8 + R() * .4); c.fill(); } };
  const park = (x, z) => { const k = KIND[['Travel trailer', 'Fifth wheel', 'Motorhome', 'Travel trailer'][R() * 4 | 0]], col = BODY[R() * 5 | 0], b = box(c, P, x, k.w, .5, k.h, z, k.L, col), n = BAND[R() * 6 | 0]; if (b) { b.side(z, z + k.L, 1.05, 1.32, n); b.back(0, 1, 1.05, 1.32, n); b.back(.26, .74, 1.85, 2.5, '#33414a'); b.wheel(z + k.L * .45); } };
  if (o.dir === 'Arriving') { for (let z = 62; z >= 15; z -= 11.5) for (const x of [-15.5, -12, -8.5, -5, 9, 12.5, 16, 19.5, 23]) if (R() < .86) park(x, z + R()); }
  else if (o.dir === 'Leaving') { for (let i = 0; i < 9; i++) tree(-32 + i * 9 + R() * 3, 66 + R() * 14); poly(c, [P(-90, 0, 50), P(90, 0, 50), P(90, 0, 40), P(-90, 0, 40)], '#5f6160'); poly(c, [P(-90, 0, 45.4), P(90, 0, 45.4), P(90, 0, 45), P(-90, 0, 45)], '#d8b949'); for (const [x, z, col] of [[-17, 58, '#c9b79a'], [16, 60, '#b9a48d'], [27, 57, '#c7c4b8']]) { box(c, P, x, 9, 0, 3.6, z, 7, col); poly(c, [P(x - 5, 3.6, z), P(x + 5, 3.6, z), P(x, 5.8, z)], '#7a4c3a'); } tree(-9, 30); tree(10.5, 33); }
  else { for (let i = 5; i >= 0; i--) { tree(-3.4 - (i % 2), 13 + i * 9, true); tree(7.6 + (i % 2), 14 + i * 9, true); } box(c, P, 9.5, 5, 0, 3.1, 24, 7, '#cf8a55'); poly(c, [P(6.4, 3.1, 24), P(12.6, 3.1, 24), P(9.5, 5, 24)], '#a4522f'); park(-9, 30); park(-12.5, 41); tree(-6, 11, true); }
  if (o.dir !== 'Seen') { // chain-link fence with the gate opening
    for (const [a, b] of [[-14, -.7], [5.5, 18]]) { c.strokeStyle = 'rgba(92,102,106,.42)'; c.lineWidth = 1; for (let x = a; x < b; x += .32) { const p = P(x, 0, 11), q = P(x + .9, 2, 11), r = P(x + .9, 0, 11), s = P(x, 2, 11); c.beginPath(); c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); c.moveTo(r[0], r[1]); c.lineTo(s[0], s[1]); c.stroke(); } c.strokeStyle = '#7e888c'; c.lineWidth = Math.max(1.5, W / 260); for (let x = a === -14 ? b : a; x >= -14 && x <= 18; x += a === -14 ? -2.6 : 2.6) { const p = P(x, 0, 11), q = P(x, 2.15, 11); c.beginPath(); c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); c.stroke(); } const p = P(a, 2.05, 11), q = P(b, 2.05, 11); c.beginPath(); c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); c.stroke(); }
  }
  if (lt === 'low') { c.fillStyle = 'rgba(255,170,90,.10)'; c.fillRect(0, 0, W, H); } const v = c.createRadialGradient(W / 2, H / 2, H * .4, W / 2, H / 2, W * .72); v.addColorStop(0, 'rgba(0,0,0,0)'); v.addColorStop(1, 'rgba(0,0,0,.32)'); c.fillStyle = v; c.fillRect(0, 0, W, H);
  sets.set(key, cv); return cv;
}
let grain; const noise = () => { if (!grain) { grain = document.createElement('canvas'); grain.width = grain.height = 128; const c = grain.getContext('2d'), d = c.createImageData(128, 128); for (let i = 0; i < d.data.length; i += 4) { const v = Math.random() * 255; d.data[i] = d.data[i + 1] = d.data[i + 2] = v; d.data[i + 3] = 22; } c.putImageData(d, 0, 0); } return grain; };
/* Where the back of the RV is at each moment: rolls past the camera, slows for the plate, then drives on */
const place = t => t < .3 ? -40 : t < 4.4 ? -17 + 24.6 * (1 - (1 - (t - .3) / 4.1) ** 2) : t < 5.8 ? 7.6 + (t - 4.4) * .8 : 8.72 + (t - 5.8) * .8 + 2.7 * (t - 5.8) ** 2;

function frame(c, W, H, o, t, clock, live) {
  const hr = +o.at.slice(11, 13) + o.at.slice(14, 16) / 60, h = clock && live ? clock.getHours() : hr, dark = light(h) === 'night', P = eye(W, H); c.save(); c.drawImage(backdrop(W, H, o, h), 0, 0);
  if (o.dir === 'Leaving') { const cy = (t * 9 + seed(o.plate) % 60) % 120 - 60; box(c, P, cy, 4.3, .3, 1.35, 43, 1.8, TRUCK[seed(o.cam) % 6]); }
  const gap = o.dir !== 'Seen' ? clamp((t - .1) / 1.1, 0, 1) * (1 - clamp((t - 8.7) / 1.2, 0, 1)) : 1, z = o.plate ? place(t) : -40, gate = () => { if (o.dir === 'Seen' || gap >= 1) return; const a = mix(-.7, 5.5, gap), b = a + 6.2; c.strokeStyle = 'rgba(120,130,134,.75)'; c.lineWidth = Math.max(1, W / 420); for (let x = a; x <= Math.min(b, 18); x += .4) { const p = P(x, .15, 11), q = P(x, 2, 11); c.beginPath(); c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); c.stroke(); } for (const y of [.15, 2]) { const p = P(a, y, 11), q = P(b, y, 11); c.beginPath(); c.moveTo(p[0], p[1]); c.lineTo(q[0], q[1]); c.stroke(); } };
  let v = null; if (z > 11) { v = rig(c, P, o, z, dark); gate(); } else { gate(); if (o.plate) v = rig(c, P, o, z, dark); }
  if (dark) {
    c.fillStyle = 'rgba(6,11,22,.7)'; c.fillRect(0, 0, W, H); c.globalCompositeOperation = 'lighter'; const glow = (x, y, r, col) => { const g = c.createRadialGradient(x, y, 0, x, y, r); g.addColorStop(0, col); g.addColorStop(1, 'rgba(0,0,0,0)'); c.fillStyle = g; c.fillRect(x - r, y - r, r * 2, r * 2); };
    const lamp = P(6.2, 4.6, 12), pool = P(2.4, .5, 9); glow(pool[0], pool[1], W * .42, 'rgba(150,140,110,.36)'); glow(lamp[0], lamp[1], W * .07, 'rgba(255,240,200,.9)');
    if (v) { for (const l of v.lights) glow(l[0], l[1], Math.max(6, W * .55 / v.z), 'rgba(255,50,40,.6)'); const hl = P(2.25, .3, v.front + 5); if (v.front < 70) glow(hl[0], hl[1], W * 2.4 / v.front + 14, 'rgba(255,245,210,.34)'); }
    c.globalCompositeOperation = 'source-over'; if (v && v.z < 26) plate(c, v.x, v.y, v.w, v.h, o.plate);
  }
  const n = noise(); c.globalAlpha = .55; const ox = Math.random() * 128 | 0, oy = Math.random() * 128 | 0; for (let y = -oy; y < H; y += 128) for (let x = -ox; x < W; x += 128) c.drawImage(n, x, y); c.globalAlpha = 1;
  const s = W / 640, F = (px, w = 600) => `${w} ${px * s}px ui-monospace,Menlo,Consolas,monospace`; c.textBaseline = 'middle';
  if (v && t >= HIT - .5 && v.z < 24) { const q = 6 * s; c.strokeStyle = '#ffd24a'; c.lineWidth = 2.5 * s; c.strokeRect(v.x - q, v.y - q, v.w + q * 2, v.h + q * 2); if (t >= HIT - .2) { c.font = F(15, 700); c.textAlign = 'left'; const m = `${o.plate}${o.conf ? '  ' + o.conf + '%' : ''}`, w = c.measureText(m).width + 12 * s, x = Math.min(v.x - q, W - w - 4 * s); c.fillStyle = '#ffd24a'; c.fillRect(x, v.y + v.h + q, w, 22 * s); c.fillStyle = '#15191c'; c.fillText(m, x + 6 * s, v.y + v.h + q + 11.5 * s); } }
  if (o.plate && t >= HIT - .2 && t < 9.4) { const w = 176 * s, hh = 84 * s, x = 12 * s, y = H - hh - 12 * s; c.fillStyle = '#0b0f12'; c.fillRect(x - 3 * s, y - 3 * s, w + 6 * s, hh + 6 * s); plate(c, x, y, w, hh, o.plate); }
  c.fillStyle = 'rgba(0,0,0,.6)'; c.fillRect(0, 0, W, 28 * s); c.font = F(15); c.textAlign = 'left'; c.fillStyle = '#fff'; c.fillText(o.cam, 10 * s, 14.5 * s, W * .5); c.textAlign = 'right'; c.fillText(stamp(clock || new Date(new Date(o.at.replace(' ', 'T')).getTime() + (t - HIT) * 1000)), W - 10 * s, 14.5 * s);
  c.font = F(14, 700); const tag = live ? 'SAMPLE LOOP' : 'SAMPLE', tw = c.measureText(tag).width + 14 * s; c.fillStyle = '#ffd24a'; c.fillRect(W - tw - 10 * s, H - 32 * s, tw, 22 * s); c.fillStyle = '#15191c'; c.fillText(tag, W - 17 * s, H - 20.5 * s); if (live) { c.fillStyle = Math.floor(t) % 2 ? '#ff4b45' : '#8d2c2a'; c.beginPath(); c.arc(W - tw - 22 * s, H - 21 * s, 5 * s, 0, TAU); c.fill(); }
  c.restore();
}
/* The close-up the plate reader would keep */
function closeup(c, W, H, o) {
  const k = seed(o.plate), body = BODY[k % 5], dark = light(+o.at.slice(11, 13) + o.at.slice(14, 16) / 60) === 'night'; const g = c.createLinearGradient(0, 0, 0, H); g.addColorStop(0, shade(body, dark ? .34 : .98)); g.addColorStop(1, shade(body, dark ? .2 : .78)); c.fillStyle = g; c.fillRect(0, 0, W, H); c.fillStyle = shade(BAND[(k >>> 3) % 6], dark ? .4 : 1); c.fillRect(0, H * .13, W, H * .09); c.fillStyle = '#23272a'; c.fillRect(0, H * .88, W, H * .12); c.fillStyle = dark ? '#ff3b36' : '#b9262a'; c.fillRect(W * .03, H * .36, W * .08, H * .34); c.fillRect(W * .89, H * .36, W * .08, H * .34);
  c.save(); c.translate(W / 2, H * .55); c.rotate(((k >>> 9) % 5 - 2) * .008); c.fillStyle = 'rgba(0,0,0,.35)'; c.fillRect(-W * .31, -H * .245, W * .63, H * .52); plate(c, -W * .315, -H * .265, W * .63, H * .52, o.plate); c.restore(); const n = noise(); c.globalAlpha = .7; for (let y = 0; y < H; y += 128) for (let x = 0; x < W; x += 128) c.drawImage(n, x, y); c.globalAlpha = 1;
}

const near = new IntersectionObserver(es => es.forEach(e => { e.target.seen = e.isIntersecting; if (e.isIntersecting && e.target.wake) e.target.wake(); }), { rootMargin: '80px' }), calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
class CamView extends HTMLElement {
  connectedCallback() {
    if (this.cv) { near.observe(this); return; } const o = this.o = JSON.parse(this.getAttribute('data')), m = this.getAttribute('mode') || 'still', big = m === 'clip' || this.hasAttribute('big'), W = this.W = big ? 960 : 480, H = this.H = m === 'plate' ? W / 2 : W * 9 / 16;
    const cv = this.cv = document.createElement('canvas'); cv.width = W; cv.height = H; cv.setAttribute('role', 'img'); cv.setAttribute('aria-label', m === 'loop' ? `Sample video loop from ${o.cam}` : m === 'plate' ? `Sample photo of plate ${o.plate}` : `Sample ${m === 'clip' ? 'video' : 'photo'} of plate ${o.plate}, ${o.cam}, ${o.at}`); this.append(cv); this.c = cv.getContext('2d');
    if (m === 'still' || m === 'plate') { let done; this.wake = () => { if (done) return; done = true; m === 'still' ? frame(this.c, W, H, o, HIT) : closeup(this.c, W, H, o); }; near.observe(this); }
    if (m === 'loop') this.loop(o); if (m === 'clip') this.clip(o);
  }
  disconnectedCallback() { near.unobserve(this); this.seen = false; this.playing = false; cancelAnimationFrame(this.raf); this.raf = 0; }
  /* The RVs last seen at this camera go by one after another, with a quiet moment between them */
  loop(o) {
    const list = o.list && o.list.length ? o.list : [{ plate: '' }], each = LEN + 2, t0 = performance.now() - (seed(o.cam) % 90) * 100; let last = 0, still = calm();
    const draw = now => { const t = ((now - t0) / 1000) % (each * list.length), i = Math.floor(t / each), n = list[i]; frame(this.c, this.W, this.H, { ...o, at: n.at || o.at, plate: n.plate, rv: n.rv, conf: n.conf }, still ? HIT : t - i * each, new Date(), true); };
    const tick = now => { if (!this.seen || document.hidden || !this.isConnected) { this.raf = 0; return; } if (now - last > (this.W > 500 ? 40 : 80)) { last = now; draw(now); } this.raf = requestAnimationFrame(tick); };
    this.wake = () => { if (still) return draw(performance.now()); if (!this.raf) this.raf = requestAnimationFrame(tick); }; near.observe(this); this.vis = () => { if (!document.hidden && this.seen) this.wake(); }; document.addEventListener('visibilitychange', this.vis);
  }
  /* Ten seconds with play, pause and a slider, like any video */
  clip(o) {
    const bar = document.createElement('div'); bar.className = 'cambar'; bar.innerHTML = '<button type="button" class="btn" data-p>Pause</button><input type="range" min="0" max="10" step="0.05" value="0" aria-label="Position in the video"><span>0:00 / 0:10</span><button type="button" class="btn" data-s>Save video</button>'; this.append(bar);
    const [b, r, l, s] = bar.children; let t = 0, prev = 0; this.playing = !calm();
    const show = () => { frame(this.c, this.W, this.H, o, t); r.value = t; l.textContent = `0:${pad(Math.floor(t))} / 0:10`; b.textContent = this.playing ? 'Pause' : t >= LEN ? 'Play again' : 'Play'; };
    const tick = now => { if (!this.playing) { this.raf = 0; return; } if (prev) t = Math.min(LEN, t + Math.min(.25, (now - prev) / 1000)); prev = now; if (t >= LEN) { this.playing = false; if (this.ended) this.ended(); } show(); this.raf = this.playing ? requestAnimationFrame(tick) : 0; };
    const play = () => { if (t >= LEN) t = 0; this.playing = true; prev = 0; if (!this.raf) this.raf = requestAnimationFrame(tick); };
    b.onclick = () => { if (this.playing) { this.playing = false; show(); } else play(); }; this.cv.onclick = b.onclick; r.oninput = () => { this.playing = false; t = +r.value; show(); };
    const type = window.MediaRecorder && this.cv.captureStream && ['video/mp4;codecs=avc1.42E01E', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'].find(x => MediaRecorder.isTypeSupported(x)); if (!type) s.remove();
    s.onclick = () => { s.disabled = b.disabled = r.disabled = true; s.textContent = 'Saving, 10 seconds…'; const rec = new MediaRecorder(this.cv.captureStream(24), { mimeType: type, videoBitsPerSecond: 3e6 }), got = []; rec.ondataavailable = e => e.data.size && got.push(e.data);
      rec.onstop = () => { this.ended = null; s.disabled = b.disabled = r.disabled = false; s.textContent = 'Save video'; if (!this.isConnected) return; const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob(got, { type: type.split(';')[0] })); a.download = `Sample ${o.plate} ${o.at.replace(/:/g, '-')}.${type.includes('mp4') ? 'mp4' : 'webm'}`; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 9000); }; this.ended = () => setTimeout(() => rec.state !== 'inactive' && rec.stop(), 150); t = 0; show(); rec.start(); play(); };
    show(); if (this.playing) play();
  }
}
customElements.define('cam-view', CamView);
})();
