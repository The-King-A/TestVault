# 首版实施计划

Goal: 本地可运行的测试训练与AI辅助评测工作台。
Architecture: Python标准库HTTP + SQLite持久化 + 静态前端，生成、结构检查、人工复核分别存证。

1. 数据与判定（seed.py、core.py、tests/test_core.py）：先编写场景引用、空用例拒绝、结构检查、持久化、复核和无配置live失败测试，运行确认失败，再实现。数据库可指定临时路径进行隔离。
2. API（server.py、tests/test_api.py）：测试bootstrap、用例写入、非法JSON、未知资源、导出及静态路径限制；实现只绑定本地的服务和JSON错误响应。
3. UI（web/）：场景与手工用例、知识笔记、AI生成审查、人工裁决、导出；明确demo与live区别，真实错误直接呈现。node --check检查脚本。
4. 验证与文档：unittest discover完整通过，实际启动HTTP烟测，编写README及测试记录，不将模拟结果写成真实测评结论。

当前环境：Windows 11，Python 3.13.7、uv 0.11.9、Node24.15.0、pnpm10.34.9、Git2.56.0；Docker29.9.3客户端可用但Linux引擎未启动。FastAPI/pytest未安装。不修改全局环境。
