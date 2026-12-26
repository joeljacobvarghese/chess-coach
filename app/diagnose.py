"""From engine data to a ranked list of weaknesses, always compared with the player's own opponents."""

import collections
import json
import statistics as st

import chess

from . import config, db
from .chesslib import NAME, label, line_gain, motif, phase, threat, win
from .importer import base_inc

VERSION = 1
# train = how well puzzles can address it; themes are Lichess puzzle themes
SKILLS = {
    'loose_pieces': dict(
        name='Leaving pieces loose',
        train=1.0,
        themes=['hangingPiece', 'defensiveMove', 'trappedPiece'],
        rule='Before you let go of a piece, count attackers and defenders on its new square and on the square it left.',
        what='You move a piece somewhere it can be taken, or stop guarding one that was protected.',
    ),
    'ignored_threats': dict(
        name='Missing direct threats',
        train=1.0,
        themes=['defensiveMove', 'hangingPiece'],
        rule='Before every move ask: if it were their turn again, what would they take?',
        what='Your opponent was already threatening something, and you played elsewhere.',
    ),
    'allowed_tactics': dict(
        name='Walking into tactics',
        train=0.9,
        themes=['fork', 'pin', 'discoveredAttack', 'skewer', 'defensiveMove'],
        rule='After choosing a move, look at every check and capture it gives your opponent.',
        what='Your move lets your opponent play a fork, pin or combination.',
    ),
    'missed_tactics': dict(
        name='Missing winning tactics',
        train=1.0,
        themes=['fork', 'hangingPiece', 'pin', 'discoveredAttack', 'deflection'],
        rule='When your opponent moves, ask what that piece stopped protecting.',
        what='You had a way to win material and played something else.',
    ),
    'mate_threats': dict(
        name='Allowing mate',
        train=1.0,
        themes=['backRankMate', 'defensiveMove', 'mateIn2', 'exposedKing'],
        rule='Whenever their queen or rook points at your king, check their forcing moves first.',
        what='A forced checkmate appeared after your move.',
    ),
    'missed_mates': dict(
        name='Missing checkmates',
        train=1.0,
        themes=['mateIn1', 'mateIn2', 'backRankMate', 'mateIn3'],
        rule='When their king is short of squares, look at every check before anything else.',
        what='You had a forced mate and played something else.',
    ),
    'endgame': dict(
        name='Endgame technique',
        train=0.8,
        themes=['pawnEndgame', 'rookEndgame', 'endgame', 'queenEndgame'],
        rule='In endgames, bring the king to the centre and count pawn races before moving.',
        what='You lose ground in simplified positions without an obvious blunder.',
    ),
    'small_losses': dict(
        name='Losing pawns',
        train=0.5,
        themes=['hangingPiece', 'intermezzo', 'advantage'],
        rule='Check the pawns your move leaves behind, not only the pieces.',
        what='You drop a pawn, or do not take one that was free.',
    ),
    'positional': dict(
        name='Drifting without a plan',
        train=0.25,
        themes=['quietMove', 'defensiveMove', 'equality'],
        rule='No tactic on the board? Improve your worst-placed piece.',
        what='Your position gets worse without losing anything immediately.',
    ),
}


