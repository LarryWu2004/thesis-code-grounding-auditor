"""Deterministic AST & multi-language Code Authenticity Auditor (Anti-Mock / Anti-Fake / Anti-Paperware).

Audits the project codebase BEFORE and ALONGSIDE paper verification to ensure:
- No mock/stub/fake/dummy implementations or test frameworks leaked into production/experiment code
- No hardcoded constant/metric returns bypassing input parameters
- No empty/NotImplementedError/todo!() stub bodies in non-abstract production code
- No hardcoded figure-plotting arrays detached from computed data artifacts
- No pre-baked result loading bypassing claimed algorithms
- No simulated time.sleep / if False no-ops in training/evaluation/solver code
- No silent broad-exception swallowing hiding broken pipelines
- No synthetic random data masquerading as real datasets/benchmarks
- No unreachable orphan ("shelfware") modules never invoked anywhere
- Visibility into over-mocked tests mocking internal core modules

Outputs structured JSON (consumed by verify_audit_coverage.py for automatic mock-taint escalation)
and an optional Markdown report.
"""

from __future__ import annotations

import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

from _common import (
    is_test_path,
    iter_whitelisted_files,
    strip_c_style_preserve_lines,
    strip_python_preserve_lines,
)

MOCK_IMPORT_ROOTS = {
    "unittest.mock",
    "mock",
    "faker",
    "factory",
    "factory_boy",
    "responses",
    "httpretty",
    "respx",
    "freezegun",
    "pytest",
}

MOCK_IDENT_RE = re.compile(r"(?:^|_)(?:mock|fake|stub|dummy|placeholder)(?:_|$)", re.I)
EVAL_FUNC_RE = re.compile(
    r"(?:eval|metric|score|grade|predict|infer|solve|train|fit|bench|validate|compute|calculate|verify|check|assess|diagnose)",
    re.I,
)
DATA_FILE_RE = re.compile(r"(?:data|loader|dataset|eval|metric|bench|result|score|experiment)", re.I)
PLOT_IMPORTS = {"matplotlib", "seaborn", "plotly", "altair", "bokeh"}
DATA_LOAD_CALLS = {
    "load",
    "loads",
    "read_csv",
    "read_json",
    "read_parquet",
    "read_excel",
    "read_table",
    "read_sql",
    "read_text",
    "read_bytes",
    "reader",
    "DictReader",
    "connect",
    "loadtxt",
    "genfromtxt",
    "fromfile",
    "open",
}
LAYOUT_KW_NAMES = {
    "figsize",
    "bbox_to_anchor",
    "xlim",
    "ylim",
    "xticks",
    "yticks",
    "margins",
    "rect",
    "width_ratios",
    "height_ratios",
    "color",
    "colors",
    "rgba",
    "rgb",
    "dashes",
    "linestyle",
    "bbox",
    "xy",
    "xytext",
    "loc",
    "pad",
    "hspace",
    "wspace",
}


def _is_literal_expr(node: ast.AST | None) -> bool:
    if node is None:
        return True
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return isinstance(node.operand, ast.Constant)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_is_literal_expr(e) for e in node.elts)
    if isinstance(node, ast.Dict):
        return all(_is_literal_expr(k) and _is_literal_expr(v) for k, v in zip(node.keys, node.values))
    return False


