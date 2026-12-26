"""How often does the claim checker get it right?   python run_tests.py --benchmark

Builds true and false statements from Lichess puzzles. The labels come from the puzzle's published solution and
themes, not from this app. No language model is involved: this measures the checker, not the coach's writing.
"""

import collections
import random
import sqlite3
import sys
import time
from concurrent.futures import ProcessPoolExecutor
import chess
from app import coach, config, engine
from app.chesslib import NAME, V
from app.claims import Claim, verify

PER = 60


def sample(theme, n, r, skip=()):
    c = sqlite3.connect(f'file:{config.PUZZLES.as_posix()}?mode=ro', uri=True)
    ids = [x[0] for x in c.execute('select id from theme where theme=? order by id', (theme,))]
    for i in r.sample(ids, len(ids)):
        fen, moves, themes = c.execute(
            'select fen, moves, themes from puzzle where id=?', (i,)
        ).fetchone()
        if any(s in themes for s in skip):
            continue
        b = chess.Board(fen)
        m = moves.split()
        b.push_uci(m[0])
        yield b, [chess.Move.from_uci(x) for x in m[1:]]


def cases():
    r = random.Random(2026)
    out = []
    side = lambda c: 'white' if c else 'black'

    def add(b, truth, kind, text, **k):
        out.append((b.fen(), truth, kind, text, k))

    def take(theme, skip, f):
        n = 0
        for b, s in sample(theme, PER, r, skip):
            if f(b, s):
                n += 1
            if n == PER:
                return

    def others(b, m):
        return [x for x in b.legal_moves if x != m]

    def mates(b, x):
        b.push(x)
        y = b.is_checkmate()
        b.pop()
        return y

    def mate1(b, s):
        o = [x for x in others(b, s[0]) if not mates(b, x)]
        o = [x for x in o if b.gives_check(x)] or o
        if not o:
            return False
        for m, t in ((s[0], True), (r.choice(o), False)):
            add(b, t, 'checkmate', f'{b.san(m)} is checkmate.', move=b.san(m))
        return True

    def forced(b, s):
        m = b.san(s[0])
        add(b, True, 'forced_mate', f'{m} forces mate.', move=m)
        return True

    def not_forced(b, s):
        m = b.san(s[0])
        add(b, False, 'forced_mate', f'{m} forces mate.', move=m)
        return True  # Lichess rates these as a clear edge, not a mate

    def hanging(b, s):
        p = b.piece_type_at(s[0].to_square)
        x = b.copy()
        got = set()
        for i, m in enumerate(s):
            if i % 2 == 0 and x.piece_type_at(m.to_square):
                got.add(x.piece_type_at(m.to_square))
            x.push(m)
        no = [t for t in (5, 4, 3, 2) if t not in got and b.pieces(t, not b.turn)]
        if not p or V[p] < 3 or not no:
            return False
        for t, ok in ((p, True), (no[0], False)):
            add(
                b,
                ok,
                'wins_material',
                f'{b.san(s[0])} wins the {NAME[t]}.',
                move=b.san(s[0]),
                piece=NAME[t],
            )
        return True

    def fork(b, s):
        if len(s) < 3:
            return False
        a = b.copy()
        a.push(s[0])
        t = s[2].to_square
        k = a.king(a.turn)
        hit = a.attacks(s[0].to_square)
        if not (s[2].from_square == s[0].to_square and k in hit and t in hit and a.piece_at(t)):
            return False  # check first, then the same piece takes: a fork by its own solution
        no = [
            q
            for q in chess.SquareSet(a.occupied_co[a.turn])
            if q not in hit and V[a.piece_type_at(q)] >= 3
        ]
        if not no:
            return False
        for q, ok in ((t, True), (r.choice(no), False)):
            sq = [chess.square_name(k), chess.square_name(q)]
            add(
                b,
                ok,
                'fork',
                f'{b.san(s[0])} forks {sq[0]} and {sq[1]}.',
                move=b.san(s[0]),
                squares=sq,
            )
        return True

    def best(b, s):
        o = [x for x in others(b, s[0]) if not mates(b, x)]
        if not o:
            return False
        for m, ok in ((s[0], True), (r.choice(o), False)):
            add(
                b, ok, 'best_move', f'{b.san(m)} is the best move.', move=b.san(m)
            )  # Lichess only publishes puzzles with one good move
        return True

    def better(b, s):
        for c, ok in ((b.turn, True), (not b.turn, False)):
            add(
                b,
                ok,
                'better_side',
                f'{side(c).title()} is better.',
                side=side(c),
                line=[b.san(s[0])],
            )
        return True

    take('mateIn1', (), mate1)
    take('mateIn2', (), forced)
    take('advantage', ('mate',), not_forced)
    take('hangingPiece', ('mate',), hanging)
    take('fork', ('mate',), fork)
    take('quietMove', ('mate',), best)
    take('crushing', ('mate',), better)
    return out


def judge(chunk):
    out = []
    try:
        for fen, truth, kind, text, k in chunk:
            got, why = verify(
                Claim(
                    **dict(
                        dict(
                            quote=text,
                            kind=kind,
                            position='before',
                            line=[],
                            move='',
                            squares=[],
                            piece='',
                            side='',
                        ),
                        **k,
                    )
                ),
                fen,
                None,
            )
            pv = engine.shared(fen)[0][1]
            simple = not coach.check(
                text, dict(data=dict(fen=fen, move=pv[0], pv=pv, after=[], threat=None))
            )
            out.append((kind, truth, got, simple, text, fen, why))
    finally:
        engine.shared.close()
    return out


def main():
    t = time.time()
    C = cases()
    w = config.WORKERS
    with ProcessPoolExecutor(w) as p:
        R = [x for c in p.map(judge, [C[i::w] for i in range(w)]) for x in c]

    def line(name, rows):
        T = [x for x in rows if x[1]]
        F = [x for x in rows if not x[1]]
        pc = lambda a, b: f'{a}/{b} ({100 * a / b:.1f}%)' if b else '-'
        print(
            f'| {name} | {pc(sum(x[2] for x in T), len(T))} | {pc(sum(not x[2] for x in F), len(F))} | {pc(sum(not x[3] for x in F), len(F))} |'
        )

    print(
        '| Claim | True ones accepted | False ones caught | Caught by move check alone |\n|---|---|---|---|'
    )
    G = collections.defaultdict(list)
    for x in R:
        G[x[0]].append(x)
    for k in G:
        line(k.replace('_', ' '), G[k])
    line('**All**', R)
    print(f'\n{len(R)} statements in {time.time() - t:.0f} seconds')
    if '--errors' in sys.argv:
        for x in R:
            if x[1] != x[2]:
                print('true' if x[1] else 'false', x[4], '|', x[6], '|', x[5])


if __name__ == '__main__':
    main()
