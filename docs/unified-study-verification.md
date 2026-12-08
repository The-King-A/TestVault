# 统一知识学习与每日练习：验证与部署记录

日期：2026-12-02。本记录区分 author、独立 reviewer 与 lead 的证据；本轮文档编辑仅读取文件，没有操作数据库、环境、服务或测试。

## 当前部署状态

**统一学习已正式部署。** 根入口 http://127.0.0.1:8765 为知识学习，http://127.0.0.1:8765/practice.html 为每日练习；http://127.0.0.1:8765/learning.html 保留原项目教学，http://127.0.0.1:8765/workbench.html 保留原工作台。正式 MySQL 显式升级后为37张表，原27张表的既有行与结构保留。

| 关卡 | 已有证据与边界 |
| --- | --- |
| 产品集成 | [最终集成审查](<../.superpowers/study/final-review.md>) 的产品源码结论 PASS；Task4 v3 已关闭五项 Important，lead 隔离浏览器 PASS。该审查当时仍暂缓部署，后续正式操作以本记录的实际回执为准。 |
| CHECK 兼容修复 | 独立审查 PASS；lead 真实 UUID 隔离库复核5 passed / 11.15s，后续 fresh UUID 复核5 passed / 8.82s。另一次瞬时 metadata 查询失败仍未解释，详见下文。 |
| 恢复元数据比较 | [最终离线审查](<../.superpowers/study/metadata-final-review.md>) PASS，24项离线测试通过，覆盖真实换行与 SQL 字符串边界；不单凭工具测试声称恢复成功。 |
| 正式备份与恢复 | [2230备份目录](<../data/study-backup-20261202-2230/>) 已导入保留的自有 UUID 隔离库；[2244接受回执](<../data/study-restore-verified-2244.json>) 确认27表完整列元数据相等、全行与触发器精确相等、其余 DDL 相等、源库对两个基线均未变。 |
| 显式升级 | 首次在 DDL 前因 K01 用户编辑摘要不匹配而拒绝，随后只读核对27表均未变。经独立审查的精确 K01 白名单修复、137项核心测试通过后，第二次 upgrade-live 成功。 |
| 初始化与保留 | 37表；六份教学补充、六道题、14条题目知识关联、四份带来源知识及初始修订。原27表既有行与结构保留；[升级后完整清单](<../data/study-post-upgrade-inspect.json>) 留证。 |
| 运行取证工具 | 初始预期六条关联的辅助工具断言已更正为从目录派生的14条，离线6项通过；它是取证预期错误，不是缺少八条业务关联。 |
| 有限正式写入 | [2256运行证据](<../data/study-runtime-2256/>) 记录四次带标记的 POST：知识、题目、显式学习事件、提交，均已接受。2253尝试只留下空目录，没有 POST。 |
| 实际重启 | lead 停止 managed job `bash-dfd18e730de14b13`，启动 `bash-fbff3bc4a8204911`；[2257重启回执](<../data/study-restart-verified-2257.json>) PASS，同一 ID、SQL/HTTP 深度完整内容与不可变参考相等，并完成全部37表不变核对。工具只读验证与实际进程操作分别执行。 |
| 全量回归 | 最终 lead 完整套件 **444 passed、6 skipped，45.49s**，退出码0。真实 UUID MySQL 定向5项通过及正式库重启核对另有独立证据；六项 opt-in 跳过没有计作通过。 |

## 恢复验证的失败、修复与接受依据

首次2230备份实际执行已完成 dump/import/trigger 阶段，但严格 SHOW CREATE 比较失败。保留的隔离库为 `ai_test_mysql_test_cf4da3cf39bd4080b06e523d23f05236`，临时账户已按清理记录移除。只读诊断发现27表的差异仅为渲染时显式增加列级 `CHARACTER SET utf8mb4`；行与触发器相同，源库相对备份与初始基线均未改变。

早期比较器的 regex 存在多行 SQL 字面量归一化漏洞。2238回执即使退出码为0，**也不被接受，已由2244回执替代**。修复后的扫描器只在引号、注释与嵌套之外的顶层列定义开头应用元数据证明为冗余的字符集调整；独立审查24项离线测试通过。最终2244实际只读验证确认完整列元数据（除库名）、全行、四个触发器及其余 DDL 一致，接受状态为 `restoration-tested-metadata-equivalent`。恢复库继续保留，未执行清理删除。此结论是受限且有元数据依据的等价比较，不是声称原始 SHOW CREATE 字符串字节相同。

## 正式升级中的 K01 冲突

第一次 upgrade-live 在任何 DDL 之前拒绝已有 K01 的用户编辑摘要，原27表只读核对全部不变。实际摘要为“识别有效与无效边界，覆盖边界本身及相邻值，并写明预期，以尽量少的测试用例覆盖全面的测试场景”。修复采用独立审查过的精确 K01 白名单，保留该内容及修订，没有放宽为任意摘要匹配或覆盖用户数据。137项核心测试通过后第二次升级成功。

初始化的14条关联来自课程目录，不能用“每题仅一个知识”的六条假设进行验收。辅助工具纠正该预期后6项离线测试通过。正式写入取证另以 `study-20261202-2256` 标记，四次 POST 的意图、响应与接受结果均保存在2256目录；2253空目录不构成写入证据。

## CHECK 修复与仍未解释的瞬时失败

[Task1独立审查](<../.superpowers/study/task1-review.md>) 与 [真实 MySQL补充报告](<../.superpowers/study/task1-check-live-addendum.md>) 记录了 MySQL 8.0.37 enforced CHECK 元数据兼容问题。修复识别真实元数据中转义的引号分隔符，仍精确检查状态字符串、完整谓词和 enforced 状态。修复前 lead 真实隔离运行1 passed、4 errors，8.64s，错误为 `Study extension enforced checks incompatible`；修复审查通过后 lead 复核5 passed / 11.15s。

另一次 author 修复后运行曾为1 failed、4 passed，10.85s：保存题目时 metadata fingerprint 查询抛出 `RuntimeError('MySQL database operation failed')`。之后两个 fresh UUID 运行分别5 passed / 10.30s、5 passed / 10.32s，数值诊断未复现；后续 lead 也有5 passed / 8.82s。**该瞬时失败的根因仍未确定，没有证据证明已修复。** CHECK 修复没有修改 fingerprint 算法或连接层；后续绿色运行和部署成功不能抹除这次失败，也不证明不会再次发生。

## 审查与使用边界

Task4 早期独立审查发现跨面板草稿丢失、练习缓存过期、历史导航绕过草稿保护、新建题目后刷新失败导致重复风险、未更新服务端权威日期五项 Important；v3 均已关闭。lead 浏览器 PASS，独立集成审查另以真实 Chrome 核对标记、新章节和取消导航时的输入保留，产品集成 PASS。旧 root 断言曾造成1 failed、435 passed、6 skipped（47.65s）；这是较早阶段结果，随后完整套件为436 passed、6 skipped（45.08s），最终完整运行是444 passed、6 skipped（45.49s），退出码0。

[运行取证工具审查](<../.superpowers/study/runtime-helper-review.md>) 最初为 Spec PASS / Quality PASS，lead 离线6项通过（0.332s）；后续目录关联预期修正另有6项通过。工具比较包含 invisible columns 和重复行的全量库存，重启读模式核对原 ID、提交、参考与知识快照。实际备份、DDL、HTTP 写入和进程重启均由 lead 执行，不将 mock/SQLite 工具测试代替这些正式操作。

用户流程见 [统一学习教程](<unified-study-tutorial.md>)，源码职责见 [源码导览](<code-map.md>)。学习事件、提交和自查是学习记录，不声明真实业务执行、自动判分、掌握程度或模型准确率。旧项目教学上线证据见 [历史教学验证记录](<learning-verification.md>)。

