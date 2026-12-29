import P from '/api/pieces.js'
const F = 'abcdefgh'
const parse = (fen) => {
  const o = {}
  fen
    .split(' ')[0]
    .split('/')
    .forEach((r, i) => {
      let x = 0
      for (const c of r) {
        if (+c) x += +c
        else o[F[x++] + (8 - i)] = (c < 'a' ? 'w' : 'b') + c.toLowerCase()
      }
    })
  return o
}
const NAMES = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' }
/** A chess board. Rules come from the server as pos.moves, so this only draws and picks moves. */
export class Board {
  constructor(el, { onMove, flip = false, mini = false } = {}) {
    this.el = el
    this.onMove = onMove
    this.flip = flip
    this.mini = mini
    this.arrows = []
    el.classList.add('board')
    if (mini) el.classList.add('mini')
    else el.addEventListener('pointerdown', (e) => this.down(e))
  }
  set(pos, { prev = null, flip = this.flip, arrows = [], active = true, hint = null } = {}) {
    Object.assign(this, { pos, prev, flip, arrows, active, hint, sel: null })
    this.draw()
  }
  name(i) {
    const r = i >> 3,
      c = i & 7
    return this.flip ? F[7 - c] + (r + 1) : F[c] + (8 - r)
  }
  draw() {
    const ps = (this.pcs = parse(this.pos.fen)),
      mv = this.pos.moves || {},
      to = this.sel
        ? Object.keys(mv)
            .filter((m) => m.startsWith(this.sel))
            .map((m) => m.slice(2, 4))
        : []
    let h = ''
    for (let i = 0; i < 64; i++) {
      const s = this.name(i),
        dark = (F.indexOf(s[0]) + +s[1]) % 2 === 1,
        c = ['sq']
      if (dark) c.push('d')
      if (this.prev && (this.prev.slice(0, 2) === s || this.prev.slice(2, 4) === s)) c.push('last')
      if (this.sel === s) c.push('sel')
      if (this.hint === s) c.push('hint')
      if (this.pos.check === s) c.push('chk')
      if (to.includes(s)) c.push('to', ...(ps[s] ? ['cap'] : []))
      h += `<div class="${c.join(' ')}" data-s="${s}">${ps[s] ? `<div class="pc">${P[ps[s]]}</div>` : ''}${!this.mini && i > 55 ? `<span class="co f">${s[0]}</span>` : ''}${!this.mini && i % 8 === 0 ? `<span class="co k">${s[1]}</span>` : ''}</div>`
    }
    this.el.innerHTML = h + this.arrowSvg()
    this.el.setAttribute('role', 'img')
    this.el.setAttribute(
      'aria-label',
      'Chess position. ' +
        Object.entries(ps)
          .map(([s, p]) => `${p[0] === 'w' ? 'White' : 'Black'} ${NAMES[p[1]]} ${s}`)
          .join(', '),
    )
  }
  xy(s) {
    const c = F.indexOf(s[0]),
      r = 8 - s[1]
    return this.flip ? [7.5 - c, 7.5 - r] : [c + 0.5, r + 0.5]
  }
  arrowSvg() {
    if (!this.arrows.length) return ''
    return (
      `<svg class="ar" viewBox="0 0 8 8">` +
      this.arrows
        .map(({ m, c }) => {
          const [a, b] = this.xy(m.slice(0, 2)),
            [x, y] = this.xy(m.slice(2, 4)),
            L = Math.hypot(x - a, y - b),
            u = (x - a) / L,
            v = (y - b) / L,
            ex = x - u * 0.32,
            ey = y - v * 0.32
          return `<g fill="${c}" stroke="${c}" opacity=".85"><line x1="${a + u * 0.25}" y1="${b + v * 0.25}" x2="${ex}" y2="${ey}" stroke-width=".15" stroke-linecap="round"/><path stroke="none" d="M${x} ${y}L${ex - v * 0.24} ${ey + u * 0.24}L${ex + v * 0.24} ${ey - u * 0.24}z"/></g>`
        })
        .join('') +
      '</svg>'
    )
  }
  at(e) {
    const r = this.el.getBoundingClientRect(),
      c = Math.floor(((e.clientX - r.left) / r.width) * 8),
      y = Math.floor(((e.clientY - r.top) / r.height) * 8)
    return c < 0 || c > 7 || y < 0 || y > 7 ? null : this.name(y * 8 + c)
  }
  down(e) {
    if (!this.active || e.button || e.target.closest('.promo')) return
    const s = this.at(e),
      mine = this.pcs[s]?.[0] === this.pos.turn
    if (this.sel && this.sel !== s && !mine) {
      const f = this.sel
      this.sel = null
      if (this.tryMove(f, s)) return
      this.draw()
      return
    }
    if (!mine) return
    const was = this.sel === s
    this.sel = s
    this.draw()
    e.preventDefault()
    const pc = this.el.querySelector(`[data-s="${s}"] .pc`),
      sq = pc.parentNode
    let moved = false
    const x0 = e.clientX,
      y0 = e.clientY
    const mv = (v) => {
      if (!moved && Math.hypot(v.clientX - x0, v.clientY - y0) < 4) return
      moved = true
      sq.style.zIndex = 6
      pc.classList.add('drag')
      pc.style.transform = `translate(${v.clientX - x0}px,${v.clientY - y0}px)`
    }
    const end = () => {
      removeEventListener('pointermove', mv)
      removeEventListener('pointerup', up)
      removeEventListener('pointercancel', cancel)
    }
    const cancel = () => {
      end()
      this.draw()
    }
    const up = (v) => {
      end()
      const t = this.at(v)
      if (moved && t && t !== s) {
        this.sel = null
        if (!this.tryMove(s, t)) this.draw()
      } else if (moved) this.draw()
      else if (was) {
        this.sel = null
        this.draw()
      }
    }
    addEventListener('pointermove', mv)
    addEventListener('pointerup', up)
    addEventListener('pointercancel', cancel)
  }
  tryMove(a, b) {
    const c = Object.keys(this.pos.moves).filter((m) => m.startsWith(a + b))
    if (!c.length) return false
    if (c.length === 1) {
      this.commit(c[0])
      return true
    }
    this.draw()
    const d = document.createElement('div')
    d.className = 'promo'
    d.innerHTML = ['q', 'n', 'r', 'b']
      .map((p) => `<button data-p="${p}" aria-label="${NAMES[p]}">${P[this.pos.turn + p]}</button>`)
      .join('')
    d.onclick = (e) => {
      const k = e.target.closest('button')
      d.remove()
      if (k) this.commit(a + b + k.dataset.p)
    }
    this.el.append(d)
    return true
  }
  commit(uci) {
    const n = this.pos.moves[uci]
    this.active = false
    this.pos = { fen: n.fen, turn: this.pos.turn === 'w' ? 'b' : 'w', moves: {} }
    this.prev = uci
    this.arrows = []
    this.hint = null
    this.sel = null
    this.draw()
    this.onMove?.(uci, n)
  }
  /** Accepts typed moves such as Nf3, so the board works without a mouse. */
  type(t) {
    if (!this.active) return false
    const k = t.trim().replace(/[+#]/g, ''),
      m = Object.entries(this.pos.moves).find(
        ([u, v]) => v.san.replace(/[+#]/g, '') === k || u === k.toLowerCase(),
      )
    if (!m) return false
    this.commit(m[0])
    return true
  }
}
