"""仅绑定回环地址的本地开发服务。python -m back.app.api.server"""
import argparse
import json
import mimetypes
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from back.app.config import DEFAULT_DATABASE, FRONT_ROOT
from urllib.parse import parse_qs, urlsplit
from back.app.services.assets import ASSETS, AssetService, ConflictError
from back.app.services.workbench import Workbench
from back.app.services.workflow import ReviewWorkflow
from back.app.services.learning import LearningService, LearningUnavailableError
from back.app.db.learning_schema import TABLES as LEARNING_TABLES, extension_present as learning_extension_present
from back.app.db.study_schema import TABLES as STUDY_TABLES, extension_present as study_extension_present
from back.app.api.study_routes import dispatch as study_dispatch
from back.app.api.eval_http import dispatch as eval_dispatch
from back.app.services.case_executions import CaseExecutionService, CaseExecutionUnavailableError
from back.app.api.messages import explain

# Complete schema-v1 export. Identifiers are trusted constants, never URL text.
EXPORT_TABLES = (
    'knowledge_nodes', 'knowledge_relations', 'documents', 'clauses',
    'knowledge_clause_links', 'scenarios', 'scenario_knowledge_links',
    'scenario_clause_links', 'scenario_risks', 'scenario_samples', 'test_cases',
    'case_knowledge_links', 'case_clause_links', 'case_risk_links', 'notes',
    'note_knowledge_links', 'note_scenario_links', 'note_case_links', 'ai_runs',
    'run_snapshots', 'human_reviews', 'asset_revisions', 'schema_migrations', 'seed_imports',
)
STATIC_FILES = {'/':'pages/study.html', '/study.html':'pages/study.html',
                '/progress.html':'pages/progress.html', '/progress.js':'assets/js/progress.js',
                '/practice.html':'pages/practice.html', '/study.js':'assets/js/study.js',
                '/practice.js':'assets/js/practice.js', '/study.css':'assets/css/study.css',
                '/learning.html':'pages/learning.html',
                '/tutorial.html':'pages/tutorial.html', '/learning.js':'assets/js/learning.js',
                '/learning.css':'assets/css/learning.css', '/assets.html':'pages/assets.html',
                '/assets.js':'assets/js/assets.js', '/assets.css':'assets/css/assets.css',
                '/home.html':'pages/home.html', '/home.js':'assets/js/home.js',
                '/home.css':'assets/css/home.css', '/notice.js':'assets/js/notice.js', '/notice.css':'assets/css/notice.css', '/eval.html':'pages/eval.html', '/eval.js':'assets/js/eval.js', '/eval.css':'assets/css/eval.css',
                '/compare.html':'pages/compare.html', '/compare.js':'assets/js/compare.js', '/compare.css':'assets/css/compare.css'}

# Retired pages stay reachable by URL but point at the pages that replaced them,
# so bookmarks and old links do not 404 after the navigation was narrowed.
REDIRECTS = {'/workflow.html':'/eval.html', '/workbench.html':'/home.html', '/index.html':'/home.html'}


class NotFoundError(Exception):
    pass


