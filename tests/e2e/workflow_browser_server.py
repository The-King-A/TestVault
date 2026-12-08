"""Disposable workflow browser fixture: explicit SQLite, random port, EOF cleanup."""
import json
import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from back.app.api.server import create_server
from back.app.db.repositories.store import Store
from back.app.db.learning_schema import upgrade_sqlite
from back.app.db.study_schema import upgrade

with tempfile.TemporaryDirectory(prefix='workflow-browser-') as directory:
    database = Path(directory) / 'workflow.db'
    store = Store(database)
    upgrade_sqlite(store)
    upgrade(store)
    server = create_server(0, database)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(json.dumps(dict(url=f'http://127.0.0.1:{server.server_port}', temporary=True, directory=directory)), flush=True)
    try:
        sys.stdin.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
