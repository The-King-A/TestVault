"""学习首页、练习回顾与重新练习的静态契约。"""
import sys
import urllib.request

from back.app.api import server
from back.app.config import FRONT_ROOT

PAGES = ['study.html', 'practice.html', 'progress.html', 'assets.html', 'learning.html', 'tutorial.html', 'eval.html']


def _body(url, path):
    with urllib.request.urlopen(url + path) as response:
        assert response.status == 200
        return response.read().decode()


def test_static_map_covers_learning_home():
    assert server.STATIC_FILES['/home.html'] == 'pages/home.html'
    assert server.STATIC_FILES['/home.js'] == 'assets/js/home.js'
    assert server.STATIC_FILES['/home.css'] == 'assets/css/home.css'


def test_home_page_wires_assets():
    root = FRONT_ROOT
    body = (root / 'pages/home.html').read_text(encoding='utf-8')
    assert 'id="home-app"' in body
    assert 'href="/home.css"' in body and 'src="/home.js"' in body
    script = (root / 'assets/js/home.js').read_text(encoding='utf-8')
    for api in ('/api/learning', '/api/study', '/api/practice'):
        assert api in script
    assert "/learning.html#task/" in script and "/learning.html#review/" in script


def test_every_page_links_the_learning_home():
    for page in PAGES:
        body = (FRONT_ROOT / 'pages' / page).read_text(encoding='utf-8')
        assert 'href="/home.html"' in body, page


def test_learning_script_has_review_and_restart():
    script = (FRONT_ROOT / 'assets/js/learning.js').read_text(encoding='utf-8')
    assert "route[0]==='#review'" in script
    assert '练习回顾' in script and '重新练习' in script
    assert "state.busy=false;state.route='#task/'" in script


def test_completed_task_is_read_only_until_restart():
    script = (FRONT_ROOT / 'assets/js/learning.js').read_text(encoding='utf-8')
    # 完成自查后整页只读：勾选、输入框禁用，保存/提交/自查/推迟控件不渲染
    assert "const readOnly=p.status==='completed';" in script
    assert "input.disabled=!unlocked(t)||readOnly;" in script
    assert "...(readOnly?[el('span','本页只读 · 需要改动请用上方「重新练习」" in script
    assert "if(!readOnly){date=el('input'" in script
    assert "const defer=date?(date.value||null):(p.deferred_until||null);" in script
    # 重新练习必须二次确认且明确说明会清空
    assert "confirm('重新练习会清空这项任务已写的答案、步骤勾选和推迟安排" in script


def test_home_and_review_are_served_over_http():
    import tempfile
    from pathlib import Path
    from back.app.db.repositories.store import Store
    from back.app.db.learning_schema import upgrade_sqlite
    from back.app.db.study_schema import upgrade

    with tempfile.TemporaryDirectory(prefix='home-contract-') as directory:
        database = Path(directory) / 'home.db'
        store = Store(database)
        upgrade_sqlite(store)
        upgrade(store)
        httpd = server.create_server(0, database)
        import threading
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        url = 'http://127.0.0.1:%d' % httpd.server_port
        try:
            assert 'id="home-app"' in _body(url, '/home.html')
            assert 'id="home-app"' in _body(url, '/home.html')
            assert "route[0]==='#review'" in _body(url, '/learning.js')
            assert 'home-app' not in _body(url, '/study.html')
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)