## 2026-12-03：A 阶段完成（源码与隔离验证）

本节追加 A（知识扩容、题库扩容、待复习闭环）的结果，保留以上2026-12-02部署历史。依据 [A规格](<../.superpowers/a/spec.md>) 与 [执行进度](<../.superpowers/a/progress.md>)，A 实现及独立审查已完成；本节为A完成时记录，B、C后续结果见下节。本次文档编辑仅读取材料并修改四份文档，没有操作数据库、环境、服务、测试或 Git。

**源码与正式库状态分开记录：** 当前源码课程目录为16个知识点；题库为原6道题加 L01–L10 共10道新题。正式 MySQL 的本轮内容扩容未执行，其基线仍为2026-12-02部署的37表、6份教学补充、6道题（另含用户及标记验证新增内容）。源码16项与隔离 SQLite 成功不能证明正式库已有16项，也不能替代真实 MySQL 扩容、锁与回滚验证。

| 项目 | 证据与结论 |
| --- | --- |
| 内容独立审查 | [内容审查](<../.superpowers/a/content-review.md>) **PASS**；原6项 Important 及后续复核问题均已修正。新内容区分教学前提、待澄清条件、允许审计与业务副作用，超时不直接推断未执行，归因只作固定条件下的对比；无自动正确性/掌握度承诺。详见 [内容报告](<../.superpowers/a/content-report.md>)。 |
| 后端独立审查 | [后端审查](<../.superpowers/a/backend-review.md>) **PASS**，独立执行 **39 passed / 3.76s / exit 0**。`GET /api/practice/mistakes` 从最新提交快照与从未提交草稿派生，bootstrap 增加 `knowledge_questions` 和 `my_status`，保持既有字段语义；GET 不播种、不写库。 |
| 映射/扩容独立审查 | [映射审查](<../.superpowers/a/mapping-review.md>) **PASS**，独立套件合计 **99 passed、4项 live MySQL 用例主动 deselected**，附加保留/回滚/身份冲突探针 PASS。作者 [映射报告](<../.superpowers/a/mapping-report.md>) 另记 **99 passed、4 skipped / 3.26s**。两者分别记录，不把 deselected 或 skipped 计作通过。 |
| 界面独立审查 | [界面审查](<../.superpowers/a/ui-review.md>) **PASS**。独立 `a-browser` 在临时端口 **16532** 通过，`pageErrors=[]`；原 `study-browser` 在临时端口 **16608** 通过，`pageErrors=[]`，**390px 无溢出**。覆盖草稿/提交刷新、关联题目、输入保护、局部500失败及编码链接；部分安全字符场景使用拦截响应，不能当成真实 MySQL 证据。 |
| lead 全套与后续针对验证 | [执行进度](<../.superpowers/a/progress.md>) 记录完整后端套件 **484 passed、6 skipped / 58.88s / exit 0**，job `bash-8d92f6d16797480b`。全套之后仅有教学措辞修正，[内容报告最终记录](<../.superpowers/a/content-report.md>) 为 **35 passed / 0.61s**；没有声称最终措辞之后再次跑过全套。 |

“待复习”表示每题最新提交尚未勾全当时的自查项，或有草稿却从未提交。自查项计数依据提交时的题目快照；后续题目标准修改不改写旧计数，后存草稿不取代最新提交。“未勾全”不意味着答错，“勾全”不证明答案正确或掌握；知识页“我做过”统计提交记录，不把草稿算作完成。

扩容使用 [显式内容入口](<../back/tools/expand_study.py>)，不重跑旧 DDL 升级入口。临时 SQLite 证据确认单事务、无 CREATE/ALTER/DROP；旧6项基线增加10份教学、10条链接、10道新题，原资产正文、修订、用户教学、题目、草稿、提交、学习记录和 ledger 保留；重复新增计数为 **0/0/0**。身份/映射冲突在写前拒绝，末尾插入失败回滚此前新增内容。真实 MySQL 锁和回滚尚无本轮实验验证。

以下仅为**待执行运维命令**，本次未运行。前提是停止应用及所有其他写入、取得有效备份并完成恢复验证，随后由操作者对已升级库使用既有进程配置显式执行：

```powershell
.\.venv\Scripts\python.exe -m back.tools.expand_study
```

入口不读取 `.env`，不接受密码参数、不输出连接配置；正常启动不执行内容扩容。2026-12-02的恢复与重启回执只证明当时部署，不代替本轮停写、备份恢复验证和扩容后正式核对。

## 2026-12-03：B 阶段完成（源码与隔离验证）

学习记录页 `/progress.html` 与 `GET /api/study/stats`、`GET /api/study/export` 已完成。行为指标与上海时区近14天表格派生自既有记录，导出内统计和明细使用同一读事务。自查勾全不是正确率，个人已学状态不是掌握度；JSON用于核对留证，不是数据库恢复格式。统计口径已于 2026-12-06 扩为三类分开（见下文对应小节）。

- [服务独审](<../.superpowers/b/service-review.md>) PASS：53 passed / 2.38s，并通过只读全行导出探针，核对ID、版本、归档历史、不可变提交快照、时间边界及读前读后行一致。作者针对回归128 passed / 5.83s。
- [页面独审](<../.superpowers/b/web-review.md>) PASS：8 HTTP passed / 3.98s，隔离浏览器端口21432 PASS，pageErrors=[]。实际下载JSON解析与接口明细比较、失败不创建Blob、成功释放URL、错误重试和390px布局通过。
- lead 全套初次541 passed、6 skipped、1 failed：旧静态白名单断言漏列新页面。补齐固定名单后完整重跑 **542 passed、6 skipped / 55.11s / exit 0**（job bash-ad418e3d341f4886）。原学习/练习浏览器回归端口36762 PASS，pageErrors=[]；日志中的500/409是该脚本主动注入的故障场景。

这些结果仅来自显式临时SQLite与随机端口，没有操作正式MySQL、读取真实模型配置、调用付费模型或重启正式应用。本轮真实MySQL读快照及内容扩容仍未验证；[扩容操作规划](<../.superpowers/a/expansion-operations-plan.md>) 列出37表备份恢复适配、完整差异核对及真实MySQL扩容/回滚/并发试验要求。C双模型互审在B通过后实施，最终源码与隔离验收结果见下一节。

## 2026-12-03：C 阶段及最终集成完成（源码与隔离验证）

固定工作流为场景→生成槽位→对侧槽位审查→人工复核，页面 `/workflow.html`，接口 `POST /api/workflow/run`。保留独立生成/审查运行、目标ID、上下文快照及人工理由；不建立通用DAG引擎，不自动采纳用例。同步请求等待实际响应，不用计时器伪造阶段完成。模型同意不等于正确，不同槽位不保证独立，人工复核也非绝对真值。

- [服务独审](<../.superpowers/c/service-review.md>) PASS：59 passed / 11.60s，另4项旧契约回归 passed / 1.25s；14组独立探针PASS，包含两阶段保存失败的原子回滚、`PersistenceError(Exception)`边界、异常秘密哨兵不进入响应/保存/导出、上下文变更及无自动采纳。生成已保存但审查失败时保留生成；存储失败返回通用500，不伪装为模型审查失败。
- [页面独审](<../.superpowers/c/web-review.md>) PASS：隔离浏览器端口52494与额外独立探针3892均exit0，pageErrors=[]。覆盖实际Demo持久化、A→B及B→A目标关联、3类人工决定与理由、待响应禁重复、不确定网络结果先查历史、失败保留、XSS与390px布局。
- lead最终完整后端套件：**593 passed、9 skipped / 66.80s / exit0**，job `bash-292e0effd45f4c10`。跳过项没有计作通过；新增3项真实MySQL扩容测试未启用。原工作台浏览器完整回归PASS（手工用例、笔记、Demo生成、交叉审查、人工复核、导出），pageErrors=[]，临时目录清理成功；A浏览器端口25954亦PASS。
- A工具后续独审发现MySQL REPEATABLE READ下普通ledger SELECT先于序列化锁会建立旧快照。已将ledger `FOR UPDATE`移到BEGIN后、扩展验证之前，再按顺序锁资产与链接。[锁序复审](<../.superpowers/a/mysql-snapshot-review.md>) 源码与确定性离线验证PASS：28 passed、3项真实MySQL用例deselected。旧实现HIGH风险保留在报告，不因修复隐藏；实际InnoDB并发尚未实验验证。