def _strip_docstring_stmts(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


def _decorator_names(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> set[str]:
    names: set[str] = set()
    for d in node.decorator_list:
        if isinstance(d, ast.Name):
            names.add(d.id)
        elif isinstance(d, ast.Attribute):
            names.add(d.attr)
        elif isinstance(d, ast.Call):
            if isinstance(d.func, ast.Name):
                names.add(d.func.id)
            elif isinstance(d.func, ast.Attribute):
                names.add(d.func.attr)
    return names


def _is_abstract_class(cls: ast.ClassDef) -> bool:
    for base in cls.bases:
        if isinstance(base, ast.Name) and base.id in {"ABC", "Protocol", "Interface"}:
            return True
        if isinstance(base, ast.Attribute) and base.attr in {"ABC", "Protocol", "Interface"}:
            return True
    for kw in cls.keywords:
        if kw.arg == "metaclass":
            if isinstance(kw.value, ast.Name) and kw.value.id == "ABCMeta":
                return True
            if isinstance(kw.value, ast.Attribute) and kw.value.attr == "ABCMeta":
                return True
    return False


def _collect_loaded_names(nodes: list[ast.stmt]) -> set[str]:
    loaded: set[str] = set()
    for stmt in nodes:
        for sub in ast.walk(stmt):
            if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                loaded.add(sub.id)
    return loaded


def _call_dotted_name(call: ast.Call) -> str:
    parts: list[str] = []
    cur: ast.AST = call.func
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    return ".".join(reversed(parts))


def _is_numeric_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return True
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return isinstance(node.operand, ast.Constant) and isinstance(node.operand.value, (int, float))
    return False


def audit_python_file(path: Path, rel_str: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    is_test = is_test_path(rel_str)
    raw = path.read_text(encoding="utf-8", errors="ignore")
    _, exec_lines, syntax_ok = strip_python_preserve_lines(raw)

    meta: dict[str, Any] = {
        "path": rel_str,
        "is_test": is_test,
        "loc_executable": len(exec_lines),
        "imports": [],
        "has_main_guard": False,
        "has_routes_or_cli": False,
        "symbol_count": 0,
    }

    if not syntax_ok:
        findings.append(
            {
                "rule": "SYNTAX_OR_PARSE_ERROR",
                "severity": "BLOCKER",
                "file": rel_str,
                "line": 1,
                "symbol": "",
                "detail": "Python file failed AST parsing (syntax error).",
            }
        )
        return findings, meta

    tree = ast.parse(raw)

    # Check if __name__ == "__main__"
    for stmt in tree.body:
        if isinstance(stmt, ast.If) and isinstance(stmt.test, ast.Compare):
            if isinstance(stmt.test.left, ast.Name) and stmt.test.left.id == "__name__":
                meta["has_main_guard"] = True

    # Collect imports & check mock imports in prod
    imported_roots: set[str] = set()
    imported_full: set[str] = set()
    bound_imports: list[tuple[str, str, int]] = []  # (local_name, module_name, line)
    in_type_checking_lines: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.If):
            if (isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING") or (
                isinstance(node.test, ast.Attribute) and node.test.attr == "TYPE_CHECKING"
            ):
                for sub in ast.walk(node):
                    if hasattr(sub, "lineno"):
                        in_type_checking_lines.add(sub.lineno)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                imported_roots.add(root)
                imported_full.add(alias.name)
                local = alias.asname or root
                if node.lineno not in in_type_checking_lines:
                    bound_imports.append((local, alias.name, node.lineno))
                if not is_test and (alias.name in MOCK_IMPORT_ROOTS or root in MOCK_IMPORT_ROOTS):
                    findings.append(
                        {
                            "rule": "MOCK_IN_PROD",
                            "severity": "BLOCKER",
                            "file": rel_str,
                            "line": node.lineno,
                            "symbol": alias.name,
                            "detail": f"Test/mock library '{alias.name}' imported in non-test file.",
                        }
                    )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            root = mod.split(".")[0] if mod else ""
            if root:
                imported_roots.add(root)
                imported_full.add(mod)
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                if node.lineno not in in_type_checking_lines and mod != "__future__":
                    bound_imports.append((local, f"{mod}.{alias.name}" if mod else alias.name, node.lineno))
            if not is_test and (mod in MOCK_IMPORT_ROOTS or root in MOCK_IMPORT_ROOTS or mod.startswith("unittest.mock")):
                findings.append(
                    {
                        "rule": "MOCK_IN_PROD",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": node.lineno,
                        "symbol": mod,
                        "detail": f"Test/mock module '{mod}' imported in non-test file.",
                    }
                )

    meta["imports"] = sorted(imported_full)

    # Filename check for non-test mock/fake files
    if not is_test and MOCK_IDENT_RE.search(path.stem):
        findings.append(
            {
                "rule": "MOCK_IN_PROD",
                "severity": "BLOCKER",
                "file": rel_str,
                "line": 1,
                "symbol": path.name,
                "detail": f"Non-test filename '{path.name}' contains mock/fake/stub/dummy marker.",
            }
        )

    # Track parent classes so we respect ABC / Protocol
    parent_map: dict[ast.AST, ast.AST] = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parent_map[child] = parent

    # Walk classes & functions
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            meta["symbol_count"] += 1
            if not is_test and MOCK_IDENT_RE.search(node.name):
                findings.append(
                    {
                        "rule": "MOCK_IN_PROD",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": node.lineno,
                        "symbol": node.name,
                        "detail": f"Non-test class '{node.name}' uses mock/fake/stub/dummy naming.",
                    }
                )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            meta["symbol_count"] += 1
            decs = _decorator_names(node)
            if decs & {"get", "post", "put", "patch", "delete", "websocket", "api_route", "route", "command", "callback"}:
                meta["has_routes_or_cli"] = True

            if is_test:
                continue

            if MOCK_IDENT_RE.search(node.name):
                findings.append(
                    {
                        "rule": "MOCK_IN_PROD",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": node.lineno,
                        "symbol": node.name,
                        "detail": f"Non-test function '{node.name}' uses mock/fake/stub/dummy naming.",
                    }
                )

            parent = parent_map.get(node)
            in_abstract_cls = isinstance(parent, ast.ClassDef) and _is_abstract_class(parent)
            is_abstract = bool(decs & {"abstractmethod", "overload"}) or in_abstract_cls

            body = _strip_docstring_stmts(node.body)
            # Rule: EMPTY_OR_STUB_BODY
            if not is_abstract:
                if not body:
                    findings.append(
                        {
                            "rule": "EMPTY_OR_STUB_BODY",
                            "severity": "MAJOR",
                            "file": rel_str,
                            "line": node.lineno,
                            "symbol": node.name,
                            "detail": f"Non-abstract function '{node.name}' has an empty body.",
                        }
                    )
                elif len(body) == 1:
                    stmt = body[0]
                    is_pass = isinstance(stmt, ast.Pass)
                    is_ellipsis = isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and stmt.value.value is Ellipsis
                    is_not_impl = (
                        isinstance(stmt, ast.Raise)
                        and stmt.exc is not None
                        and (
                            (isinstance(stmt.exc, ast.Name) and stmt.exc.id == "NotImplementedError")
                            or (
                                isinstance(stmt.exc, ast.Call)
                                and isinstance(stmt.exc.func, ast.Name)
                                and stmt.exc.func.id == "NotImplementedError"
                            )
                        )
                    )
                    if is_pass or is_ellipsis or is_not_impl:
                        # Skip dunder or simple exception subclasses
                        if not (node.name.startswith("__") and node.name.endswith("__")):
                            sev = "BLOCKER" if (is_not_impl or EVAL_FUNC_RE.search(node.name)) else "MAJOR"
                            findings.append(
                                {
                                    "rule": "EMPTY_OR_STUB_BODY",
                                    "severity": sev,
                                    "file": rel_str,
                                    "line": node.lineno,
                                    "symbol": node.name,
                                    "detail": f"Non-abstract function '{node.name}' is a stub ({type(stmt).__name__}).",
                                }
                            )

            # Rule: HARDCODED_RESULT_RETURN (accepts params, ignores all of them, returns pure literal/dict)
            if not is_abstract and body:
                non_self_args = [
                    a.arg
                    for a in (node.args.posonlyargs + node.args.args + node.args.kwonlyargs)
                    if a.arg not in {"self", "cls"} and not a.arg.startswith("_")
                ]
                returns = [s for s in ast.walk(node) if isinstance(s, ast.Return) and s.value is not None]
                if non_self_args and returns and all(_is_literal_expr(r.value) for r in returns):
                    # Ensure body has no real computation/calls beyond simple return
                    has_calls = any(isinstance(s, ast.Call) for s in ast.walk(node))
                    loaded = _collect_loaded_names(body)
                    used_args = [a for a in non_self_args if a in loaded]
                    if not used_args and not has_calls:
                        # Distinguish pure constants vs trivial None/bool returns
                        has_numeric_or_struct = any(
                            isinstance(r.value, (ast.Dict, ast.List, ast.Tuple))
                            or (isinstance(r.value, ast.Constant) and isinstance(r.value.value, (int, float)) and not isinstance(r.value.value, bool))
                            for r in returns
                        )
                        if has_numeric_or_struct or EVAL_FUNC_RE.search(node.name):
                            sev = "BLOCKER" if EVAL_FUNC_RE.search(node.name) else "MAJOR"
                            findings.append(
                                {
                                    "rule": "HARDCODED_RESULT_RETURN",
                                    "severity": sev,
                                    "file": rel_str,
                                    "line": node.lineno,
                                    "symbol": node.name,
                                    "detail": f"Function '{node.name}' accepts parameters {non_self_args} yet ignores them all and returns a hardcoded literal.",
                                }
                            )

            # Rule: SIMULATED_SLEEP_OR_NOOP inside compute/eval/train functions
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    cname = _call_dotted_name(sub)
                    if cname in {"time.sleep", "asyncio.sleep", "sleep"} and EVAL_FUNC_RE.search(node.name):
                        findings.append(
                            {
                                "rule": "SIMULATED_SLEEP_OR_NOOP",
                                "severity": "BLOCKER",
                                "file": rel_str,
                                "line": sub.lineno,
                                "symbol": node.name,
                                "detail": f"'{cname}' called inside compute/evaluation function '{node.name}'.",
                            }
                        )

    # Module-wide checks for non-test files
    if not is_test:
        for node in ast.walk(tree):
            # if False: / while False:
            if isinstance(node, (ast.If, ast.While)):
                if isinstance(node.test, ast.Constant) and node.test.value is False:
                    findings.append(
                        {
                            "rule": "SIMULATED_SLEEP_OR_NOOP",
                            "severity": "MAJOR",
                            "file": rel_str,
                            "line": node.lineno,
                            "symbol": "",
                            "detail": "Dead 'if False:' or 'while False:' branch disables code block.",
                        }
                    )

            # Broad silent exception swallowing
            if isinstance(node, ast.ExceptHandler):
                is_broad = node.type is None or (isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"})
                ebody = _strip_docstring_stmts(node.body)
                if is_broad and len(ebody) == 1:
                    st = ebody[0]
                    if isinstance(st, ast.Pass):
                        findings.append(
                            {
                                "rule": "SILENT_EXCEPTION_FALLBACK",
                                "severity": "MAJOR",
                                "file": rel_str,
                                "line": node.lineno,
                                "symbol": "",
                                "detail": "Broad 'except: pass' silently swallows runtime errors.",
                            }
                        )
                    elif isinstance(st, ast.Return) and _is_literal_expr(st.value):
                        # Only flag non-None/non-False fallback constants like returning hardcoded score/True/dict
                        if not (isinstance(st.value, ast.Constant) and st.value.value in (None, False, "")):
                            findings.append(
                                {
                                    "rule": "SILENT_EXCEPTION_FALLBACK",
                                    "severity": "MAJOR",
                                    "file": rel_str,
                                    "line": node.lineno,
                                    "symbol": "",
                                    "detail": "Broad exception handler silently returns a hardcoded fallback value.",
                                }
                            )

            # Synthetic random data inside data-loader / eval / benchmark scripts
            if isinstance(node, ast.Call) and DATA_FILE_RE.search(rel_str):
                cname = _call_dotted_name(node)
                if any(
                    cname.startswith(pfx)
                    for pfx in (
                        "np.random.",
                        "numpy.random.",
                        "torch.rand",
                        "random.uniform",
                        "random.gauss",
                        "random.normalvariate",
                        "random.randint",
                        "random.random",
                    )
                ):
                    findings.append(
                        {
                            "rule": "SYNTHETIC_RANDOM_DATA",
                            "severity": "INFO",
                            "file": rel_str,
                            "line": node.lineno,
                            "symbol": cname,
                            "detail": f"Random generator '{cname}' in data/eval script; verify this is legitimate seeded stochasticity rather than fabricated synthetic benchmark data.",
                        }
                    )

        # Rule: HARDCODED_PLOT_DATA (quantitative data-chart scripts with inline numeric series)
        if imported_roots & PLOT_IMPORTS:
            all_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
            chart_call_names = {
                "plot",
                "bar",
                "barh",
                "scatter",
                "hist",
                "boxplot",
                "violinplot",
                "errorbar",
                "pie",
                "stem",
                "step",
                "fill_between",
                "heatmap",
                "lineplot",
                "barplot",
                "kdeplot",
                "imshow",
                "contour",
                "contourf",
                "semilogy",
                "semilogx",
                "loglog",
            }
            calls_chart_api = any(
                (_call_dotted_name(c).split(".")[-1] in chart_call_names)
                for c in all_calls
            )
            loads_external = any(
                (_call_dotted_name(c).split(".")[-1] in DATA_LOAD_CALLS)
                for c in all_calls
            )
            saves_figure = any(
                _call_dotted_name(c).split(".")[-1] in {"savefig", "write_image", "write_html", "save"}
                for c in all_calls
            )
            # Find literal numeric arrays of length >= 4 not assigned to layout kwargs
            inline_series_lines: list[int] = []
            layout_nodes: set[int] = set()
            for c in all_calls:
                for kw in c.keywords:
                    if kw.arg in LAYOUT_KW_NAMES:
                        layout_nodes.add(id(kw.value))
            for n in ast.walk(tree):
                if isinstance(n, (ast.List, ast.Tuple)) and id(n) not in layout_nodes:
                    if len(n.elts) >= 4 and all(_is_numeric_literal(e) for e in n.elts):
                        # Require at least one float or >= 5 distinct numbers (skip simple [0, 1, 2, 3] axes)
                        vals = [
                            (e.value if isinstance(e, ast.Constant) else -e.operand.value)  # type: ignore[union-attr]
                            for e in n.elts
                        ]
                        is_simple_range = vals == list(range(int(vals[0]), int(vals[0]) + len(vals))) if all(isinstance(v, int) for v in vals) else False
                        if not is_simple_range and (any(isinstance(v, float) for v in vals) or len(vals) >= 5):
                            inline_series_lines.append(n.lineno)

            if calls_chart_api and inline_series_lines and not loads_external:
                findings.append(
                    {
                        "rule": "HARDCODED_PLOT_DATA",
                        "severity": "BLOCKER" if saves_figure else "MAJOR",
                        "file": rel_str,
                        "line": inline_series_lines[0],
                        "symbol": path.name,
                        "detail": f"Quantitative chart script embeds {len(inline_series_lines)} inline numeric data array(s) (first at L{inline_series_lines[0]}) without loading any external data artifact.",
                    }
                )
            elif calls_chart_api and len(inline_series_lines) >= 2 and loads_external:
                findings.append(
                    {
                        "rule": "HARDCODED_PLOT_DATA",
                        "severity": "INFO",
                        "file": rel_str,
                        "line": inline_series_lines[0],
                        "symbol": path.name,
                        "detail": f"Quantitative chart script loads external data but also contains {len(inline_series_lines)} inline numeric arrays (first at L{inline_series_lines[0]}); verify none are hand-typed experiment results.",
                    }
                )

        # Rule: DEAD_HEADLINE_DEPENDENCY (imported module never used in executable code)
        if path.name != "__init__.py":
            used_names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                    used_names.add(node.id)
                elif isinstance(node, ast.Attribute):
                    # Walk root of attribute
                    cur = node.value
                    while isinstance(cur, ast.Attribute):
                        cur = cur.value
                    if isinstance(cur, ast.Name):
                        used_names.add(cur.id)
            headline_libs = {
                "torch",
                "tensorflow",
                "keras",
                "transformers",
                "sklearn",
                "scipy",
                "ortools",
                "cv2",
                "OCP",
                "OCC",
                "cadquery",
                "trimesh",
                "z3",
                "networkx",
                "xgboost",
                "lightgbm",
                "faiss",
            }
            for local, full_mod, ln in bound_imports:
                root = full_mod.split(".")[0]
                if root in headline_libs and local not in used_names:
                    findings.append(
                        {
                            "rule": "DEAD_HEADLINE_DEPENDENCY",
                            "severity": "MAJOR",
                            "file": rel_str,
                            "line": ln,
                            "symbol": full_mod,
                            "detail": f"Headline library '{full_mod}' imported as '{local}' but never referenced in executable statements.",
                        }
                    )

    else:
        # Test file: check OVERMOCKED_TEST (mocking internal modules, excluding HTTP client.patch('/api/...'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                cname = _call_dotted_name(node)
                is_mock_patch = cname in {
                    "patch",
                    "mock.patch",
                    "unittest.mock.patch",
                    "patch.object",
                    "mock.patch.object",
                    "unittest.mock.patch.object",
                    "monkeypatch.setattr",
                    "mocker.patch",
                    "mocker.patch.object",
                }
                if is_mock_patch and node.args:
                    first = node.args[0]
                    if (
                        isinstance(first, ast.Constant)
                        and isinstance(first.value, str)
                        and not first.value.startswith(("/", "http://", "https://"))
                    ):
                        findings.append(
                            {
                                "rule": "OVERMOCKED_TEST",
                                "severity": "INFO",
                                "file": rel_str,
                                "line": node.lineno,
                                "symbol": first.value,
                                "detail": f"Test patches '{first.value}'; verify core algorithm under test is not mocked out.",
                            }
                        )

    return findings, meta


def audit_js_ts_file(path: Path, rel_str: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    is_test = is_test_path(rel_str)
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned, _ = strip_c_style_preserve_lines(raw)
    lines = cleaned.splitlines()

    if not is_test and MOCK_IDENT_RE.search(path.stem):
        findings.append(
            {
                "rule": "MOCK_IN_PROD",
                "severity": "BLOCKER",
                "file": rel_str,
                "line": 1,
                "symbol": path.name,
                "detail": f"Non-test JS/TS filename '{path.name}' contains mock/fake/stub/dummy marker.",
            }
        )

    for idx, ln in enumerate(lines, 1):
        s = ln.strip()
        if not s:
            continue
        if not is_test:
            if re.search(r"\b(?:jest\.mock|vi\.mock|sinon\.stub|@faker-js/faker|msw/node)\b", s):
                findings.append(
                    {
                        "rule": "MOCK_IN_PROD",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": idx,
                        "symbol": "",
                        "detail": f"Mocking/faker API used in non-test JS/TS file: {s[:100]}",
                    }
                )
            m = re.search(r"\b(?:function|class|const|let)\s+([A-Za-z_$][A-Za-z0-9_$]*)", s)
            if m and MOCK_IDENT_RE.search(m.group(1)):
                findings.append(
                    {
                        "rule": "MOCK_IN_PROD",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": idx,
                        "symbol": m.group(1),
                        "detail": f"Non-test JS/TS identifier '{m.group(1)}' uses mock/fake/stub/dummy naming.",
                    }
                )
            if re.search(r"throw\s+new\s+Error\s*\(\s*['\"][^'\"]*not\s+implemented", s, re.I):
                findings.append(
                    {
                        "rule": "EMPTY_OR_STUB_BODY",
                        "severity": "BLOCKER",
                        "file": rel_str,
                        "line": idx,
                        "symbol": "",
                        "detail": f"Unimplemented stub error thrown in non-test JS/TS file: {s[:100]}",
                    }
                )
        else:
            m = re.search(r"\b(?:jest|vi)\.mock\s*\(\s*['\"]([^'\"]+)['\"]", s)
            if m:
                findings.append(
                    {
                        "rule": "OVERMOCKED_TEST",
                        "severity": "INFO",
                        "file": rel_str,
                        "line": idx,
                        "symbol": m.group(1),
                        "detail": f"Test mocks module '{m.group(1)}'; verify core logic under test is not bypassed.",
                    }
                )

    return findings


def audit_other_code_file(path: Path, rel_str: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if is_test_path(rel_str):
        return findings
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned, _ = strip_c_style_preserve_lines(raw)
    for idx, ln in enumerate(cleaned.splitlines(), 1):
        s = ln.strip()
        if not s:
            continue
        if re.search(r"\b(?:todo!|unimplemented!)\s*\(|UnsupportedOperationException\b", s):
            findings.append(
                {
                    "rule": "EMPTY_OR_STUB_BODY",
                    "severity": "BLOCKER",
                    "file": rel_str,
                    "line": idx,
                    "symbol": "",
                    "detail": f"Unimplemented stub marker in non-test code: {s[:100]}",
                }
            )
    return findings


def detect_orphan_python_modules(py_metas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Identify substantive non-test Python library modules never imported by any file in the repo."""
    all_imported_tokens: set[str] = set()
    for m in py_metas:
        for imp in m["imports"]:
            all_imported_tokens.add(imp)
            for part in imp.split("."):
                all_imported_tokens.add(part)

    entrypoint_names = {"__init__.py", "__main__.py", "main.py", "app.py", "cli.py", "wsgi.py", "asgi.py", "manage.py", "setup.py", "conftest.py"}
    script_dir_markers = {"scripts", "tools", "bin", "migrations", "alembic", "examples", "benchmarks", "experiments"}

    findings: list[dict[str, Any]] = []
    for m in py_metas:
        rel = m["path"]
        p = Path(rel)
        if m["is_test"] or m["has_main_guard"] or m["has_routes_or_cli"]:
            continue
        if p.name in entrypoint_names:
            continue
        if any(part.lower() in script_dir_markers for part in p.parts[:-1]):
            continue
        if m["loc_executable"] < 30 or m["symbol_count"] == 0:
            continue

        stem = p.stem
        dotted = ".".join(p.with_suffix("").parts)
        referenced = (stem in all_imported_tokens) or any(
            imp == dotted or imp.endswith("." + stem) or dotted.endswith("." + imp)
            for imp in all_imported_tokens
        )
        if not referenced:
            findings.append(
                {
                    "rule": "UNREACHABLE_ORPHAN_MODULE",
                    "severity": "MAJOR",
                    "file": rel,
                    "line": 1,
                    "symbol": stem,
                    "detail": f"Substantive module ({m['loc_executable']} exec LOC, {m['symbol_count']} defs) has no __main__/routes and is never imported anywhere in the repo.",
                }
            )
    return findings


def run_code_audit(repo: Path, *, paper_path: Path | None = None, extra_excludes: list[str] | None = None) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    py_metas: list[dict[str, Any]] = []
    scanned_counts = {"python": 0, "js_ts": 0, "other_code": 0}

    for path, rel_str in iter_whitelisted_files(repo, paper_path=paper_path, extra_excludes=extra_excludes or []):
        ext = path.suffix.lower()
        if ext == ".py":
            scanned_counts["python"] += 1
            f, meta = audit_python_file(path, rel_str)
            findings.extend(f)
            py_metas.append(meta)
        elif ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
            scanned_counts["js_ts"] += 1
            findings.extend(audit_js_ts_file(path, rel_str))
        elif ext in {".go", ".rs", ".java", ".kt", ".c", ".h", ".cpp", ".cc", ".hpp", ".cs"}:
            scanned_counts["other_code"] += 1
            findings.extend(audit_other_code_file(path, rel_str))

    findings.extend(detect_orphan_python_modules(py_metas))

    # Build tainted index for automatic escalation in verify_audit_coverage.py
    tainted_files: dict[str, list[dict[str, Any]]] = {}
    tainted_symbols: dict[str, list[dict[str, Any]]] = {}
    counts_by_sev = {"BLOCKER": 0, "MAJOR": 0, "INFO": 0}
    counts_by_rule: dict[str, int] = {}

    for item in findings:
        sev = item["severity"]
        counts_by_sev[sev] = counts_by_sev.get(sev, 0) + 1
        rule = item["rule"]
        counts_by_rule[rule] = counts_by_rule.get(rule, 0) + 1
        if sev in ("BLOCKER", "MAJOR") and rule in {
            "MOCK_IN_PROD",
            "HARDCODED_RESULT_RETURN",
            "EMPTY_OR_STUB_BODY",
            "HARDCODED_PLOT_DATA",
            "SIMULATED_SLEEP_OR_NOOP",
            "UNREACHABLE_ORPHAN_MODULE",
            "SYNTAX_OR_PARSE_ERROR",
        }:
            tainted_files.setdefault(item["file"], []).append(item)
            if item.get("symbol"):
                tainted_symbols.setdefault(item["symbol"], []).append(item)

    return {
        "repo": str(repo.resolve()),
        "scanned_files": scanned_counts,
        "summary": {
            "total_findings": len(findings),
            "by_severity": counts_by_sev,
            "by_rule": counts_by_rule,
            "tainted_file_count": len(tainted_files),
            "code_gate": "FAIL" if counts_by_sev["BLOCKER"] > 0 else "PASS_WITH_WARNINGS" if counts_by_sev["MAJOR"] > 0 else "PASS",
        },
        "tainted_files": tainted_files,
        "tainted_symbols": tainted_symbols,
        "findings": findings,
    }


def render_markdown(report: dict[str, Any]) -> str:
    s = report["summary"]
    lines = [
        "# Code Authenticity & Anti-Mock Audit Report",
        "",
        f"- **Repository**: `{report['repo']}`",
        f"- **Scanned Source Files**: Python={report['scanned_files']['python']}, JS/TS={report['scanned_files']['js_ts']}, Other={report['scanned_files']['other_code']}",
        f"- **Gate Verdict**: **{s['code_gate']}**",
        f"- **Findings**: BLOCKER={s['by_severity']['BLOCKER']}, MAJOR={s['by_severity']['MAJOR']}, INFO={s['by_severity']['INFO']}",
        "",
        "## Findings by Rule",
        "",
        "| Rule | Count |",
        "|---|---|",
    ]
    for rule, cnt in sorted(s["by_rule"].items()):
        lines.append(f"| `{rule}` | {cnt} |")
    if not s["by_rule"]:
        lines.append("| (none) | 0 |")

    lines.extend(["", "## Detailed Findings (BLOCKER & MAJOR first)", ""])
    order = {"BLOCKER": 0, "MAJOR": 1, "INFO": 2}
    ordered = sorted(report["findings"], key=lambda x: (order.get(x["severity"], 9), x["file"], x["line"]))
    if not ordered:
        lines.append("No authenticity issues detected.")
    else:
        lines.append("| Severity | Rule | Location | Symbol | Detail |")
        lines.append("|---|---|---|---|---|")
        for f in ordered:
            det = f["detail"].replace("|", "\\|")
            lines.append(f"| **{f['severity']}** | `{f['rule']}` | `{f['file']}:{f['line']}` | `{f['symbol']}` | {det} |")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Deterministic AST & multi-language Code Authenticity (Anti-Mock) Auditor.")
    parser.add_argument("--repo", default=".", help="Project repository root directory")
    parser.add_argument("--paper", default=None, help="Optional paper path to exclude")
    parser.add_argument("--exclude", action="append", default=[], help="Extra relative paths/globs to exclude")
    parser.add_argument("--out", required=True, help="Output JSON report path")
    parser.add_argument("--md-out", default=None, help="Optional Markdown summary report path")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    report = run_code_audit(
        repo,
        paper_path=Path(args.paper) if args.paper else None,
        extra_excludes=args.exclude,
    )

    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.md_out:
        md_out = Path(args.md_out).resolve()
        md_out.parent.mkdir(parents=True, exist_ok=True)
        md_out.write_text(render_markdown(report), encoding="utf-8")

    print(f"Wrote code authenticity audit: {out}")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
