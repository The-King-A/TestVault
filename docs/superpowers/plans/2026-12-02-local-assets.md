# 本地测试资产数据库 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 将现有资产完整迁入本地 SQLite 实体表，并交付可维护的资产页面、历史快照和可验证的备份恢复工具。

**Architecture:** 持久化结构和迁移独立于 Workbench 业务层，保留现有 stdlib HTTP 服务与原有前端训练流程。先以旧库副本和临时库验证迁移，再接业务 API 与管理页面，最后停止正式服务执行真实库迁移。

**Tech Stack:** Python 3.13、stdlib sqlite3/http.server、pytest、原生 HTML/CSS/JS、现有 Playwright/Chrome。

## Global Constraints

- 规格：docs/superpowers/specs/2026-12-02-local-assets-design.md。
- 不使用 Docker 存储数据，不引入远程数据库或新框架。
- 主库默认相对应用目录定位 data/workbench.db，不受启动工作目录影响。
- 迁移前 SQLite backup；旧 ID、时间、复核顺序及原始输出不得丢失。
- 无有效历史依据的旧运行标记 legacy_partial，不伪造快照。
- 所有连接启用 foreign_keys 和 busy_timeout，写入事务提交才返回成功。
- 当前非 Git 仓库；每阶段记录文件及测试结果，不擅自初始化或创建假提交。
- 独立任务不写同一文件；集成后统一复查差异及测试。

## 文件边界与接口

- schema.sql：规格全部实体、外键、CHECK、UNIQUE 与索引。
- migrations.py：migrate(path: Path) -> None；检测版本、备份、预检、迁移、校验、一次性 seed 导入。
- storage.py：Store(path: Path)；bootstrap() -> dict，scenario(sid: str) -> dict，records(kind: str) -> list[dict]，save(kind: str,data: dict) -> dict；兼容旧 Workbench，同时把数据存入实体表，不向 records 双写。
- assets.py：AssetService(store)；list(kind: str, include_archived: bool=False) -> list[dict]，get(kind: str,aid: str) -> dict，create(kind: str,data: dict) -> dict，update(kind: str,aid: str,data: dict) -> dict，revisions(kind: str,aid: str) -> list[dict]，adopt(run_id: str,index: int) -> dict。ConflictError 表示版本冲突。
- backup.py：backup_database(source: Path,destination: Path) -> dict；restore_database(backup: Path,destination: Path) -> dict；提供 argparse 子命令 backup/restore；恢复目标必须不存在。
- core.py：组合 Store/AssetService，保留 run/config/completion/check_cases，对外保留现有方法；创建新运行时收集快照，复核只追加。
- server.py：增加资产与历史路由、导出分表数据和安全错误映射。
- web/assets.html、web/assets.js、web/assets.css：独立资产管理入口，避免重写已有训练页面；web/index.html 加入口，server.py 扩充精确白名单。
- tests/test_migrations.py、tests/test_assets.py、tests/test_backup.py、tests/test_asset_http.py、tests/assets-browser.cjs：新功能测试；原测试保持运行。

## Task 1：实体结构和旧库迁移

Files: schema.sql、migrations.py、tests/test_migrations.py。

- [ ] 写旧库夹具测试，包含 case、note、两个 run、target_run_id 及两次 human_review_history；在迁移后检查 ID、时间、复核顺序和 body 字段。

```python
import json, sqlite3

def legacy(path, rows):
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE records(id TEXT PRIMARY KEY,kind TEXT NOT NULL,body TEXT NOT NULL)')
        db.executemany('INSERT INTO records VALUES(?,?,?)',
                       [(r['id'], k, json.dumps(r, ensure_ascii=False)) for k, r in rows])

def test_invalid_record_rolls_back(tmp_path):
    from migrations import migrate
    import pytest
    p = tmp_path / 'old.db'
    legacy(p, [('note', {'id':'n1','node_id':'missing','content':'bad'})])
    with pytest.raises(ValueError):
        migrate(p)
    with sqlite3.connect(p) as db:
        assert db.execute('SELECT count(*) FROM records').fetchone()[0] == 1
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='schema_migrations'").fetchall()
```

