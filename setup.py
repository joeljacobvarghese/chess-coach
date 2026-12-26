"""One-time setup. Puts everything heavy in ~/.chess-coach: Python packages, Stockfish, puzzles, Maia.
python setup.py            full install
python setup.py --no-maia  skip the human-move model (~280 MB of packages)
"""

import hashlib
import os
import pathlib
import platform
import shutil
import subprocess
import sys
import urllib.request
import venv
import zipfile

HOME = pathlib.Path(os.environ.get('CHESS_COACH_HOME', pathlib.Path.home() / '.chess-coach'))
HOME.mkdir(exist_ok=True)
PY = HOME / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
SF = 'https://github.com/official-stockfish/Stockfish/releases/download/sf_19/'
SHA = {
    'stockfish-windows-arm64-universal.zip': '8372ad3f0d7276deb2c70f801f541ec7db463219fc6d9c7592864e542aa4f401',
    'stockfish-windows-x86-64-universal.zip': '3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7',
}


def fetch(url, dest):
    if dest.exists():
        return
    print('downloading', url, flush=True)
    tmp = dest.with_suffix(dest.suffix + '.part')
    with (
        urllib.request.urlopen(
            urllib.request.Request(url, headers={'User-Agent': 'personal-chess-study/0.1'})
        ) as r,
        open(tmp, 'wb') as f,
    ):
        shutil.copyfileobj(r, f, 1 << 20)
    tmp.replace(dest)


def packages():
    if not PY.exists():
        venv.create(HOME / 'venv', with_pip=True)
    here = pathlib.Path(__file__).parent
    files = ['requirements.txt'] + ([] if '--no-maia' in sys.argv else ['requirements-maia.txt'])
    subprocess.check_call(
        [
            str(PY),
            '-m',
            'pip',
            'install',
            '-q',
            '--disable-pip-version-check',
            *[x for f in files for x in ('-r', str(here / f))],
        ]
    )


def stockfish():
    if list((HOME / 'stockfish').rglob('*.exe')) or shutil.which('stockfish'):
        return
    if os.name != 'nt':
        sys.exit(
            'Please install Stockfish with your package manager (for example: brew install stockfish), then run this again.'
        )
    arm = 'arm' in (platform.machine() + os.environ.get('PROCESSOR_IDENTIFIER', '')).lower()
    name = f'stockfish-windows-{"arm64" if arm else "x86-64"}-universal.zip'
    z = HOME / name
    fetch(SF + name, z)
    if hashlib.sha256(z.read_bytes()).hexdigest() != SHA[name]:
        z.unlink()
        sys.exit('Stockfish download failed its checksum. Run setup again.')
    zipfile.ZipFile(z).extractall(HOME / 'stockfish')
    z.unlink()


def puzzles():
    if (HOME / 'puzzles.db').exists():
        return
    raw = HOME / 'lichess_db_puzzle.csv.zst'
    fetch('https://database.lichess.org/lichess_db_puzzle.csv.zst', raw)
    subprocess.check_call(
        [
            str(PY),
            str(pathlib.Path(__file__).parent / 'app' / 'build_puzzles.py'),
            str(raw),
            str(HOME / 'puzzles.db'),
        ]
    )
    raw.unlink()


def maia():
    if '--no-maia' in sys.argv:
        return
    code = f"import maia2.model as m; m.from_pretrained('rapid', device='cpu', save_root=r'{HOME / 'maia'}')"
    if subprocess.call([str(PY), '-c', code]):
        print(
            'Maia could not be set up. The app still works and will use Stockfish as the sparring partner.'
        )


if __name__ == '__main__':
    packages()
    stockfish()
    puzzles()
    maia()
    print('\nReady. Start the app with:  python run.py')