以上最终套件在冻结实现上执行，仅使用显式临时SQLite、随机回环端口和Demo/假传输。未读取实际模型凭据、调用真实模型、连接正式MySQL、扩容正式内容或重启正式应用。接口不保证幂等或恰好一次；响应丢失/持久化结果不确定时先核对运行历史，不盲目自动重跑。真实部署应先完成新鲜37表备份恢复验证、隔离MySQL扩容/回滚/并发验证，再执行正式内容扩容及重启验证。

## 2026-12-04：知识正文空白修复与编辑入口收敛

问题：知识学习页的「基础正文 / 基础示例 / 基础易错」三大块对全部 16 个知识点为空，页面只剩内联表单。根因是初始化映射 `initialize_catalog` 在新建节点时只写占位串 `Source: learning/catalog.json ...`，而 12 个内置知识点由旧 seed 插入且正文全为空串；教学正文只存在于 `knowledge_teaching`，前端 `list()` 遇空值整段不渲染。

修复分两部分：内容侧新增 [knowledge_assets.json](<../back/app/learning/knowledge_assets.json>)（16 个知识点，content 543–733 字、examples 220–407 字、pitfalls 4 条以上）与加载校验 [knowledge_assets.py](<../back/app/learning/knowledge_assets.py>)；初始化改为直接写入正文，既有空库由显式工具 [fill_knowledge_content.py](<../back/tools/fill_knowledge_content.py>) 补齐（默认 dry-run，`--apply` 才写，单事务、CAS 版本、只补空值或占位串、写 `asset_revisions`，MySQL 下先锁 `knowledge_nodes`）。入口侧知识详情页改为只读展示三块正文，空值给「尚未填写」提示与编辑链接；内联「基础知识编辑」表单与首页「新增知识」按钮移除，新增/编辑统一到 `/assets.html`，并在资产页同一知识点下方提供独立的「教学补充」编辑区（`teaching_version` 乐观并发，不回写正文），支持 `/assets.html#<知识 ID>` 深链。

- 单元回归 `back/tests`：**604 passed / 9 skipped / 90.17s / exit 0**（新增 [test_knowledge_assets.py](<../back/tests/test_knowledge_assets.py>) 7 项，含 loader 拒绝坏形状、初始化只给新建节点写正文、dry-run 不改库、apply 幂等、用户自写正文保留、archived 跳过、并发改写拒绝）。跳过项未计作通过。
- 浏览器回归全部 exit 0：[study-browser.cjs](<tests/e2e/study-browser.cjs>)、[assets-browser.cjs](<tests/e2e/assets-browser.cjs>)、[a-browser.cjs](<tests/e2e/a-browser.cjs>)、[browser.cjs](<tests/e2e/browser.cjs>)、[progress-browser.cjs](<tests/e2e/progress-browser.cjs>)、[learning-browser.cjs](<tests/e2e/learning-browser.cjs>)。study-browser 已改写为「资产页新建知识 → 资产页写教学补充 → 回知识页只读核对 → 我的学习记录」流程，并保留 500/409 主动注入场景。脚本日志中的 500/409 是故障注入结果。
- 隔离预览库 http://127.0.0.1:48934（`data/preview/study-preview.db`）先备份到 `data/preview/backups/pre-content-20261204-155143.db`，再执行填充：16 个节点全部由修订 1 升到修订 2，正文生效，`GET /api/study` 中已无空正文。预览服务随请求读库，无需重启。
- 未执行：正式 MySQL 内容填充、正式服务重启、真实模型调用。上述结果全部来自隔离 SQLite 与随机回环端口。

## 2026-12-04：保存类操作的可视反馈

问题：在「我的学习记录」里点「保存个人记录」「今日已学习」后，用户看不到任何提示。复现确认文案确实写进了 `#message`，但该横幅位于文档流顶部；页面滚到 3355px 时横幅的 `getBoundingClientRect().top` 是 -3189，等于隐形。同类问题存在于答题练习（保存草稿/提交/清单）、资产管理（保存/归档/修订）等长页面。

修复不动原有横幅：新增共享脚本 [notice.js](<../front/assets/js/notice.js>) 与 [notice.css](<../front/assets/css/notice.css>)，用 `MutationObserver` 只镜像 `#message`、`#error`、`#asset-message`、`#asset-error`、`#learning-error`、`#workflow-status`、`#review-message`、`#review-error` 的**新文案**到右下角 `position:fixed` 的通知区（成功 4.5s、信息 3.5s、错误 10s 自动消失，最多同时 3 条，可手动关闭，`role=status`/`role=alert` + `aria-live`）。以「正在」「请稍候」等开头的进行中文案不会变成常驻通知；同一文案在 300ms 内的连续重复只显示一次，但**通知过期后再次保存同一句话仍会重新提示**（否则「什么都没改再点一次保存」会看起来毫无反馈）。脚本只改写被监视节点的文案（清空做过期处理，见下节），因此既有的「横幅文本」断言全部保持有效。七个页面各自引入这两个资源（`tutorial.html` 是纯静态文档，不引），并在 [server.py](<../back/app/api/server.py>) 的 `STATIC_FILES` 与 [test_layout.py](<../back/tests/test_layout.py>) 的白名单中同时登记，符合 CSP 的 `script-src 'self'`。

- 单元回归 `back/tests`：**614 passed / 9 skipped / exit 0**（修改 `notice.js` 去重逻辑后重跑；在知识正文那一轮的 604 项之上新增 [test_notice_assets.py](<../back/tests/test_notice_assets.py>) 10 项：七页引用与横幅保留、加载顺序、白名单一致、脚本只写通知节点、对被监视节点只允许清空文案、CSS 含 `position:fixed`、进行中文案过滤、`tutorial.html` 不引入）。
- 新增浏览器回归 [notice-browser.cjs](<tests/e2e/notice-browser.cjs>) PASS（17 项检查，含「同一文案再次保存仍会提示」：原实现在通知过期后把相同文案当成重复而吞掉提示，已改为只在 300ms 内的连续重复去重，独立进程 + 临时 SQLite + 随机回环端口）：滚动后保存笔记，通知在视口内且容器为 `fixed`、页面不被拉回顶部、顶部横幅文案仍在；「今日已学习」可见；成功通知 2–12s 自动消失；注入 `/api/study/knowledge/<id>/content` 500 后错误通知可见、草稿保留；资产保存可见；可手动关闭；390×844 无横向溢出；`pageErrors=[]`。
- 既有七个浏览器脚本（study / assets / a / browser / progress / learning / workflow）全部 exit 0，日志中的 500/409 均为主动注入。
- 七个页面的接线另用 [wiring.cjs](<../.superpowers/toast/wiring.cjs>) 逐页核对：向各页自己的横幅节点写入测试文案后，都能在视口内弹出对应类型的通知（`#message`/`#asset-message`/`#workflow-status` 成功、`#error`/`#learning-error` 错误），容器 `position:fixed`，横幅原文未被脚本改写。`/index.html` 横幅会被自身刷新流程覆盖为「工作空间已更新。」，这是页面既有行为，通知仍正常弹出。
- 隔离预览站重启以加载新白名单：**http://127.0.0.1:61473**（旧 48934 实例已停止），库仍为 `data/preview/study-preview.db`，`/notice.js`、`/notice.css` 均返回 200。
- 验证过程会在预览库里留下个人记录、打卡事件与答题草稿。收尾时已清空 `knowledge_learning_records`、`knowledge_study_events`、`practice_drafts`，并把被浏览器测试改成「验证笔记」等内容的 K01 恢复到修订 2 的内容（`asset_revisions` 回到 20 条）。（曾尝试另存清理前快照，但生成的副本实际是 `pre-content-20261204-155143.db` 的内容，已删除，不留假证据；`pre-content-20261204-155143.db` 与 `business-20261204-142833-629512.db` 两份备份保持不变。）清理后按 16 条课程映射逐条比对，正文/示例/易错与 `knowledge_assets.json` 全部一致，`GET /api/study` 无空正文。
- 人工验证脚本 [verify.cjs](<../.superpowers/toast/verify.cjs>) 默认自起临时 SQLite + 随机端口（不传域名时），15 项检查通过并产出 `verify-desktop.png`/`verify-mobile.png`；只有显式传入预览站地址才会写预览库，避免「跑一次检查就污染用户学习记录」。清理后再跑一次确认 `knowledge_learning_records`/`knowledge_study_events`/`practice_drafts` 仍为 0、`asset_revisions` 仍 20 条。
- 未执行：正式 MySQL 与正式服务重启、真实模型调用。上述验证全部来自隔离 SQLite 与随机回环端口。

