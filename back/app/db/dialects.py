"""Explicit database-specific operations; business queries remain parameterized."""

class SQLiteDialect:
    name = 'sqlite'

    def begin(self, db, write=False):
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')

    def lock(self, db, table, rid):
        # BEGIN IMMEDIATE already serializes writers in SQLite.
        pass

    def record_order(self):
        return 'created_at DESC,rowid DESC'

    def export_order(self, table):
        return 'rowid'

    def has_legacy(self, db):
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='records'").fetchone())

    def upsert_risk(self, db, rid, scenario_id, label, position):
        db.execute("INSERT INTO scenario_risks(id,scenario_id,label,position,status) VALUES (?,?,?,?,'active') ON CONFLICT(scenario_id,label) DO UPDATE SET position=excluded.position,status='active'", (rid,scenario_id,label,position))

    def review_sequence(self, db, run_id):
        return db.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM human_reviews WHERE run_id=?',(run_id,)).fetchone()[0]


class MySQLDialect:
    name = 'mysql'

    def begin(self, db, write=False):
        db.execute('START TRANSACTION' if write else 'START TRANSACTION WITH CONSISTENT SNAPSHOT')

    def lock(self, db, table, rid):
        # Identifiers are internal ASSETS table constants, never client input.
        db.execute(f'SELECT id FROM {table} WHERE id=? FOR UPDATE', (rid,)).fetchone()

    def record_order(self):
        return 'created_at DESC,id DESC'

    def export_order(self, table):
        keys = {'knowledge_teaching':'knowledge_id', 'knowledge_learning_records':'knowledge_id',
                'knowledge_study_events':'knowledge_id,study_date',
                'practice_question_knowledge':'question_id,knowledge_id', 'practice_drafts':'question_id',
                'practice_daily_plans':'date', 'practice_journals':'question_id', 'study_catalog_links':'catalog_id', 'study_schema_migrations':'version',
                'knowledge_relations':'source_id,target_id,relation_type',
                'schema_migrations':'version','seed_imports':'seed_key','run_snapshots':'run_id',
                'learning_progress':'task_id','learning_plans':'date','learning_schema_migrations':'version',
                'human_reviews':'run_id,sequence','asset_revisions':'asset_type,asset_id,version'}
        if table in keys: return keys[table]
        if table.endswith('_links'):
            return {'knowledge_clause_links':'knowledge_id,clause_id',
                    'scenario_knowledge_links':'scenario_id,knowledge_id',
                    'scenario_clause_links':'scenario_id,clause_id',
                    'case_knowledge_links':'case_id,knowledge_id','case_clause_links':'case_id,clause_id',
                    'case_risk_links':'case_id,risk_id','note_knowledge_links':'note_id,knowledge_id',
                    'note_scenario_links':'note_id,scenario_id','note_case_links':'note_id,case_id'}[table]
        return 'id'

    def has_legacy(self, db):
        return False

    def upsert_risk(self, db, rid, scenario_id, label, position):
        # The scenario row lock serializes edits; no dialect text rewriting.
        row=db.execute('SELECT id FROM scenario_risks WHERE scenario_id=? AND label=?',(scenario_id,label)).fetchone()
        if row:
            db.execute("UPDATE scenario_risks SET position=?,status='active' WHERE id=?",(position,row[0]))
        else:
            db.execute("INSERT INTO scenario_risks(id,scenario_id,label,position,status) VALUES (?,?,?,?,'active')",(rid,scenario_id,label,position))

    def review_sequence(self, db, run_id):
        # Caller holds the ai_runs row lock. Use a current locking read, avoiding
        # a stale repeatable-read snapshot after waiting for another reviewer.
        row=db.execute('SELECT sequence FROM human_reviews WHERE run_id=? ORDER BY sequence DESC LIMIT 1 FOR UPDATE',(run_id,)).fetchone()
        return row[0]+1 if row else 1
