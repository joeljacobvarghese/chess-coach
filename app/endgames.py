"""Classic endings played out against Stockfish. Each one says when a win or a draw slips away."""

import time

import chess

from . import db, engine
from .chesslib import legal, san_line

GROUPS = {'mates': 'Basic mates', 'pawns': 'King and pawn', 'pieces': 'Rook, queen and bishop'}
DRILLS = {
    'queen_mate': dict(
        name='Mate with the queen',
        group='mates',
        goal='win',
        fen='8/8/8/4k3/8/8/8/K6Q w - - 0 1',
        idea='Use the queen to shrink the box around the king, then bring your own king. Leave the king a square until it is mate.',
    ),
    'rook_mate': dict(
        name='Mate with the rook',
        group='mates',
        goal='win',
        fen='8/8/8/4k3/8/8/8/K6R w - - 0 1',
        idea='Cut the king off with the rook, walk your king up, and check only when the two kings face each other.',
    ),
    'two_bishops': dict(
        name='Mate with two bishops',
        group='mates',
        goal='win',
        fen='8/8/8/4k3/8/8/8/K1B2B2 w - - 0 1',
        idea='Keep the bishops side by side so they form a wall, and use your king to push the other king into a corner.',
    ),
    'king_leads': dict(
        name='King in front of the pawn',
        group='pawns',
        goal='win',
        fen='4k3/8/8/4K3/4P3/8/8/8 w - - 0 1',
        idea='Lead with the king and let the pawn follow. A king on the sixth rank in front of its pawn always wins.',
    ),
    'key_squares': dict(
        name='A spare pawn move',
        group='pawns',
        goal='win',
        fen='8/8/4k3/8/4K3/8/4P3/8 w - - 0 1',
        idea='When the kings face each other, the side that must move gives way. A quiet pawn move passes the turn.',
    ),
    'hold_pawn': dict(
        name='Stop a pawn on the sixth',
        group='pawns',
        goal='draw',
        fen='4k3/8/4P3/4K3/8/8/8/8 b - - 0 1',
        idea='Stay in front of the pawn. When you must step back, go straight back so you can face the king when it comes forward.',
    ),
    'square_rule': dict(
        name='Catch the runaway pawn',
        group='pawns',
        goal='draw',
        fen='8/7p/8/8/8/3K4/8/k7 w - - 0 1',
        idea='Draw a square from the pawn to its last rank. If your king can step inside it, you catch the pawn.',
    ),
    'outside_passer': dict(
        name='The pawn far from the rest',
        group='pawns',
        goal='win',
        fen='8/5pk1/8/6p1/P5P1/6K1/5P2/8 w - - 0 1',
        idea='The far pawn drags the king away. While it is busy there, take the pawns it left behind.',
    ),
    'breakthrough': dict(
        name='Break through three pawns',
        group='pawns',
        goal='win',
        fen='6k1/ppp5/8/PPP5/8/8/8/6K1 w - - 0 1',
        idea='Three against three can be broken by giving up two. Start with the middle pawn.',
    ),
    'lucena': dict(
        name='Build a bridge',
        group='pieces',
        goal='win',
        fen='1K1k4/1P6/8/8/8/8/r7/2R5 w - - 0 1',
        idea='Drive their king one file away, then put your rook on the fourth rank to block the checks.',
    ),
    'philidor': dict(
        name='Hold on the third rank',
        group='pieces',
        goal='draw',
        fen='4k3/8/8/3KP3/8/r7/8/7R b - - 0 1',
        idea='Keep the rook on the rank in front of their king. Once the pawn steps onto it, go far behind and give checks.',
    ),
    'rook_v_pawn': dict(
        name='Rook against a far pawn',
        group='pieces',
        goal='win',
        fen='8/8/8/8/3k4/3p4/7R/5K2 w - - 0 1',
        idea='Bring your king before you do anything else. The rook cannot stop the pawn and win it alone.',
    ),
    'queen_v_pawn': dict(
        name='Queen against a pawn on the seventh',
        group='pieces',
        goal='win',
        fen='8/1K6/8/8/8/8/3pk3/7Q w - - 0 1',
        idea='Check until their king has to stand in front of its pawn. Each time it does, bring your king one step closer.',
    ),
    'wrong_bishop': dict(
        name='The wrong bishop',
        group='pieces',
        goal='draw',
        fen='7k/8/8/6K1/7P/8/8/5B2 b - - 0 1',
        idea='The bishop cannot control the corner where the pawn promotes. Stay in that corner and nothing can move you.',
    ),
}
WINNING, HOLDING = 200, -150  # centipawns for the player: still a win, still a draw
SURVIVE, LIMIT = 12, 60  # moves to hold a draw, and to finish a win


