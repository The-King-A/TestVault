# 统一知识学习与每日练习 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让用户自建的知识、今日学习事件、关联题目、详细参考答案与历史作答形成双向可追溯的学习流程。

**Architecture:** knowledge_nodes 继续作为唯一知识身份。新增独立教学内容与个人学习/练习实体，沿用现有 Store、双数据库测试与显式 MySQL 扩展升级机制；原项目学习接口保留，课程知识改为引用统一资产。

**Tech Stack:** Python 标准库 HTTP、PyMySQL、MySQL 8.0.37、原生 HTML/CSS/JavaScript、pytest、Playwright。

## Global Constraints

- 正式数据库 ai_test_revelution，现有表名不变，现有资产与提交不删除、不重写。
- 服务器 Asia/Shanghai 日期；仅主动点击今日已学习产生当日事件，同知识同日幂等。
- 不读取受限制的 .env；密码只沿用现有已授权的用户环境变量桥接。
- 运行时不建表；正式升级必须先备份、隔离演练、独立审查。
- 每个发布题目必须有参考答案、解题思路、自查标准；缺失时只能为草稿。
- 关键点、易错点、易混点独立可维护；答案和知识版本关联纳入提交快照。
- 无题明确待配题；提交或自查完成不等于正确或掌握；不依赖 AI 出题。
- 当前没有 Git 仓库；用升级前源码清单与唯一 diff 审查，不虚构 commit。

## 文件职责与接口

新增 back/app/db/study_schema.py 管理扩展 DDL 与校验；back/tools/upgrade_study.py 显式升级；back/app/services/study.py 管知识教学与学习事件；back/app/services/practice.py 管题目、今日计划、草稿、提交；back/app/learning/unified_catalog.py 把旧课程关联到统一知识；back/app/api/study_routes.py 负责新增路由，避免进一步膨胀 server.py。

新增 front/pages/study.html、practice.html 与 front/assets/js/study.js、practice.js，共用 front/assets/css/study.css。front/pages/learning.html 保留项目实战入口，front/assets/js/learning.js 展示统一知识引用。所有知识编辑入口调用同一教学内容服务，旧 front/assets/js/assets.js 的知识表单提供对应入口。

新增 back/tests/test_study_schema.py、test_study.py、test_practice.py、test_study_http.py、test_study_mysql.py；新增 tests/e2e/study-browser.cjs 与 tests/e2e/study_browser_server.py。旧测试与项目学习契约继续有效。

统一返回知识对象包含 id、资产 version、教学 teaching_version，以及 sections/examples/key_points/mistakes/confusions/checklist。现有资产正文/示例/易错为 asset_content/asset_examples/asset_pitfalls，继续通过 AssetService 编辑；教学补充、补充示例、课程易错提醒采用明确标签，不镜像或覆盖资产主字段。save_content 仅编辑教学补充并校验 teaching_version，旧资产修改在重新读取时立即可见。个人记录包含 version、state、flags、note；不把个人状态写回知识公共内容。

StudyService(store, clock=None)：bootstrap()、save_content(knowledge_id, data)、save_record(knowledge_id, data)、mark_today(knowledge_id)。PracticeService(store, clock=None)：bootstrap(knowledge_ids=None)、save_question(question_id, data)、save_plan(data)、save_draft(question_id, data)、submit(question_id, data)。所有修改支持 expected_version；创建为 0。接口契约在各任务首次测试中固化，不让前后端自行发明不同字段。

## Task 1：统一实体与可回滚升级演练

**Files:** 新增 study_schema.py、upgrade_study.py、test_study_schema.py；修改 back/app/db/mysql.py 的扩展白名单与严格校验；保留原24表及 learning 扩展契约。

新增表：knowledge_teaching、knowledge_learning_records、knowledge_study_events、practice_questions、practice_question_knowledge、practice_drafts、practice_submissions、practice_daily_plans、study_catalog_links、study_schema_migrations。采用独立字段保存 ID/版本/日期/外键，复杂内容为受验证 JSON；题目状态 draft/published/archived。事件唯一键 (knowledge_id, study_date)；提交只追加，包含题目全文、解析、关联知识版本快照。

- [ ] 写失败测试：重复事件不增加行；外键拒绝未知知识；部分扩展拒绝启动；重复升级不覆盖资产或个人记录。

```python
def test_upgrade_is_idempotent(store):
    from back.app.db.study_schema import upgrade
    upgrade(store)
    with store.connect() as db:
        count = db.execute('SELECT COUNT(*) FROM knowledge_nodes').fetchone()[0]
    upgrade(store)
    with store.connect() as db:
        assert db.execute('SELECT COUNT(*) FROM knowledge_nodes').fetchone()[0] == count
```

- [ ] 运行 `.venv/Scripts/python.exe -m pytest back/tests/test_study_schema.py -q`，先记录缺失模块失败。
- [ ] 实现显式 upgrade(store) 和完整/部分扩展校验。MySQL DDL隐式提交不能假称事务回滚；先验证兼容性，失败保留清楚诊断及备份恢复路径。
- [ ] 原课程六知识建立明确 ID 映射，按实际语义逐项核对；只补空内容，不覆盖用户内容；旧课程引用仍可解析，启动不写种子。
- [ ] 再运行定向测试与旧 schema/learning tests，保存源码差异和审查报告。

## Task 2：知识维护与主动学习事件

**Files:** 新增 study.py、test_study.py、unified_catalog.py；针对性修改 services/learning.py 的知识读取，不改变历史提交。

