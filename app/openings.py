"""The player's real repertoire, built from their games."""

import collections
import json

import chess

from . import db, engine
from .chesslib import legal, san_line


def _key(b):
    return ' '.join(b.fen().split()[:4])


def explore(uid, color, moves):
    """What happens after these moves, in this player's games."""
    b = chess.Board()
    for u in moves:
        b.push_uci(u)
    kids = collections.defaultdict(list)
    names = collections.Counter()
    n = len(moves)
    tot = []
    for g in db.q(
        'select moves, score, opening from games where user_id=? and color=?', uid, color
    ):
        mv = json.loads(g['moves'])
        if mv[:n] != moves:
            continue
        tot.append(g['score'])
        names[g['opening']] += 1
        if len(mv) > n:
            kids[mv[n]].append(g['score'])
    out = [
        dict(uci=u, san=b.san(chess.Move.from_uci(u)), n=len(s), score=sum(s) / len(s))
        for u, s in kids.items()
    ]
    return dict(
        pos=legal(b.fen()),
        prev=moves[-1] if moves else None,
        line=san_line(chess.STARTING_FEN, moves, 40),
        games=len(tot),
        score=sum(tot) / len(tot) if tot else None,
        name=names.most_common(1)[0][0] if names else '',
        mine=b.turn == (color == 'white'),
        moves=sorted(out, key=lambda x: -x['n']),
    )


def lines(uid):
    """Openings by name with results."""
    d = collections.defaultdict(list)
    for g in db.q('select color, opening, score from games where user_id=?', uid):
        d[g['color'], ' '.join(g['opening'].split(':')[0].split()[:4])].append(g['score'])
    return sorted(
        [
            dict(color=c, name=o or 'Unnamed', n=len(s), score=sum(s) / len(s))
            for (c, o), s in d.items()
            if len(s) >= 5
        ],
        key=lambda x: -x['n'],
    )


_leaks = {}


def leaks(uid):
    """Early mistakes in positions the player keeps reaching. Kept until new games arrive."""
    stamp = tuple(
        db.one(
            'select count(*) n, count(summary) s, max(end_time) t from games where user_id=?', uid
        ).values()
    )
    if _leaks.get(uid, (None,))[0] != stamp:
        _leaks[uid] = stamp, find_leaks(uid)
    return _leaks[uid][1]


def find_leaks(uid):
    freq = collections.Counter()
    bad = {}
    for g in db.q('select moves, color from games where user_id=?', uid):
        b = chess.Board()
        for u in json.loads(g['moves'])[:20]:
            if b.turn == (g['color'] == 'white'):
                freq[_key(b)] += 1
            b.push_uci(u)
    for g in db.q('select summary, url from games where user_id=? and summary is not null', uid):
        for e in json.loads(g['summary'])['early']:
            k = (_key(chess.Board(e['fen'])), e['move'])
            r = bad.setdefault(
                k, dict(fen=e['fen'], move=e['move'], best=e['best'], loss=0, times=0, url=g['url'])
            )
            r['times'] += 1
            r['loss'] = max(r['loss'], e['loss'])
    out = [
        dict(
            r,
            seen=freq[k[0]],
            san=san_line(r['fen'], [r['move']], 1),
            best_san=san_line(r['fen'], [r['best']], 1),
            white=' w ' in r['fen'],
        )
        for k, r in bad.items()
        if freq[k[0]] >= 3
    ]
    return sorted(out, key=lambda r: -r['loss'] * r['times'] * min(r['seen'], 20) ** 0.5)[:20]


def make_cards(uid):
    from .training import add_card

    for l in leaks(uid)[:12]:
        a = engine.shared(l['fen'], mpv=3)
        from .chesslib import win

        acc = [x[1][0] for x in a if win(a[0][0]) - win(x[0]) <= 4]
        if l['move'] not in acc:
            add_card(
                uid,
                'opening',
                l['fen'],
                'opening',
                dict(accept=acc, pv=a[0][1], played=l['move'], n=l['seen'], url=l['url']),
            )
