# Methodology, Verdict Taxonomy & Anti-Mock Rules

This skill synthesizes four research-backed verification paradigms into a single deterministic-plus-semantic pipeline:

1. **Decompose-Then-Verify (FActScore / SAFE)**: Never grade a whole paragraph or section at once. Decompose every claim-bearing paper line into atomic factual assertions, verify each atomic claim independently, and enforce 100% line coverage.
2. **Execution- & Artifact-Grounded Verification (FactReview / PaperBench)**: Never trust prose summaries, design documents, READMEs, or even code comments/docstrings. Ground every project claim strictly in stripped executable AST statements, schemas, dependency manifests, tests, persisted structured artifacts, or reproducible runtime executions.
3. **AST Anti-Mock & Anti-Paperware Code Auditing (RepoAudit + Static Guardrails)**: A paper citing code is worthless if the underlying code is mocked, stubbed, hardcoded, pre-baked, or unreachable dead code. Always audit code authenticity first and automatically taint/escalate any paper claim relying on fake or orphan code.
4. **Deterministic Outside-the-Loop Validation**: LLMs suffer from confirmation bias, skipped lines, fabricated line numbers, and comment-trusting drift. Every audit verdict MUST pass `scripts/verify_audit_coverage.py` before being accepted.

---

## 1. Seven-Class Paper Verdict Taxonomy

Every atomic claim decomposed from a claim-bearing line MUST receive exactly one of the following seven verdicts:

| Verdict | Gate Status | Required Physical Evidence | When to Assign |
|---|---|---|---|
| `CODE_VERIFIED` | **PASS** | `path/to/file.ext:line` or `path/to/file.ext:start-end` (MUST be non-comment, non-docstring executable code) | Claim about architecture, algorithm, formula, constant, threshold, API route, schema, UI/component behavior, concurrency/locking, or dependency is directly implemented in real, reachable, non-mock code. |
| `ARTIFACT_VERIFIED` | **PASS** | `path/to/artifact.json -> key = value` (or CSV row/col, SQLite table count, binary asset path+size, or verified command output) | Claim about quantitative experiment metrics, ablation numbers, timings, dataset counts/sizes, generated charts/tables, or test pass counts matches a real persisted physical artifact whose producer code is NOT mocked/hardcoded. |
| `LITERATURE_OR_COMMON` | **PASS (Non-Project)** | Optional citation tag (`[1]`, `GB/T ...`) or scope note | External cited literature, national/international standards, classical textbook definitions, or explicit scope/limitation/future-work disclaimers. **Never** use this to excuse an unverified project implementation claim, and verify it does NOT contradict project code. |
| `UNGROUNDED_CLAIM` | **RED FLAG** | Counter-search note (what was searched in stripped code & artifacts and not found) | Paper asserts a project feature, fallback path, optimization, constraint, module, parameter, or capability that does **NOT** exist in executable code or artifacts—even if written in `docs/`, `README.md`, or comments! |
| `CONTRADICTS_CODE` | **RED FLAG (BLOCKER)** | Exact conflicting `file:line` or `artifact -> key = actual_value` | Paper states a formula term, sign, default constant, count, version, complexity/control-flow behavior, schema count, or metric that directly conflicts with executable code or persisted artifacts (even off-by-one counts or wrong clamping bounds!). |
| `BACKED_BY_MOCK_OR_DEAD_CODE` | **RED FLAG (BLOCKER)** | `file:line` + authenticity defect (`MOCK_IN_PROD`, `HARDCODED_RESULT_RETURN`, `HARDCODED_PLOT_DATA`, `UNREACHABLE_ORPHAN_MODULE`, etc.) | A matching file, function, or figure exists, **but** it is mocked, stubbed, returns hardcoded literals, uses synthetic fake data instead of claimed benchmarks, plots hand-typed arrays, or is unreachable orphan code never called in the real pipeline. |
| `MISSING_ARTIFACT_EVIDENCE` | **RED FLAG (MAJOR)** | Note specifying which numbers/tables/figures lack persisted output artifacts | Paper reports concrete experimental numbers, runtime latencies, dataset statistics, or figure plots, while **no persisted output artifact** exists in the workspace (and no live reproducible execution verified them). |

### Decision Tree for Optional Project Outputs (When Outputs Are Absent)

Project outputs/artifacts are **optional** in the user's folder. Handle their absence strictly—never fabricate pass verdicts:

1. Check `artifacts_present` in `code-grounding-index.json`.
2. **If outputs ARE present**: Verify every reported number, table cell, and figure series directly against persisted `.json`/`.csv`/`.tsv`/`.jsonl`/`.sqlite`/asset files AND verify the generator/plotting scripts actually read those computed files (not hardcoded arrays).
3. **If outputs ARE ABSENT**:
   - Claims about code architecture, formulas, algorithms, constants, APIs, schemas, and tests are still fully auditable (`CODE_VERIFIED` / `UNGROUNDED_CLAIM` / `CONTRADICTS_CODE` / `BACKED_BY_MOCK_OR_DEAD_CODE`).
   - Claims reporting **concrete quantitative results, benchmark tables, timing percentiles, or figure curves**:
     - If the user authorized running reproducible tests/scripts and the real execution produces physical output matching the paper -> `ARTIFACT_VERIFIED` (save execution output artifact and cite it).
     - Otherwise -> **MUST** assign `MISSING_ARTIFACT_EVIDENCE` (never guess or mark `CODE_VERIFIED` for an unexecuted experimental number!).

