# Thesis & Code Grounding Auditor（论文-代码零幻觉实物溯源审查 Skill）

> **只认实物，不认文档：零文字污染 · 反 Mock/反造假 · 论文逐行代码/产物溯源审查 Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2ea44f.svg)](#命令行快速上手)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-SKILL.md-8A2BE2.svg)](./SKILL.md)

[双语主页 README.md](./README.md) | [English Version](./README.md#english-version) | **独立简体中文版**

---

## 我们到底在解决什么痛点？

无论是本科/硕博毕业论文、顶会投稿论文，还是 AI 辅助开发的科研工程，一旦把“论文 + 代码仓 + 实验结果”交给普通大模型或人工粗看，最致命、最容易在答辩/审稿/复现现场翻车的，正是下面 **四大真实痛点**：

1. **痛点一：文档互证幻觉（“设计文档写了 ≠ 代码真写了”）**
   - 项目目录里往往堆满了 `README.md`、`docs/` 设计文档、开发笔记、需求说明书、甚至过时的代码注释和 Python docstring。
   - 普通 AI 审查论文时，会顺手去读设计文档或注释，看到里面写着“支持某算法 / 某并发优化 / 某容错机制”，就自信地把论文判为“核验通过”——**结果真正能跑的代码里压根没写，或者早就重构删掉了**。
2. **痛点二：代码里的 Mock、硬编码与“纸面代码”（Paperware）蒙混过关**
   - 代码仓库表面上文件齐全、测试全绿、图表精美，拆开一看却暗藏造假或半成品：评估函数忽略入参直接 `return {"acc": 0.954}`、绘图脚本不读实验 JSON 直接把论文数字手写死在数组里、核心算法躺在仓库角落无人调用（孤立“货架代码”）、生产路径混入 `unittest.mock` / `NotImplementedError` 空壳，或测试把待测核心算法本身给 mock 掉了。
3. **痛点三：长论文大规模核验时的“走马观花”、漏行与细微错位**
   - 一篇论文动辄 500–3,000 行、上百个数值、几十条公式和表格。直接整篇塞给大模型必然出现“中间遗忘”：漏审几十行、公式符号或边界差一点、路由/表数量差 1 个，或者润色文字时不小心把实证数字改错。
4. **痛点四：缺少项目产出时的“脑补放行”**
   - 当目录里只有“论文 + 代码”而没有实验产出（JSON/CSV/日志）时，普通 AI 往往脑补论文指标为真，而不是明确区分“哪些代码可证、哪些数值缺少实物产出背书”。

### 本 Skill 的解法：**只认实物，不认废话**

面向任意包含**「论文（`.md`/`.tex`/`.docx`/`.pdf`）+ 项目代码 + 可选项目产出」**的文件夹，构建**物理隔离文字文档 + AST 反 Mock 扫描 + 大规模逐行拆解审查 + 6 道大模型外部数学硬门禁**的双轨核验体系，确保论文每一行都有真实可执行代码或真实落盘产物的实物背书。

---

## 系统架构

```mermaid
flowchart TD
    A["用户文件夹：论文 (.md/.tex/.docx/.pdf) + 项目源码 + 项目产出(可选)"] --> B["Step 1：通用零文本索引器<br/>(build_code_artifact_index.py)"]
    B --> C["Track 1：确定性 AST 代码真实性与反 Mock 审计<br/>(audit_code_authenticity.py · 12 类规则)"]
    B --> D["Step 3：多格式论文逐行提取与分块规划<br/>(extract_thesis_lines.py)"]
    D --> E["Track 2：大规模逐行原子论断溯源<br/>(强制经由 read_stripped_code.py，屏蔽全部文档/注释)"]
    C --> F["Step 5：外部确定性 6 道硬门禁与 Mock 连坐升级<br/>(verify_audit_coverage.py)"]
    E --> F
    F --> G["双引用审计报告<br/>(final-audit-report.md + code-authenticity-report.md)"]
    G --> H["Step 6：润色后防篡改护栏<br/>(diff_guard.py)"]
```

---

## 核心能力

### 1. 物理级“零文字文档污染”隔离墙（Iron Wall）
- **物理屏蔽**一切 `*.md`、`*.txt`、`*.rst`、`*.docx`、`*.pdf`、`*.pptx`、`docs/`、`design/`、`notes/`、`wiki/`、`README*`、`CHANGELOG*`、`AGENTS.md`、`CLAUDE.md`、`CONTEXT.md` 及 git 提交记录，严禁将其作为项目实现证据。
- **[`scripts/read_stripped_code.py`](./scripts/read_stripped_code.py)** 对文字文档直接以退出码 `2` 拒绝读取；对源码剥离全部注释（`#`、`//`、`/* */`、`--`）和 Python docstring，同时**严格保留原始 1-based 行号**（`L0042 | ...`），让审查 Agent 只能看到真实可执行语句。

### 2. Track 1：代码真实性与反 Mock 静态审计（12 条确定性规则）
在信任代码作为论文背书之前，[`scripts/audit_code_authenticity.py`](./scripts/audit_code_authenticity.py) 覆盖 Python（完整 AST）、JS/TS、Go、Rust、Java、C/C++：

| 规则 | 级别 | 检出目标 |
|---|---|---|
| `SYNTAX_OR_PARSE_ERROR` | `BLOCKER` | 源码存在语法错误、根本无法解析执行 |
| `MOCK_IN_PROD` | `BLOCKER` | 非测试代码中混入 `unittest.mock`、`MagicMock`、`faker`、`jest.mock`、`sinon` 或 `mock_*`/`fake_*`/`stub_*`/`dummy_*` 命名 |
| `HARDCODED_RESULT_RETURN` | `BLOCKER` / `MAJOR` | 接收输入参数却完全忽略参数、直接返回硬编码常量或静态指标字典的非测试函数 |
| `EMPTY_OR_STUB_BODY` | `BLOCKER` / `MAJOR` | 非抽象函数体仅为 `pass`、`...`、`raise NotImplementedError`、`todo!()` 或 `unimplemented!()` |
| `HARDCODED_PLOT_DATA` | `BLOCKER` / `INFO` | 绘图脚本（`matplotlib`/`seaborn`/`plotly`）内嵌手写数值数组却未加载任何外部数据产物 |
| `PREBAKED_RESULT_BYPASS` | `MAJOR` | 评测脚本直接读取预置结果文件而未调用所宣称的模型或算法 |
| `SIMULATED_SLEEP_OR_NOOP` | `BLOCKER` / `MAJOR` | 训练/求解/评测函数内调用 `time.sleep`/`asyncio.sleep` 或存在 `if False:` 死分支 |
| `SYNTHETIC_RANDOM_DATA` | `INFO` -> 人工复核 | 数据加载/评测路径调用 `np.random`/`torch.rand`/`random.uniform`（区分合法固定种子随机算法与伪造合成数据） |
| `SILENT_EXCEPTION_FALLBACK` | `MAJOR` | 宽泛 `except: pass` 或静默返回硬编码兜底值掩盖运行错误 |
| `UNREACHABLE_ORPHAN_MODULE` | `MAJOR` | >=30 行可执行代码的非入口库模块在全仓从未被任何文件导入（孤立“货架代码”） |
| `DEAD_HEADLINE_DEPENDENCY` | `MAJOR` | 导入了 `torch`、`ortools`、`scipy`、`OCP`、`transformers`、`z3` 等核心库但在可执行语句中零调用 |
| `OVERMOCKED_TEST` | `INFO` -> 人工复核 | 测试文件对内部模块执行 `patch`/`monkeypatch`/`jest.mock`（防止把待测核心算法本身 mock 掉） |

### 3. Track 2：大规模论文逐行溯源与 7 类裁决体系
- **多格式零依赖解析**（[`scripts/extract_thesis_lines.py`](./scripts/extract_thesis_lines.py)）：原生支持 Markdown（`.md`）、LaTeX（`.tex`，递归展开 `\input`/`\include` 并保留原始 `file:line`）、Word（`.docx`，纯 Python 标准库 `zipfile` + XML 解析）以及 PDF（`.pdf`，需 `pypdf`/`pymupdf`/`pdfplumber` 任一）。
- **大规模自动分块与并行协议**：长论文自动按章节切分（`audit-output/chunks/chunk_01.json ... chunk_KK.json`），配套多子代理隔离审查规范（[`large-scale-multi-agent-protocol.md`](./references/large-scale-multi-agent-protocol.md)）。
- **严格 7 类裁决**：
  - `CODE_VERIFIED`（通过）：真实、可达、非 Mock 的可执行代码背书（`path:line-range`）
  - `ARTIFACT_VERIFIED`（通过）：真实落盘的结构化实验产物背书（`path -> key = value`）
  - `LITERATURE_OR_COMMON`（通过）：外部引用文献、国标/行标、教材定义或明确局限/未来工作声明
  - `UNGROUNDED_CLAIM`（红灯）：作为项目事实写入论文，但可执行代码与产物中均不存在
  - `CONTRADICTS_CODE`（红灯 / 阻断）：与代码公式、常数、数量、控制流或产物数值直接冲突
  - `BACKED_BY_MOCK_OR_DEAD_CODE`（红灯 / 阻断）：虽有对应代码或图表，但属于 Mock、硬编码或孤立死代码
  - `MISSING_ARTIFACT_EVIDENCE`（红灯 / 严重）：论文报出具体实验数据或耗时，但目录中无任何落盘产物且未经实跑复现

### 4. 大模型外部的 6 道确定性数学门禁
[`scripts/verify_audit_coverage.py`](./scripts/verify_audit_coverage.py) 在 LLM 之外强制校验审计结果：
1. **100% 实质行覆盖门禁**：漏审任意一行立即报 `COVERAGE_GAP` 失败。
2. **7 类裁决合法性门禁**：拒绝任何非法裁决标签。
3. **零文字文档引用门禁**：引用 `README.md`、`docs/` 或论文自身立即报 `ZERO_TEXT_CONTAMINATION`。
4. **物理存在与非注释可执行行门禁**：校验每条 `file:line` 文件存在、行号不越界，且剥离注释/docstring 后确含可执行代码。
5. **Mock / 死代码自动连坐升级门禁**：若某条论断引用的代码文件在 Track 1 被标为 BLOCKER Mock/硬编码/空壳/孤立模块，验证器自动将其升级为 `BACKED_BY_MOCK_OR_DEAD_CODE`。
6. **自动编译双引用报告与放行判定**：仅当 0 验证器错误、0 红灯、0 代码阻断时输出 `PASS`。

---

## 安装方式

```bash
# Vercel Agent Skills CLI（兼容 Claude Code / Cursor / Codex 等）
npx skills add LarryWu2004/thesis-code-grounding-auditor

# Google Antigravity（项目级）
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .agents/skills/thesis-code-grounding-auditor

# Claude Code（手动）
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .claude/skills/thesis-code-grounding-auditor
```

---

## 命令行快速上手

```bash
# 1. 构建通用零文本代码与可选产物索引
python scripts/build_code_artifact_index.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-grounding-index.json

# 2. 运行 Track 1 代码真实性与反 Mock 静态扫描
python scripts/audit_code_authenticity.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-authenticity-report.json \
  --md-out audit-output/code-authenticity-report.md

# 3. 安全查看去注释源码
python scripts/read_stripped_code.py \
  --repo /path/to/project --file src/solver.py --start 1 --end 120

# 4. 提取论文全行账本并切分并行分块
python scripts/extract_thesis_lines.py \
  --paper /path/to/project/paper/thesis.md \
  --index audit-output/code-grounding-index.json \
  --out audit-output/paper-ledger.json \
  --chunks-dir audit-output/chunks --chunk-size 50

# 5. 运行外部 6 道硬门禁并编译最终双引用报告
python scripts/verify_audit_coverage.py \
  --repo /path/to/project \
  --ledger audit-output/paper-ledger.json \
  --verdicts audit-output/verdicts \
  --code-audit audit-output/code-authenticity-report.json \
  --index audit-output/code-grounding-index.json \
  --paper /path/to/project/paper/thesis.md \
  --out-json audit-output/final-audit-report.json \
  --out-md audit-output/final-audit-report.md

# 6. 论文润色后的防篡改护栏
python scripts/diff_guard.py --before thesis_v1.md --after thesis_v2.md
```

---

## 许可证

[MIT](./LICENSE) © 2026 Leyan Wu
