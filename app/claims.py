"""Checks one concrete statement about a position. The board or Stockfish decides, never a language model."""

import functools
from typing import Literal

import chess
from pydantic import BaseModel, Field

from . import config, engine
from .chesslib import NAME, V, line_gain, see, win

KINDS = Literal[
    'legal_move',
    'capture',
    'gives_check',
    'checkmate',
    'forced_mate',
    'wins_material',
    'best_move',
    'mistake',
    'threat',
    'attacks',
    'fork',
    'pinned',
    'undefended',
    'better_side',
    'other',
]


class Claim(BaseModel):
    quote: str = Field(description='The exact words in the text that make this claim.')
    kind: KINDS
    position: Literal['before', 'after'] = Field(
        description="The board the claim starts from: before the player's move, or after it."
    )
    line: list[str] = Field(
        description='Moves in standard notation played from that position before the claim applies. Usually empty.'
    )
    move: str = Field(
        description='The move the claim is about, in standard notation. Empty if there is none.'
    )
    squares: list[str] = Field(
        description='Squares the claim names, such as ["e5", "h8"]. For attacks, the attacker comes first.'
    )
    piece: Literal['', 'pawn', 'knight', 'bishop', 'rook', 'queen', 'king'] = Field(
        description='The piece taken or won, if one is named.'
    )
    side: Literal['', 'white', 'black', 'equal'] = Field(
        description='Who is better, or who is making the threat.'
    )


GUIDE = """Kinds of claim:
- legal_move: a move is possible. capture: move takes piece. gives_check, checkmate: what move does at once.
- forced_mate: move leads to a mate that cannot be stopped. wins_material: move wins piece, even if it takes a few moves.
- best_move: move is good or best. mistake: move is bad.
- threat: side is threatening to play move next. attacks: the piece on squares[0] attacks each other square.
- fork: move attacks every one of squares at once. pinned: the piece on squares[0] is pinned. undefended: the piece on squares[0] has no defender.
- better_side: side is better, or equal, once line has been played.
- other: a concrete statement about this position that fits none of these."""

LEAST = {
    'pawn': 1,
    'knight': 2,
    'bishop': 2,
    'rook': 3,
    'queen': 4,
}  # points the mover must end up ahead by, so an even trade is not "winning" a piece


@functools.lru_cache(4096)
def look(fen):
    return engine.shared(fen, config.DEEP)[0]


def points(b, mv):
    """Winning chance the mover gives up by playing mv."""
    a = b.copy(stack=False)
    a.push(mv)
    return max(0, win(look(b.fen())[0]) - win(-look(a.fen())[0]))


def pinned(b, sq):
    """Pinned to the king, or to a piece worth more than the one in front of it."""
    c = b.color_at(sq)
    if b.is_pinned(c, sq):
        return True
    gone = b.copy(stack=False)
    gone.remove_piece_at(sq)
    for t in chess.SquareSet(b.occupied_co[c]):
        if V[b.piece_type_at(t)] <= V[b.piece_type_at(sq)] or t == sq:
            continue
        for a in gone.attackers(not c, t) - b.attackers(not c, t):
            if V[b.piece_type_at(a)] < V[b.piece_type_at(t)]:
                return True
    return False