def summarise(g):
    """Everything one analysed game contributes. Cached on the game row."""
    P = json.loads(g['plies'])
    base, inc = base_inc(g['tc'])
    mine = g['color'] == 'white'
    w = lambda c: 'me' if c == mine else 'opp'
    s = dict(
        v=VERSION,
        ev={'me': {}, 'opp': {}},
        chance={'me': {}, 'opp': {}},
        long={'me': 0, 'opp': 0},
        longbad={'me': 0, 'opp': 0},
        peak={'me': None, 'opp': None},
        moments=[],
        early=[],
    )
    left = {True: base, False: base}
    run = {'me': 0, 'opp': 0}
    for i, p in enumerate(P):
        b = chess.Board(p['fen'])
        c = b.turn
        who = w(c)
        w0, w1 = win(p['cp']), win(p['cp_after'])
        loss = max(0, w0 - w1)
        before = left[c]
        clk = p['clk'] if p['clk'] is not None else before
        spent = max(0, before + (inc if i > 1 else 0) - clk)
        left[c] = clk
        if spent > base / 20:
            s['long'][who] += 1
            s['longbad'][who] += loss >= config.SERIOUS
        run[who] = run[who] + 1 if w0 >= 85 else 0
        if run[who] >= 2:
            s['peak'][who] = i
        if (
            i
            and win(P[i - 1]['cp']) - win(P[i - 1]['cp_after']) >= config.SERIOUS
            and p['pv']
            and (p['cp'] > 9000 or line_gain(p['fen'], p['pv'], c) >= 2)
        ):
            k = 'mate' if p['cp'] > 9000 else motif(p['fen'], p['pv'])
            h = s['chance'][who].setdefault(k, [0, 0])
            h[0] += loss < config.HANDLED
            h[1] += 1
        if i < 20 and who == 'me' and loss >= 8:
            s['early'].append(dict(fen=p['fen'], move=p['move'], best=p['pv'][0], loss=round(loss)))
        if loss < config.SERIOUS:
            continue
        key, mo = label(p, b)
        ph = phase(b, i)
        if ph == 'endgame' and key in ('small_losses', 'positional'):
            key = 'endgame'
        e = s['ev'][who].setdefault(key, [0, 0])
        e[0] += 1
        e[1] += loss
        if who == 'me':
            alts = p.get('alts') or [[p['cp'], p['pv']]]
            v, tm, seen = threat(b, not c)
            s['moments'].append(
                dict(
                    ply=i,
                    key=key,
                    motif=mo,
                    loss=round(loss, 1),
                    fen=p['fen'],
                    move=p['move'],
                    pv=p['pv'],
                    after=p['pv_after'],
                    w0=round(w0),
                    w1=round(w1),
                    phase=ph,
                    spent=round(spent, 1),
                    low=before < base / 10,
                    prev=P[i - 1]['move'] if i else None,
                    accept=[a[1][0] for a in alts if a[1] and w0 - win(a[0]) <= config.ACCEPT],
                    gap=round(w0 - win(alts[1][0])) if len(alts) > 1 else 0,
                    threat=[seen.fen(), tm.uci()] if v >= 2 else None,
                )
            )
    return s


def clocks(games):
    """Clock habits need no engine, so they use every imported game."""
    out = {}
    beh = collections.defaultdict(list)
    for m in (10, 20, 30, 40):
        out[m] = [[], []]
    for g in games:
        ck = json.loads(g['clk'])
        base, _ = base_inc(g['tc'])
        me, op = (ck[::2], ck[1::2]) if g['color'] == 'white' else (ck[1::2], ck[::2])
        for m in out:
            if min(len(me), len(op)) >= m and me[m - 1] is not None and op[m - 1] is not None:
                out[m][0].append(me[m - 1])
                out[m][1].append(op[m - 1])
                if m == 30:
                    d = (me[m - 1] - op[m - 1]) / base
                    beh['behind' if d < -0.15 else 'ahead' if d > 0.15 else 'level'].append(
                        g['score']
                    )
    rows = [
        dict(
            move=m,
            n=len(a),
            me=st.median(a),
            opp=st.median(o),
            low_me=sum(x < base / 10 for x in a) / len(a),
            low_opp=sum(x < base / 10 for x in o) / len(o),
        )
        for m, (a, o) in out.items()
        if len(a) >= 10
    ]
    return dict(rows=rows, by={k: dict(n=len(v), score=sum(v) / len(v)) for k, v in beh.items()})


