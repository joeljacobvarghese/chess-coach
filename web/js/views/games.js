import { Board } from '../board.js'
import {
  $,
  $$,
  GREEN,
  RED,
  api,
  boardBox,
  day,
  esc,
  go,
  guard,
  link,
  mine,
  mmss,
  plural,
  shell,
  state,
  title,
  wireTyped,
} from '../core.js'
import { gameChart } from '../charts.js'

const OUTCOME = { 1: ['W', 'Won'], 0: ['L', 'Lost'], 0.5: ['D', 'Draw'] }
export const badge = (g) =>
  `<span class="res r${OUTCOME[g.score][0]}" title="${OUTCOME[g.score][1]}">${OUTCOME[g.score][0]}</span>`
const FILTERS = [
  ['', 'All'],
  ['won', 'Won'],
  ['lost', 'Lost'],
  ['drawn', 'Drawn'],
]
let filter = ''

/* ---------- list ---------- */
export async function games() {
  const v = state.view
  const load = (skip) => api(mine(`/games?result=${filter}&skip=${skip}`))
  const first = await load(0)
  if (v !== state.view) return
  const rows = first.games
  const line = (g) => `<li><a href="#/game/${encodeURIComponent(g.id)}">${badge(g)}
      <span class="grow"><b>${esc(g.opponent)}</b> <span class="soft num">${g.opp_rating}</span><br><span class="soft small">${esc(g.opening) || 'Unknown opening'}</span></span>
      <span class="soft small r">${day(g.end_time)}<br>${g.mistakes == null ? 'Not checked' : plural(g.mistakes, 'mistake')}</span></a></li>`
  shell(
    'games',
    `<div class="gap">${title('Your games', `${plural(first.total, 'game')}, newest first. Open one to go through it with Stockfish.`)}
      <div class="chips">${FILTERS.map(([k, n]) => `<button data-f="${k}" aria-pressed="${k === filter}">${n}</button>`).join('')}</div>
      ${rows.length ? `<ul class="list card rows">${rows.map(line).join('')}</ul>` : '<p>No games here.</p>'}
      <div><button id="more">Show more</button></div></div>`,
  )
  $$('[data-f]').forEach(
    (b) =>
      (b.onclick = () => {
        filter = b.dataset.f
        go('games')
      }),
  )
  const more = $('#more')
  more.hidden = rows.length >= first.total
  more.onclick = guard(async () => {
    more.disabled = true
    try {
      const x = await load(rows.length)
      if (v !== state.view) return
      rows.push(...x.games)
      $('.rows').insertAdjacentHTML('beforeend', x.games.map(line).join(''))
      more.hidden = !x.games.length || rows.length >= x.total
    } finally {
      more.disabled = false
    }
  })
}

/* ---------- one game ---------- */
const GRADE = { mistake: ['??', 'a serious mistake'], inaccuracy: ['?!', 'an inaccuracy'] }
const moveNo = (i) => `${Math.floor(i / 2) + 1}${i % 2 ? '...' : '.'}`