## 2026-12-04：提交反馈到点自动消失

问题：用户反馈「点提交按钮后反馈确实有，但不会消失，返回上一级也不消失」。用真实浏览器复现后确认：右下角通知本身按时消失；真正常驻的是页面顶部的文档流横幅 `#message`/`#asset-message` 等——它写入后没有任何清除逻辑，而本应用是 hash 路由，返回上一级不会重载文档，横幅就原样留在列表页顶部。也就是说，上一节「只镜像、不改写横幅」的设计修好了「看不见」，却留下了「永远看得见」。

修复（[notice.js](<../front/assets/js/notice.js>)）：横幅文案在被镜像之后按类型定时清空——成功/信息 6s、错误 20s，比通知的 4.5s/3.5s/10s 多留一点，保证通知消失后横幅仍能被读到；清空前比对文案，只有仍是这次写入的内容才清，不会抹掉更新的提示。`storage` 用 `textContent=''`，且只在页面本来就用 `hidden` 属性隐藏横幅（资产页、工作台首页、项目教学、工作流）时才同步置 `hidden=true`；知识学习与答题练习用 `:empty` 的 CSS 隐藏，只有清空即可。以「正在」「请稍候」等开头的进行中文案不清空（它们是状态而不是回执）。`#workflow-status` 是工作流持久状态，标记 `keep`，既不清空也不参与导航重置。`hashchange`/`popstate` 时统一清掉所有非 keep 横幅与全部通知，因此返回上一级不会看到上一条回执。

另外把一次性 `setTimeout` 换成「每条通知记录 `data-expires` + 每秒 `sweep()` 扫描」：后台标签被节流时，一次性定时器可能被推迟到很久之后，扫描能保证通知到点即走。

- 契约测试同步：[test_notice_assets.py](<../back/tests/test_notice_assets.py>) 允许脚本清空被监视节点（`targets == {'paragraph','close','node'}`），并断言所有对被监视节点的赋值只能是空串；仍禁止 `removeAttribute`。
- 浏览器回归 [notice-browser.cjs](<tests/e2e/notice-browser.cjs>) 扩到 **17 项**：新增「保存后横幅在 12s 内自动清空」「保存后切回列表页，横幅与通知都已清空」。
- 逐页核对：`/index.html`、`/workbench.html`、`/workflow.html`、`/learning.html`、`/progress.html`、`/assets.html` 用 [expire-pages.cjs](<../.superpowers/toast/expire-pages.cjs>) 注入文案，均在 6s（成功）/20s（错误）内清空；`/progress.html` 的 `#error` 没有 `hidden` 属性，靠 `#error:empty{display:none}` 隐藏，行为正确。
- 学习页实测（[verify-expire.cjs](<../.superpowers/toast/verify-expire.cjs>)）：保存后 `#message` 为「个人记录已保存；没有新增当天学习事件」→ 12s 后为空且不可见 → 再次保存后切回 `#home`，横幅与通知都为空。
- 资产页实测（[expire.cjs](<../.superpowers/toast/expire.cjs>)）：保存后横幅可见 → 8s 后 `textContent` 为空、`hidden=true`、不可见 → 再次保存横幅重新出现（不会因为「过期过」而不再提示）。
- 截图脚本 [shot.py](<../.superpowers/toast/shot.py>) 复制预览库到临时目录再起服务，避免验证写脏用户数据；[shots.cjs](<../.superpowers/toast/shots.cjs>) 产出 `1-just-saved.png`（通知与横幅都在）、`2-after-7s.png`（都已消失）、`3-after-navigate.png`。
- 回归：`back/tests` **614 passed / 9 skipped / 75.63s / exit 0**；notice-browser（17 项）、study、assets、a、browser、progress、learning、workflow 八个浏览器脚本全部 exit 0。
- 隔离预览站因旧进程退出已重启：**http://127.0.0.1:11842**，库仍为 `data/preview/study-preview.db`。
- 未执行：正式 MySQL、正式服务重启、真实模型调用。

## 2026-12-04：学习首页、练习回顾与重新练习

### 问题

项目教学页导航里的“学习首页”是页内路由 `#home`，从教程页（原 `href="/"`，指向原工作台）或其它页面点过去没有可到达的学习首页，用户看到的是“点不动”。项目任务的状态只有未开始/练习中/已完成三种，“提交练习”只追加一条提交历史并保持练习中，所以提交之后界面上看不到任何变化，也没有回看或重做的入口。

### 改动

- 新增 [home.html](../front/pages/home.html) + [home.js](../front/assets/js/home.js) + [home.css](../front/assets/css/home.css)：一个独立的学习首页，只读聚合 `GET /api/learning`、`GET /api/study`、`GET /api/practice`，不新增后端接口。内容为继续学习入口（指向下一项可练习任务）、四项统计（项目进度、知识学习、练习提交、今日打卡）、今日清单、六阶段项目路线、最近活动（项目提交与练习提交按时间合并取八条）、四个快速入口。任务读不到时给出“无法读取学习数据”与重试按钮，不伪造 0/6。
- 全站导航的“学习首页”统一指向 `/home.html`：study、practice、progress、assets、learning、tutorial、workflow、index 八个页面；`/` 仍保留原工作台首页，避免打断既有入口。
- [learning.js](../front/assets/js/learning.js) 新增 `completionBar`（只在 `completed` 时出现，含“练习回顾”链接与“重新练习”按钮）、`reviewView`（路由 `#review/<任务 ID>`：作答、当时的步骤勾选、提交历史、自查标准、默认折叠的参考思路）、`restart`（二次确认后以 `status=in_progress` 覆盖草稿与勾选，`submit=false`，历史不动，然后直接切换视图）。状态机没有改：完成仍要求填完必填练习、勾完全部步骤并显式点“完成自查”。
- 完成自查后任务页转为只读（`root.dataset.readonly='true'`）：步骤复选框与练习输入框都是 `disabled=!unlocked(t)||readOnly`，保存草稿/提交练习/完成自查三个按钮与“重新载入最新记录”不再渲染，推迟日期控件也不渲染（保存时沿用 `p.deferred_until`），只留一行只读说明。要改动必须点上方「重新练习」并在 `confirm` 弹窗里确认，确认后清空答案、步骤勾选和推迟安排并退回 `in_progress`，已提交的历史快照不动。
- 静态白名单两处同时登记 `/home.html`、`/home.js`、`/home.css`：`back/app/api/server.py` 的 `STATIC_FILES` 与 `back/tests/test_layout.py` 的 `STATIC`。

