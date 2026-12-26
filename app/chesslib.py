"""Pure chess logic: winning chances, exchanges, motifs, mistake labels. No engine, no database."""

import math

import chess

V = {1: 1, 2: 3, 3: 3, 4: 5, 5: 9, 6: 0}
NAME = {1: 'pawn', 2: 'knight', 3: 'bishop', 4: 'rook', 5: 'queen', 6: 'king'}


def win(cp):
    """Winning chance 0-100 for the side the score belongs to."""
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * max(-1500, min(1500, cp)))) - 1)


def material(b, c):
    return sum(V[p.piece_type] * (1 if p.color == c else -1) for p in b.piece_map().values())


def line_gain(fen, pv, c):
    """Material side c nets along an engine line, stopping at the first quiet move after ply 3."""
    b = chess.Board(fen)
    m0 = material(b, c)
    for i, u in enumerate(pv):
        mv = chess.Move.from_uci(u)
        if i >= 3 and not (b.is_capture(mv) or b.is_check()):
            break
        b.push(mv)
    return material(b, c) - m0


def see(b, mv):
    """Material won by a capture if both sides then trade sensibly on that square."""
    vic = (
        1
        if b.is_en_passant(mv)
        else V[b.piece_type_at(mv.to_square)]
        if b.piece_at(mv.to_square)
        else 0
    )
    if mv.promotion:
        vic += V[mv.promotion] - 1
    b.push(mv)
    rec = list(b.generate_legal_captures(to_mask=chess.BB_SQUARES[mv.to_square]))
    best = (
        max(0, see(b, min(rec, key=lambda m: V[b.piece_type_at(m.from_square)] or 100)))
        if rec
        else 0
    )
    b.pop()
    return vic - best


def threat(b, attacker):
    """Best simple capture `attacker` would have if it were their move: (value, move, board seen from their side)."""
    c = b.copy(stack=False)
    if c.turn != attacker:
        if c.is_check():
            return 0, None, c
        c.push(chess.Move.null())
        c = c.copy(stack=False)
    v, m = max(
        ((see(c, m), m) for m in c.generate_legal_captures()), key=lambda x: x[0], default=(0, None)
    )
    return v, m, c


def motif(fen, pv):
    """Name the winning idea behind pv[0]."""
    b = chess.Board(fen)
    us = b.turn
    mv = chess.Move.from_uci(pv[0])
    if b.is_capture(mv) and see(b, mv) >= 2:
        return 'free piece'
    b.push(mv)
    pt = b.piece_type_at(mv.to_square)
    them = not us
    hit = [
        s
        for s in b.attacks(mv.to_square)
        if b.color_at(s) == them
        and (
            b.piece_type_at(s) == 6
            or V[b.piece_type_at(s)] > V[pt]
            or (V[b.piece_type_at(s)] >= 3 and not b.attackers(them, s))
        )
    ]
    if len(hit) >= 2:
        return 'fork'
    for s in chess.SquareSet(b.occupied_co[them]):
        if V[b.piece_type_at(s)] >= 3 and b.is_pinned(them, s) and mv.to_square in b.pin(them, s):
            return 'pin'
    return 'check' if b.is_check() else 'quiet move'


def phase(b, ply):
    big = sum(V[p.piece_type] for p in b.piece_map().values() if p.piece_type not in (1, 6))
    return 'endgame' if big <= 26 else 'opening' if ply < 20 else 'middlegame'


def label(p, b):
    """Weakness key and motif for a serious mistake p (engine record) in position b."""
    c = b.turn
    mv = chess.Move.from_uci(p['move'])
    a = b.copy(stack=False)
    a.push(mv)
    if p['cp_after'] < -9000:
        return 'mate_threats', 'mate'
    if p['cp'] > 9000:
        return 'missed_mates', 'mate'
    after = p['pv_after']
    lost = line_gain(a.fen(), after, not c) if after else 0
    won = line_gain(p['fen'], p['pv'], c) if p['pv'] else 0
    if lost >= 2 and after:
        r = chess.Move.from_uci(after[0])
        mo = motif(a.fen(), after)
        if a.is_capture(r) and see(a, r) >= 2:
            if r.to_square == mv.to_square:
                return 'loose_pieces', 'moved into danger'
            v, tm, _ = threat(b, not c)
            return (
                ('ignored_threats', 'free piece')
                if v >= 2 and tm.to_square == r.to_square
                else ('loose_pieces', 'left behind')
            )
        return 'allowed_tactics', mo
    if won >= 2:
        return 'missed_tactics', motif(p['fen'], p['pv'])
    return ('small_losses' if lost >= 1 or won >= 1 else 'positional'), ''


def san_line(fen, ucis, n=6):
    b = chess.Board(fen)
    out = []
    for i, u in enumerate(ucis[:n]):
        m = chess.Move.from_uci(u)
        if m not in b.legal_moves:
            break
        out.append(
            (f'{b.fullmove_number}.' if b.turn else f'{b.fullmove_number}...' if i == 0 else '')
            + b.san(m)
        )
        b.push(m)
    return ' '.join(out)


def legal(fen):
    """Every legal move with its SAN and resulting position, so the browser needs no chess rules."""
    b = chess.Board(fen)
    out = {}
    for m in b.legal_moves:
        s = b.san(m)
        b.push(m)
        out[m.uci()] = {'san': s, 'fen': b.fen()}
        b.pop()
    o = b.outcome(claim_draw=False)
    return {
        'fen': fen,
        'turn': 'w' if b.turn else 'b',
        'check': chess.square_name(b.king(b.turn)) if b.is_check() else None,
        'moves': out,
        'over': None
        if not o
        else {
            'reason': o.termination.name.lower().replace('_', ' '),
            'winner': None if o.winner is None else 'w' if o.winner else 'b',
        },
    }
