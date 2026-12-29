import { $, $$, esc } from './core.js'

const nearest = (points, x) =>
  points.reduce((a, b) => (Math.abs(b.x - x) < Math.abs(a.x - x) ? b : a))

/** One line over time. pts: [{ v, d }] with a value and a date label. */
export function lineChart(pts, { h = 170, W = 640, y, label, target, zero, nice }) {
  const [L, R, T, B] = [44, 60, 12, 24]
  const values = pts.map((p) => p.v).concat(target ?? [], zero ? 0 : [])
  let lo = Math.min(...values)
  let hi = Math.max(...values)
  if (hi === lo) hi = lo + 1
  const pad = (hi - lo) * 0.1
  hi += pad
  if (!zero) lo -= pad
  if (nice) {
    lo = Math.floor(lo / nice) * nice
    hi = lo + Math.ceil((hi - lo) / nice / 2) * nice * 2
  }
  const X = (i) => L + (pts.length > 1 ? i / (pts.length - 1) : 0.5) * (W - L - R)
  const Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (h - T - B)
  const last = pts.at(-1)
  const hover = pts.map((p, i) => ({ x: X(i) / W, y: Y(p.v) / h, t: `${p.d}: ${y(p.v)}` }))
  const grid = [0, 0.5, 1]
    .map((k) => lo + k * (hi - lo))
    .map(
      (t) =>
        `<line x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${y(t)}</text>`,
    )
    .join('')
  const goal =
    target == null
      ? ''
      : `<line x1="${L}" x2="${W - R}" y1="${Y(target)}" y2="${Y(target)}" stroke="var(--ref)" stroke-width="1.5" stroke-dasharray="6 4"/><text x="${W - R + 8}" y="${Y(target) + 4}">Target</text>`
  return `<div class="chart" data-line data-w="${W}" data-pts="${esc(JSON.stringify(hover))}">
    <svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}" font-size="12" fill="var(--soft)">${grid}${goal}
      <polyline points="${pts.map((p, i) => X(i) + ',' + Y(p.v)).join(' ')}" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>
      <circle cx="${X(pts.length - 1)}" cy="${Y(last.v)}" r="4" fill="var(--series)" stroke="var(--card)" stroke-width="2"/>
      <text x="${X(pts.length - 1) + 9}" y="${Y(last.v) + 4}" fill="var(--ink)" font-weight="650">${y(last.v)}</text>
      <text x="${L}" y="${h - 4}">${esc(pts[0].d)}</text><text x="${W - R}" y="${h - 4}" text-anchor="end">${esc(last.d)}</text>
      <line class="xh" y1="${T}" y2="${h - B}" stroke="var(--soft)" style="display:none"/></svg>
    <div class="tip"></div></div>`
}

function hoverLayer(chart, points, W) {
  const tip = $('.tip', chart)
  const cross = $('.xh', chart)
  chart.onpointermove = (e) => {
    const box = chart.getBoundingClientRect()
    const p = nearest(points, (e.clientX - box.left) / box.width)
    tip.style.cssText = `display:block;left:${Math.min(88, Math.max(12, p.x * 100))}%;top:${p.y * 100}%`
    tip.textContent = p.t
    cross.style.display = ''
    cross.setAttribute('x1', p.x * W)
    cross.setAttribute('x2', p.x * W)
  }
  chart.onpointerleave = () => {
    tip.style.display = 'none'
    cross.style.display = 'none'
  }
}
export const wireCharts = () =>
  $$('[data-line]').forEach((c) => hoverLayer(c, JSON.parse(c.dataset.pts), +c.dataset.w))

/** The player's winning chance through a game. A click jumps to that move. */
export function gameChart(el, steps, jump) {
  const [W, H] = [420, 130]
  const values = [50, ...steps.map((s) => s.chance)]
  const X = (i) => (i / (values.length - 1)) * W
  const Y = (v) => H - (v / 100) * H
  const path = values.map((v, i) => `${X(i)},${Y(v)}`).join(' ')
  const dots = steps
    .map((s, i) =>
      s.mine && s.grade === 'mistake'
        ? `<circle cx="${X(i + 1)}" cy="${Y(s.chance)}" r="5" fill="var(--bad)" stroke="var(--card)" stroke-width="2"/>`
        : '',
    )
    .join('')
  el.className = 'chart game'
  el.innerHTML = `<svg viewBox="-6 -6 ${W + 12} ${H + 12}" role="img" aria-label="Your winning chance after each move">
      <polygon points="0,${H} ${path} ${W},${H}" fill="var(--series)" opacity=".13"/>
      <line x1="0" x2="${W}" y1="${H / 2}" y2="${H / 2}" stroke="var(--ref)" stroke-dasharray="4 4" opacity=".6"/>
      <polyline points="${path}" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round"/>${dots}
      <line class="xh" y1="0" y2="${H}" stroke="var(--soft)" style="display:none"/>
      <line class="at" y1="0" y2="${H}" stroke="var(--ink)" stroke-width="2"/></svg><div class="tip"></div>`
  const total = W + 12
  const points = values.map((v, i) => ({
    i,
    x: (X(i) + 6) / total,
    y: (Y(v) + 6) / (H + 12),
    t: i ? `${Math.ceil(i / 2)}${i % 2 ? '.' : '...'} ${steps[i - 1].san}, ${v}%` : 'Start',
  }))
  hoverLayer(el, points, W)
  const cross = el.onpointermove
  el.onpointermove = (e) => {
    cross(e)
    const box = el.getBoundingClientRect()
    const x = X(nearest(points, (e.clientX - box.left) / box.width).i)
    $('.xh', el).setAttribute('x1', x)
    $('.xh', el).setAttribute('x2', x)
  }
  el.onclick = (e) => {
    const box = el.getBoundingClientRect()
    jump(nearest(points, (e.clientX - box.left) / box.width).i)
  }
  return (i) => {
    $('.at', el).setAttribute('x1', X(i))
    $('.at', el).setAttribute('x2', X(i))
  }
}
