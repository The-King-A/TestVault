"""Explicit operator-called teaching-question initialization; never import-time seed."""
from back.app.learning.catalog import load_catalog
from back.app.learning.practice_scenarios import SCENARIOS
from back.app.services.practice import PracticeService


def seed_questions(store) -> int:
    """Insert absent stable T01..T06 questions in one transaction; overwrite none.

    Call only after explicit study schema upgrade. The caller owns backup and
    operator authorization. Original assets/project submissions are never touched.
    """
    service = PracticeService(store)
    catalog = load_catalog()
    count = 0
    with store.connect() as db:
        service._begin(db, True)
        mapping = {r['catalog_id']: r['knowledge_id'] for r in db.execute(
            'SELECT catalog_id,knowledge_id FROM study_catalog_links')}
        existing = service._questions(db, True)
        for task in catalog['tasks']:
            qid = 'study-question-' + task['id']
            if qid in existing:
                continue
            if any(k not in mapping for k in task['knowledge_ids']):
                raise ValueError('Missing canonical study catalog mapping')
            data = dict(SCENARIOS[task['id']], expected_version=0, status='published',
                        knowledge_ids=list(dict.fromkeys(mapping[k] for k in task['knowledge_ids'])))
            service._write_question(db, qid, data)
            count += 1
    return count
