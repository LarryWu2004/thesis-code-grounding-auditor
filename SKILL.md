---
name: thesis-code-grounding-auditor
description: >-
  Strict zero-text-contamination paper-and-code grounding auditor for any project folder containing a
  paper/thesis (.md, .tex, .docx, .pdf), executable source code, and optional project outputs/artifacts.
  Performs dual verification: (1) deterministic AST & multi-language Code Authenticity Audit to detect
  mocks, stubs, hardcoded returns, hardcoded plotting arrays, pre-baked result bypasses, synthetic fake
  data, silent error swallowing, over-mocked tests, and unreachable orphan code; and (2) large-scale
  line-by-line Paper Grounding Audit verifying every substantive line strictly against comment-stripped
  executable code and real persisted artifacts—physically blocking all prose docs (README, docs/, design
  notes, Markdown, comments, docstrings) to eliminate hallucinations and circular doc-to-doc evidence.
  Use when auditing a paper/thesis and its codebase for hallucinations, errors, mocks, fake results,
  or ungrounded claims; verifying every paper line has physical code/artifact backing; or guarding
  verified numbers during polishing.
license: MIT
metadata:
  version: 2.0.0
  category: research-verification
  tags: paper-audit, code-audit, anti-hallucination, anti-mock, reproducibility, grounding, AST
---

# Thesis & Code Grounding Auditor (Zero-Text-Contamination + Anti-Mock)

Audit both **the codebase** (no mocks, stubs, hardcoded results, fake plots, or dead paperware) and **every single line of the paper/thesis** (100% backed by real executable code or real persisted project outputs—never by design docs, READMEs, comments, docstrings, or imagination).

> Read detailed rules and schemas on demand:
> - Verdict taxonomy, 12 anti-mock rules & missing-artifact policy: [methodology-and-taxonomy.md](./references/methodology-and-taxonomy.md)
> - Large-scale chunked multi-agent execution protocol: [large-scale-multi-agent-protocol.md](./references/large-scale-multi-agent-protocol.md)
> - Exact JSON verdict & report schemas: [report-schema.md](./references/report-schema.md)

---

## Iron Rules (Non-Negotiable)

1. **Zero-Text-Contamination Iron Wall**:
   - **ALLOWED EVIDENCE**: Executable source code (`.py`, `.ts`, `.tsx`, `.js`, `.jsx`, `.sql`, `.go`, `.rs`, `.java`, `.c`, `.cpp`, etc.), dependency manifests (`pyproject.toml`, `package.json`, `requirements*.txt`, `Cargo.toml`, `go.mod`), executable tests, persisted structured artifacts (`.json`, `.jsonl`, `.csv`, `.tsv`, `.sqlite`, `.db`), verified binary/model/figure assets, and freshly executed command/test outputs.
   - **PHYSICALLY FORBIDDEN**: All `*.md`, `*.txt`, `*.rst`, `*.docx`, `*.pdf`, `*.pptx`, `docs/`, `design/`, `notes/`, `wiki/`, `README*`, `CHANGELOG*`, `AGENTS.md`, `CLAUDE.md`, `CONTEXT.md`, git commit messages, AND **all source code comments and Python docstrings**.
   - **ALWAYS inspect source code via [read_stripped_code.py](./scripts/read_stripped_code.py)** (which strips comments/docstrings while preserving exact 1-based line numbers and physically refuses prose files with exit code `2`).
2. **Code Authenticity Before Trust (Zero Mock / Zero Fake / Zero Paperware)**:
   - Never treat code as valid oracle evidence until [audit_code_authenticity.py](./scripts/audit_code_authenticity.py) has scanned the repository for mocks in prod, hardcoded returns, stub bodies, hardcoded plotting arrays, pre-baked result loaders, simulated sleeps/no-ops, synthetic fake data, orphan modules, and over-mocked tests.
   - Any paper claim backed by mocked, hardcoded, or dead orphan code MUST be flagged `BACKED_BY_MOCK_OR_DEAD_CODE` (**BLOCKER**).
3. **100% Line-by-Line Completeness (No Skipped Lines)**:
   - Every claim-bearing line/unit (`1..N`) extracted from the paper (`.md`, `.tex`, `.docx`, or `.pdf`) MUST be decomposed into atomic claims and verified with exact dual references (`Unit ID -> Code path:line` or `Artifact path -> key = value`).
4. **Honest Handling of Optional Project Outputs**:
   - Project outputs/artifacts are optional in the user's folder. If persisted artifacts are absent (and not freshly reproduced by running verified scripts), any paper claim asserting concrete experimental metrics, timings, or chart values MUST be marked `MISSING_ARTIFACT_EVIDENCE`—never guessed or rubber-stamped.
5. **Deterministic Gate Outside the LLM Loop**:
   - Every audit MUST pass [verify_audit_coverage.py](./scripts/verify_audit_coverage.py) with `validation_error_count == 0` (proving 100% line coverage, zero prose citations, valid executable non-comment line numbers, physical artifact existence, and automatic mock-taint escalation).
6. **Audit First, No Silent Edits**:
   - Record every red flag and code defect in full first. Only modify paper or code after reporting (or when explicitly instructed), and always guard subsequent prose edits with [diff_guard.py](./scripts/diff_guard.py).

---

## Step-by-Step Audit Workflow

Let `<SKILL_DIR>` be the installed directory containing this `SKILL.md` (e.g., `.agents/skills/thesis-code-grounding-auditor` or `.claude/skills/thesis-code-grounding-auditor`), and `<PY>` be Python 3.10+ (`python`, `python3`, or `.venv/Scripts/python.exe`). Store all working outputs in `audit-output/` (automatically excluded from evidence).

