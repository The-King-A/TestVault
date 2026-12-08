# 开发日志

这是项目从搭建到现在的迭代记录，按时间倒序排列，越靠前越新。

里面保留了每一轮的问题、改动、验证方式，以及一些**失败过的尝试**（比如 MySQL 半建表故障、通知遮挡点击、评分全同分）。它们是判断「为什么这样写」的依据，不是教程。想快速上手请看 [README](../README.md) 与 [本地部署](../DEPLOY.md)。

## 统一知识学习与每日练习（已上线）

首页 http://127.0.0.1:8765 已切换为知识学习；每日练习入口为 http://127.0.0.1:8765/practice.html 。知识页复用真实知识资产，将知识正文、教学补充和个人记录分开维护。明确点击“今日已学习”后生成当天练习建议；支持题目草稿/发布、可保存为空的手动清单、答案草稿，以及带完整参考与知识快照的不可变提交历史。提交与自查不等于自动判分或证明掌握。

正式 MySQL 已显式升级至37张表，初始化六份教学补充、六道题目、14条知识关联，以及四份带来源的知识资产和初始修订；原有27张表的既有行与结构保留。备份 [study-backup-20261202-2230](<../data/study-backup-20261202-2230/>) 已在保留的 UUID 隔离库中完成恢复验证，接受证据为 [2244恢复回执](<../data/study-restore-verified-2244.json>)。四次明确标记的 HTTP POST 已被接受；实际停止并重新启动后，同一 ID、SQL/HTTP 完整内容、全部37表及不可变参考核对通过，见 [2257重启回执](<../data/study-restart-verified-2257.json>)。

用户流程见 [统一学习教程](<unified-study-tutorial.md>)；分阶段测试、部署证据、被拒绝的早期回执和未解释的瞬时 metadata 查询失败见 [统一学习验证记录](<unified-study-verification.md>)。最终后端全套回归为 **444 passed、6 skipped（45.49s）**；真实 UUID MySQL 定向验证与正式库重启核对另行通过，跳过项没有计作通过。

## 保留的项目教学与原工作台

原电商订单项目教学保留在 http://127.0.0.1:8765/learning.html ，提供六个递进任务、分层提示、参考分析和自查；原工作台保留在 http://127.0.0.1:8765/workbench.html 。项目教学上一轮上线时保留24张原表的验证是历史证据，本轮统一学习升级以前述27张表为保留基线。旧教程和验证记录分别见 [项目教学教程](<learning-tutorial.md>)、[项目教学验证记录](<learning-verification.md>)。当前没有真实电商测试执行环境。

## MySQL 切换状态（2026-12-02）

工作台已实际切换到本机 **MySQL 8.0.37 / ai_test_revelution**。此前 MySQL 切换阶段的真实隔离测试 **11项通过**；HTTP写入、直接SQL核对、后端进程重启后同一ID及完整运行快照/复核内容验证通过，旧SQLite内容不变。该阶段启用真实MySQL的全套回归 **197项通过、零跳过**，并修复Windows超大HTTP请求响应竞态；这是早于统一学习的历史结果。详见 [MySQL验证记录](<mysql-verification.md>)。

新代码默认启动要求 `MYSQL_HOST`、`MYSQL_USER`、`MYSQL_PASSWORD`、`MYSQL_DATABASE=ai_test_revelution`，端口默认3306；不再静默使用SQLite。只有显式传入数据库路径的工具/测试保留SQLite。安装新增依赖后按[MySQL操作说明](<mysql-operations.md>)配置、初始化与验证。Navicat脚本见[mysql_navicat.sql](<../back/tools/mysql_navicat.sql>)。以下旧SQLite运行与备份说明保留为历史背景，不代表新默认启动方式。

## 启动

### Windows 双击启动（推荐）

在项目根目录双击 [start.bat](<../start.bat>)。入口调用 [PowerShell 启动器](<../scripts/start-workbench.ps1>)，自动定位项目、检查虚拟环境和 MySQL80、读取此前保存的密码环境变量，确认后端就绪后打开浏览器。已有工作台运行时仅打开已有页面，不重复启动；其他程序占用8765时提示手动处理，不结束其进程。

首次新启动后请保持命令窗口打开。按 Ctrl+C 或关闭该窗口可停止本次启动的后端，MySQL 服务保持运行。如果打开的是已有服务，关闭新入口窗口不会停止原服务。启动失败会保留窗口供查看错误。MySQL80 无权限启动时，请在 Windows 服务管理器中手动启动后重试；脚本不会自动提权、建库或导入SQL。密码从 Windows User 环境读取，缺失时使用当前Process环境，不写入脚本或日志。

启动器的成功、失败、目录含空格、环境恢复和端口分支均有隔离测试；真实已有服务识别也已只读验证。为避免中断当前服务，全新进程启动和退出控制使用模拟测试，资源管理器双击、默认浏览器弹出及 Ctrl+C 的交互效果尚需手动体验。

### 手动启动

Windows 已有 Python 3.13。手动启动时，先按 [MySQL操作说明](<mysql-operations.md>) 在同一终端配置环境变量，再在项目目录执行：

```powershell
.\.venv\Scripts\python.exe -m back.app.api.server
```

打开 http://127.0.0.1:8765 。若端口被占用，可执行 `python -m back.app.api.server --port 8766`。服务仅绑定本机回环地址，适用于个人开发学习，不作为公网服务部署。当前默认 MySQL 后端需要先在项目虚拟环境安装后端依赖，并配置 MYSQL_* 环境变量。

默认后端使用本机 MySQL 数据库 `ai_test_revelution`，正常启动仅校验已初始化结构，不自动建表；初始化步骤见 [MySQL 操作说明](<mysql-operations.md>)。原 [SQLite 数据库](<../data/workbench.db>) 原地保留，不向 MySQL 复制个人历史数据。旧 SQLite 初始化和迁移过程见 [历史验证记录](<verification.md>)。