def verify(c, fen, played):
    """(True or False, reason). Anything that cannot be confirmed counts as False."""
    b = chess.Board(fen)
    if c.position == 'after':
        b.push_uci(played)
    for s in c.line:
        try:
            b.push_san(s)
        except ValueError:
            return False, f'{s} is not possible there'
    if c.kind == 'other':
        return False, 'this cannot be checked'
    try:
        sq = [chess.parse_square(s) for s in c.squares]
    except ValueError:
        return False, 'it names a square that does not exist'

    if c.kind == 'better_side':
        if not c.side:
            return False, 'it does not say which side'
        cp = look(b.fen())[0]
        w = win(cp if b.turn else -cp)
        real = 'white' if w >= 60 else 'black' if w <= 40 else 'equal'
        return real == c.side, f'Stockfish gives White a {round(w)}% winning chance'
    if c.kind in ('attacks', 'pinned', 'undefended'):
        if not sq or any(b.piece_at(s) is None for s in sq):
            return False, 'there is no piece on that square'
        p = b.piece_at(sq[0])
        name = f'the {NAME[p.piece_type]} on {c.squares[0]}'
        if c.kind == 'pinned':
            ok = pinned(b, sq[0])
            return ok, f'{name} {"is" if ok else "is not"} pinned'
        if c.kind == 'undefended':
            d = b.attackers(p.color, sq[0])
            return not d, f'{name} has {len(d)} defenders'
        miss = [
            chess.square_name(t)
            for t in sq[1:]
            if t not in b.attacks(sq[0]) or b.color_at(t) == p.color
        ]
        return (
            len(sq) > 1 and not miss,
            f'{name} does not attack {", ".join(miss)}' if miss else f'{name} attacks them',
        )

    if c.kind == 'threat' and c.side in ('white', 'black') and b.turn != (c.side == 'white'):
        if b.is_check():
            return False, 'the other side is in check and has to answer that first'
        b.push(chess.Move.null())
        b = b.copy(stack=False)
    try:
        mv = b.parse_san(c.move)
    except ValueError:
        return False, f'{c.move or "the move"} is not possible there'
    a = b.copy(stack=False)
    a.push(mv)
    san = b.san(mv)
    if c.kind == 'legal_move':
        return True, f'{san} is legal'
    if c.kind == 'capture':
        t = 1 if b.is_en_passant(mv) else b.piece_type_at(mv.to_square)
        return bool(t) and c.piece in (
            '',
            NAME[t],
        ), f'{san} takes a {NAME[t]}' if t else f'{san} takes nothing'
    if c.kind == 'gives_check':
        return a.is_check(), f'{san} {"gives" if a.is_check() else "does not give"} check'
    if c.kind == 'checkmate':
        return a.is_checkmate(), f'{san} {"is" if a.is_checkmate() else "is not"} checkmate'
    if c.kind == 'fork':
        good = [t for t in sq if t in a.attacks(mv.to_square) and a.color_at(t) == a.turn]
        return len(sq) > 1 and len(good) == len(
            sq
        ), f'{san} attacks {", ".join(map(chess.square_name, good)) or "none of those squares"}'
    if c.kind == 'threat':
        ok = (
            a.is_checkmate()
            or (b.is_capture(mv) and see(b, mv) >= 1)
            or line_gain(b.fen(), [mv.uci(), *look(a.fen())[1]], b.turn) >= 2
        )
        return ok, f'{san} {"would win something" if ok else "would not win anything"}'
    if c.kind in ('best_move', 'mistake'):
        n = points(b, mv)
        return (n <= config.ACCEPT) == (
            c.kind == 'best_move'
        ), f'{san} gives up {round(n)} points of winning chance'
    cp, pv = look(a.fen())
    if c.kind == 'forced_mate':
        return (
            a.is_checkmate() or cp < -9000,
            f'{san} {"forces mate" if cp < -9000 else "does not force mate"}',
        )
    return wins(b, mv, pv, c.piece, san)


def wins(b, mv, reply, piece, san):
    """Does mv really win this piece, judged on Stockfish's own continuation?"""
    line = [mv.uci(), *reply]
    us = b.turn
    gain = line_gain(b.fen(), line, us)
    x = b.copy(stack=False)
    taken = set()
    for u in line:
        m = chess.Move.from_uci(u)
        if x.turn == us and x.is_capture(m):
            taken.add('pawn' if x.is_en_passant(m) else NAME[x.piece_type_at(m.to_square)])
        x.push(m)
    ok = gain >= LEAST.get(piece, 1) and (not piece or piece in taken)
    return ok, f'{san} wins {gain} points of material' + (
        f' and takes {", ".join(sorted(taken))}' if taken else ''
    ) if gain > 0 else f'{san} does not win material'
