"""python run_tests.py              all tests
python run_tests.py --demo       watch the agents work offline, with sample model replies
python run_tests.py --benchmark  score the claim checker on Lichess puzzles (add --errors to list its mistakes)"""

import os
import pathlib
import subprocess
import sys

HOME = pathlib.Path(os.environ.get('CHESS_COACH_HOME', pathlib.Path.home() / '.chess-coach'))
PY = HOME / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
a = sys.argv[1:]
what = next((x for x in ('demo', 'benchmark') if f'--{x}' in a), None)
cmd = (
    [f'tests.{what}', *[x for x in a if x != f'--{what}']]
    if what
    else [
        'unittest',
        'tests.test_app',
        'tests.test_ai',
        'tests.test_claims',
        'tests.test_games',
        *a,
    ]
)
sys.exit(subprocess.call([str(PY), '-m', *cmd], cwd=pathlib.Path(__file__).parent))
