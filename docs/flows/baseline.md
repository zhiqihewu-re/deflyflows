# 开发基线

本次从 develop 的 ebdcde1f 工作树开始。原有 08 复盘未跟踪文件保持原样。未改正式环境，未替换运行镜像。品牌采用 Defly Flows，应用图标位于 frontend/public/defly.svg，主题沿用语义变量和深浅模式。DeerFlow 保留为引擎名称、开源致谢、原有文档与内部接口标识。

前端新增直接依赖 @theguild/remark-mermaid 0.3.0，使用原锁文件已有版本，解决 Nextra 编译文档时模块不可见的问题。包清单发生变化，首次构建不可沿用旧版 FLOWS_WEB_DEPS_SHA 的依赖复用路径。reports 工具注册模板变化需要另行在隔离开发环境应用，见 [适配器说明](reports-and-export.md)。
