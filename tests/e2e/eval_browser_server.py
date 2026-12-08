"""Disposable eval browser host: a stub OpenAI-compatible model plus the app.

The stub never touches a real provider, so the browser test can drive the whole
generate -> judge -> suggest flow without spending tokens. It answers on prompt
markers published by back/app/llm/prompts/case_eval.py.
"""
import json
import os
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from back.app.api.server import create_server
from back.app.db.learning_schema import upgrade_sqlite
from back.app.db.repositories.store import Store
from back.app.db.study_schema import upgrade
from back.app.services.eval_workflow import EvalService

CASES = [
    {"title": "库存刚好为 1 时下单成功", "type": "boundary", "priority": "P0",
     "precondition": "商品库存为 1，用户已登录", "steps": ["打开商品详情", "数量填 1 并下单"],
     "data": "库存 1", "expected": "订单创建成功，库存变为 0", "risk": "下边界", "trace": "需求第 2 条"},
    {"title": "库存为 0 时下单被拒绝", "type": "exception", "priority": "P0",
     "precondition": "商品库存为 0", "steps": ["尝试下单"],
     "data": "库存 0", "expected": "提示库存不足，订单不创建", "risk": "无效输入", "trace": "需求第 2 条"},
]


def generation_text():
    return json.dumps({"cases": CASES,
                       "open_questions": ["库存扣减与订单创建是否同一事务？"],
                       "assumptions": ["假设库存服务与订单服务同步调用"]}, ensure_ascii=False)


def review_text(index, verdict):
    # One case is deliberately weak and the rest are clean, so the page has a
    # real split to render instead of every case landing on the same score.
    # The stub speaks the v4 contract: it lists gaps, it never grades.
    weak = {"executable": {"data_values": "missing", "steps_doable": "partial"},
            "verifiable": {"no_side_effect": "missing"},
            "coverage": {"exception_path": "missing"},
            "traceable": {"trace_point": "missing"}}
    cases = [{"index": i,
              "gaps": weak if i == index else {},
              "evidence": {name: "引用原文：并发两次下单后库存为 0"
                           for name in ("executable", "verifiable", "coverage",
                                        "independence", "clarity", "traceable")},
              "defects": [{"severity": "major", "where": "第 2 步",
                            "problem": "缺少库存并发扣减的验证", "fix": "补一条并发下单后库存为 0 的断言"}]
                         if i == index else [],
              "rewrite": {"title": "并发下单只成功一次", "precondition": "库存置 1",
                          "steps": ["并发两次下单", "只允许一单成功"], "expected": "只有一单成功",
                          "risk": "库存超卖", "priority": "P0", "data": "库存=1"}
                         if i == index else None}
             for i in range(len(CASES))]
    return json.dumps({"cases": cases,
                       "rank": list(range(len(CASES))),
                       "weakest_index": index,
                       "summary": {"overall_comment": "整体可执行，覆盖可以更细。",
                                   "top_risks": ["库存超卖"]}}, ensure_ascii=False)


def refine_text():
    candidate = dict(CASES[0])
    candidate["title"] = "库存刚好为 1 且并发下单时只成功一次"
    candidate["steps"] = ["库存置 1", "并发两次下单", "只允许一单成功"]
    return json.dumps({"case": candidate, "changes": "补并发校验", "reason": "覆盖缺口"}, ensure_ascii=False)


class Stub(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        body = json.loads(self.rfile.read(length) or b'{}')
        messages = body.get('messages') or [{}]
        text = messages[0].get('content', '')
        if '待评审用例' in text:
            reply = review_text(0, 'reject')
        elif '原用例（第' in text:
            reply = refine_text()
        else:
            reply = generation_text()
        payload = json.dumps({"model": body.get('model', 'stub'),
                              "choices": [{"message": {"content": reply}}],
                              "usage": {"prompt_tokens": 10, "completion_tokens": 20}}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


with tempfile.TemporaryDirectory(prefix='eval-browser-') as directory:
    root = Path(directory)
    stub = ThreadingHTTPServer(('127.0.0.1', 0), Stub)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{stub.server_port}/v1"
    config = {"slots": [
        {"id": "flash", "label": "桩生成", "base_url": base, "model": "stub-flash",
         "api_key": "stub-key", "temperature": 0.2, "max_tokens": 8000, "timeout": 30},
        {"id": "pro", "label": "桩评审甲", "base_url": base, "model": "stub-pro",
         "api_key": "stub-key", "temperature": 0.1, "max_tokens": 16000, "timeout": 30},
    ]}
    config_path = root / 'models.json'
    config_path.write_text(json.dumps(config), encoding='utf-8')
    os.environ['AI_MODELS_FILE'] = str(config_path)
    store = Store(root / 'eval.db')
    upgrade_sqlite(store)
    upgrade(store)
    from back.app.db import eval_schema
    with store.connect() as db:
        store.dialect.begin(db, write=True)
        eval_schema.upgrade(db, store.dialect.name)
    server = create_server(0, root / 'eval.db')
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(json.dumps({"url": f"http://127.0.0.1:{server.server_port}",
                      "temporary": True, "directory": directory}), flush=True)
    try:
        sys.stdin.read()
    finally:
        server.shutdown()
        server.server_close()
        stub.shutdown()
