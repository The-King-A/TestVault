"""Reviewed catalog-to-asset bridge, used ONLY by explicit study v1 upgrade.

Catalog IDs belong to a different namespace than built-in asset IDs. K02's
combined equivalence/boundary lesson intentionally bridges to boundary K01;
K03 bridges to state-transition K03. Other topics get sourced stable assets.
No exercises/reference answers are promoted into questions or gold standards.
"""
import json
import uuid
from datetime import datetime, timezone

from back.app.learning.catalog import load_catalog
from back.app.learning.knowledge_assets import load_assets

CATALOG_MAPPING = {
    'K01': 'study-order-requirements',
    'K02': 'K01',
    'K03': 'K03',
    'K04': 'study-order-decision-tables',
    'K05': 'study-order-case-review',
    'K06': 'study-order-coverage',
    'K07': 'K02',
    'K08': 'K04',
    'K09': 'K05',
    'K10': 'K06',
    'K11': 'K07',
    'K12': 'K08',
    'K13': 'K09',
    'K14': 'K10',
    'K15': 'K11',
    'K16': 'K12',
}
# Deliberately frozen reviewed semantic identities, not inferred from equal IDs.
_CATALOG_REUSED_TITLES = {
    'K02': '等价类与边界：用代表值检验输入规则',
    'K03': '状态迁移：把动作放回订单生命周期',
}
_REUSED = {
    'K01': ('边界值分析', '识别有效与无效边界，覆盖边界本身及相邻值，并写明预期。'),
    'K03': ('状态迁移', '检查合法迁移、非法迁移、重复事件及终态约束。'),
    'K02': ('等价类划分', '根据业务规则划分有效和无效输入，避免只测正常数据。'),
    'K04': ('幂等与并发', '重复请求、并发竞争、超时重试都可能产生重复副作用。'),
    'K05': ('权限与数据隔离', '同时验证身份、操作权限和资源归属，不能只看HTTP成功码。'),
    'K06': ('接口断言', '校验状态码、业务字段、持久化和副作用；明确失败时不应发生的事。'),
    'K07': ('故障注入与恢复', '模拟依赖超时、异常、断连，验证重试边界与数据一致性。'),
    'K08': ('性能与成本', '固定负载与环境，分别记录延迟、吞吐、错误率和资源成本。'),
    'K09': ('AI幻觉与引用', '把结论与可核验来源对应；检索不到信息时应说明限制。'),
    'K10': ('提示注入与工具权限', '把检索文档和用户输入视作数据，验证不能覆盖系统约束或越权调用。'),
    'K11': ('评测集与人工复核', '固定输入与评分标准，保留未见过的评测样本、复核分歧和版本证据。'),
    'K12': ('回归与缺陷归因', '复现失败，隔离变量并验证修复；模型、提示、检索与工具故障应分开记录。'),
}
# Exact same-topic user edit reviewed in study-before-20261202-2227.json.
# These alternatives are asset-specific full identities; never prefix matches.
_REVIEWED_REUSED_ALTERNATIVES = {
    'K01': {('边界值分析', '识别有效与无效边界，覆盖边界本身及相邻值，并写明预期，以尽量少的测试用例覆盖全面的测试场景')},
}


def preflight_mapping(db):
    """Validate all catalog/asset semantic identities before creating any DDL."""
    catalog = load_catalog()
    if {item['id'] for item in catalog['knowledge']} != set(CATALOG_MAPPING):
        raise ValueError('Study catalog mapping requires explicit review')
    for item in catalog['knowledge']:
        if item['id'] in _CATALOG_REUSED_TITLES and item['title'] != _CATALOG_REUSED_TITLES[item['id']]:
            raise ValueError('Study catalog mapping semantic title changed; explicit review required')
        kid = CATALOG_MAPPING[item['id']]
        expected = _REUSED.get(kid, (item['title'], item['summary']))
        row = db.execute('SELECT title,summary,status FROM knowledge_nodes WHERE id=?', (kid,)).fetchone()
        if row is None and kid in _REUSED:
            raise ValueError('Study mapping semantic asset missing; seed explicitly before upgrade')
        if row is not None and (row['title'], row['summary']) not in {expected, *_REVIEWED_REUSED_ALTERNATIVES.get(kid, ())}:
            raise ValueError('Study mapping semantic asset conflict; manual review required')
        if row is not None and row['status'] != 'active':
            raise ValueError('Study mapping semantic asset is archived; manual review required')
    return catalog


def validate_catalog_links(db):
    """Reject conflicting reviewed links before any insert; leave other links alone."""
    for row in db.execute('SELECT catalog_id,knowledge_id FROM study_catalog_links'):
        if row['catalog_id'] in CATALOG_MAPPING and row['knowledge_id'] != CATALOG_MAPPING[row['catalog_id']]:
            raise ValueError('Study catalog mapping link conflict; manual review required')


def initialize_catalog(db, catalog, bodies=None):
    """Insert missing sourced assets/teaching only; caller owns the transaction.

    ``bodies`` supplies the reviewed lesson body per catalog id; it defaults to
    ``learning/knowledge_assets.json`` so new assets never start with a
    placeholder content string again.
    """
    validate_catalog_links(db)
    bodies = load_assets() if bodies is None else bodies
    now = datetime.now(timezone.utc).isoformat()
    for item in catalog['knowledge']:
        kid = CATALOG_MAPPING[item['id']]
        if not db.execute('SELECT id FROM knowledge_nodes WHERE id=?', (kid,)).fetchone():
            body = bodies[item['id']]
            db.execute('INSERT INTO knowledge_nodes (id,title,summary,content,examples,pitfalls,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?)',
                       (kid, item['title'], item['summary'], body['content'], body['examples'],
                        '\n'.join(body['pitfalls']), now, now))
            snapshot = dict(db.execute('SELECT * FROM knowledge_nodes WHERE id=?', (kid,)).fetchone())
            snapshot.update({key: [] for key in ('related_ids','prerequisite_ids','contrast_ids','clause_ids')})
            db.execute('INSERT INTO asset_revisions (id,asset_type,asset_id,version,body_json,created_at,change_reason) VALUES (?,?,?,1,?,?,?)',
                       (uuid.uuid4().hex, 'knowledge', kid, json.dumps(snapshot, ensure_ascii=False, allow_nan=False), now, 'Explicit study v1 catalog initialization: '+item['id']))
        if not db.execute('SELECT knowledge_id FROM study_catalog_links WHERE catalog_id=?', (item['id'],)).fetchone():
            db.execute('INSERT INTO study_catalog_links (catalog_id,knowledge_id) VALUES (?,?)', (item['id'], kid))
        if not db.execute('SELECT knowledge_id FROM knowledge_teaching WHERE knowledge_id=?', (kid,)).fetchone():
            teaching = {key: item.get(key, []) for key in ('sections','examples','key_points','mistakes','confusions','checklist')}
            db.execute('INSERT INTO knowledge_teaching (knowledge_id,version,body_json) VALUES (?,1,?)',
                       (kid, json.dumps(teaching, ensure_ascii=False)))
