// Vector physics diagrams. Each is a pure function of t, drawn in one 1920x1080 SVG.
'use strict';
const RED = '#e0352b';
const svgRoot = (root, inner) => { root.innerHTML = `<svg viewBox="0 0 1920 1080">${inner}</svg>`; return root.firstChild; };
const head = (title, sub) => `
  <text x="120" y="170" font-size="40" font-weight="100" letter-spacing="10">${esc(title)}</text>
  <text x="122" y="212" font-size="17" font-weight="300" letter-spacing="6" fill-opacity=".6">${esc(sub)}</text>`;
const readout = (id, x, y, label) => `
  <g id="${id}" transform="translate(${x},${y})">
    <line x1="0" y1="0" x2="360" y2="0" stroke="#fff" stroke-opacity=".18"/>
    <text x="0" y="-70" font-size="15" font-weight="300" letter-spacing="5" fill-opacity=".6">${label}</text>
    <text class="val" x="0" y="-12" font-size="46" font-weight="100" letter-spacing="2"></text>
  </g>`;
const DIAGRAMS = {};

// Sloped plate: line-of-sight thickness = t / cos(angle), then the shell glances off.
DIAGRAMS.ricochet = (root, s) => {
  const T = s.thickness_mm || 150, A = s.angle_deg || 47, px = 70, cx = 1010, cy = 600, len = 560;
  const svg = svgRoot(root, `${head(s.title || 'SLOPED ARMOUR', s.sub || 'LINE-OF-SIGHT THICKNESS  =  PLATE  /  COS  ANGLE')}
    <line x1="${cx}" y1="${cy - 330}" x2="${cx}" y2="${cy + 330}" stroke="#fff" stroke-opacity=".22" stroke-dasharray="4 8"/>
    <line id="traj" x1="180" y1="${cy}" x2="${cx}" y2="${cy}" stroke="#fff" stroke-opacity=".3" stroke-dasharray="2 10"/>
    <g id="plate"><rect x="${cx - px / 2}" y="${cy - len / 2}" width="${px}" height="${len}" fill="#1a2028" stroke="#fff" stroke-width="1.25"/>
      <rect x="${cx - px / 2}" y="${cy - len / 2}" width="${px}" height="${len}" fill="url(#hatch)"/></g>
    <defs><pattern id="hatch" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="12" stroke="#fff" stroke-opacity=".22"/></pattern></defs>
    <path id="arc" fill="none" stroke="#fff" stroke-opacity=".7"/>
    <text id="arcT" font-size="22" font-weight="300" letter-spacing="2"></text>
    <line id="los" y1="${cy}" y2="${cy}" stroke="${RED}" stroke-width="5"/>
    <g id="shell"><path d="M-46,-9 L0,-9 Q22,-7 34,0 Q22,7 0,9 L-46,9 Z" fill="#d9dde3"/><rect x="-46" y="-9" width="8" height="18" fill="${RED}"/></g>
    <g id="spark" stroke="#fff" stroke-width="1.5"></g>
    ${readout('rT', 1400, 420, 'PLATE')}${readout('rA', 1400, 570, 'ANGLE FROM VERTICAL')}${readout('rE', 1400, 720, 'EFFECTIVE')}`);
  const q = (id) => svg.querySelector(id);
  const sparks = [...Array(9)].map(() => { const l = document.createElementNS(svg.namespaceURI, 'line'); q('#spark').appendChild(l); return l; });
  q('#rE .val').setAttribute('fill', RED);
  const tHit = s.hit_at || 5.2, every = s.every || 5.0, shots = s.shots || 2;
  return (t) => {
    const a = A * easeIO(prog(t, 1.4, 2.6)), r = a * Math.PI / 180, half = px / 2 / Math.cos(r);
    q('#plate').setAttribute('transform', `rotate(${a} ${cx} ${cy})`);
    q('#plate').style.opacity = easeOut(prog(t, .3, .8));
    q('#los').setAttribute('x1', cx - half); q('#los').setAttribute('x2', cx + half); q('#los').style.opacity = easeOut(prog(t, 1.0, .6));
    const R = 230, ex = cx + R * Math.sin(r), ey = cy - R * Math.cos(r);
    q('#arc').setAttribute('d', `M${cx},${cy - R} A${R},${R} 0 0 1 ${ex},${ey}`);
    q('#arcT').setAttribute('x', cx + (R + 28) * Math.sin(r / 2)); q('#arcT').setAttribute('y', cy - (R + 28) * Math.cos(r / 2));
    q('#arcT').textContent = a > 1 ? fmt(a) + '°' : '';
    q('#rT .val').textContent = fmt(T) + ' mm'; q('#rA .val').textContent = fmt(a) + '°';
    q('#rE .val').textContent = fmt(T / Math.cos(r)) + ' mm';
    ['#rT', '#rA', '#rE'].forEach((id, i) => { q(id).style.opacity = easeOut(prog(t, .6 + i * .35, .7)); });
    // shell: flies in, hits the face, glances off along the mirrored direction
    const n = clamp(Math.floor((t - tHit + .7) / every), 0, shots - 1), hitN = tHit + n * every;
    const hx = cx - half, fly = prog(t, hitN - .7, .7), out = t - hitN, sh = q('#shell');
    if (out < 0) { sh.setAttribute('transform', `translate(${lerp(140, hx - 34, fly * fly)},${cy})`); sh.style.opacity = fly > 0 ? 1 : 0; }
    else {
      const dx = -Math.cos(2 * r), dy = -Math.sin(2 * r), d = out * 900;
      sh.setAttribute('transform', `translate(${hx - 20 + dx * d},${cy - 6 + dy * d}) rotate(${Math.atan2(dy, dx) * 180 / Math.PI + out * 500})`);
      sh.style.opacity = clamp(1 - out / .9);
    }
    sparks.forEach((l, i) => {
      const k = clamp(out / .45), ang = -Math.PI * (.55 + i * .1), d0 = 10 + k * (60 + i * 9), d1 = d0 + 26 * (1 - k);
      l.setAttribute('x1', hx + Math.cos(ang) * d0); l.setAttribute('y1', cy + Math.sin(ang) * d0);
      l.setAttribute('x2', hx + Math.cos(ang) * d1); l.setAttribute('y2', cy + Math.sin(ang) * d1);
      l.style.opacity = out > 0 ? 1 - k : 0;
    });
  };
};

