// One exercise over time: the heaviest set of each session, as a line. With no load
// anywhere (a bodyweight exercise), the most reps in a set instead. Warm-ups are left
// out when a session has other sets. Only what was done; nothing estimated.

import { esc, day, kg } from './ui.js';

const H = 180, PAD = { top: 12, right: 12, bottom: 26, left: 40 };
const NS = 'http://www.w3.org/2000/svg';

// The points to draw, oldest first, from exercise_history's sessions (newest first).
export function points(sessions) {
  const byLoad = sessions.some((s) => s.sets.some((x) => x.load != null));
  const out = [];
  for (const s of sessions.slice().reverse()) {
    const work = s.sets.filter((x) => x.set_type !== 'warmup');
    let best = null;
    for (const x of work.length ? work : s.sets) {
      const v = byLoad ? x.load : x.repetitions;
      if (v == null) continue;
      const tie = byLoad ? (x.repetitions || 0) > (best && best.set.repetitions || 0) : (x.load || 0) > (best && best.set.load || 0);
      if (!best || v > best.v || (v === best.v && tie)) best = { v, set: x };
    }
    if (best) out.push({ t: Date.parse(s.start_time), v: best.v, set: best.set, start: s.start_time });
  }
  return { byLoad, points: out };
}

export function setText(x, sideShown) {
  return (x.load == null ? '' : kg(x.load) + ' kg × ') + (x.repetitions == null ? '–' : x.repetitions) + (x.load == null ? ' reps' : '') + (x.side && !sideShown ? ' (' + x.side + ')' : '');
}

function ticks(lo, hi) {
  if (lo === hi) { lo -= 1; hi += 1; }
  const raw = (hi - lo) / 3, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) * mag;
  const out = [];
  for (let v = Math.floor(lo / step) * step; v <= Math.ceil(hi / step) * step + step / 2; v += step) out.push(Math.round(v * 100) / 100);
  return out;
}

function el(name, attrs, text) {
  const node = document.createElementNS(NS, name);
  for (const k in attrs) node.setAttribute(k, attrs[k]);
  if (text != null) node.textContent = text;
  return node;
}

// Draws into `box` (already on the page) and redraws when its width changes.
export function progressChart(box, data) {
  const pts = data.points;
  const tip = document.createElement('div');
  tip.className = 'chart-tip hidden';
  let width = 0;

  function draw() {
    width = box.clientWidth;
    if (!width) return;
    const ys = ticks(Math.min(...pts.map((p) => p.v)), Math.max(...pts.map((p) => p.v)));
    const y0 = ys[0], y1 = ys[ys.length - 1];
    const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
    const x = (t) => PAD.left + (t1 === t0 ? 0.5 : (t - t0) / (t1 - t0)) * (width - PAD.left - PAD.right);
    const y = (v) => PAD.top + (1 - (v - y0) / (y1 - y0)) * (H - PAD.top - PAD.bottom);
    const svg = el('svg', { width, height: H, viewBox: '0 0 ' + width + ' ' + H, role: 'img',
      'aria-label': (data.byLoad ? 'Heaviest set per session, kg' : 'Most reps in a set per session') + ', from ' + day(pts[0].start) + ' to ' + day(pts[pts.length - 1].start) });
    for (const v of ys) {
      svg.appendChild(el('line', { class: 'grid', x1: PAD.left, x2: width - PAD.right, y1: y(v), y2: y(v) }));
      svg.appendChild(el('text', { class: 'axis', x: PAD.left - 8, y: y(v) + 4, 'text-anchor': 'end' }, kg(v)));
    }
    svg.appendChild(el('text', { class: 'axis', x: PAD.left, y: H - 6, 'text-anchor': 'start' }, day(pts[0].start)));
    svg.appendChild(el('text', { class: 'axis', x: width - PAD.right, y: H - 6, 'text-anchor': 'end' }, day(pts[pts.length - 1].start)));
    svg.appendChild(el('path', { class: 'line', d: pts.map((p, i) => (i ? 'L' : 'M') + x(p.t).toFixed(1) + ' ' + y(p.v).toFixed(1)).join(' ') }));
    // Dots only while they stay apart; the latest always.
    const every = (width - PAD.left - PAD.right) / pts.length >= 18;
    pts.forEach((p, i) => { if (every || i === pts.length - 1) svg.appendChild(el('circle', { class: 'dot', cx: x(p.t), cy: y(p.v), r: 4 })); });
    // The best, ringed and named, the first time it was reached.
    const best = pts.reduce((a, p) => (p.v > a.v ? p : a), pts[0]);
    svg.appendChild(el('circle', { class: 'best', cx: x(best.t), cy: y(best.v), r: 5 }));
    const bx = x(best.t), right = bx > width - 60;
    svg.appendChild(el('text', { class: 'best-label', x: bx + (right ? -9 : 9), y: y(best.v) - 8, 'text-anchor': right ? 'end' : 'start' }, 'Best'));
    const cross = el('line', { class: 'cross hidden', y1: PAD.top, y2: H - PAD.bottom });
    const mark = el('circle', { class: 'dot on hidden', r: 5 });
    svg.appendChild(cross); svg.appendChild(mark);

    function show(event) {
      const r = svg.getBoundingClientRect(), at = event.clientX - r.left;
      let near = pts[0];
      for (const p of pts) if (Math.abs(x(p.t) - at) < Math.abs(x(near.t) - at)) near = p;
      const px = x(near.t), py = y(near.v);
      cross.setAttribute('x1', px); cross.setAttribute('x2', px); cross.classList.remove('hidden');
      mark.setAttribute('cx', px); mark.setAttribute('cy', py); mark.classList.remove('hidden');
      tip.innerHTML = '<span>' + esc(day(near.start)) + '</span><b>' + esc(setText(near.set)) + '</b>';
      tip.classList.remove('hidden');
      const w = tip.offsetWidth;
      tip.style.left = Math.max(0, Math.min(width - w, px - w / 2)) + 'px';
      tip.style.top = Math.max(0, py - tip.offsetHeight - 12) + 'px';
    }
    function hide() { cross.classList.add('hidden'); mark.classList.add('hidden'); tip.classList.add('hidden'); }
    svg.addEventListener('pointermove', show);
    svg.addEventListener('pointerdown', show);
    svg.addEventListener('pointerleave', hide);
    box.replaceChildren(svg, tip);
  }

  draw();
  if (window.ResizeObserver) new ResizeObserver(() => { if (box.clientWidth !== width) draw(); }).observe(box);
}
