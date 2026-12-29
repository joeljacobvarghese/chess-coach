import { Board } from './board.js'
import {
  $,
  GREEN,
  api,
  boardBox,
  esc,
  go,
  guard,
  link,
  shell,
  state,
  toast,
  wireTyped,
} from './core.js'

const comeback = (next, kind, ok) => {
  if (!next)
    return ok && kind === 'sibling'
      ? 'Solved. This pattern comes back in new positions.'
      : 'Learned. You will not see this one again.'
  const days = Math.max(0, Math.round((next - Date.now() / 1000) / 86400))
  return `You will see this again ${days < 1 ? 'soon' : days === 1 ? 'tomorrow' : `in ${days} days`}.`
}

/**
 * Work through a list of cards. Only the first try counts for the schedule.
 * `done` counts cards already finished in this block, `finish` runs after the last one.
 */
export function run(ids, name, { tab = 'today', back = tab, finish, done = 0 } = {}) {
  if (!ids.length) return toast('Nothing to practise here right now.')
  const v = ++state.view
  clearTimeout(state.timer)
  const results = []
  const total = ids.length + done
  const gone = () => v !== state.view
  let i = 0

  const dots = () =>
    Array.from({ length: total }, (_, k) => {
      const r = results[k - done]
      const mark = k < done ? 'old' : k - done < i ? (r ? 'ok' : 'no') : k - done === i ? 'now' : ''
      return `<i class="${mark}"></i>`
    }).join('')

  const next = guard(async () => {
    if (i >= ids.length) return summary()
    const c = await api('/cards/' + ids[i])
    if (gone()) return
    const threat = c.kind === 'threat'
    const white = threat ? c.pos.turn === 'b' : c.pos.turn === 'w'
    const side = white ? 'White' : 'Black'
    const started = Date.now()
    let step = 0
    let at = c.pos // where the player must move now
    let prev = c.prev
    let hinted = false
    let saved = null // reply from the server once the first try is recorded
    let over = false

    shell(
      tab,
      `<div class="gap">
        <div class="row between"><h1>${esc(name)}</h1><button class="link" id="quit">Stop for now</button></div>
        <div class="dots" role="img" aria-label="Position ${i + done + 1} of ${total}">${dots()}</div>
        <div class="play">${boardBox()}
          <div class="card stack side">
            <div class="stack tight"><h2>${esc(c.ask)}</h2>
              <p>${threat ? `You are ${side}. Play your opponent’s move.` : `${side} to move.`}</p></div>
            <p class="soft small">${esc(c.why)}</p>
            <div id="fb" role="status"></div>
            <div class="row" id="act"></div></div></div></div>`,
    )
    const b = new Board($('#bd'), { onMove: guard(play) })
    b.set(at, { prev, flip: !white })
    wireTyped(b)
    $('#quit').onclick = () => go(back)
    asking()

    function asking() {
      $('#act').innerHTML =
        '<button id="hint">Hint</button><button id="give">Show the answer</button>'
      $('#hint').onclick = guard(async () => {
        const a = await api(`/cards/${c.id}/answer`)
        if (gone() || over) return
        hinted = true
        b.hint = (a.steps[step]?.uci || a.best).slice(0, 2)
        b.draw()
      })
      $('#give').onclick = guard(async () => {
        await save(false)
        await reveal(false, 'The answer')
      })
    }

    async function save(ok) {
      if (saved) return
      results[i] = ok && !hinted
      saved = await api(`/cards/${c.id}/done`, { ok, ms: Date.now() - started, hinted })
    }

    async function play(uci) {
      let r
      try {
        r = await api(`/cards/${c.id}/move`, { uci, step })
      } catch (e) {
        if (!gone()) b.set(at, { prev })
        throw e
      }
      if (gone() || over) return
      if (!r.ok) {
        await save(false)
        if (gone()) return
        $('#fb').innerHTML =
          `<div class="note bad"><b>Not this one.</b> ${r.refute ? `It runs into ${esc(r.refute)}` : 'Look again before you see the answer.'}</div>`
        $('#act').innerHTML =
          '<button class="main" id="retry">Try again</button><button id="give">Show the answer</button>'
        $('#retry').onclick = () => {
          b.set(at, { prev })
          $('#fb').innerHTML = ''
          asking()
        }
        $('#give').onclick = guard(() => reveal(false, 'The answer'))
        $('#retry').focus()
        return
      }
      if (r.done) {
        const first = !saved
        await save(true)
        return reveal(true, !first ? 'Right this time' : hinted ? 'Right, with a hint' : 'Right')
      }
      step = r.step
      at = r.pos
      prev = r.reply
      $('#fb').innerHTML = '<div class="note good">Right. Keep going.</div>'
      setTimeout(() => !gone() && !over && b.set(at, { prev }), 350)
    }

    async function reveal(ok, head) {
      if (over) return
      over = true
      b.active = false
      const a = await api(`/cards/${c.id}/answer`)
      if (gone()) return
      const line = [{ fen: c.pos.fen, uci: c.prev }, ...a.steps]
      const show = (k) => {
        b.set(
          { fen: line[k].fen, moves: {} },
          {
            prev: line[k].uci,
            active: false,
            arrows: k === 0 ? [{ m: a.best, c: GREEN }] : [],
          },
        )
        $('#fb')
          .querySelectorAll('[data-k]')
          .forEach((x) => x.setAttribute('aria-pressed', +x.dataset.k === k))
      }
      const place = c.kind === 'sibling' ? 'puzzle on Lichess' : 'game'
      $('#fb').innerHTML = `<div class="stack">
          <div class="note ${ok ? 'good' : 'bad'}"><b class="v">${head}</b>${esc(a.text)}</div>
          <div class="stack tight"><b class="small">Step through the solution</b>
            <div class="chips"><button data-k="0">Start</button>${a.steps.map((s, k) => `<button data-k="${k + 1}">${esc(s.san)}</button>`).join('')}</div></div>
          ${a.played ? `<p class="num soft">In your game: ${esc(a.played)}</p>` : ''}
          <p class="soft small">${comeback(saved.next, c.kind, ok)} ${a.url ? `<a href="${link(a.url)}" target="_blank" rel="noreferrer">Open the ${place}</a>` : ''}</p></div>`
      $('#fb')
        .querySelectorAll('[data-k]')
        .forEach((x) => (x.onclick = () => show(+x.dataset.k)))
      if (!ok) show(0)
      $('#act').innerHTML =
        `<button class="main" id="next">${i + 1 < ids.length ? 'Next position' : 'Finish'}</button>`
      $('#next').onclick = () => {
        i++
        next()
      }
      $('#next').focus()
    }
  })

  function summary() {
    const right = results.filter(Boolean).length
    const missed = ids.filter((_, k) => !results[k])
    shell(
      tab,
      `<div class="gap">
        <h1>${right} of ${results.length} on the first try</h1>
        <p class="soft">${missed.length ? 'The ones you missed come back soon, spaced out so they stick.' : 'A clean sheet. The next ones will be a little harder.'}</p>
        <div class="row"><button class="main" id="ok">Continue</button>${missed.length ? '<button id="redo">Go over the ones you missed</button>' : ''}</div></div>`,
    )
    const leave = guard(async () => {
      if (finish) await finish()
      go(back)
    })
    $('#ok').onclick = leave
    if (missed.length) $('#redo').onclick = () => run(missed, name, { tab, back, finish })
  }
  next()
}