// Rocket mortar: exhaust is led forward between liner and jacket and leaves through a ring of muzzle vents.
DIAGRAMS.gas_vent = (root, s) => {
  const N = s.vents || 31, x0 = 150, x1 = 960, cy = 590;
  const ring = [...Array(N)].map((_, i) => { const a = i / N * 2 * Math.PI - Math.PI / 2; return `<circle class="vent" cx="${1470 + 168 * Math.cos(a)}" cy="${cy + 168 * Math.sin(a)}" r="9.5" fill="#020306" stroke="#fff" stroke-width="1.1"/>`; }).join('');
  const band = (y, h, fill) => `<rect x="${x0}" y="${y}" width="${x1 - x0}" height="${h}" fill="${fill}"/>`;
  const svg = svgRoot(root, `${head(s.title || '38 CM RW 61 · GAS VENTING', s.sub || 'EXHAUST LED FORWARD BETWEEN LINER AND JACKET')}
    <g id="tube">
      ${band(cy - 150, 32, '#232a33')}${band(cy - 118, 26, '#06080c')}${band(cy - 92, 22, '#39424e')}
      ${band(cy + 70, 22, '#39424e')}${band(cy + 92, 26, '#06080c')}${band(cy + 118, 32, '#232a33')}
      <rect x="${x0 - 46}" y="${cy - 150}" width="46" height="300" fill="#232a33"/>
      <path d="M${x0 - 46},${cy - 150} H${x1} M${x0},${cy - 70} H${x1} M${x0},${cy + 70} H${x1} M${x0 - 46},${cy + 150} H${x1} M${x0 - 46},${cy - 150} V${cy + 150}" stroke="${RED}" stroke-width="2" fill="none"/>
      <path d="M${x0},${cy - 118} H${x1} M${x0},${cy - 92} H${x1} M${x0},${cy + 92} H${x1} M${x0},${cy + 118} H${x1}" stroke="#fff" stroke-opacity=".35" fill="none"/>
    </g>
    <path class="flow" d="M${x0 + 20},${cy - 105} H${x1 + 10}" /><path class="flow" d="M${x0 + 20},${cy + 105} H${x1 + 10}" />
    <path class="turn" d="M${x0 + 150},${cy - 40} C${x0 + 10},${cy - 40} ${x0 + 6},${cy - 105} ${x0 + 60},${cy - 105}"/>
    <path class="turn" d="M${x0 + 150},${cy + 40} C${x0 + 10},${cy + 40} ${x0 + 6},${cy + 105} ${x0 + 60},${cy + 105}"/>
    <g id="jets" stroke="#fff" stroke-width="1.5"></g>
    <g id="rocket"><path d="M-170,-64 H40 Q120,-52 170,0 Q120,52 40,64 H-170 Z" fill="#aeb6c0"/><rect x="-170" y="-64" width="26" height="128" fill="#6d7681"/>
      <path id="flame" fill="#fff" fill-opacity=".85"/></g>
    <g id="front"><circle cx="1470" cy="${cy}" r="212" fill="#232a33" stroke="${RED}" stroke-width="2"/>${ring}
      <circle cx="1470" cy="${cy}" r="118" fill="#020306" stroke="#fff" stroke-width="1.25"/>
      <line x1="1352" y1="${cy}" x2="1588" y2="${cy}" stroke="#fff" stroke-opacity=".5" stroke-dasharray="3 7"/></g>
    <g id="labels" font-weight="300" letter-spacing="5">
      <g><line x1="330" y1="${cy - 105}" x2="330" y2="${cy - 230}" stroke="#fff" stroke-opacity=".6"/><text x="344" y="${cy - 222}" font-size="17">GAS CHANNEL</text></g>
      <g><line x1="690" y1="${cy - 81}" x2="690" y2="${cy - 230}" stroke="#fff" stroke-opacity=".6"/><text x="704" y="${cy - 222}" font-size="17">RIFLED LINER</text></g>
      <g><line x1="520" y1="${cy + 134}" x2="520" y2="${cy + 232}" stroke="#fff" stroke-opacity=".6"/><text x="534" y="${cy + 238}" font-size="17">OUTER JACKET</text></g>
      <g><text x="1470" y="${cy + 6}" font-size="20" text-anchor="middle">BORE 380 mm</text></g>
      <g><text x="1470" y="${cy + 290}" font-size="30" font-weight="100" text-anchor="middle" fill="${RED}">${N} GAS VENTS</text></g>
      <g><text x="${x0}" y="${cy + 310}" font-size="17" fill-opacity=".7">${esc(s.note || 'ROCKET BASE · 32 NOZZLES · SPIN-STABILISED')}</text></g>
    </g>`);
  const q = (x) => svg.querySelector(x), qa = (x) => [...svg.querySelectorAll(x)];
  qa('.flow, .turn').forEach((p) => { p.setAttribute('fill', 'none'); p.setAttribute('stroke', '#fff'); p.setAttribute('stroke-width', '3'); p.setAttribute('stroke-dasharray', '14 16'); });
  const jets = [...Array(10)].map(() => { const l = document.createElementNS(svg.namespaceURI, 'line'); q('#jets').appendChild(l); return l; });
  const vents = qa('.vent'), labels = qa('#labels > g'), fire = s.fire_at || 3.0, every = s.every || 7.5, shots = s.shots || 2;
  return (t) => {
    q('#tube').style.opacity = easeOut(prog(t, .2, .9)); q('#front').style.opacity = easeOut(prog(t, .8, .9));
    labels.forEach((g, i) => { g.style.opacity = easeOut(prog(t, 1.2 + i * .3, .7)); });
    const f = t - fire - clamp(Math.floor((t - fire) / every), 0, shots - 1) * every, k = clamp(f / 1.6), on = f > 0 ? clamp(f / .3) * clamp(1 - (f - 2.4) / 1.2) : 0;
    q('#rocket').setAttribute('transform', `translate(${lerp(x0 + 330, x1 + 520, k * k)},${cy})`);
    q('#rocket').style.opacity = easeOut(prog(t, .5, .8)) * clamp(1 - (k - .8) / .2) * (f < 0 || f > .05 || t < fire + 1 ? 1 : 0);
    const fl = on * (70 + 22 * Math.sin(t * 61) + 12 * Math.sin(t * 37));
    q('#flame').setAttribute('d', `M-170,-40 L${-170 - fl},0 L-170,40 Z`);
    qa('.flow, .turn').forEach((p) => { p.setAttribute('stroke-dashoffset', -t * 520); p.style.opacity = on * .9; });
    jets.forEach((l, i) => {
      const y = cy + (i < 5 ? -105 : 105) + ((i % 5) - 2) * 5, ph = (t * 2.2 + i * .37) % 1, xa = x1 + 12 + ph * 150;
      l.setAttribute('x1', xa); l.setAttribute('x2', xa + 34); l.setAttribute('y1', y + ((i % 5) - 2) * ph * 16); l.setAttribute('y2', y + ((i % 5) - 2) * (ph + .2) * 16);
      l.style.opacity = on * (1 - ph);
    });
    vents.forEach((v, i) => { const g = on * (.55 + .45 * Math.sin(t * 23 + i * 1.7)); v.setAttribute('fill', `rgba(255,255,255,${g.toFixed(3)})`); });
  };
};

