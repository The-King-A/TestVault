-- Schema v1. All IDs are TEXT. JSON is restricted to snapshots/list/audit payloads.
CREATE TABLE knowledge_nodes (
 id TEXT NOT NULL PRIMARY KEY, title TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '', examples TEXT NOT NULL DEFAULT '', pitfalls TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
);
CREATE TABLE knowledge_relations (
 source_id TEXT NOT NULL REFERENCES knowledge_nodes(id), target_id TEXT NOT NULL REFERENCES knowledge_nodes(id), relation_type TEXT NOT NULL CHECK(relation_type IN ('related','prerequisite','contrast')),
 PRIMARY KEY(source_id,target_id,relation_type), CHECK(source_id<>target_id)
);
CREATE TABLE documents (
 id TEXT NOT NULL PRIMARY KEY, title TEXT NOT NULL, source_type TEXT NOT NULL CHECK(source_type IN ('manual','imported','reference')), source_ref TEXT NOT NULL DEFAULT '', document_version TEXT NOT NULL DEFAULT '', content TEXT NOT NULL DEFAULT '',
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
);
CREATE TABLE clauses (
 id TEXT NOT NULL PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id), clause_number TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')), UNIQUE(document_id,clause_number)
);
CREATE TABLE knowledge_clause_links (knowledge_id TEXT NOT NULL REFERENCES knowledge_nodes(id), clause_id TEXT NOT NULL REFERENCES clauses(id), PRIMARY KEY(knowledge_id,clause_id));
CREATE TABLE scenarios (
 id TEXT NOT NULL PRIMARY KEY, title TEXT NOT NULL, domain TEXT NOT NULL DEFAULT '', difficulty TEXT NOT NULL DEFAULT '', requirement TEXT NOT NULL,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
);
CREATE TABLE scenario_knowledge_links (scenario_id TEXT NOT NULL REFERENCES scenarios(id), knowledge_id TEXT NOT NULL REFERENCES knowledge_nodes(id), PRIMARY KEY(scenario_id,knowledge_id));
CREATE TABLE scenario_clause_links (scenario_id TEXT NOT NULL REFERENCES scenarios(id), clause_id TEXT NOT NULL REFERENCES clauses(id), PRIMARY KEY(scenario_id,clause_id));
CREATE TABLE scenario_risks (id TEXT NOT NULL PRIMARY KEY, scenario_id TEXT NOT NULL REFERENCES scenarios(id), label TEXT NOT NULL, position INTEGER NOT NULL CHECK(position>=0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')), UNIQUE(scenario_id,label));
CREATE TABLE scenario_samples (id TEXT NOT NULL PRIMARY KEY, scenario_id TEXT NOT NULL REFERENCES scenarios(id), position INTEGER NOT NULL CHECK(position>=0), body_json TEXT NOT NULL CHECK(json_valid(body_json)), UNIQUE(scenario_id,position));
CREATE TABLE ai_runs (
 id TEXT NOT NULL PRIMARY KEY, scenario_id TEXT NOT NULL REFERENCES scenarios(id), task TEXT NOT NULL CHECK(task IN ('generate','review')), mode TEXT NOT NULL CHECK(mode IN ('demo','live')), model_slot TEXT NOT NULL, model TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('completed','error')), target_run_id TEXT REFERENCES ai_runs(id), prompt_version TEXT NOT NULL, input_hash TEXT NOT NULL,
 temperature REAL, endpoint_host TEXT, duration_ms INTEGER NOT NULL CHECK(duration_ms>=0), notice TEXT NOT NULL DEFAULT '', error TEXT, created_at TEXT NOT NULL
);
CREATE TABLE test_cases (
 id TEXT NOT NULL PRIMARY KEY, scenario_id TEXT NOT NULL REFERENCES scenarios(id), title TEXT NOT NULL, precondition TEXT NOT NULL DEFAULT '', steps TEXT NOT NULL, expected TEXT NOT NULL, risk_note TEXT NOT NULL DEFAULT '',
 priority TEXT NOT NULL DEFAULT 'P2' CHECK(priority IN ('P0','P1','P2','P3')), source TEXT NOT NULL DEFAULT 'manual' CHECK(source IN ('manual','ai_adopted','seed')), source_run_id TEXT REFERENCES ai_runs(id),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0), status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
 CHECK((source='ai_adopted' AND source_run_id IS NOT NULL) OR (source<>'ai_adopted' AND source_run_id IS NULL))
);
CREATE TABLE case_knowledge_links (case_id TEXT NOT NULL REFERENCES test_cases(id), knowledge_id TEXT NOT NULL REFERENCES knowledge_nodes(id), PRIMARY KEY(case_id,knowledge_id));
CREATE TABLE case_clause_links (case_id TEXT NOT NULL REFERENCES test_cases(id), clause_id TEXT NOT NULL REFERENCES clauses(id), PRIMARY KEY(case_id,clause_id));
CREATE TABLE case_risk_links (case_id TEXT NOT NULL REFERENCES test_cases(id), risk_id TEXT NOT NULL REFERENCES scenario_risks(id), PRIMARY KEY(case_id,risk_id));
CREATE TRIGGER case_risk_same_scenario_insert BEFORE INSERT ON case_risk_links WHEN (SELECT scenario_id FROM test_cases WHERE id=NEW.case_id)<>(SELECT scenario_id FROM scenario_risks WHERE id=NEW.risk_id) BEGIN SELECT RAISE(ABORT,'case and risk must belong to the same scenario'); END;
CREATE TRIGGER case_risk_same_scenario_update BEFORE UPDATE ON case_risk_links WHEN (SELECT scenario_id FROM test_cases WHERE id=NEW.case_id)<>(SELECT scenario_id FROM scenario_risks WHERE id=NEW.risk_id) BEGIN SELECT RAISE(ABORT,'case and risk must belong to the same scenario'); END;
CREATE TRIGGER case_scenario_guard BEFORE UPDATE OF scenario_id ON test_cases WHEN EXISTS(SELECT 1 FROM case_risk_links l JOIN scenario_risks r ON r.id=l.risk_id WHERE l.case_id=OLD.id AND r.scenario_id<>NEW.scenario_id) BEGIN SELECT RAISE(ABORT,'case and risk must belong to the same scenario'); END;
CREATE TRIGGER risk_scenario_guard BEFORE UPDATE OF scenario_id ON scenario_risks WHEN EXISTS(SELECT 1 FROM case_risk_links l JOIN test_cases c ON c.id=l.case_id WHERE l.risk_id=OLD.id AND c.scenario_id<>NEW.scenario_id) BEGIN SELECT RAISE(ABORT,'case and risk must belong to the same scenario'); END;
CREATE TABLE notes (id TEXT NOT NULL PRIMARY KEY, content TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1 CHECK(version>0));
CREATE TABLE note_knowledge_links (note_id TEXT NOT NULL REFERENCES notes(id), knowledge_id TEXT NOT NULL REFERENCES knowledge_nodes(id), PRIMARY KEY(note_id,knowledge_id));
CREATE TABLE note_scenario_links (note_id TEXT NOT NULL REFERENCES notes(id), scenario_id TEXT NOT NULL REFERENCES scenarios(id), PRIMARY KEY(note_id,scenario_id));
CREATE TABLE note_case_links (note_id TEXT NOT NULL REFERENCES notes(id), case_id TEXT NOT NULL REFERENCES test_cases(id), PRIMARY KEY(note_id,case_id));
CREATE TABLE run_snapshots (
 run_id TEXT NOT NULL PRIMARY KEY REFERENCES ai_runs(id), snapshot_origin TEXT NOT NULL CHECK(snapshot_origin IN ('legacy_partial','captured')),
 scenario_json TEXT CHECK(scenario_json IS NULL OR json_valid(scenario_json)), clauses_json TEXT CHECK(clauses_json IS NULL OR json_valid(clauses_json)), knowledge_json TEXT CHECK(knowledge_json IS NULL OR json_valid(knowledge_json)),
 input TEXT NOT NULL, raw_output TEXT, generated_cases_json TEXT NOT NULL CHECK(json_valid(generated_cases_json)), reviewed_cases_json TEXT NOT NULL CHECK(json_valid(reviewed_cases_json)), checks_json TEXT CHECK(checks_json IS NULL OR json_valid(checks_json)), review_text TEXT NOT NULL DEFAULT '', legacy_source_json TEXT CHECK(legacy_source_json IS NULL OR json_valid(legacy_source_json))
);
CREATE TABLE human_reviews (id TEXT NOT NULL PRIMARY KEY, run_id TEXT NOT NULL REFERENCES ai_runs(id), decision TEXT NOT NULL CHECK(decision IN ('accepted','rejected','needs_revision')), reason TEXT NOT NULL, created_at TEXT NOT NULL, sequence INTEGER NOT NULL CHECK(sequence>0), UNIQUE(run_id,sequence));
CREATE TABLE asset_revisions (id TEXT NOT NULL PRIMARY KEY, asset_type TEXT NOT NULL CHECK(asset_type IN ('knowledge','document','clause','scenario','case')), asset_id TEXT NOT NULL, version INTEGER NOT NULL CHECK(version>0), body_json TEXT NOT NULL CHECK(json_valid(body_json)), created_at TEXT NOT NULL, change_reason TEXT NOT NULL, UNIQUE(asset_type,asset_id,version));
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL, checksum TEXT NOT NULL);
CREATE TABLE seed_imports (seed_key TEXT NOT NULL PRIMARY KEY, imported_at TEXT NOT NULL, checksum TEXT NOT NULL);
CREATE INDEX knowledge_status_updated ON knowledge_nodes(status,updated_at);
CREATE INDEX document_status_updated ON documents(status,updated_at);
CREATE INDEX clause_status_updated ON clauses(status,updated_at);
CREATE INDEX scenario_status_updated ON scenarios(status,updated_at);
CREATE INDEX case_status_updated ON test_cases(status,updated_at);
CREATE INDEX case_scenario_status ON test_cases(scenario_id,status);
CREATE INDEX run_scenario_created ON ai_runs(scenario_id,created_at);
-- Foreign key indexes are additionally created by migrations._indexes for every FK column.
