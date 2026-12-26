"""Stockfish and Maia. Background analysis owns its engines; the UI shares one engine behind a lock."""

import random
import threading
from concurrent.futures import ThreadPoolExecutor

import chess
import chess.engine

from . import config
from .chesslib import win


def _open(hash_mb=64):
    exe = config.stockfish()
    if not exe:
        raise RuntimeError('Stockfish is not installed. Run: python setup.py')
    e = chess.engine.SimpleEngine.popen_uci(exe, timeout=60)
    e.configure({'Threads': 1, 'Hash': hash_mb})
    return e


def analyse_with(e, board, nodes, mpv=1):
    """[[cp for side to move, [uci...]], ...] best first."""
    if board.is_game_over():
        return [[-10000 if board.is_checkmate() else 0, []]]
    r = e.analyse(board, chess.engine.Limit(nodes=nodes), multipv=mpv)
    r = r if isinstance(r, list) else [r]
    return [
        [i['score'].relative.score(mate_score=10000), [m.uci() for m in i.get('pv', [])[:8]]]
        for i in r
    ]


class Shared:
    def __init__(s):
        s.lock = threading.Lock()
        s.e = None

    def __call__(s, fen, nodes=config.DEEP, mpv=1):
        with s.lock:
            for attempt in (0, 1):
                try:
                    if s.e is None:
                        s.e = _open()
                    return analyse_with(s.e, chess.Board(fen), nodes, mpv)
                except chess.engine.EngineError:
                    s.close()
                    if attempt:
                        raise

    def close(s):
        try:
            s.e and s.e.close()
        finally:
            s.e = None


shared = Shared()


def move_loss(fen, uci):
    """Winning chance given up by a move, plus the best line."""
    best = shared(fen)[0]
    b = chess.Board(fen)
    b.push_uci(uci)
    after = shared(b.fen())[0]
    return max(0, win(best[0]) - win(-after[0])), best, after


class Batch:
    """Analyse many games in parallel."""

    def __enter__(s):
        s.loc = threading.local()
        s.all = []
        s.pool = ThreadPoolExecutor(config.WORKERS)
        return s

    def __exit__(s, *a):
        s.pool.shutdown(wait=True, cancel_futures=True)
        for e in s.all:
            try:
                e.quit()
            except Exception:
                pass

    def game(s, moves, clk):
        if not hasattr(s.loc, 'e'):
            s.loc.e = _open()
            s.all.append(s.loc.e)
        e = s.loc.e
        b = chess.Board()
        prev = analyse_with(e, b, config.QUICK)[0]
        out = []
        for i, u in enumerate(moves):
            fen = b.fen()
            b.push_uci(u)
            cur = analyse_with(e, b, config.QUICK)[0]
            p = dict(
                fen=fen,
                move=u,
                clk=clk[i] if i < len(clk) else None,
                cp=prev[0],
                pv=prev[1],
                cp_after=-cur[0],
                pv_after=cur[1],
            )
            if win(p['cp']) - win(p['cp_after']) >= 12:
                d = analyse_with(e, chess.Board(fen), config.DEEP, 3)
                a = analyse_with(e, b, config.DEEP)[0]
                p.update(cp=d[0][0], pv=d[0][1], alts=d, cp_after=-a[0], pv_after=a[1])
            out.append(p)
            prev = cur
        return out


class Maia:
    """Predicts what humans of a given rating play. Optional."""

    def __init__(s):
        s.lock = threading.Lock()
        s.m = None
        s.bad = None

    @property
    def installed(s):
        return s.bad is None and any(config.MAIA.glob('*.pt'))

    def load(s):
        if s.m or s.bad:
            return
        try:
            import torch

            torch.set_num_threads(2)
            from maia2 import inference, model

            s.inf = inference
            s.m = model.from_pretrained(type='rapid', device='cpu', save_root=str(config.MAIA))
            s.prep = inference.prepare()
        except Exception as e:
            s.bad = str(e)

    def probs(s, fen, rating, opp=None):
        if not s.installed:
            return None
        with s.lock:
            s.load()
            if s.bad:
                return None
            return s.inf.inference_each(s.m, s.prep, fen, int(rating), int(opp or rating))[0]


maia = Maia()


def bot_move(fen, rating):
    """A human-like move at a rating. Falls back to a deliberately weakened Stockfish."""
    b = chess.Board(fen)
    p = maia.probs(fen, rating)
    if p:
        c = [
            (m, x) for m, x in p.items() if x >= 0.03 and chess.Move.from_uci(m) in b.legal_moves
        ] or [(max(p, key=p.get), 1)]
        return random.choices([m for m, _ in c], [x for _, x in c])[0], 'maia'
    lines = shared(fen, 20_000, 5)
    spread = max(40, 420 - rating // 6)
    return max(lines, key=lambda l: l[0] + random.gauss(0, spread))[1][0], 'stockfish'
