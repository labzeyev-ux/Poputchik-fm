// Deterministic scene player: setScene(spec, ctx) builds the DOM once, seek(t) draws frame t (seconds).
// No CSS animations or timers — every frame is a pure function of t, so headless capture is exact.
'use strict';
const W = 1920, H = 1080;
const $ = (s) => document.querySelector(s);
const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const lerp = (a, b, k) => a + (b - a) * k;
const easeOut = (k) => 1 - Math.pow(1 - clamp(k), 3);
const easeIO = (k) => { k = clamp(k); return k < .5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2; };
const prog = (t, start, dur) => clamp((t - start) / dur);
const el = (tag, cls, html, style) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; if (style) e.style.cssText = style; return e; };
const esc = (s) => String(s ?? '').replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
const fmt = (n, d = 0) => Number(n).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
const tc = (s) => { s = Math.max(0, Math.floor(s)); return [s / 3600, (s / 60) % 60, s % 60].map((x) => String(Math.floor(x)).padStart(2, '0')).join(':'); };

const SCENES = {};      // type -> (root, spec, ctx) => update(t, dur) | Promise<update>
let current = { update: () => {}, dur: 1, t0: 0 };

function loadImage(src) {
  return new Promise((res) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => res(null); i.src = src; });
}
// Mean luminance (0..1) of an image region given in 0..1 image fractions.
function luminance(img, fx, fy, fw, fh) {
  try {
    const c = document.createElement('canvas'); c.width = 32; c.height = 32;
    const g = c.getContext('2d');
    g.drawImage(img, fx * img.naturalWidth, fy * img.naturalHeight, Math.max(1, fw * img.naturalWidth), Math.max(1, fh * img.naturalHeight), 0, 0, 32, 32);
    const d = g.getImageData(0, 0, 32, 32).data; let s = 0;
    for (let i = 0; i < d.length; i += 4) s += .2126 * d[i] + .7152 * d[i + 1] + .0722 * d[i + 2];
    return s / (d.length / 4) / 255;
  } catch (e) { return .5; }
}
// Push boxes apart vertically so no two labels overlap. items: [{y, h}] (mutated), within [top, bottom].
function declutter(items, top, bottom, gap = 14) {
  items.sort((a, b) => a.y - b.y);
  for (let pass = 0; pass < 40; pass++) {
    let moved = false;
    for (let i = 1; i < items.length; i++) {
      const over = items[i - 1].y + items[i - 1].h + gap - items[i].y;
      if (over > 0) { items[i - 1].y -= over / 2; items[i].y += over / 2; moved = true; }
    }
    for (const it of items) it.y = clamp(it.y, top, bottom - it.h);
    if (!moved) break;
  }
  return items;
}