def score(b, me):
    """Centipawns for the player, and Stockfish's line from here."""
    cp, line = engine.shared(b.fen())[0]
    return (cp if b.turn == me else -cp), line


def holds(goal, cp):
    return cp >= (WINNING if goal == 'win' else HOLDING)


def listing(uid):
    done = {
        r['drill']: r
        for r in db.q(
            'select drill, count(*) tries, max(ok) solved from drills where user_id=? group by drill',
            uid,
        )
    }
    return dict(
        groups=GROUPS,
        drills=[
            dict(
                key=k,
                name=d['name'],
                group=d['group'],
                goal=d['goal'],
                fen=d['fen'],
                color='white' if ' w ' in d['fen'] else 'black',
                tries=done.get(k, {}).get('tries', 0),
                solved=bool(done.get(k, {}).get('solved')),
            )
            for k, d in DRILLS.items()
        ],
    )


def start(key):
    d = DRILLS[key]
    return dict(key=key, name=d['name'], goal=d['goal'], idea=d['idea'], pos=legal(d['fen']))


def finished(b, d, me, promoted):
    """The result if the drill is over, else None."""
    win = d['goal'] == 'win'
    if b.is_checkmate():
        ok = b.turn != me
        return dict(ok=ok, text='Checkmate.' if ok else 'You were checkmated.')
    if b.is_stalemate() or b.is_insufficient_material() or b.is_repetition(3):
        why = (
            'stalemate'
            if b.is_stalemate()
            else 'there is not enough left to mate with'
            if b.is_insufficient_material()
            else 'the position came up three times'
        )
        return dict(ok=not win, text=f'Draw: {why}.')
    if win and promoted:
        return dict(ok=True, text='You promoted safely. The rest is the queen mate.')
    played = b.ply() // 2
    if not win and played >= SURVIVE:
        return dict(ok=True, text=f'You held for {SURVIVE} moves, and it is still a draw.')
    if win and played >= LIMIT:
        return dict(
            ok=False, text=f'No mate after {LIMIT} moves. It is still winning, so try again.'
        )
    return None


def replay(key, moves):
    b = chess.Board(DRILLS[key]['fen'])
    for u in moves:
        try:
            b.push_uci(u)
        except ValueError:
            raise ValueError('That move is not possible here.')
    return b


def play(key, moves):
    """Replay the drill, judge the player's last move, then answer it with Stockfish."""
    d = DRILLS[key]
    me = chess.Board(d['fen']).turn
    b = replay(key, moves[:-1])
    before = b.copy()
    if b.turn != me or b.is_game_over():
        raise ValueError('That move is not possible here.')
    b = replay(key, moves)
    mv = b.peek()
    out = dict(done=False, ok=True, reply=None, san=before.san(mv))
    promoted = bool(mv.promotion) and not b.attackers(b.turn, mv.to_square)
    end = finished(b, d, me, False)
    cp = None if end else score(b, me)[0]
    if not end and not holds(d['goal'], cp):
        best = score(before, me)[1]
        good = before.san(chess.Move.from_uci(best[0]))
        lost = 'win' if d['goal'] == 'win' else 'draw'
        end = dict(
            ok=False,
            slipped=True,
            text=f'{out["san"]} lets the {lost} go. {good} keeps it.',
            best=best[0],
            line=san_line(before.fen(), best, 7),
        )
    if not end and promoted:
        end = finished(b, d, me, True)
    if not end:
        reply = b.parse_uci(score(b, me)[1][0])
        out['reply'] = dict(uci=reply.uci(), san=b.san(reply))
        b.push(reply)
        end = finished(b, d, me, False)
    if end:
        out.update(end, done=True)
    out['pos'] = legal(b.fen())
    return out


def hint(key, moves):
    b = replay(key, moves)
    if b.is_game_over():
        raise ValueError('This one is already over.')
    return dict(move=score(b, b.turn)[1][0])


def record(uid, key, ok, moves):
    db.run(
        'insert into drills(user_id,drill,ok,moves,ts) values(?,?,?,?,?)',
        uid,
        key,
        int(ok),
        moves,
        time.time(),
    )