- [ ] 运行 `.venv/Scripts/python.exe -m pytest tests/test_migrations.py -q`，确认由于模块未实现而失败。
- [ ] 按规格第 3 节逐项创建表；迁移前先验证 legacy JSON、kind、字段和引用；采用显式事务，所有成功后写 schema_migrations。运行先全部建行再设置自引用。保存原 records 但停止写入它。
- [ ] 补充空库初始化、迁移两次不重复、bad JSON/未知 kind 回滚、外键拒绝、无历史快照为 legacy_partial、复核仅最新项时不重复、seed 不覆盖测试。
- [ ] 重跑本任务测试，检查 migration backup 的 integrity_check，记录结果。

## Task 2：兼容存储与 AI 快照

Files: storage.py、core.py、tests/test_core.py、tests/test_migrations.py。

- [ ] 先添加重启后读取数据库知识而非常量、新需求不改变旧运行、复核历史追加的失败测试。

```python
def test_snapshot_unchanged_after_scenario_edit(tmp_path):
    from core import Workbench
    app = Workbench(tmp_path / 'test.db')
    old = app.run({'scenario_id':'S01','mode':'demo','model':'A'})
    snap = app.store.records('run')[0]['snapshot']
    assert snap['snapshot_origin'] == 'captured'
    assert snap['scenario']['id'] == 'S01'
    assert old['id'] == Workbench(app.path).store.records('run')[0]['id']
```

- [ ] 运行新测试并确认失败，再实现 Store 接口和 Workbench 适配。存储方法以表查询重建旧 bootstrap 字段，notes.node_id 和 cases.risk 保持兼容。
- [ ] ai_runs 与 run_snapshots 同一事务保存；快照包含当前场景、关联条款/知识与版本、实际输入、输出、候选和结构检查。human_reviews 单独追加，读取时重建最新项及历史列表。
- [ ] 使用 `.venv/Scripts/python.exe -m pytest tests/test_core.py tests/test_migrations.py -q` 验证旧行为、Live 失败留档及无配置不回退。

## Task 3：资产 CRUD、关联、历史和候选收录

Files: assets.py、tests/test_assets.py。

- [ ] 先写知识创建/编辑/冲突/归档测试；expected_version 不匹配必须 ConflictError，数据库内容和 revisions 数量不变。

```python
def test_revision_conflict(tmp_path):
    import pytest
    from storage import Store
    from assets import AssetService, ConflictError
    api = AssetService(Store(tmp_path / 'assets.db'))
    node = api.create('knowledge', {'title':'边界','summary':'摘要','content':'正文'})
    changed = api.update('knowledge', node['id'], {'expected_version':1,'title':'边界分析'})
    assert changed['version'] == 2
    with pytest.raises(ConflictError):
        api.update('knowledge', node['id'], {'expected_version':1,'title':'旧页面覆盖'})
    assert api.get('knowledge', node['id'])['title'] == '边界分析'
```

- [ ] 运行失败测试，再实现按 kind 白名单的字段与表映射，禁止以用户输入直接拼表名。partial update 合并旧字段并重新校验；关联与修订同一事务提交。
- [ ] 完成 document/clause/scenario/case 同等校验与历史，知识关系、场景风险和关联列表；归档不删关系，禁止新增指向归档资产的关系，历史详情可读。
- [ ] 补测文档内条款号唯一、跨场景风险拒绝、笔记至少一个目标、不存在引用拒绝、修订包含关联、AI 候选显式收录并记录来源。Demo 收录必须仍保留 Demo 来源信息，不宣称真实模型成果。
- [ ] 执行 `.venv/Scripts/python.exe -m pytest tests/test_assets.py tests/test_core.py -q`。

## Task 4：备份及恢复命令

Files: backup.py、tests/test_backup.py。

- [ ] 写备份恢复逐表比较测试，覆盖所有实体和 revisions、run_snapshots；在实现前运行得到失败。
- [ ] SQLite backup 创建临时目标，校验完整性，计算 SHA-256 并写 manifest，最后发布；目标已存在拒绝。manifest 含格式、schema 版本、时间与表行数。
- [ ] 恢复先验证 manifest/checksum/schema，再复制到新临时库并运行 integrity_check、foreign_key_check、行数比较，目标不存在才发布。损坏或失败清理临时文件，不能覆盖主库。
- [ ] argparse 提供明确参数：`python backup.py backup --source PATH --destination PATH`；`python backup.py restore --source PATH --destination PATH`。source/destination 均显式显示，恢复不自动替换运行中主库。
- [ ] 执行 `.venv/Scripts/python.exe -m pytest tests/test_backup.py -q`；覆盖篡改、未知版本、现有目标和失败不发布。

