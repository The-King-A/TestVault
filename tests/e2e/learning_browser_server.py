"""Isolated learning browser host: explicit extension, port 0, EOF cleanup."""
import json
import sys
import tempfile
import threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from back.app.api.server import create_server
from back.app.db.repositories.store import Store
from back.app.db.learning_schema import upgrade_sqlite

with tempfile.TemporaryDirectory(prefix='learning-browser-') as directory:
    database = Path(directory) / 'learning.db'
    upgrade_sqlite(Store(database))
    server = create_server(port=0, database=database)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}', 'temporary': True, 'directory': directory}), flush=True)
    try:
        sys.stdin.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