// Mass over time from the vehicle database.
DIAGRAMS.mass_growth = (root, s, ctx) => {
  const pts = (s.points || ctx.vehicles || []).filter((v) => v.year && v.mass_t).sort((a, b) => a.year - b.year);
  const X0 = 250, X1 = 1680, Y0 = 860, Y1 = 290, y0 = s.from || 1915, y1 = s.to || 1946;
  const max = Math.ceil(Math.max(...pts.map((p) => p.mass_t), 10) * 1.15 / 10) * 10;
  const sx = (y) => X0 + (y - y0) / (y1 - y0) * (X1 - X0), sy = (m) => Y0 + m / max * (Y1 - Y0);
  const want = new Set(s.label || (pts.length <= 10 ? pts.map((p) => p.name) : [pts[0].name, pts.at(-1).name, s.highlight]));
  let grid = '';
  for (let m = 0; m <= max; m += max / 5) grid += `<line x1="${X0}" x2="${X1}" y1="${sy(m)}" y2="${sy(m)}" stroke="#fff" stroke-opacity="${m ? .09 : .4}"/><text x="${X0 - 22}" y="${sy(m) + 6}" font-size="16" font-weight="300" text-anchor="end" fill-opacity=".6">${fmt(m)}</text>`;
  for (let y = Math.ceil(y0 / 5) * 5; y <= y1; y += 5) grid += `<text x="${sx(y)}" y="${Y0 + 40}" font-size="16" font-weight="300" letter-spacing="3" text-anchor="middle" fill-opacity=".6">${y}</text><line x1="${sx(y)}" x2="${sx(y)}" y1="${Y0}" y2="${Y0 + 10}" stroke="#fff" stroke-opacity=".4"/>`;
  // labels go above the dot unless that would collide with an already placed label
  const placed = [];
  const lab = pts.map((p) => {
    if (!want.has(p.name)) return '';
    const w = Math.max(p.name.length * 13 + 30, 90), x = sx(p.year), box = (off) => ({ x: x - w / 2, y: sy(p.mass_t) + off, w, h: 56 });
    const hit = (b) => b.y < Y1 - 70 || placed.some((o) => b.x < o.x + o.w && o.x < b.x + b.w && b.y < o.y + o.h && o.y < b.y + b.h);
    let b = null;
    for (const off of [-78, 26, -146, 94, -214, 162, -282]) { b = box(off); if (!hit(b)) break; }
    placed.push(b);
    const hi = p.name === s.highlight;
    const far = b.y + 56 < sy(p.mass_t) - 30 ? b.y + 58 : b.y > sy(p.mass_t) + 40 ? b.y : null;   // thin tie when the label had to move away
    return `<g class="lab" data-x="${x}">${far == null ? '' : `<line x1="${x}" y1="${sy(p.mass_t)}" x2="${x}" y2="${far}" stroke="#fff" stroke-opacity=".3"/>`}<text x="${x}" y="${b.y + 22}" font-size="17" font-weight="${hi ? 400 : 300}" letter-spacing="4" text-anchor="middle" paint-order="stroke" stroke="#020306" stroke-width="7" fill="${hi ? RED : '#fff'}">${esc(p.name.toUpperCase())}</text>
      <text x="${x}" y="${b.y + 48}" font-size="20" font-weight="200" text-anchor="middle" paint-order="stroke" stroke="#020306" stroke-width="7">${fmt(p.mass_t, p.mass_t % 1 ? 1 : 0)} t</text></g>`;
  }).join('');
  const svg = svgRoot(root, `${head(s.title || 'COMBAT MASS · TONNES', s.sub || 'GERMAN ARMOURED VEHICLES')}${grid}
    <polyline id="ln" fill="none" stroke="#fff" stroke-width="1.5" points="${pts.map((p) => sx(p.year) + ',' + sy(p.mass_t)).join(' ')}"/>
    ${pts.map((p) => `<circle class="pt" data-x="${sx(p.year)}" cx="${sx(p.year)}" cy="${sy(p.mass_t)}" r="${p.name === s.highlight ? 8 : 4.5}" fill="${p.name === s.highlight ? RED : '#fff'}"/>`).join('')}${lab}`);
  const ln = svg.querySelector('#ln'), L = ln.getTotalLength(); ln.setAttribute('stroke-dasharray', L);
  const marks = [...svg.querySelectorAll('.pt, .lab')];
  return (t, dur) => {
    const k = easeIO(prog(t, .8, Math.min(5, dur - 2)));
    ln.setAttribute('stroke-dashoffset', L * (1 - k));
    const xNow = ln.getPointAtLength(L * k).x;
    marks.forEach((m) => { m.style.opacity = +m.dataset.x <= xNow + 1 && k > 0 ? 1 : 0; });
  };
};

SCENES.diagram = (root, s, ctx) => {
  const d = DIAGRAMS[s.kind];
  if (!d) throw new Error('unknown diagram: ' + s.kind);
  const layer = el('div', 'layer'); root.appendChild(layer);
  return d(layer, s, ctx);
};
