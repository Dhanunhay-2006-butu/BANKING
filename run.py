import os
import sys
from pathlib import Path


project_dir = Path(__file__).resolve().parent
venv_dir = project_dir / '.venv'
venv_python = venv_dir / 'Scripts' / 'python.exe' if os.name == 'nt' else venv_dir / 'bin' / 'python'

if venv_python.is_file() and Path(sys.prefix).resolve() != venv_dir.resolve():
    arguments = [str(venv_python)]
    if getattr(sys.stdout, 'write_through', False):
        arguments.append('-u')
    arguments.extend([str(Path(__file__).resolve()), *sys.argv[1:]])
    os.execv(str(venv_python), arguments)

from app import app, init_db

if __name__ == '__main__':
    init_db()
    app.run(debug=app.config['DEBUG'], host='127.0.0.1', port=5000)