def diagnose(uid):
    """Aggregate all game summaries into the stored report."""
    u = db.one('select * from users where id=?', uid)
    G = db.q('select *, ? tc from games where user_id=? order by end_time', u['tc'], uid)
    A = [g for g in G if g['summary']]
    n = len(A)
    if not n:
        return None
    S = [json.loads(g['summary']) for g in A]
    skills = []
    gap = {
        r['key']: r
        for r in db.q(
            'select key, sum(loss*p_target)/sum(loss) t, sum(loss*p_own)/sum(loss) o from moments where user_id=? and p_target is not null group by key',
            uid,
        )
    }
    for key, cfg in SKILLS.items():
        me = [s['ev']['me'].get(key, [0, 0]) for s in S]
        op = [s['ev']['opp'].get(key, [0, 0]) for s in S]
        cnt = sum(x[0] for x in me)
        loss = sum(x[1] for x in me) / n
        f = gap.get(key)
        find = f['t'] if f else 0.4
        blocks = [
            dict(
                end=A[min(i + 24, n - 1)]['end_time'],
                per_game=sum(x[0] for x in me[i : i + 25]) / len(me[i : i + 25]),
                n=len(me[i : i + 25]),
            )
            for i in range(n % 25 if n > 25 else 0, n, 25)
        ]
        skills.append(
            dict(
                key=key,
                name=cfg['name'],
                what=cfg['what'],
                rule=cfg['rule'],
                count=cnt,
                games=sum(x[0] > 0 for x in me),
                per_game=cnt / n,
                opp_per_game=sum(x[0] for x in op) / n,
                cost=round(loss, 1),
                enough=cnt >= 8,
                priority=round(loss * (0.5 + find) * cfg['train'], 2),
                find_own=f and f['o'],
                find_target=f and f['t'],
                blocks=blocks,
            )
        )
    skills.sort(key=lambda s: (-s['enough'], -s['priority']))
    ch = {w: collections.defaultdict(lambda: [0, 0]) for w in ('me', 'opp')}
    for s in S:
        for w in ch:
            for k, (h, t) in s['chance'][w].items():
                for kk in (k, 'all'):
                    ch[w][kk][0] += h
                    ch[w][kk][1] += t
    conv = {
        w: [
            sum(
                (g['score'] if w == 'me' else 1 - g['score']) == 1
                for g, s in zip(A, S)
                if s['peak'][w] is not None
            ),
            sum(s['peak'][w] is not None for s in S),
        ]
        for w in ch
    }
    ck = clocks(G)
    long = {w: sum(s['long'][w] for s in S) / n for w in ch}
    habits = []
    r30 = next((r for r in ck['rows'] if r['move'] == 30), None)
    base, _ = base_inc(u['tc'])
    if (
        r30
        and r30['n'] >= 20
        and ((r30['opp'] - r30['me']) / base > 0.05 or r30['low_me'] - r30['low_opp'] > 0.06)
    ):
        r20 = next(r for r in ck['rows'] if r['move'] == 20)
        f = lambda s: f'{int(s // 60)}:{int(s % 60):02d}'
        habits.append(
            dict(
                key='clock',
                name='Running low on time',
                what=f'At move 30 you usually have {f(r30["me"])} left; your opponents have {f(r30["opp"])}.',
                rule=f'Aim for {f(max(r20["opp"] * 0.97, r20["me"]))} at move 20 and {f(max(r30["opp"] * 0.97, r30["me"]))} at move 30. Save long thinks for positions with checks or captures.',
            )
        )
    if conv['me'][1] >= 8 and conv['me'][0] / conv['me'][1] < 0.85:
        habits.append(
            dict(
                key='conversion',
                name='Winning games that slip away',
                what=f'You were clearly winning in {conv["me"][1]} games and did not win {conv["me"][1] - conv["me"][0]} of them.',
                rule='When winning: trade pieces, keep your king safe, and check for stalemate before every quiet move.',
            )
        )
    ho = [
        dict(
            end=G[min(i + 9, len(G) - 1)]['end_time'], rating=G[min(i + 9, len(G) - 1)]['my_rating']
        )
        for i in range(0, len(G), 10)
    ]
    d = dict(
        games=n,
        imported=len(G),
        rating=G[-1]['my_rating'],
        score=sum(g['score'] for g in A) / n,
        skills=skills,
        habits=habits,
        clocks=ck,
        long=long,
        longbad={
            w: sum(s['longbad'][w] for s in S) / max(1, sum(s['long'][w] for s in S)) for w in ch
        },
        chances={w: {k: v for k, v in ch[w].items()} for w in ch},
        convert=conv,
        ratings=ho,
        colours={
            c: dict(n=len(x), score=sum(x) / len(x))
            for c in ('white', 'black')
            if (x := [g['score'] for g in G if g['color'] == c])
        },
    )
    db.put(uid, 'diagnosis', d)
    return d
