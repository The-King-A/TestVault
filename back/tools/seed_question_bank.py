"""Insert or refresh the objective question bank; unchanged rows keep their version."""
import json
from argparse import ArgumentParser
from pathlib import Path

from back.app.db.repositories.store import Store
from back.app.services.practice import PracticeService

BANK = Path(__file__).resolve().parent.parent / 'app' / 'learning' / 'question_bank.json'
COMPARED = ('title', 'prompt', 'kind', 'options', 'answer_key', 'why', 'explanation',
            'reference_answer', 'rubric', 'knowledge_ids', 'scenario_ids', 'task_ids')


def _normal(item, field):
    value = item.get(field)
    if field in ('knowledge_ids', 'scenario_ids', 'task_ids'):
        return sorted(value or [])
    if field in ('rubric', 'hints'):
        return list(value or [])
    if field == 'options':
        return list(value or [])
    if field == 'answer_key':
        return list(value or [])
    return value


def _differs(item, stored):
    return any(_normal(item, field) != _normal(stored, field) for field in COMPARED)


def seed(store, bank=None, dry_run=False, update=False):
    questions = json.loads(Path(bank).read_text(encoding='utf-8')) if bank else json.loads(
        BANK.read_text(encoding='utf-8'))
    service = PracticeService(store)
    stored = {q['id']: q for q in service.bootstrap(scope_all=True)['questions']} if update else {}
    inserted, updated, unchanged, skipped = [], [], [], []
    for item in questions:
        payload = {k: v for k, v in item.items() if k != 'id'}
        current = stored.get(item['id'])
        if current is None:
            payload['expected_version'] = 0
            try:
                service.save_question(item['id'], payload)
                inserted.append(item['id'])
            except Exception as error:  # an id owned by the other bank is a conflict, not a failure
                if 'conflict' not in str(error).lower():
                    raise
                skipped.append(item['id'])
            continue
        if not _differs(item, current):
            unchanged.append(item['id'])
            continue
        payload['expected_version'] = int(current.get('version') or 0)
        service.save_question(item['id'], payload)
        updated.append(item['id'])
    return {'inserted': inserted, 'updated': updated, 'unchanged': unchanged,
            'skipped': skipped, 'total': len(questions)}


def main():
    parser = ArgumentParser(description='Seed the objective practice question bank')
    parser.add_argument('--database', help='SQLite database path (defaults to MYSQL_* env)')
    parser.add_argument('--bank', help='question bank JSON')
    parser.add_argument('--update', action='store_true', help='refresh changed questions in place')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    store = Store(args.database) if args.database else Store()
    result = seed(store, args.bank, update=args.update)
    print(f"inserted={len(result['inserted'])} updated={len(result['updated'])} "
          f"unchanged={len(result['unchanged'])} skipped={len(result['skipped'])} total={result['total']}")


if __name__ == '__main__':
    main()
