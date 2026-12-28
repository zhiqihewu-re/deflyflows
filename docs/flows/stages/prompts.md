# 新窗口提示词

工作目录选择 `D:\项目\flows`。首次复制 K1A 整个代码框即可。其余提示词按 [依赖表](README.md) 使用，每个框都可独立复制。中途换窗口用文末续做模板。无需粘贴旧聊天、账号密码或客户资料。

## K1A

```text
在 D:\项目\flows 直接开发 Flows K1A，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K1.md。核对已有实现和交接，不重复架构调研。
从 K0 工程基线直接开始。实现最小合成数据、隔离迁移、导入、对账、按号回查与幂等测试，逐项验证 A1–A4。无需真实源，不连 reports，不做向量和界面。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K1B

```text
在 D:\项目\flows 直接开发 Flows K1B，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K1.md。核对已有实现和交接，不重复架构调研。
核对 K1A 交接与目标隔离。实现只读提取、授权资产盘点及水泥和粉煤灰真实对账，验证 B1–B3。若真实来源不可用，先完成适配器、断点与故障测试，并列出具体缺口。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K1C

```text
在 D:\项目\flows 直接开发 Flows K1C，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K1.md。核对已有实现和交接，不重复架构调研。
核对 K1B 对账和例外。实现开发快照校验、受控发布、并发切换、回退与隔离恢复，完成 C-A 至 C-C。准备专业标注包，仅冻结实际获签认的答案。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K2

```text
在 D:\项目\flows 直接开发 Flows K2，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K2.md。核对已有实现和交接，不重复架构调研。
读取 K1C 快照及签认范围。实现条款和表格定位、全文、两类独立向量索引、重排与只读规范助手。验证 K2-1 至 K2-5，提交各检索路径对照与降级证据。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K3A

```text
在 D:\项目\flows 直接开发 Flows K3A，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K3.md。核对已有实现和交接，不重复架构调研。
基于 K2 的固定证据实现两材料适用性、项目、方法、数值与冲突处理。完成 K3-1 至 K3-3 及两材料隔离和版本测试，交付可供 K4 调用的服务与差异清单。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K3B

```text
在 D:\项目\flows 直接开发 Flows K3B，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K3.md。核对已有实现和交接，不重复架构调研。
承接 K3A，按全量资产清单逐专业接管。补齐审批、更新、独立恢复与回退。在隔离环境阻断 Flows 对旧规范服务的运行时读取，验证 K3-4、K3-5，按专业列出真实覆盖与剩余依赖。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K4

```text
在 D:\项目\flows 直接开发 Flows K4，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K4.md。核对已有实现和交接，不重复架构调研。
核实 K3 两材料试点范围，复用 commission 工作区。完成一句话、追问、取证、推导、编辑、预分单、冻结和恢复。验证 K4-1 至 K4-4，交付两份脱敏方案，禁止正式建单。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K5A

```text
在 D:\项目\flows 直接开发 Flows K5A，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K5.md。核对已有实现和交接，不重复架构调研。
核对 K3 独立运行证据。开发 Flows 原生审查应用和本地评测器，验证 K5-1、K5-2。用合成卷演练，不触发真实审查，不改变默认入口。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K5B

```text
在 D:\项目\flows 直接开发 Flows K5B，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K5.md。核对已有实现和交接，不重复架构调研。
接续 K5A，验证盲集隔离、预登记指标、预算和授权。完成 K5-3、K5-4。只在已有明确授权范围内进行真实对照，否则用冻结结果验证判分并报告限制，不切换默认入口。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K6A

```text
在 D:\项目\flows 直接开发 Flows K6A，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K6.md。核对已有实现和交接，不重复架构调研。
读取 K4 冻结修订，开发机构范围、客户工程绑定和逐项承检核验。完成 K6A 验收，交付来源与字段映射，禁止写外部系统。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K6B

```text
在 D:\项目\flows 直接开发 Flows K6B，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K6.md。核对已有实现和交接，不重复架构调研。
基于 K6A 与已确认合同口径实现版本化报价草稿，逐行复算 K6B 验收用例。禁止收款及外发。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K6C

```text
在 D:\项目\flows 直接开发 Flows K6C，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K6.md。核对已有实现和交接，不重复架构调研。
核对 K6A、K6B 和业务授权。仅开发受控交易状态机、持久化、防重、查单和恢复。在模拟或明确授权的测试沙箱完成 K6C 验收，不发真实订单。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## K6D

```text
在 D:\项目\flows 直接开发 Flows K6D，只完成本工作单。先检查 git -C dev/src status --short --branch 和当前提交，阅读 dev/src/AGENTS.md、改动路径的各级 AGENTS.md，以及 dev/src/docs/flows 下的 platform-v1.md、stages/README.md、stages/contracts.md、stages/K6.md。核对已有实现和交接，不重复架构调研。
核对 K6C 回执契约，使用授权脱敏记录开发报告草稿、字段溯源与一致性核验。完成 K6D 验收，不自动签章、签发或发送。
仅在 dev/src 的 develop 开发，遵循手册的数据目录和权限约定。保持 DeerFlow 唯一内核，R17 只取业务逻辑。保护已有修改，不改正式环境、main 或 reports，不擅自付费、推送或部署。遇到外部阻塞先完成可独立验证部分，禁止用模拟结果冒充真实验收。
实际实现并运行测试，检查差异，仅本地提交本工作单变更。按手册保存 handoff.md 并返回提交号、复现命令、逐项验收、证据路径、未决事项和下一步。完成后停在本工作单。
```

## 中断续做

```text
在 D:\项目\flows 继续工作单【填编号】。先读 dev/src/AGENTS.md、相关子目录规则和 dev/src/docs/flows/stages/README.md、contracts.md、对应阶段文档及 prompts.md 中该编号的要求。核对 develop 当前提交、未提交差异和 dev/work/test-results/standards 下对应 handoff.md。若没有交接，按实际代码与测试重建进度。先复现未通过项，保留其他人的修改，按原提示词完成剩余任务、测试、本地提交与交接。不得改动正式环境、reports 或越过本阶段授权范围。
```

## 独立验收

```text
请在 D:\项目\flows 独立验收【填编号】，只读源码，不修代码、不提交、不部署、不触发真实交易、付费服务或生产操作。阅读 dev/src/AGENTS.md、相关子目录规则和 dev/src/docs/flows/stages 下的手册、契约与对应阶段文档。核对提交差异、已有交接和证据，使用隔离测试目录复跑关键正例、反例和恢复用例。按验收 ID 标记通过、失败、阻塞或未执行。先列高风险问题及文件行号，再列工程、真实数据、专业签认和发布授权各自结论，以及下一阶段可用范围。模拟通过不能替代实测。
```
