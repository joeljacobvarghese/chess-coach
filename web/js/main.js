import { $, api, esc, loadHome, loading, shell, state } from './core.js'
import { coach } from './views/coach.js'
import { drill, endgames } from './views/endgames.js'
import { game, games } from './views/games.js'
import { mistake, mistakes } from './views/mistakes.js'
import { openings } from './views/openings.js'
import { players } from './views/players.js'
import { progress } from './views/progress.js'
import { sparring } from './views/sparring.js'
import { today } from './views/today.js'
import { weaknesses } from './views/weaknesses.js'

// page: [what to draw, which tab to mark]
const PAGES = {
  today: [today, 'today'],
  games: [games, 'games'],
  game: [game, 'games'],
  mistakes: [mistakes, 'mistakes'],
  mistake: [mistake, 'mistakes'],
  weaknesses: [weaknesses, 'weaknesses'],
  openings: [openings, 'openings'],
  endgames: [endgames, 'endgames'],
  ending: [drill, 'endgames'],
  sparring: [sparring, 'sparring'],
  progress: [progress, 'progress'],
  coach: [coach, 'coach'],
}

async function route() {
  const v = ++state.view
  clearTimeout(state.timer)
  const [page, ...rest] = location.hash.slice(2).split('/').map(decodeURIComponent)
  try {
    state.sys = await api('/status')
    if (!state.uid || page === 'players') return await players()
    if (!state.home) {
      try {
        await loadHome()
      } catch (e) {
        if (!/profile/.test(e.message)) throw e
        state.uid = null
        localStorage.removeItem('uid')
        return await players()
      }
    }
    if (v !== state.view) return
    const [draw, tab] = state.home.diagnosis ? PAGES[page] || PAGES.today : PAGES.today
    state.slow = setTimeout(() => v === state.view && shell(tab, loading), 120)
    await draw(...rest)
  } catch (e) {
    if (v === state.view)
      $('#app').innerHTML =
        `<div class="start stack"><h1>Something is not working</h1><p>${esc(e.message)}</p>
        <div class="row"><button class="main" id="again">Try again</button><a href="#/today">Go to Today</a></div></div>`
    if ($('#again')) $('#again').onclick = () => location.reload()
  } finally {
    clearTimeout(state.slow)
  }
  if (v === state.view) scrollTo(0, 0)
}
addEventListener('hashchange', route)
route()
