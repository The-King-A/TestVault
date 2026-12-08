# MySQL 切换验证记录

2026-12-02，Windows本机。默认工作台已实际使用MySQL；不导入原SQLite个人历史。

## 真实连接与切换证据

- 通过用户配置的Windows User环境读取密码到子进程；不输出值，不读被禁止的.env。
- 直接SQL确认 VERSION()=8.0.37、CURRENT_USER()=root@localhost；目标ai_test_revelution此前不存在。
- 初始化CLI --create-database --seed成功，只导入12知识、12场景及关联/Demo样例，24张实体/关联/初始化表，无历史records表。
- 初始化后首次bootstrap核对个人cases/notes/runs为空。旧SQLite历史未导入。
- 停止旧服务bash-9be4a4c47fa24c69，启动MySQL服务bash-8adb83dd7fe54196；HTTP创建一条标记验证用例、一条Demo运行和一条人工复核。
- case ID fe9b84dcf7ce4588a8700121ed5a52a5；run ID 4b9d75ba100149d1a9b3a4e4f3bcb4cf。直接SQL在ai_test_revelution中核对用例ID/标题、run模式、snapshot/review数量。
- 停止第一MySQL后端，再以新进程bash-f93c5baefa0e4504启动同一8765地址。重启后HTTP读取同一用例，完整GET运行对象与最初人工复核响应深度相等，包含输入、候选、快照和复核历史。JSON导出24表成功。
- 原SQLite只读采集25表结构和每表全部行哈希：切换前与此前目录重构证据一致；切换后与切换前完全一致，integrity_check=ok、foreign_key_check=[]。

## 可复核证据文件

- [隔离MySQL测试结果](<../.superpowers/mysql/live-integration-result.txt>)：11 passed in2.14s，exit0。
- [切换写入原始证据](<../.superpowers/mysql/runtime-write.json>)。
- [重启后SQL及表数量](<../.superpowers/mysql/runtime-report-after_restart.json>)。
- [完整运行对象复验](<../.superpowers/mysql/runtime-report-full_evidence.json>)；脚本见 [运行验证](<../.superpowers/mysql/verify_runtime.py>)。
- [切换前SQLite只读证据](<../.superpowers/mysql/sqlite-before-switch.json>)。
- [独立审查](<../.superpowers/mysql/review.md>)；区分审查者执行测试和主代理执行、审查者核阅的证据。

## 已发现及修正/处理中问题

- 首次真实隔离测试业务路径没有报错，但清理测试库时断言名称长度50（实际51）失败。已清理本次创建的精确UUID库，修正为精确所有权+UUID格式校验并加离线回归；随后真实11项全部通过。
- 初次运行验证脚本将完整写入证据和汇总误用同一文件名，末尾独占写汇总失败；业务写入与SQL核对已完成。分离汇总路径后只读复验成功，没有重复创建数据。
- 运行汇总restart命名的第一次检查发生在真正重启前，不能用作重启证据。after_restart及full_evidence才是真正重启后的证据。
- 全套真实启用测试首次193通过、1失败：Windows超大HTTP请求服务端记录400，客户端WinError10053。重跑仍失败，随后修正拒绝请求前有界drain（最多1,065,536字节、总deadline0.25秒，恢复socket timeout并关闭连接），保留1,000,000请求上限；新增重复上传、巨大声明长度短body等回归。
- 最终启用真实MySQL完整回归：[197 passed in26.14s，零跳过，exit0](<../.superpowers/mysql/full-live-fixed.txt>)。作者离线196通过1跳过，审查者focused35通过1跳过，主代理最终真实全套197通过。
- 隔离浏览器工作流通过：知识/文档/条款/场景/用例/关联/归档/历史/409草稿/错误草稿/旧训练流程/运行快照/收录，390px无溢出，无pageErrors，辅助服务退出0且临时目录清理。浏览器该流程使用临时SQLite；正式MySQL的HTTP/SQL证据单列，不混称MySQL浏览器全流程。
- 最终后端重新加载HTTP修复：bash-08674464824a4607运行于8765，完整运行内容/SQL/SQLite不变检查再次通过，见 [最终运行证据](<../.superpowers/mysql/runtime-report-final.json>)。

## 边界

Navicat GUI导入操作未实际执行；当前库由受校验的Python初始化CLI创建。Navicat配套SQL已提供，不能把已有目标库重复导入当作验证。Demo不是模型准确性结果。MySQL备份恢复未演练，旧SQLite备份CLI不适用MySQL。使用root为用户本地要求，不建议生产使用。服务停止由主机管理，用户重启启动时须按操作说明将User凭据传到新的进程环境。