## Task 5：HTTP 资产入口与导出

Files: server.py、tests/test_asset_http.py、tests/test_http.py。

- [ ] 测试 GET `/api/assets/{kind}`、GET `/api/assets/{kind}/{id}`、GET `/api/assets/{kind}/{id}/revisions`；POST `/api/assets/{kind}` 创建，POST `/api/assets/{kind}/{id}` 更新（含 expected_version/status），POST `/api/runs/{id}/adopt` 收录（index）。kind 为 knowledge/documents/clauses/scenarios/cases。
- [ ] 列表 `?include_archived=1`；错误状态：非法输入 400、未知路径 404、版本冲突 409、内部错误安全 500。复用现有来源/JSON/体积校验。
- [ ] 增加运行详情读取快照；export 增 schema_version、assets 和 revisions，同时保留原字段，避免重复字段含义冲突。验证密钥不出现。
- [ ] 先运行失败测试，再接路由，最后运行 `.venv/Scripts/python.exe -m pytest tests/test_asset_http.py tests/test_http.py -q`。

## Task 6：独立资产管理页面

Files: web/assets.html、web/assets.js、web/assets.css、web/index.html、server.py、tests/assets-browser.cjs。

- [ ] 先写浏览器流程：创建知识→编辑正文→创建文档和条款→关联场景→编辑用例→归档/恢复→查看修订→刷新验证持久化；期望新入口缺失而失败。使用临时数据库及独立端口，不把测试样本写正式库。
- [ ] 创建列表/详情/编辑布局，用原生表单与显式多选完成关联，版本冲突提示刷新后重试，错误不清空草稿。只使用 textContent 等安全节点方法，不解析不可信 HTML。
- [ ] 提供知识正文/示例/误区，文档来源与版本，条款编号，场景需求/风险，完整用例字段；保留优先级及 AI 来源；提供归档筛选、恢复和历史详情。
- [ ] 运行快照详情与候选收录可从资产页面查看；备份说明列出本地命令及停止应用要求，不提供在线覆盖恢复按钮。
- [ ] 注册精确静态资源白名单和旧页面入口；浏览器验证 390px 无横溢、无 pageerror、错误反馈和版本冲突可见；旧训练/笔记/生成/复核流程回归。

## Task 7：正式库副本演练、迁移及交付

Files: README.md、docs/verification.md；数据迁移只在全部测试通过后。

- [ ] 运行 `.venv/Scripts/python.exe -m pytest tests -q`，记录真实测试数，不沿用过去结果。
- [ ] 用 SQLite backup 获取当前正式库副本；只在副本执行迁移，比较旧 records 与新表的 ID/时间/全部业务字段、运行输出和复核序列，检查所有外键与 integrity_check。
- [ ] 完成副本备份及恢复，记录逐表核对结果；代码审查检查无数据丢失、假历史、密钥泄露或无事务双写。
- [ ] 收集并停止现有工作台服务作业，重新备份正式库，再执行已验证迁移。失败不启动不完整新版本；回滚并报告。
- [ ] 启动托管后台工作台，GET 首页/bootstrap/资产列表核对；收集 job_output，保留服务作业 ID。运行页面验证应使用隔离库，不在正式库创造测试数据。
- [ ] README 写清主库路径、表结构、迁移、备份命令、恢复停止服务要求和本地安全限制；verification 记录测试/恢复/正式库迁移事实及未实现事项。

## 自检与执行顺序

Task 1→2→3→5→6→7；Task 4 可在 Task 1 稳定后独立执行。schema.sql/migrations.py 与 assets.py 接口冻结前不派 UI 编码。全文对应规格 1–8 节；无框架迁移、附件、题库数量扩充或 Docker 写入。每任务交付需测试证据；最终说明区分设计、实现、已验证和未验证。
