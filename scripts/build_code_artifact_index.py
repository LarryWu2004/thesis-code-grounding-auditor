"""Universal zero-text-contamination index builder for executable code & optional artifacts.

Works on ANY project repository + optional project outputs directory (no hardcoded project paths):
- Physically excludes ALL prose/doc files (*.md, *.txt, *.docx, *.pdf, docs/, README*, etc.)
- Strips ALL comments and Python docstrings before indexing (preserving line numbers)
- Indexes Python (AST), JS/TS, SQL, Go/Rust/Java/C/C++, dependency manifests, tests,
  and optional persisted structured outputs (JSON, JSONL, CSV, TSV, SQLite DB, binary/figure assets).
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import re
import sqlite3
import statistics
from pathlib import Path
from typing import Any

from _common import (
    BINARY_ASSET_EXTS,
    LOCKFILE_NAMES,
    MANIFEST_FILENAMES,
    STRUCTURED_ARTIFACT_EXTS,
    is_test_path,
    iter_whitelisted_files,
    strip_c_style_preserve_lines,
    strip_python_preserve_lines,
    strip_sql_preserve_lines,
)

MAX_ARTIFACT_FILE_BYTES = 10 * 1024 * 1024  # 10 MB safety cap for JSON/CSV parsing
MAX_FLAT_KEYS_PER_ARTIFACT = 2000
MAX_DETAILED_JSON_PER_DIR = 15
MAX_TOTAL_NON_PRIORITY_ARTIFACTS = 120
MAX_TOTAL_PRIORITY_ARTIFACTS = 400
MAX_DETAILED_BINARY_LIST = 300

PRIORITY_ARTIFACT_RE = re.compile(
    r"(?:summary|manifest|metric|result|report|eval|ablation|bench|stats|score|table|audit|config|hyperparam)",
    re.I,
)


def _short_sha256(path: Path, max_bytes: int = 1024 * 1024) -> str:
    """Fast SHA-256 prefix for compact files (<=1MB); empty string for larger files to stay fast on multi-GB repos."""
    try:
        if path.stat().st_size > max_bytes:
            return ""
        h = hashlib.sha256()
        with path.open("rb") as f:
            h.update(f.read(max_bytes))
        return h.hexdigest()[:12]
    except OSError:
        return ""


def index_python_file(path: Path, rel_str: str) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned, exec_lines, syntax_ok = strip_python_preserve_lines(raw)
    if not syntax_ok:
        return {"path": rel_str, "is_test": is_test_path(rel_str), "syntax_error": True}

    tree = ast.parse(raw)
    functions: list[dict[str, Any]] = []
    classes: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    constants: dict[str, Any] = {}
    imports: set[str] = set()
    sql_tables: list[str] = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.add(node.module.split(".")[0])
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            arg_names = [a.arg for a in node.args.args]
            functions.append(
                {
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                    "args": arg_names,
                }
            )
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                    method = dec.func.attr.lower()
                    if method in ("get", "post", "put", "patch", "delete", "websocket", "api_route", "route"):
                        route_path = ""
                        if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                            route_path = dec.args[0].value
                        routes.append(
                            {
                                "method": method.upper(),
                                "path": route_path,
                                "func": node.name,
                                "line": node.lineno,
                            }
                        )
        elif isinstance(node, ast.ClassDef):
            classes.append(
                {
                    "name": node.name,
                    "line": node.lineno,
                    "end_line": getattr(node, "end_lineno", node.lineno),
                }
            )

    # Top-level executable constant assignments
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and (t.id.isupper() or t.id.startswith("DEFAULT_")):
                    try:
                        val = ast.literal_eval(node.value)
                        if isinstance(val, (int, float, str, bool, tuple, list, dict)):
                            constants[t.id] = {"value": val, "line": node.lineno}
                    except Exception:
                        pass
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            if node.target.id.isupper() or node.target.id.startswith("DEFAULT_"):
                try:
                    val = ast.literal_eval(node.value)
                    if isinstance(val, (int, float, str, bool, tuple, list, dict)):
                        constants[node.target.id] = {"value": val, "line": node.lineno}
                except Exception:
                    pass

    for m in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?([A-Za-z_][A-Za-z0-9_]*)[`\"']?",
        cleaned,
        re.I,
    ):
        sql_tables.append(m.group(1))

    return {
        "path": rel_str,
        "is_test": is_test_path(rel_str),
        "loc_executable": len(exec_lines),
        "imports": sorted(imports),
        "classes": classes,
        "functions": functions,
        "routes": routes,
        "constants": constants,
        "sql_tables": sorted(set(sql_tables)),
    }


def index_js_ts_file(path: Path, rel_str: str) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned, exec_lines = strip_c_style_preserve_lines(raw)

    imports = set(re.findall(r"""(?:from|require\s*\()\s*['"]([^'"]+)['"]""", cleaned))
    exports: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []

    for idx, ln in enumerate(cleaned.splitlines(), 1):
        m = re.search(r"\bexport\s+(?:default\s+)?(?:async\s+)?(?:function|class|const|let|type|interface)\s+([A-Za-z_$][A-Za-z0-9_$]*)", ln)
        if m:
            exports.append({"name": m.group(1), "line": idx})
        rm = re.search(r"\b(?:app|router)\.(get|post|put|patch|delete)\s*\(\s*['\"]([^'\"]+)['\"]", ln, re.I)
        if rm:
            routes.append({"method": rm.group(1).upper(), "path": rm.group(2), "line": idx})

    return {
        "path": rel_str,
        "is_test": is_test_path(rel_str),
        "loc_executable": len(exec_lines),
        "imports": sorted(imports),
        "exports": exports,
        "routes": routes,
    }


def index_c_family_file(path: Path, rel_str: str) -> dict[str, Any]:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    cleaned, exec_lines = strip_c_style_preserve_lines(raw)
    ext = path.suffix.lower()

    symbols: list[dict[str, Any]] = []
    if ext == ".go":
        pat = re.compile(r"^\s*(?:func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)|type\s+([A-Za-z_][A-Za-z0-9_]*)\s+(?:struct|interface))")
    elif ext == ".rs":
        pat = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait)\s+([A-Za-z_][A-Za-z0-9_]*)")
    elif ext in {".java", ".kt", ".cs"}:
        pat = re.compile(r"\b(?:class|interface|enum|record|struct)\s+([A-Za-z_][A-Za-z0-9_]*)")
    else:
        pat = re.compile(r"^\s*(?:class|struct)\s+([A-Za-z_][A-Za-z0-9_]*)")

    for idx, ln in enumerate(cleaned.splitlines(), 1):
        m = pat.search(ln)
        if m:
            name = next((g for g in m.groups() if g), None)
            if name:
                symbols.append({"name": name, "line": idx})

    return {
        "path": rel_str,
        "lang": ext.lstrip("."),
        "is_test": is_test_path(rel_str),
        "loc_executable": len(exec_lines),
        "symbols": symbols,
    }


def flatten_json_values(obj: Any, prefix: str = "", limit: int = MAX_FLAT_KEYS_PER_ARTIFACT) -> dict[str, Any]:
    out: dict[str, Any] = {}

    def _walk(cur: Any, pfx: str) -> None:
        if len(out) >= limit:
            return
        if isinstance(cur, dict):
            for k, v in cur.items():
                if len(out) >= limit:
                    return
                nxt = f"{pfx}.{k}" if pfx else str(k)
                if isinstance(v, (int, float, str, bool)):
                    out[nxt] = v
                elif isinstance(v, (dict, list)):
                    _walk(v, nxt)
        elif isinstance(cur, list):
            out[f"{pfx}.__len__"] = len(cur)
            if cur and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in cur):
                out[f"{pfx}.__min__"] = min(cur)
                out[f"{pfx}.__max__"] = max(cur)
                out[f"{pfx}.__mean__"] = round(statistics.mean(cur), 6)
            if len(cur) <= 30:
                for idx, v in enumerate(cur):
                    if len(out) >= limit:
                        return
                    nxt = f"{pfx}[{idx}]"
                    if isinstance(v, (int, float, str, bool)):
                        out[nxt] = v
                    elif isinstance(v, (dict, list)):
                        _walk(v, nxt)

    _walk(obj, prefix)
    return out


def index_csv_tsv(path: Path, delimiter: str) -> dict[str, Any]:
    rows_count = 0
    headers: list[str] = []
    flat_values: dict[str, Any] = {}
    numeric_cols: dict[str, list[float]] = {}

    with path.open("r", encoding="utf-8", errors="ignore", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        headers = list(reader.fieldnames or [])
        for idx, row in enumerate(reader):
            rows_count += 1
            for col, val in row.items():
                if col is None or val is None:
                    continue
                sval = val.strip()
                if rows_count <= 200 and len(flat_values) < MAX_FLAT_KEYS_PER_ARTIFACT:
                    flat_values[f"row[{idx}].{col}"] = sval
                try:
                    num = float(sval)
                    numeric_cols.setdefault(col, []).append(num)
                except ValueError:
                    pass

    col_stats: dict[str, Any] = {}
    for col, vals in numeric_cols.items():
        if vals:
            col_stats[col] = {
                "count": len(vals),
                "min": min(vals),
                "max": max(vals),
                "mean": round(statistics.mean(vals), 6),
            }
            flat_values[f"col.{col}.__mean__"] = col_stats[col]["mean"]
            flat_values[f"col.{col}.__min__"] = col_stats[col]["min"]
            flat_values[f"col.{col}.__max__"] = col_stats[col]["max"]

    return {
        "kind": "csv" if delimiter == "," else "tsv",
        "bytes": path.stat().st_size,
        "sha256_12": _short_sha256(path),
        "headers": headers,
        "row_count": rows_count,
        "column_stats": col_stats,
        "flat_values": flat_values,
    }


def index_jsonl(path: Path) -> dict[str, Any]:
    count = 0
    keys: set[str] = set()
    flat_values: dict[str, Any] = {}
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        for idx, line in enumerate(f):
            s = line.strip()
            if not s:
                continue
            count += 1
            try:
                obj = json.loads(s)
                if isinstance(obj, dict):
                    keys.update(obj.keys())
                    if count <= 30:
                        flat_values.update(flatten_json_values(obj, prefix=f"line[{idx}]", limit=200))
            except Exception:
                pass
    flat_values["__row_count__"] = count
    return {
        "kind": "jsonl",
        "bytes": path.stat().st_size,
        "sha256_12": _short_sha256(path),
        "row_count": count,
        "keys": sorted(keys),
        "flat_values": flat_values,
    }


def index_sqlite(path: Path) -> dict[str, Any]:
    uri = f"file:{path.as_posix()}?mode=ro"
    tables: dict[str, int] = {}
    try:
        conn = sqlite3.connect(uri, uri=True)
        cur = conn.cursor()
        names = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        for name in sorted(names):
            try:
                cnt = cur.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                tables[name] = int(cnt)
            except Exception:
                tables[name] = -1
        conn.close()
    except Exception as exc:
        return {"kind": "sqlite", "bytes": path.stat().st_size, "error": str(exc)}
    return {
        "kind": "sqlite",
        "bytes": path.stat().st_size,
        "sha256_12": _short_sha256(path),
        "table_count": len(tables),
        "table_rows": tables,
        "flat_values": {f"table.{k}.__rows__": v for k, v in tables.items()},
    }


def parse_requirements_txt(text: str) -> list[str]:
    pkgs: list[str] = []
    for ln in text.splitlines():
        s = ln.split("#", 1)[0].strip()
        if not s or s.startswith("-"):
            continue
        m = re.match(r"^([A-Za-z0-9_.\-]+)", s)
        if m:
            pkgs.append(m.group(1))
    return pkgs


def build_index(
    repo: Path,
    *,
    artifacts_dirs: list[Path] | None = None,
    paper_path: Path | None = None,
    extra_excludes: list[str] | None = None,
) -> dict[str, Any]:
    extra_excludes = extra_excludes or []
    artifacts_dirs = artifacts_dirs or []

    py_files: list[dict[str, Any]] = []
    js_ts_files: list[dict[str, Any]] = []
    other_code_files: list[dict[str, Any]] = []
    sql_files: list[dict[str, Any]] = []
    all_routes: list[dict[str, Any]] = []
    all_tables: set[str] = set()
    package_manifests: dict[str, Any] = {}
    structured_artifacts: dict[str, Any] = {}
    artifact_dir_counts: dict[str, int] = {}
    non_priority_ingested = 0
    priority_ingested = 0
    skipped_bulk_artifacts: dict[str, dict[str, Any]] = {}
    binary_assets_sample: list[dict[str, Any]] = []
    binary_assets_by_dir_ext: dict[str, dict[str, Any]] = {}
    binary_assets_by_ext: dict[str, dict[str, Any]] = {}
    total_binary_assets = 0
    test_files: list[str] = []
    symbol_index: dict[str, list[str]] = {}

    def _register_symbol(name: str, loc: str) -> None:
        if len(name) >= 3:
            symbol_index.setdefault(name, []).append(loc)

    def _ingest_artifact(path: Path, rel_key: str) -> None:
        nonlocal total_binary_assets, non_priority_ingested, priority_ingested
        ext = path.suffix.lower()
        name_low = path.name.lower()
        if name_low in LOCKFILE_NAMES or name_low in MANIFEST_FILENAMES:
            return
        try:
            size = path.stat().st_size
        except OSError:
            return

        if ext in STRUCTURED_ARTIFACT_EXTS:
            parent_key = str(Path(rel_key).parent).replace("\\", "/")
            is_priority = bool(PRIORITY_ARTIFACT_RE.search(path.name))
            dir_cnt = artifact_dir_counts.get(parent_key, 0)
            over_cap = (
                (not is_priority and (dir_cnt >= MAX_DETAILED_JSON_PER_DIR or non_priority_ingested >= MAX_TOTAL_NON_PRIORITY_ARTIFACTS))
                or (is_priority and priority_ingested >= MAX_TOTAL_PRIORITY_ARTIFACTS)
            )
            if over_cap:
                top_bucket = "/".join(Path(rel_key).parts[:3]) if len(Path(rel_key).parts) >= 3 else parent_key
                bucket = skipped_bulk_artifacts.setdefault(top_bucket, {"count": 0, "total_bytes": 0, "sample": []})
                bucket["count"] += 1
                bucket["total_bytes"] += size
                if len(bucket["sample"]) < 5:
                    bucket["sample"].append(rel_key)
                return
            artifact_dir_counts[parent_key] = dir_cnt + 1
            if is_priority:
                priority_ingested += 1
            else:
                non_priority_ingested += 1

            if ext in {".sqlite", ".sqlite3", ".db"}:
                structured_artifacts[rel_key] = index_sqlite(path)
                return
            if size > MAX_ARTIFACT_FILE_BYTES:
                structured_artifacts[rel_key] = {
                    "kind": ext.lstrip("."),
                    "bytes": size,
                    "skipped_reason": f"File exceeds {MAX_ARTIFACT_FILE_BYTES} bytes cap",
                    "flat_values": {},
                }
                return
            if ext == ".json":
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    structured_artifacts[rel_key] = {
                        "kind": "json",
                        "bytes": size,
                        "sha256_12": _short_sha256(path),
                        "top_keys": list(data.keys())[:50] if isinstance(data, dict) else f"list({len(data)})",
                        "flat_values": flatten_json_values(data),
                    }
                except Exception as exc:
                    structured_artifacts[rel_key] = {"kind": "json", "bytes": size, "parse_error": str(exc), "flat_values": {}}
            elif ext in {".csv", ".tsv"}:
                structured_artifacts[rel_key] = index_csv_tsv(path, "," if ext == ".csv" else "\t")
            elif ext == ".jsonl":
                structured_artifacts[rel_key] = index_jsonl(path)
        elif ext in BINARY_ASSET_EXTS:
            total_binary_assets += 1
            b_ext = binary_assets_by_ext.setdefault(ext, {"count": 0, "total_bytes": 0})
            b_ext["count"] += 1
            b_ext["total_bytes"] += size
            parent_key = str(Path(rel_key).parent).replace("\\", "/")
            dir_ext_key = f"{parent_key}/*{ext}"
            b_dir = binary_assets_by_dir_ext.setdefault(dir_ext_key, {"count": 0, "total_bytes": 0, "sample": []})
            b_dir["count"] += 1
            b_dir["total_bytes"] += size
            if len(b_dir["sample"]) < 5:
                b_dir["sample"].append(rel_key)
            if len(binary_assets_sample) < MAX_DETAILED_BINARY_LIST:
                binary_assets_sample.append({"path": rel_key, "ext": ext, "bytes": size})

    # 1. Scan repository root (code + manifests + in-repo structured artifacts/assets)
    for path, rel_str in iter_whitelisted_files(repo, paper_path=paper_path, extra_excludes=extra_excludes):
        ext = path.suffix.lower()
        name_low = path.name.lower()

        if ext == ".py":
            info = index_python_file(path, rel_str)
            py_files.append(info)
            if info.get("is_test"):
                test_files.append(rel_str)
            for rt in info.get("routes", []):
                all_routes.append({**rt, "file": rel_str})
            all_tables.update(info.get("sql_tables", []))
            for fn in info.get("functions", []):
                _register_symbol(fn["name"], f"{rel_str}:{fn['line']}")
            for cl in info.get("classes", []):
                _register_symbol(cl["name"], f"{rel_str}:{cl['line']}")
            for k, v in info.get("constants", {}).items():
                _register_symbol(k, f"{rel_str}:{v['line']}")
        elif ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
            info = index_js_ts_file(path, rel_str)
            js_ts_files.append(info)
            if info.get("is_test"):
                test_files.append(rel_str)
            for rt in info.get("routes", []):
                all_routes.append({**rt, "file": rel_str})
            for ex in info.get("exports", []):
                _register_symbol(ex["name"], f"{rel_str}:{ex['line']}")
        elif ext in {".go", ".rs", ".java", ".kt", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".cs"}:
            info = index_c_family_file(path, rel_str)
            other_code_files.append(info)
            if info.get("is_test"):
                test_files.append(rel_str)
            for sym in info.get("symbols", []):
                _register_symbol(sym["name"], f"{rel_str}:{sym['line']}")
        elif ext == ".sql":
            raw = path.read_text(encoding="utf-8", errors="ignore")
            cleaned, exec_lines = strip_sql_preserve_lines(raw)
            tables = sorted(
                set(
                    re.findall(
                        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?([A-Za-z_][A-Za-z0-9_]*)[`\"']?",
                        cleaned,
                        re.I,
                    )
                )
            )
            views = sorted(
                set(
                    re.findall(
                        r"CREATE\s+VIEW\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"']?([A-Za-z_][A-Za-z0-9_]*)[`\"']?",
                        cleaned,
                        re.I,
                    )
                )
            )
            pragmas = sorted(set(re.findall(r"PRAGMA\s+([A-Za-z0-9_]+\s*=\s*[^;\n]+)", cleaned, re.I)))
            all_tables.update(tables)
            for t in tables:
                _register_symbol(t, rel_str)
            sql_files.append({"path": rel_str, "loc_executable": len(exec_lines), "tables": tables, "views": views, "pragmas": pragmas})
        elif name_low in MANIFEST_FILENAMES or (name_low.startswith("requirements") and ext == ".txt"):
            raw = path.read_text(encoding="utf-8", errors="ignore")
            if name_low == "package.json":
                try:
                    package_manifests[rel_str] = json.loads(raw)
                except Exception:
                    package_manifests[rel_str] = raw[:4000]
            elif name_low.startswith("requirements"):
                package_manifests[rel_str] = {"packages": parse_requirements_txt(raw)}
            else:
                package_manifests[rel_str] = raw[:12000]
        elif ext in STRUCTURED_ARTIFACT_EXTS or ext in BINARY_ASSET_EXTS:
            _ingest_artifact(path, rel_str)

    # 2. Scan optional external/explicit project output directories
    for idx_i, art_dir in enumerate(artifacts_dirs):
        art_root = art_dir.resolve()
        if not art_root.exists():
            continue
        prefix = f"@artifacts[{idx_i}]/" if not art_root.is_relative_to(repo) else ""
        for path, rel_str in iter_whitelisted_files(
            art_root, paper_path=paper_path, extra_excludes=extra_excludes, is_artifact_root=True
        ):
            rel_key = (
                str(path.resolve().relative_to(repo)).replace("\\", "/")
                if path.resolve().is_relative_to(repo)
                else f"{prefix}{rel_str}"
            )
            if rel_key not in structured_artifacts:
                _ingest_artifact(path, rel_key)

    artifacts_present = bool(structured_artifacts or total_binary_assets > 0 or skipped_bulk_artifacts)
    total_exec_loc = (
        sum(f.get("loc_executable", 0) for f in py_files)
        + sum(f.get("loc_executable", 0) for f in js_ts_files)
        + sum(f.get("loc_executable", 0) for f in other_code_files)
        + sum(f.get("loc_executable", 0) for f in sql_files)
    )

    return {
        "policy": "ZERO_TEXT_CONTAMINATION (all prose *.md/*.txt/*.docx/*.pdf/docs/README/comments/docstrings physically excluded)",
        "repo": str(repo),
        "artifacts_dirs": [str(d.resolve()) for d in artifacts_dirs],
        "artifacts_present": artifacts_present,
        "summary": {
            "python_files": len(py_files),
            "js_ts_files": len(js_ts_files),
            "other_code_files": len(other_code_files),
            "sql_files": len(sql_files),
            "total_executable_loc": total_exec_loc,
            "unique_sql_tables": len(all_tables),
            "api_routes": len(all_routes),
            "test_files": len(sorted(set(test_files))),
            "package_manifests": len(package_manifests),
            "structured_artifacts_detailed": len(structured_artifacts),
            "structured_artifacts_bulk_dirs": len(skipped_bulk_artifacts),
            "binary_assets": total_binary_assets,
            "binary_assets_by_ext": binary_assets_by_ext,
        },
        "sql_tables": sorted(all_tables),
        "sql_files": sql_files,
        "routes": all_routes,
        "package_manifests": package_manifests,
        "symbol_index": {k: v[:10] for k, v in sorted(symbol_index.items())},
        "python_files": py_files,
        "js_ts_files": js_ts_files,
        "other_code_files": other_code_files,
        "structured_artifacts": structured_artifacts,
        "skipped_bulk_artifacts": skipped_bulk_artifacts,
        "binary_assets_by_dir_ext": binary_assets_by_dir_ext,
        "binary_assets": binary_assets_sample,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build universal zero-text code & optional artifact evidence index.")
    parser.add_argument("--repo", default=".", help="Project repository root directory")
    parser.add_argument(
        "--artifacts",
        action="append",
        default=[],
        help="Optional directory containing project outputs/artifacts (may be repeated)",
    )
    parser.add_argument("--paper", default=None, help="Optional target paper path (automatically excluded)")
    parser.add_argument("--exclude", action="append", default=[], help="Extra relative paths/globs to exclude")
    parser.add_argument("--out", required=True, help="Output JSON index path")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)

    idx = build_index(
        repo,
        artifacts_dirs=[Path(a) for a in args.artifacts],
        paper_path=Path(args.paper) if args.paper else None,
        extra_excludes=args.exclude,
    )
    out.write_text(json.dumps(idx, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"Wrote universal zero-text code/artifact index: {out}")
    print(f"Project output artifacts present: {idx['artifacts_present']}")
    print(json.dumps(idx["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
