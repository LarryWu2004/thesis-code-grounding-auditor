# Thesis & Code Grounding Auditor

> **Zero-Text-Contamination, Anti-Mock, Line-by-Line Scientific Paper & Codebase Verification Skill**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-2ea44f.svg)](#cli-quickstart)
[![Agent Skills Standard](https://img.shields.io/badge/Agent%20Skills-SKILL.md-8A2BE2.svg)](./SKILL.md)

**English** | [简体中文](./README_zh.md)

---

## Why This Skill Exists

When AI coding agents review an academic thesis, technical paper, or research repository, two silent failure modes routinely ruin the audit:

1. **Circular Doc-to-Doc Hallucination**: The agent reads `README.md`, `docs/design.md`, architecture notes, or misleading code comments/docstrings instead of real executable code—rubber-stamping unimplemented features because *"the docs said so."*
2. **"Paperware" & Mocked Code**: A symbol or script exists in the repository, so a superficial audit marks the paper as "verified"—even though the function ignores its arguments and returns a hardcoded metric dict, the plotting script embeds hand-typed float arrays, or the algorithm lives in an unreachable orphan module never invoked anywhere.

**Thesis & Code Grounding Auditor** eliminates both failure modes by combining an **Iron Wall** (physically blocking all prose files and stripping every comment/docstring while preserving exact line numbers), a **deterministic AST anti-mock scanner**, **large-scale section-chunked line-by-line claim verification**, and **6 outside-the-LLM formal validation gates**.

---

## Architecture Overview

```mermaid
flowchart TD
    A["User Folder: Paper (.md / .tex / .docx / .pdf) + Project Code + Optional Outputs"] --> B["Step 1: Universal Zero-Text Indexer<br/>(build_code_artifact_index.py)"]
    B --> C["Track 1: Deterministic AST Anti-Mock Audit<br/>(audit_code_authenticity.py · 12 Rules)"]
    B --> D["Step 3: Multi-Format Paper Extractor & Chunk Planner<br/>(extract_thesis_lines.py)"]
    D --> E["Track 2: Line-by-Line Atomic Claim Verification<br/>(Isolated via read_stripped_code.py — Zero Docs/Comments)"]
    C --> F["Step 5: Formal 6-Gate Validator & Mock-Taint Escalator<br/>(verify_audit_coverage.py)"]
    E --> F
    F --> G["Dual-Reference Reports<br/>(final-audit-report.md + code-authenticity-report.md)"]
    G --> H["Step 6: Post-Polish Invariant Guard<br/>(diff_guard.py)"]
```

---

## Key Features

### 1. Zero-Text-Contamination Iron Wall
- **Physically blocks** all `*.md`, `*.txt`, `*.rst`, `*.docx`, `*.pdf`, `*.pptx`, `docs/`, `design/`, `notes/`, `wiki/`, `README*`, `CHANGELOG*`, `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`, and git history from serving as evidence.
- **[`scripts/read_stripped_code.py`](./scripts/read_stripped_code.py)** refuses prose files with exit code `2` and strips all comments (`#`, `//`, `/* */`, `--`) and Python docstrings **while preserving exact 1-based line numbers** (`L0042 | ...`), so agents can never be fooled by stale or fabricated comments.

### 2. Track 1 — Deterministic Code Authenticity & Anti-Mock Audit (12 Rules)
Before trusting any codebase as an oracle for a paper, [`scripts/audit_code_authenticity.py`](./scripts/audit_code_authenticity.py) scans Python (full AST), JS/TS, Go, Rust, Java, and C/C++ for:

| Rule | Severity | What It Detects |
|---|---|---|
| `SYNTAX_OR_PARSE_ERROR` | `BLOCKER` | Source file fails parsing/compilation |
| `MOCK_IN_PROD` | `BLOCKER` | `unittest.mock`, `MagicMock`, `faker`, `jest.mock`, `sinon`, or `mock_*`/`fake_*`/`stub_*`/`dummy_*` symbols in non-test code |
| `HARDCODED_RESULT_RETURN` | `BLOCKER` / `MAJOR` | Non-test function accepting parameters that ignores all inputs and returns static literals or hardcoded metric dicts |
| `EMPTY_OR_STUB_BODY` | `BLOCKER` / `MAJOR` | Non-abstract function whose body is only `pass`, `...`, `raise NotImplementedError`, `todo!()`, or `unimplemented!()` |
| `HARDCODED_PLOT_DATA` | `BLOCKER` / `INFO` | Quantitative chart script (`matplotlib`/`seaborn`/`plotly`) embedding inline numeric arrays without reading computed data artifacts |
| `PREBAKED_RESULT_BYPASS` | `MAJOR` | Evaluation/benchmark script reading pre-computed results files without invoking the claimed algorithm |
| `SIMULATED_SLEEP_OR_NOOP` | `BLOCKER` / `MAJOR` | `time.sleep`/`asyncio.sleep` inside compute/training/eval functions, or dead `if False:` blocks |
| `SYNTHETIC_RANDOM_DATA` | `INFO` -> review | `np.random`/`torch.rand`/`random.uniform` in data/eval paths (requires verifying seeded stochasticity vs fabricated data) |
| `SILENT_EXCEPTION_FALLBACK` | `MAJOR` | Broad `except: pass` or silent constant return masking runtime failures |
| `UNREACHABLE_ORPHAN_MODULE` | `MAJOR` | Substantive non-test library module (>=30 exec LOC) never imported anywhere in the repo ("shelfware") |
| `DEAD_HEADLINE_DEPENDENCY` | `MAJOR` | Claimed headline library (`torch`, `ortools`, `scipy`, `OCP`, `transformers`, `z3`, etc.) imported yet never referenced |
| `OVERMOCKED_TEST` | `INFO` -> review | Test file patching/mocking internal modules (requires confirming core algorithms aren't mocked away) |

### 3. Track 2 — Large-Scale Line-by-Line Paper Grounding (7 Verdicts)
- **Multi-format zero-dependency ingestion** ([`scripts/extract_thesis_lines.py`](./scripts/extract_thesis_lines.py)):
  - Markdown (`.md`)
  - LaTeX (`.tex` with recursive `\input{}` / `\include{}` resolution preserving exact `file:line`)
  - Word (`.docx` parsed via pure stdlib `zipfile` + XML—no `python-docx` required)
  - PDF (`.pdf` via `pymupdf` / `pypdf` / `pdfplumber` if installed)
- **Scale-adaptive chunking**: Automatically splits long theses (500–3,000+ lines) into section-aligned chunks (`audit-output/chunks/chunk_01.json ... chunk_KK.json`) for parallel isolated subagent auditing.
- **Strict 7-Class Verdict Taxonomy**:
  - `CODE_VERIFIED` (PASS) — backed by real, reachable, non-mock executable code (`path:line-range`)
  - `ARTIFACT_VERIFIED` (PASS) — backed by real persisted structured output (`path -> key = value`)
  - `LITERATURE_OR_COMMON` (PASS) — external cited literature, standards, textbook math, or explicit future work
  - `UNGROUNDED_CLAIM` (RED FLAG) — stated as a project fact yet absent from executable code and artifacts
  - `CONTRADICTS_CODE` (RED FLAG / BLOCKER) — conflicts with code formulas, constants, counts, control flow, or artifacts
  - `BACKED_BY_MOCK_OR_DEAD_CODE` (RED FLAG / BLOCKER) — matching code/plot exists but is mocked, hardcoded, or dead orphan code
  - `MISSING_ARTIFACT_EVIDENCE` (RED FLAG / MAJOR) — reports concrete experimental numbers while no persisted output artifact exists

### 4. Honest Handling of Optional Project Outputs
Project outputs/artifacts are **optional**:
- **When outputs are present** (`.json`, `.jsonl`, `.csv`, `.tsv`, `.sqlite`, `.db`, `.png`, `.svg`, `.step`, `.pt`, etc.): every reported number, table cell, and chart is cross-checked against disk artifacts and their generator scripts.
- **When outputs are absent**: code architecture, formulas, APIs, schemas, and constants are still fully verified, while unexecuted experimental metrics are honestly marked `MISSING_ARTIFACT_EVIDENCE` rather than guessed.

### 5. Six Formal Deterministic Gates Outside the LLM Loop
[`scripts/verify_audit_coverage.py`](./scripts/verify_audit_coverage.py) mathematically validates the audit before any report is accepted:
1. **100% Claim-Bearing Coverage Gate** — skipping even a single substantive line fails with `COVERAGE_GAP`.
2. **Strict Taxonomy Gate** — rejects any verdict outside the 7 canonical classes.
3. **Zero-Text-Contamination Gate** — blocks any citation to prose/doc files (`README.md`, `docs/`, target paper, etc.).
4. **Physical Existence & Executable Non-Comment Line Gate** — confirms every cited `file:line` exists, is within bounds, and contains **actual executable code** after stripping comments/docstrings (`COMMENT_OR_BLANK_CITATION` catches comment-only or shifted line numbers).
5. **Automatic Mock/Dead-Code Escalation Gate** — if a `CODE_VERIFIED` or `ARTIFACT_VERIFIED` claim cites a file/line tainted by a Track 1 BLOCKER mock/stub/hardcoded/orphan defect, the validator automatically escalates it to `BACKED_BY_MOCK_OR_DEAD_CODE`.
6. **Release Gate & Dual-Reference Compilation** — outputs `PASS` only when 0 validation errors, 0 red flags, and 0 code blockers remain.

---

## Installation

### Option 1: Vercel Agent Skills CLI (Recommended — works with Claude Code, Cursor, Codex, etc.)
```bash
npx skills add LarryWu2004/thesis-code-grounding-auditor
```

### Option 2: Google Antigravity (Workspace or Global)
```bash
# Workspace-level
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .agents/skills/thesis-code-grounding-auditor

# Or global
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git ~/.gemini/config/skills/thesis-code-grounding-auditor
```

### Option 3: Claude Code (Manual)
```bash
git clone https://github.com/LarryWu2004/thesis-code-grounding-auditor.git .claude/skills/thesis-code-grounding-auditor
```

> **Requirements**: Python **3.10+** standard library only (zero `pip install` needed for `.md`, `.tex`, `.docx`, and all code/artifact scripts; optional `pypdf` or `pymupdf` only if auditing `.pdf` manuscripts directly).

---

## Example Prompts (How to Trigger in Your Agent)

- *"Use `thesis-code-grounding-auditor` to audit my thesis (`paper/thesis.md`) against the codebase and experiment outputs in `results/`. Flag every hallucination, mismatch, or mock."*
- *"Run a zero-text-contamination code authenticity and paper grounding audit on this folder (note: no experiment output artifacts are included yet)."*
- *"Audit our camera-ready LaTeX paper (`paper/main.tex`) line-by-line against `src/` and `artifacts/`, ignoring `README.md` and `docs/`."*
- *"Before polishing Chapter 4–6, verify all numbers and guard them with `diff_guard.py`."*

---

## CLI Quickstart (Standalone Usage)

```bash
# 1. Build universal zero-text code & optional artifact index
python scripts/build_code_artifact_index.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-grounding-index.json
# Optional if outputs are outside the repo: add --artifacts /path/to/outputs

# 2. Run Track 1 deterministic anti-mock & code authenticity scan
python scripts/audit_code_authenticity.py \
  --repo /path/to/project \
  --paper /path/to/project/paper/thesis.md \
  --out audit-output/code-authenticity-report.json \
  --md-out audit-output/code-authenticity-report.md

# 3. Inspect source code safely (blocks prose, strips comments/docstrings, preserves line numbers)
python scripts/read_stripped_code.py \
  --repo /path/to/project \
  --file src/solver.py --start 1 --end 120

# 4. Extract every paper line/unit (.md / .tex / .docx / .pdf) and plan large-scale chunks
python scripts/extract_thesis_lines.py \
  --paper /path/to/project/paper/thesis.md \
  --index audit-output/code-grounding-index.json \
  --out audit-output/paper-ledger.json \
  --chunks-dir audit-output/chunks \
  --chunk-size 50

# 5. Validate 100% coverage, executable non-comment citations & mock-taint escalation
python scripts/verify_audit_coverage.py \
  --repo /path/to/project \
  --ledger audit-output/paper-ledger.json \
  --verdicts audit-output/verdicts \
  --code-audit audit-output/code-authenticity-report.json \
  --index audit-output/code-grounding-index.json \
  --paper /path/to/project/paper/thesis.md \
  --out-json audit-output/final-audit-report.json \
  --out-md audit-output/final-audit-report.md

# 6. Guard verified numbers, equations, code tokens & citations during subsequent polishing
python scripts/diff_guard.py --before thesis_v1.md --after thesis_v2.md
```

---

## Verification & Benchmarks

### Built-in Adversarial Self-Test Suite
Run the zero-dependency test suite (which constructs a poisoned repository with fake `README.md`, hardcoded metric return, `unittest.mock` in prod, `NotImplementedError` stub, hardcoded matplotlib plot arrays, orphan shelfware module, `.md`/`.tex`/`.docx` papers, comment-line citations, and skipped lines):

```bash
python tests/test_auditor_selftest.py
```

### Real-World Stress Test
Battle-tested on a full-stack CAD + CP-SAT undergraduate thesis repository (**52,329 executable LOC**, 128 Python / 106 JS-TS / 26 SQL files, 24,000+ dataset/artifact files totaling >2.2 GB, 522-line thesis):
- Full zero-text indexing completed in **~8 seconds**.
- Track 1 static scan surfaced only **9 high-signal items** across 52k LOC (zero noise) and identified 4 residual unused imports.
- Track 2 achieved **147/147 (100.0%) line coverage** (`validation_error_count = 0`) and caught a subtle real contradiction missed by prior manual review (claiming per-line 3D source face IDs where executable HLR code only attaches `source_edge_id`).

---

## Repository Structure

```text
thesis-code-grounding-auditor/
├── SKILL.md                                  # Main Agent Skill runbook & YAML frontmatter
├── README.md                                 # English documentation
├── README_zh.md                              # Chinese documentation
├── LICENSE                                   # MIT License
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

---

## Methodological Lineage

Inspired by recent research on evidence-grounded scientific verification and autonomous code auditing:
- **Decompose-Then-Verify**: FActScore / SAFE atomic claim decomposition
- **Execution- & Artifact-Grounded Review**: FactReview / PaperBench
- **Repository-Level Code Auditing & Formal Validators**: RepoAudit + deterministic AST guardrails

## License

[MIT](./LICENSE) © 2026 Leyan Wu
