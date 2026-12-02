# Thesis & Code Grounding Auditor（论文-代码零幻觉实物溯源审查 Skill）

> **零文字文档污染 · 反 Mock/反造假 · 逐行实物背书 · 外部确定性门禁校验**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2ea44f.svg)](#命令行快速上手)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-SKILL.md-8A2BE2.svg)](./SKILL.md)

[English](./README.md) | **简体中文**

---

## 为什么需要这个 Skill？

当 AI 编程助手审查学位论文、科研论文或配套代码仓库时，普遍存在两类最致命的失效模式：

1. **文档互证幻觉（Circular Doc-to-Doc Hallucination）**：Agent 顺手读取了项目里的 `README.md`、`docs/` 设计文档、开发笔记甚至代码注释/docstring，把“设计文档里写过但代码从未实现”的功能误判为已实现。
2. **“纸面代码 / Mock 造假”（Paperware & Mocked Code）**：仓库里确实存在同名函数或脚本，但函数其实忽略了输入参数直接 `return {"acc": 0.98}`、绘图脚本手写死数组而不读实验数据、或者核心算法躺在全仓无人导入的孤立死模块里。

**Thesis & Code Grounding Auditor** 面向任意包含**「论文（`.md`/`.tex`/`.docx`/`.pdf`）+ 项目代码 + 可选项目产出」**的文件夹，构建了一套**物理隔离文字文档 + AST 反 Mock 扫描 + 大规模逐行拆解审查 + 6 道大模型外部数学硬门禁**的双轨核验体系，确保论文每一行都有真实可执行代码或真实落盘产物的实物背书。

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

### 4. 可选项目产出的诚实处理策略
- **当目录包含项目产出**（`.json`/`.jsonl`/`.csv`/`.tsv`/`.sqlite`/图片/模型资产）：逐项核对每个正文与表格数值，并回溯绘图脚本确认图表非手写死数组。
- **当目录不含项目产出（可选缺失）**：代码架构、公式、接口、数据库表与常数依然逐行实证；凡未经产物或实跑证实的具体实验数值，一律如实标为 `MISSING_ARTIFACT_EVIDENCE`，绝不凭空放行。

### 5. 大模型外部的 6 道确定性数学门禁
[`scripts/verify_audit_coverage.py`](./scripts/verify_audit_coverage.py) 在 LLM 之外强制校验审计结果：
1. **100% 实质行覆盖门禁**：漏审任意一行立即报 `COVERAGE_GAP` 失败。
2. **7 类裁决合法性门禁**：拒绝任何非法裁决标签。
3. **零文字文档引用门禁**：引用 `README.md`、`docs/` 或论文自身立即报 `ZERO_TEXT_CONTAMINATION`。
4. **物理存在与非注释可执行行门禁**：校验每条 `file:line` 文件存在、行号不越界，且剥离注释/docstring 后确含可执行代码（`COMMENT_OR_BLANK_CITATION` 可瞬间抓出注释行引用或行号漂移）。
5. **Mock / 死代码自动连坐升级门禁**：若某条论断引用的代码文件在 Track 1 被标为 BLOCKER Mock/硬编码/空壳/孤立模块，验证器自动将其升级为 `BACKED_BY_MOCK_OR_DEAD_CODE`。
6. **自动编译双引用报告与放行判定**：仅当 0 验证器错误、0 红灯、0 代码阻断时输出 `PASS`。

---

## 安装方式

### 方式一：Vercel Agent Skills CLI（推荐，兼容 Claude Code / Cursor / Codex 等）
```bash
npx skills add LarryWu2004/thesis-code-grounding-auditor
```

### 方式二：Google Antigravity（项目级或全局）
```bash
# 项目级安装
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .agents/skills/thesis-code-grounding-auditor

# 或全局安装
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git ~/.gemini/config/skills/thesis-code-grounding-auditor
```

### 方式三：Claude Code（手动）
```bash
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .claude/skills/thesis-code-grounding-auditor
```

> **环境要求**：仅需 Python **3.10+** 标准库（零第三方依赖即可运行全部脚本并解析 `.md`/`.tex`/`.docx`；仅直接审查 `.pdf` 时需安装 `pypdf` 或 `pymupdf`）。

---

## 常用触发话术示例

- “用 `thesis-code-grounding-auditor` 对我的毕业设计（论文 `paper/thesis.md` + 全仓代码 + `data/` 实验产出）做一次零幻觉、反 Mock 的逐行实物审查。”
- “只给了论文 `.docx` 和项目源码，没有实验产出文件夹，请严格审计哪些论断有代码背书、哪些缺少实验产物。”
- “对这篇 LaTeX 论文（`paper/main.tex`）和代码做大规模核验，禁止参考 `README.md` 和 `docs/`。”
- “论文润色完成后，用 `diff_guard.py` 校验所有实证数字、公式和引用编号是否完好无损。”

---

## 命令行快速上手

```bash
# 1. 构建通用零文本代码与可选产物索引
python scripts/build_code_artifact_index.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-grounding-index.json
# 若项目产出在独立目录，可追加：--artifacts /path/to/outputs

# 2. 运行 Track 1 代码真实性与反 Mock 静态扫描
python scripts/audit_code_authenticity.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-authenticity-report.json \
  --md-out audit-output/code-authenticity-report.md

# 3. 安全查看去注释源码（屏蔽文档、剥离注释/docstring、保留精确原行号）
python scripts/read_stripped_code.py \
  --repo /path/to/project \
  --file src/solver.py --start 1 --end 120

# 4. 提取论文全行账本（支持 .md/.tex/.docx/.pdf）并自动规划并行分块
python scripts/extract_thesis_lines.py \
  --paper /path/to/project/paper/thesis.md \
  --index audit-output/code-grounding-index.json \
  --out audit-output/paper-ledger.json \
  --chunks-dir audit-output/chunks \
  --chunk-size 50

# 5. 运行外部确定性 6 道硬门禁并编译最终双引用报告
python scripts/verify_audit_coverage.py \
  --repo /path/to/project \
  --ledger audit-output/paper-ledger.json \
  --verdicts audit-output/verdicts \
  --code-audit audit-output/code-authenticity-report.json \
  --index audit-output/code-grounding-index.json \
  --paper /path/to/project/paper/thesis.md \
  --out-json audit-output/final-audit-report.json \
  --out-md audit-output/final-audit-report.md

# 6. 论文修改/润色后的数值与公式防篡改校验
python scripts/diff_guard.py --before thesis_v1.md --after thesis_v2.md
```

---

## 自测与实战验证

### 内置对抗性投毒自测
零依赖一键运行完整对抗测试（构造含伪造 `README.md`、硬编码返回指标、`unittest.mock` 混入生产、`NotImplementedError` 空壳、手写数组绘图脚本、孤立死模块、`.md`/`.tex`/`.docx` 论文、故意引用注释行与漏行的投毒仓库）：

```bash
python tests/test_auditor_selftest.py
```

### 真实大规模项目压测
已在真实全栈 CAD + CP-SAT 毕业设计项目（**52,329 行可执行代码**、128 Python / 106 JS-TS / 26 SQL、24,000+ 文件 / >2.2 GB 数据资产、522 行学位论文）完成端到端实测：
- 全仓零文本索引仅耗时 **~8 秒**；
- Track 1 静态扫描在 5.2 万行代码中仅输出 **9 条高信噪比告警**并检出 4 处残留未用 import；
- Track 2 完成 **147/147（100.0%）** 逐行溯源与 `validation_error_count = 0` 形式化验证，并实际捕获了一处此前人工复查未察觉的细微表述超界（论文写保留“三维源面和源边标识”，而去注释可执行 HLR 代码实际仅绑定 `source_edge_id`）。

---

## 许可证

[MIT](./LICENSE) © 2026 Leyan Wu