## 源码目录

前端放在 `front/`，后端放在 `back/`，本地数据仍在 `data/`，不会因代码整理而迁移。完整职责和阅读顺序见 [源码导览](<code-map.md>)。

- 页面：[工作台](<../front/pages/index.html>)、[资产管理](<../front/pages/assets.html>)。
- 操作反馈：[共享提示](<../front/assets/js/notice.js>)把各页顶部的保存/错误文案镜像到右下角固定区域，存档后在长页面上也能看到结果；它只读原横幅、不替换，横幅仍是权威文案。
- API：[HTTP 服务](<../back/app/api/server.py>)；业务：[工作台服务](<../back/app/services/workbench.py>)、[资产服务](<../back/app/services/assets.py>)。
- 数据访问：[Store](<../back/app/db/repositories/store.py>)；模型调用：[兼容客户端](<../back/app/llm/clients/openai_compatible.py>)；提示词：[测试任务](<../back/app/llm/prompts/test_cases.py>)。
- [根启动文件](<server.py>)仅为旧命令兼容入口，业务实现不在根目录。当前数据层已适配 MySQL；HTTP 服务仍为 Python 标准库实现，并未迁移至 FastAPI。

## 建议第一次怎么用

先在首页选择一个知识，阅读知识正文与教学补充（正文为空时页面会明确提示并提供编辑链接），按需写个人笔记或标记疑问，再明确点击“今日已学习”。到“每日练习”查看建议，选择并保存当天清单；清单也可以明确保存为空。作答时先保存草稿，再提交并对照参考、解析和自查标准。旧项目教学T01草稿和本轮带 `study-20261202-2256` 标记的验证知识、题目、学习事件及提交均是部署验证数据，不是正式作业或参考答案。

以下是原工作台的自由练习流程（从导航进入“原工作台”）：

1. 在“场景训练”选登录密码边界，阅读需求，写一条 7 字符密码用例，明确响应和会话副作用。
2. 到“知识关联”阅读边界值、等价类与接口断言，写下易漏点。
3. 从工作台进入“本地资产管理”（`/assets.html`），维护知识、规范文档、条款、场景和用例，建立相关知识、条款与风险关联。
4. 在“AI 实验”用 Demo 模型 A 生成固定样例，再选模型 B，选择刚才的生成记录进行审查。
5. 到“证据记录”填写人工复核理由；在资产页查看运行快照，需要时明确点击“收录”将候选保存为独立用例。从侧栏可导出 JSON。
6. 配置真实模型后，用 Live 重复流程，逐条查验输出，不把 AI 互评当作正确性证明。

内置 seed 包含 12 个知识节点和 12 个原创练习场景，供学习和演示使用，不是专家金标准。旧浏览器验证留下的带 `[浏览器验证]` 标记记录和 Demo 运行，也不是正式作业或模型能力结果。

## 本地资产与编辑

资产页支持知识、规范文档、规范条款、测试场景、测试用例的列表、详情、新建、编辑、归档/恢复和修订历史。知识的基础正文、示例与易错点只在这一页编辑；选中知识后，同一页面下方还有独立的“教学补充”编辑区，用 `teaching_version` 单独保存，不回写基础正文。资产页支持 `/assets.html#<知识 ID>` 深链，知识学习页的“到本地资产管理编辑这条知识”会直接带着 ID 打开。知识可关联相关知识、前置知识、对照知识与条款；条款属于规范文档；场景可关联知识、条款和风险；用例可关联场景、知识、条款和同场景风险。笔记可关联知识、场景和用例，当前通过工作台新增。

每次创建或编辑资产会保存完整修订。编辑请求必须携带当前 `expected_version`，服务端检查版本后原子保存正文、关联与修订；版本过期返回 HTTP 409。资产页在冲突或网络失败时保留表单草稿：先复制需要保留的内容，再重新载入详情、合并修改并保存。切换资产或新建会替换当前表单。

归档把状态改为 `archived`，不物理删除资产或历史关联。列表默认只显示 `active`，勾选“显示归档资产”可查看并恢复。已有归档关联保留，新建关联不能指向已归档目标。移除场景风险会归档风险行，保留历史用例关联。

AI 生成候选只在明确收录后成为可编辑用例。收录保留原始运行来源与 Demo/Live 标记，之后编辑用例不会改写运行候选或快照。

## 实体存储与运行证据

MySQL 使用独立实体表和关联表，保留原有业务表名；seed 仅用于初始化，不是日常编辑的数据源。当前表定义见 [MySQL schema](<../back/app/db/migrations/mysql_schema.sql>)，Navicat 导入使用 [配套 SQL](<../back/tools/mysql_navicat.sql>)。原 [SQLite schema](<../back/app/db/migrations/schema.sql>) 和 [迁移入口](<../back/app/db/migrations/runner.py>) 保留用于显式路径的旧库工具和隔离回归。

| 数据 | 实体与关联表 |
| --- | --- |
| 知识与规范 | `knowledge_nodes`、`knowledge_relations`、`documents`、`clauses`、`knowledge_clause_links` |
| 场景 | `scenarios`、`scenario_knowledge_links`、`scenario_clause_links`、`scenario_risks`、`scenario_samples` |
| 用例 | `test_cases`、`case_knowledge_links`、`case_clause_links`、`case_risk_links` |
| 笔记 | `notes`、`note_knowledge_links`、`note_scenario_links`、`note_case_links` |
| 证据与修订 | `ai_runs`、`run_snapshots`、`human_reviews`、`asset_revisions` |
| 初始化记录 | `schema_migrations`、`seed_imports` |