export async function game(id, start) {
  const v = state.view
  const path = mine(`/games/${encodeURIComponent(id)}`)
  const g = await api(path)
  if (v !== state.view) return
  const { steps } = g
  const white = g.color === 'white'
  const fens = [...steps.map((s) => s.fen), g.final]
  const slips = steps.flatMap((s, i) => (s.mine && s.grade === 'mistake' ? [i] : []))
  let at = Math.min(steps.length, Math.max(0, +start || 0)) // moves played so far
  let better = false // looking at the position before a mistake, with the better move drawn
  let tried = [] // moves the player is trying out from here
  let flip = !white
  let token = 0

  shell(
    'games',
    `<div class="gap">
      ${title(
        `Against ${esc(g.opponent)}`,
        `${OUTCOME[g.score][1]} by ${esc(REASON[g.result] || g.result)} as ${white ? 'White' : 'Black'}, ${day(g.end_time)}. ${esc(g.opening)}`,
        `<a href="${link(g.url)}" target="_blank" rel="noreferrer">Open the original</a>`,
      )}
      <div class="play">
        ${boardBox(`<div class="row steps"><button id="first" aria-label="First move">⏮</button><button id="back" aria-label="Back a move">◀</button><button id="fwd" aria-label="Forward a move">▶</button><button id="last" aria-label="Last move">⏭</button><button id="flip">Flip</button><span class="soft num" id="clock"></span></div>`)}
        <div class="stack side">
          ${
            g.analysed
              ? `<div class="stack tight"><b>Your winning chance</b><div id="chart"></div>
                <div class="row between small"><span class="soft">Red dots are your serious mistakes.</span>${slips.length ? '<button id="slip">Next mistake</button>' : ''}</div></div>`
              : '<div class="note tint stack tight"><span>This game has not been checked with Stockfish yet.</span><div><button class="main" id="check">Check this game</button></div></div>'
          }
          <div class="card stack tight" id="info" role="status"></div>
          <div class="card moves" id="list">${steps
            .map(
              (s, i) =>
                `${i % 2 ? '' : `<span class="no">${i / 2 + 1}.</span>`}<button data-p="${i + 1}" class="${s.grade || ''}">${esc(s.san)}${s.grade ? GRADE[s.grade][0] : ''}</button>`,
            )
            .join('')}</div></div></div></div>`,
  )
  const cursor = g.analysed && gameChart($('#chart'), steps, (i) => jump(i))
  const b = new Board($('#bd'), { onMove: guard(attempt) })
  wireTyped(b)

  const draw = guard(async () => {
    const mark = ++token
    const pos = await api('/legal?fen=' + encodeURIComponent(fens[at]))
    if (v !== state.view || mark !== token) return
    const s = steps[at]
    b.set(pos, {
      prev: at ? steps[at - 1].uci : null,
      flip,
      arrows: better
        ? [
            { m: s.uci, c: RED },
            { m: s.best, c: GREEN },
          ]
        : [],
    })
    cursor && cursor(better ? at + 1 : at)
    const here = better ? at + 1 : at
    $$('#list button').forEach((x) => x.setAttribute('aria-current', +x.dataset.p === here))
    const cur = $('#list [aria-current="true"]')
    const list = $('#list')
    list.scrollTop = cur ? cur.offsetTop - list.clientHeight / 2 : 0
    const clocks = [steps[at - 1], steps[at - 2]].filter((x) => x?.clock != null)
    const mineLeft = clocks.find((x) => x.mine)
    const theirs = clocks.find((x) => !x.mine)
    $('#clock').textContent =
      mineLeft && theirs ? `You ${mmss(mineLeft.clock)}, them ${mmss(theirs.clock)}` : ''
    info()
  })

  function info() {
    const i = better ? at : at - 1
    const s = steps[i]
    if (!s) {
      $('#info').innerHTML =
        '<p class="soft">Use the arrow keys or the buttons to go through the game. You can also play a different move on the board to see what would have happened.</p>'
      return
    }
    const before = i ? steps[i - 1].chance : 50
    const who = s.mine ? 'You' : esc(g.opponent)
    $('#info').innerHTML = `<h2 class="num">${moveNo(i)} ${esc(s.san)}</h2>
      ${s.chance == null ? '' : s.grade ? `<p>${who} made ${GRADE[s.grade][1]}. Your winning chance went from ${before}% to <b>${s.chance}%</b>.</p>` : `<p class="soft">Your winning chance is ${s.chance}%.</p>`}
      ${s.best ? `<p class="num"><b>Better:</b> ${esc(s.line)}</p>` : ''}
      <div class="row">${s.best ? `<button id="better">${better ? 'Back to the game' : 'Show it on the board'}</button>` : ''}${s.moment ? `<a href="#/mistake/${s.moment}">Review this mistake</a>` : ''}</div>`
    if ($('#better')) $('#better').onclick = () => (better ? jump(i + 1) : jump(i, true))
  }

  function jump(to, showBetter = false) {
    at = Math.min(steps.length, Math.max(0, to))
    better = showBetter
    tried = []
    draw()
  }

  async function attempt(uci, n) {
    const fen = tried.at(-1)?.fen || fens[at]
    const mark = ++token
    $('#info').innerHTML = `<h2>${esc(n.san)}</h2><p class="soft">Checking…</p>`
    const [r, pos] = await Promise.all([
      api('/try', { fen, uci }),
      api('/legal?fen=' + encodeURIComponent(n.fen)),
    ]).catch((e) => {
      if (mark === token) jump(at, better)
      throw e
    })
    if (v !== state.view || mark !== token) return
    tried.push({ san: n.san, fen: n.fen })
    b.set(pos, { prev: uci })
    $('#info').innerHTML = `<h2 class="num">Trying ${tried.map((x) => esc(x.san)).join(' ')}</h2>
      <div class="note ${r.good ? 'good' : 'bad'}">${
        r.good
          ? 'A good move.'
          : `This gives up ${r.loss}% winning chance. Better was ${esc(r.best_line)}`
      }</div>
      ${r.reply ? `<p class="num"><b>Expect:</b> ${esc(r.reply)}</p>` : ''}
      <p class="soft small">Play on for either side to follow the idea.</p>
      <div><button id="leave">Back to the game</button></div>`
    $('#leave').onclick = () => jump(at, better)
  }

  const step = (n) => jump(tried.length ? at : better ? at + (n > 0 ? 1 : 0) : at + n)
  $('#first').onclick = () => jump(0)
  $('#back').onclick = () => step(-1)
  $('#fwd').onclick = () => step(1)
  $('#last').onclick = () => jump(steps.length)
  $('#flip').onclick = () => {
    flip = !flip
    jump(at, better)
  }
  $$('#list button').forEach((x) => (x.onclick = () => jump(+x.dataset.p)))
  if ($('#slip')) $('#slip').onclick = () => jump((slips.find((i) => i + 1 > at) ?? slips[0]) + 1)
  if ($('#check'))
    $('#check').onclick = guard(async (e) => {
      e.target.disabled = true
      e.target.textContent = 'Checking, this takes a few seconds…'
      try {
        await api(path + '/analyse', {})
      } finally {
        if (v === state.view) go(location.hash.slice(2))
      }
    })
  const keys = (e) => {
    if (v !== state.view) return removeEventListener('keydown', keys)
    if (/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return
    const move = { ArrowLeft: -1, ArrowRight: 1 }[e.key]
    if (!move) return
    e.preventDefault()
    step(move)
  }
  addEventListener('keydown', keys)
  await draw()
}
const REASON = {
  resigned: 'resignation',
  resign: 'resignation',
  checkmated: 'checkmate',
  mate: 'checkmate',
  timeout: 'time',
  outoftime: 'time',
  abandoned: 'abandonment',
  agreed: 'agreement',
  draw: 'agreement',
  insufficient: 'insufficient material',
  timevsinsufficient: 'time against insufficient material',
}