// ── title / beat card ───────────────────────────────────────────────────────────
SCENES.title = (root, s) => {
  const main = String(s.main || '');
  const size = s.size || Math.min(132, Math.floor(1560 / Math.max(6, main.length)));   // each letter takes about 1em with its spacing
  const wrap = el('div', 'layer');
  const kick = el('div', 'center light', esc(s.kicker), 'top:318px;font-size:20px;letter-spacing:.6em;color:rgba(255,255,255,.6)');
  const line = el('div', 'center thin', '', `top:${430 - size / 2}px;font-size:${size}px;line-height:1`);
  const letters = [...main].map((ch) => { const sp = el('span', '', ch === ' ' ? '&nbsp;' : esc(ch), 'display:inline-block;letter-spacing:0;margin:0 .19em'); line.appendChild(sp); return sp; });
  const refl = el('div', 'center thin mirror', '', `top:${430 + size / 2 + 6}px;font-size:${size}px;line-height:1`);
  refl.innerHTML = line.innerHTML;
  const hair = el('div', 'hair', '', 'top:560px;left:960px;width:0;height:1px');
  const sub = el('div', 'center light', esc(s.sub), 'top:596px;font-size:22px;letter-spacing:.42em;color:rgba(255,255,255,.78)');
  const yl = el('div', 'thin', esc(s.left), 'position:absolute;right:1000px;top:660px;font-size:64px;letter-spacing:.14em;text-align:right');
  const yr = el('div', 'thin', esc(s.right), 'position:absolute;left:1000px;top:660px;font-size:64px;letter-spacing:.14em');
  const ydiv = el('div', 'hair', '', 'left:960px;top:668px;width:1px;height:0');
  wrap.append(kick, line, refl, hair, sub, yl, yr, ydiv); root.appendChild(wrap);
  const rl = [...refl.children];
  return (t) => {
    kick.style.opacity = easeOut(prog(t, .1, .8)) * .9;
    letters.forEach((sp, i) => {
      const k = easeOut(prog(t, .25 + i * .045, .9));
      sp.style.opacity = k; sp.style.transform = `translateY(${(1 - k) * 22}px)`;
      rl[i].style.opacity = k;
    });
    const hk = easeIO(prog(t, .7, 1.1)); hair.style.width = 620 * hk + 'px'; hair.style.left = 960 - 310 * hk + 'px';
    sub.style.opacity = easeOut(prog(t, 1.2, .9));
    const yk = easeOut(prog(t, 1.6, .9));
    yl.style.opacity = yr.style.opacity = s.left || s.right ? yk : 0;
    yl.style.transform = `translateX(${-(1 - yk) * 30}px)`; yr.style.transform = `translateX(${(1 - yk) * 30}px)`;
    ydiv.style.height = (s.left && s.right ? 62 * easeIO(prog(t, 1.5, .8)) : 0) + 'px';
    wrap.style.transform = `scale(${1 + t * .004})`;
  };
};

// ── vertical split-screen with a 1px divider ────────────────────────────────────
SCENES.split = async (root, s) => {
  const mk = async (side, p) => {
    const pane = el('div', 'pane', '', side === 'L' ? 'left:0;width:960px' : 'left:960px;width:960px');
    const img = p.image ? await loadImage(p.image) : null;
    let lum = 0;
    if (img) { img.className = ''; pane.appendChild(img); lum = luminance(img, .1, .7, .8, .25); }
    else pane.appendChild(el('div', 'thin', esc(p.big), `position:absolute;left:0;right:0;top:330px;text-align:center;font-size:${p.bigSize || 150}px;letter-spacing:.06em`));
    // caption plate darkens only as much as the picture behind it is bright
    const cap = el('div', '', '', `position:absolute;left:0;right:0;bottom:0;padding:150px 0 150px;text-align:center;background:linear-gradient(to top, rgba(2,3,6,${img ? clamp(.35 + lum * 1.1, 0, .92) : 0}), transparent)`);
    cap.append(el('div', 'light', esc(p.label), 'font-size:34px;letter-spacing:.42em;margin-right:-.42em'),
               el('div', 'light', esc(p.sub), 'font-size:17px;letter-spacing:.34em;margin-top:18px;color:rgba(255,255,255,.66)'));
    pane.appendChild(cap); root.appendChild(pane);
    return { pane, cap, media: pane.firstChild };
  };
  const L = await mk('L', s.left || {}), R = await mk('R', s.right || {});
  const div = el('div', 'hair', '', 'left:959.5px;width:1px;top:540px;height:0;background:#fff'); root.appendChild(div);
  return (t) => {
    const k = easeIO(prog(t, .2, 1.1)); div.style.height = H * k + 'px'; div.style.top = 540 - 540 * k + 'px';
    const a = easeOut(prog(t, .6, 1.0)), b = easeOut(prog(t, 1.1, 1.0));
    L.pane.style.opacity = a; R.pane.style.opacity = b;
    L.media.style.transform = `translateX(${-(1 - a) * 40}px) scale(${1.02 + t * .004})`;
    R.media.style.transform = `translateX(${(1 - b) * 40}px) scale(${1.02 + t * .004})`;
    L.cap.style.opacity = easeOut(prog(t, 1.3, .8)); R.cap.style.opacity = easeOut(prog(t, 1.8, .8));
  };
};

