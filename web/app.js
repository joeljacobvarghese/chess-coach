import { Board } from './board.js'
const $ = (s, r = document) => r.querySelector(s),
  $$ = (s, r = document) => [...r.querySelectorAll(s)]
const esc = (s) =>
  String(s ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
const link = (u) => (/^https:\/\/(www\.chess\.com|lichess\.org)\//.test(u || '') ? esc(u) : '#')
const pct = (x) => Math.round(x * 100) + '%',
  mmss = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`
const day = (t) =>
  new Date(t * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short' })
const api = async (path, body, method) => {
  let r
  try {
    r = await fetch(
      '/api' + path,
      body !== undefined || method
        ? {
            method: method || 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body ?? {}),
          }
        : {},
    )
  } catch {
    throw Error('The app is not running. Start it again with: python run.py')
  }
  const j = await r.json().catch(() => ({}))
  if (!r.ok)
    throw Error(
      typeof j.detail === 'string'
        ? j.detail
        : 'That did not work. Check what you entered and try again.',
    )
  return j
}
const toast = (t) => {
  const e = $('#toast')
  e.textContent = t
  e.style.display = 'block'
  clearTimeout(toast.t)
  toast.t = setTimeout(() => (e.style.display = 'none'), 4500)
}
const guard =
  (f) =>
  async (...a) => {
    try {
      return await f(...a)
    } catch (e) {
      toast(e.message)
    }
  }
const GREEN = '#1c7a4c',
  RED = '#c2402f'
let uid = +localStorage.uid || null,
  home = null,
  sys = {},
  view = 0,
  timer = null
const TABS = [
  ['today', 'Today'],
  ['report', 'Weaknesses'],
  ['review', 'My mistakes'],
  ['openings', 'Openings'],
  ['spar', 'Sparring'],
  ['progress', 'Progress'],
  ['coach', 'Coach'],
]

/* ---------- shell ---------- */
function shell(tab, html) {
  $('#app').innerHTML = `<div id="shell"><nav aria-label="Main">
      <div class="who"><b>${esc(home?.user.username)}</b><span class="soft small">${esc(home?.user.tc_label)} · ${home?.diagnosis?.rating ?? '…'} → ${home?.user.target}</span></div>
  ${TABS.map(([k, n]) => `<a href="#/${k}" ${k === tab ? 'aria-current="page"' : ''}>${n}</a>`).join('')}<a class="foot m" href="#/players">Players and settings</a></nav><main id="main">${html}</main></div>`
  return $('#main')
}
const jobBar = (j) =>
  !j
    ? ''
    : j.error
      ? `<div class="note bad row between"><span>${esc(j.error)}</span><button data-sync>Try again</button></div>`
      : j.busy
        ? `<div class="job" id="job"><b>${esc(j.stage)}</b>${
            j.total
              ? ` <span class="soft num">${j.done} of ${j.total}</span>
          <div class="bar"><i style="width:${(100 * j.done) / j.total}%"></i></div>`
              : ''
          }</div>`
        : ''
const loadHome = async () => (home = await api(`/users/${uid}/home`))
const boardBox = (extra = '') =>
  `<div>
    <div id="bd"></div>${extra}
    <form id="typed" class="row small" style="margin-top:10px"><label for="tm" class="soft" style="margin:0;font-weight:400">Or type a move</label><input id="tm" autocomplete="off" style="width:110px" placeholder="Nf3"></form></div>`
const wireTyped = (b) =>
  ($('#typed').onsubmit = (e) => {
    e.preventDefault()
    if (b.type($('#tm').value)) $('#tm').value = ''
    else toast(b.active ? 'That move is not possible here.' : 'Wait for your turn.')
  })

/* ---------- players ---------- */
async function players() {
  const us = await api('/users')
  home = home || null
  let pick = null,
    list = []
  $('#app').innerHTML = `<div class="start gap">
      <div class="stack">
      <h1>Chess coach</h1>
      <p class="soft">Training built from your own games.</p></div>
  ${
    us.length
      ? `<section class="stack"><h2>Players</h2>${us
          .map(
            (u) => `<div class="card stack">
              <div class="row between">
              <div><b>${esc(u.username)}</b>
              <div class="soft small">${u.site === 'lichess' ? 'Lichess' : 'Chess.com'} ${esc(u.tc_label)}, rated ${u.rating ?? '…'}</div></div><button class="main" data-open="${u.id}">Open</button></div>
   <details>
     <summary>Settings</summary>
     <form class="stack" data-edit="${u.id}" style="margin-top:12px">
     <div class="row">
     <div style="flex:1"><label for="t${u.id}">Target rating</label><input id="t${u.id}" name="target" type="number" min="200" max="3200" value="${u.target}"></div>
     <div style="flex:1"><label for="h${u.id}">Hours a week</label><input id="h${u.id}" name="hours" type="number" min="0.5" max="60" step="0.5" value="${u.hours}"></div></div>
     <div class="row between"><button>Save settings</button><button type="button" class="link" data-del="${u.id}" style="color:var(--bad)">Delete this player</button></div></form></details></div>`,
          )
          .join('')}</section>`
      : ''
  }
  <section class="card stack">
    <h2>${us.length ? 'Add a player' : 'Whose games should I look at?'}</h2>
    <form id="find" class="stack">
    <div><label for="site">Where you play</label><select id="site"><option value="chesscom">Chess.com</option><option value="lichess">Lichess</option></select></div>
    <div><label for="un">Username</label><input id="un" autocomplete="off" spellcheck="false" required></div><button class="main">Find my games</button></form>
    <div id="step2"></div></section></div>`
  $$('[data-open]').forEach((b) => (b.onclick = () => open(+b.dataset.open)))
  $$('[data-edit]').forEach(
    (f) =>
      (f.onsubmit = guard(async (e) => {
        e.preventDefault()
        await api(
          '/users/' + f.dataset.edit,
          { target: +f.target.value, hours: +f.hours.value },
          'PATCH',
        )
        toast('Settings saved.')
      })),
  )
  $$('[data-del]').forEach(
    (b) =>
      (b.onclick = guard(async () => {
        const u = us.find((x) => x.id == b.dataset.del)
        if (
          !confirm(
            `Delete ${u.username} and all their training history from this computer? This cannot be undone.`,
          )
        )
          return
        await api('/users/' + u.id, undefined, 'DELETE')
        if (uid === u.id) {
          uid = null
          home = null
          localStorage.removeItem('uid')
        }
        players()
      })),
  )
  const open = (id) => {
    uid = id
    localStorage.uid = id
    home = null
    location.hash = '#/today'
    route()
  }
  $('#find').onsubmit = guard(async (e) => {
    e.preventDefault()
    const b = $('#find button')
    b.disabled = true
    b.textContent = 'Looking…'
    $('#step2').innerHTML = ''
    try {
      list = await api('/lookup', { site: $('#site').value, username: $('#un').value })
    } finally {
      b.disabled = false
      b.textContent = 'Find my games'
    }
    pick = list[0]
    $('#step2').innerHTML = `<form id="make" class="stack">
        <div><label>Which time control do you want to improve?</label>
        <div class="pick">${list.map((x, i) => `<button type="button" data-i="${i}" aria-pressed="${!i}"><b>${esc(x.label)}</b><span class="soft num">${x.games} games, rated ${x.rating}</span></button>`).join('')}</div></div>
        <div class="row">
        <div style="flex:1"><label for="tg">Target rating</label><input id="tg" type="number" min="200" max="3200" required></div>
        <div style="flex:1"><label for="hr">Hours a week</label><input id="hr" type="number" min="0.5" max="60" step="0.5" value="5" required></div></div><button class="main">Start my diagnosis</button></form>`
    const sync = () => {
      $('#tg').value = Math.round((pick.rating + 200) / 50) * 50
      $$('.pick button').forEach((b, i) => b.setAttribute('aria-pressed', list[i] === pick))
    }
    sync()
    $$('.pick button').forEach(
      (b) =>
        (b.onclick = () => {
          pick = list[b.dataset.i]
          sync()
        }),
    )
    $('#make').onsubmit = guard(async (e) => {
      e.preventDefault()
      open(
        (
          await api('/users', {
            site: $('#site').value,
            username: $('#un').value,
            tc: pick.tc,
            rating: pick.rating,
            target: +$('#tg').value,
            hours: +$('#hr').value,
          })
        ).id,
      )
    })
  })
}

/* ---------- today ---------- */
async function today() {
  const v = view,
    h = await loadHome()
  if (v !== view) return
  const d = h.diagnosis,
    s = h.session,
    next = s?.blocks.findIndex((b) => !b.done),
    f = d?.skills.find((x) => x.key === h.focus?.key)
  const m = shell(
    'today',
    `<div class="gap">
      <header class="row between">
      <div class="stack" style="gap:4px">
      <h1>${s ? (next < 0 ? 'Done for today' : 'Today’s training') : 'Getting to know your games'}</h1>${s ? `<p class="soft">About ${s.minutes} minutes${h.streak > 1 ? `, day ${h.streak} in a row` : ''}. Focus this week: ${esc(f?.name.toLowerCase())}.</p>` : ''}</div>${h.job?.busy ? '' : '<button data-sync>Get new games</button>'}</header>
  ${jobBar(h.job)}${h.tilt ? '<div class="note bad">You lost your last two games. Take a break or do your puzzles before you queue again.</div>' : ''}
  ${
    s
      ? `<ol class="sheet">${s.blocks
          .map(
            (b, i) => `<li class="${b.done ? 'done' : ''}"><span class="n">${i + 1}.</span>
        <div>
        <h3>${esc(b.title)}</h3>
        <p>${b.cards ? `${b.cards.length} position${b.cards.length === 1 ? '' : 's'}. ` : ''}${esc(b.why)}</p></div>${b.done ? '<span class="soft small">Done</span>' : `<button class="${i === next ? 'main' : ''}" data-b="${i}">${b.key === 'play' ? 'I played it' : 'Start'}</button>`}</li>`,
          )
          .join('')}</ol>
  <div class="row"><button data-warm>Warm up before a game</button><button class="link" data-new>Build a new session</button></div>
  <section class="card stack">
    <h2>This week’s rule</h2>
    <p>${esc(f?.rule)}</p>${d.habits.map((x) => `<p class="soft"><b style="color:var(--ink)">${esc(x.name)}.</b> ${esc(x.what)} ${esc(x.rule)}</p>`).join('')}</section>`
      : `<p class="soft">Stockfish checks up to 200 of your games on this computer. Your first report appears after about 40 games, and the rest continues while you train.</p>`
  }</div>`,
  )
  $$('[data-b]', m).forEach(
    (b) =>
      (b.onclick = guard(async () => {
        const x = s.blocks[b.dataset.b],
          fin = async () => {
            await api(`/users/${uid}/session/${x.key}`, {})
            location.hash = '#/today'
            route()
          }
        if (x.key === 'play') return fin()
        if (x.moment) return moment(x.moment, fin)
        run(x.cards, x.title, fin, 'today')
      })),
  )
  if (s) {
    $('[data-warm]').onclick = guard(async () =>
      run(await api(`/users/${uid}/practice/warmup`), 'Warm-up', null, 'today'),
    )
    $('[data-new]').onclick = guard(async () => {
      await api(`/users/${uid}/session/new`, {})
      route()
    })
  }
  wireSync()
  if (h.job?.busy) poll(v, !d)
}
const wireSync = () =>
  $$('[data-sync]').forEach(
    (b) =>
      (b.onclick = guard(async () => {
        await api(`/users/${uid}/sync`, {})
        route()
      })),
  )
function poll(v, waiting) {
  clearTimeout(timer)
  timer = setTimeout(
    guard(async () => {
      if (v !== view) return
      const h = await api(`/users/${uid}/home`)
      if (v !== view) return
      if (!h.job?.busy || (waiting && h.diagnosis)) return route()
      const j = $('#job')
      if (j) j.outerHTML = jobBar(h.job)
      poll(v, waiting)
    }),
    2000,
  )
}

/* ---------- puzzle runner ---------- */
async function run(ids, title, fin, tab) {
  if (!ids.length) return toast('Nothing to practise here right now.')
  const res = [],
    v = ++view
  clearTimeout(timer)
  let i = 0
  const step = guard(async () => {
    if (i >= ids.length) return end()
    const c = await api('/cards/' + ids[i])
    if (v !== view) return
    const white = c.kind === 'threat' ? c.pos.turn === 'b' : c.pos.turn === 'w'
    let st = 0,
      hinted = false,
      t0 = Date.now(),
      over = false
    const m = shell(
      tab,
      `<div class="gap">
        <div class="row between">
        <h1>${esc(title)}</h1><button class="link" id="quit">Stop</button></div>
        <div class="dots" aria-label="Position ${i + 1} of ${ids.length}">${ids.map((_, k) => `<i class="${k < i ? (res[k] ? 'ok' : 'no') : k === i ? 'now' : ''}"></i>`).join('')}</div>
    <div class="play">${boardBox()}
      <div class="stack">
      <h2>${esc(c.ask)}</h2>
      <p>${c.kind === 'threat' ? `You are ${white ? 'White' : 'Black'}. Play your opponent’s move.` : `${white ? 'White' : 'Black'} to move.`}</p>
      <p class="soft">${esc(c.why)}</p>
      <div id="fb"></div>
      <div class="row" id="act"><button id="hint">Hint</button><button id="give">Show the answer</button></div></div></div></div>`,
    )
    const b = new Board($('#bd'), { onMove: guard(play) })
    b.set(c.pos, { prev: c.prev, flip: !white })
    wireTyped(b)
    $('#quit').onclick = () => {
      location.hash = '#/' + tab
      route()
    }
    $('#hint').onclick = guard(async () => {
      hinted = true
      const a = await api(`/cards/${c.id}/answer`)
      if (st === 0) {
        b.hint = a.best.slice(0, 2)
        b.draw()
      } else toast('Look for a check or a capture that keeps up the attack.')
    })
    $('#give').onclick = () => finish(false, 'The answer')
    async function play(uci) {
      let r
      try {
        r = await api(`/cards/${c.id}/move`, { uci, step: st })
      } catch (e) {
        b.set(c.pos, { prev: c.prev })
        throw e
      }
      if (v !== view || over) return
      if (r.ok && !r.done) {
        st = r.step
        $('#fb').innerHTML = '<div class="note good">Right. Keep going.</div>'
        return setTimeout(() => v === view && !over && b.set(r.pos, { prev: r.reply }), 350)
      }
      finish(r.ok, r.ok ? (hinted ? 'Right, with a hint' : 'Right') : 'Not this one')
    }
    async function finish(ok, head) {
      if (over) return
      over = true
      b.active = false
      res[i] = ok && !hinted
      const a = await api(`/cards/${c.id}/answer`),
        n = await api(`/cards/${c.id}/done`, { ok, ms: Date.now() - t0, hinted })
      if (v !== view) return
      if (!ok) b.set(c.pos, { prev: c.prev, active: false, arrows: [{ m: a.best, c: GREEN }] })
      const days = n.next ? Math.max(0, Math.round((n.next - Date.now() / 1000) / 86400)) : null
      $('#fb').innerHTML = `<div class="stack">
          <div class="note ${ok ? 'good' : 'bad'}"><b class="v">${head}</b>${esc(a.text)}</div>
          <p class="num"><b>Best line:</b> ${esc(a.line)}</p>${a.played ? `<p class="num soft">In your game: ${esc(a.played)}</p>` : ''}
          <p class="soft small">${n.next ? `You will see this again ${days < 1 ? 'soon' : days === 1 ? 'tomorrow' : `in ${days} days`}.` : ok && c.kind === 'sibling' ? 'Solved. This pattern comes back in new positions.' : 'Learned. This one is retired.'} ${a.url ? `<a href="${link(a.url)}" target="_blank" rel="noreferrer">Open the ${c.kind === 'sibling' ? 'puzzle on Lichess' : 'game'}</a>` : ''}</p></div>`
      $('#act').innerHTML =
        `<button class="main" id="next">${i + 1 < ids.length ? 'Next position' : 'Finish'}</button>`
      $('#next').onclick = () => {
        i++
        step()
      }
      $('#next').focus()
    }
  })
  const end = () => {
    const ok = res.filter(Boolean).length
    shell(
      tab,
      `<div class="gap">
        <h1>${ok} of ${res.length} on the first try</h1>
        <p class="soft">${ok === res.length ? 'A clean sheet. The next ones will be a little harder.' : 'The ones you missed come back soon, spaced out so they stick.'}</p>
        <div><button class="main" id="ok">Continue</button></div></div>`,
    )
    $('#ok').onclick = guard(async () => {
      if (fin) await fin()
      else {
        location.hash = '#/' + tab
        route()
      }
    })
  }
  step()
}

/* ---------- a moment from your game ---------- */
const CATS = [
  ['missed threat', 'I did not see it'],
  ['miscalculated', 'I saw it but got it wrong'],
  ['no plan', 'I had no plan'],
  ['rushed', 'I moved too fast'],
  ['wrong idea', 'I had another idea'],
]
async function moment(id, fin) {
  const v = ++view,
    d = await api('/moments/' + id)
  if (v !== view) return
  let cat = '',
    mine = null
  const white = d.pos.turn === 'w',
    san = d.pos.moves[d.played]?.san
  shell(
    'review',
    `<div class="gap">
      <div class="stack" style="gap:4px">
      <h1>Move ${d.move} against ${esc(d.opponent)}</h1>
      <p class="soft">${day(d.date)}. You are ${white ? 'White' : 'Black'} and played <b style="color:var(--ink)">${esc(san)}</b> after ${Math.round(d.spent)} seconds.</p></div>
      <div class="play">${boardBox()}
      <div class="stack" id="side">
      <h2>What were you thinking?</h2>
      <p class="soft">A sentence is enough. You can also play the move you would choose now.</p><textarea id="tx" aria-label="What were you thinking?" maxlength="2000" placeholder="I wanted to attack the king and thought the knight was safe."></textarea>
      <div class="chips">${CATS.map(([k, n]) => `<button aria-pressed="false" data-c="${k}">${n}</button>`).join('')}</div>
      <p id="now" class="soft"></p>
      <div><button class="main" id="see">Show me what happened</button></div></div></div></div>`,
  )
  const b = new Board($('#bd'), {
    onMove: (u, n) => {
      mine = u
      $('#now').innerHTML =
        `Now you would play <b style="color:var(--ink)">${esc(n.san)}</b>. <button class="link" id="undo">Take it back</button>`
      $('#undo').onclick = () => {
        mine = null
        $('#now').textContent = ''
        b.set(d.pos, { prev: d.prev })
      }
    },
  })
  b.set(d.pos, { prev: d.prev, flip: !white, arrows: [{ m: d.played, c: RED }] })
  wireTyped(b)
  $$('[data-c]').forEach(
    (x) =>
      (x.onclick = () => {
        cat = cat === x.dataset.c ? '' : x.dataset.c
        $$('[data-c]').forEach((y) => y.setAttribute('aria-pressed', y.dataset.c === cat))
      }),
  )
  $('#see').onclick = guard(async () => {
    const s = $('#see')
    s.disabled = true
    s.textContent = 'Checking…'
    let r
    const tick = setInterval(async () => {
      const p = await api(`/moments/${id}/progress`).catch(() => null)
      if (p?.doing && s.disabled) s.textContent = p.doing + '…'
    }, 700)
    try {
      r = await api(`/moments/${id}/think`, { text: $('#tx').value, category: cat })
    } catch (e) {
      s.disabled = false
      s.textContent = 'Show me what happened'
      throw e
    } finally {
      clearInterval(tick)
    }
    if (v !== view) return
    b.set(d.pos, {
      prev: d.prev,
      active: false,
      arrows: [
        { m: d.played, c: RED },
        { m: r.accept[0] || d.played, c: GREEN },
      ],
    })
    $('#side').innerHTML =
      `<div class="note bad"><b class="v num">Winning chance ${r.w0}% → ${r.w1}%</b>${esc(r.explanation)}</div>${mine ? `<div class="note ${r.accept.includes(mine) ? 'good' : 'tint'}">${r.accept.includes(mine) ? `Your new choice, ${esc(d.pos.moves[mine].san)}, is one of the best moves.` : `Your new choice, ${esc(d.pos.moves[mine].san)}, is not one of the top moves either. Compare it with the line below.`}</div>` : ''}
        <p class="num"><b>Better:</b> ${esc(r.best)}</p>
        <p class="num"><b>What you allowed:</b> ${esc(r.punish)}</p>
        <div class="note tint"><b class="v">Take this with you</b>${esc(r.takeaway)}</div>${r.question ? `<p><b>Ask yourself:</b> ${esc(r.question)}</p>` : ''}${r.note ? `<p class="soft small">${esc(r.note)}</p>` : ''}${
          r.plan
            ? `<div class="stack">
        <h3>Next session</h3>
        <ul>${r.plan.map((b) => `<li><b>${esc(b.title)}</b>, ${b.count} position${b.count === 1 ? '' : 's'}. ${esc(b.why)}</li>`).join('')}</ul></div>`
            : ''
        }
        <details>
        <summary>How this was checked</summary>
        <ol>${r.trace.map((t) => `<li><b>${esc(t.agent)}</b> ${esc(t.did)}</li>`).join('')}</ol></details>
        <div class="row"><button class="main" id="go">${fin ? 'Continue' : 'Next mistake'}</button><a href="${link(d.url)}" target="_blank" rel="noreferrer">Open the game</a></div>`
    $('#go').onclick = guard(async () => {
      if (fin) return fin()
      const n = await api(`/users/${uid}/moments`)
      n.length ? moment(n[0].id) : ((location.hash = '#/review'), route())
    })
  })
}
async function review() {
  const v = view,
    L = await api(`/users/${uid}/moments`),
    old = await api(`/users/${uid}/moments?reviewed=1`)
  if (v !== view) return
  const names = Object.fromEntries((home.diagnosis?.skills || []).map((s) => [s.key, s.name]))
  const T = (x) =>
    `<div class="scroll">
      <table>
      <thead>
      <tr>
      <th>Date</th>
      <th>Opponent</th>
      <th>What happened</th>
      <th class="r">Move</th>
      <th class="r">Chance lost</th>
      <th></th></tr></thead>
      <tbody>${x
        .map(
          (m) => `<tr>
      <td>${day(m.end_time)}</td>
      <td>${esc(m.opponent)}</td>
      <td>${esc(names[m.key])}</td>
      <td class="r">${Math.floor(m.ply / 2) + 1}</td>
      <td class="r">${Math.round(m.loss)}%</td>
      <td class="r"><button data-m="${m.id}" aria-label="Look at move ${Math.floor(m.ply / 2) + 1} against ${esc(m.opponent)}">Look</button></td></tr>`,
        )
        .join('')}</tbody></table></div>`
  shell(
    'review',
    `<div class="gap">
      <div class="stack" style="gap:4px">
      <h1>My mistakes</h1>
      <p class="soft">The turning points in your recent games. Say what you were thinking first, then see the answer.</p></div>${L.length ? T(L) : '<p>No mistakes waiting. Play some games, then choose “Get new games” on the Today page.</p>'}${
        old.length
          ? `<details>
      <summary>${old.length} already reviewed</summary>${T(old)}</details>`
          : ''
      }</div>`,
  )
  $$('[data-m]').forEach((b) => (b.onclick = guard(() => moment(+b.dataset.m))))
}

/* ---------- weaknesses ---------- */
async function report() {
  const v = view
  await loadHome()
  if (v !== view) return
  const d = home.diagnosis
  if (!d) return today()
  const r = d.clocks.rows,
    c = d.clocks.by,
    max = Math.max(...d.skills.map((s) => s.cost), 1),
    cv = d.convert,
    mx = d.skills.some((s) => s.find_target != null)
  shell(
    'report',
    `<div class="gap">
      <div class="stack" style="gap:4px">
      <h1>What costs you games</h1>
      <p class="soft">From ${d.games} games checked with Stockfish. Your opponents are about your rating, so they are the comparison.</p></div>${jobBar(home.job)}
  <section class="stack">
    <h2>Skills to train, most useful first</h2>
    <div class="scroll">
    <table>
    <thead>
    <tr>
    <th>Weakness</th>
    <th class="r">You, per game</th>
    <th class="r">Opponents</th>${
      mx
        ? `<th class="r">Found by ${d.rating}s</th>
    <th class="r">Found by ${home.user.target}s</th>`
        : ''
    }
    <th class="r">Cost per game</th>
    <th></th></tr></thead>
    <tbody>${d.skills
      .map(
        (s) => `<tr>
    <td><b>${esc(s.name)}</b>${s.key === home.focus?.key ? ' <span class="soft small">this week’s focus</span>' : ''}
    <div class="soft small">${s.enough ? esc(s.what) : `Seen ${s.count} times. Not enough games to be sure yet.`}</div></td>
    <td class="r">${s.per_game.toFixed(2)}</td>
    <td class="r">${s.opp_per_game.toFixed(2)}</td>${
      mx
        ? `<td class="r">${s.find_own == null ? '' : pct(s.find_own)}</td>
    <td class="r">${s.find_target == null ? '' : pct(s.find_target)}</td>`
        : ''
    }
    <td class="r" style="min-width:110px">${s.cost}
    <div class="bar" style="margin-top:4px"><i style="width:${(100 * s.cost) / max}%"></i></div></td>
    <td class="r"><button data-p="${s.key}">Practise</button></td></tr>`,
      )
      .join('')}</tbody></table></div>
    <p class="soft small">Cost is winning chance lost per game, in percentage points.${mx ? ' “Found by” is how often Maia, a model of human play, expects players at that rating to find the right move in your positions.' : ''} The order also weighs how often players at your target rating find the move, and how well puzzles can train it.</p></section>
  <div class="two">
    <section class="stack">
    <h2>Your clock</h2>${
      r.length
        ? `<table>
    <thead>
    <tr>
    <th>Move</th>
    <th class="r">You have left</th>
    <th class="r">Opponents</th>
    <th class="r">You nearly out of time</th>
    <th class="r">Opponents</th></tr></thead>
    <tbody>${r
      .map(
        (x) => `<tr>
    <td>${x.move}</td>
    <td class="r">${mmss(x.me)}</td>
    <td class="r">${mmss(x.opp)}</td>
    <td class="r">${pct(x.low_me)}</td>
    <td class="r">${pct(x.low_opp)}</td></tr>`,
      )
      .join(
        '',
      )}</tbody></table>${c.behind && c.level ? `<p>Well behind on time at move 30 you score <b>${pct(c.behind.score)}</b> (${c.behind.n} games). With level clocks you score <b>${pct(c.level.score)}</b> (${c.level.n} games).</p>` : ''}
    <p class="soft">You take ${d.long.me.toFixed(1)} long thinks per game and ${pct(d.longbad.me)} of them end in a serious mistake. Opponents take ${d.long.opp.toFixed(1)}, with ${pct(d.longbad.opp)}.</p>`
        : '<p class="soft">These games have no clock data.</p>'
    }</section>
  <section class="stack">
    <h2>Also true</h2>
    <p>You win <b>${cv.me[0]} of ${cv.me[1]}</b> games where you were clearly winning. Opponents win ${cv.opp[0]} of ${cv.opp[1]}.</p>${d.chances.me.all ? `<p>When your opponent’s mistake lets you win material or mate, you take it <b>${pct(d.chances.me.all[0] / d.chances.me.all[1])}</b> of the time. They manage ${d.chances.opp.all ? pct(d.chances.opp.all[0] / d.chances.opp.all[1]) : 'none'}.</p>` : ''}${Object.entries(
      d.colours,
    )
      .map(
        ([k, x]) =>
          `<p>As ${k === 'white' ? 'White' : 'Black'} you score <b>${pct(x.score)}</b> over ${x.n} games.</p>`,
      )
      .join('')}</section></div></div>`,
  )
  $$('[data-p]').forEach(
    (b) =>
      (b.onclick = guard(async () =>
        run(
          await api(`/users/${uid}/practice/${b.dataset.p}`),
          d.skills.find((s) => s.key === b.dataset.p).name,
          null,
          'report',
        ),
      )),
  )
  wireSync()
}

/* ---------- openings ---------- */
async function openingsView() {
  const v = view,
    o = await api(`/users/${uid}/openings`)
  if (v !== view) return
  let color = 'white',
    mv = []
  shell(
    'openings',
    `<div class="gap">
      <div class="row between">
      <h1>Openings</h1><button class="main" id="tr">Practise my openings</button></div>
      <div class="play">
      <div>
      <div id="bd"></div>
      <div class="row" style="margin-top:10px"><button id="bk">Back a move</button><button id="rs">Start again</button><select id="cl" aria-label="Which colour" style="width:auto"><option value="white">My games as White</option><option value="black">My games as Black</option></select></div></div>
      <div class="stack" id="ex"></div></div>
  <div class="two">
    <section class="stack">
    <h2>Early mistakes in positions you keep reaching</h2>${
      o.leaks.length
        ? `<div class="scroll">
    <table>
    <thead>
    <tr>
    <th>You played</th>
    <th>Better</th>
    <th class="r">Chance lost</th>
    <th class="r">Position seen</th>
    <th></th></tr></thead>
    <tbody>${o.leaks
      .map(
        (l, i) => `<tr>
    <td class="num"><b>${esc(l.san)}</b> <span class="soft small">as ${l.white ? 'White' : 'Black'}</span></td>
    <td class="num">${esc(l.best_san)}</td>
    <td class="r">${l.loss}%</td>
    <td class="r">${l.seen}×</td>
    <td class="r"><button data-l="${i}" aria-label="Show ${esc(l.san)}">Show</button></td></tr>`,
      )
      .join('')}</tbody></table></div>`
        : '<p class="soft">None found yet.</p>'
    }</section>
  <section class="stack">
    <h2>Results by opening</h2>
    <div class="scroll">
    <table>
    <thead>
    <tr>
    <th>Opening</th>
    <th class="r">Games</th>
    <th class="r">Score</th></tr></thead>
    <tbody>${o.lines
      .slice(0, 14)
      .map(
        (l) =>
          `<tr>
          <td>${esc(l.name)} <span class="soft small">as ${l.color === 'white' ? 'White' : 'Black'}</span></td>
          <td class="r">${l.n}</td>
          <td class="r">${pct(l.score)}</td></tr>`,
      )
      .join('')}</tbody></table></div>
      <p class="soft small">Under about 40 games, a score can easily be luck.</p></section></div></div>`,
  )
  const b = new Board($('#bd'), {
    onMove: (u) => {
      mv.push(u)
      draw()
    },
  })
  const draw = guard(async () => {
    const x = await api(`/users/${uid}/explore?color=${color}&moves=${mv.join(',')}`)
    if (v !== view) return
    b.set(x.pos, { prev: x.prev, flip: color === 'black' })
    $('#ex').innerHTML = `<h2>${esc(x.name && mv.length ? x.name : 'Your games, move by move')}</h2>
        <p class="num">${esc(x.line) || '<span class="soft">Starting position</span>'}</p>${
          x.games
            ? `<p class="soft">${x.games} games, score ${pct(x.score)}. ${x.mine ? 'Your move.' : 'Your opponent’s move.'}</p>
            <div class="scroll">
            <table>
            <thead>
            <tr>
            <th>${x.mine ? 'You play' : 'They play'}</th>
            <th class="r">Games</th>
            <th class="r">Your score</th></tr></thead>
            <tbody>${x.moves
              .slice(0, 9)
              .map(
                (m) =>
                  `<tr>
                    <td><button class="link" data-u="${m.uci}">${esc(m.san)}</button></td>
                    <td class="r">${m.n}</td>
                    <td class="r">${pct(m.score)}</td></tr>`,
              )
              .join('')}</tbody></table></div>`
            : '<p class="soft">You have not reached this position.</p>'
        }`
    $$('[data-u]').forEach(
      (a) =>
        (a.onclick = () => {
          mv.push(a.dataset.u)
          draw()
        }),
    )
  })
  draw()
  $('#bk').onclick = () => {
    mv.pop()
    draw()
  }
  $('#rs').onclick = () => {
    mv = []
    draw()
  }
  $('#cl').onchange = (e) => {
    color = e.target.value
    mv = []
    draw()
  }
  $('#tr').onclick = guard(async () =>
    run(await api(`/users/${uid}/practice/openings`), 'Your openings', null, 'openings'),
  )
  $$('[data-l]').forEach(
    (x) =>
      (x.onclick = guard(async () => {
        const l = o.leaks[x.dataset.l],
          pos = await api('/legal?fen=' + encodeURIComponent(l.fen))
        b.set(pos, {
          flip: !l.white,
          active: false,
          arrows: [
            { m: l.move, c: RED },
            { m: l.best, c: GREEN },
          ],
        })
        $('#ex').innerHTML = `<h2>${esc(l.best_san)} instead of ${esc(l.san)}</h2>
            <p>You have had this position ${l.seen} times. ${esc(l.san)} (red) gave up ${l.loss}% winning chance. ${esc(l.best_san)} (green) is better.</p>
            <p><a href="${link(l.url)}" target="_blank" rel="noreferrer">Open a game where it happened</a></p>`
        $('#bd').scrollIntoView({ behavior: 'smooth', block: 'center' })
      })),
  )
}

/* ---------- sparring ---------- */
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
async function spar() {
  const v = view,
    s = await api(`/users/${uid}/spar`)
  if (v !== view) return
  const r0 = home.user.target
  shell(
    'spar',
    `<div class="gap">
      <div class="stack" style="gap:4px">
      <h1>Sparring</h1>
      <p class="soft">You were winning each of these and did not win. Finish the job against ${s.maia ? 'a bot that plays like a human' : 'a weakened Stockfish'}.</p></div>
      <div class="row"><label for="lv" style="margin:0">Opponent rating</label><input id="lv" type="number" min="400" max="2800" step="50" value="${r0}" style="width:110px"><button data-c="white">Full game as White</button><button data-c="black">Full game as Black</button></div>
  <div class="minis">${
    s.positions
      .map(
        (p, i) => `<button data-i="${i}">
    <div data-mini="${i}"></div><span><b>${esc(p.opponent)}</b><br><span class="soft small">Move ${p.move}, ${p.chance}% winning, ${day(p.date)}</span></span></button>`,
      )
      .join('') || '<p class="soft">No slipped wins found yet.</p>'
  }</div>${
    s.past.length
      ? `<section class="stack">
    <h2>Recent sparring</h2>
    <table>
    <tbody>${s.past
      .map(
        (p) => `<tr>
    <td>${day(p.ts)}</td>
    <td>Against ${p.rating}</td>
    <td>${{ win: 'Won', loss: 'Lost', draw: 'Draw', stopped: 'Stopped' }[p.result]}</td></tr>`,
      )
      .join('')}</tbody></table></section>`
      : ''
  }</div>`,
  )
  $$('[data-mini]').forEach((e) => {
    const p = s.positions[e.dataset.mini]
    new Board(e, { mini: true }).set({ fen: p.fen, moves: {} }, { flip: p.color === 'black' })
  })
  const lv = () => Math.min(2800, Math.max(400, +$('#lv').value || r0))
  $$('[data-i]').forEach(
    (b) =>
      (b.onclick = guard(() => {
        const p = s.positions[b.dataset.i]
        return fight(p.fen, p.color, lv())
      })),
  )
  $$('[data-c]').forEach((b) => (b.onclick = guard(() => fight(START, b.dataset.c, lv()))))
}
async function fight(fen, color, rating) {
  const v = ++view,
    me = color[0]
  let sans = [],
    moves = [],
    over = false,
    pos = await api('/legal?fen=' + encodeURIComponent(fen))
  shell(
    'spar',
    `<div class="gap">
      <h1>Against ${rating}</h1>
      <div class="play">${boardBox()}
      <div class="stack">
      <h2 id="st" role="status"></h2>
      <div class="card moves" id="mv"></div>
      <div id="ev"></div>
      <div class="row"><button id="stop">Stop here</button><button id="re">Start this position again</button></div></div></div></div>`,
  )
  const b = new Board($('#bd'), {
    onMove: guard(async (u, n) => {
      moves.push(u)
      sans.push(n.san)
      list()
      await turn(n.fen)
    }),
  })
  wireTyped(b)
  const n0 = +fen.split(' ')[5],
    w0 = fen.split(' ')[1] === 'w'
  const list = () => {
    $('#mv').textContent =
      sans
        .map((s, i) => {
          const k = i + (w0 ? 0 : 1)
          return k % 2 === 0 ? `${n0 + k / 2}. ${s}` : i === 0 ? `${n0}... ${s}` : s
        })
        .join(' ') || 'No moves yet.'
  }
  list()
  const finish = guard(async (result, text) => {
    over = true
    b.active = false
    $('#st').textContent = text
    $('#stop').textContent = 'Back to sparring'
    await api(`/users/${uid}/spar`, { fen, color, rating, result, moves })
    const e = await api('/eval?fen=' + encodeURIComponent(pos.fen))
    if (v === view && result === 'stopped')
      $('#ev').innerHTML =
        `<p class="soft num">Your winning chance here: ${me === 'w' ? e.white : 100 - e.white}%. Best was ${esc(e.line)}</p>`
  })
  const ended = () =>
    pos.over
      ? (finish(
          !pos.over.winner ? 'draw' : pos.over.winner === me ? 'win' : 'loss',
          !pos.over.winner
            ? `Draw by ${pos.over.reason}`
            : pos.over.winner === me
              ? 'Checkmate, you won'
              : 'Checkmate, you lost',
        ),
        true)
      : false
  async function turn(f) {
    if (f) {
      pos = await api('/legal?fen=' + encodeURIComponent(f))
      if (v !== view) return
      b.set(pos, { prev: moves.at(-1), active: false })
    }
    if (ended()) return
    if (pos.turn !== me) {
      $('#st').textContent = 'Opponent is thinking…'
      const [r] = await Promise.all([
        api('/bot', { fen: pos.fen, rating }),
        new Promise((r) => setTimeout(r, 500)),
      ])
      if (v !== view || over) return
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
  b.set(pos, { flip: color === 'black', active: false })
  $('#re').onclick = guard(() => fight(fen, color, rating))
  $('#stop').onclick = () =>
    over || !moves.length ? (view++, spar()) : finish('stopped', 'Stopped')
  await turn()
}

/* ---------- progress ---------- */
function lineChart(pts, { h = 170, W = 640, y, label, target, zero, name, nice }) {
  const L = 44,
    R = 60,
    T = 12,
    B = 24,
    ys = pts.map((p) => p.v).concat(target ?? [], zero ? 0 : [])
  let lo = Math.min(...ys),
    hi = Math.max(...ys)
  if (hi === lo) hi = lo + 1
  const pad = (hi - lo) * 0.1
  hi += pad
  if (!zero) lo -= pad
  if (nice) {
    lo = Math.floor(lo / nice) * nice
    hi = lo + Math.ceil((hi - lo) / nice / 2) * nice * 2
  }
  const X = (i) => L + (pts.length > 1 ? i / (pts.length - 1) : 0.5) * (W - L - R),
    Y = (v) => T + (1 - (v - lo) / (hi - lo)) * (h - T - B),
    tk = [0, 0.5, 1].map((k) => lo + k * (hi - lo))
  return `<div class="chart" data-w="${W}" data-pts='${esc(JSON.stringify(pts.map((p, i) => ({ x: X(i) / W, y: Y(p.v) / h, t: `${p.d}: ${y(p.v)}` }))))}'><svg viewBox="0 0 ${W} ${h}" role="img" aria-label="${esc(label)}" font-size="12" fill="var(--soft)">${tk.map((t) => `<line x1="${L}" x2="${W - R}" y1="${Y(t)}" y2="${Y(t)}" stroke="var(--line)"/><text x="${L - 8}" y="${Y(t) + 4}" text-anchor="end">${y(t)}</text>`).join('')}${target != null ? `<line x1="${L}" x2="${W - R}" y1="${Y(target)}" y2="${Y(target)}" stroke="var(--ref)" stroke-width="1.5" stroke-dasharray="6 4"/><text x="${W - R + 8}" y="${Y(target) + 4}">${esc(name || 'Target')}</text>` : ''}<polyline points="${pts.map((p, i) => X(i) + ',' + Y(p.v)).join(' ')}" fill="none" stroke="var(--series)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/><circle cx="${X(pts.length - 1)}" cy="${Y(pts.at(-1).v)}" r="4" fill="var(--series)" stroke="var(--card)" stroke-width="2"/><text x="${X(pts.length - 1) + 9}" y="${Y(pts.at(-1).v) + 4}" fill="var(--ink)" font-weight="650">${y(pts.at(-1).v)}</text><text x="${L}" y="${h - 4}">${esc(pts[0].d)}</text><text x="${W - R}" y="${h - 4}" text-anchor="end">${esc(pts.at(-1).d)}</text><line class="xh" y1="${T}" y2="${h - B}" stroke="var(--soft)" style="display:none"/></svg>
    <div class="tip"></div></div>`
}
const wireCharts = () =>
  $$('.chart').forEach((c) => {
    const p = JSON.parse(c.dataset.pts),
      tip = $('.tip', c),
      xh = $('.xh', c)
    c.onpointermove = (e) => {
      const r = c.getBoundingClientRect(),
        x = (e.clientX - r.left) / r.width,
        n = p.reduce((a, b) => (Math.abs(b.x - x) < Math.abs(a.x - x) ? b : a))
      tip.style.cssText = `display:block;left:${Math.min(88, Math.max(12, n.x * 100))}%;top:${n.y * 100}%`
      tip.textContent = n.t
      xh.style.display = ''
      xh.setAttribute('x1', n.x * c.dataset.w)
      xh.setAttribute('x2', n.x * c.dataset.w)
    }
    c.onpointerleave = () => {
      tip.style.display = 'none'
      xh.style.display = 'none'
    }
  })
async function progress() {
  const v = view,
    p = await api(`/users/${uid}/progress`)
  if (v !== view) return
  const d = p.diagnosis
  if (!d) return today()
  const T = Object.fromEntries(p.trained.map((t) => [t.theme, t])),
    sk = d.skills.filter((s) => s.enough && s.blocks.length > 1),
    n = p.trained.reduce((a, t) => a + t.tries, 0),
    ok = p.trained.reduce((a, t) => a + t.tries * t.solved, 0)
  shell(
    'progress',
    `<div class="gap"><h1>Progress</h1><section class="stack"><h2>Rating</h2>${
      d.ratings.length > 1
        ? lineChart(
            d.ratings.map((r) => ({ v: r.rating, d: day(r.end) })),
            {
              y: Math.round,
              label: `Rating over the last ${d.imported} games`,
              target: home.user.target,
              nice: 50,
              W: 900,
              h: 210,
            },
          )
        : ''
    }<p class="soft small">Every tenth game. Look at months, not days.</p></section>
  <section class="stack">
    <h2>Is training reaching your games?</h2>
    <p class="soft">Mistakes per game, in blocks of 25 games. Compare what you train with what you do not: if both fall equally, the training is not the reason.</p>
    <div class="skills">${
      sk
        .map(
          (s) =>
            `<div class="card stack" style="gap:6px">
            <h3>${esc(s.name)}</h3>
            <p class="soft small">${T[s.key] ? `Trained: ${T[s.key].tries} puzzles, ${pct(T[s.key].solved)} right` : 'Not trained yet'}</p>${lineChart(
              s.blocks.map((b) => ({ v: b.per_game, d: day(b.end) })),
              { h: 150, W: 300, y: (x) => x.toFixed(1), zero: true, label: s.name + ' per game' },
            )}</div>`,
        )
        .join('') || '<p>More games are needed before trends mean anything.</p>'
    }</div></section>
  <div class="two">
    <section class="stack">
    <h2>Practice</h2>
    <p>${n ? `${n} positions tried, ${pct(ok / n)} right on the first go. ${p.cards.learned || 0} learned.` : 'No practice yet. Your numbers appear after your first session.'}</p>
    <p class="soft">Puzzle level ${p.puzzle_rating}. It moves with your results, so puzzles stay at the right difficulty.</p>${
      p.days.length
        ? `<details>
    <summary>Day by day</summary>
    <table>
    <thead>
    <tr>
    <th>Day</th>
    <th class="r">Tried</th>
    <th class="r">Right</th></tr></thead>
    <tbody>${p.days
      .map(
        (x) => `<tr>
    <td>${esc(x.day)}</td>
    <td class="r">${x.n}</td>
    <td class="r">${pct(x.ok)}</td></tr>`,
      )
      .join('')}</tbody></table></details>`
        : ''
    }</section>
  <section class="stack">
    <h2>Why your mistakes happen</h2>${
      p.thinking.length
        ? `<table>
    <tbody>${p.thinking
      .map(
        (t) => `<tr>
    <td>${esc(t.category[0].toUpperCase() + t.category.slice(1))}</td>
    <td class="r">${t.n}</td></tr>`,
      )
      .join('')}</tbody></table>`
        : '<p class="soft">Review a few of your mistakes and the pattern in your thinking shows up here.</p>'
    }</section></div></div>`,
  )
  wireCharts()
}

/* ---------- coach ---------- */
let talk = []
async function coachView() {
  const v = view
  sys = await api('/status')
  await loadHome()
  if (v !== view) return
  const L = home.letter
  const draw = () => {
    shell(
      'coach',
      `<div class="gap">
        <h1>Coach</h1>
        <section class="card stack">
        <div class="row between">
        <h2>Weekly letter</h2><button id="wr">${L ? 'Write a new one' : 'Write my letter'}</button></div>${
          L
            ? `<p style="white-space:pre-wrap">${esc(L.body)}</p>
        <p class="soft small">${day(L.ts)}${L.ai ? '' : ', written from your numbers without AI'}${L.note ? '. ' + esc(L.note) : ''}</p>`
            : '<p class="soft">What improved, what did not, and one thing to work on.</p>'
        }</section>
    <section class="stack">
      <h2>Ask about your games</h2>${
        sys.ai
          ? `<div class="chat">${talk.map((m) => `<div class="msg ${m.role}">${esc(m.text)}</div>`).join('')}</div>
      <form id="ask" class="row"><input id="qx" aria-label="Your question" style="flex:1;min-width:200px" placeholder="Why do I keep losing in the middlegame?" required maxlength="2000"><button class="main">Ask</button></form>
      <p class="soft small">Questions and the game positions needed to answer them go to Claude.</p>`
          : '<div class="note tint"><b class="v">The AI coach is off</b>Everything else works without it. To turn on chat and personal explanations, follow “AI explanations” in the README, then restart the app.</div>'
      }</section></div>`,
    )
    $('#wr').onclick = guard(async (e) => {
      e.target.disabled = true
      e.target.textContent = 'Writing…'
      try {
        await api(`/users/${uid}/letter`, {})
      } finally {
        if (v === view) coachView()
      }
    })
    if (sys.ai)
      $('#ask').onsubmit = guard(async (e) => {
        e.preventDefault()
        talk.push({ role: 'user', text: $('#qx').value })
        draw()
        $('.chat').insertAdjacentHTML(
          'beforeend',
          '<div class="msg assistant soft">Looking through your games…</div>',
        )
        $('#ask button').disabled = true
        let r
        try {
          r = await api(`/users/${uid}/chat`, { history: talk })
        } catch (x) {
          r = { error: x.message }
        }
        if (r.text) talk.push({ role: 'assistant', text: r.text })
        else talk.pop()
        if (v === view) draw()
        if (r.error) toast(r.error)
      })
  }
  draw()
}

/* ---------- router ---------- */
const VIEWS = {
  today,
  report,
  review,
  openings: openingsView,
  spar,
  progress,
  coach: coachView,
  players,
}
async function route() {
  view++
  clearTimeout(timer)
  const k = location.hash.slice(2) || 'today',
    v = view
  try {
    sys = await api('/status')
    if (!uid || k === 'players') return await players()
    if (!home) {
      try {
        await loadHome()
      } catch (e) {
        if (!/profile/.test(e.message)) throw e
        uid = null
        localStorage.removeItem('uid')
        return await players()
      }
    }
    if (v !== view) return
    if (!home.diagnosis && k !== 'today') {
      location.hash = '#/today'
      return
    }
    await (VIEWS[k] || today)()
    scrollTo(0, 0)
  } catch (e) {
    if (v === view)
      $('#app').innerHTML = `<div class="start stack">
          <h1>Something is not working</h1>
          <p>${esc(e.message)}</p>
          <div><button class="main" onclick="location.reload()">Try again</button></div></div>`
  }
}
addEventListener('hashchange', route)
route()
