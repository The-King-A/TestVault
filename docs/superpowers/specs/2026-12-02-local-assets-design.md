# 本地测试资产数据库设计

日期：2026-12-02
状态：用户已确认 SQLite、不使用 Docker 存储及按业务实体分表方案；本文细化约束，待用户审阅后制定实施计划。

## 1. 目标与边界

知识、规范条款、场景、用例、笔记及 AI 实验依据均以本地 SQLite 为数据源。保留当前数据和兼容的 API 响应，不要求迁移到 FastAPI，不引入 Docker、远程数据库、Neo4j 或向量库。不在本轮扩充大题库、实现附件上传、拖拽工作流或自动执行测试。

本轮提供知识、规范文档/条款、场景和用例的新增、编辑、归档与关联管理，笔记新增及关联，版本历史查询、运行快照查询和备份恢复工具。知识数量不作为本轮验收指标，现有 12 个知识点和 12 个场景先完整入库。内置样例不是专家金标准。

## 2. 本地存储与安全边界

- 主库沿用 D:/ai_test/data/workbench.db；默认路径必须相对应用目录解析，不因启动目录变化创建另一份库。测试允许指定临时库。
- 备份目录 D:/ai_test/data/backups/，与主库同磁盘仅防误操作，不防磁盘损坏；支持用户把完成的备份复制至其他磁盘。
- 当前不提供附件上传，documents 保存正文及来源信息。未来增加附件时，必须同时实现附件路径限制、内容校验与完整打包备份，再声明支持附件恢复。
- 不把 API 密钥写入数据库、备份元数据或 JSON 导出。主动 Live 调用仍会把选定需求和用例发送给配置的模型服务；本地存储不等于所有推理离线。
- SQLite 不自带本方案下的静态加密；本机有文件读取权限的用户可读取资产。保持应用仅监听 127.0.0.1，不把备份恢复接口暴露为公开管理接口。

## 3. 表结构约定

ID 为 TEXT 主键，旧 ID 原样保留，新 ID 使用 UUID。时间为 UTC ISO 8601 字符串。可编辑资产有 created_at、updated_at、version（正整数，初始 1）、status（active/archived）。业务必填文本做应用层非空和长度校验。启用每个连接的 foreign_keys 和 busy_timeout，写操作使用事务，迁移/备份/恢复期间停止应用写入。首版不必启用 WAL，以降低部署和备份误用风险。

JSON 只用于不可变快照、结构化列表和审计载荷，不再用一张无类型记录表承担全部业务。

### 3.1 知识与规则

- knowledge_nodes：id、title、summary、content、examples、pitfalls、公共资产字段。examples/pitfalls 是文本，可用 Markdown，不执行 HTML。
- knowledge_relations：source_id、target_id（均外键 knowledge_nodes）、relation_type（related/prerequisite/contrast），复合主键；禁止自身关联。related/contrast 作为有向存储、界面显示双向，避免依赖隐含自动补边。
- documents：id、title、source_type（manual/imported/reference）、source_ref（来源文字或 URL，仅记录不自动抓取）、document_version、content、公共资产字段。document_version 是业务版本字符串，version 是数据库编辑修订号。
- clauses：id、document_id 外键、clause_number、title、content、公共资产字段。UNIQUE(document_id, clause_number)，无编号条款也需给定文档内唯一编号。
- knowledge_clause_links：knowledge_id、clause_id 外键，复合主键。

### 3.2 场景、风险、用例与笔记

