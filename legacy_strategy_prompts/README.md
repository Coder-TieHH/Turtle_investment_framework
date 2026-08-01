# 旧版龟龟策略提示词对照库

本目录从 Git 提交 `6ed07fa`（删除旧 Markdown 协调器前的最后完整版本）原样导出，仅用于对照、学习和迁移核查。

目录内容：

- `strategies/turtle/`：旧版龟龟策略协调器、数据采集、PDF 解析、定量、估值及因子参考规则。
- `shared/qualitative/`：D1–D6 商业质量、护城河、治理、MD&A 的旧版研究提示词。
- `strategies/valuation/`：旧版估值方法、分类规则和报告模板。
- `prompts/`：更早的单体 Prompt 版本，保留用于比较演进差异。
- `.claude/commands/` 与 `.claude/skills/`：旧版命令入口和技能说明。

这些文件不是当前 Agent 的运行配置。当前应用仍以版本化 Schema、Python 确定性计算、官方来源快照和人工确认作为执行链路；需要迁移的规则应转写为服务、Schema 或报告模板，而不是直接恢复 Markdown 协调器。
