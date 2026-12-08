"""Directory layout contracts; no test opens the formal default database."""
import ast
import importlib
import json
from pathlib import Path
import subprocess
import sys
import threading
import urllib.error
import urllib.request

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODULES = {
    'back.app.api.server': 'back/app/api/server.py',
    'back.app.services.workbench': 'back/app/services/workbench.py',
    'back.app.services.assets': 'back/app/services/assets.py',
    'back.app.db.repositories.store': 'back/app/db/repositories/store.py',
    'back.app.db.migrations.runner': 'back/app/db/migrations/runner.py',
    'back.app.db.seeds.builtin': 'back/app/db/seeds/builtin.py',
    'back.tools.backup': 'back/tools/backup.py',
    'back.app.llm.clients.openai_compatible': 'back/app/llm/clients/openai_compatible.py',
    'back.app.llm.prompts.test_cases': 'back/app/llm/prompts/test_cases.py',
}
STATIC = {'/':'pages/study.html', '/study.html':'pages/study.html',
          '/practice.html':'pages/practice.html', '/progress.html':'pages/progress.html',
          '/progress.js':'assets/js/progress.js', '/study.js':'assets/js/study.js',
          '/practice.js':'assets/js/practice.js', '/study.css':'assets/css/study.css',
          '/learning.html':'pages/learning.html',
          '/tutorial.html':'pages/tutorial.html', '/learning.js':'assets/js/learning.js',
          '/learning.css':'assets/css/learning.css', '/assets.html':'pages/assets.html',
          '/assets.js':'assets/js/assets.js', '/assets.css':'assets/css/assets.css',
          '/home.html':'pages/home.html', '/home.js':'assets/js/home.js',
          '/home.css':'assets/css/home.css', '/notice.js':'assets/js/notice.js', '/notice.css':'assets/css/notice.css', '/eval.html':'pages/eval.html', '/eval.js':'assets/js/eval.js', '/eval.css':'assets/css/eval.css',
          '/compare.html':'pages/compare.html', '/compare.js':'assets/js/compare.js', '/compare.css':'assets/css/compare.css'}


def load(name):
    relative = MODULES.get(name, 'back/app/config.py')
    assert (ROOT / relative).is_file(), f'Canonical module missing: {relative}'
    return importlib.import_module(name)


@pytest.mark.parametrize('name,relative', MODULES.items())
def test_canonical_modules_have_real_implementations(name, relative):
    module = load(name)
    assert Path(module.__file__).resolve() == ROOT / relative


def test_default_database_is_project_root_relative_from_other_cwd(tmp_path, monkeypatch):
    config = load('back.app.config')
    workbench = load('back.app.services.workbench')
    server = load('back.app.api.server')
    assert config.PROJECT_ROOT == ROOT
    assert config.DEFAULT_DATABASE == ROOT / 'data/workbench.db'
    assert config.FRONT_ROOT == ROOT / 'front'
    paths = []
    class FakeStore:
        def __init__(self, path): paths.append(path)
    monkeypatch.setattr(workbench, 'Store', FakeStore)
    monkeypatch.chdir(tmp_path)
    workbench.Workbench()
    host = server.create_server(0)
    host.server_close()
    assert paths == [None, None]  # runtime configuration selects MySQL
    assert not (tmp_path / 'data').exists()


def test_original_public_urls_and_allowlist_from_other_cwd(tmp_path, monkeypatch):
    server = load('back.app.api.server')
    assert server.STATIC_FILES == STATIC
    monkeypatch.chdir(tmp_path)
    host = server.create_server(0, tmp_path / 'isolated.db')
    thread = threading.Thread(target=host.serve_forever, daemon=True)
    thread.start()
    try:
        for url, relative in STATIC.items():
            with urllib.request.urlopen(f'http://127.0.0.1:{host.server_port}{url}') as response:
                assert response.read() == (ROOT / 'front' / relative).read_bytes()
        for url in ('/front/pages/index.html', '/back/app/config.py', '/../server.py', '/%2e%2e/server.py', '/data/workbench.db', '/pages/index.html'):
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(f'http://127.0.0.1:{host.server_port}{url}')
            assert error.value.code == 404
    finally:
        host.shutdown()
        thread.join()
        host.server_close()


def test_prompt_extraction_preserves_original_prompt_text(tmp_path):
    workbench = load('back.app.services.workbench')
    prompt_module = load('back.app.llm.prompts.test_cases')
    app = workbench.Workbench(tmp_path / 'prompt.db')
    context = app.store.capture_context('S01')
    scenario = context['scenario']
    for review in (False, True):
        manual = [{'title':'manual','steps':'act','expected':'result'}]
        instruction = ('审查以下手工用例，指出有证据的问题、缺失及不确定性，不要声称已执行。用中文文本回答。' if review else
                       '返回JSON数组，每项含title,precondition,steps,expected,risk字符串。risk从给定风险选取，给出具体输入及可验证断言，不要声称已执行。只输出JSON。')
        separator = chr(10)
        expected = separator.join([instruction, '需求：'+scenario['requirement'], '风险：'+json.dumps(scenario['risks'],ensure_ascii=False), '手工用例：'+json.dumps(manual,ensure_ascii=False), '关联条款：'+json.dumps(context['clauses'],ensure_ascii=False), '关联知识：'+json.dumps(context['knowledge'],ensure_ascii=False)])

        assert prompt_module.build_prompt(context, manual, review) == expected


def test_cli_and_thin_compatibility_launcher():
    server = load('back.app.api.server')
    launcher = importlib.import_module('server')
    assert launcher.create_server is server.create_server
    assert launcher.main is server.main
    for args in (['-m','back.app.api.server','--help'], ['-m','back.tools.backup','--help'], [str(ROOT / 'server.py'),'--help']):
        result = subprocess.run([sys.executable, *args], cwd=ROOT, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    assert not any((ROOT / name).exists() for name in ('core.py','assets.py','storage.py','migrations.py','seed.py','backup.py','schema.sql'))