### Step 1: Build Universal Zero-Text Code & Optional Artifact Index

Run [build_code_artifact_index.py](./scripts/build_code_artifact_index.py):

```bash
<PY> <SKILL_DIR>/scripts/build_code_artifact_index.py \
  --repo "<PROJECT_ROOT>" \
  --paper "<PAPER_PATH>" \
  --out audit-output/code-grounding-index.json
# Optional if project outputs live in a separate directory: add --artifacts "<OUTPUTS_DIR>"
```

Check `artifacts_present` and `summary` in stdout to confirm discovered languages, routes, SQL tables, tests, manifests, and structured/binary artifacts.

### Step 2: Run Track 1 — Code Authenticity & Anti-Mock Audit

Run [audit_code_authenticity.py](./scripts/audit_code_authenticity.py):

```bash
<PY> <SKILL_DIR>/scripts/audit_code_authenticity.py \
  --repo "<PROJECT_ROOT>" \
  --paper "<PAPER_PATH>" \
  --out audit-output/code-authenticity-report.json \
  --md-out audit-output/code-authenticity-report.md
```

Inspect every `BLOCKER`, `MAJOR`, and flagged `INFO` finding (especially `MOCK_IN_PROD`, `HARDCODED_RESULT_RETURN`, `EMPTY_OR_STUB_BODY`, `HARDCODED_PLOT_DATA`, `UNREACHABLE_ORPHAN_MODULE`, `SYNTHETIC_RANDOM_DATA`, and `OVERMOCKED_TEST`) strictly via `read_stripped_code.py`:

```bash
<PY> <SKILL_DIR>/scripts/read_stripped_code.py \
  --repo "<PROJECT_ROOT>" --file "<REL_PATH>" --start 1 --end 120
```

Trace key entrypoints (API/CLI/experiment runners -> core algorithms -> output writers/plotters) and, when safe and reproducible, run the real test suite.

### Step 3: Extract Every Paper Line & Plan Large-Scale Chunks

Run [extract_thesis_lines.py](./scripts/extract_thesis_lines.py) (supports `.md`, `.tex` with recursive `\input`/`\include`, `.docx` via pure stdlib XML, and `.pdf`):

```bash
<PY> <SKILL_DIR>/scripts/extract_thesis_lines.py \
  --paper "<PAPER_PATH>" \
  --index audit-output/code-grounding-index.json \
  --out audit-output/paper-ledger.json \
  --chunks-dir audit-output/chunks \
  --chunk-size 50
```

Review pre-matcher signals in `paper-ledger.json`:
- `needs_code_or_manual_check_numbers`: quantitative tokens not auto-matched in artifacts/constants
- `unmatched_code_identifiers`: file names, function/class names, tables, or routes mentioned in the paper that do not exist in the code index
- `missing_referenced_assets`: figure/image paths referenced in the paper that do not physically exist on disk

### Step 4: Execute Track 2 — Deep Line-by-Line Paper Grounding Audit

- **Small paper (`<= 120` claim-bearing units)**: Audit every unit sequentially and write `audit-output/verdicts/all_verdicts.json` following [report-schema.md](./references/report-schema.md).
- **Large paper (`> 120` claim-bearing units)**: Follow [large-scale-multi-agent-protocol.md](./references/large-scale-multi-agent-protocol.md)—dispatch isolated chunk auditors across `audit-output/chunks/chunk_01.json ... chunk_KK.json`, each writing `audit-output/verdicts/chunk_XX_verdict.json`.

For EVERY claim-bearing line (`SUBSTANTIVE_PROSE`, `TABLE_ROW`, `EQUATION`, `CODE_COMMAND`, `FIGURE_CAPTION`, `FIGURE_EMBED`):
1. Decompose compound sentences into atomic claims.
2. Inspect exact stripped executable code via `read_stripped_code.py` and exact persisted artifacts via `code-grounding-index.json` / raw structured artifact files.
3. Assign one of the 7 verdicts from [methodology-and-taxonomy.md](./references/methodology-and-taxonomy.md):
   `CODE_VERIFIED` | `ARTIFACT_VERIFIED` | `LITERATURE_OR_COMMON` | `UNGROUNDED_CLAIM` | `CONTRADICTS_CODE` | `BACKED_BY_MOCK_OR_DEAD_CODE` | `MISSING_ARTIFACT_EVIDENCE`.

### Step 5: Run Formal Deterministic Validator & Compile Dual-Reference Report

Run [verify_audit_coverage.py](./scripts/verify_audit_coverage.py):

```bash
<PY> <SKILL_DIR>/scripts/verify_audit_coverage.py \
  --repo "<PROJECT_ROOT>" \
  --ledger audit-output/paper-ledger.json \
  --verdicts audit-output/verdicts \
  --code-audit audit-output/code-authenticity-report.json \
  --index audit-output/code-grounding-index.json \
  --paper "<PAPER_PATH>" \
  --out-json audit-output/final-audit-report.json \
  --out-md audit-output/final-audit-report.md \
  --no-fail-exit
```

**Mandatory Gate**:
- If `validation_error_count > 0`, fix every coverage gap, invalid line reference, comment-line citation, or forbidden prose citation and re-run until `validation_error_count == 0`.
- Deliver both `audit-output/code-authenticity-report.md` and `audit-output/final-audit-report.md` with an unambiguous `PASS` / `FAIL` gate and exact remediation items.

### Step 6: Guard Any Post-Audit Edits / Polishing

```bash
<PY> <SKILL_DIR>/scripts/diff_guard.py \
  --before "<OLD_PAPER>" \
  --after "<NEW_PAPER>"
```