- [ ] 写失败测试覆盖新知识自动可见、编辑不创建学习事件、同日标记幂等、跨日再次标记、归档不推荐、个人 flags 可同时存在、CAS 冲突不覆盖。

```python
def test_view_does_not_mark_and_mark_is_idempotent(service, knowledge_id):
    assert service.bootstrap()['today_studied'] == []
    service.mark_today(knowledge_id)
    service.mark_today(knowledge_id)
    assert [x['knowledge_id'] for x in service.bootstrap()['today_studied']] == [knowledge_id]
```

- [ ] 运行 `.venv/Scripts/python.exe -m pytest back/tests/test_study.py -q` 记录 RED。
- [ ] 实现六类教学内容的严格列表/文本验证、版本比较、知识资产有效性检查和学习事件版本快照。更新教学内容锁知识身份，确保与资产并发归档不产生悬空关联。
- [ ] 保持课程详细讲解，读取真实统一知识；无历史映射的旧提交如实保留而非补造快照。
- [ ] 定向 GREEN 后审查内容编辑与旧资产入口是否仍指向同一 ID。

## Task 3：题目、每日清单与参考答案快照

**Files:** 新增 practice.py、test_practice.py；测试使用 Task1 隔离库与 Task2 事件。

- [ ] 写失败测试：无答案题只能 draft；published 至少有一个有效知识关联、非空题干/reference_answer/explanation/rubric；同题多知识去重；无题显示待配题；显式空清单不被覆盖；题目修改后历史答案与解析不变。

```python
def test_published_question_requires_reference(practice, knowledge_id):
    import pytest
    with pytest.raises(ValueError):
        practice.save_question(None, dict(expected_version=0, status='published',
            title='数量边界', prompt='数量限1至5，如何设计？', knowledge_ids=[knowledge_id],
            reference_answer='', explanation='考虑上下界内外', rubric=['检查边界'], hints=[]))
```

- [ ] 运行 `.venv/Scripts/python.exe -m pytest back/tests/test_practice.py -q` 记录 RED。
- [ ] 按服务器当天事件生成最多3题建议；人工保存清单优先，新增学习事件只提示可添加题。手动复习返回明确来源但不写学习事件。
- [ ] 实现草稿与追加提交；事务内读题目及知识版本生成快照；提交响应含 submission 与可直接展示的 reference_answer/explanation/rubric。
- [ ] 测试重交、归档历史、跨午夜、409、无当前题目及无学习事件场景；独立审查。

## Task 4：API 与两模块界面

**Files:** 新增 study_routes.py、study.html、practice.html、study.js、practice.js、study.css、test_study_http.py；修改 api/server.py 静态白名单和精确路由，更新 learning/资产页导航。

GET /api/study 返回知识、个人记录、当天事件；POST /api/study/knowledge/{id}/content、/record、/learned；GET /api/practice 与显式知识复习参数；POST /api/practice/questions、/questions/{id}、/plan、/questions/{id}/draft、/questions/{id}/submit。JSON大小限制、400/404/409、安全500沿用现有边界。

- [ ] 先为完整新增知识→标记→配题→提交 HTTP 路径和非法 ID/未知字段写 RED 测试。
- [ ] 知识编辑展示独立关键点、易错点、易混点；学习页可维护笔记、标记与今日学习；练习显示关联知识和推荐原因。
- [ ] 提交成功显示明确“查看参考答案与解析”，并列保留用户答案；自查不是判分。无参考题不显示发布成功。
- [ ] 页面所有动态内容 textContent；保存期间锁定会丢草稿的导航，失败和409保留文字；长答案、移动端、空状态可读。
- [ ] 执行 HTTP测试和 `node --check front/assets/js/study.js`、`node --check front/assets/js/practice.js`，审查真实数据来源和课程兼容。

## Task 5：端到端、MySQL 与正式发布

**Files:** 新增浏览器 helper/脚本与 test_study_mysql.py；更新 README.md、docs/code-map.md、docs/learning-tutorial.md、docs/learning-verification.md。

- [ ] 浏览器在临时 SQLite/随机端口创建用户知识，填写关键/易错/易混点，确认仅浏览不计入，主动标记后配题、练习、查看答案、回跳知识及提交历史；覆盖409/500保留草稿和390px无横向溢出。
- [ ] 隔离 MySQL UUID数据库演练升级，验证日期幂等/CAS/提交快照及旧表数据完整；只清理本次确实创建的数据库。
- [ ] 运行 `.venv/Scripts/python.exe -m pytest back/tests -q` 与 `node tests/e2e/study-browser.cjs`；复跑旧学习及资产浏览器路径，分别记录数据库种类，不混称真实 MySQL浏览器覆盖。
- [ ] 独立审查最终源码、规范和证据；修复 Important 后再发布。正式 mysqldump备份保留SHA256和旧数据快照；停止精确识别的项目进程树，显式升级，重新启动原端口8765。
- [ ] 正式库使用明确带验证标记的最小新知识/题目/提交验证链，记录新ID和SQL/HTTP对应；真实重启后再次核对，不修改已有用户答案。旧24表仅允许事先记录的课程知识补充/新增，其他历史逐表比较。
- [ ] 文档记录实际通过、跳过、保留验证数据和备份恢复未实测等边界；最后才宣布部署完成。

## 自查

规范全部覆盖：Task1统一身份/迁移；Task2用户新增知识/教学内容/主动学习；Task3参考答案/关联/历史/清单；Task4双模块与错误反馈；Task5真实运行和教程。函数签名与返回字段应在独立任务测试先行固定后再交给界面任务。无 Git 提交承诺，无自动判分和自动出题承诺。
