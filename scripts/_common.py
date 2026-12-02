"""Shared zero-text-contamination utilities for thesis-code-grounding-auditor.

Enforces the Iron Wall protocol:
- Physically excludes all prose/documentation files (*.md, *.txt, *.docx, *.pdf, docs/, README*, etc.)
- Strips comments and Python docstrings while preserving exact 1-based line numbers
- Provides reusable path-whitelist and test-path classification helpers
"""

from __future__ import annotations

import ast
import fnmatch
import io
import os
import tokenize
from pathlib import Path
from typing import Iterable

PROSE_EXTENSIONS = {
    ".md",
    ".markdown",
    ".txt",
    ".rst",
    ".adoc",
    ".org",
    ".docx",
    ".doc",
    ".pdf",
    ".pptx",
    ".ppt",
    ".rtf",
    ".odt",
    ".pages",
    ".tex",
    ".bib",
    ".cls",
    ".sty",
}

PROSE_FILENAME_GLOBS = (
    "readme*",
    "changelog*",
    "history*",
    "license*",
    "notice*",
    "contributing*",
    "code_of_conduct*",
    "security*",
    "agents*",
    "claude*",
    "gemini*",
    "context*",
    "todo*",
    "design*",
    "proposal*",
    "notes*",
    "spec*",
    "roadmap*",
    "summary*",
)

EXCLUDED_DIR_NAMES = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    ".env",
    ".runtime",
    ".cache",
    ".tmp",
    ".idea",
    ".vscode",
    ".ipynb_checkpoints",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    "dist",
    "build",
    "target",
    "out",
    ".next",
    ".nuxt",
    "coverage",
    "htmlcov",
    ".agents",
    ".agent",
    ".claude",
    ".cursor",
    ".codex",
    "docs",
    "doc",
    "documentation",
    "design",
    "designs",
    "notes",
    "wiki",
    "paper",
    "papers",
    "thesis",
    "manuscript",
    "paper-context",
    "paper-output",
    "audit-output",
    "references",
    "literature",
    "slides",
}

CODE_EXTENSIONS = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".sql",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".c",
    ".h",
    ".cpp",
    ".cc",
    ".cxx",
    ".hpp",
    ".hh",
    ".cs",
    ".sh",
    ".bash",
    ".ps1",
}

MANIFEST_FILENAMES = {
    "package.json",
    "pyproject.toml",
    "setup.cfg",
    "setup.py",
    "cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "cmakelists.txt",
    "makefile",
    "dockerfile",
}

STRUCTURED_ARTIFACT_EXTS = {
    ".json",
    ".jsonl",
    ".csv",
    ".tsv",
    ".sqlite",
    ".sqlite3",
    ".db",
}

BINARY_ASSET_EXTS = {
    ".png",
    ".svg",
    ".jpg",
    ".jpeg",
    ".webp",
    ".step",
    ".stp",
    ".iges",
    ".igs",
    ".stl",
    ".obj",
    ".glb",
    ".gltf",
    ".pt",
    ".pth",
    ".ckpt",
    ".onnx",
    ".safetensors",
    ".h5",
    ".hdf5",
    ".npy",
    ".npz",
    ".parquet",
    ".feather",
    ".arrow",
    ".pkl",
    ".joblib",
}

LOCKFILE_NAMES = {
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "cargo.lock",
    "composer.lock",
    "tsconfig.json",
    "tsconfig.app.json",
    "tsconfig.node.json",
    "jsconfig.json",
    "eslint.config.json",
    ".eslintrc.json",
    ".prettierrc.json",
}

TEST_DIR_MARKERS = {"test", "tests", "__tests__", "spec", "specs", "e2e", "integration_tests"}


def normalize_rel(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve())).replace("\\", "/")
    except ValueError:
        return str(path).replace("\\", "/")


def is_excluded_dir_name(dirname: str) -> bool:
    low = dirname.lower()
    if low in EXCLUDED_DIR_NAMES:
        return True
    if low.startswith(".venv") or low.startswith("venv") or low.endswith(".egg-info"):
        return True
    return False


def is_prose_filename(filename: str) -> bool:
    low = filename.lower()
    ext = Path(low).suffix
    if ext in PROSE_EXTENSIONS:
        return True
    # Never misclassify real executable code, structured data artifacts, or binary assets as prose
    if ext in CODE_EXTENSIONS or ext in STRUCTURED_ARTIFACT_EXTS or ext in BINARY_ASSET_EXTS:
        return False
    for pat in PROSE_FILENAME_GLOBS:
        if fnmatch.fnmatch(low, pat):
            return True
    return False


def matches_extra_excludes(rel_str: str, extra_excludes: Iterable[str]) -> bool:
    norm = rel_str.replace("\\", "/").lstrip("./")
    parts = norm.split("/")
    for ex in extra_excludes:
        ex_norm = ex.replace("\\", "/").strip("/")
        if not ex_norm:
            continue
        if norm == ex_norm or norm.startswith(ex_norm + "/"):
            return True
        if fnmatch.fnmatch(norm, ex_norm) or any(fnmatch.fnmatch(p, ex_norm) for p in parts):
            return True
    return False


