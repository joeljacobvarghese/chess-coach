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
  mine,
  miniGrid,
  shell,
  state,
  title,
  wireMinis,
  wireTyped,
} from '../core.js'

/* ---------- list ---------- */
const PAGE = 12
let kind = ''
let seen = 0

export async function mistakes() {
  const v = state.view
  const all = await api(mine(`/moments?reviewed=${seen}`))
  if (v !== state.view) return
  const names = Object.fromEntries(state.home.diagnosis.skills.map((s) => [s.key, s.name]))
  const kinds = [...new Set(all.map((m) => m.key))]
  if (!kinds.includes(kind)) kind = ''
  const items = all
    .filter((m) => !kind || m.key === kind)
    .map((m) => ({
      id: m.id,
      fen: m.fen,
      color: m.color,
      arrow: { m: m.played, c: RED },
      title: names[m.key],
      text: `Lost ${Math.round(m.loss)}% on move ${Math.floor(m.ply / 2) + 1} against ${m.opponent}, ${day(m.end_time)}`,
    }))
  shell(
    'mistakes',
    `<div class="gap">${title('My mistakes', 'The turning points in your recent games. Say what you were thinking first, then see the answer.')}
      <div class="row"><div class="chips"><button data-s="0" aria-pressed="${!seen}">To review</button><button data-s="1" aria-pressed="${!!seen}">Reviewed</button></div>
        ${kinds.length > 1 ? `<select id="kind" aria-label="Type of mistake"><option value="">Every type</option>${kinds.map((k) => `<option value="${k}" ${k === kind ? 'selected' : ''}>${esc(names[k])}</option>`).join('')}</select>` : ''}</div>
      <div id="grid"></div></div>`,
  )
  $$('[data-s]').forEach(
    (b) =>
      (b.onclick = () => {
        seen = +b.dataset.s
        kind = ''
        go('mistakes')
      }),
  )
  if ($('#kind'))
    $('#kind').onchange = (e) => {
      kind = e.target.value
      go('mistakes')
    }
  let shown = PAGE
  const grid = () => {
    if (!items.length) {
      $('#grid').innerHTML = seen
        ? '<p>You have not reviewed any mistakes yet.</p>'
        : '<p>No mistakes waiting. Play some games, then choose “Get new games” on the Today page.</p>'
      return
    }
    const part = items.slice(0, shown)
    $('#grid').innerHTML =
      miniGrid(part) +
      (shown < items.length
        ? '<p style="margin-top:18px"><button id="more">Show more</button></p>'
        : '')
    wireMinis($('#grid'), part, (x) => go('mistake/' + x.id))
    if ($('#more'))
      $('#more').onclick = () => {
        shown += PAGE
        grid()
      }
  }
  grid()
}

/* ---------- one mistake ---------- */
const REASONS = [
  ['missed threat', 'I did not see it'],
  ['miscalculated', 'I saw it but got it wrong'],
  ['no plan', 'I had no plan'],
  ['rushed', 'I moved too fast'],
  ['wrong idea', 'I had another idea'],
]
export const mistake = (id) => draw(+id, state.view)
/** The same page as part of the daily session. */
export const reviewMistake = (id, finish) => draw(id, ++state.view, finish)