// ── hero render with leader-line callouts (labels sit on contrast-aware plates) ─
SCENES.hero = async (root, s) => {
  const box = el('div', 'layer', '', 'transform-origin:50% 50%');
  const img = await loadImage(s.image);
  if (img) { img.className = 'heroimg'; box.appendChild(img); }
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); box.appendChild(svg);
  root.appendChild(box);
  const cover = img ? Math.max(W / img.naturalWidth, H / img.naturalHeight) : 1;
  const ox = img ? (W - img.naturalWidth * cover) / 2 : 0, oy = img ? (H - img.naturalHeight * cover) / 2 : 0;
  const pt = (c) => ({ x: ox + c.x * (img ? img.naturalWidth * cover : W), y: oy + c.y * (img ? img.naturalHeight * cover : H) });
  const cols = { left: [], right: [] };
  for (const c of s.callouts || []) {
    const p = pt(c), side = c.side || (c.x < .5 ? 'left' : 'right');
    const plate = el('div', 'plate', `<div class="k">${esc(c.label)}</div><div class="v">${esc(c.value)}</div>`);
    box.appendChild(plate);
    cols[side].push({ c, p, side, plate, h: plate.offsetHeight, w: plate.offsetWidth, y: p.y - plate.offsetHeight / 2 });
  }
  const items = [];
  for (const side of ['left', 'right']) {
    declutter(cols[side], 120, H - 130);
    for (const it of cols[side]) {
      it.x = side === 'left' ? 72 : W - 72 - it.w;
      it.plate.style.left = it.x + 'px'; it.plate.style.top = it.y + 'px';
      const lum = img ? luminance(img, (it.x - ox) / (img.naturalWidth * cover), (it.y - oy) / (img.naturalHeight * cover), it.w / (img.naturalWidth * cover), it.h / (img.naturalHeight * cover)) : 0;
      it.plate.style.background = `rgba(2,3,6,${clamp(.18 + lum * 1.3, .18, .9).toFixed(2)})`;
      it.plate.style.borderLeft = side === 'left' ? '1px solid #e0352b' : ''; it.plate.style.borderRight = side === 'right' ? '1px solid #e0352b' : '';
      const ex = side === 'left' ? it.x + it.w : it.x, ey = it.y + it.h / 2;
      const mx = side === 'left' ? Math.max(ex + 40, it.p.x - 90) : Math.min(ex - 40, it.p.x + 90);
      const path = document.createElementNS(svg.namespaceURI, 'polyline');
      path.setAttribute('points', `${it.p.x},${it.p.y} ${mx},${ey} ${ex},${ey}`);
      path.setAttribute('fill', 'none'); path.setAttribute('stroke', '#fff'); path.setAttribute('stroke-width', '1.25');
      // dark casing keeps the 1px leader readable over bright metal
      const casing = path.cloneNode(); casing.setAttribute('stroke', 'rgba(2,3,6,.55)'); casing.setAttribute('stroke-width', '4');
      const dot = document.createElementNS(svg.namespaceURI, 'circle');
      dot.setAttribute('cx', it.p.x); dot.setAttribute('cy', it.p.y); dot.setAttribute('fill', '#e0352b'); dot.setAttribute('stroke', '#fff'); dot.setAttribute('stroke-width', '1.5');
      svg.append(casing, path, dot);
      it.len = path.getTotalLength(); it.path = path; it.casing = casing; it.dot = dot;
      for (const p of [path, casing]) p.setAttribute('stroke-dasharray', it.len);
      items.push(it);
    }
  }
  const cap = el('div', 'center light', esc(s.caption), 'bottom:112px;font-size:20px;letter-spacing:.42em;color:rgba(255,255,255,.8);text-shadow:0 0 18px #020306, 0 0 6px #020306');
  root.appendChild(cap);
  const kb = s.kenburns || { from: [1.0, 0, 0], to: [1.07, -12, -6] };
  return (t, dur) => {
    const k = t / dur, sc = lerp(kb.from[0], kb.to[0], k);
    box.style.transform = `translate(${lerp(kb.from[1], kb.to[1], k)}px, ${lerp(kb.from[2], kb.to[2], k)}px) scale(${sc})`;
    items.forEach((it, i) => {
      const st = it.c.at ?? 1.0 + i * .7, a = easeIO(prog(t, st, .9));
      it.dot.setAttribute('r', 6 * easeOut(prog(t, st - .15, .4)));
      it.path.setAttribute('stroke-dashoffset', it.len * (1 - a)); it.casing.setAttribute('stroke-dashoffset', it.len * (1 - a));
      const b = easeOut(prog(t, st + .6, .6)); it.plate.style.opacity = b;
      it.plate.style.transform = `translateX(${(it.side === 'left' ? -1 : 1) * (1 - b) * 16}px)`;
    });
    cap.style.opacity = easeOut(prog(t, .6, 1));
  };
};

