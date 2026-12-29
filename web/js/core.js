import { Board } from './board.js'

export const $ = (s, r = document) => r.querySelector(s)
export const $$ = (s, r = document) => [...r.querySelectorAll(s)]
export const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
export const link = (u) =>
  /^https:\/\/(www\.chess\.com|lichess\.org)\//.test(u || '') ? esc(u) : '#'
export const pct = (x) => Math.round(x * 100) + '%'
export const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`
export const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
export const day = (t) =>
  new Date(t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
export const GREEN = '#1c7a4c'
export const RED = '#c2402f'

/** Shared by every page. `view` goes up on each page change, so late replies can be dropped. */
export const state = { uid: +localStorage.uid || null, home: null, sys: {}, view: 0, timer: null }

export async function api(path, body, method) {
  const send = body !== undefined || method
  let r
  try {
    r = await fetch(
      '/api' + path,
      send
        ? {
            method: method || 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body ?? {}),
          }
        : undefined,
    )
  } catch {
    throw Error('The app is not running. Start it again with: python run.py')
  }
  const j = await r.json().catch(() => ({}))
  if (r.ok) return j
  throw Error(
    typeof j.detail === 'string'
      ? j.detail
      : 'That did not work. Check what you entered and try again.',
  )
}
export const mine = (path) => `/users/${state.uid}${path}`
export const loadHome = async () => (state.home = await api(mine('/home')))

export function toast(text) {
  const e = $('#toast')
  e.textContent = text
  e.style.display = 'block'
  clearTimeout(toast.timer)
  toast.timer = setTimeout(() => (e.style.display = 'none'), 4500)
}
export const guard =
  (f) =>
  async (...a) => {
    try {
      return await f(...a)
    } catch (e) {
      toast(e.message)
    }
  }

/** Open a page, also when it is the one already showing. */
export function go(page) {
  const hash = '#/' + page
  if (location.hash === hash) dispatchEvent(new Event('hashchange'))
  else location.hash = hash
}

/* ---------- page frame ---------- */
const icon = (d) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`
const SECTIONS = [
  ['Today', 'M5 6h14v14H5zM5 10h14M9 3v4M15 3v4M9 15l2 2 4-4', [['today', 'Today']]],
  [
    'Games',
    'M4 4h16v16H4zM12 4v16M4 12h16',
    [
      ['games', 'All games'],
      ['mistakes', 'My mistakes'],
      ['weaknesses', 'Weaknesses'],
    ],
  ],
  [
    'Practice',
    'M12 3a9 9 0 1 0 9 9M12 8a4 4 0 1 0 4 4M12 12l8-8M16 4h4v4',
    [
      ['openings', 'Openings'],
      ['endgames', 'Endgames'],
      ['sparring', 'Sparring'],
    ],
  ],
  ['Progress', 'M4 19h16M5 15l5-5 4 3 6-7', [['progress', 'Progress']]],
  ['Coach', 'M4 5h16v11H9l-5 4zM8 9h8M8 12h5', [['coach', 'Coach']]],
]
const current = (on) => (on ? 'aria-current="page"' : '')

export function shell(tab, html) {
  clearTimeout(state.slow) // the page is ready, so no placeholder
  const u = state.home?.user
  const section = SECTIONS.find(([, , pages]) => pages.some(([k]) => k === tab))
  const side = SECTIONS.map(([name, , pages]) => {
    const links = pages.map(([k, n]) => `<a href="#/${k}" ${current(k === tab)}>${n}</a>`).join('')
    return pages.length > 1 ? `<div class="group"><span>${name}</span>${links}</div>` : links
  }).join('')
  const bottom = SECTIONS.map(
    ([name, d, pages]) =>
      `<a href="#/${pages[0][0]}" ${current(name === section?.[0])}>${icon(d)}${name}</a>`,
  ).join('')
  const strip =
    section?.[2].length > 1
      ? `<nav class="strip" aria-label="${section[0]}">${section[2]
          .map(([k, n]) => `<a href="#/${k}" ${current(k === tab)}>${n}</a>`)
          .join('')}</nav>`
      : ''
  $('#app').innerHTML = `<div id="shell">
    <aside>
      <a class="brand" href="#/today"><i></i>Chess coach</a>
      <nav aria-label="Main">${side}</nav>
      <a class="who" href="#/players"><b>${esc(u?.username)}</b><span>${esc(u?.tc_label)}, players and settings</span></a>
    </aside>
    <header class="top"><a class="brand" href="#/today"><i></i>Chess coach</a><a href="#/players">${esc(u?.username)}</a></header>
    <main id="main">${strip}${html}</main>
    <nav class="bottom" aria-label="Main">${bottom}</nav></div>`
  document.title = ($('main h1')?.textContent || 'Chess coach') + ' | Chess coach'
  return $('#main')
}
export const loading = `<div class="gap" aria-busy="true"><span class="soft" role="status">Loading…</span>
  <div class="ghost" style="height:60px"></div><div class="ghost" style="height:320px"></div></div>`

// A link to the page already open should still work, for example to leave a puzzle.
addEventListener('click', (e) => {
  const a = e.target.closest?.('a[href^="#/"]')
  if (a && a.getAttribute('href') === location.hash) go(location.hash.slice(2))
})

/* ---------- shared pieces ---------- */
export const title = (text, sub = '', extra = '') =>
  `<header class="row between"><div class="stack tight"><h1>${text}</h1>${sub && `<p class="soft">${sub}</p>`}</div>${extra}</header>`

export function jobBar(j) {
  if (j?.error)
    return `<div class="note bad row between"><span>${esc(j.error)}</span><button data-sync>Try again</button></div>`
  if (!j?.busy) return ''
  const bar = j.total
    ? ` <span class="soft num">${j.done} of ${j.total}</span><div class="bar"><i style="width:${(100 * j.done) / j.total}%"></i></div>`
    : ''
  return `<div class="job" id="job"><b>${esc(j.stage)}</b>${bar}</div>`
}
export const wireSync = (page) =>
  $$('[data-sync]').forEach(
    (b) =>
      (b.onclick = guard(async () => {
        await api(mine('/sync'), {})
        go(page)
      })),
  )

export const boardBox = (extra = '') => `<div><div id="bd"></div>${extra}
  <form id="typed" class="row small"><label for="tm" class="soft">Or type a move</label><input id="tm" autocomplete="off" placeholder="Nf3"></form></div>`
export const wireTyped = (b) =>
  ($('#typed').onsubmit = (e) => {
    e.preventDefault()
    if (b.type($('#tm').value)) $('#tm').value = ''
    else toast(b.active ? 'That move is not possible here.' : 'Wait for your turn.')
  })

/** Small boards in a grid. Each item: { fen, color, move, title, text, badge }. */
export const miniGrid = (items) =>
  `<div class="minis">${items
    .map(
      (x, i) => `<button data-i="${i}"><div class="board mini"></div>
        <span><b>${esc(x.title)}</b>${x.badge || ''}<span class="soft small">${esc(x.text)}</span></span></button>`,
    )
    .join('')}</div>`
export function wireMinis(root, items, open) {
  $$('[data-i]', root).forEach((b) => {
    const x = items[b.dataset.i]
    drawMini($('.board', b), x.fen, x.color, x.arrow)
    b.onclick = guard(() => open(x))
  })
}
export const drawMini = (el, fen, color, arrow) =>
  new Board(el, { mini: true }).set(
    { fen, moves: {} },
    { flip: color === 'black', arrows: arrow ? [arrow] : [] },
  )