---

## 2. Twelve Code Authenticity & Anti-Mock Audit Rules

Executed automatically by `scripts/audit_code_authenticity.py` and deepened manually via `scripts/read_stripped_code.py`:

| # | Rule ID | Default Severity | What It Catches |
|---|---|---|---|
| 1 | `SYNTAX_OR_PARSE_ERROR` | `BLOCKER` | Source file cannot even parse/compile. |
| 2 | `MOCK_IN_PROD` | `BLOCKER` | `unittest.mock`, `MagicMock`, `faker`, `pytest`, `jest.mock`, `sinon`, or `mock_*`/`fake_*`/`stub_*`/`dummy_*` symbols/files in non-test production or experiment code. |
| 3 | `HARDCODED_RESULT_RETURN` | `BLOCKER` / `MAJOR` | Non-test function accepting parameters that ignores all parameters and returns a static numeric literal or hardcoded metric dictionary. |
| 4 | `EMPTY_OR_STUB_BODY` | `BLOCKER` / `MAJOR` | Non-abstract function whose body is only `pass`, `...`, `raise NotImplementedError`, `todo!()`, `unimplemented!()`, or `throw new Error("not implemented")`. (Automatically exempts `@abstractmethod`, `@overload`, `ABC`, `Protocol`.) |
| 5 | `HARDCODED_PLOT_DATA` | `BLOCKER` / `INFO` | Plotting script (`matplotlib`/`seaborn`/`plotly`) embedding inline literal numeric series without reading computed data artifacts ("hand-typed chart" paperware). |
| 6 | `PREBAKED_RESULT_BYPASS` | `MAJOR` | Evaluation/benchmark script that loads pre-computed `results.json`/`metrics.csv` without invoking the claimed model/algorithm. |
| 7 | `SIMULATED_SLEEP_OR_NOOP` | `BLOCKER` / `MAJOR` | `time.sleep`/`asyncio.sleep` inside training/solving/benchmark functions, or `if False:` / `while False:` disabling core blocks. |
| 8 | `SYNTHETIC_RANDOM_DATA` | `INFO` -> manual check | `np.random`/`torch.rand`/`random.uniform` inside data loaders or evaluation runners—auditor MUST check whether it is legitimate seeded stochasticity (e.g., Monte Carlo / seeded sampling) or fake synthetic data masquerading as a real dataset. |
| 9 | `SILENT_EXCEPTION_FALLBACK` | `MAJOR` | Broad `except:` / `except Exception:` that silently does `pass` or returns a hardcoded fallback value masking broken algorithms. |
| 10 | `UNREACHABLE_ORPHAN_MODULE` | `MAJOR` | Substantive non-test library module (>=30 exec LOC) with no entrypoint/routes that is never imported anywhere in the repository ("shelfware"). |
| 11 | `DEAD_HEADLINE_DEPENDENCY` | `MAJOR` | Major claimed library (e.g., `torch`, `ortools`, `scipy`, `OCP`, `transformers`, `z3`) imported in a file yet never referenced in any executable statement. |
| 12 | `OVERMOCKED_TEST` | `INFO` -> manual check | Test file using `patch`/`monkeypatch`/`jest.mock`—auditor checks whether tests mock away the very internal algorithm/data layer being verified. |

---

## 3. Subtle Semantic Traps to Check During Manual Inspection

Static scanners catch structural fakes; the auditing agent MUST also inspect stripped executable code for semantic discrepancies:

1. **Formula Fidelity**: Check every sign (`+` vs `-`), normalization denominator (`N` vs `N-1`), clamping bound (`[0, 1]` vs `[0, 100]`), epsilon value, exponent, weight coefficient, and edge-case branch (e.g., empty set returning `0.0` vs `1.0`).
2. **Pipeline Wiring**: Verify that the algorithm described in Chapter X is actually called on the live request/experiment execution path—not just defined in a helper file and bypassed by a simpler heuristic.
3. **Configuration vs Code Defaults**: Verify whether a hyperparameter/timeout/tolerance reported in the paper is truly the active default in code or overridden by a config file / CLI argument.
4. **Figure-to-Data Provenance**: For every embedded figure in the paper, check (a) the image file physically exists, and (b) if it is a quantitative chart, trace the plotting script to confirm every plotted series comes from persisted experiment output rather than hand-typed arrays.
5. **Exact Counts & Versions**: Cross-check every stated count (API routes, DB tables, SQL migrations, benchmark sample sizes, test counts) and package version against `code-grounding-index.json` and manifests—flag even off-by-one mismatches!
