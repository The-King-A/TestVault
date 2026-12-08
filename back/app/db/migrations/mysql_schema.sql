CREATE TABLE knowledge_nodes (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 title LONGTEXT NOT NULL,
 summary LONGTEXT NOT NULL DEFAULT (''),
 content LONGTEXT NOT NULL DEFAULT (''),
 examples LONGTEXT NOT NULL DEFAULT (''),
 pitfalls LONGTEXT NOT NULL DEFAULT (''),
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE knowledge_relations (
 source_id VARCHAR(300) NOT NULL,
 target_id VARCHAR(300) NOT NULL,
 relation_type VARCHAR(32) NOT NULL CHECK(relation_type IN ('related','prerequisite','contrast')),
 PRIMARY KEY(source_id,target_id,relation_type),
 CHECK(source_id<>target_id),
 FOREIGN KEY (source_id) REFERENCES knowledge_nodes(id),
 FOREIGN KEY (target_id) REFERENCES knowledge_nodes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE documents (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 title LONGTEXT NOT NULL,
 source_type VARCHAR(32) NOT NULL CHECK(source_type IN ('manual','imported','reference')),
 source_ref LONGTEXT NOT NULL DEFAULT (''),
 document_version LONGTEXT NOT NULL DEFAULT (''),
 content LONGTEXT NOT NULL DEFAULT (''),
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE clauses (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 document_id VARCHAR(300) NOT NULL,
 clause_number VARCHAR(300) NOT NULL,
 title LONGTEXT NOT NULL,
 content LONGTEXT NOT NULL,
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
 UNIQUE(document_id,clause_number),
 FOREIGN KEY (document_id) REFERENCES documents(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE knowledge_clause_links (
 knowledge_id VARCHAR(300) NOT NULL,
 clause_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(knowledge_id,clause_id),
 FOREIGN KEY (knowledge_id) REFERENCES knowledge_nodes(id),
 FOREIGN KEY (clause_id) REFERENCES clauses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE scenarios (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 title LONGTEXT NOT NULL,
 domain LONGTEXT NOT NULL DEFAULT (''),
 difficulty LONGTEXT NOT NULL DEFAULT (''),
 requirement LONGTEXT NOT NULL,
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE scenario_knowledge_links (
 scenario_id VARCHAR(300) NOT NULL,
 knowledge_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(scenario_id,knowledge_id),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id),
 FOREIGN KEY (knowledge_id) REFERENCES knowledge_nodes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE scenario_clause_links (
 scenario_id VARCHAR(300) NOT NULL,
 clause_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(scenario_id,clause_id),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id),
 FOREIGN KEY (clause_id) REFERENCES clauses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE scenario_risks (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 scenario_id VARCHAR(300) NOT NULL,
 label LONGTEXT NOT NULL,
 label_hash BINARY(32) GENERATED ALWAYS AS (UNHEX(SHA2(label,256))) STORED INVISIBLE,
 position BIGINT NOT NULL CHECK(position>=0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
 UNIQUE(scenario_id,label_hash),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE scenario_samples (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 scenario_id VARCHAR(300) NOT NULL,
 position BIGINT NOT NULL CHECK(position>=0),
 body_json LONGTEXT NOT NULL CHECK(JSON_VALID(body_json)),
 UNIQUE(scenario_id,position),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE ai_runs (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 scenario_id VARCHAR(300) NOT NULL,
 task VARCHAR(32) NOT NULL CHECK(task IN ('generate','review')),
 mode VARCHAR(32) NOT NULL CHECK(mode IN ('demo','live')),
 model_slot VARCHAR(32) NOT NULL,
 model LONGTEXT NOT NULL,
 status VARCHAR(32) NOT NULL CHECK(status IN ('completed','error')),
 target_run_id VARCHAR(300),
 prompt_version VARCHAR(300) NOT NULL,
 input_hash VARCHAR(64) NOT NULL,
 temperature DOUBLE,
 endpoint_host LONGTEXT,
 duration_ms BIGINT NOT NULL CHECK(duration_ms>=0),
 notice LONGTEXT NOT NULL DEFAULT (''),
 error LONGTEXT,
 created_at VARCHAR(64) NOT NULL,
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id),
 FOREIGN KEY (target_run_id) REFERENCES ai_runs(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE test_cases (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 scenario_id VARCHAR(300) NOT NULL,
 title LONGTEXT NOT NULL,
 precondition LONGTEXT NOT NULL DEFAULT (''),
 steps LONGTEXT NOT NULL,
 expected LONGTEXT NOT NULL,
 risk_note LONGTEXT NOT NULL DEFAULT (''),
 priority VARCHAR(32) NOT NULL DEFAULT 'P2' CHECK(priority IN ('P0','P1','P2','P3')),
 source VARCHAR(32) NOT NULL DEFAULT 'manual' CHECK(source IN ('manual','ai_adopted','seed')),
 source_run_id VARCHAR(300),
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0),
 status VARCHAR(32) NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
 CHECK((source='ai_adopted' AND source_run_id IS NOT NULL) OR (source<>'ai_adopted' AND source_run_id IS NULL)),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id),
 FOREIGN KEY (source_run_id) REFERENCES ai_runs(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE case_knowledge_links (
 case_id VARCHAR(300) NOT NULL,
 knowledge_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(case_id,knowledge_id),
 FOREIGN KEY (case_id) REFERENCES test_cases(id),
 FOREIGN KEY (knowledge_id) REFERENCES knowledge_nodes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE case_clause_links (
 case_id VARCHAR(300) NOT NULL,
 clause_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(case_id,clause_id),
 FOREIGN KEY (case_id) REFERENCES test_cases(id),
 FOREIGN KEY (clause_id) REFERENCES clauses(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE case_risk_links (
 case_id VARCHAR(300) NOT NULL,
 risk_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(case_id,risk_id),
 FOREIGN KEY (case_id) REFERENCES test_cases(id),
 FOREIGN KEY (risk_id) REFERENCES scenario_risks(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE notes (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 content LONGTEXT NOT NULL,
 created_at VARCHAR(64) NOT NULL,
 updated_at VARCHAR(64) NOT NULL,
 version BIGINT NOT NULL DEFAULT 1 CHECK(version>0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE note_knowledge_links (
 note_id VARCHAR(300) NOT NULL,
 knowledge_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(note_id,knowledge_id),
 FOREIGN KEY (note_id) REFERENCES notes(id),
 FOREIGN KEY (knowledge_id) REFERENCES knowledge_nodes(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE note_scenario_links (
 note_id VARCHAR(300) NOT NULL,
 scenario_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(note_id,scenario_id),
 FOREIGN KEY (note_id) REFERENCES notes(id),
 FOREIGN KEY (scenario_id) REFERENCES scenarios(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE note_case_links (
 note_id VARCHAR(300) NOT NULL,
 case_id VARCHAR(300) NOT NULL,
 PRIMARY KEY(note_id,case_id),
 FOREIGN KEY (note_id) REFERENCES notes(id),
 FOREIGN KEY (case_id) REFERENCES test_cases(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE run_snapshots (
 run_id VARCHAR(300) NOT NULL PRIMARY KEY,
 snapshot_origin VARCHAR(32) NOT NULL CHECK(snapshot_origin IN ('legacy_partial','captured')),
 scenario_json LONGTEXT CHECK(scenario_json IS NULL OR JSON_VALID(scenario_json)),
 clauses_json LONGTEXT CHECK(clauses_json IS NULL OR JSON_VALID(clauses_json)),
 knowledge_json LONGTEXT CHECK(knowledge_json IS NULL OR JSON_VALID(knowledge_json)),
 input LONGTEXT NOT NULL,
 raw_output LONGTEXT,
 generated_cases_json LONGTEXT NOT NULL CHECK(JSON_VALID(generated_cases_json)),
 reviewed_cases_json LONGTEXT NOT NULL CHECK(JSON_VALID(reviewed_cases_json)),
 checks_json LONGTEXT CHECK(checks_json IS NULL OR JSON_VALID(checks_json)),
 review_text LONGTEXT NOT NULL DEFAULT (''),
 legacy_source_json LONGTEXT CHECK(legacy_source_json IS NULL OR JSON_VALID(legacy_source_json)),
 FOREIGN KEY (run_id) REFERENCES ai_runs(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE human_reviews (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 run_id VARCHAR(300) NOT NULL,
 decision VARCHAR(32) NOT NULL CHECK(decision IN ('accepted','rejected','needs_revision')),
 reason LONGTEXT NOT NULL,
 created_at VARCHAR(64) NOT NULL,
 sequence BIGINT NOT NULL CHECK(sequence>0),
 UNIQUE(run_id,sequence),
 FOREIGN KEY (run_id) REFERENCES ai_runs(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE asset_revisions (
 id VARCHAR(300) NOT NULL PRIMARY KEY,
 asset_type VARCHAR(32) NOT NULL CHECK(asset_type IN ('knowledge','document','clause','scenario','case')),
 asset_id VARCHAR(300) NOT NULL,
 version BIGINT NOT NULL CHECK(version>0),
 body_json LONGTEXT NOT NULL CHECK(JSON_VALID(body_json)),
 created_at VARCHAR(64) NOT NULL,
 change_reason LONGTEXT NOT NULL,
 UNIQUE(asset_type,asset_id,version)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE schema_migrations (
 version BIGINT PRIMARY KEY,
 name LONGTEXT NOT NULL,
 applied_at VARCHAR(64) NOT NULL,
 checksum VARCHAR(129) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE TABLE seed_imports (
 seed_key VARCHAR(64) NOT NULL PRIMARY KEY,
 imported_at VARCHAR(64) NOT NULL,
 checksum VARCHAR(64) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_bin;
-- statement
CREATE INDEX knowledge_status_updated ON knowledge_nodes(status,updated_at);
-- statement
CREATE INDEX document_status_updated ON documents(status,updated_at);
-- statement
CREATE INDEX clause_status_updated ON clauses(status,updated_at);
-- statement
CREATE INDEX scenario_status_updated ON scenarios(status,updated_at);
-- statement
CREATE INDEX case_status_updated ON test_cases(status,updated_at);
-- statement
CREATE INDEX case_scenario_status ON test_cases(scenario_id,status);
-- statement
CREATE INDEX run_scenario_created ON ai_runs(scenario_id,created_at);
-- statement
CREATE TRIGGER case_risk_same_scenario_insert BEFORE INSERT ON case_risk_links FOR EACH ROW BEGIN IF (SELECT scenario_id FROM test_cases WHERE id=NEW.case_id)<>(SELECT scenario_id FROM scenario_risks WHERE id=NEW.risk_id) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='case and risk must belong to the same scenario'; END IF; END;
-- statement
CREATE TRIGGER case_risk_same_scenario_update BEFORE UPDATE ON case_risk_links FOR EACH ROW BEGIN IF (SELECT scenario_id FROM test_cases WHERE id=NEW.case_id)<>(SELECT scenario_id FROM scenario_risks WHERE id=NEW.risk_id) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='case and risk must belong to the same scenario'; END IF; END;
-- statement
CREATE TRIGGER case_scenario_guard BEFORE UPDATE ON test_cases FOR EACH ROW BEGIN IF NEW.scenario_id<>OLD.scenario_id AND EXISTS(SELECT 1 FROM case_risk_links l JOIN scenario_risks r ON r.id=l.risk_id WHERE l.case_id=OLD.id AND r.scenario_id<>NEW.scenario_id) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='case and risk must belong to the same scenario'; END IF; END;
-- statement
CREATE TRIGGER risk_scenario_guard BEFORE UPDATE ON scenario_risks FOR EACH ROW BEGIN IF NEW.scenario_id<>OLD.scenario_id AND EXISTS(SELECT 1 FROM case_risk_links l JOIN test_cases c ON c.id=l.case_id WHERE l.risk_id=OLD.id AND c.scenario_id<>NEW.scenario_id) THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='case and risk must belong to the same scenario'; END IF; END;
