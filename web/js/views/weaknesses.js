import {
  $$,
  api,
  esc,
  guard,
  jobBar,
  loadHome,
  mine,
  mmss,
  pct,
  shell,
  state,
  title,
  wireSync,
} from '../core.js'
import { run } from '../puzzle.js'

export async function weaknesses() {
  const v = state.view
  const { diagnosis: d, job, focus, user } = await loadHome()
  if (v !== state.view) return
  const most = Math.max(...d.skills.flatMap((s) => [s.per_game, s.opp_per_game]), 0.1)
  const bar = (n, cls) =>
    `<div class="pair ${cls}"><i style="width:${(82 * n) / most}%"></i><span class="num">${n.toFixed(2)}</span></div>`
  const skill = (s, i) => `<li>
      <span class="n num">${i + 1}</span>
      <div class="stack tight"><h3>${esc(s.name)}${s.key === focus?.key ? ' <span class="tick">This week’s focus</span>' : ''}</h3>
        <p class="soft small">${s.enough ? esc(s.what) : `Seen ${s.count} times. Not enough games to be sure yet.`}${
          s.find_target != null
            ? ` Players rated ${user.target} would find the right move ${pct(s.find_target)} of the time, players at your rating ${pct(s.find_own)}.`
            : ''
        }</p></div>
      <div class="bars" role="img" aria-label="You ${s.per_game.toFixed(2)} per game, opponents ${s.opp_per_game.toFixed(2)}">${bar(s.per_game, 'you')}${bar(s.opp_per_game, 'opp')}</div>
      <span class="num cost"><b>${s.cost}%</b><span class="soft small"> per game</span></span>
      <button data-p="${s.key}">Practise</button></li>`
  const cv = d.convert
  shell(
    'weaknesses',
    `<div class="gap">${title('What costs you games', `From ${d.games} games checked with Stockfish. Your opponents are about your rating, so they are the comparison.`)}${jobBar(job)}
      <section class="stack">
        <div class="row between"><h2>Skills to train, most useful first</h2>
          <span class="legend small"><i class="you"></i>Your mistakes per game<i class="opp"></i>Opponents</span></div>
        <ol class="skills card">${d.skills.map(skill).join('')}</ol>
        <p class="soft small">The percentage is the winning chance this mistake costs you in an average game. The order also weighs how well puzzles can train it.</p></section>
      <div class="two even">
        <section class="card stack"><h2>Your clock</h2>${clock(d)}</section>
        <section class="card stack"><h2>Also true</h2>
          <p>You win <b>${cv.me[0]} of ${cv.me[1]}</b> games where you were clearly winning. Opponents win ${cv.opp[0]} of ${cv.opp[1]}.</p>
          ${chances(d.chances)}
          ${Object.entries(d.colours)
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
          await api(mine('/practice/' + b.dataset.p)),
          d.skills.find((s) => s.key === b.dataset.p).name,
          { tab: 'weaknesses' },
        ),
      )),
  )
  wireSync('weaknesses')
}

const rate = (x) => pct(x[0] / x[1])
const chances = ({ me, opp }) =>
  me.all
    ? `<p>When your opponent’s mistake lets you win material or mate, you take it <b>${rate(me.all)}</b> of the time. They manage ${opp.all ? rate(opp.all) : 'none'}.</p>`
    : ''

function clock(d) {
  const { rows, by } = d.clocks
  if (!rows.length) return '<p class="soft">These games have no clock data.</p>'
  const { behind, level } = by
  return `<div class="scroll"><table>
      <thead><tr><th>Move</th><th class="r">You have left</th><th class="r">Opponents</th><th class="r">You nearly out of time</th><th class="r">Opponents</th></tr></thead>
      <tbody>${rows.map((x) => `<tr><td>${x.move}</td><td class="r">${mmss(x.me)}</td><td class="r">${mmss(x.opp)}</td><td class="r">${pct(x.low_me)}</td><td class="r">${pct(x.low_opp)}</td></tr>`).join('')}</tbody></table></div>
    ${behind && level ? `<p>Well behind on time at move 30 you score <b>${pct(behind.score)}</b> (${behind.n} games). With level clocks you score <b>${pct(level.score)}</b> (${level.n} games).</p>` : ''}
    <p class="soft">You take ${d.long.me.toFixed(1)} long thinks per game and ${pct(d.longbad.me)} of them end in a serious mistake. Opponents take ${d.long.opp.toFixed(1)}, with ${pct(d.longbad.opp)}.</p>`
}
