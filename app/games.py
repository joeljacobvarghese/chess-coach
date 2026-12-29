"""The game list, and one game move by move."""

import json

import chess

from . import config, db, engine
from .chesslib import san_line, win

RESULT = {'won': 'score = 1', 'lost': 'score = 0', 'drawn': 'score = 0.5'}


def listing(uid, result='', skip=0, n=40):
    where = f' and {RESULT[result]}' if result in RESULT else ''
    rows = db.q(
        f"""select id, end_time, color, my_rating, opp_rating, opponent, score, result, opening,
                   summary, plies is not null analysed
            from games where user_id=?{where} order by end_time desc limit ? offset ?""",
        uid,
        n,
        skip,
    )
    for g in rows:
        s = json.loads(g.pop('summary') or 'null')
        g['mistakes'] = sum(count for count, _ in s['ev']['me'].values()) if s else None
    total = db.one(f'select count(*) n from games where user_id=?{where}', uid)['n']
    return dict(games=rows, total=total)


def _game(uid, gid):
    g = db.one('select * from games where user_id=? and id=?', uid, gid)
    if not g:
        raise db.Missing('That game does not exist.')
    return g


def show(uid, gid):
    """Every position with the player's winning chance, the clock and the better move."""
    g = _game(uid, gid)
    white = g['color'] == 'white'
    plies = json.loads(g['plies'] or 'null')
    clocks = json.loads(g['clk'] or '[]')
    moments = {m['ply']: m['id'] for m in db.q('select id, ply from moments where game_id=?', gid)}
    b = chess.Board()
    steps = []
    for i, uci in enumerate(json.loads(g['moves'])):
        mine = b.turn == white
        step = dict(
            fen=b.fen(),
            uci=uci,
            san=b.san(chess.Move.from_uci(uci)),
            mine=mine,
            clock=clocks[i] if i < len(clocks) else None,
        )
        if plies:
            p = plies[i]
            w0, w1 = win(p['cp']), win(p['cp_after'])
            loss = max(0, w0 - w1)
            step.update(
                chance=round(w1 if mine else 100 - w1),
                loss=round(loss),
                grade='mistake'
                if loss >= config.SERIOUS
                else 'inaccuracy'
                if loss >= config.HANDLED
                else '',
                moment=moments.get(i),
            )
            if step['grade'] and p['pv']:
                step.update(best=p['pv'][0], line=san_line(p['fen'], p['pv'], 7))
        steps.append(step)
        b.push_uci(uci)
    keep = 'id end_time color my_rating opp_rating opponent score result opening url'.split()
    return dict({k: g[k] for k in keep}, steps=steps, final=b.fen(), analysed=bool(plies))


def analyse(uid, gid):
    """Check one older game that the import skipped."""
    from . import pipeline

    g = _game(uid, gid)
    if not g['plies']:
        with engine.Batch() as batch:
            plies = batch.pool.submit(
                batch.game, json.loads(g['moves']), json.loads(g['clk'])
            ).result()
        db.run('update games set plies=? where id=?', json.dumps(plies), gid)
        pipeline._summaries(uid, db.one('select tc from users where id=?', uid)['tc'])
    return show(uid, gid)


def attempt(fen, uci):
    """What happens if this move is played instead."""
    loss, best, after = engine.move_loss(fen, uci)
    b = chess.Board(fen)
    san = b.san(chess.Move.from_uci(uci))
    b.push_uci(uci)
    return dict(
        san=san,
        loss=round(loss),
        good=loss <= config.ACCEPT,
        chance=round(win(-after[0])),
        was=round(win(best[0])),
        best=best[1][0],
        best_line=san_line(fen, best[1], 7),
        reply=san_line(b.fen(), after[1], 6),
    )
