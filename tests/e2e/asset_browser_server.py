"""Disposable browser-test host. stdin EOF shuts down and removes the temp DB."""
import json
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from back.app.api.server import create_server

with tempfile.TemporaryDirectory(prefix='asset-browser-') as directory:
    server = create_server(port=0, database=Path(directory) / 'workbench.db')
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(json.dumps({'url': f'http://127.0.0.1:{server.server_port}', 'temporary': True, 'directory': directory}), flush=True)
    try:
        sys.stdin.read()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
