"""Zero-Text-Contamination safe code viewer and searcher for audit agents.

Reads ONLY whitelisted executable source files, physically blocks all prose/doc files
(*.md, *.txt, docs/, README*, etc.), and strips all comments and Python docstrings
while preserving EXACT 1-based line numbers so agents can never be misled by comments.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from _common import (
    CODE_EXTENSIONS,
    MANIFEST_FILENAMES,
    is_evidence_allowed_path,
    iter_whitelisted_files,
    strip_source_preserve_lines,
)


def cmd_read(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    target = Path(args.file)
    if not target.is_absolute():
        target = (repo / target).resolve()
    else:
        target = target.resolve()

    paper_path = Path(args.paper).resolve() if args.paper else None
    allowed, reason = is_evidence_allowed_path(
        target,
        repo,
        paper_path=paper_path,
        extra_excludes=args.exclude or [],
    )
    if not allowed:
        print(f"BLOCKED BY ZERO-TEXT-CONTAMINATION POLICY: {reason}", file=sys.stderr)
        return 2

    if not target.exists() or not target.is_file():
        print(f"ERROR: File not found: {target}", file=sys.stderr)
        return 1

    raw = target.read_text(encoding="utf-8", errors="ignore")
    stripped, exec_lines, syntax_ok = strip_source_preserve_lines(target, raw)
    lines = stripped.splitlines()
    total = len(lines)

    start = max(1, args.start or 1)
    end = min(total, args.end or total)

    rel = target.relative_to(repo) if target.is_relative_to(repo) else target
    print(f"# STRIPPED EXECUTABLE VIEW: {str(rel).replace(chr(92), '/')} (lines {start}-{end} of {total}, syntax_ok={syntax_ok})")
    print("# Comments and docstrings physically stripped; original line numbers preserved.")
    for idx in range(start, end + 1):
        text = lines[idx - 1]
        if args.only_executable and idx not in exec_lines:
            continue
        marker = " " if idx in exec_lines else "~"
        print(f"L{idx:04d}{marker}| {text}")
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    repo = Path(args.repo).resolve()
    paper_path = Path(args.paper).resolve() if args.paper else None
    flags = re.IGNORECASE if args.ignore_case else 0
    try:
        pattern = re.compile(args.search, flags)
    except re.error as exc:
        print(f"ERROR: Invalid regex: {exc}", file=sys.stderr)
        return 1

    hits = 0
    max_hits = args.max_hits
    for path, rel_str in iter_whitelisted_files(
        repo, paper_path=paper_path, extra_excludes=args.exclude or []
    ):
        ext = path.suffix.lower()
        if ext not in CODE_EXTENSIONS and path.name.lower() not in MANIFEST_FILENAMES:
            continue
        if args.path_filter and args.path_filter.lower() not in rel_str.lower():
            continue
        raw = path.read_text(encoding="utf-8", errors="ignore")
        stripped, _, _ = strip_source_preserve_lines(path, raw)
        for idx, line in enumerate(stripped.splitlines(), 1):
            if line.strip() and pattern.search(line):
                print(f"{rel_str}:{idx} | {line.strip()[:180]}")
                hits += 1
                if hits >= max_hits:
                    print(f"... (truncated at {max_hits} matches)")
                    return 0
    print(f"# Total stripped-code matches: {hits}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Read or search comment-free, docstring-free executable source code with exact line numbers."
    )
    parser.add_argument("--repo", default=".", help="Repository root directory")
    parser.add_argument("--paper", default=None, help="Target paper path (automatically blocked)")
    parser.add_argument("--exclude", action="append", default=[], help="Extra relative paths or globs to exclude")
    parser.add_argument("--file", default=None, help="Source file to read (comment/docstring stripped)")
    parser.add_argument("--start", type=int, default=None, help="Start line (1-based)")
    parser.add_argument("--end", type=int, default=None, help="End line (1-based)")
    parser.add_argument("--only-executable", action="store_true", help="Omit stripped/blank lines in output")
    parser.add_argument("--search", default=None, help="Regex to search across stripped executable code")
    parser.add_argument("--path-filter", default=None, help="Optional substring filter on file paths during --search")
    parser.add_argument("-i", "--ignore-case", action="store_true", help="Case-insensitive regex search")
    parser.add_argument("--max-hits", type=int, default=120, help="Maximum search hits to display")
    args = parser.parse_args()

    if args.file:
        sys.exit(cmd_read(args))
    elif args.search:
        sys.exit(cmd_search(args))
    else:
        parser.error("Must provide either --file <path> or --search <regex>.")


if __name__ == "__main__":
    main()