def export_data(app):
    """Compatibility display fields plus lossless typed rows (not a restore format)."""
    result = app.bootstrap()
    # One transaction preserves cross-table audit/link/snapshot consistency. The
    # compatibility bootstrap is a display view; tables are the complete evidence.
    with app.store.connect() as db:
        app.store.dialect.begin(db)
        tables = {table:[dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY {app.store.dialect.export_order(table)}')]
                  for table in EXPORT_TABLES}
        if learning_extension_present(db, app.store.dialect.name):
            tables.update({table:[dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY {app.store.dialect.export_order(table)}')]
                           for table in LEARNING_TABLES})
        if study_extension_present(db, app.store.dialect.name):
            tables.update({table:[dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY {app.store.dialect.export_order(table)}')]
                           for table in STUDY_TABLES})
        # The migration preserves original records only on older installations.
        # Export that fixed optional name without accepting arbitrary SQL tables.
        if app.store.dialect.has_legacy(db):
            tables['records'] = [dict(row) for row in db.execute('SELECT * FROM records ORDER BY rowid')]
    result['tables'] = tables
    result['assets'] = {kind:tables[spec[0]] for kind, spec in ASSETS.items()}
    result['revisions'] = [dict(row, body=json.loads(row['body_json'])) for row in tables['asset_revisions']]
    return result


def make_handler(app):
    assets = AssetService(app.store)

    def require_asset(kind, aid):
        # Explicit existence checks distinguish missing IDs from bad field input.
        table = ASSETS[kind][0]
        with app.store.connect() as db:
            if db.execute(f'SELECT 1 FROM {table} WHERE id=?', (aid,)).fetchone() is None:
                raise NotFoundError()

    def require_run(rid):
        with app.store.connect() as db:
            if db.execute('SELECT 1 FROM ai_runs WHERE id=?', (rid,)).fetchone() is None:
                raise NotFoundError()

    class Handler(BaseHTTPRequestHandler):
        def send(self, status, data, content_type='application/json; charset=utf-8', attachment=False):
            body = json.dumps(data, ensure_ascii=False).encode() if isinstance(data,(dict,list)) else data
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            if attachment:
                self.send_header('Content-Disposition', 'attachment; filename="workbench-export.json"')
            self.end_headers()
            self.wfile.write(body)

        def redirect(self, location):
            body = ('<!doctype html><meta charset="utf-8"><title>页面已迁移</title>'
                    '<p>这个页面已经并入 <a href="%s">%s</a>。</p>' % (location, location)).encode()
            self.send_response(302)
            self.send_header('Location', location)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def safe_error(self, error):
            if isinstance(error, (LearningUnavailableError, CaseExecutionUnavailableError)):
                return self.send(500, {'error':str(error)})
            if isinstance(error, NotFoundError):
                return self.send(404, {'error':'路径不存在'})
            if isinstance(error, ConflictError):
                return self.send(409, {'error':explain(error, 'conflict')})
            if isinstance(error, (ValueError, UnicodeDecodeError)):
                return self.send(400, {'error':explain(error, 'value')})
            # Unexpected failures stay opaque to the browser but must be visible
            # in the local console, otherwise a bug looks like a service outage.
            traceback.print_exc()
            return self.send(500, {'error':'服务内部错误，请查看本地服务状态'})

        def do_GET(self):
            try:
                parsed = urlsplit(self.path)
                path = parsed.path
                parts = path.split('/')
                dispatched = study_dispatch(app.store, 'GET', parsed)
                if dispatched is not None:
                    return self.send(*dispatched)
                dispatched = eval_dispatch(app.store, 'GET', parsed)
                if dispatched is not None:
                    return self.send(*dispatched)
                if path == '/api/learning':
                    return self.send(200, LearningService(app.store).bootstrap())
                if path == '/api/bootstrap':
                    return self.send(200, app.bootstrap())
                if path == '/api/export':
                    return self.send(200, export_data(app), attachment=True)
                if len(parts) == 5 and parts[1:3] == ['api','cases'] and parts[3] and parts[4] == 'executions':
                    try:
                        return self.send(200, CaseExecutionService(app.store).list(parts[3]))
                    except KeyError:
                        return self.send(404, {'error': '用例不存在或已删除'})
                if len(parts) in (4,5,6) and parts[1:3] == ['api','assets'] and parts[3] in ASSETS:
                    kind = parts[3]
                    if len(parts) == 4:
                        query = parse_qs(parsed.query, keep_blank_values=True)
                        flags = query.get('include_archived', ['0'])
                        if len(flags) != 1 or flags[0] not in ('0','1'):
                            raise ValueError('include_archived must be 0 or 1')
                        return self.send(200, assets.list(kind, include_archived=flags[0]=='1'))
                    if parts[4] and (len(parts)==5 or parts[5]=='revisions'):
                        require_asset(kind, parts[4])
                        result = assets.get(kind, parts[4]) if len(parts)==5 else assets.revisions(kind, parts[4])
                        return self.send(200, result)
                if len(parts)==4 and parts[1:3]==['api','runs'] and parts[3]:
                    require_run(parts[3])
                    return self.send(200, next(run for run in app.records('run') if run['id']==parts[3]))
                if path in REDIRECTS:
                    return self.redirect(REDIRECTS[path])
                if path in STATIC_FILES:
                    target = FRONT_ROOT/STATIC_FILES[path]
                    if target.is_file():
                        mime = mimetypes.guess_type(target.name)[0] or 'application/octet-stream'
                        return self.send(200, target.read_bytes(), mime+'; charset=utf-8')
                raise NotFoundError()
            except Exception as error:
                self.safe_error(error)

        def discard_rejected_body(self, size):
            """Best-effort bounded drain avoids resetting ordinary rejected uploads.

            Never trust declared Content-Length for unlimited reads: cap both
            bytes and total wall time, and close rather than parse another request.
            """
            import time
            self.close_connection = True
            remaining = min(max(size, 0), 1_065_536)
            deadline = time.monotonic() + 0.25
            previous_timeout = self.connection.gettimeout()
            try:
                while remaining:
                    timeout = deadline - time.monotonic()
                    if timeout <= 0:
                        break
                    self.connection.settimeout(timeout)
                    chunk = self.rfile.read1(min(65_536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
            except OSError:
                pass
            finally:
                self.connection.settimeout(previous_timeout)

        def do_POST(self):
            # Reject cross-origin browser writes to the local service.
            origin = self.headers.get('Origin')
            host = self.headers.get('Host','')
            if origin and origin != 'http://'+host:
                return self.send(403, {'error':'不允许跨来源写入'})
            if not self.headers.get('Content-Type','').lower().startswith('application/json'):
                return self.send(415, {'error':'请发送application/json'})
            try:
                size = int(self.headers.get('Content-Length','0'))
                if size < 1 or size > 1_000_000:
                    self.discard_rejected_body(size)
                    raise ValueError('请求长度必须在1至1000000字节之间')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data,dict):
                    raise ValueError('请求必须是JSON对象')
                parsed = urlsplit(self.path)
                dispatched = study_dispatch(app.store, 'POST', parsed, data)
                if dispatched is not None:
                    return self.send(*dispatched)
                dispatched = eval_dispatch(app.store, 'POST', parsed, data)
                if dispatched is not None:
                    return self.send(*dispatched)
                path = parsed.path
                parts = path.split('/')
                status = 201
                if path == '/api/learning/plan':
                    result = LearningService(app.store).save_plan(data)
                    status = 200
                elif len(parts)==5 and parts[1:4]==['api','learning','tasks'] and parts[4]:
                    learning = LearningService(app.store)
                    if parts[4] not in learning.tasks:
                        raise NotFoundError()
                    result = learning.save_task(parts[4], data)
                    status = 200
                elif len(parts) == 5 and parts[1:3] == ['api','cases'] and parts[3] and parts[4] == 'executions':
                    try:
                        result = CaseExecutionService(app.store).create(parts[3], data)
                        status = 201
                    except KeyError:
                        return self.send(404, {'error': '用例不存在或已删除'})
                elif len(parts) in (4,5) and parts[1:3]==['api','assets'] and parts[3] in ASSETS:
                    if len(parts)==4:
                        result = assets.create(parts[3], data)
                    elif parts[4]:
                        require_asset(parts[3], parts[4])
                        result = assets.update(parts[3], parts[4], data)
                        status = 200
                    else:
                        raise NotFoundError()
                elif path == '/api/cases':
                    result = app.add_case(data)
                elif path == '/api/notes':
                    result = app.add_note(data)
                elif path == '/api/workflow/run':
                    if parsed.query:
                        raise ValueError('工作流不接受query参数')
                    result = ReviewWorkflow(app).run(data)
                    status = 200
                elif path in ('/api/runs','/api/review'):
                    result = app.run(data,review=path=='/api/review')
                elif len(parts)==5 and parts[1:3]==['api','runs'] and parts[3] and parts[4] in ('review','adopt'):
                    require_run(parts[3])
                    if parts[4]=='review':
                        result = app.review_run(parts[3], data)
                    else:
                        if set(data) != {'index'}:
                            raise ValueError('adoption requires only index')
                        result = assets.adopt(parts[3], data['index'])
                else:
                    raise NotFoundError()
                self.send(status, result)
            except Exception as error:
                self.safe_error(error)
    return Handler


def create_server(port=8765, database=None):
    return ThreadingHTTPServer(('127.0.0.1',port), make_handler(Workbench(database)))


def main():
    parser = argparse.ArgumentParser(description='本地测试工程师工作台')
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    server = create_server(args.port)
    print(f'工作台已启动：http://127.0.0.1:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
