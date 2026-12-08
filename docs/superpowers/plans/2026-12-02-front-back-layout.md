# Front / Back Directory Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Organize existing code into front/back without changing HTTP behavior or formal SQLite data.

**Architecture:** Use root `back` Python package with absolute qualified imports, centralized root paths, explicit HTTP static allowlist and physical frontend page/assets separation. Keep only a thin root server launcher for command compatibility; put actual model transport and prompt construction in the LLM layer without altering their semantics.

**Tech Stack:** Python 3.13 stdlib HTTP/SQLite, native HTML/CSS/JS, pytest, Playwright.

## Global Constraints
- Formal database remains D:/ai_test/data/workbench.db. No MySQL or framework migration this round.
- Preserve current HTTP paths, static allowlist, model safety, immutable evidence, existing schemas and backup semantics.
- Do not execute tests/browser.cjs against formal port8765; browser checks use isolated temporary database and ephemeral port.
- No Git repository exists: preserve a source-only baseline, generate file-based review diff; no commits or Git initialization.
- Do not move/delete unrelated user files, data, credentials, .venv or .tools.
- Add only directories with real responsibilities/code; no empty placeholder evaluation/deploy modules.

## Exact File Map
- server.py implementation -> back/app/api/server.py; root server.py thin launcher.
- core.py -> back/app/services/workbench.py; assets.py -> back/app/services/assets.py.
- storage.py -> back/app/db/repositories/store.py.
- migrations.py + schema.sql -> back/app/db/migrations/{runner.py,schema.sql}.
- seed.py -> back/app/db/seeds/builtin.py.
- backup.py -> back/tools/backup.py.
- Extract model config/HTTP completion from Workbench into back/app/llm/clients/openai_compatible.py; preserve Workbench.config/completion wrappers so monkeypatch contracts remain valid.
- Extract prompt assembly into back/app/llm/prompts/test_cases.py; preserve exact original prompt text including existing escape behavior.
- Centralized back/app/config.py: PROJECT_ROOT = Path(__file__).resolve().parents[2]; DEFAULT_DATABASE = PROJECT_ROOT / 'data' / 'workbench.db'; FRONT_ROOT = PROJECT_ROOT / 'front'.
- web/index.html,assets.html -> front/pages/; web/*.js -> front/assets/js/; web/*.css -> front/assets/css/.
- tests/test_*.py -> back/tests/; tests/{assets-browser.cjs,asset_browser_server.py,browser.cjs} -> tests/e2e/.
- requirements-dev.txt -> back/requirements-dev.txt, update install docs.
- Add __init__.py package files and pytest.ini with testpaths=back/tests. Use qualified imports, not root-module shims or sys.path alias tricks.

### Task 1: Cohesive source and test reorganization
**Files:** Exact file map above plus back/tests/test_layout.py and pytest.ini.
**Interfaces:** Preserve create_server(port=8765,database=None), Workbench and AssetService method contracts. Root launcher imports main/create_server as needed, actual implementation lives in back. Canonical commands: `python -m back.app.api.server`, `python -m back.tools.backup --help`, `.venv/Scripts/python.exe -m pytest back/tests -q`, `node tests/e2e/assets-browser.cjs`.
- [ ] Preserve all affected source/test files in .superpowers/layout/baseline and manifest before modifying.
- [ ] Run baseline pytest (expected170 passed) and add failing layout/path tests proving expected import modules, project-root default database and original URL/static mapping from non-root CWD. Run focused tests and record RED.
- [ ] Move files using an explicit source/destination map after verifying resolved targets. Replace local imports with `from back.app...`; update dynamic importlib calls and patch targets in tests. Keep monkeypatch targets meaningful; no broad reexports to fool tests.
- [ ] Implement centralized root paths and static allowlist mapping `/` -> `pages/index.html`, `/index.html` -> `pages/index.html`, `/assets.html` -> `pages/assets.html`, `/app.js` -> `assets/js/app.js`, `/assets.js` -> `assets/js/assets.js`, `/style.css` -> `assets/css/style.css`, `/assets.css` -> `assets/css/assets.css`. Preserve public URLs.
- [ ] Extract LLM helpers without changing model behavior, prompt version or text. Keep wrappers callable by tests.
- [ ] Update browser helper to qualified server import with project-root path derived from its own location; JS derives repository root from __dirname ../.., requires .tools dependency and spawns Python/helper using absolute paths and cwd root. Update legacy browser script to require explicit opt-in target or make it use isolated helper; never default production writes.
- [ ] Run full pytest and isolated browser, syntax checks. Report commands, counts, failures/fixes, moved file map, data untouched and source diff in .superpowers/layout/task-1-report.md and .superpowers/layout/review.diff.

### Task 2: Documentation, independent review and runtime integration
**Files:** README.md, docs/verification.md, docs/code-map.md; .superpowers/layout/progress.md.
- [ ] Update current executable commands/file links and code-reading map. Mark earlier verification historical instead of rewriting historic results.
- [ ] Independent reviewer reads baseline-vs-final diff, plan and report for spec and quality including imports, CLI, static traversal boundaries, data path, monkeypatch behavior and browser isolation. Fix Important/Critical findings and rerun affected tests.
- [ ] Stop/collect original service only after tests/review pass. Restart canonical backend on original port8765 as managed job; verify HTML/assets/bootstrap/export read-only and compare DB schema/rows before/after. Do not write demo/test records to production.
- [ ] Record final verification and show user where frontend, backend, DB and model code live with startup commands.
