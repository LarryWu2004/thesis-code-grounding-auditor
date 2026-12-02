# Thesis & Code Grounding Auditor

> **只认实物，不认文档：零文字污染 · 反 Mock/反造假 · 论文逐行代码/产物溯源审查 Skill**  
> **Zero-Text-Contamination, Anti-Mock, Line-by-Line Scientific Paper & Codebase Verification Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2ea44f.svg)](#命令行快速上手)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-SKILL.md-8A2BE2.svg)](./SKILL.md)

**简体中文（当前页）** | [English Version](#english-version) | [独立中文版 README_zh.md](./README_zh.md)

---

## 我们到底在解决什么痛点？

无论是本科/硕博毕业论文、顶会投稿论文，还是 AI 辅助开发的科研工程，一旦把“论文 + 代码仓 + 实验结果”交给普通大模型或人工粗看，最致命、最容易在答辩/审稿/复现现场翻车的，正是下面 **四大真实痛点**：

1. **痛点一：文档互证幻觉（“设计文档写了 ≠ 代码真写了”）**
   - 项目目录里往往堆满了 `README.md`、`docs/` 设计文档、开发笔记、需求说明书、甚至过时的代码注释和 Python docstring。
   - 普通 AI 审查论文时，会顺手去读设计文档或注释，看到里面写着“支持某算法 / 某并发优化 / 某容错机制”，就自信地把论文判为“核验通过”——**结果真正能跑的代码里压根没写，或者早就重构删掉了**。
2. **痛点二：代码里的 Mock、硬编码与“纸面代码”（Paperware）蒙混过关**
   - 代码仓库表面上文件齐全、测试全绿、图表精美，拆开一看却暗藏造假或半成品：
     - 评估函数接收参数却完全不用，直接 `return {"acc": 0.954}`；
     - 绘图脚本压根不读实验 JSON/CSV，直接把论文数字手写死在 `matplotlib` 数组里；
     - 论文大书特书的核心算法，躺在仓库角落里**全仓没有任何入口调用**（孤立“货架代码”）；
     - 生产/实验路径混入 `unittest.mock`、`NotImplementedError` 空壳、`time.sleep` 假装训练，或单元测试把待测核心算法本身给 mock 掉了。
   - 普通审查只看“仓库里有没有这个函数名”，结果把靠 Mock 撑起来的论文也放行了。
3. **痛点三：长论文大规模核验时的“走马观花”、漏行与细微错位**
   - 一篇论文动辄 500–3,000 行、上百个数值、几十条公式和表格。直接整篇塞给大模型，必然出现“中间遗忘”：悄悄漏审几十行、公式少个负号或夹紧边界不对、接口/数据表数量差 1 个、图表数据和正文差位，或者在润色文字时一不小心把原本核对正确的数字改错。
4. **痛点四：缺少项目产出时的“脑补放行”**
   - 有时候目录里只有“论文 + 代码”，还没有落盘的实验输出（JSON/CSV/日志）。普通 AI 往往看到代码里写了评测脚本，就脑补论文里的准确率、耗时也是真的——而不是老老实实告诉你：**哪些结论代码可证，哪些数值缺少实物产出背书**。

### 本 Skill 的破局思路：**物理隔离 + 双轨验真 + 外部硬门禁**

> **核心原则：一切文字文档（README/docs/设计文档/注释/docstring）物理禁入；论文每一行，必须拿真实可执行代码或真实落盘产物来背书。**

- **物理隔离墙（Iron Wall）**：脚本级直接拒绝读取任何 `.md`/`.txt`/`.docx`/`.pdf`/`docs/`/`README*`，并在读取源码时**剥离全部注释和 docstring 且精确保留原始行号**，让审查 Agent 只能看到真实可执行语句。
- **先验代码真伪，再审论文逐行**：Track 1 先用 **12 条确定性 AST/多语言规则** 抓出 Mock、硬编码返回、手写绘图数组、空壳桩函数、孤立死模块；Track 2 再将论文按章节自动分块、逐行拆解原子论断并做大规模溯源（支持 `.md` / `.tex` 含 `\input` / `.docx` 零依赖 / `.pdf`）。
- **大模型之外的 6 道数学硬门禁**：审查完成后必须经过确定性 Python 验证器 `verify_audit_coverage.py`——**漏审 1 行报错、引用文字文档报错、引用注释/空行报错、行号越界报错、引用的代码被 Track 1 判为 Mock/死代码则自动连坐升级为 `BACKED_BY_MOCK_OR_DEAD_CODE` 阻断**！

---

## 系统工作流架构

```mermaid
flowchart TD
    A["用户文件夹：论文 (.md/.tex/.docx/.pdf) + 项目源码 + 项目产出(可选)"] --> B["Step 1：通用零文本索引器<br/>(build_code_artifact_index.py)"]
    B --> C["Track 1：确定性 AST 代码真实性与反 Mock 审计<br/>(audit_code_authenticity.py · 12 条规则)"]
    B --> D["Step 3：多格式论文逐行提取与分块规划<br/>(extract_thesis_lines.py)"]
    D --> E["Track 2：大规模逐行原子论断溯源<br/>(强制经由 read_stripped_code.py，屏蔽全部文档/注释)"]
    C --> F["Step 5：外部确定性 6 道硬门禁与 Mock 连坐升级<br/>(verify_audit_coverage.py)"]
    E --> F
    F --> G["双引用审计报告<br/>(final-audit-report.md + code-authenticity-report.md)"]
    G --> H["Step 6：润色后数值/公式防篡改护栏<br/>(diff_guard.py)"]
```

---

## 一键安装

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

### 方式三：Claude Code（手动克隆）
```bash
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .claude/skills/thesis-code-grounding-auditor
```

> **零依赖运行**：仅需 Python **3.10+** 标准库即可运行全部 7 个脚本并解析 `.md` / `.tex` / `.docx`；仅直接审查 `.pdf` 原件时需任选安装 `pypdf` 或 `pymupdf`。

---

## 核心能力一览

### 1. Track 1：12 条代码真实性与反 Mock 规则（`audit_code_authenticity.py`）
覆盖 Python（完整 AST）、JS/TS、Go、Rust、Java、C/C++：

| 规则 | 级别 | 拦截目标 |
|---|---|---|
| `SYNTAX_OR_PARSE_ERROR` | `BLOCKER` | 源码语法错误、根本无法解析执行 |
| `MOCK_IN_PROD` | `BLOCKER` | 非测试代码混入 `unittest.mock`、`MagicMock`、`faker`、`jest.mock`、`sinon` 或 `mock_*`/`fake_*`/`stub_*`/`dummy_*` 命名 |
| `HARDCODED_RESULT_RETURN` | `BLOCKER` / `MAJOR` | 接收输入参数却完全忽略参数、直接返回硬编码常量或静态指标字典的非测试函数 |
| `EMPTY_OR_STUB_BODY` | `BLOCKER` / `MAJOR` | 非抽象函数体仅为 `pass`、`...`、`raise NotImplementedError`、`todo!()` 或 `unimplemented!()` |
| `HARDCODED_PLOT_DATA` | `BLOCKER` / `INFO` | 定量绘图脚本（`matplotlib`/`seaborn`/`plotly`）内嵌手写数值数组且不加载外部数据文件 |
| `PREBAKED_RESULT_BYPASS` | `MAJOR` | 评测脚本直接加载预置结果文件而未调用所宣称的算法 |
| `SIMULATED_SLEEP_OR_NOOP` | `BLOCKER` / `MAJOR` | 训练/求解/评测函数内调用 `time.sleep`/`asyncio.sleep` 或存在 `if False:` 死分支 |
| `SYNTHETIC_RANDOM_DATA` | `INFO` -> 人工复核 | 数据加载/评测路径调用 `np.random`/`torch.rand`/`random.uniform`（甄别固定种子随机算法与伪造数据） |
| `SILENT_EXCEPTION_FALLBACK` | `MAJOR` | 宽泛 `except: pass` 或静默返回硬编码兜底值掩盖异常 |
| `UNREACHABLE_ORPHAN_MODULE` | `MAJOR` | >=30 行可执行代码的非入口库模块在全仓从未被导入（孤立“货架代码”） |
| `DEAD_HEADLINE_DEPENDENCY` | `MAJOR` | 导入了 `torch`、`ortools`、`scipy`、`OCP`、`transformers`、`z3` 等核心库但在可执行语句中零使用 |
| `OVERMOCKED_TEST` | `INFO` -> 人工复核 | 测试文件对内部模块执行 `patch`/`monkeypatch`/`jest.mock`（防止把待测核心算法本身 mock 掉） |

### 2. Track 2：论文逐行 7 类严格裁决与可选产出策略

| 裁决标签 | 状态 | 含义与要求 |
|---|---|---|
| `CODE_VERIFIED` | 通过 | 真实、可达、非 Mock 的可执行代码直接背书（精确到 `path:line-range`） |
| `ARTIFACT_VERIFIED` | 通过 | 真实落盘的结构化实验产物直接背书（精确到 `path -> key = value`） |
| `LITERATURE_OR_COMMON` | 通过 | 外部引用文献、国标/行标、教材定义或明确局限/未来工作声明 |
| `UNGROUNDED_CLAIM` | **红灯** | 作为项目实现事实写入论文，但可执行代码与产物中均不存在（哪怕写在 `README`/`docs/` 里也判红灯） |
| `CONTRADICTS_CODE` | **红灯（阻断）** | 与可执行代码公式、常数、数量、控制流或实验产物直接冲突 |
| `BACKED_BY_MOCK_OR_DEAD_CODE` | **红灯（阻断）** | 虽有对应代码或图表，但属于 Mock、硬编码或孤立死代码（支持 Track 1 自动连坐升级） |
| `MISSING_ARTIFACT_EVIDENCE` | **红灯（严重）** | 论文报出具体实验数据或耗时，但目录无落盘产物且未经实跑复现（绝不脑补放行） |

### 3. 命令行快速上手

```bash
# 1. 构建通用零文本代码与可选产物索引
python scripts/build_code_artifact_index.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-grounding-index.json
# 若项目产出在独立目录，追加：--artifacts /path/to/outputs

# 2. 运行 Track 1 代码真实性与反 Mock 静态扫描
python scripts/audit_code_authenticity.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-authenticity-report.json \
  --md-out audit-output/code-authenticity-report.md

# 3. 安全查看去注释源码（屏蔽文档、剥离注释/docstring、保留精确原行号）
python scripts/read_stripped_code.py \
  --repo /path/to/project --file src/solver.py --start 1 --end 120

# 4. 提取论文全行账本（.md/.tex/.docx/.pdf）并按章节切分并行分块
python scripts/extract_thesis_lines.py \
  --paper /path/to/project/paper/thesis.md \
  --index audit-output/code-grounding-index.json \
  --out audit-output/paper-ledger.json \
  --chunks-dir audit-output/chunks --chunk-size 50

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

# 6. 论文修改/润色后的防篡改护栏（防止实证数字、公式或引用被意外改错）
python scripts/diff_guard.py --before thesis_v1.md --after thesis_v2.md
```

### 4. 常用 Agent 触发话术与内置对抗自测
- **直接对你的 Agent 说**：“用 `thesis-code-grounding-auditor` 对这个文件夹里的论文、项目源码和实验产出做一次零幻觉、反 Mock 的逐行实物审查，禁止参考任何设计文档和 README。”
- **零依赖对抗自测**（构造投毒仓库验证全部 6 道门禁与反 Mock 检出）：
  ```bash
  python tests/test_auditor_selftest.py
  ```
- **真实大规模项目实战检验**：已在 52,329 行可执行代码、24,000+ 数据文件（>2.2 GB）、522 行本科毕业论文的全栈 CAD + CP-SAT 项目上完成端到端实测：全仓零文本索引耗时 ~8 秒，完成 147/147（100.0%）逐行实证（`validation_error_count = 0`），并实际揪出了一处人工复查漏掉的细微超界表述（论文称保留“三维源面和源边标识”，而剥离注释后的 HLR 可执行代码实际仅绑定 `source_edge_id`）。

---

<a id="english-version"></a>

## English Version

### What Pain Points Does This Skill Solve?

When AI coding agents or busy reviewers audit an academic thesis, conference paper, or research repository, four recurring failure modes quietly break reproducibility:

1. **Circular Doc-to-Doc Hallucination (*"The docs said so" ≠ "The code does it"*)**:
   - Real repositories are full of `README.md`, `docs/`, design proposals, notes, and stale code comments/docstrings.
   - Standard LLM reviewers read those prose files and rubber-stamp unimplemented or refactored-away features as "verified."
2. **"Paperware" & Mocked Code Passing Superficial Checks**:
   - A repo can look complete and have green tests while hiding hardcoded metric returns (`def evaluate(model, data): return {"acc": 0.954}`), `matplotlib` scripts plotting hand-typed float arrays without reading any data artifact, `unittest.mock`/`NotImplementedError` stubs in production paths, over-mocked tests, or unreachable orphan ("shelfware") modules never called anywhere.
3. **Attention Decay, Skipped Lines & Numeric Drift on Long Manuscripts**:
   - Feeding a 500–3,000-line paper into a single LLM pass leads to silently skipped lines, subtle formula/bound mismatches, off-by-one counts, or corrupted numbers during subsequent prose polishing.
4. **Silent Guessing When Output Artifacts Are Missing**:
   - When a user folder contains only *paper + source code* (without persisted experiment outputs), typical LLM reviews hallucinate agreement with reported metrics instead of honestly separating code-verifiable claims from unverified experimental numbers.

### How This Skill Solves All Four

- **Zero-Text-Contamination Iron Wall**: [`scripts/read_stripped_code.py`](./scripts/read_stripped_code.py) physically blocks all prose/doc files (`.md`, `.txt`, `.docx`, `.pdf`, `docs/`, `README*`, exit code `2`) and strips every comment and Python docstring **while preserving exact 1-based line numbers**.
- **Track 1 — Deterministic Code Authenticity Audit (12 AST/Multi-Language Rules)**: [`scripts/audit_code_authenticity.py`](./scripts/audit_code_authenticity.py) scans Python, JS/TS, Go, Rust, Java, and C/C++ for mocks in prod, hardcoded returns, stub bodies, hardcoded plot arrays, pre-baked result loaders, simulated sleeps/no-ops, synthetic random data, silent catches, orphan modules, dead headline dependencies, and over-mocked tests.
- **Track 2 — Large-Scale Line-by-Line Paper Grounding (7 Verdicts)**: [`scripts/extract_thesis_lines.py`](./scripts/extract_thesis_lines.py) parses `.md`, `.tex` (recursive `\input`/`\include`), `.docx` (pure stdlib XML), and `.pdf`, auto-chunks large papers for isolated parallel subagent verification, and classifies every atomic claim into `CODE_VERIFIED`, `ARTIFACT_VERIFIED`, `LITERATURE_OR_COMMON`, `UNGROUNDED_CLAIM`, `CONTRADICTS_CODE`, `BACKED_BY_MOCK_OR_DEAD_CODE`, or `MISSING_ARTIFACT_EVIDENCE`.
- **6 Outside-the-LLM Formal Validation Gates**: [`scripts/verify_audit_coverage.py`](./scripts/verify_audit_coverage.py) mathematically enforces 100% line coverage, valid taxonomy, zero prose citations, physical file & executable non-comment line existence, automatic mock/dead-code taint escalation, and strict `PASS`/`FAIL` release gating.
- **Post-Polish Invariant Guard**: [`scripts/diff_guard.py`](./scripts/diff_guard.py) guarantees zero accidental drift in verified numbers, equations, code tokens, and citations after editing.

### Installation & Quickstart (English)

```bash
# Install via Vercel Agent Skills CLI (Claude Code, Cursor, Codex, etc.)
npx skills add LarryWu2004/thesis-code-grounding-auditor

# Or clone for Google Antigravity
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .agents/skills/thesis-code-grounding-auditor

# Run the built-in zero-dependency adversarial self-test suite
python tests/test_auditor_selftest.py
```

### Repository Structure

```text
thesis-code-grounding-auditor/
├── SKILL.md                                  # Main Agent Skill runbook & YAML frontmatter
├── README.md                                 # Bilingual documentation (Chinese-first + English)
├── README_zh.md                              # Standalone Chinese documentation
├── LICENSE                                   # MIT License
├── .github/workflows/ci.yml                  # Cross-OS Python 3.10–3.12 CI workflow
├── references/
│   ├── methodology-and-taxonomy.md           # 7-class verdicts, 12 anti-mock rules, missing-artifact policy
│   ├── large-scale-multi-agent-protocol.md   # Chunking & isolated parallel subagent verification protocol
│   └── report-schema.md                      # Verdict & compiled report JSON schemas
├── scripts/
│   ├── _common.py                            # Zero-text Iron Wall & line-number-preserving strippers
│   ├── build_code_artifact_index.py          # Universal multi-language code + optional artifact indexer
│   ├── audit_code_authenticity.py            # Deterministic AST anti-mock & anti-paperware scanner
│   ├── read_stripped_code.py                 # Safe comment/docstring-free code reader & regex searcher
│   ├── extract_thesis_lines.py               # Multi-format (.md/.tex/.docx/.pdf) extractor & chunk planner
│   ├── verify_audit_coverage.py              # Formal 6-gate validator, mock-taint escalator & compiler
│   └── diff_guard.py                         # Post-polish invariant guard
└── tests/
    └── test_auditor_selftest.py              # Zero-dependency adversarial end-to-end test suite
```

### Methodological Lineage & License
Inspired by **FActScore / SAFE** (atomic decompose-then-verify), **FactReview / PaperBench** (execution- & artifact-grounded review), and **RepoAudit** (repository-level code auditing + formal validator).  
Released under the [MIT License](./LICENSE) © 2026 Leyan Wu.