### 一个实现缺陷（已修）

`restart()` 先在 `state.busy=true` 里刷新数据，再调用 `navigate('#task/<id>')`；而 `navigate()` 内的 `guard()` 遇到 `state.busy` 会直接返回 `false` 并提示“正在写入，请稍候再离开”。结果是 hash 停在 `#review/<id>`、视图不切换，只有错误横幅变了。复现脚本 `.superpowers/home/dbg.cjs` 记录到 hash 仍为 `#review/T01`、页面仍显示“已完成自查”和旧版本号。修法是刷新数据后先把 `state.busy=false`，再直接设置 `state.route`、`history.pushState` 并 `render()`，不再经过 `guard()`。

### 验证

- `back/tests` **620 passed / 9 skipped / 69.19s / exit 0**，[test_home_page.py](../back/tests/test_home_page.py) 6 项：静态白名单三项、首页引用的三个接口与两种入口、八个页面都链接 `/home.html`、learning.js 含回顾路由与重启顺序、完成态只读与重启确认文案、HTTP 取回首页/learning.js 且知识页不含首页标记。
- 新增浏览器脚本 [home-browser.cjs](../tests/e2e/home-browser.cjs)（复用 `study_browser_server.py` 的临时 SQLite、随机端口、EOF 清理）：首页统计 `0 / 6`、`0 / 16`、`0`、`0 条`，经 API 完成 T01 后为 `1 / 6`、提交 `1`、最近活动 1 条；点路线里的回顾链接进入 `#review/T01`，作答含关键内容、历史 1 条、参考思路未展开；展开历史能看到当时文本；点“重新练习”并确认后状态回到练习中、历史仍 1 条、输入框清空；390px 无横向溢出，`pageErrors=[]`。截图 `artifacts/home-desktop.png`、`artifacts/home-mobile.png`。
- 其余八个浏览器脚本（study、assets、a、browser、progress、learning、notice、workflow）全部 exit 0；日志里的 500/409 均为脚本主动注入。
- 只读态另有专项断言：[learning-browser.cjs](../tests/e2e/learning-browser.cjs) 在完成自查后检查 `data-readonly='true'`、四个可编辑控件计数为 0、输入框与步骤 disabled、只读说明含「重新练习」，再确认重启后回到可编辑态、输入框清空、提交历史由 2 条变 3 条（旧快照保留并新增一条）。截图 [artifacts/task-readonly.png](../artifacts/task-readonly.png)。
- 教程页同步更新：首页段改称“学习首页”，末尾按钮改指 `/home.html`，并补充“练习回顾/重新练习”的说明。

### 未执行

正式 MySQL、正式服务重启、真实模型调用。

## 2026-12-05：练习推荐分区、范围保持与练习过程记录

### 问题

用户反馈两点：把当天清单调好之后，「建议练习」仍然是空的，什么都不推荐，只有手动勾选复习知识点才出现题目；手动选好范围后返回上一级，勾选消失、建议又为空。

复现（[probe.cjs](../.superpowers/practice/probe.cjs)，预览库临时副本）：初始状态今日清单 2 题、「建议练习」0 道并提示「当前没有建议题目」；保存清单后完全不变；勾选 2 个知识点后建议 7 道；去 `/study.html` 再回 `/practice.html`，勾选归零、建议回到 0 道。

根因：`PracticeService.bootstrap()` 的候选只来自「今日已学事件」或显式 `knowledge_id`，当天清单只用于展示，不参与推荐；前端 `scope` 是内存变量，刷新或切页即丢，也没有把清单纳入推荐。

### 改动

- 后端 [practice.py](../back/app/services/practice.py)：`bootstrap(knowledge_ids=None, scope_all=False)` 返回新增 `scope`（当前模式与知识点）、`plan_questions`（按清单顺序，带 `plan_status`）、`recommendations`（有序去重，每项带 `sources`）。推荐顺序是：当天清单 → 范围命中题 → 已提交但未完成自查 → 空则按「提交次数 + ID」补几道热身题。`_refill_plan()` 在完成自查后把清单题原位换掉（优先同一知识点），没有替代题时保持不变。
- 路由 [study_routes.py](../back/app/api/study_routes.py)：`GET /api/practice` 接受 `scope=all`（与 `knowledge_id` 互斥，其它未知参数仍然 400）。
- 前端 [practice.js](../front/assets/js/practice.js)：首页拆成「今日计划 / 建议练习 / 推荐范围」三块；范围存 `localStorage` 的 `practice.scope.v1`，刷新与切页都保持；手动模式未勾选时给提示而不是发空请求。
- 练习过程记录：学习扩展升到 v2，新增 `practice_journals`（`question_id` 唯一、`version`、`body_json` 里存 `note`/`updated_at`），只建表不动既有数据；`GET/POST /api/practice/questions/<id>/journal` 带 `expected_version` 的 CAS，`note` 上限 4000 字；答题页新增「练习过程记录」区（`#journal-note`、`#save-journal`、`#journal-state`），`F` 键在非输入焦点时聚焦记录框。记录不进提交快照、不影响评分与推荐。
- 导出：`format_version` 1 → 2，增加 `journals`；[progress.js](../front/assets/js/progress.js) 的 `validExport()` 同步要求 v2 且 `journals` 为数组，否则会退化成「格式无效」而不下载（本轮实测踩到过一次）。

### 实现缺陷

- `scope` 初始化用 `readScope()`，但 `SCOPE_KEY` 常量定义在函数之后，`let` 的暂时性死区抛错又被外层 `catch {}` 吞掉，导致范围永远读成「今日已学」。把 `const SCOPE_KEY = 'practice.scope.v1';` 提到文件顶部后正常。
- `study_schema.extension_present()` 原先直接拿 `found != set(TABLES)` 判断，v1 库升级后会被误判为 partial；改成按账本版本选择期望表集合，并让 `_ledger()` 容错缺表，否则抛 `sqlite3.OperationalError`。
- 保存记录后没有把 `dirty` 复位，切页会弹「未保存」确认把导航拦住；现在保存成功即复位。

### 验证

- `back/tests` **645 passed / 9 skipped / 71.78s / exit 0**。新增 [test_practice_journal.py](../back/tests/test_practice_journal.py) 13 项（空初始、保存与版本、重载后仍在、409 保留旧值、坏负载参数化、4000 字符边界、不影响 draft/submission/recommendation、未知题目、真实 v1→v2 升级后仍可写）与 [test_practice_recommend.py](../back/tests/test_practice_recommend.py) 9 项（清单状态并入推荐、自动补位、无替代、部分自查不补位、默认清单不落库、`scope=all`、待复习来源、兜底来源、兜底跳过已完成）。
- [test_practice_http.py](../back/tests/test_practice_http.py) 增加 journal 往返/409/404/400 与 `scope` 互斥断言；[test_study_progress_http.py](../back/tests/test_study_progress_http.py) 增加「导出为 v2 且含 journals」与「progress.js 接受 v2」两条契约。
- 浏览器：[probe3.cjs](../.superpowers/practice/probe3.cjs) 10 项（记录区存在、保存显示修订 1、刷新后仍在、返回首页再进仍在、再存为修订 2、范围切「全部已发布」、离开返回仍保持、保持后建议不为空、390px 无溢出、`pageErrors=[]`）全部 `true`，见 `artifacts/practice-journal.png`、`artifacts/practice-journal-mobile.png`。
- [study-browser.cjs](../tests/e2e/study-browser.cjs) 也加了记录断言：填写「先拆规则再取值，库存边界待核对」→ 保存 → 等 `#journal-state` 含「修订 1」→ 接口回读一致 → 刷新后仍在。
- 九个浏览器脚本（study、assets、a、browser、progress、learning、home、notice、workflow）全部 exit 0，`pageErrors=[]`，390px 无横向溢出。