新运行的 `snapshot_origin=captured`：在运行开始时采集场景、关联知识正文、条款及文档版本信息，并将实际输入、输入 SHA-256、提示版本、模型槽位/名称、时间、耗时、输出和状态保存在运行证据中。审查还保留被审查用例快照。资产后续修改或归档不会改变已保存的运行依据。人工复核采用追加历史，保留顺序和每次理由。

迁移来的旧运行标记为 `legacy_partial`：保留原有输入、输出与可取得的历史字段，缺失的场景、知识或条款快照为空，不拿当前资产补造过去依据。旧通用 `records` 表如存在，仅作只读历史留存。

JSON 导出包含实体、关联、运行快照、复核和修订数据，用于检查与留证；原始密钥和完整端点不导出。JSON 不是数据库恢复格式，离线恢复使用下述 CLI。

## 真实模型配置与边界

使用支持 `/chat/completions` 的兼容 API。BASE_URL 包含 API 前缀，例如 `https://your-provider.example/v1`，不要再包含 `/chat/completions`。PowerShell 示例：

```powershell
$env:AI_A_BASE_URL="https://your-provider.example/v1"
$env:AI_A_MODEL="your-model-name"
$env:AI_A_API_KEY="your-key"
$env:AI_B_BASE_URL="https://your-provider.example/v1"
$env:AI_B_MODEL="another-model-name"
$env:AI_B_API_KEY="your-key"
python -m back.app.api.server
```

需要在设置变量的同一终端重启服务。不会自动读取 `.env`。不要把密钥写进代码或提交仓库。**Live 会把所选场景、关联知识与规范条款正文，以及生成/审查所需的用例内容发送给你配置的供应商。** 本地保存不等于在线调用时仍留在本地；避免录入真实业务秘密或无权外发的资料。模型 A/B 可指向不同提供商，也可为同一模型不同配置。HTTPS 或本机 HTTP 可用；模型重定向被拒绝。

生成需返回包含 `title`、`precondition`、`steps`、`expected`、`risk` 字符串的 JSON 数组，审查返回文本。Live 未配置时明确拒绝，不回退 Demo；请求及解析失败保存 error 运行。

目前没有提供真实模型凭据，因此没有测得真实模型准确率，也没有声称真实供应商已连通。测试用 mock 验证输出解析和异常行为。Demo 是固定的粗略样例，部分步骤/断言有意保留待细化内容，不能充当标准答案。结构检查只看缺少预期、重复标题、自报风险标签，不能证明用例有效、已执行、答案正确或模型准确率。

当前采用表单式流程，尚无 Dify 式拖拽编排、自动裁判、统计排行榜、刷题评分/记忆卡调度、真实业务执行和沙箱。知识关联尚非可视化图数据库。没有物理删除、附件管理或浏览器数据库恢复功能。

## 离线备份与恢复

使用 [backup.py](<../back/tools/backup.py>)。**先停止应用及所有写入程序。** 两种操作都要求指定源与目标；目标数据库、同名 manifest 和 SQLite sidecar 必须不存在，工具拒绝覆盖。

```powershell
python -m back.tools.backup backup --source D:/ai_test/data/workbench.db --destination D:/ai_test/data/backups/workbench-20261202.db
python -m back.tools.backup restore --source D:/ai_test/data/backups/workbench-20261202.db --destination D:/ai_test/data/restored-workbench.db
```

相对路径按命令启动目录解析。备份生成数据库和 `<destination>.manifest.json`，须成对保管；manifest 记录 SHA-256、schema 版本和各表行数。恢复会检查清单、校验和、完整 schema、数据库完整性、外键和表行数，并写入新的目标。命令输出 JSON，失败返回非零退出码。

恢复不会自动切换应用使用的主库。要替换主库，先停止服务、另行保留当前库，再进行离线维护；不要覆盖运行中的数据库。备份工具识别当前 schema，不能直接把尚未迁移的旧库当作已验证的 schema v1 备份。同磁盘备份不能防磁盘损坏，可将完成的数据库与 manifest 一起复制到其他磁盘。

工具要求文件系统支持同目录硬链接。数据库与 manifest 是两个文件，manifest 是完成标记；进程或电源中断可能留下没有完成标记的孤立文件，不能将其当作完成备份。当前不承诺断电恢复或自动清理崩溃残留。

## 开发环境与验证

已安装环境记录（2026-12-02）：Windows、Python 3.13，Docker Desktop Linux 引擎 29.9.3 / WSL2。虚拟环境的开发依赖见 [requirements-dev.txt](<../back/requirements-dev.txt>)。当前应用仍使用标准库服务，安装 FastAPI/Uvicorn 不代表完成 FastAPI 迁移。

在项目目录运行测试，测试数据库使用临时目录：

```powershell
.\.venv\Scripts\python.exe -m pytest back/tests -q
```

统一学习本轮的测试与部署结果见 [统一学习验证记录](<unified-study-verification.md>)；更早的资产与工作台验收见 [历史验证记录](<verification.md>)。各阶段数字分别记录，不把历史基线当作当前最终结果。

新的隔离浏览器脚本为 [tests/e2e/assets-browser.cjs](tests/e2e/assets-browser.cjs)，其辅助服务 [tests/e2e/asset_browser_server.py](tests/e2e/asset_browser_server.py) 自动创建临时数据库、使用随机回环端口，并在退出时清理；无需先启动个人工作台服务。该脚本已通过隔离浏览器验证，覆盖资产编辑、关联、归档恢复、冲突/网络/服务端失败时保留草稿和原工作台流程；正式数据库迁移及最终独立审查也已完成，详见 [验证记录](docs/verification.md)。运行要求项目虚拟环境、Node.js、Playwright 与当前 Windows 默认安装路径的 Chrome：

```powershell
npm install --prefix .tools playwright
node tests/e2e/assets-browser.cjs
```

