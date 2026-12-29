import { Board } from '../board.js'
import {
  $,
  GREEN,
  api,
  boardBox,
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
import { run } from '../puzzle.js'

const AIM = { win: 'Win', draw: 'Hold the draw' }

export async function endgames() {
  const v = state.view
  const x = await api(mine('/endgames'))
  if (v !== state.view) return
  const solved = x.drills.filter((d) => d.solved).length
  const groups = Object.entries(x.groups).map(([key, name]) => ({
    name,
    items: x.drills
      .filter((d) => d.group === key)
      .map((d) => ({
        ...d,
        title: d.name,
        text: AIM[d.goal] + (d.tries && !d.solved ? ', not solved yet' : ''),
        badge: d.solved ? '<span class="tick">Solved</span>' : '',
      })),
  }))
  const m = shell(
    'endgames',
    `<div class="gap">${title(
      'Endgames',
      `The endings that decide games. Play them against Stockfish, which tells you the moment a win or a draw slips. ${solved} of ${x.drills.length} solved.`,
      '<button id="puz">Endgame puzzles</button>',
    )}${groups.map((g, i) => `<section class="stack" data-g="${i}"><h2>${esc(g.name)}</h2>${miniGrid(g.items)}</section>`).join('')}</div>`,
  )
  groups.forEach((g, i) =>
    wireMinis($(`[data-g="${i}"]`, m), g.items, (d) => go('ending/' + d.key)),
  )
  $('#puz').onclick = guard(async () =>
    run(await api(mine('/practice/endgame')), 'Endgame puzzles', { tab: 'endgames' }),
  )
}

export async function drill(key) {
  const v = state.view
  const d = await api('/endgames/' + key)
  if (v !== state.view) return
  const me = d.pos.turn
  const side = me === 'w' ? 'White' : 'Black'
  let moves = [] // everything played, both sides
  let sans = []
  let pos = d.pos
  let clean = true // no hints and nothing taken back
  let recorded = false
  let busy = false

  shell(
    'endgames',
    `<div class="gap"><div class="row between"><h1>${esc(d.name)}</h1><a href="#/endgames">All endgames</a></div>
      <div class="play">${boardBox()}
        <div class="card stack side">
          <div class="stack tight"><h2>${d.goal === 'win' ? `Win this as ${side}` : `Hold the draw as ${side}`}</h2>
            <p class="soft">${d.goal === 'win' ? 'Stockfish defends. Any order of moves is fine as long as it still wins.' : 'Stockfish attacks. Keep the draw for 12 moves.'}</p></div>
          <details><summary>How it works</summary><p>${esc(d.idea)}</p></details>
          <div id="fb" role="status"></div>
          <p class="num moves flat" id="mv"></p>
          <div class="row" id="act"><button id="hint">Hint</button><button id="again">Start again</button></div></div></div></div>`,
  )
  const b = new Board($('#bd'), { onMove: guard(play) })
  const flip = me === 'b'
  b.set(pos, { flip })
  wireTyped(b)

  function list() {
    $('#mv').textContent = sans
      .map((s, i) => {
        const k = i + (me === 'w' ? 0 : 1)
        return k % 2 === 0 ? `${k / 2 + 1}. ${s}` : i === 0 ? `1... ${s}` : s
      })
      .join(' ')
  }
  async function save(ok) {
    if (recorded) return
    recorded = true
    await api(mine('/endgames/' + key), { ok, moves: Math.ceil(moves.length / 2) })
  }

  async function play(uci) {
    const before = pos
    busy = true
    let r
    try {
      r = await api(`/endgames/${key}/move`, { moves: [...moves, uci] })
    } catch (e) {
      if (v === state.view) b.set(before, { prev: moves.at(-1) })
      throw e
    } finally {
      busy = false
    }
    if (v !== state.view) return
    moves.push(uci)
    sans.push(r.san)
    if (r.reply) {
      moves.push(r.reply.uci)
      sans.push(r.reply.san)
    }
    list()
    pos = r.pos
    $('#fb').innerHTML = ''
    if (!r.done) return b.set(pos, { prev: moves.at(-1) })
    b.set(pos, { prev: moves.at(-1), active: false })
    $('#hint').hidden = true
    if (r.ok) {
      if (clean) await save(true)
      if (v !== state.view) return
      $('#fb').innerHTML =
        `<div class="note good"><b class="v">${d.goal === 'win' ? 'Won' : 'Held'}</b>${esc(r.text)} ${clean ? '' : 'Now try it from the start without help.'}</div>`
      return
    }
    await save(false)
    if (v !== state.view) return
    $('#fb').innerHTML =
      `<div class="stack"><div class="note bad"><b class="v">${r.slipped ? 'It slipped' : 'Not this time'}</b>${esc(r.text)}</div>${
        r.slipped
          ? `<p class="num"><b>Main line:</b> ${esc(r.line)}</p><div><button class="main" id="undo">Take it back</button></div>`
          : ''
      }</div>`
    if (r.slipped) {
      b.set(before, {
        prev: moves.at(-2),
        active: false,
        arrows: [{ m: r.best, c: GREEN }],
      })
      $('#undo').onclick = () => {
        clean = false
        moves.pop()
        sans.pop()
        pos = before
        list()
        $('#fb').innerHTML = ''
        $('#hint').hidden = false
        b.set(pos, { prev: moves.at(-1) })
      }
    }
  }
  $('#hint').onclick = guard(async () => {
    if (busy) return
    const n = moves.length
    const h = await api(`/endgames/${key}/hint`, { moves })
    if (v !== state.view || n !== moves.length || !b.active) return
    clean = false
    b.hint = h.move.slice(0, 2)
    b.draw()
  })
  $('#again').onclick = () => go('ending/' + key)
}