### 未执行

正式 MySQL 建表与升级、正式服务重启、真实模型调用。

## 2026-12-05：一次全站可用性排查（导航、时间、报错、误操作）

### 怎么发现的

用户只说"看看还有哪里需要优化，或者不符合使用习惯/逻辑"。没有直接改代码，先写了六个只读探测脚本（`.superpowers/ux/audit*.cjs`、`probe-*.cjs`），全部跑在**临时 SQLite 副本**上（复用 `tests/e2e/study_browser_server.py`），逐页记录导航项、标题、焦点、横向溢出、原始 ISO 时间、英文枚举、错误文案。发现问题再逐条修，每轮跑全量与九个浏览器脚本。

### 改动与原因

- **九页导航统一**：原来八页的导航项、顺序、条目数都不同（学习记录页只有 4 项，答题页没有资产管理，工作台侧栏没有使用教程），同一个 `/workbench.html` 被叫作"测试工作台""返回测试工作台""原工作台"三种。现在统一为九项、顺序一致、当前页 `aria-current="page"`：[patch_nav.py](../.superpowers/ux/patch_nav.py)。`/workbench.html` 侧栏拆成"主导航"与"工作台面板"两组，保留原来的 `[data-tab]` 按钮。
- **移动端导航不再顶掉首屏**：640px 以下导航单行横向滚动，header 高度从 183–192px 降到 147–148px（[patch_nav_css.py](../.superpowers/ux/patch_nav_css.py)）。
- **时间本地化**：`submitted_at`/`created_at`/`updated_at`/`at` 原来直接把 `2026-12-04T19:56:47.847045+08:00` 印在页面上，现在统一走 `when()` 显示成 `2026-12-04 19:56`（[patch_times.py](../.superpowers/ux/patch_times.py)）。
- **英文枚举泄漏**：知识列表显示 `K01 · not_started`，题目状态下拉显示 `draft/published/archived`。现在分别是"未开始/学习中/已学"与"草稿/已发布/已归档"（[patch_labels.py](../.superpowers/ux/patch_labels.py)）。
- **英文报错**：空答案提交会显示 `answer must be non-empty text, at most 20000 characters`。新增 [messages.py](../back/app/api/messages.py) 把服务层的开发期文案映射成可执行的中文提示，`server.py` 的 `safe_error` 在 400/409 两侧接入；服务层英文原文保持不变，单元测试仍按原文定位。
- **重复提交**：内容与上一次完全相同时先确认，避免历史里堆一模一样的快照。
- **误操作**：资产编辑区改了没保存，切换资产类型/新建/归档/离开页面会静默丢草稿，现在有确认；归档资产也先确认再执行（[patch_archive.py](../.superpowers/ux/patch_archive.py)）。
- **知识搜索**：原来只匹配标题+摘要，带空格、英文大小写都搜不到，也没有"清空"的出口。现在匹配标题/摘要/ID、忽略大小写与首尾空格，带 `显示 2 / 16 条知识` 计数与"清除筛选"按钮，空态文案区分"没搜到"和"还没建知识"。
- **键盘可达**：首页/知识学习/答题练习/学习记录四页缺跳转链接，补上 `.skip` 并让 hash 路由不把它当路由处理；hash 切页后焦点落在新视图的标题上，同时回到页首（原来停留在上一个页面的滚动位置）。
- **标签页标题**：SPA 切视图不改 `document.title`，现在详情页是"边界值分析 · 知识学习 · 学习工作台"。
- **首页两个 h1**：静态 header 和 hero 各渲染一次，改成 hero 用 `p.hero-title`。
- **答题页没有下一题**：答完只能回首页再点，末尾加"同一范围内的下一题"+「继续下一题」。

### 验证

- `back/tests` **668 passed / 9 skipped / 74.93s / exit 0**；九个浏览器脚本（study、assets、a、browser、progress、learning、home、notice、workflow）全部 exit 0、`pageErrors=[]`。
- [test_navigation_contract.py](../back/tests/test_navigation_contract.py) 13 项把上面这些约定固化成契约：九页导航顺序与 `aria-current`、单 h1、`when()` 存在、路由标题与焦点、跳转链接、重复提交确认、资产未保存守卫、归档确认、下一题入口、切页回顶、中文状态文案。
- `verify-nav.cjs` 实测：`navIdentical: 9`、`homeH1: 1`、`titles.detail: 边界值分析 · 知识学习 · 学习工作台`、`focus: H2|边界值分析`、`practiceIso: false`、`mobileHeader: {height: 147, overflow: false}`。
- 截图：`artifacts/ux-search.png`（搜索"边界"后 2/16）、`artifacts/ux-mobile-nav.png`、`artifacts/ux-mobile-study.png`。

### 未执行

正式 MySQL 与正式服务未重启；本轮全部在隔离副本与临时服务上验证。

### 一个测试脚本的坑

批跑浏览器脚本时用 `for f in study a assets browser ...; node tests/e2e/$f-browser.cjs` 会拼出 `browser-browser.cjs` 并报 `Cannot find module`，看起来像失败，其实是路径拼错。正确写法是遍历 `tests/e2e/*-browser.cjs` 再加上 `tests/e2e/browser.cjs`。

## 2026-12-06：学习记录统计口径改为覆盖三类学习

**问题**：`/progress.html` 只统计知识学习与答题练习，项目教学（`learning_progress`/`learning_plans`）完全没有进入统计，页面上“学习记录”看起来只记录了一部分学习行为。

**口径设计**：学习被明确为三个板块，分开计数、**不相加**——一次打卡和一次提交不是同一件事，相加没有含义；跨类只统计“天数”。

| 分类 | 指标 |
| --- | --- |
| 知识学习 | 当前活跃知识、活跃知识中已学、历史打卡次数、打卡天数 |
| 答题练习 | 历史提交次数、曾提交的题目、最新提交自查勾全、仅保存草稿的题目、写过练习记录 |
| 项目教学 | 已开始的任务、已完成自查的任务、提交练习次数、提交过的任务 |
| 活动节奏 | 活跃天数、连续学习天数（跨类，按天） |

**改动**：
- [study_progress.py](../back/app/services/study_progress.py)：新增可选读取 `learning_progress`/`learning_plans`（`learning.available` 表明扩展是否已升级，未升级时明确说明“显示为 0 而不是真实为 0”）；`summary` 增补 7 项；`days` 每项增补 `project_submission_count`/`journal_count`/`total`；新增 `timeline`（四类活动合成最多30条倒序，含 `href` 可点回原页）；`export()` 升到 `format_version: 3` 并补 `project_progress`、`project_plans`。
- [learning.py](../back/app/services/learning.py)：新写入的提交历史条目补 `status` 字段，用于区分中途提交与完成提交；旧条目没有该字段，统计按“存在 history 即算提交”兼容处理。
- [progress.js](../front/assets/js/progress.js)：重写为四组指标 + 今天小结 + 时间线 + 14天五列 + 导出；格式校验同步要求 `learning.available` 为布尔、`timeline` 每条字段完整、`days` 为14条连续日期且六列齐全，任何一项不符显示“统计格式无效”而不是半渲染。
- [study.css](../front/assets/css/study.css)：新增指标分组、时间线按类别配色、14天表格数字对齐、650px 单列。