- scenarios：id、title、domain、difficulty、requirement、公共资产字段。
- scenario_knowledge_links：scenario_id、knowledge_id 外键，复合主键。
- scenario_clause_links：scenario_id、clause_id 外键，复合主键。
- scenario_risks：id、scenario_id 外键、label、position、status，UNIQUE(scenario_id,label)。现有 risk 字符串导入为风险项，不是正确性标签。
- test_cases：id、scenario_id 外键、title、precondition、steps、expected、priority（P0/P1/P2/P3，默认 P2）、source（manual/ai_adopted/seed）、source_run_id 可空外键 ai_runs、公共资产字段。source=ai_adopted 必须有来源运行；人工及 seed 不伪造 AI 来源。
- case_knowledge_links、case_clause_links：用例到知识/条款的外键关联，复合主键。
- case_risk_links：case_id、risk_id 外键，复合主键；校验风险与用例属于同一场景。旧 risk 文本另保存在用例的 risk_note，无法匹配时不静默丢弃或强制创建有效关联。
- scenario_samples：id、scenario_id 外键、position、body_json。保存旧 sample_cases，供明确标记的 Demo 使用，不混入正式手工用例。
- notes：id、content、created_at、updated_at、version。
- note_knowledge_links、note_scenario_links、note_case_links：各自使用真实外键，不用无法约束的通用 target_id。每条笔记至少关联一个目标；旧 node_id 转知识关联。第一阶段笔记保持新增/查询，不宣称已有全文编辑版本功能。

### 3.3 AI 运行与证据

- ai_runs：id、scenario_id 外键、task（generate/review）、mode（demo/live）、model_slot、model、status（completed/error）、target_run_id 可空自引用外键、prompt_version、input_hash、temperature 可空、endpoint_host 可空、duration_ms、notice、error 可空、created_at。
- run_snapshots：run_id 主键且外键 ai_runs、scenario_json、clauses_json、knowledge_json、input、raw_output 可空、generated_cases_json、reviewed_cases_json、checks_json 可空、review_text。将一次生成及其当时依据完整持久化；JSON 中保留 ID 和版本。旧运行缺少的历史依据不能用现在的场景冒充，标记 snapshot_origin=legacy_partial，缺失项为 null；新运行标记 captured。
- human_reviews：id、run_id 外键、decision（accepted/rejected/needs_revision）、reason、created_at、sequence；UNIQUE(run_id,sequence)。只追加，不覆盖。兼容接口的 human_review 是最新项，human_review_history 是按 sequence 排序的完整历史。
- 模型生成候选仅保存在快照中。用户显式收录后创建 test_cases，source=ai_adopted，并关联 source_run_id；复制后修改不会改变旧输出。
- 运行记录及运行快照不可通过普通资产编辑入口修改；当前不提供物理删除证据功能。

### 3.4 版本与迁移

- asset_revisions：id、asset_type（knowledge/document/clause/scenario/case）、asset_id、version、body_json、created_at、change_reason；UNIQUE(asset_type,asset_id,version)。该表是通用审计快照，不作为业务关联目标；应用在同一事务中校验所属实体并写入。资产不物理删除，因此引用可回查。
- schema_migrations：version 主键、name、applied_at、checksum。
- seed_imports：seed_key 主键、imported_at、checksum。只首次导入，以后不覆盖修改、不因归档重新插入。后续内置内容更新需独立迁移，不按启动自动同步。

索引：各外键列、资产(status,updated_at)、用例(scenario_id,status)、运行(scenario_id,created_at)、复核(run_id,sequence)。第一阶段使用参数化 LIKE 查询，不宣称提供全文索引或语义检索。

## 4. 编辑、归档与 API

将持久化迁移和查询抽到独立存储模块，core.py 保留业务校验及 AI 调用，server.py 负责 HTTP。保持现有 bootstrap、cases、notes、runs、review、export 的可用性，响应可增加字段，不移除当前前端所需字段。

新增资产管理路由与页面（知识、文档/条款、场景、用例），支持创建、编辑、归档、恢复与关联选择。编辑提交 expected_version；只有当前版本匹配才能更新，否则返回 409，避免多标签页静默覆盖。关联变更与正文修改使用同一版本事务，修订快照包含关联。旧 API 新建用例仍可用。

归档不级联删除，不取消原有关联；默认列表隐藏归档项，历史详情仍可显示并标记已归档。禁止新建指向归档资产的业务关联。历史运行不因当前资产归档失效。没有数据库提交成功不得向页面返回保存成功。

