import { $, $$, api, esc, go, guard, state, toast } from '../core.js'

export async function players() {
  const us = await api('/users')
  let pick = null,
    list = []
  $('#app').innerHTML = `<div class="start gap">
      <div class="stack tight"><span class="brand"><i></i></span><h1>Chess coach</h1><p class="soft">Training built from your own games.</p></div>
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
        if (state.uid === u.id) {
          state.uid = null
          state.home = null
          localStorage.removeItem('uid')
        }
        players()
      })),
  )
  const open = (id) => {
    state.uid = id
    localStorage.uid = id
    state.home = null
    go('today')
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