Chrome 安装位置不同需要调整脚本中的 `executablePath`。截图写入 `artifacts/`，浏览器工具仅用于开发验证，不是应用依赖。[基础浏览器脚本](<../tests/e2e/browser.cjs>)也已改为启动临时数据库与随机端口，不再默认写入个人服务。

当前本地资产设计见 [已批准设计](docs/superpowers/specs/2026-12-02-local-assets-design.md)。实现细节与分项证据见 [Task 2 报告](.superpowers/sdd/task-2-report.md)、[Task 3 报告](.superpowers/sdd/task-3-report.md)、[Task 4 报告](.superpowers/sdd/task-4-report.md)；最终结果由 [验证记录](docs/verification.md) 汇总。

## 2026-12-03：A 阶段完成，正式内容扩容待执行

A（知识扩容、题库扩容与待复习闭环）的源码实现和四项独立审查均已完成：内容、后端、映射/扩容、界面均为 PASS。当前源码课程目录包含16个知识点，题库为原6道题加10道新题；原 K01–K06 与 T01–T06 保留。新增主题涵盖等价类、幂等并发、权限隔离、接口断言、故障恢复、性能成本及 AI 测试相关内容。题目参考用于教学和人工自查，不是唯一正确答案。

每日练习新增“待复习”：按每题最新提交的当时自查标准显示尚未勾全的项，也纳入有草稿但从未提交的题。未勾全不表示答错，勾全也不证明答案正确或已经掌握。知识列表和详情可查看“关联题目 n · 我做过 m”，其中“我做过”按有提交记录统计。

**本轮正式 MySQL 内容扩容未执行。** 2026-12-02 的37表、6份教学补充与6道题的部署记录仍是正式库基线，另含用户及已标记验证新增内容，不能据源码16项声称正式库已部署16项。已升级库的后续操作入口是显式 `python -m back.tools.expand_study`，仅作为待执行运维说明：必须先停止所有写入、取得有效备份并完成恢复验证，再执行。该入口不改 DDL，在单事务中补缺失教学、链接与10道新题；重复执行新增数为0，保留既有正文、修订、题目、草稿、提交和学习记录。正常启动不自动扩容，不通过重跑旧升级入口扩容。

