"""Text-only library expansion: 16 catalog topics and 10 practice questions.

Every test uses an explicit disposable SQLite store. The study extension is
built directly from the published DDL so this contract does not depend on the
reviewed catalog-to-asset mapping module owned by the study upgrade path.
"""
import hashlib
import json

import pytest

from back.app.db.repositories.store import Store
from back.app.db.seeds.builtin import KNOWLEDGE
from back.app.db.study_schema import SQLITE_DDL, VERSION
from back.app.learning.catalog import load_catalog
from back.app.services.practice import PracticeService


ASSET_IDS = {'K02', 'K04', 'K05', 'K06', 'K07', 'K08', 'K09', 'K10', 'K11', 'K12'}
CATALOG_TO_ASSET = {
    'K07': 'K02', 'K08': 'K04', 'K09': 'K05', 'K10': 'K06',
    'K11': 'K07', 'K12': 'K08', 'K13': 'K09', 'K14': 'K10',
    'K15': 'K11', 'K16': 'K12',
}
REFERENCE_PREFIX = '教学参考（非唯一正确答案，可接受有依据的替代设计）'
KNOWLEDGE_FIELDS = {'id', 'title', 'summary', 'sections', 'mistakes', 'checklist'}
ASSET_BY_ID = {item['id']: item for item in KNOWLEDGE}


def extension_store(tmp_path, links=None):
    store = Store(tmp_path / 'library.db')
    digest = hashlib.sha256('\n'.join(SQLITE_DDL).encode()).hexdigest()
    with store.connect() as db:
        for ddl in SQLITE_DDL:
            db.execute(ddl)
        db.execute('INSERT INTO study_schema_migrations VALUES (?,?)', (VERSION, digest))
        for catalog_id, knowledge_id in (CATALOG_TO_ASSET if links is None else links).items():
            db.execute('INSERT INTO study_catalog_links VALUES (?,?)', (catalog_id, knowledge_id))
    return store


def library():
    from back.app.learning import practice_library
    return practice_library


def question_rows(store):
    with store.connect() as db:
        return [dict(row) for row in db.execute('SELECT id,status,body_json FROM practice_questions ORDER BY id')]


def knowledge_links(store, question_id):
    with store.connect() as db:
        return [row[0] for row in db.execute(
            'SELECT knowledge_id FROM practice_question_knowledge WHERE question_id=? ORDER BY knowledge_id',
            (question_id,))]


def test_catalog_has_sixteen_contiguous_knowledge_points():
    data = load_catalog()
    ids = [item['id'] for item in data['knowledge']]
    assert ids == [f'K{number:02d}' for number in range(1, 17)]
    assert len(data['tasks']) == 6


def test_new_knowledge_entries_are_substantive_and_match_assets():
    data = load_catalog()
    new_items = [item for item in data['knowledge'] if item['id'] in CATALOG_TO_ASSET]
    assert len(new_items) == 10
    for item in new_items:
        assert set(item) == KNOWLEDGE_FIELDS
        assert len(item['sections']) >= 3
        assert sum(len(section['body']) for section in item['sections']) >= 500
        assert len(item['mistakes']) >= 3
        assert len(item['checklist']) >= 3
        for section in item['sections']:
            assert set(section) == {'title', 'body'}
            assert section['body'].strip()
        asset = ASSET_BY_ID[CATALOG_TO_ASSET[item['id']]]
        # Exact identity keeps the reviewed mapping preflight valid without a
        # frozen title override; a subtitle would require a mapping review.
        assert item['title'] == asset['title']
        assert item['summary'] == asset['summary']


def test_seed_library_inserts_ten_and_is_idempotent(tmp_path):
    store = extension_store(tmp_path)
    assert library().seed_library_questions(store) == 10
    assert library().seed_library_questions(store) == 0
    rows = question_rows(store)
    assert [row['id'] for row in rows] == [f'study-question-L{number:02d}' for number in range(1, 11)]
    for row in rows:
        assert row['status'] == 'published'
        body = json.loads(row['body_json'])
        assert body['title'].strip()
        assert body['prompt'].strip()
        assert body['reference_answer'].startswith(REFERENCE_PREFIX)
        assert body['explanation'].strip()
        assert len(body['rubric']) >= 3
        assert len(body['hints']) >= 2
        assert len(body['mistakes']) >= 2
    # The question definitions name catalog IDs; stored links must be assets.
    assert knowledge_links(store, 'study-question-L01') == ['K02']
    for number in range(1, 11):
        linked = knowledge_links(store, f'study-question-L{number:02d}')
        assert 1 <= len(linked) <= 2
        assert set(linked) <= ASSET_IDS


def test_existing_library_question_is_not_overwritten(tmp_path):
    store = extension_store(tmp_path)
    service = PracticeService(store)
    with store.connect() as db:
        service._begin(db, True)
        original = service._write_question(db, 'study-question-L01', dict(
            expected_version=0, status='published', title='我自己的题目', prompt='我写的要求',
            knowledge_ids=['K01'], reference_answer='我的参考', explanation='我的解释',
            rubric=['条目一', '条目二', '条目三'], hints=['提示一', '提示二'], mistakes=['错误一', '错误二']))
    assert library().seed_library_questions(store) == 9
    rows = {row['id']: json.loads(row['body_json']) for row in question_rows(store)}
    assert len(rows) == 10
    assert rows['study-question-L01']['title'] == original['title'] == '我自己的题目'
    assert rows['study-question-L01']['reference_answer'] == '我的参考'


def test_missing_catalog_mapping_raises_and_rolls_back(tmp_path):
    links = {key: value for key, value in CATALOG_TO_ASSET.items() if key != 'K16'}
    store = extension_store(tmp_path, links)
    with pytest.raises(ValueError, match='Missing canonical study catalog mapping'):
        library().seed_library_questions(store)
    assert question_rows(store) == []
