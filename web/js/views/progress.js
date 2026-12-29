import { lineChart, wireCharts } from '../charts.js'
import { api, day, esc, mine, pct, shell, state, title } from '../core.js'

const capital = (s) => s[0].toUpperCase() + s.slice(1)

export async function progress() {
  const v = state.view
  const p = await api(mine('/progress'))
  if (v !== state.view) return
  const d = p.diagnosis
  const trained = Object.fromEntries(p.trained.map((t) => [t.theme, t]))
  const skills = d.skills.filter((s) => s.enough && s.blocks.length > 1)
  const tries = p.trained.reduce((a, t) => a + t.tries, 0)
  const right = p.trained.reduce((a, t) => a + t.tries * t.solved, 0)

  const rating =
    d.ratings.length > 1
      ? lineChart(
          d.ratings.map((r) => ({ v: r.rating, d: day(r.end) })),
          {
            y: Math.round,
            label: `Rating over the last ${d.imported} games`,
            target: state.home.user.target,
            nice: 50,
            W: innerWidth < 720 ? 380 : 900,
            h: 210,
          },
        )
      : '<p>More games are needed before a trend means anything.</p>'
  const trend = (s) => {
    const t = trained[s.key]
    return `<div class="card stack tight"><h3>${esc(s.name)}</h3>
      <p class="soft small">${t ? `Trained: ${t.tries} puzzles, ${pct(t.solved)} right` : 'Not trained yet'}</p>${lineChart(
        s.blocks.map((b) => ({ v: b.per_game, d: day(b.end) })),
        { h: 150, W: 300, y: (x) => x.toFixed(1), zero: true, label: s.name + ' per game' },
      )}</div>`
  }
  const days = p.days.length
    ? `<details><summary>Day by day</summary><table><thead><tr><th>Day</th><th class="r">Tried</th><th class="r">Right</th></tr></thead>
        <tbody>${p.days.map((x) => `<tr><td>${esc(x.day)}</td><td class="r">${x.n}</td><td class="r">${pct(x.ok)}</td></tr>`).join('')}</tbody></table></details>`
    : ''

  shell(
    'progress',
    `<div class="gap">${title('Progress')}
      <section class="card stack"><h2>Rating</h2>${rating}<p class="soft small">Every tenth game. Look at months, not days.</p></section>
      <section class="stack"><div class="stack tight"><h2>Is training reaching your games?</h2>
          <p class="soft">Mistakes per game, in blocks of 25 games. Compare what you train with what you do not: if both fall equally, the training is not the reason.</p></div>
        <div class="cards">${skills.map(trend).join('') || '<p>More games are needed before trends mean anything.</p>'}</div></section>
      <div class="two even">
        <section class="card stack"><h2>Practice</h2>
          <p>${tries ? `${tries} positions tried, ${pct(right / tries)} right on the first go. ${p.cards.learned || 0} learned.` : 'No practice yet. Your numbers appear after your first session.'}</p>
          <p class="soft">Puzzle level ${p.puzzle_rating}. It moves with your results, so puzzles stay at the right difficulty.</p>${days}</section>
        <section class="card stack"><h2>Why your mistakes happen</h2>${
          p.thinking.length
            ? `<table><tbody>${p.thinking.map((t) => `<tr><td>${esc(capital(t.category))}</td><td class="r">${t.n}</td></tr>`).join('')}</tbody></table>`
            : '<p class="soft">Review a few of your mistakes and the pattern in your thinking shows up here.</p>'
        }</section></div></div>`,
  )
  wireCharts()
}