def is_evidence_allowed_path(
    path: Path,
    repo_root: Path,
    *,
    paper_path: Path | None = None,
    extra_excludes: Iterable[str] = (),
    allow_external_artifacts: Iterable[Path] = (),
) -> tuple[bool, str]:
    """Return (allowed, reason) under the strict Zero-Text-Contamination Iron Wall."""
    resolved = path.resolve()
    if paper_path is not None and resolved == paper_path.resolve():
        return False, "Target paper file cannot be used as self-evidence"

    # Check if inside explicit artifacts directory (still block prose files!)
    in_explicit_artifact = False
    for art_root in allow_external_artifacts:
        try:
            resolved.relative_to(art_root.resolve())
            in_explicit_artifact = True
            break
        except ValueError:
            pass

    if is_prose_filename(resolved.name):
        return False, f"Prose/documentation file blocked by Zero-Text-Contamination policy: {resolved.name}"

    if not in_explicit_artifact:
        rel_str = normalize_rel(resolved, repo_root)
        parts = Path(rel_str).parts[:-1]
        for part in parts:
            if is_excluded_dir_name(part):
                return False, f"File resides in excluded directory '{part}': {rel_str}"
        if matches_extra_excludes(rel_str, extra_excludes):
            return False, f"File matches exclusion rule: {rel_str}"

    return True, "OK"


def is_test_path(rel_str: str) -> bool:
    norm = rel_str.replace("\\", "/").lower()
    parts = norm.split("/")
    if any(p in TEST_DIR_MARKERS for p in parts[:-1]):
        return True
    name = parts[-1]
    if (
        name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_test.go")
        or name.endswith("_test.rs")
        or ".test." in name
        or ".spec." in name
        or name in ("conftest.py", "pytest.ini")
    ):
        return True
    return False


def iter_whitelisted_files(
    root: Path,
    *,
    paper_path: Path | None = None,
    extra_excludes: Iterable[str] = (),
    is_artifact_root: bool = False,
):
    """Yield (abs_path, rel_str) for every non-prose file under root (fast, zero per-file resolve())."""
    root = root.resolve()
    root_str = str(root)
    paper_str = str(paper_path.resolve()).lower() if paper_path else None
    extra_list = tuple(extra_excludes)

    for dirpath, dirnames, filenames in os.walk(root_str):
        rel_dir = os.path.relpath(dirpath, root_str).replace("\\", "/")
        if rel_dir == ".":
            rel_dir = ""

        kept_dirs = []
        for d in sorted(dirnames):
            if not is_artifact_root and is_excluded_dir_name(d):
                continue
            if d in {".git", "__pycache__", "node_modules", ".pytest_cache"}:
                continue
            rel_d = f"{rel_dir}/{d}" if rel_dir else d
            if extra_list and matches_extra_excludes(rel_d, extra_list):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        base = Path(dirpath)
        for fn in sorted(filenames):
            if is_prose_filename(fn):
                continue
            p = base / fn
            if paper_str and str(p).lower() == paper_str:
                continue
            rel_str = f"{rel_dir}/{fn}" if rel_dir else fn
            if extra_list and matches_extra_excludes(rel_str, extra_list):
                continue
            yield p, rel_str


def strip_python_preserve_lines(source: str) -> tuple[str, set[int], bool]:
    """Strip all Python comments and module/class/function docstrings while preserving exact line numbers.

    Returns:
        (stripped_source, executable_line_numbers_1based, syntax_ok)
    """
    lines = source.splitlines()
    if not lines:
        return "", set(), True

    try:
        tree = ast.parse(source)
    except SyntaxError:
        # Fallback: strip # comments crudely while flagging syntax_ok=False
        return source, set(), False

    doc_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                doc_node = node.body[0]
                start = doc_node.lineno
                end = getattr(doc_node, "end_lineno", start) or start
                for ln in range(start, end + 1):
                    doc_lines.add(ln)

    # Mask docstrings first (preserving exact line count)
    out_lines = ["" if (i + 1) in doc_lines else ln for i, ln in enumerate(lines)]
    masked_src = "\n".join(out_lines) + ("\n" if source.endswith("\n") else "")

    # Strip exact comment spans via tokenize without shifting line numbers
    comment_cuts: dict[int, int] = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(masked_src).readline):
            if tok.type == tokenize.COMMENT:
                row, col = tok.start
                if row not in comment_cuts or col < comment_cuts[row]:
                    comment_cuts[row] = col
    except tokenize.TokenError:
        pass

    final_lines: list[str] = []
    exec_lines: set[int] = set()
    for idx, ln in enumerate(out_lines, 1):
        if idx in comment_cuts:
            ln = ln[: comment_cuts[idx]].rstrip()
        final_lines.append(ln)
        if ln.strip():
            exec_lines.add(idx)

    return "\n".join(final_lines), exec_lines, True


