import { Board } from '../board.js'
import {
  $,
  $$,
  GREEN,
  RED,
  api,
  esc,
  guard,
  link,
  mine,
  pct,
  shell,
  state,
  title,
} from '../core.js'
import { run } from '../puzzle.js'

const as = (white) => `<span class="soft small">as ${white ? 'White' : 'Black'}</span>`

export async function openings() {
  const v = state.view
  const o = await api(mine('/openings'))
  if (v !== state.view) return
  let color = 'white'
  let moves = []
  shell(
    'openings',
    `<div class="gap">${title('Openings', 'What you actually play, and how it goes.', '<button class="main" id="train">Practise my openings</button>')}
      <div class="play">
        <div><div id="bd"></div>
          <div class="row steps"><button id="back">Back a move</button><button id="reset">Start again</button>
            <select id="color" aria-label="Which colour"><option value="white">My games as White</option><option value="black">My games as Black</option></select></div></div>
        <div class="card stack side" id="info"></div></div>
      <div class="two even">
        <section class="card stack"><h2>Early mistakes you keep making</h2>${leaks(o.leaks)}</section>
        <section class="card stack"><h2>Results by opening</h2>${results(o.lines)}</section></div></div>`,
  )
  const b = new Board($('#bd'), {
    onMove: (uci) => {
      moves.push(uci)
      draw()
    },
  })
  const draw = guard(async () => {
    const x = await api(mine(`/explore?color=${color}&moves=${moves.join(',')}`))
    if (v !== state.view) return
    b.set(x.pos, { prev: x.prev, flip: color === 'black' })
    $('#back').disabled = !moves.length
    const heading = x.name && moves.length ? x.name : 'Your games, move by move'
    $('#info').innerHTML = `<div class="stack tight"><h2>${esc(heading)}</h2>
        <p class="num">${esc(x.line) || '<span class="soft">Starting position</span>'}</p></div>${
          x.games
            ? `<p class="soft">${x.games} games, score ${pct(x.score)}. ${x.mine ? 'Your move.' : 'Your opponent’s move.'}</p>
              <table><thead><tr><th>${x.mine ? 'You play' : 'They play'}</th><th class="r">Games</th><th class="r">Your score</th></tr></thead>
              <tbody>${x.moves
                .slice(0, 9)
                .map(
                  (m) =>
                    `<tr><td><button class="link" data-u="${m.uci}">${esc(m.san)}</button></td><td class="r">${m.n}</td><td class="r">${pct(m.score)}</td></tr>`,
                )
                .join('')}</tbody></table>`
            : '<p class="soft">You have not reached this position.</p>'
        }`
    $$('[data-u]').forEach(
      (a) =>
        (a.onclick = () => {
          moves.push(a.dataset.u)
          draw()
        }),
    )
  })
  $('#back').onclick = () => {
    moves.pop()
    draw()
  }
  $('#reset').onclick = () => {
    moves = []
    draw()
  }
  $('#color').onchange = (e) => {
    color = e.target.value
    moves = []
    draw()
  }
  $('#train').onclick = guard(async () =>
    run(await api(mine('/practice/openings')), 'Your openings', { tab: 'openings' }),
  )
  $$('[data-l]').forEach(
    (x) =>
      (x.onclick = guard(async () => {
        const l = o.leaks[x.dataset.l]
        const pos = await api('/legal?fen=' + encodeURIComponent(l.fen))
        if (v !== state.view) return
        b.set(pos, {
          flip: !l.white,
          active: false,
          arrows: [
            { m: l.move, c: RED },
            { m: l.best, c: GREEN },
          ],
        })
        $('#back').disabled = true
        $('#info').innerHTML = `<h2>${esc(l.best_san)} instead of ${esc(l.san)}</h2>
          <p>You have had this position ${l.seen} times. ${esc(l.san)} (red) gave up ${l.loss}% winning chance. ${esc(l.best_san)} (green) is better.</p>
          <p><a href="${link(l.url)}" target="_blank" rel="noreferrer">Open a game where it happened</a></p>`
        $('#bd').scrollIntoView({ behavior: 'smooth', block: 'center' })
      })),
  )
  await draw()
}

const leaks = (rows) =>
  rows.length
    ? `<div class="scroll"><table>
      <thead><tr><th>You played</th><th>Better</th><th class="r">Chance lost</th><th class="r">Position seen</th><th></th></tr></thead>
      <tbody>${rows
        .slice(0, 10)
        .map(
          (l, i) =>
            `<tr><td class="num"><b>${esc(l.san)}</b> ${as(l.white)}</td><td class="num">${esc(l.best_san)}</td><td class="r">${l.loss}%</td><td class="r">${l.seen}×</td><td class="r"><button data-l="${i}" aria-label="Show ${esc(l.san)}">Show</button></td></tr>`,
        )
        .join('')}</tbody></table></div>`
    : '<p class="soft">None found yet.</p>'

const results = (rows) => `<div class="scroll"><table>
    <thead><tr><th>Opening</th><th class="r">Games</th><th class="r">Score</th></tr></thead>
    <tbody>${rows
      .slice(0, 12)
      .map(
        (l) =>
          `<tr><td>${esc(l.name)} ${as(l.color === 'white')}</td><td class="r">${l.n}</td><td class="r">${pct(l.score)}</td></tr>`,
      )
      .join('')}</tbody></table></div>
  <p class="soft small">Under about 40 games, a score can easily be luck.</p>`
