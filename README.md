# Turtle Investment Agent

## 完整龟龟研究流程

创建任务后可直接点击“运行完整龟龟研究”。系统会将现有的 Tushare 采集器写入本地快照，导入原子事实；随后读取已上传或已保存的官方年报证据，生成 D1–D6 商业质量与护城河报告，并使用 Python 计算 Owner Earnings、R/GG/II、估值和策略信号。

无论策略信号是排除、数据不足或不建仓，都会输出两份草稿：`qualitative_report.md`（完整六维研究）和 `draft_report.md`（原版 0–7 节龟龟报告）。模型仍会给出“买入 / 观察 / 规避 / 等待验证”建议、下一步和风险边界；数值、目标价和仓位只能来自 Python 计算。确认整份模型研究建议并填写理由后，才可锁定正式报告。

本地单用户的龟龟投资研究工作台，覆盖 A 股、港股和美股。它用于形成可审计的研究结论，不连接券商、不自动交易。

## 核心原则

- 只保留龟龟策略及其两级选股器；不包含烟蒂策略或独立估值产品入口。
- 原始 PDF、白名单网页快照、证据块、事实、计算、声明、人工审核和操作日志全部本地保存。
- 模型只能提交带引用的事实候选与分析声明；财务计算、阈值和仓位规则由 Python 确定性执行。
- 缺少证据、事实未验证、来源冲突、计算失败或未人工确认时，系统阻止正式报告和策略信号。

## 架构

```text
React 工作台  <── HTTP / SSE ──>  FastAPI 本地服务（127.0.0.1）
                                      │
                                      ├─ SQLite：任务、证据、事实、审核、审计日志
                                      ├─ 本地工件库：PDF、网页快照、报告（哈希关联）
                                      ├─ 模型适配层：OpenAI / Anthropic / OpenAI-compatible
                                      └─ 确定性龟龟选股器：Tushare 数据 + Python 计算
```

个股研究的门禁流程：创建任务 → 上传一手披露 / 抓取白名单网页 → 生成带页码和文本范围的证据块 → 事实校验与 Python 计算 → 模型声明和独立复核 → 人工确认或留痕豁免 → 编译正式报告。

正式报告采用固定的龟龟策略 v2.0 模板：执行摘要、公司画像、年度财务、四因子（业务质量、穿透回报、现金结余、估值基准）、定性证据、估值与仓位、数据质量与审计附录。报告计算必须先提交 `TurtleSnapshot`：它引用已验证事实，并将年度三表、股息、回购、现金、债务、市场值和估值假设以版本化 JSON 保存。Python 决定 `AA/M/Q/O/R/GG/II/KK`、DCF、DDM、PE Band、基准价和仓位矩阵；模型不能填充这些结果。

## 启动

要求：Python 3.10+、Node.js 20+。Windows PowerShell 示例：

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\run_agent.py

# 新开一个终端
cd web
npm install
npm run dev
```

打开 http://127.0.0.1:5173 。后端只监听 http://127.0.0.1:8000 。如 8000 已被占用，可指定端口：

```powershell
$env:TURTLE_AGENT_PORT = "8011"
.\.venv\Scripts\python.exe scripts\run_agent.py
```

## 配置

复制 `.env.sample` 为 `.env`，填写 Tushare token。模型密钥不写入 SQLite：在界面设置模型供应商、模型名称及密钥的环境变量名，再把密钥放入 `.env` 或系统环境变量。

```dotenv
TUSHARE_TOKEN=你的_tushare_pro_token
# 使用分配的中转服务时取消下两行的注释：
# TUSHARE_API_MODE=http_proxy
# TUSHARE_HTTP_URL=https://ts-2.cwy666.com
OPENAI_API_KEY=你的_openai_key
# 或：ANTHROPIC_API_KEY=你的_claude_key
# 或：DEEPSEEK_API_KEY=你的_deepseek_key
```

模型设置页中的“密钥环境变量”必须与 `.env` 左侧变量名相同；Claude 选择 `Anthropic Claude`：官方 API 可不填端点，兼容 Claude API 的代理则填其服务端点（例如 `https://one.iflytek.com/api/llm/console/chat`，不加尾部 `/`），系统会自动追加 `/v1/messages`。DeepSeek 选择 `DeepSeek（官方）` 会自动填入 `https://api.deepseek.com`、`DEEPSEEK_API_KEY` 和 `deepseek-v4-flash`，并启用官方样例中的深度思考参数。`.env` 已被 Git 忽略，密钥不会提交。

运行期数据库、上传文件、网页快照、报告与选股缓存默认存放在 `.turtle-agent/`，该目录不会提交 Git。用以下命令明确清理：

```powershell
.\.venv\Scripts\python.exe scripts\clean_agent_data.py --yes
```

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_evidence.py -q
cd web
npm run build
```

## 代码目录

```text
app/                  FastAPI、证据门禁、模型适配、SQLite 与任务服务
web/                  React 工作台
scripts/              本地启动、数据清理、龟龟选股与 Tushare 数据服务
tests/                Agent 证据与门禁回归测试
```

研究结论不是自动交易指令；每次发布前均需人工审核。
