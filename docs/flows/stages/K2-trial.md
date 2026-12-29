# K2 隔离检索演练

仅在 develop 做工程验证。K1C 真实候选、专业签认和正式发布互相独立。所有日期、文本、定位和适用范围来自合成样本，不能用于业务判断。未读取旧 Milvus、reports 或 report_agent 权重。

## 接口与边界

- 开发页 /workspace/standards/{threadId} 需要已有会话和线程。入口默认拒绝。在隔离开发进程同时给定 FLOWS_STANDARDS_TRIAL=synthetic-only、FLOWS_STANDARDS_USER、FLOWS_STANDARDS_THREAD 才绑定唯一合成项目。未配置真实机构、项目、资料授权解析器前禁止引入真实资料。
- POST /api/flows-ui/standards/search?thread_id=… 接收 text、day (YYYY-MM-DD)、material（水泥或粉煤灰）、purpose（进场、出厂或型式），可指定 standard、location、role 和 snapshot_id。POST 同前缀的 expand 还要提供 snapshot_id 与 evidence_id。共用 Gateway 会话、线程所有权和页面 CSRF，禁止请求体注入范围。每次先授权，出结果前再次检查试用绑定。只缓存不可变合成目录，不缓存查询结果。无原件下载入口。
- 检索与展开均可用 row、column 精确限定表格行列。查无单元格时返回指定依据缺失，不能回退整表。页面与只读调用入口 app.flows.apps.standards_assistant.lookup 共用 Search.query。页面使用进程内小样本，联测另向同一接口注入 PG 源和 Milvus 向量查询。没有注册模型自主调用工具。检索内容只作数据，按纯文本显示。搜索字段与文本内显式标准、材料或阶段冲突时请用户核对。日期按左闭右开处理。具体版号只带本版修改单，停用版空缺时不换版。依据角色区分工程、施工、验收、产品与修改单。
- 精确目录按材料、用途、可选角色与定位筛选，非目录补充块需靠召回。条款、表格单元按块定位，标题、邻条、表头、脚注、引用由显式边展开两层并去重。合成表格行列随证据返回。正文块 ID、文档 ID、版本、定位、角色、页码精度与 SHA-256 绑定快照，无页码按块查。缺正文和缺上下文单列，不输出专业答案。
- method 对应 inspection_material_method 用途，markdown 对应 metra_markdown_v2。独立重建，集合名称由用途和索引摘要生成。中文双字词项全文匹配，128 维双字哈希模拟向量，COSINE，词项重叠模拟重排。精确项不因排序丢弃。可独立关闭全文、向量和重排。纯向量测试只验证管线。无 BGE-M3 权重、真实重排或语义命中率声明。
- 查询诊断 trace 包含随机请求 ID、清单 ID、路由耗时、数量、前八块、最终块和缺口，不写原文。独立测试报告另存合成输入。试验按小样本全读验摘要，不能外推生产容量。

## 构建、验证与回退

在 dev/src 设置 PYTHONDONTWRITEBYTECODE=1，PYTHONPATH 包含 backend 和独立 psycopg 3 安装位置。使用本机 Python 3.12、已有 Docker 镜像 postgres:16-alpine 与 milvusdb/milvus:v2.5.13。

```powershell
& $py -m unittest discover -s backend/tests -p test_flows_retrieval.py -v
& $py backend/tests/run_retrieval_trial.py
```

脚本只新建临时容器，PG 绑定随机回环端口，Milvus 断网，仅用容器内 REST。先建双集合与块摘要，K1C 清单绑定正文、索引、可见范围和模型。PG 审核前 reader 不可读，合成批准后按代数发布。变更一个块生成第二版，重用未变集合，验证后切换，再通过 change_head 回到首版，停用后禁止历史回读。失败时丢弃临时实例，按相同代码和样本重建并比对完整快照 ID。不得在有快照引用时删除旧集合。测试完成临时实例与数据一并释放。

输出 dev/work/test-results/standards/K2/<运行号>/trial.json。comparison 与 missing_source_control 各按 C2、F2 × 四种模式保存定位、缺源、漏检和验证记录。每种模式分母为 4+4，不能把四路计为 32 个独立样本。bytes 是序列化资产字节，不含数据库开销。P95 按 20 次串行混合查询的第 19 个有序观测，包含 PG 和 docker exec 调用。真实冻结集待技术负责人签认。

Gateway 测试在具备 FastAPI、httpx 和 DeerFlow 的后端运行环境用 unittest discover 执行 test_standards_assistant_router.py。替换会话和线程存储，保留权限装饰器，监控出站连接、子进程和持久写通道。前端在 frontend 执行 rstest run standards.dom.test.tsx、eslint 及 tsc --noEmit --incremental false。未部署到 3026。全量建库前另核模型许可、资源预算、并发、时延、重建窗口与保留代数。
