# C阶段固定生成/审查工作流实施计划

依据：docs/superpowers/specs/2026-12-03-ai-review-workflow-design.md。用户已批准A→B→C，B集成通过后执行C。

## 约束

- 复用现有Workbench/Store和运行/人工复核表，无DDL、不改历史快照。
- 测试只使用显式临时SQLite和随机端口，不调用正式8765/真实模型，不读写env。
- 无Git仓库，逐文件审查与报告，不伪造commit。
- 演示、假transport测试、真实在线运行分别记录；不得据演示声称准确率。

## Task 1 服务与HTTP

文件：新增back/app/services/workflow.py、back/tests/test_workflow.py、back/tests/test_workflow_http.py；server.py增加import及POST路由/静态登记；允许最小修改back/app/services/workbench.py，增加明确PersistenceError保存边界和公开错误白名单，保持既有运行证据字段。Task1独占上述后端文件，Task2不得同时编辑。

- [ ] 先写生成→异槽位审查的集成测试，现有临时Workbench fixture，确认RED。
- [ ] 实现ReviewWorkflow.run严格字段与双配置预检，复用Workbench.run。
- [ ] 覆盖反向B→A、生成错误/空、审查错误、预检缺配置零运行、执行阶段审查前置异常保存生成、恶意输入拒绝。
- [ ] 验证两条运行目标关联、不可变快照、人工复核与原全表导出保留；生成错误不调用审查。
- [ ] 注入generation-save和review-save异常（包括Store的ValueError），HTTP固定500，零伪造记录且保留已保存生成；明确区分前置校验与PersistenceError。
- [ ] 注入包含sentinel secret的配置/传输异常，检查响应、已保存运行/快照和全表导出均无操作性秘密泄露；只保存稳定公开错误消息。
- [ ] 确定性插入阶段间需求编辑和归档，验证context_changed及独立快照；review=null时context_changed=null。
- [ ] 增加HTTP正常demo、输入错误、同源保护与旧接口回归；针对GREEN，冻结报告。

## Task 2 页面

文件：新增front/pages/workflow.html、front/assets/js/workflow.js、tests/e2e/workflow-browser.cjs（必要时新增独立fixture）；front/pages/index.html仅导航；server.py STATIC_FILES登记由Task1或lead串行接入，不能同时编辑。

- [ ] 加隔离浏览器RED，验证缺入口和流程缺失。
- [ ] 实现场景/模式/槽位选择，三个阶段状态，运行期间禁用、重复请求说明。
- [ ] 展示候选用例、结构检查、模型审查及证据元数据；安全DOM，不执行文本HTML。
- [ ] 人工结论和理由提交既有接口，失败保留结果及输入，成功显示真实历史。
- [ ] 浏览器覆盖demo、生成/审查失败、HTML攻击文本、按钮锁定、复核与重试；原工作台/学习回归。

## Task 3 审查与交付

- [ ] 独立审查服务部分成功语义、证据关联、输入与错误边界。
- [ ] 独立审查页面交互、XSS与演示标记。
- [ ] lead后端整套及相关隔离浏览器，无失败再重复测试。
- [ ] 更新README/教程/代码地图/验证记录，明确A/B/C源码与正式部署差别、真实配置验证限制。
- [ ] 对正式部署先核对现有受管服务、权限及备份恢复条件，不能以本地隔离验证代替实际部署或在线评测。
