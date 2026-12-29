import { $, $$, api, day, esc, guard, loadHome, mine, shell, state, title, toast } from '../core.js'

const IDEAS = [
  'What should I work on first?',
  'Why do I lose games I was winning?',
  'Which opening gives me the most trouble?',
]
let talk = []
let owner = null

export async function coach() {
  const v = state.view
  if (owner !== state.uid) {
    owner = state.uid
    talk = []
  }
  await loadHome()
  if (v !== state.view) return
  draw(v)
}

function draw(v) {
  const L = state.home.letter
  const letter = L
    ? `<p class="letter">${esc(L.body)}</p><p class="soft small">${day(L.ts)}${L.ai ? '' : ', written from your numbers without AI'}${L.note ? '. ' + esc(L.note) : ''}</p>`
    : '<p class="soft">What improved, what did not, and one thing to work on.</p>'
  const chat = state.sys.ai
    ? `<div class="chat">${talk.map((m) => `<div class="msg ${m.role}">${esc(m.text)}</div>`).join('')}</div>
      ${talk.length ? '' : `<div class="chips">${IDEAS.map((q) => `<button data-q>${q}</button>`).join('')}</div>`}
      <form id="ask" class="row"><input id="question" aria-label="Your question" placeholder="Why do I keep losing in the middlegame?" required maxlength="2000"><button class="main">Ask</button></form>
      <p class="soft small">Questions and the game positions needed to answer them go to Claude.</p>`
    : '<div class="note tint"><b class="v">The AI coach is off</b>Everything else works without it. To turn on chat and personal explanations, follow “AI explanations” in the README, then restart the app.</div>'
  shell(
    'coach',
    `<div class="gap">${title('Coach')}
      <section class="card stack"><div class="row between"><h2>Weekly letter</h2><button id="write">${L ? 'Write a new one' : 'Write my letter'}</button></div>${letter}</section>
      <section class="card stack"><h2>Ask about your games</h2>${chat}</section></div>`,
  )
  $('#write').onclick = guard(async (e) => {
    e.target.disabled = true
    e.target.textContent = 'Writing…'
    try {
      await api(mine('/letter'), {})
    } finally {
      if (v === state.view) coach()
    }
  })
  if (!state.sys.ai) return
  $$('[data-q]').forEach((b) => (b.onclick = () => ask(b.textContent, v)))
  $('#ask').onsubmit = (e) => {
    e.preventDefault()
    ask($('#question').value, v)
  }
}

async function ask(text, v) {
  talk.push({ role: 'user', text })
  draw(v)
  $('.chat').insertAdjacentHTML(
    'beforeend',
    '<div class="msg assistant soft">Looking through your games…</div>',
  )
  $$('#ask button, [data-q]').forEach((b) => (b.disabled = true))
  let r
  try {
    r = await api(mine('/chat'), { history: talk })
  } catch (e) {
    r = { error: e.message }
  }
  if (r.text) talk.push({ role: 'assistant', text: r.text })
  else talk.pop()
  if (v === state.view) draw(v)
  if (r.error) toast(r.error)
}