**时间线折叠**：同一项（同一知识、同一题、同一项目任务）重复提交时，时间线只保留最近 3 条，并在最旧的那条后面标注「同一项共 N 次，这里只列最近 3 次」，避免一次连点把整条时间线刷满。不同项的计数互不影响。

**验证**：
- `back/tests` **669 passed / 9 skipped / 82.07s / exit 0**（新增时间线折叠单元测试）。
- 九个浏览器脚本全部 exit 0；[progress-browser.cjs](../tests/e2e/progress-browser.cjs) 扩写为真实写入三类证据（打卡 + 答题提交 + 练习记录 + 项目提交）后断言：`study_event_count=1`、`submission_count=1`、`journal_count=1`、`project_submission_count=1`、`project_task_submitted_count=1`、`project_completed_count=0`、四组指标分组存在、时间线四类齐全、14天表 6 列、导出 `format_version=3` 且含项目表；并注入 `learning.available` 非布尔、时间线时间非法、天数只有13条三种坏数据，均被判“统计格式无效”。
- 移动端：14天表格列数从3列增到6列后，390px 下改为容器内横向滚动并显示「表格可左右滑动查看全部列」提示，页面本身仍无横向溢出（实测 `doc=390 / inner=390 / tableW=520 / scrollable=true`）。
- 说明：本轮的统计与时间线口径改动只影响源码与隔离库，正式 MySQL 与正式服务重启仍未执行。

## 2026-12-06：AI 用例生成与双模型互审

目标：接真实模型，按场景/模块/项目生成用例，用另一个模型逐条打分并给出改写建议，采纳必须人工确认。

实现与边界见 [ai-case-eval.md](<ai-case-eval.md>)。关键决定与理由：

- 生成与评审必须是不同槽位（`start()` 里直接拒绝同一槽位），否则等于自己给自己打分。
- 分数只做「每维均值 + 极差 + 逐条均分」，不产出准确率/通过率——没有执行、没有人工标注，比率无法成立。
- 「需要人工看」不只靠评委分歧：单个评委不会和自己分歧，所以 reject、指出缺陷、缺少可用评审结论都会标记（`aggregate()` 六条规则）。
- 建议默认 `pending`；`accept` 才写用例库，并补写 `ai_runs` + `run_snapshots` 作为来源证据。

验证：

- `back/tests` **702 passed / 9 skipped**（含 [test_eval_workflow.py](<../back/tests/test_eval_workflow.py>) 18 项、[test_eval_http.py](<../back/tests/test_eval_http.py>) 12 项）。
- 十个浏览器脚本全部 exit 0，其中 [eval-browser.cjs](<tests/e2e/eval-browser.cjs>) 用桩端点跑通「加载槽位 → 生成 → 评审 → 采纳入库 → 历史回看 → 390px」，并断言 `/api/eval/models` 不泄露密钥、生成/评审同槽位被拒、非法范围返回中文 400。
- 真实模型端到端（证据 `.superpowers/eval/live.json`）：`deepseek-flash` 生成 7 条（S01 登录密码边界），`deepseek-v4-pro` 用 114.1s 完成 7 条评审，第 1 条 clarity 得 1 分被标记需要人工看，随后产出 1 条含 3 项改动的改写建议，状态 `pending`；整轮 132.8s。模型还自己给出 5 个开放问题与 6 条假设。

未执行：没有真实执行任何用例，因此不存在通过率；正式 MySQL 与正式服务未改动，评测使用临时副本库。

## 2026-12-07：按定位收敛入口，新增「对照练习」

定位是「学知识 → 写用例 → 手动执行 → 和我写的用例跟 AI 写的比」。审计发现四处缺口：对照从未实现、执行记录不存在、双入口（workflow 与 eval 重复）、导航 10 项。本轮先做前两项中的入口收敛与对照，其余列入待办。

- 入口收敛：删除 `/index.html`（旧工作台）、`/workbench.html`、`/workflow.html` 三个页面与其脚本样式；三者改为 302 跳到 `/home.html`（workflow 跳 `/eval.html`）。主导航统一 6 项：学习首页、知识学习、练习与对照、项目教学、资产管理、学习记录；`tutorial.html` 与 `eval.html` 保留为工具页但不进导航。
- 新增 `/compare.html`（对照练习）：填自己的用例（标题/前置/步骤/预期/漏了会怎样），选场景让模型写一批（`POST /api/eval/runs`，生成用第一个槽位、评审用第二个），完成后 `POST /api/compare` 返回六维得分、只有 AI 覆盖的检查项、只有你覆盖的、双方都缺的。分数由 `case_checks` 按检查项算出，不是模型自评，所以「AI 写了 6 条、你写了 1 条」不会被条数左右。
- 后端：`back/app/services/case_compare.py` + `POST /api/compare`（只接受 `mine`/`ai` 两个数组，各最多 20 条）；`back/tests/test_case_compare.py` 16 项。
- 顺手修掉的真实缺陷：右下角通知容器覆盖了页面右下角的按钮，点击会被通知吃掉（`.notice-region` 改为 `pointer-events:none`，`.notice-toast` 保留 `pointer-events:auto`）。
- 验证：`back/tests` 800 passed / 9 skipped；九个浏览器脚本（a、assets、compare、eval、home、learning、notice、progress、study）全部 exit 0；`compare-browser` 断言 6 个维度行、AI 侧新增缺口 ≥1、移动端无横向溢出、pageErrors 为空。

已完成（2026-12-07）：手动执行记录见上一节；多场景批量评测按定位删除（`/api/eval/batches` 下线，`start_batch` 移除），报告改为 `/api/eval/runs/<id>/report` 只导出一条记录。

## 2026-12-07：手动执行记录（学习扩展 v3）

### 问题

项目定位是「写用例 → 真的跑一遍 → 和自己的判断对照」。写用例和对照都有了，但 `test_cases` 只存设计，不存执行结果，所以「我跑过、结果是什么」无处可放。

### 改动

- 学习扩展 v3 新增 `case_executions`（id / case_id / result / executed_on / created_at / body_json），`extension_present` 的期望表按账本版本取（`_TABLES_BY_VERSION`），v2 库升级时不再误报「部分兼容」。
- `CaseExecutionService`：结果只接受通过/失败/阻塞；执行日期用 `date.fromisoformat` 且不得晚于今天；实际结果必填；环境与证据各 4000 字以内；MySQL 下锁用例行。
- 资产页用例编辑器底部新增执行记录面板：写入后即时刷新「共 N 次 · 通过 a · 失败 b · 阻塞 c」，逐条显示实际结果与证据；没有证据时明确提示以后无法复查。
- 明确边界：执行记录不写 `test_cases.version`、不改用例内容、不影响 AI 评审分数。

### 验证

- `back/tests/test_case_executions.py` 14 项：写入读回、无记录时全 0、三条按日期倒序计数、8 组非法负载 400 且不写库、未知用例 404、写记录不改用例版本、无扩展时报 `CaseExecutionUnavailableError`。
- 浏览器探针（隔离副本库）：建场景与用例 → 资产页填「通过 / 本地 SQLite / 返回 400，error=STOCK_EMPTY / 截图 exec-01.png」→ 提示「执行记录已保存」→ 汇总「共 1 次 · 通过 1」→ 接口回读 1 条 → 390px 无横向溢出、pageErrors 为空。
- 截图：`artifacts/case-executions.png`、`artifacts/case-executions-mobile.png`。

### 未执行

- 正式 MySQL 库未升级；预览库已备份（`data/preview/backups/pre-executions-20261207.db`）后升到 v3。

## 2026-12-07：答题练习的客观小题

**问题**：答题练习只有开放题——写一段答案、自己勾自查项，系统从不判对错。用户练完一屏题，能拿到的只有「我提交过」，没有任何一处能证明某个知识点真的记住了。这也是「定位是学测试知识」这条链路上唯一还没闭合的环节：知识、用例、对照都有了，检验理解这一步还是空的。

