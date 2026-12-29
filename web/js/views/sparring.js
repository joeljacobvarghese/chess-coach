import { Board } from '../board.js'
import {
  $,
  $$,
  api,
  boardBox,
  day,
  esc,
  go,
  guard,
  mine,
  miniGrid,
  shell,
  state,
  title,
  wireMinis,
  wireTyped,
} from '../core.js'

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
const RESULT = { win: 'Won', loss: 'Lost', draw: 'Draw', stopped: 'Stopped' }

export async function sparring() {
  const v = state.view
  const s = await api(mine('/spar'))
  if (v !== state.view) return
  const target = state.home.user.target
  const items = s.positions.map((p) => ({
    ...p,
    title: `Move ${p.move}, ${p.chance}% winning`,
    text: `Against ${p.opponent}, ${day(p.date)}`,
  }))
  const m = shell(
    'sparring',
    `<div class="gap">${title('Sparring', `You were winning each of these and did not win. Finish the job against ${s.maia ? 'a bot that plays like a human' : 'a weakened Stockfish'}.`)}
      <div class="row"><label for="level">Opponent rating</label><input id="level" type="number" min="400" max="2800" step="50" value="${target}">
        <button data-c="white">Full game as White</button><button data-c="black">Full game as Black</button></div>
      ${items.length ? miniGrid(items) : '<p class="soft">No slipped wins found yet.</p>'}
      ${
        s.past.length
          ? `<section class="card stack"><h2>Recent sparring</h2><table><tbody>${s.past.map((p) => `<tr><td>${day(p.ts)}</td><td>Against ${p.rating}</td><td>${RESULT[p.result]}</td></tr>`).join('')}</tbody></table></section>`
          : ''
      }</div>`,
  )
  const level = () => Math.min(2800, Math.max(400, Math.round(+$('#level').value) || target))
  wireMinis(m, items, (p) => fight(p.fen, p.color, level()))
  $$('[data-c]').forEach((b) => (b.onclick = guard(() => fight(START, b.dataset.c, level()))))
}

async function fight(fen, color, rating) {
  const v = ++state.view
  const me = color[0]
  const [, first, , , , number] = fen.split(' ')
  const sans = []
  const moves = []
  let over = false
  let pos = await api('/legal?fen=' + encodeURIComponent(fen))
  if (v !== state.view) return
  shell(
    'sparring',
    `<div class="gap"><h1>Against ${rating}</h1>
      <div class="play">${boardBox()}
        <div class="card stack side"><h2 id="st" role="status"></h2>
          <div class="moves flat num" id="mv"></div><div id="ev"></div>
          <div class="row"><button id="stop">Stop here</button><button id="re">Start this position again</button></div></div></div></div>`,
  )
  const b = new Board($('#bd'), {
    onMove: guard(async (uci, n) => {
      moves.push(uci)
      sans.push(n.san)
      list()
      await turn(n.fen)
    }),
  })
  wireTyped(b)

  function list() {
    $('#mv').textContent =
      sans
        .map((s, i) => {
          const k = i + (first === 'w' ? 0 : 1)
          return k % 2 === 0 ? `${+number + k / 2}. ${s}` : i === 0 ? `${number}... ${s}` : s
        })
        .join(' ') || 'No moves yet.'
  }

  const finish = guard(async (result, text) => {
    over = true
    b.active = false
    $('#st').textContent = text
    $('#stop').textContent = 'Back to sparring'
    await api(mine('/spar'), { fen, color, rating, result, moves })
    if (result !== 'stopped') return
    const e = await api('/eval?fen=' + encodeURIComponent(pos.fen))
    if (v !== state.view) return
    const chance = me === 'w' ? e.white : 100 - e.white
    $('#ev').innerHTML =
      `<p class="soft num">Your winning chance here: ${chance}%. Best was ${esc(e.line)}</p>`
  })

  function ended() {
    if (!pos.over) return false
    const { winner, reason } = pos.over
    if (!winner) finish('draw', `Draw by ${reason}`)
    else if (winner === me) finish('win', 'Checkmate, you won')
    else finish('loss', 'Checkmate, you lost')
    return true
  }

  async function turn(after) {
    if (after) {
      const p = await api('/legal?fen=' + encodeURIComponent(after))
      if (v !== state.view || over) return
      pos = p
      b.set(pos, { prev: moves.at(-1), active: false })
    }
    if (ended()) return
    if (pos.turn !== me) {
      $('#st').textContent = 'Opponent is thinking…'
      const pause = new Promise((r) => setTimeout(r, 500))
      const [r] = await Promise.all([api('/bot', { fen: pos.fen, rating }), pause])
      if (v !== state.view || over) return
      moves.push(r.move)
      sans.push(r.san)
      pos = r.pos
      list()
      b.set(pos, { prev: r.move, active: false })
      if (ended()) return
    }
    b.active = true
    $('#st').textContent = 'Your move'
  }

  list()
  b.set(pos, { flip: color === 'black', active: false })
  $('#re').onclick = guard(() => fight(fen, color, rating))
  $('#stop').onclick = () => (over || !moves.length ? go('sparring') : finish('stopped', 'Stopped'))
  await turn()
}
