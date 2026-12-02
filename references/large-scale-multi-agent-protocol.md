# Large-Scale Multi-Agent Audit Protocol

When auditing a full thesis, long technical paper (>120 claim-bearing lines), or multi-module repository, running a single monolithic LLM pass causes attention decay ("lost in the middle"), skipped lines, and confirmation bias. Use this **chunked, isolated multi-agent protocol** backed by deterministic validation.

---

## 1. Scale Thresholds

| Paper Size (Claim-Bearing Units) | Recommended Execution Mode |
|---|---|
| `<= 120` units | Single auditor pass (sequentially inspect all units + run `verify_audit_coverage.py`). |
| `121 – 400` units | **Parallel Chunked Subagents**: 3–6 parallel worker subagents (chunk size ~50–70 units) + 1 dedicated Code Authenticity Deep-Reviewer. |
| `> 400` units | **Staged Parallel Waves**: Chunk size ~50 units; launch 4–6 parallel workers per wave (or use `run_workflow` if >12 chunks), saving each worker's `chunk_XX_verdict.json` to disk immediately for crash-safe resumption. |

---

## 2. Workspace Layout for Audit Working Files

Store all intermediate and final audit files in an excluded output directory (default: `audit-output/`, which is automatically excluded by `_common.py` so audit artifacts never pollute evidence!):

```text
audit-output/
├── code-grounding-index.json          # Step 1: Universal zero-text code & artifact index
├── code-authenticity-report.json      # Step 2: Automated anti-mock/stub/orphan code audit
├── code-authenticity-report.md        # Step 2: Human-readable code authenticity summary
├── paper-ledger.json                  # Step 3: Complete 1..N paper line/unit ledger
├── chunks/
│   ├── manifest.json                  # Auto-generated section-aligned chunk plan
│   ├── chunk_01.json ... chunk_KK.json
├── verdicts/
│   ├── chunk_01_verdict.json ... chunk_KK_verdict.json
├── final-audit-report.json            # Step 6: Formally validated & compiled JSON report
└── final-audit-report.md              # Step 6: Formally validated dual-reference MD report
```

---

## 3. Isolated Subagent Worker Prompt Template

When launching a subagent (`invoke_subagent`) to audit `chunk_XX.json`, pass **strict evidence isolation instructions**:

> **Role**: `Paper Grounding Auditor (Chunk XX)`
> **Prompt**:
> You are an adversarial, zero-tolerance scientific grounding auditor for `audit-output/chunks/chunk_XX.json`.
>
> **IRON RULES (NON-NEGOTIABLE)**:
> 1. **ZERO-TEXT-CONTAMINATION**: You are **FORBIDDEN** from reading ANY `.md`, `.txt`, `.docx`, `.pdf`, `docs/`, `README*`, `CONTEXT.md`, `AGENTS.md`, or git commit history. Do NOT use `read_file` on source code directly (which exposes misleading comments/docstrings); instead ALWAYS inspect source code via:
>    `python .agents/skills/thesis-code-grounding-auditor/scripts/read_stripped_code.py --repo <REPO> --file <REL_PATH> --start <A> --end <B>`
>    and search stripped code via:
>    `python .agents/skills/thesis-code-grounding-auditor/scripts/read_stripped_code.py --repo <REPO> --search "<REGEX>"`
> 2. **100% UNIT COVERAGE**: Every single `unit_id` in `audit-output/chunks/chunk_XX.json` MUST appear in your output file `audit-output/verdicts/chunk_XX_verdict.json`. Skipping even one unit will fail the deterministic validator.
> 3. **ATOMIC DECOMPOSITION**: Break compound sentences, equations, and table rows into distinct atomic claims.
> 4. **EXACT EXECUTABLE EVIDENCE**:
>    - Every `CODE_VERIFIED` claim MUST cite `rel/path.ext:line` or `rel/path.ext:start-end` pointing to real non-comment executable lines you directly observed via `read_stripped_code.py`.
>    - Every `ARTIFACT_VERIFIED` claim MUST cite `rel/path.json -> json_path = value` (or CSV/SQLite/asset path) from `audit-output/code-grounding-index.json` or the raw structured artifact file.
>    - Check `audit-output/code-authenticity-report.json`: if the code or plotting script backing a claim is mocked, stubbed, hardcoded, or unreachable orphan code, mark it `BACKED_BY_MOCK_OR_DEAD_CODE` (`BLOCKER`).
>    - If the paper reports concrete experimental numbers/metrics and NO persisted output artifact exists (`artifacts_present: false` or specific metric absent), mark it `MISSING_ARTIFACT_EVIDENCE` (`MAJOR`).
>    - Never soften a contradiction or hallucination. Report exact counter-evidence.
> 5. **OUTPUT FORMAT**: Write valid JSON strictly matching `references/report-schema.md` to `audit-output/verdicts/chunk_XX_verdict.json`, then report summary counts (total units, total claims, red flags).

---

## 4. Dedicated Code Authenticity Deep-Reviewer Prompt (Track 1)

In parallel with chunk auditors, inspect every `BLOCKER`, `MAJOR`, and flagged `INFO` finding in `audit-output/code-authenticity-report.json` (plus all figure-plotting scripts and core algorithm entrypoints) using `read_stripped_code.py`:

1. Confirm whether each `MOCK_IN_PROD`, `HARDCODED_RESULT_RETURN`, `EMPTY_OR_STUB_BODY`, `HARDCODED_PLOT_DATA`, `SIMULATED_SLEEP_OR_NOOP`, or `UNREACHABLE_ORPHAN_MODULE` is a **true defect** or a benign false positive (recording exact stripped-code justification).
2. Inspect every `SYNTHETIC_RANDOM_DATA` hit to determine if it is legitimate seeded algorithmic randomness vs fabricated synthetic benchmark data.
3. Inspect `OVERMOCKED_TEST` hits to verify the test suite actually exercises the real core algorithms rather than mocking them out.
4. Trace core paper algorithms end-to-end from API/CLI/experiment entrypoint -> core implementation -> persisted output artifact to guarantee zero "disconnected paperware".

---

## 5. Mandatory Deterministic Validation & Reconciliation

After all chunk verdict files (`chunk_01_verdict.json ... chunk_KK_verdict.json`) are written, run:

```bash
python .agents/skills/thesis-code-grounding-auditor/scripts/verify_audit_coverage.py \
  --repo <REPO> \
  --ledger audit-output/paper-ledger.json \
  --verdicts audit-output/verdicts \
  --code-audit audit-output/code-authenticity-report.json \
  --index audit-output/code-grounding-index.json \
  --paper "<PAPER_PATH>" \
  --out-json audit-output/final-audit-report.json \
  --out-md audit-output/final-audit-report.md \
  --no-fail-exit
```

- If `validation_error_count > 0` (e.g., `COVERAGE_GAP`, `ZERO_TEXT_CONTAMINATION`, `COMMENT_OR_BLANK_CITATION`, `PHYSICAL_EXISTENCE`, `LINE_OUT_OF_BOUNDS`): **DO NOT deliver the report yet!** Re-audit the offending `unit_id`s and re-run `verify_audit_coverage.py` until `validation_error_count == 0`.
- Only once `validation_error_count == 0` is the audit mathematically complete and ready to report to the user (with `release_gate` honestly showing `PASS` or `FAIL` based on red-flag claims and code blockers).