**为什么不改成「AI 判分」**：模型对一段自由文本打分，既不稳定也不可复核，还会把「评分可靠性」这个尚未解决的问题又搬进练习里。真正能自动判、且判错时用户能立刻看出为什么的，只有有固定答案的小题。

**改动**：

- 题目分两类。客观题（`judge` / `choice` / `pick`）在题目快照里多存 `kind / options / answer_key / why`，保存时校验：2–6 个选项、答案键非空且在范围内、判断与单选恰好一个答案、开放题不允许携带这些字段。
- 新接口 `POST /api/practice/questions/<id>/grade`，请求体只能是 `{expected_version, selection}`；`correct = set(selection) == set(answer_key)`，写进草稿与提交快照的 `correct` 字段，判对时触发当天清单补位。
- 前端按 `kind` 切换界面：客观题出单选/多选 + 「判定」，反馈区显示「答对了 / 答错了」「正确答案：…」「为什么：…」、一条跳对照练习的链接，以及「再答一次」。开放题界面完全不动。
- 内置 28 道题（判断 11、单选 13、多选 4）覆盖 16 个知识节点，`python -m back.tools.seed_question_bank --database <库>` 导入，按 id 跳过，不覆盖已有修改。

**验证**：

- `back/tests/test_practice_objective.py` 23 项 + `test_practice_http.py` 的 HTTP 往返，覆盖字段往返、对错判定、多选全选、版本冲突、10 组非法 payload、5 组非法 selection、开放题拒绝判分、归档题拒判。
- 浏览器探针 `.superpowers/practice/objective.cjs`（隔离副本库、随机端口）：判断题选中错误选项 → 显示「答错了」、正确答案、为什么、对照练习入口；点「再答一次」改选正确选项 → 「答对了」；开放题仍是文本框 + `#save-draft`，未被新界面影响；390px 无横向溢出；`pageErrors: []`。
- 全量：`back/tests` 836 passed / 9 skipped；九个浏览器脚本全部 PASS。

**没有做的事**：

- 客观题判分**只对答案键负责**。答案键是人写的，写错了就一起错；页面上的「为什么」就是留给用户发现这种错误的入口，而不是把判分当权威。
- 没有自动从 AI 生成题目。题干和答案键目前逐条手写，宁可少也不要错——题库是学习材料，不是语料。
- 正式 MySQL 库没有导入题库（只在隔离预览库跑过），需要时对目标库执行同一条命令。

## 2026-12-07：正式 MySQL 导入题库（知识点 / 场景 / 项目三处对应）

### 做了什么

题库从 28 道知识题扩到 **62 道**，每道题只挂一个归属：

| 归属 | 数量 | 说明 |
| --- | --- | --- |
| 知识点 | 28 道 | 原有，覆盖 K01–K12 与四个 study-order-* 节点 |
| 场景 | 24 道 | S01–S12 每个场景 2 道，题面直接用该场景的需求原文 |
| 项目 | 10 道 | T01–T06 六个任务，T01–T04 各 2 道、T05/T06 各 1 道，题面用教学小店的 R1–R6 |

导入工具 `back/tools/seed_question_bank.py` 新增 `--update`：按 id 比较内容，新增插入、内容变了按当前版本 CAS 更新、内容没变连版本都不动、没有 `--update` 时旧题一律跳过。这样题库文件可以随时改，重复执行不会把版本号刷上去。

### 正式库上的真实故障与恢复

第一次执行 `python -m back.tools.upgrade_study` 失败，且**留下了一个危险的中间态**：`practice_journals`、`case_executions` 两张表已经建好（MySQL DDL 隐式提交），但账本 `study_schema_migrations` 还停在 v1。此后每次升级都在 `extension_present` 报 `Study extension partial/incompatible`。

根因不是运气问题，而是校验器不认识新表：`case_executions` 有一条 `CHECK (result IN ('passed','failed','blocked'))`，而 `_mysql_check_kind()` 只认 `version>0`、`json_valid`、`status IN (...)` 三种，于是拿到 `None` 判定为「enforced checks incompatible」，异常让事务回滚——账本没更新，DDL 却已提交。

修复与恢复步骤（都做过、可复现）：

1. 确认两张表都是 0 行（`SELECT COUNT(*)`），才允许删除；
2. `DROP TABLE case_executions; DROP TABLE practice_journals;` 回到干净的 v1；
3. 给 `_mysql_check_kind()` 增加 `result` 分支，`_validate_mysql_shape()` 对 `case_executions` 追加期望的 `result` 检查项；
4. 重跑 `upgrade_study` → `Study extension v3 created/verified`，账本到 3；
5. 用 `mysqldump` 的备份 `data/backups/mysql-ai_test_revelution-20261207-191400.sql`（133658 字节）作为兜底。

教训：DDL 隐式提交的数据库上，「先建表再写账本」必须保证校验步骤不会抛异常，否则失败一次就会留下无法自愈的半成品。校验器和 DDL 必须同时演进——这次是 DDL 先上、校验器没跟上。

### 导入结果（正式库 `ai_test_revelution`）

- `practice_questions` 69 行（62 道新题 + 7 道历史题），全部 `published`；
- 场景题 12 个场景各 2 道，项目题覆盖 T01–T06；
- 17 个知识节点全部有题；
- `study_schema_migrations` = 3。

### 还没有做

- 正式库里的 7 道历史题没有 `kind` 字段，仍按开放题呈现；要统一成客观题需要单独改。
- 题库内容的准确性靠人工审阅，没有做第二人复核；判断题与单选题的干扰项是我按常见误解写的，不等于官方答案。

## 2026-12-07：答题草稿不再自动填充，用例设计页显示场景需求

### 问题
1. 回答完一道选择题点「继续下一题」，落到一条旧开放题时，文本框里已经有之前保存的答案，看起来像系统替你写好了。
2. 对照练习和资产管理的用例表单只说「选场景」，不显示该场景的需求，写用例时不知道该针对哪条规则。

### 改动
- `front/assets/js/practice.js`：开放题不再把草稿直接填进文本框。有草稿时先显示「这里有你在 … 保存过的草稿，共 N 字」，由读者选择「接着改这份草稿」或「清空重写」；勾选也保持清空，避免把上一题的判断混进这一题。
- `front/assets/js/practice.js`：选择题页面显示它对应的场景与项目标签；「去给这个知识点写一条用例」带上 `?knowledge=<id>`，对照练习会据此自动选中关联场景。
- `front/pages/compare.html` + `front/assets/js/compare.js`：新增场景卡（`#compare-brief`），显示场景标题、领域/难度、关联知识、**需求原文**和常见风险；切换场景即时更新。
- `front/pages/assets.html` + `front/assets/js/assets.js`：用例表单在选定场景后显示同一份需求说明（`#case-scenario-brief`），改场景即时刷新。

### 验证
- `back/tests/test_practice_source_guards.py` 6 项（草稿不自动填充、选择题带场景标签、链接携带 knowledge、对照页与用例表单的需求区）。
- 浏览器探针：草稿页文本框为空、提示文案正确，点「接着改这份草稿」后恢复 838 字与 2 个勾选；对照练习 `?knowledge=K04` 自动选中「支付回调幂等」，需求与风险正常显示；用例表单选 S04 后显示「库存为1时两个用户并发下单…」。
- `node tests/e2e/study-browser.cjs` 已同步期望（先断言空、再点「接着改这份草稿」），PASS；assets / compare / notice 三个浏览器脚本 exit 0；后端全量 854 passed / 9 skipped。
- 截图：`artifacts/draft-notice.png`、`artifacts/compare-brief.png`、`artifacts/compare-brief-mobile.png`、`artifacts/case-scenario-brief.png`。