bootstrap 的 risks、knowledge_ids、related、sample_cases 从新表组装，维持旧形状。场景详情及历史查询按需加载，不在 bootstrap 无限展开全部修订。导出新增 schema_version 和分表资产字段，保留旧 knowledge/scenarios/cases/runs/notes 展示字段，明确 JSON 导出不作为首版恢复入口。

保留静态资源白名单、跨源写入拒绝、请求体上限和 textContent 渲染；数据库错误在 HTTP 层返回安全提示，不暴露 SQL、密钥或堆栈。

## 5. 迁移流程

1. 停止应用写入，使用 sqlite3.Connection.backup 创建迁移前备份，检查备份 integrity_check。
2. 在一个事务中创建新结构，将现有知识、关联、场景、风险和 Demo 样例首次导入；旧 seed ID 原样保留。
3. 按依赖顺序迁移 records：用例、笔记、运行及复核。ai_runs 自引用需先插入全部运行再填 target_run_id；来源用例本轮旧数据皆 manual。迁移器提前验证全部引用；未知 kind、坏 JSON、缺失引用或字段不合法则中止并报告记录 ID，不静默跳过。
4. 保留用例、笔记、运行的旧 ID 与 created_at。旧记录没有更新时间则取创建时间，没有可恢复的资产历史不编造多版本。
5. human_review_history 存在时逐项迁移，human_review 只是同一最新项时不重复插入；仅有 human_review 时迁成一条。相同内容但不同历史条目不擅自去重。
6. 校验数量、字段、样例及关联，执行 foreign_key_check 和 integrity_check，再写 schema_migrations 并提交。失败整体回滚，保留原 records 和备份。
7. 暂保留只读 legacy records 原表作为迁移核对依据，新业务不再双写。迁移版本存在时不再读取旧 records 或重导 seed。并发启动必须由数据库事务与版本唯一性保证幂等。

## 6. 备份与恢复

首版实现本地命令行备份/恢复工具和页面中的备份说明，不提供在线恢复按钮。备份使用 SQLite backup API，生成独立数据库和 manifest（格式版本、创建时间、数据库 SHA-256、schema_version、各实体数量）。目标文件必须新建，失败不得留下看似完整的备份，manifest 最后原子发布。

恢复默认写入一个新的目标路径，拒绝覆盖已有文件；校验 SHA-256、数据库完整性、外键及 schema 兼容性后才发布。恢复当前使用中的主库需先停止应用、另做主库备份，再由用户显式指定维护操作；禁止对运行中的数据库直接复制覆盖。恢复过程不连接模型服务。

备份恢复功能以独立临时目录测试；应用运行前后分别验证数据数量和关键内容。完整备份包含目前全部持久化业务数据；未来支持附件前不得把有附件的备份称为完整。

## 7. 验收与测试

- 原有 13 项测试继续通过，保留 Demo/Live 区分、失败运行留档及复核历史行为。
- 测试先写：旧库迁移及幂等、坏记录回滚、ID/时间/复核保留、外键、资产版本冲突、关联更新、归档行为、AI 候选收录来源。
- 新增知识、文档、条款、场景、用例和笔记后关闭并重新创建 Workbench，内容与关联不丢失。修改 seed 常量或重启不覆盖用户内容。
- 修改需求或条款后，新运行读取新内容，旧快照逐字段不变；legacy_partial 不伪造完整快照。
- 备份恢复到全新数据库后，核对所有表的行数、主要业务字段、修订及快照，损坏备份必须拒绝。
- HTTP 集成覆盖 CRUD、409、非法引用、归档和导出；浏览器验证新增/编辑/关联/刷新仍在、错误反馈及旧训练流程可用。
- 正式迁移前在真实旧库的备份副本上演练；对正式库的迁移结果以实际检查报告为证据，不以页面能打开代替完整验证。

## 8. 设计自检

本设计不扩充大题库、不接附件上传、不使用 Docker 存储、不迁移框架。所有运行历史承认旧数据缺失，所有成功写入以事务提交为准；本地保留及备份不承诺防磁盘损坏、加密或模型正确性。后续实施须先制定任务及测试计划，不能把本文的设计目标当成已交付功能。
