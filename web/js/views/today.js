import {
  $,
  $$,
  api,
  drawMini,
  esc,
  go,
  guard,
  jobBar,
  loadHome,
  mine,
  plural,
  shell,
  state,
  title,
  wireSync,
} from '../core.js'
import { run } from '../puzzle.js'
import { badge } from './games.js'
import { reviewMistake } from './mistakes.js'

export async function today() {
  const v = state.view
  const h = await loadHome()
  if (v !== state.view) return
  if (!h.diagnosis) return waiting(h, v)
  const s = h.session
  const at = s.blocks.findIndex((b) => !b.done)
  const up = s.blocks[at]
  const focus = h.diagnosis.skills.find((x) => x.key === h.focus.key)
  const finished = s.blocks.filter((b) => b.done).length

  const m = shell(
    'today',
    `<div class="gap">
      ${title(
        up ? 'Today’s training' : 'Done for today',
        `${finished} of ${s.blocks.length} parts done. This week’s focus is ${esc(focus.name.toLowerCase())}.`,
        h.job?.busy ? '' : '<button data-sync>Get new games</button>',
      )}
      ${jobBar(h.job)}
      ${h.tilt ? '<div class="note bad">You lost your last two games. Take a break or do your puzzles before you queue again.</div>' : ''}
      <div class="two">
        <div class="stack wide">${up ? upNext(up, at) : ''}${sheet(s.blocks, at)}
          <div class="row"><button data-warm>Warm up before a game</button><button class="link" data-new>Build a new session</button></div></div>
        <div class="stack wide">${rating(h)}${week(h)}${recent(h.recent)}
          <section class="card stack tight"><h2>This week’s rule</h2><p>${esc(focus.rule)}</p>
            ${h.diagnosis.habits.map((x) => `<details><summary>${esc(x.name)}</summary><p class="soft">${esc(x.what)} ${esc(x.rule)}</p></details>`).join('')}</section></div></div></div>`,
  )

  const start = guard(async (b) => {
    const finish = () => api(mine(`/session/${b.key}`), {})
    if (b.key === 'play') {
      await finish()
      return go('today')
    }
    if (b.moment) return reviewMistake(b.moment, finish)
    run(b.left, b.title, { finish, done: b.cards.length - b.left.length })
  })
  $$('[data-b]', m).forEach((x) => (x.onclick = () => start(s.blocks[x.dataset.b])))
  $('[data-warm]').onclick = guard(async () => run(await api(mine('/practice/warmup')), 'Warm-up'))
  $('[data-new]').onclick = guard(async () => {
    if (finished && !confirm('Build a new session? Today’s ticks are cleared.')) return
    await api(mine('/session/new'), {})
    go('today')
  })
  wireSync('today')
  if (h.job?.busy) poll(v)
  const spot = $('#peek')
  if (spot) {
    const x = up.moment ? await api('/moments/' + up.moment) : await api('/cards/' + up.left[0])
    if (v !== state.view) return
    const black = x.kind === 'threat' ? x.pos.turn === 'w' : x.pos.turn === 'b'
    drawMini(spot, x.pos.fen, black ? 'black' : 'white')
  }
}

const amount = (b) =>
  b.cards
    ? b.left.length < b.cards.length && b.left.length
      ? `${b.cards.length - b.left.length} of ${b.cards.length} done. `
      : `${plural(b.cards.length, 'position')}. `
    : ''

function upNext(b, at) {
  const half = b.cards && b.left.length < b.cards.length
  const label = b.key === 'play' ? 'I played it' : half ? 'Continue' : 'Start'
  return `<section class="hero">${b.key === 'play' ? '' : '<div class="board mini" id="peek"></div>'}
    <div class="stack"><span class="soft">Up next</span><h2>${esc(b.title)}</h2><p>${amount(b)}${esc(b.why)}</p>
      ${half ? `<div class="bar"><i style="width:${100 - (100 * b.left.length) / b.cards.length}%"></i></div>` : ''}
      <div><button class="main big" data-b="${at}">${label}</button></div></div></section>`
}

const sheet = (blocks, at) =>
  `<ol class="sheet">${blocks
    .map(
      (
        b,
        i,
      ) => `<li class="${b.done ? 'done' : i === at ? 'now' : ''}"><span class="n">${b.done ? '✓' : i + 1}</span>
      <div><h3>${esc(b.title)}</h3><p>${amount(b)}${i === at ? '' : esc(b.why)}</p></div>
      ${b.done ? '<span class="soft small">Done</span>' : i === at ? '' : `<button data-b="${i}">${b.key === 'play' ? 'I played it' : 'Start'}</button>`}</li>`,
    )
    .join('')}</ol>`

function rating(h) {
  const r = h.diagnosis.ratings.map((x) => x.rating)
  const old = r.at(-4) ?? r[0]
  const now = h.diagnosis.rating
  const change = now - old
  const left = Math.max(0, h.user.target - now)
  return `<section class="card stack tight"><h2>${esc(h.user.tc_label)} rating</h2>
    <p class="big-num num">${now} <span class="small ${change < 0 ? 'down' : 'up'}">${change < 0 ? '−' : '+'}${Math.abs(change)} over about 30 games</span></p>
    <p class="soft">${left ? `${left} points to your target of ${h.user.target}.` : `You reached your target of ${h.user.target}.`}</p></section>`
}

function week(h) {
  const most = Math.max(10, ...h.week.map((d) => d.n))
  const total = h.week.reduce((a, d) => a + d.n, 0)
  return `<section class="card stack tight"><h2>This week</h2>
    <div class="week">${h.week.map((d) => `<div title="${plural(d.n, 'position')}"><i style="height:${d.n ? 12 + (44 * d.n) / most : 3}px" class="${d.n ? 'on' : ''}"></i><span>${esc(d.day)}</span></div>`).join('')}</div>
    <p class="soft small">${total ? `${plural(total, 'position')} practised${h.streak > 1 ? `, ${h.streak} days in a row` : ''}.` : 'No practice yet this week.'}</p></section>`
}

const recent = (games) =>
  games.length
    ? `<section class="card stack tight"><h2>Latest games</h2><ul class="list">${games
        .map(
          (g) =>
            `<li><a href="#/game/${encodeURIComponent(g.id)}">${badge(g)}<span>${esc(g.opponent)} <span class="soft num">${g.opp_rating}</span></span><span class="soft small">${g.mistakes == null ? 'Not checked' : plural(g.mistakes, 'mistake')}</span></a></li>`,
        )
        .join('')}</ul></section>`
    : ''

function waiting(h, v) {
  shell(
    'today',
    `<div class="gap">${title('Getting to know your games', '', h.job?.busy ? '' : '<button data-sync>Get new games</button>')}${jobBar(h.job)}
      <p class="soft">Stockfish checks up to 200 of your games on this computer. Your first report appears after about 40 games, and the rest continues while you train.</p></div>`,
  )
  wireSync('today')
  if (h.job?.busy) poll(v)
}

function poll(v) {
  const had = !!state.home.diagnosis
  clearTimeout(state.timer)
  state.timer = setTimeout(async () => {
    const h = await api(mine('/home')).catch(() => null)
    if (v !== state.view) return
    if (h && (!h.job?.busy || (!had && h.diagnosis))) return go('today')
    if (h && $('#job')) $('#job').outerHTML = jobBar(h.job)
    poll(v)
  }, 2000)
}