lead 的 A 全套回归记录为 **484 passed、6 skipped，58.88s，退出码0**；此后仅修正教学措辞，针对内容的35项测试再次通过（0.61s），没有把它记作再次全套回归。独立浏览器审查的 A 套件与原学习回归均 PASS，`pageErrors=[]`，390px 无溢出；详细证据与 MySQL 验证边界见 [A阶段验证追加记录](<unified-study-verification.md#2026-12-03a-阶段完成源码与隔离验证>)。B 的学习统计/导出源码与隔离验证 gate 已通过，见 [B阶段验证记录](<unified-study-verification.md#2026-12-03b-阶段完成源码与隔离验证>)；C 源码、独立审查与隔离集成已完成，正式部署及真实模型验证仍待执行，不能写成已全部正式上线。

## 2026-12-03：B 阶段学习记录与 JSON 导出

源码新增 `/progress.html`“学习记录”页面，可从知识学习和每日练习导航进入。页面通过 `GET /api/study/stats` 展示学习事实。2026-12-06 起口径改为三类分开：知识学习4项、答题练习5项、项目教学4项、活动节奏2项（活跃天数、连续学习天数），并给出今天小结、最近活动时间线与14天五列明细；三类不相加，跨类只统计天数。除“当前活跃知识/活跃知识中已学”仅统计当前活跃知识外，其余保留归档后的历史。已学是自己设置的状态，自查勾全不等于答案正确或已经掌握。

最近14天包含上海时区（`Asia/Shanghai`）的今天及前13天，按日期升序显示打卡和提交次数，无活动显示0；打卡使用保存的学习日期，提交使用带时区时间换算上海日期。历史总量包含窗口外记录。统计读取失败时显示错误与重试入口，不把失败显示为全0。

点击“下载 JSON”请求 `GET /api/study/export`（与统计接口一样不接受查询参数），成功解析并检查响应后下载 `study-records-YYYY-MM-DD.json`。导出内的统计与知识/教学、个人记录、打卡、题目/知识关联、草稿、提交、每日清单及课程映射来自同一读事务快照，包含归档项，保留外层 ID/版本、解析后的 `body` 和提交时题目/知识快照；页面先前显示的统计属于另一次请求，期间数据变化时可与下载内容不同。两个接口均只读，不新增学习事件、提交或数据库结构。该 JSON 用于阅读、核对和留证，不是数据库恢复格式。

入口源码为 [学习记录页](<../front/pages/progress.html>)、[页面交互](<../front/assets/js/progress.js>)、[统计与导出服务](<../back/app/services/study_progress.py>) 和 [学习路由](<../back/app/api/study_routes.py>)，静态白名单在 [HTTP 服务](<../back/app/api/server.py>)。详细口径见 [统一学习教程](<unified-study-tutorial.md#学习记录统计与个人导出b-阶段>)。B 源码与隔离验证 gate 已通过：lead 全套 **542 passed、6 skipped / 55.11s / exit 0**，服务独审53项与只读探针、页面独审8项 HTTP 及隔离浏览器均 PASS，见 [B阶段验证记录](<unified-study-verification.md#2026-12-03b-阶段完成源码与隔离验证>)。本轮未执行正式 MySQL 内容扩容或服务重启，也没有调用真实模型；真实 MySQL 读快照与内容扩容仍待验证，前述历史部署证据仍按原阶段理解。

## 2026-12-03：C 阶段固定生成与互审流程（源码与隔离集成完成）

从原工作台导航进入 `/workflow.html`“生成与互审”，选择已有测试场景、Demo/Live 和生成槽位 A/B，再点击“运行工作流”。固定顺序为生成候选 → 另一槽位审查该次生成 → 人工复核；不支持自由画布、自动循环重写或自动采纳。`POST /api/workflow/run` 仅接受 `scenario_id`、`mode`、`generator`，Live 在调用前预检两个槽位，缺配置拒绝执行，不回退 Demo。Demo 是固定样例，假 transport 仅用于确定性测试，都不证明真实模型准确率；不同槽位也不保证模型独立。

这是同步请求，等待期间禁用操作，只显示运行中，不模拟阶段完成。返回后按实际记录显示 `completed`、`generation_failed`、`generation_empty` 或 `review_failed`；生成失败/空用例不审查，审查失败保留已保存生成，审查前置失败可没有审查记录。两阶段分别保存上下文快照，若需求/条款/知识变化则警告输入基线不同，不改写旧快照。保存异常通过 `PersistenceError` 返回通用 HTTP 500，不冒充阶段成功或已保存。没有工作流台账或恰好一次保证；网络中断、500或刷新后先查看运行历史，再决定是否重跑，Live 重跑会再次调用。

对有效非空生成可选择“接受 / 拒绝 / 需要修改”，必须填写理由；保存失败保留结果和理由，成功显示服务器实际追加历史。模型意见和人工结论都不是正确性证明，结构检查也不证明用例已执行。使用步骤见 [C阶段教程](<unified-study-tutorial.md#固定生成与互审工作流c-阶段>)；源码入口为 [工作流页](<../front/pages/workflow.html>)、[交互脚本](<../front/assets/js/workflow.js>)、[固定流程服务](<../back/app/services/workflow.py>) 和 [工作台服务](<../back/app/services/workbench.py>)。

C 源码、服务/页面独立审查与隔离集成均已完成。lead 最终全套为 **593 passed、9 skipped / 66.80s / exit 0**，9项跳过包含新增3项 opt-in MySQL 与原6项，未计作通过；服务独审59项、4项既有回归及14组探针 PASS，页面独审隔离浏览器与独立探针 PASS，详见 [服务独审](<.superpowers/c/service-review.md>)、[页面独审](<.superpowers/c/web-review.md>) 与 [验证记录](<unified-study-verification.md>)。冻结版本包含 A 扩容锁序修复，其 [独审](<.superpowers/a/mysql-snapshot-review.md>) 为源码/离线28 passed、3 deselected，实际 MySQL 未运行。正式部署、MySQL 内容扩容/服务重启本轮未执行，真实双模型在线运行及准确率未验证；A/B 历史 gate 与部署边界不变。

## 2026-12-04：知识正文补齐与编辑入口收敛

知识学习页的「基础正文 / 基础示例 / 基础易错」原本对全部知识点为空，页面只显示内联编辑表单。原因是初始化映射新建节点时写的是占位串，而 12 个内置知识点由旧 seed 插入、正文本身为空串，真正的讲解文本只存在教学补充表里。本轮补齐内容并改掉入口：

- 内容：新增 [knowledge_assets.json](<../back/app/learning/knowledge_assets.json>) 与校验加载 [knowledge_assets.py](<../back/app/learning/knowledge_assets.py>)，16 个知识点都带正文、示例和易错点；既有空库用显式工具 [fill_knowledge_content.py](<../back/tools/fill_knowledge_content.py>) 补齐（默认 dry-run，`--apply` 才写，单事务 + 版本 CAS，只补空值或旧占位串，写修订记录）。
- 入口：知识详情页改为只读展示三块正文，空值会显示「尚未填写」并给出编辑链接；页内「基础知识编辑」表单和首页「新增知识」按钮移除，新增与编辑统一到 [本地资产管理](<../front/pages/assets.html>)，同一知识点下方另有独立的「教学补充」编辑区，支持 `/assets.html#<知识 ID>` 深链。
- 验证：`back/tests` **604 passed / 9 skipped / 90.17s / exit 0**；6 个浏览器脚本（study、assets、a、browser、progress、learning）全部 PASS，pageErrors=[]，390px 无横向溢出。隔离预览库先备份到 `data/preview/backups/pre-content-20261204-155143.db` 再填充，16 个知识点由修订 1 升到修订 2。正式 MySQL 填充与正式服务重启未执行，详见[统一学习验证记录](<unified-study-verification.md>)。

## 2026-12-04：学习首页、练习回顾与重新练习

项目教学页的「学习首页」原来只是页内 hash（`#home`），从教程或其它页面点过来并没有真正可到达的首页。本轮补了一个独立的学习首页，并把已完成任务的后续动作补上：

- 新增学习首页 [home.html](<../front/pages/home.html>)（`/home.html`）：继续学习入口、四项统计（项目进度、知识学习、练习提交、今日打卡）、今日清单、六阶段项目路线、最近活动（合并项目提交与练习提交）、四个快速入口。数据来自 `GET /api/learning`、`GET /api/study`、`GET /api/practice` 三个现有只读接口，没有新增后端接口。交互与样式见 [home.js](<../front/assets/js/home.js>)、[home.css](<../front/assets/css/home.css>)。
- 全站导航的「学习首页」统一指向 `/home.html`（知识学习、每日练习、学习记录、资产管理、项目教学、使用教程、工作流、原工作台八个页面）；`/` 仍是原工作台首页，避免打断既有入口和验证脚本。
- 项目任务状态没有改语义：仍是未开始/练习中/已完成，完成仍要求填完必填练习、勾完步骤并显式完成自查。已完成任务在任务页顶部新增「练习回顾」和「重新练习」：回顾是新路由 `#review/<任务 ID>`，只读显示当时的作答、步骤勾选、提交历史与自查标准，参考思路保持折叠；重新练习会二次确认，清空当前草稿与勾选并退回练习中，已经提交的历史记录保留。
- 回归：`back/tests` **620 passed / 9 skipped**（新增 [test_home_page.py](<../back/tests/test_home_page.py>) 6 项契约：静态白名单、首页接线、八页导航、回顾/重启路由、完成态只读、HTTP 取回）；浏览器脚本 [home-browser.cjs](<../tests/e2e/home-browser.cjs>) 用临时库与随机端口验证统计、今日清单、路线、最近活动、回顾只读、重启后状态与历史、390px 布局，`pageErrors=[]`。其余八个浏览器脚本（study、assets、a、browser、progress、learning、notice、workflow）全部 PASS。
- 已完成自查的任务页现在是只读的：步骤勾选、练习输入、保存/提交/完成自查、推迟日期与“重新载入最新记录”全部移除，只留一句“本页只读 · 需要改动请用上方「重新练习」”。回看走「练习回顾」，要改动必须点「重新练习」并在弹窗里确认，确认后清空当前草稿与勾选、退回练习中，已提交的历史快照保留。
- 未执行：正式 MySQL、正式服务重启、真实模型调用。

## 2026-12-05：练习推荐分区、范围保持与练习过程记录

两个反馈一起解决：调完当天清单后「建议练习」还是空的；手动选了复习范围，返回上一级就丢。顺带把用户要的「练习过程记录」补上。

- 练习首页拆成三块：[practice.js](<../front/assets/js/practice.js>) 的「今日计划」（逐题显示已完成/已提交/草稿/未开始，保留「允许全部取消」）、「建议练习」（每题标出来自清单、手动范围、今日已学、待复习还是热身，并列出关联知识点）、「推荐范围」（今日已学 / 全部已发布 / 手动选择）。范围只存在浏览器本地（`localStorage` 的 `practice.scope.v1`），不写进 URL，所以刷新、返回列表、从别的页面回来都保持原样。
- 推荐池扩大：当天清单里的题、手动范围命中的题、已提交但没完成自查的题，最后再补几道热身题兜底；「全部已发布」走新增的 `GET /api/practice?scope=all`。后端 `bootstrap()` 增加 `scope`、`plan_questions`、`recommendations` 三个字段，[practice.py](<../back/app/services/practice.py>) 里 `_recommended` 负责排序与来源标记。
- 清单自动补位：某道清单题完成自查后，如果当天还有别的可练题，就在原位置换成一道（优先同一知识点），清单版本 +1；没有替代题时保持原样，不会把清单清空。
- 练习过程记录：新表 `practice_journals`（学习扩展从 v1 升到 v2，走既有的显式升级，只建表不动数据），`GET/POST /api/practice/questions/<id>/journal`，带版本 CAS 和 4000 字上限。答题页多一个「练习过程记录」区，用 `F` 键可直接跳进去，保存后刷新、返回列表再进来都还在；它只属于你自己，不参与评分、提示和推荐，也不会出现在提交快照里。
- 导出随之上到 `format_version: 2`，多一个 `journals` 字段；[progress.js](<../front/assets/js/progress.js>) 的格式校验同步接受 v2。
- 验证：`back/tests` **645 passed / 9 skipped / 71.78s / exit 0**（新增 [test_practice_journal.py](<../back/tests/test_practice_journal.py>) 13 项与 [test_practice_recommend.py](<../back/tests/test_practice_recommend.py>) 9 项）；九个浏览器脚本（study、assets、a、browser、progress、learning、home、notice、workflow）全部 PASS，`pageErrors=[]`，390px 无横向溢出。隔离预览库先备份到 `data/preview/backups/pre-journal-20261205-1500.db` 再升级。正式 MySQL 与正式服务重启未执行，详见[统一学习验证记录](<unified-study-verification.md>)。

## 2026-12-05：全站可用性排查

按"哪里不像人用的"逐页排查了一轮，改的都是使用中真会卡住的地方：

- 九页导航统一成同一份九项、顺序一致、当前页高亮；[工作台](<../front/pages/index.html>) 侧栏拆成"主导航 + 工作台面板"。同一个页面不再有三种叫法。
- 手机（390px）导航改成单行横向滚动，头部高度从约 190px 降到约 147px，不再吃掉首屏五分之一。
- 时间统一显示为 `2026-12-04 19:56`，不再直接印 ISO 字符串；`not_started`/`published` 这类英文枚举换成"未开始""已发布"。
- 服务端英文报错（如 `answer must be non-empty text`）经 [messages.py](<../back/app/api/messages.py>) 映射成中文可操作提示，HTTP 400/409 都已接入。
- 提交内容与上一次完全相同时先确认；资产编辑区有未保存修改时切换/离开会确认；归档资产也先确认。
- 知识搜索忽略大小写与首尾空格、可搜 ID，显示 `2 / 16` 计数并可一键"清除筛选"。
- 四个页面补上跳转链接；hash 切页后回到页首并把焦点放到新视图标题；详情页标题改为"边界值分析 · 知识学习 · 学习工作台"。
- 首页去掉了重复的 h1；答题页末尾新增"继续下一题"，不用每题都回首页。

验证：`back/tests` **668 passed / 9 skipped**，九个浏览器脚本全部通过，`pageErrors=[]`；约定固化在 [test_navigation_contract.py](<../back/tests/test_navigation_contract.py>)。详见[统一学习验证记录](<unified-study-verification.md>)。

## 2026-12-06：AI 用例生成与双模型互审

新增 `/eval.html`「AI 评测」页与 `/api/eval/*` 接口：选场景/模块/项目 → 一个模型生成用例 → 另一个模型逐条按六维（可执行、可验证、覆盖、独立、清晰、可追溯）打分并指出缺陷 → 汇总分歧 → 对「需要人工看」的用例给出改写建议 → 人工点「采纳」才写进用例库，同时补写一条 `ai_runs` + `run_snapshots` 作为来源。

模型在 `data/models.json` 里按槽位配置（`api_key` 或 `api_key_env`），代码不写死厂商；`/api/eval/models` 只返回 `has_key`，从不返回密钥。评分只代表评审模型的判断，打分不执行用例，所以没有准确率或通过率；执行器的结果只覆盖你手填的请求。设计与取舍见 [docs/ai-case-eval.md](docs/ai-case-eval.md)。

安装评测扩展：`.venv/Scripts/python.exe -m back.tools.upgrade_eval --database <库路径>`。

同一页还有三件事：

- **双向互审**：A 生成 → B 评审，再 B 生成 → A 评审，两次结果并排给出均分、六维与 A−B 差值，并说明差值不是模型排名。
- **用例执行器**：给用例填请求（方法、路径、期望状态码、`a.b=值` 形式的 JSON 断言）后真的发出去，结果分「通过 / 失败 / 未执行 / 出错」，没有填断言记为未执行、不算通过，执行历史按批次留存（`eval_executions` 表）。
- **单条记录的报告**：打开一条运行记录，导出这一条的 Markdown 报告（记录 ID、模型、用例数、均分、建议数），开头就写明均分不是准确率。

评测扩展现在是 schema v2（新增 `eval_executions`），升级命令同上；已有 v1 库会原地增量升级，不重建表。

### 2026-12-07：真实调用「花了钱却没有结果」的修复

两个缺陷叠加，才会出现「官网有费用记录、页面上没有结果」：

- **推理过程吃光 `max_tokens`**：开启思考时 `reasoning_content` 占满预算，正文为空、`finish_reason=length`。槽位现在支持 `"thinking": "disabled"`，开启时也可配 `reasoning_effort`；按官方说明思考模式不支持 `temperature`，所以开启时不再发送该字段。本机两个槽位已改为关闭思考——同一批用例实测从 30–40 秒、5800–8000 token 降到 6–12 秒、约 1400 token，解析结果不变。
- **评审分数类型过严**：真实模型常返回 `"2"` 而不是 `2`，旧校验直接判非法并让整份评审作废。现在接受 `3` / `"3"` / `3.0`（仍限 0–5），越界或重复的用例索引跳过而不是整批判废，漏评时明确报出缺哪几条，解析失败自动重试一次。

新增 `GET /api/eval/models/<槽位>/ping` 与页面上的「测试连通性」按钮：几秒内逐个验证生成模型和评审槽位能不能返回正文，先确认配置再花调用费。它只证明连通，不代表评分质量。

### 2026-12-07：评分细则 v4 —— 模型不再自己给分

v3 把分档拉成 0–5 后，用户仍然觉得不对：页面上「综合 5/5」，但在他眼里这批判语只值 2 分。查下去是两个问题叠加：

- **让模型给自己同类打印象分**：换到 0–5 后，宽容的评审把整批推到 5.0 附近，跟旧版「全是 2/2」是同一个病。
- **旧记录被换算成 x/5**：0–2 细则时代的历史记录在页面上显示成「2/5」，看起来像不及格，实际是满分。

v4 的做法：

- **模型只列缺口，不给分**。评审逐条核对 17 个检查项（前置数据、步骤可照做、测试数据、结果可采集、证据出处、副作用、规则对应、异常路径、不重复、独立性、单一意图、标题、歧义、trace、风险），把没做到的列成 `gaps`，服务端按权重算分。
- **机器核对可以推翻模型**（`back/app/services/case_checks.py`）：预期只写「成功」判缺、标题写「边界」但预期没有拒绝结果判半分、没有清理动作扣独立性、风险只写名词判半分、同批相似度 ≥0.85 判重复。合并规则是「只会更严，不会更宽」，所以「模型没列缺口」不再等于满分。
- **综合分 = 0.6 × 均值 + 0.4 × 最弱一维**，一个维度塌了就不能靠其它维度平均掉；半分只记 0.3 权重，因为缺一个具体账号这条用例就已经不能跑。
- **旧记录按原尺子显示**：没有 `rubric` 字段的历史记录显示 `x/2`、柱状图按 2 分制画，并提示不能与新记录比较。
- **分数挤在一起时明说**：`spread < 0.3` 时页面写「不要据此排名」；均分 ≥4.8 时提示先核对扣分点。

真实模型实测（同一场景 6 条用例）：

| 版本 | flash → pro | pro → flash |
| --- | --- | --- |
| 0–2 旧细则 | 全 2/2（8 次都一样） | — |
| v3 印象分 | 均分 4.32 | 均分 3.8 |
| **v4 检查表** | **均分 3.81，分数 3.5–4.06** | **均分 3.87，分数 3.5–4.06** |

v4 下没有任何一条到 5.0，每条被列出 3–8 个「补上就能用」的缺口。单测覆盖在 `back/tests/test_case_checks.py`（13 项）、`back/tests/test_llm_slots.py`、`back/tests/test_eval_workflow.py`。

### 2026-12-07：评分细则 v3（已被 v4 取代）

用户反馈：flash 生成、pro 评审时每条用例的分数和均分完全一样，反过来就不会。查库确认不是 bug：pro 作评审时 8 次运行、每条用例都是 `[2,2,2,2,2,2]`。三档制里「2 = 完整可直接使用」，宽容的模型会把整批打到顶格，分数就失去了区分能力。

改成 v3：

- 每条维度 **0–5 六档**，4 分及以上**必须引用用例原文举证**，未举证的服务端自动降到 3 分并标 `clamped`。
- verdict 由分数推导，不再采信模型自报（有 blocker 缺陷仍直接 `reject`）。
- 评审必须给出**同批排名** `rank`（不重复、不并列），**综合分 = 细则分 × 0.6 + 排名分 × 0.4**。绝对分会饱和，名次不会——一批 6 条用例的名次分固定铺开成 5.0 / 4.4 / 3.8 / 3.2 / 2.6 / 2.0。
- 某个评审给每条都打同一个总分时，`flat_judges` 会记下它，页面与报告都写明「这次评分没有区分度」，不让人误读均分。
- 页面显示「综合 N/5」与「评审排名 第 k 位」，逐维柱状图按 5 分制绘制，两位评审差 ≥2 分的维度标出来。

真实模型实测（同一场景 6 条用例）：flash 生成 → pro 评审，6 个不同分数、均分 4.32；pro 生成 → flash 评审，6 个不同分数、均分 3.8。改造前是 8 次运行全部同分。排名与混合分的逻辑有单元测试覆盖（`back/tests/test_llm_slots.py`、`back/tests/test_eval_workflow.py`）：同分用例靠名次拉开、排名不完整或重复时整体丢弃而不是信任、verdict 由混合分推导而非模型自报。

同时修掉一个自己埋的坑：JSON 示例里举证字段的键名曾写成「executable 的举证」，解析器按 `executable` 取值，于是所有高分都被判成「没举证」并降到 3 分，又变成全同分；现在键名与解析都对得上，并且容忍模型回显带标签的键。

## 2026-12-07：手动执行记录（学习扩展到 v3）

有了用例、有了对照，还差最后一环：**真的跑一遍并记下结果**。资产页选中一条用例后，下方多出「执行记录」：

- 每条记录只填四样东西：结果（通过 / 失败 / 阻塞）、执行日期、实际结果、证据。环境可选。
- 记录保存后显示「共 N 次 · 通过 a · 失败 b · 阻塞 c」，并按日期倒序排出每一次的实际结果与证据。
- 没有证据时页面会提示「这个结论以后无法复查」，但不会阻止保存。
- 执行记录**不改用例、不改版本、不参与 AI 评审的分数**。它只是一份自己的台账。

存储用学习扩展的第 3 个表 `case_executions`；老的 v1 / v2 库用 `python -m back.tools.upgrade_study`（MySQL）或首次启动时的自动升级（SQLite）补齐，旧数据不动。

接口：`GET /api/cases/<用例 ID>/executions` 读，`POST` 同路径写（201）。

## 2026-12-07：入口收敛与对照练习

导航收回到 6 项（学习首页 / 知识学习 / 练习与对照 / 项目教学 / 资产管理 / 学习记录），旧工作台 `index.html`、`workbench.html`、`workflow.html` 已删除并 302 跳转，避免与资产页、AI 评测页重复。

新增 [对照练习](/compare.html)：先写自己的用例，再让模型对同一个场景写一批，页面按检查项说明「只有 AI 覆盖的」「只有你覆盖的」「双方都缺的」，并给出六维分数。分数由代码按检查项算，不是模型自评；对照不会改动你的用例，需要的话可以点「存进资产库」。

## 2026-12-07：答题草稿不再自动填充，用例设计带上场景需求

- 开放题保存过草稿时，页面先把文本框留空并提示「接着改这份草稿 / 清空重写」，避免旧答案被当成新答案。
- 选择题页显示它对应的场景与项目；「去写一条用例」会带上知识点，对照练习自动选中关联场景。
- 对照练习与用例表单都会显示所选场景的需求原文与常见风险，写用例时有依据。

## 2026-12-07：答题练习改成客观小题（自动判分 + 讲评）

原来答题练习只有开放题：写一段答案、自己勾自查项，系统从不说对错。它逼你写完整判断，但也会让「练了很多题」和「其实没学会」看起来一样。现在题目分两类：

- **客观题**（判断题 `judge`、单选题 `choice`、多选题 `pick`）：选项 + 「判定」按钮，服务端按题目里保存的答案键比对，立即给对错。
- **开放题** `open`：保持原样，文本框 + 自查勾选，自己对照参考答案。

判分只做一件事，也只承诺一件事：**你选的和我写下的答案键是否一致**。所以答错时页面会同时给出正确答案、为什么这么判、以及一条「去给这个知识点写一条用例」的入口，直接跳到对照练习——真正的能力检验在那里，不在这道小题上。想重来可以点「再答一次」；每次判定都写进草稿与提交快照，历史里能看到「已答对 / 已答错」。

内置题库 `back/app/learning/question_bank.json`：28 条（判断 11、单选 13、多选 4），覆盖全部 16 个知识节点。导入：

```bash
python -m back.tools.seed_question_bank --database data/preview/study-preview.db
```

题库现在 **62 道**，按归属分成三块：

| 归属 | 题目 | 挂在哪个字段 |
| --- | --- | --- |
| 知识点 | 28 道，覆盖 K01–K12 与四个 study-order-* 节点 | `knowledge_ids` |
| 场景 | 24 道，S01–S12 每个场景 2 道 | `scenario_ids` |
| 项目 | 10 道，T01–T06（教学小店 R1–R6） | `task_ids` |

题面和答案键都用仓库里已有的需求原文写，不引入外部规则；答错页会显示这道题属于哪个场景 / 哪个项目，方便顺着线索去对照练习。

`--update` 是给「不定期改题库」用的：按 id 比较内容，新增插入、内容变了按当前版本更新、内容没变连版本号都不动、不加 `--update` 时已存在的题一律跳过（不会覆盖你手动改过的答案键）。

```bash
python -m back.tools.seed_question_bank --database data/preview/study-preview.db --update
```

正式 MySQL 用同样的命令，只是不传 `--database`（读 `MYSQL_*` 环境变量）；导入前先 `python -m back.tools.upgrade_study` 把学习扩展补到 v3。加 `--dry-run` 只打印不写库。

接口是 `POST /api/practice/questions/<id>/grade`，请求体只能是 `{expected_version, selection}`；开放题调用它会被拒绝。判对时这道题在建议池里按「已完成」处理，当天清单会自动补位——所以做题和清单是同一套状态，不是两套。