def strip_c_style_preserve_lines(source: str) -> tuple[str, set[int]]:
    """Strip // and /* ... */ comments from JS/TS/Java/Go/Rust/C/C++ preserving strings & exact line numbers."""
    out: list[str] = []
    i = 0
    n = len(source)
    state = "CODE"  # CODE, LINE_COMMENT, BLOCK_COMMENT, SQ, DQ, BT

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if state == "CODE":
            if ch == "/" and nxt == "/":
                state = "LINE_COMMENT"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "BLOCK_COMMENT"
                i += 2
                continue
            if ch == "'":
                state = "SQ"
                out.append(ch)
                i += 1
                continue
            if ch == '"':
                state = "DQ"
                out.append(ch)
                i += 1
                continue
            if ch == "`":
                state = "BT"
                out.append(ch)
                i += 1
                continue
            out.append(ch)
            i += 1
        elif state == "LINE_COMMENT":
            if ch == "\n":
                out.append("\n")
                state = "CODE"
            i += 1
        elif state == "BLOCK_COMMENT":
            if ch == "*" and nxt == "/":
                state = "CODE"
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                i += 1
        elif state == "SQ":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            elif ch == "'" or ch == "\n":
                state = "CODE"
                i += 1
            else:
                i += 1
        elif state == "DQ":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            elif ch == '"' or ch == "\n":
                state = "CODE"
                i += 1
            else:
                i += 1
        elif state == "BT":
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(nxt)
                i += 2
            elif ch == "`":
                state = "CODE"
                i += 1
            else:
                i += 1

    stripped = "".join(out)
    exec_lines = {idx for idx, ln in enumerate(stripped.splitlines(), 1) if ln.strip()}
    return stripped, exec_lines


def strip_sql_preserve_lines(source: str) -> tuple[str, set[int]]:
    """Strip -- and /* ... */ SQL comments while preserving string literals & exact line numbers."""
    out: list[str] = []
    i = 0
    n = len(source)
    state = "CODE"  # CODE, LINE_COMMENT, BLOCK_COMMENT, SQ

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if state == "CODE":
            if ch == "-" and nxt == "-":
                state = "LINE_COMMENT"
                i += 2
                continue
            if ch == "/" and nxt == "*":
                state = "BLOCK_COMMENT"
                i += 2
                continue
            if ch == "'":
                state = "SQ"
                out.append(ch)
                i += 1
                continue
            out.append(ch)
            i += 1
        elif state == "LINE_COMMENT":
            if ch == "\n":
                out.append("\n")
                state = "CODE"
            i += 1
        elif state == "BLOCK_COMMENT":
            if ch == "*" and nxt == "/":
                state = "CODE"
                i += 2
            elif ch == "\n":
                out.append("\n")
                i += 1
            else:
                i += 1
        elif state == "SQ":
            out.append(ch)
            if ch == "'" and nxt == "'":
                out.append(nxt)
                i += 2
            elif ch == "'":
                state = "CODE"
                i += 1
            else:
                i += 1

    stripped = "".join(out)
    exec_lines = {idx for idx, ln in enumerate(stripped.splitlines(), 1) if ln.strip()}
    return stripped, exec_lines


def strip_hash_comments_preserve_lines(source: str) -> tuple[str, set[int]]:
    """Strip # comments from shell/YAML/TOML/Makefile while preserving quotes & exact line numbers."""
    final_lines: list[str] = []
    exec_lines: set[int] = set()
    for idx, line in enumerate(source.splitlines(), 1):
        in_sq = False
        in_dq = False
        cut = len(line)
        i = 0
        while i < len(line):
            ch = line[i]
            if ch == "\\" and (in_sq or in_dq):
                i += 2
                continue
            if ch == "'" and not in_dq:
                in_sq = not in_sq
            elif ch == '"' and not in_sq:
                in_dq = not in_dq
            elif ch == "#" and not in_sq and not in_dq:
                cut = i
                break
            i += 1
        cleaned = line[:cut].rstrip()
        final_lines.append(cleaned)
        if cleaned.strip():
            exec_lines.add(idx)
    return "\n".join(final_lines), exec_lines


def strip_source_preserve_lines(path: Path, raw: str) -> tuple[str, set[int], bool]:
    """Dispatch language-appropriate line-preserving comment/docstring stripping."""
    ext = path.suffix.lower()
    if ext == ".py":
        return strip_python_preserve_lines(raw)
    if ext in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".java", ".kt", ".go", ".rs", ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".cs"}:
        s, lines = strip_c_style_preserve_lines(raw)
        return s, lines, True
    if ext == ".sql":
        s, lines = strip_sql_preserve_lines(raw)
        return s, lines, True
    if ext in {".sh", ".bash", ".ps1", ".toml", ".yaml", ".yml"} or path.name.lower() in {"makefile", "dockerfile"}:
        s, lines = strip_hash_comments_preserve_lines(raw)
        return s, lines, True
    exec_lines = {idx for idx, ln in enumerate(raw.splitlines(), 1) if ln.strip()}
    return raw, exec_lines, True
