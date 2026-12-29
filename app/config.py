"""Paths and constants. Everything personal or large lives in ~/.chess-coach, never in the repo."""

import os
import pathlib
import shutil

HOME = pathlib.Path(os.environ.get('CHESS_COACH_HOME', pathlib.Path.home() / '.chess-coach'))
ROOT = pathlib.Path(__file__).resolve().parent.parent
DB, PUZZLES, MAIA = (
    pathlib.Path(os.environ.get('CHESS_COACH_DB', HOME / 'app.db')),
    HOME / 'puzzles.db',
    HOME / 'maia',
)


def stockfish(home=HOME):
    exe = next(
        (
            p
            for p in (home / 'stockfish').rglob('stockfish*')
            if p.is_file()
            and (p.suffix == '.exe' or os.access(p, os.X_OK))
            and p.suffix in ('.exe', '')
        ),
        None,
    )
    return str(exe) if exe else shutil.which('stockfish')


UA = 'personal-chess-study/0.1'
MAX_GAMES, ANALYSE = 600, int(os.environ.get('CHESS_COACH_GAMES', 200))
FIRST_LOOK = min(40, ANALYSE // 2)  # games kept, analysed, and analysed before the first report
QUICK, DEEP = 60_000, 200_000  # Stockfish nodes per position
WORKERS = max(1, min(6, (os.cpu_count() or 4) - 2))
SERIOUS, HANDLED, ACCEPT = (
    15,
    7,
    5,
)  # winning-chance points: serious mistake / handled fine / counts as correct
MODEL = os.environ.get('CHESS_COACH_MODEL', 'claude-opus-5-6')
_env = ROOT / '.env'
if _env.exists():
    for line in _env.read_text(encoding='utf-8').splitlines():
        k, _, v = line.partition('=')
        if v.strip() and not k.strip().startswith('#'):
            os.environ.setdefault(k.strip(), v.strip().strip('"\''))
