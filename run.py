"""Start the app:  python run.py [--port 8765] [--no-browser]"""

import os
import pathlib
import subprocess
import sys

HOME = pathlib.Path(os.environ.get('CHESS_COACH_HOME', pathlib.Path.home() / '.chess-coach'))
PY = HOME / 'venv' / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
if not PY.exists():
    sys.exit('Run "python setup.py" first.')
if pathlib.Path(sys.prefix).resolve() != (HOME / 'venv').resolve():
    try:
        sys.exit(subprocess.call([str(PY), __file__, *sys.argv[1:]]))
    except KeyboardInterrupt:
        sys.exit()
import threading
import uvicorn
import webbrowser

port = int(sys.argv[sys.argv.index('--port') + 1]) if '--port' in sys.argv else 8765
if '--no-browser' not in sys.argv:
    threading.Timer(1.5, webbrowser.open, [f'http://localhost:{port}']).start()
print(f'Chess coach is running at http://localhost:{port}  (press Ctrl+C to stop)')
uvicorn.run('app.server:app', host='127.0.0.1', port=port, log_level='warning')