// ── spec table with counting numbers ────────────────────────────────────────────
SCENES.specs = async (root, s) => {
  const img = s.image ? await loadImage(s.image) : null;
  const x0 = img ? 120 : 560, w = 800;
  if (img) { img.style.cssText = 'position:absolute;left:1000px;top:190px;width:800px;height:620px;object-fit:cover'; root.appendChild(img); }
  const head = el('div', 'thin', esc(s.title), `position:absolute;left:${x0}px;top:150px;font-size:76px;letter-spacing:.16em;white-space:nowrap`);
  const sub = el('div', 'light', esc(s.sub), `position:absolute;left:${x0 + 4}px;top:254px;font-size:18px;letter-spacing:.4em;color:rgba(255,255,255,.62)`);
  const bar = el('div', 'hair', '', `left:${x0}px;top:306px;height:1px;width:0;background:#e0352b`);
  const tbl = el('div', '', '', `position:absolute;left:${x0}px;top:316px;width:${w}px`);
  root.append(head, sub, bar, tbl);
  const rows = (s.rows || []).map((r, i) => {
    const row = el('div', 'row', `<div class="k">${esc(r[0])}</div><div class="v"></div>`, `top:${i * 76}px`); tbl.appendChild(row);
    const m = String(r[1]).match(/^([\d.,]+)(.*)$/);
    return { row, v: row.lastChild, num: m ? parseFloat(m[1].replace(/,/g, '')) : null, dec: m && m[1].includes('.') ? m[1].split('.')[1].length : 0, unit: m ? m[2] : '', raw: r[1] };
  });
  return (t) => {
    head.style.opacity = easeOut(prog(t, .1, .8)); sub.style.opacity = easeOut(prog(t, .4, .8));
    bar.style.width = w * easeIO(prog(t, .5, 1)) + 'px';
    if (img) img.style.opacity = easeOut(prog(t, .5, 1.2));
    rows.forEach((r, i) => {
      const k = easeOut(prog(t, .9 + i * .28, 1.0));
      r.row.style.opacity = k; r.row.style.transform = `translateY(${(1 - k) * 14}px)`;
      r.v.textContent = r.num == null ? r.raw : fmt(r.num * k, r.dec) + r.unit;
    });
  };
};

function hud(ctx, spec) {
  $('#hudTL').textContent = ctx.hudTitle || '';
  $('#hudTR').textContent = spec.beat || '';
  $('#hudBL').textContent = ctx.hudFoot || '';
}

window.setScene = async (spec, ctx = {}) => {
  await document.fonts.ready;
  const root = $('#scene'); root.innerHTML = '';
  hud(ctx, spec);
  const build = SCENES[spec.type];
  if (!build) throw new Error('unknown scene type: ' + spec.type);
  const update = await build(root, spec, ctx);
  current = { update, dur: ctx.dur || 5, t0: ctx.t0 || 0 };
  window.seek(0);
  return true;
};
window.seek = (t) => {
  const { update, dur, t0 } = current;
  update(t, dur);
  $('#fade').style.opacity = 1 - Math.min(easeOut(prog(t, 0, .5)), 1 - easeIO(prog(t, dur - .35, .35)));
  $('#hudBR').textContent = tc(t0 + t);
  return true;
};
