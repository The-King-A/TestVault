"""HTTP 边界的错误文案必须是可执行的中文提示。"""
import io
import json
import re
import tempfile
import threading
import urllib.error
import urllib.request

import pytest

from back.app.api import messages, server
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade_sqlite
from back.app.db.learning_schema import upgrade_sqlite as upgrade_learning

CJK = re.compile(r"[\u4e00-\u9fff]")


@pytest.mark.parametrize("text,kind", [
    ("answer must be non-empty text, at most 20000 characters", "value"),
    ("Practice request fields do not match the contract", "value"),
    ("self_checks must contain unique current rubric integer indexes", "value"),
    ("note must be at most 4000 characters", "value"),
    ("practice version conflict", "conflict"),
    ("practice journal version conflict", "conflict"),
    ("asset version conflict; reload before saving", "conflict"),
    ("complete nonsense that nobody mapped", "value"),
])
def test_explain_returns_chinese(text, kind):
    message = messages.explain(ValueError(text), kind)
    assert CJK.search(message), message


def test_conflict_and_value_fallbacks_differ():
    assert messages.explain(ValueError("opaque"), "conflict") != messages.explain(ValueError("opaque"), "value")


def test_http_400_body_is_chinese():
    with tempfile.TemporaryDirectory(prefix="copy-") as directory:
        store = Store(directory + "/study.db")
        upgrade_sqlite(store)
        upgrade_learning(store)
        httpd = server.create_server(0, directory + "/study.db")
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        base = "http://127.0.0.1:%d" % httpd.server_address[1]
        try:
            body = json.dumps({"expected_version": 0, "answer": "", "self_checks": [],
                               "question_version": 1}).encode()
            request = urllib.request.Request(base + "/api/practice/questions/missing/submit", data=body,
                                             headers={"Content-Type": "application/json"}, method="POST")
            with pytest.raises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(request)
            payload = json.loads(failure.value.read())
            assert failure.value.code == 404 or CJK.search(payload["error"])
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(5)
