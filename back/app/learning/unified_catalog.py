"""Read-only projection of canonical assets and explicitly separate pedagogy."""
import copy
import json

from back.app.db.study_schema import extension_present
from back.app.services.assets import LINKS

TEACHING_FIELDS = ('sections', 'examples', 'key_points', 'mistakes', 'confusions', 'checklist')
TEACHING_LABELS = dict(sections='教学补充', examples='补充示例', key_points='补充关键点',
                       mistakes='课程易错提醒', confusions='补充易混点', checklist='补充检查清单')


def knowledge_view(db, store, knowledge_id, current=False):
    """Use the caller's transaction; never construct a second editable source."""
    suffix = ' FOR UPDATE' if current and store.dialect.name == 'mysql' else ''
    row = db.execute('SELECT * FROM knowledge_nodes WHERE id=?'+suffix, (knowledge_id,)).fetchone()
    if row is None:
        raise ValueError('Study catalog knowledge missing')
    asset = dict(row)
    for field, table, owner, target, _, relation in LINKS['knowledge']:
        sql = f'SELECT {target} FROM {table} WHERE {owner}=?'
        args = (knowledge_id,)
        if relation:
            sql += ' AND relation_type=?'
            args += (relation,)
        asset[field] = [r[0] for r in db.execute(sql+f' ORDER BY {target}'+suffix, args)]
    row = db.execute('SELECT version,body_json FROM knowledge_teaching WHERE knowledge_id=?'+suffix, (knowledge_id,)).fetchone()
    body = json.loads(row['body_json']) if row else {}
    result = {k: v for k, v in asset.items() if k not in ('content', 'examples', 'pitfalls')}
    result.update(asset_content=asset['content'], asset_examples=asset['examples'], asset_pitfalls=asset['pitfalls'],
                  teaching_version=row['version'] if row else 0,
                  teaching_labels=dict(TEACHING_LABELS))
    result.update({field: copy.deepcopy(body.get(field, [])) for field in TEACHING_FIELDS})
    return result


def adapt_catalog(db, store, catalog):
    """Fallback only for a wholly absent extension; partial schemas refuse."""
    result = copy.deepcopy(catalog)
    if not extension_present(db, store.dialect.name):
        return result
    links = dict(db.execute('SELECT catalog_id,knowledge_id FROM study_catalog_links').fetchall())
    required = {k['id'] for k in result['knowledge']}
    if not required <= links.keys():
        raise ValueError('Study catalog mapping incomplete')
    knowledge = []
    seen = set()
    for old in result['knowledge']:
        kid = links[old['id']]
        if kid in seen:
            continue
        seen.add(kid)
        view = knowledge_view(db, store, kid)
        sections = [dict(title=title, body=view[field]) for field, title in
                    (('asset_content', '资产正文'), ('asset_examples', '资产示例'), ('asset_pitfalls', '资产易错')) if view[field].strip()]
        sections.extend(dict(title='教学补充 · '+s['title'], body=s['body']) for s in view['sections'])
        for field in ('examples', 'key_points', 'confusions'):
            if view[field]:
                sections.append(dict(title=TEACHING_LABELS[field], body='\n'.join(view[field])))
        view['sections'] = sections
        view['mistakes'] = ['课程易错提醒 · '+text for text in view['mistakes']]
        knowledge.append(view)
    result['knowledge'] = knowledge
    for task in result['tasks']:
        try:
            task['knowledge_ids'] = list(dict.fromkeys(links[kid] for kid in task['knowledge_ids']))
        except KeyError:
            raise ValueError('Study catalog task mapping incomplete') from None
    return result
