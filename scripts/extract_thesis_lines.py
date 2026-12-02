"""Multi-format paper/thesis line-by-line extractor, pre-matcher, and large-scale chunk planner.

Supports:
- Markdown (.md, .markdown)
- LaTeX (.tex) with recursive \\input{} / \\include{} resolution preserving exact source_file:line
- Word (.docx) using pure Python stdlib zipfile + XML parsing (zero external deps!)
- PDF (.pdf) using pymupdf (fitz), pypdf, or pdfplumber if installed

Outputs:
- Complete line/unit ledger JSON (1..N) with structural classification, extracted numbers,
  code/file/route identifiers pre-checked against the zero-text code/artifact index,
  and embedded figure/asset existence checks.
- Optional section-aligned audit chunks (--chunks-dir) for parallel large-scale verification.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any

CLAIM_BEARING_KINDS = {
    "SUBSTANTIVE_PROSE",
    "TABLE_ROW",
    "EQUATION",
    "CODE_COMMAND",
    "FIGURE_CAPTION",
    "FIGURE_EMBED",
}

TOC_SECTION_TITLES = {"目录", "目 录", "contents", "table of contents"}
REF_SECTION_TITLES = {"参考文献", "references", "bibliography"}
ACK_SECTION_TITLES = {"致谢", "致 谢", "acknowledgements", "acknowledgments"}


def _norm_heading(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip()).lower()


def classify_markdown_line(line: str, in_meta: bool, in_code: bool, section: str) -> str:
    s = line.strip()
    if not s:
        return "BLANK"
    if in_meta or s.startswith("<!--") or s.endswith("-->"):
        return "META"
    if s in ("---", "***", "___"):
        return "DIVIDER"
    if in_code or s.startswith("```"):
        return "CODE_COMMAND"
    if s.startswith("#"):
        return "HEADING"
    sec_norm = _norm_heading(section)
    if sec_norm in TOC_SECTION_TITLES:
        return "TOC_ENTRY"
    if sec_norm in REF_SECTION_TITLES:
        return "REFERENCE_ENTRY"
    if sec_norm in ACK_SECTION_TITLES:
        return "ACKNOWLEDGEMENTS"
    if s.startswith("!["):
        return "FIGURE_EMBED"
    if re.match(r"^\*\*(图|表|Figure|Fig\.|Table)\s+[\dA-Za-z]+[\-–.]\d+", s, re.I):
        return "FIGURE_CAPTION"
    if s.startswith("|"):
        return "TABLE_DIVIDER" if re.match(r"^\|[\s:\-|]+\|$", s) else "TABLE_ROW"
    if s.startswith("$$"):
        return "EQUATION"
    if re.match(r"^(关键词|关键字|keywords|key\s+words)\s*[：:]", s, re.I):
        return "KEYWORDS"
    return "SUBSTANTIVE_PROSE"


def extract_numbers(text: str) -> list[str]:
    cleaned = re.sub(r"\[\d+(?:[,\-–\s]+\d+)*\]", "", text)
    cleaned = re.sub(r"\\(?:cite|ref|eqref|tag)\{[^}]+\}", "", cleaned)
    cleaned = re.sub(r"(?:图|表|式|引理|定理|章节|Figure|Fig\.|Table|Eq\.|Section)\s*\(?\d+[\-–.]\d+\)?", "", cleaned, flags=re.I)
    return re.findall(r"\d+(?:,\d{3})*(?:\.\d+)?%?", cleaned)


def extract_code_identifiers(text: str) -> list[str]:
    ids: list[str] = []
    # Backticked tokens (`foo_bar`, `backend/app.py`, `/api/v1/items`)
    for m in re.finditer(r"`([^`\n]{2,80})`", text):
        tok = m.group(1).strip()
        if re.search(r"[A-Za-z_]", tok):
            ids.append(tok)
    # Explicit file paths or snake_case symbols in prose
    for m in re.finditer(r"\b([A-Za-z][A-Za-z0-9_\-/]*\.(?:py|ts|tsx|js|jsx|sql|json|csv|go|rs|java|cpp|c|h))\b", text):
        ids.append(m.group(1))
    # Explicit API routes like /api/v1/...
    for m in re.finditer(r"(?<![A-Za-z0-9])(/(?:api|v\d+)/[A-Za-z0-9_\-/{}]+)", text):
        ids.append(m.group(1))
    # Deduplicate preserving order
    seen: set[str] = set()
    out: list[str] = []
    for item in ids:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def extract_asset_refs(text: str) -> list[str]:
    refs: list[str] = []
    for m in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text):
        refs.append(m.group(1).strip())
    for m in re.finditer(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", text):
        refs.append(m.group(1).strip())
    return refs


def parse_markdown(path: Path) -> list[dict[str, Any]]:
    lines = path.read_text(encoding="utf-8").splitlines()
    units: list[dict[str, Any]] = []
    section = "META"
    subsection = ""
    in_meta = False
    in_code = False

    for lineno, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("<!--"):
            in_meta = True
        if s.startswith("```"):
            in_code = not in_code
        if not in_meta and not in_code:
            if s.startswith("# "):
                section = s[2:].strip()
                subsection = ""
            elif s.startswith("## "):
                subsection = s[3:].strip()
        kind = classify_markdown_line(line, in_meta, in_code, section)
        if s.endswith("-->"):
            in_meta = False

        units.append(
            {
                "unit_id": f"L{lineno:04d}",
                "source_file": path.name,
                "line": lineno,
                "section": section,
                "subsection": subsection,
                "kind": kind,
                "text": s,
            }
        )
    return units


def parse_latex(path: Path, visited: set[Path] | None = None) -> list[dict[str, Any]]:
    visited = visited or set()
    resolved = path.resolve()
    if resolved in visited:
        return []
    visited.add(resolved)

    units: list[dict[str, Any]] = []
    section = "PREAMBLE"
    subsection = ""
    in_eq = False
    in_table = False
    in_code = False
    in_bib = False

    lines = resolved.read_text(encoding="utf-8", errors="ignore").splitlines()
    for lineno, line in enumerate(lines, 1):
        # Strip LaTeX % comments (outside escaped \%)
        clean = re.sub(r"(?<!\\)%.*$", "", line).strip()

        # Recursively resolve \input{} or \include{}
        inc = re.match(r"^\\(?:input|include)\{([^}]+)\}", clean)
        if inc:
            target = inc.group(1).strip()
            cand = resolved.parent / (target if target.endswith(".tex") else target + ".tex")
            if cand.exists():
                units.extend(parse_latex(cand, visited))
                continue

        if re.search(r"\\begin\{(?:equation|align|gather|multline)\*?\}", clean):
            in_eq = True
        if re.search(r"\\begin\{(?:tabular|longtable)\*?\}", clean):
            in_table = True
        if re.search(r"\\begin\{(?:lstlisting|verbatim|minted)\}", clean):
            in_code = True
        if re.search(r"\\begin\{thebibliography\}", clean):
            in_bib = True

        m_sec = re.search(r"\\(?:chapter|section)\*?\{([^}]+)\}", clean)
        m_sub = re.search(r"\\subsection\*?\{([^}]+)\}", clean)
        if m_sec:
            section = m_sec.group(1).strip()
            subsection = ""
            kind = "HEADING"
        elif m_sub:
            subsection = m_sub.group(1).strip()
            kind = "HEADING"
        elif not clean:
            kind = "BLANK"
        elif in_bib or clean.startswith("\\bibitem"):
            kind = "REFERENCE_ENTRY"
        elif in_code:
            kind = "CODE_COMMAND"
        elif in_eq or clean.startswith("$$") or clean.startswith("\\["):
            kind = "EQUATION"
        elif "\\includegraphics" in clean:
            kind = "FIGURE_EMBED"
        elif clean.startswith("\\caption"):
            kind = "FIGURE_CAPTION"
        elif in_table and "&" in clean:
            kind = "TABLE_ROW"
        elif clean.startswith("\\") and not re.search(r"[A-Za-z0-9\u4e00-\u9fff]{3,}", re.sub(r"\\[A-Za-z]+\*?(\[[^\]]*\])?", "", clean)):
            kind = "META"
        else:
            kind = "SUBSTANTIVE_PROSE"

        units.append(
            {
                "unit_id": f"{resolved.stem}:L{lineno:04d}",
                "source_file": resolved.name,
                "line": lineno,
                "section": section,
                "subsection": subsection,
                "kind": kind,
                "text": clean,
            }
        )

        if re.search(r"\\end\{(?:equation|align|gather|multline)\*?\}", clean):
            in_eq = False
        if re.search(r"\\end\{(?:tabular|longtable)\*?\}", clean):
            in_table = False
        if re.search(r"\\end\{(?:lstlisting|verbatim|minted)\}", clean):
            in_code = False
        if re.search(r"\\end\{thebibliography\}", clean):
            in_bib = False

    return units


def parse_docx(path: Path) -> list[dict[str, Any]]:
    """Pure stdlib DOCX parser extracting paragraphs, headings, and table rows with exact indices."""
    W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    M_NS = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"

    with zipfile.ZipFile(path, "r") as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    body = root.find(f"{W_NS}body")
    if body is None:
        return []

    units: list[dict[str, Any]] = []
    section = "META"
    subsection = ""
    idx = 0

    for child in body:
        tag = child.tag
        if tag == f"{W_NS}p":
            idx += 1
            style_el = child.find(f"{W_NS}pPr/{W_NS}pStyle")
            style_val = (style_el.attrib.get(f"{W_NS}val", "") if style_el is not None else "").lower()
            texts = [t.text for t in child.iter() if t.tag in (f"{W_NS}t", f"{M_NS}t") and t.text]
            has_math = child.find(f".//{M_NS}oMath") is not None or child.find(f".//{M_NS}oMathPara") is not None
            txt = "".join(texts).strip()

            if not txt:
                kind = "BLANK"
            elif "heading1" in style_val or style_val in {"1", "标题 1", "heading 1"}:
                section = txt
                subsection = ""
                kind = "HEADING"
            elif "heading2" in style_val or style_val in {"2", "标题 2", "heading 2"}:
                subsection = txt
                kind = "HEADING"
            elif "heading" in style_val or "toc" in style_val:
                kind = "TOC_ENTRY" if "toc" in style_val else "HEADING"
            elif _norm_heading(section) in REF_SECTION_TITLES:
                kind = "REFERENCE_ENTRY"
            elif _norm_heading(section) in ACK_SECTION_TITLES:
                kind = "ACKNOWLEDGEMENTS"
            elif has_math and len(txt) < 120:
                kind = "EQUATION"
            elif re.match(r"^(图|表|Figure|Fig\.|Table)\s+[\dA-Za-z]+[\-–.]\d+", txt, re.I):
                kind = "FIGURE_CAPTION"
            else:
                kind = "SUBSTANTIVE_PROSE"

            units.append(
                {
                    "unit_id": f"P{idx:04d}",
                    "source_file": path.name,
                    "line": idx,
                    "section": section,
                    "subsection": subsection,
                    "kind": kind,
                    "text": txt,
                }
            )
        elif tag == f"{W_NS}tbl":
            for r_i, tr in enumerate(child.findall(f"{W_NS}tr"), 1):
                idx += 1
                cells = []
                for tc in tr.findall(f"{W_NS}tc"):
                    c_texts = [t.text for t in tc.iter() if t.tag in (f"{W_NS}t", f"{M_NS}t") and t.text]
                    cells.append("".join(c_texts).strip())
                row_txt = " | ".join(cells).strip()
                units.append(
                    {
                        "unit_id": f"P{idx:04d}",
                        "source_file": path.name,
                        "line": idx,
                        "section": section,
                        "subsection": subsection,
                        "kind": "TABLE_ROW" if row_txt else "BLANK",
                        "text": f"| {row_txt} |" if row_txt else "",
                    }
                )
    return units


def parse_pdf(path: Path) -> list[dict[str, Any]]:
    pages_text: list[tuple[int, str]] = []
    try:
        import fitz  # type: ignore

        doc = fitz.open(str(path))
        for pno, page in enumerate(doc, 1):
            pages_text.append((pno, page.get_text("text")))
    except ImportError:
        try:
            from pypdf import PdfReader  # type: ignore

            reader = PdfReader(str(path))
            for pno, page in enumerate(reader.pages, 1):
                pages_text.append((pno, page.extract_text() or ""))
        except ImportError:
            try:
                import pdfplumber  # type: ignore

                with pdfplumber.open(str(path)) as pdf:
                    for pno, page in enumerate(pdf.pages, 1):
                        pages_text.append((pno, page.extract_text() or ""))
            except ImportError:
                print(
                    "ERROR: PDF parsing requires one of: pymupdf (fitz), pypdf, or pdfplumber. "
                    "Install one (e.g., pip install pypdf) or supply the .md/.tex/.docx source.",
                    file=sys.stderr,
                )
                sys.exit(2)

    units: list[dict[str, Any]] = []
    section = "PDF"
    g_idx = 0
    for pno, text in pages_text:
        for lno, line in enumerate(text.splitlines(), 1):
            g_idx += 1
            s = line.strip()
            if not s:
                kind = "BLANK"
            elif re.match(r"^(?:第[一二三四五六七八九十\d]+章|\d+(?:\.\d+)*)\s+\S+", s) and len(s) < 60:
                section = s
                kind = "HEADING"
            elif re.match(r"^(图|表|Figure|Fig\.|Table)\s+[\dA-Za-z]+[\-–.]\d+", s, re.I):
                kind = "FIGURE_CAPTION"
            else:
                kind = "SUBSTANTIVE_PROSE"
            units.append(
                {
                    "unit_id": f"PG{pno:03d}:L{lno:03d}",
                    "source_file": path.name,
                    "page": pno,
                    "line": g_idx,
                    "section": section,
                    "subsection": "",
                    "kind": kind,
                    "text": s,
                }
            )
    return units


def build_lookups(index: dict[str, Any]) -> tuple[set[str], set[str], set[str], set[str]]:
    """Build fast lookup sets for numbers, symbols, routes, and file basenames/paths."""
    num_vals: set[str] = set()
    for v in index.get("summary", {}).values():
        if isinstance(v, (int, float)):
            num_vals.add(str(v))

    artifacts_dict = index.get("structured_artifacts", index.get("experiment_artifacts", {}))
    for art in artifacts_dict.values():
        for v in art.get("flat_values", {}).values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                num_vals.add(str(v))
                num_vals.add(f"{v:.1f}")
                num_vals.add(f"{v:.2f}")
                num_vals.add(f"{v:.3f}")
                num_vals.add(f"{v:.4f}")
                if 0 <= v <= 10:
                    num_vals.add(f"{v*100:.0f}%")
                    num_vals.add(f"{v*100:.1f}%")
                    num_vals.add(f"{v*100:.2f}%")
                    num_vals.add(f"{v*100:.3f}%")
            elif isinstance(v, str):
                num_vals.add(v.strip())

    # Also add numeric constants from Python files
    for pf in index.get("python_files", []):
        for c in pf.get("constants", {}).values():
            val = c.get("value")
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                num_vals.add(str(val))

    symbols: set[str] = set(index.get("symbol_index", {}).keys())
    symbols.update(index.get("sql_tables", []))
    routes: set[str] = {r.get("path", "") for r in index.get("routes", []) if r.get("path")}
    file_paths: set[str] = set()
    for bucket in ("python_files", "js_ts_files", "other_code_files", "sql_files", "binary_assets"):
        for item in index.get(bucket, []):
            p = item.get("path", "")
            if p:
                file_paths.add(p)
                file_paths.add(Path(p).name)
    for k in artifacts_dict.keys():
        file_paths.add(k)
        file_paths.add(Path(k).name)
    for k in index.get("package_manifests", {}).keys():
        file_paths.add(k)
        file_paths.add(Path(k).name)

    return num_vals, symbols, routes, file_paths


def plan_chunks(ledger: list[dict[str, Any]], chunks_dir: Path, chunk_size: int) -> dict[str, Any]:
    """Partition claim-bearing units into section-aligned chunks for large-scale parallel auditing."""
    chunks_dir.mkdir(parents=True, exist_ok=True)
    claim_rows = [r for r in ledger if r["kind"] in CLAIM_BEARING_KINDS]

    chunks: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    cur_sec: str | None = None

    for row in claim_rows:
        # Prefer breaking on section boundary once >= 60% of chunk_size
        if cur and (
            len(cur) >= chunk_size
            or (row["section"] != cur_sec and len(cur) >= max(15, int(chunk_size * 0.6)))
        ):
            chunks.append(cur)
            cur = []
        cur.append(row)
        cur_sec = row["section"]
    if cur:
        chunks.append(cur)

    manifest_entries: list[dict[str, Any]] = []
    for idx, ch in enumerate(chunks, 1):
        cid = f"chunk_{idx:02d}"
        cfile = chunks_dir / f"{cid}.json"
        cfile.write_text(json.dumps(ch, ensure_ascii=False, indent=2), encoding="utf-8")
        sections = []
        for r in ch:
            if r["section"] not in sections:
                sections.append(r["section"])
        manifest_entries.append(
            {
                "chunk_id": cid,
                "file": str(cfile),
                "unit_count": len(ch),
                "first_unit": ch[0]["unit_id"],
                "last_unit": ch[-1]["unit_id"],
                "sections": sections,
            }
        )

    manifest = {
        "total_claim_bearing_units": len(claim_rows),
        "chunk_size_target": chunk_size,
        "chunk_count": len(chunks),
        "chunks": manifest_entries,
    }
    (chunks_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract multi-format paper/thesis ledger and plan large-scale audit chunks.")
    parser.add_argument("--thesis", "--paper", dest="paper", required=True, help="Path to paper/thesis (.md, .tex, .docx, .pdf)")
    parser.add_argument("--index", required=True, help="Path to zero-text code/artifact index JSON")
    parser.add_argument("--out", required=True, help="Output JSON ledger path")
    parser.add_argument("--chunks-dir", default=None, help="Optional directory to emit section-aligned chunks for parallel auditing")
    parser.add_argument("--chunk-size", type=int, default=50, help="Target claim-bearing units per chunk (default: 50)")
    args = parser.parse_args()

    paper_path = Path(args.paper).resolve()
    index = json.loads(Path(args.index).resolve().read_text(encoding="utf-8"))
    num_lookup, sym_lookup, route_lookup, file_lookup = build_lookups(index)

    ext = paper_path.suffix.lower()
    if ext in {".md", ".markdown"}:
        raw_units = parse_markdown(paper_path)
    elif ext == ".tex":
        raw_units = parse_latex(paper_path)
    elif ext == ".docx":
        raw_units = parse_docx(paper_path)
    elif ext == ".pdf":
        raw_units = parse_pdf(paper_path)
    else:
        print(f"ERROR: Unsupported paper format '{ext}'. Supported: .md, .tex, .docx, .pdf", file=sys.stderr)
        sys.exit(2)

    ledger: list[dict[str, Any]] = []
    repo_root = Path(index.get("repo", ".")).resolve()

    for u in raw_units:
        kind = u["kind"]
        s = u["text"]
        is_claim = kind in CLAIM_BEARING_KINDS

        nums = extract_numbers(s) if is_claim else []
        matched_nums = [n for n in nums if n.replace(",", "") in num_lookup or n in num_lookup]
        unmatched_nums = [n for n in nums if n not in matched_nums]

        idents = extract_code_identifiers(s) if is_claim else []
        matched_idents = [
            tok
            for tok in idents
            if tok in sym_lookup or tok in route_lookup or tok in file_lookup or Path(tok).name in file_lookup
        ]
        unmatched_idents = [tok for tok in idents if tok not in matched_idents]

        asset_refs = extract_asset_refs(s) if is_claim else []
        missing_assets = []
        for ref in asset_refs:
            if ref.startswith(("http://", "https://")):
                continue
            cand1 = (paper_path.parent / ref).resolve()
            cand2 = (repo_root / ref).resolve()
            if not cand1.exists() and not cand2.exists():
                missing_assets.append(ref)

        ledger.append(
            {
                **u,
                "is_claim_bearing": is_claim,
                "numbers": nums,
                "auto_matched_artifact_numbers": matched_nums,
                "needs_code_or_manual_check_numbers": unmatched_nums,
                "code_identifiers": idents,
                "matched_code_identifiers": matched_idents,
                "unmatched_code_identifiers": unmatched_idents,
                "referenced_assets": asset_refs,
                "missing_referenced_assets": missing_assets,
            }
        )

    out_path = Path(args.out).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(ledger, ensure_ascii=False, indent=2), encoding="utf-8")

    by_kind: dict[str, int] = {}
    for row in ledger:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + 1

    claim_units = [r for r in ledger if r["is_claim_bearing"]]
    print(f"Extracted {len(ledger)} units ({len(claim_units)} claim-bearing) from {paper_path.name} -> {out_path}")
    print("Counts by kind:", json.dumps(by_kind, ensure_ascii=False))
    print(f"Artifacts present in index: {index.get('artifacts_present', False)}")

    if args.chunks_dir:
        manifest = plan_chunks(ledger, Path(args.chunks_dir).resolve(), args.chunk_size)
        print(f"Planned {manifest['chunk_count']} audit chunk(s) in {Path(args.chunks_dir).resolve()}")


if __name__ == "__main__":
    main()
