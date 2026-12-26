# reports 开发沙箱

仅供 flows-dev。原生 custom_agents.reports 使用当前模型，工具仅限 reports_sandbox，主智能体负责 present_files。开发工具会出现在主智能体工具列表中，单独调用不代表发生了子任务委派。需要验收委派时请在新对话选择 Ultra，上传一个小于等于 25 MiB 的 PDF 并要求使用 task 委派给 reports。确认审批中的文件名。返回带沙箱标记的详细 PDF 和 JSON，模拟数据不能充当实际审查结论。请勿上传敏感报告。实际使用时 Flows 模型可能计费。

开发桥接进程使用独立容器，无对外端口，仅读取 reports 开发联调密钥，固定 demo-tenant-01，不接受调用方传入 URL、租户或任务号。提交路径固定为 /api/integration/sandbox/submit，后续仅按本次返回的 UUID 查询状态、结果及详细 PDF。用户文件以统一文件名传送，reports 当前沙箱仅登记文件名。原始 PDF 仍保存在 Flows。不得把联调密钥、桥接服务或沙箱配置复制到正式环境。底层现有凭证权限大于沙箱工具，专属低权限凭证就绪后应替换。

从 Flows 根目录用项目 Python 运行 deploy/flows-v1/reports_config.py 只更新 dev/config.yaml 的工具及子智能体。先备份原配置和 Compose 文件。按标准流水线构建，运行 reports_qa/run.py 进行合成 PDF 集成测试，测试使用隔离卷、临时登录和模拟模型，会在 reports 开发沙箱生成模拟任务。随后仅启动 dev。回退时恢复旧配置与开发 Compose，使用上一 SHA 重新启动 dev，并定向停止和移除本项目孤立的 reports-bridge。