async function draw(id, v, finish) {
  const d = await api('/moments/' + id)
  if (v !== state.view) return
  const white = d.pos.turn === 'w'
  const played = d.pos.moves[d.played]?.san
  let reason = ''
  let choice = null
  shell(
    finish ? 'today' : 'mistakes',
    `<div class="gap">
      ${title(
        `Move ${d.move} against ${esc(d.opponent)}`,
        `${day(d.date)}. You are ${white ? 'White' : 'Black'} and played <b>${esc(played)}</b> after ${Math.round(d.spent)} seconds.`,
        `<a href="#/game/${encodeURIComponent(d.game)}/${d.ply + 1}">See the whole game</a>`,
      )}
      <div class="play">${boardBox()}
        <div class="card stack side" id="side">
          <div class="stack tight"><h2>What were you thinking?</h2>
            <p class="soft">A sentence is enough. You can also play the move you would choose now.</p></div>
          <textarea id="tx" aria-label="What were you thinking?" maxlength="2000" placeholder="I wanted to attack the king and thought the knight was safe."></textarea>
          <div class="chips">${REASONS.map(([k, n]) => `<button aria-pressed="false" data-c="${k}">${n}</button>`).join('')}</div>
          <p id="now" class="soft"></p>
          <div><button class="main" id="see">Show me what happened</button></div></div></div></div>`,
  )
  const arrow = [{ m: d.played, c: RED }]
  const reset = () => b.set(d.pos, { prev: d.prev, flip: !white, arrows: arrow })
  const b = new Board($('#bd'), {
    onMove: (uci, n) => {
      choice = uci
      $('#now').innerHTML =
        `Now you would play <b>${esc(n.san)}</b>. <button class="link" id="undo">Take it back</button>`
      $('#undo').onclick = () => {
        choice = null
        $('#now').textContent = ''
        reset()
      }
    },
  })
  reset()
  wireTyped(b)
  $$('[data-c]').forEach(
    (x) =>
      (x.onclick = () => {
        reason = reason === x.dataset.c ? '' : x.dataset.c
        $$('[data-c]').forEach((y) => y.setAttribute('aria-pressed', y.dataset.c === reason))
      }),
  )
  $('#see').onclick = guard(async () => {
    const see = $('#see')
    see.disabled = true
    see.textContent = 'Checking…'
    const watch = setInterval(async () => {
      const p = await api(`/moments/${id}/progress`).catch(() => null)
      if (p?.doing && see.disabled) see.textContent = p.doing + '…'
    }, 700)
    let r
    try {
      r = await api(`/moments/${id}/think`, { text: $('#tx').value, category: reason })
    } catch (e) {
      see.disabled = false
      see.textContent = 'Show me what happened'
      throw e
    } finally {
      clearInterval(watch)
    }
    if (v !== state.view) return
    b.set(d.pos, {
      prev: d.prev,
      active: false,
      arrows: [...arrow, { m: r.accept[0] || d.played, c: GREEN }],
    })
    $('#side').innerHTML = answer(
      r,
      choice && d.pos.moves[choice].san,
      r.accept.includes(choice),
      finish,
    )
    $('#go').onclick = guard(async () => {
      if (finish) {
        await finish()
        return go('today')
      }
      const left = await api(mine('/moments'))
      go(left.length ? 'mistake/' + left[0].id : 'mistakes')
    })
  })
}

const answer = (r, san, good, finish) => `
  <div class="note bad"><b class="v num">Winning chance ${r.w0}% → ${r.w1}%</b>${esc(r.explanation)}</div>
  ${san ? `<div class="note ${good ? 'good' : 'tint'}">Your new choice, ${esc(san)}, ${good ? 'is one of the best moves.' : 'is not one of the top moves either. Compare it with the line below.'}</div>` : ''}
  <p class="num"><b>Better:</b> ${esc(r.best)}</p>
  <p class="num"><b>What you allowed:</b> ${esc(r.punish)}</p>
  <div class="note tint"><b class="v">Take this with you</b>${esc(r.takeaway)}</div>
  ${r.question ? `<p><b>Ask yourself:</b> ${esc(r.question)}</p>` : ''}
  ${r.note ? `<p class="soft small">${esc(r.note)}</p>` : ''}
  ${r.plan ? `<div class="stack tight"><h3>Next session</h3><ul class="plan">${r.plan.map((x) => `<li><b>${esc(x.title)}</b> <span class="soft num">× ${x.count}</span><br><span class="soft small">${esc(x.why)}</span></li>`).join('')}</ul></div>` : ''}
  <details><summary>How this was checked</summary><ol>${r.trace.map((t) => `<li><b>${esc(t.agent)}</b> ${esc(t.did)}</li>`).join('')}</ol></details>
  <div><button class="main" id="go">${finish ? 'Continue' : 'Next mistake'}</button></div>`
