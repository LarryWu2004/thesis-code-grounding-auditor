"""Formal deterministic validator, cross-mock escalator, and final audit report compiler.

Enforces 6 hard mathematical gates OUTSIDE the LLM loop:
1. 100% Claim-Bearing Unit Coverage Gate (zero silently skipped thesis/paper lines)
2. Strict 7-Class Verdict Taxonomy Gate
3. Zero-Text-Contamination Evidence Gate (blocks any citation to README/docs/md/paper)
4. Physical Existence & Executable Non-Comment Line Gate (verifies cited file:line actually
   exists AND contains real executable non-comment/non-docstring code, or real artifact on disk)
5. Automatic Anti-Mock / Dead-Code Escalation Gate (cross-checks cited code/artifacts against
   audit_code_authenticity.py BLOCKER/MAJOR findings and escalates tainted claims to
   BACKED_BY_MOCK_OR_DEAD_CODE)
6. Final Release Gate (PASS only when 0 validation errors, 0 red-flag claims, 0 BLOCKER code defects)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from _common import is_evidence_allowed_path, strip_source_preserve_lines

VALID_VERDICTS = {
    "CODE_VERIFIED",
    "ARTIFACT_VERIFIED",
    "LITERATURE_OR_COMMON",
    "UNGROUNDED_CLAIM",
    "CONTRADICTS_CODE",
    "BACKED_BY_MOCK_OR_DEAD_CODE",
    "MISSING_ARTIFACT_EVIDENCE",
}

RED_FLAG_VERDICTS = {
    "UNGROUNDED_CLAIM",
    "CONTRADICTS_CODE",
    "BACKED_BY_MOCK_OR_DEAD_CODE",
    "MISSING_ARTIFACT_EVIDENCE",
}

CODE_REF_RE = re.compile(r"^(?P<path>[^:\s]+?):(?P<start>\d+)(?:-(?P<end>\d+))?$")


def _load_verdict_entries(verdicts_path: Path) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    files = sorted(verdicts_path.glob("*.json")) if verdicts_path.is_dir() else [verdicts_path]
    for f in files:
        if f.name == "manifest.json":
            continue
        data = json.loads(f.read_text(encoding="utf-8"))
        if isinstance(data, list):
            entries.extend(data)
        elif isinstance(data, dict) and isinstance(data.get("entries"), list):
            entries.extend(data["entries"])
        elif isinstance(data, dict) and isinstance(data.get("verdicts"), list):
            entries.extend(data["verdicts"])
        else:
            raise ValueError(f"Unrecognized verdict JSON schema in {f}")
    return entries


def _resolve_repo_or_artifact(rel_path: str, repo: Path, artifact_dirs: list[Path]) -> Path | None:
    cleaned = rel_path.strip()
    if cleaned.startswith("@artifacts["):
        m = re.match(r"^@artifacts\[(\d+)\]/(.+)$", cleaned)
        if m:
            idx = int(m.group(1))
            sub = m.group(2)
            if 0 <= idx < len(artifact_dirs):
                cand = (artifact_dirs[idx] / sub).resolve()
                return cand if cand.exists() else None
    cand = (repo / cleaned).resolve()
    if cand.exists():
        return cand
    for ad in artifact_dirs:
        cand2 = (ad / cleaned).resolve()
        if cand2.exists():
            return cand2
    p_abs = Path(cleaned)
    if p_abs.is_absolute() and p_abs.exists():
        return p_abs.resolve()
    return None


def _parse_evidence_string(ev: str) -> tuple[str, int | None, int | None, str | None]:
    """Parse 'path/to/file.py:12-34' or 'data/res.json -> a.b = 0.95' into (path, start, end, key_expr)."""
    s = ev.strip()
    if "->" in s:
        left, right = s.split("->", 1)
        return left.strip(), None, None, right.strip()
    m = CODE_REF_RE.match(s)
    if m:
        start = int(m.group("start"))
        end = int(m.group("end")) if m.group("end") else start
        return m.group("path"), start, end, None
    # Strip trailing parenthetical notes if any
    path_part = s.split()[0]
    m2 = CODE_REF_RE.match(path_part)
    if m2:
        start = int(m2.group("start"))
        end = int(m2.group("end")) if m2.group("end") else start
        return m2.group("path"), start, end, None
    return path_part, None, None, None


def validate_and_compile(
    *,
    repo: Path,
    ledger_path: Path,
    verdicts_path: Path,
    code_audit_path: Path | None = None,
    index_path: Path | None = None,
    paper_path: Path | None = None,
    extra_excludes: list[str] | None = None,
) -> dict[str, Any]:
    repo = repo.resolve()
    extra_excludes = extra_excludes or []
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    verdict_entries = _load_verdict_entries(verdicts_path)

    code_audit: dict[str, Any] = {}
    if code_audit_path and code_audit_path.exists():
        code_audit = json.loads(code_audit_path.read_text(encoding="utf-8"))
    tainted_files: dict[str, list[dict[str, Any]]] = code_audit.get("tainted_files", {})

    artifact_dirs: list[Path] = []
    if index_path and index_path.exists():
        idx_data = json.loads(index_path.read_text(encoding="utf-8"))
        artifact_dirs = [Path(d).resolve() for d in idx_data.get("artifacts_dirs", [])]

    claim_units = {row["unit_id"]: row for row in ledger if row.get("is_claim_bearing")}
    by_unit: dict[str, dict[str, Any]] = {}
    validation_errors: list[dict[str, Any]] = []
    escalations: list[dict[str, Any]] = []

    # Cache stripped executable line sets per file
    exec_line_cache: dict[Path, tuple[set[int], int]] = {}

    def _get_exec_lines(p: Path) -> tuple[set[int], int]:
        if p not in exec_line_cache:
            raw = p.read_text(encoding="utf-8", errors="ignore")
            stripped, elines, _ = strip_source_preserve_lines(p, raw)
            exec_line_cache[p] = (elines, len(stripped.splitlines()))
        return exec_line_cache[p]

    for entry in verdict_entries:
        uid = entry.get("unit_id")
        if not uid:
            validation_errors.append({"gate": "SCHEMA", "detail": f"Verdict entry missing unit_id: {entry}"})
            continue
        if uid in by_unit:
            validation_errors.append({"gate": "DUPLICATE", "unit_id": uid, "detail": f"Duplicate verdict entry for {uid}."})
            continue

        claims = entry.get("claims")
        if not isinstance(claims, list) or not claims:
            # Allow flat single-verdict shorthand if present
            if "verdict" in entry:
                claims = [
                    {
                        "claim": entry.get("claim", claim_units.get(uid, {}).get("text", "")),
                        "verdict": entry["verdict"],
                        "evidence": entry.get("evidence", []),
                        "severity": entry.get("severity", ""),
                        "note": entry.get("note", ""),
                    }
                ]
            else:
                validation_errors.append({"gate": "SCHEMA", "unit_id": uid, "detail": f"Entry {uid} has empty/missing claims list."})
                continue

        validated_claims = []
        for c_idx, c in enumerate(claims):
            verdict = c.get("verdict", "")
            if verdict not in VALID_VERDICTS:
                validation_errors.append(
                    {
                        "gate": "TAXONOMY",
                        "unit_id": uid,
                        "detail": f"Invalid verdict '{verdict}' on {uid} claim #{c_idx + 1}. Must be one of {sorted(VALID_VERDICTS)}.",
                    }
                )
                continue

            ev_list = c.get("evidence", [])
            if isinstance(ev_list, str):
                ev_list = [ev_list] if ev_list.strip() else []

            if verdict in ("CODE_VERIFIED", "ARTIFACT_VERIFIED") and not ev_list:
                validation_errors.append(
                    {
                        "gate": "EVIDENCE_REQUIRED",
                        "unit_id": uid,
                        "detail": f"{verdict} on {uid} claim #{c_idx + 1} has NO evidence path.",
                    }
                )

            escalated_reasons: list[str] = []
            for ev in ev_list:
                rel_p, start_ln, end_ln, _ = _parse_evidence_string(str(ev))
                resolved = _resolve_repo_or_artifact(rel_p, repo, artifact_dirs)
                if resolved is None:
                    if verdict in ("CODE_VERIFIED", "ARTIFACT_VERIFIED"):
                        validation_errors.append(
                            {
                                "gate": "PHYSICAL_EXISTENCE",
                                "unit_id": uid,
                                "detail": f"Cited evidence '{ev}' does not exist on disk.",
                            }
                        )
                    continue

                allowed, reason = is_evidence_allowed_path(
                    resolved,
                    repo,
                    paper_path=paper_path,
                    extra_excludes=extra_excludes,
                    allow_external_artifacts=artifact_dirs,
                )
                if not allowed and verdict in ("CODE_VERIFIED", "ARTIFACT_VERIFIED"):
                    validation_errors.append(
                        {
                            "gate": "ZERO_TEXT_CONTAMINATION",
                            "unit_id": uid,
                            "detail": f"Forbidden prose/doc evidence cited by {uid}: {ev} ({reason})",
                        }
                    )
                    continue

                # Check executable non-comment line for CODE_VERIFIED
                if verdict == "CODE_VERIFIED":
                    if start_ln is None:
                        validation_errors.append(
                            {
                                "gate": "LINE_NUMBER_REQUIRED",
                                "unit_id": uid,
                                "detail": f"CODE_VERIFIED evidence '{ev}' on {uid} must include exact line number (path:line or path:start-end).",
                            }
                        )
                    else:
                        exec_lines, total_lines = _get_exec_lines(resolved)
                        if start_ln < 1 or (end_ln or start_ln) > total_lines:
                            validation_errors.append(
                                {
                                    "gate": "LINE_OUT_OF_BOUNDS",
                                    "unit_id": uid,
                                    "detail": f"Cited lines {start_ln}-{end_ln} out of bounds for {rel_p} (total lines: {total_lines}).",
                                }
                            )
                        else:
                            span = set(range(start_ln, (end_ln or start_ln) + 1))
                            if not (span & exec_lines):
                                validation_errors.append(
                                    {
                                        "gate": "COMMENT_OR_BLANK_CITATION",
                                        "unit_id": uid,
                                        "detail": f"Cited lines '{ev}' contain ZERO executable code after stripping comments/docstrings!",
                                    }
                                )

                # Cross-check against Code Authenticity tainted files
                norm_rel = str(resolved.relative_to(repo)).replace("\\", "/") if resolved.is_relative_to(repo) else rel_p
                if norm_rel in tainted_files and verdict in ("CODE_VERIFIED", "ARTIFACT_VERIFIED"):
                    for taint in tainted_files[norm_rel]:
                        if taint["severity"] == "BLOCKER" or taint["rule"] == "UNREACHABLE_ORPHAN_MODULE":
                            # Escalate if file-level taint (line 1) or overlapping line range
                            t_ln = taint["line"]
                            if start_ln is None or t_ln == 1 or (start_ln - 5 <= t_ln <= (end_ln or start_ln) + 5):
                                escalated_reasons.append(f"{taint['rule']} at {norm_rel}:{t_ln} ({taint['detail']})")

            final_verdict = verdict
            final_note = c.get("note", "")
            final_sev = c.get("severity", "")
            if escalated_reasons:
                final_verdict = "BACKED_BY_MOCK_OR_DEAD_CODE"
                final_sev = "BLOCKER"
                esc_msg = "AUTO-ESCALATED BY CODE AUDIT: " + "; ".join(escalated_reasons)
                final_note = f"{final_note} | {esc_msg}" if final_note else esc_msg
                escalations.append({"unit_id": uid, "original_verdict": verdict, "reasons": escalated_reasons})

            validated_claims.append(
                {
                    "claim": c.get("claim", ""),
                    "verdict": final_verdict,
                    "original_verdict": verdict,
                    "evidence": ev_list,
                    "severity": final_sev or ("BLOCKER" if final_verdict in ("CONTRADICTS_CODE", "BACKED_BY_MOCK_OR_DEAD_CODE") else "MAJOR" if final_verdict in RED_FLAG_VERDICTS else ""),
                    "note": final_note,
                }
            )

        by_unit[uid] = {
            "unit_id": uid,
            "source_file": claim_units.get(uid, {}).get("source_file", ""),
            "line": claim_units.get(uid, {}).get("line", 0),
            "section": claim_units.get(uid, {}).get("section", ""),
            "kind": claim_units.get(uid, {}).get("kind", ""),
            "text": claim_units.get(uid, {}).get("text", ""),
            "claims": validated_claims,
        }

    # Gate 1: 100% coverage check
    missing_units = sorted(uid for uid in claim_units if uid not in by_unit)
    for uid in missing_units:
        row = claim_units[uid]
        validation_errors.append(
            {
                "gate": "COVERAGE_GAP",
                "unit_id": uid,
                "detail": f"Claim-bearing unit {uid} ({row['section']} | {row['kind']}) was skipped and has NO verdict!",
            }
        )

    # Aggregate statistics
    verdict_counts = {v: 0 for v in sorted(VALID_VERDICTS)}
    red_flags: list[dict[str, Any]] = []
    total_claims = 0

    for uid in [r["unit_id"] for r in ledger if r.get("is_claim_bearing")]:
        entry = by_unit.get(uid)
        if not entry:
            continue
        for c in entry["claims"]:
            total_claims += 1
            verdict_counts[c["verdict"]] = verdict_counts.get(c["verdict"], 0) + 1
            if c["verdict"] in RED_FLAG_VERDICTS:
                red_flags.append(
                    {
                        "unit_id": uid,
                        "section": entry["section"],
                        "text": entry["text"],
                        **c,
                    }
                )

    code_blockers = code_audit.get("summary", {}).get("by_severity", {}).get("BLOCKER", 0)
    coverage_pct = round(100.0 * (len(claim_units) - len(missing_units)) / max(1, len(claim_units)), 2)
    release_gate = (
        "PASS"
        if (len(validation_errors) == 0 and len(red_flags) == 0 and code_blockers == 0)
        else "FAIL"
    )

    ordered_ledger = [by_unit[r["unit_id"]] for r in ledger if r.get("is_claim_bearing") and r["unit_id"] in by_unit]

    return {
        "repo": str(repo),
        "release_gate": release_gate,
        "summary": {
            "total_ledger_units": len(ledger),
            "claim_bearing_units": len(claim_units),
            "audited_units": len(claim_units) - len(missing_units),
            "missing_units": len(missing_units),
            "coverage_percent": coverage_pct,
            "total_atomic_claims": total_claims,
            "verdict_counts": verdict_counts,
            "red_flag_count": len(red_flags),
            "auto_escalated_mock_taints": len(escalations),
            "validation_error_count": len(validation_errors),
            "code_audit_blockers": code_blockers,
        },
        "validation_errors": validation_errors,
        "auto_escalations": escalations,
        "red_flags": red_flags,
        "code_audit_summary": code_audit.get("summary", {}),
        "line_by_line_ledger": ordered_ledger,
    }


def render_report_md(compiled: dict[str, Any]) -> str:
    s = compiled["summary"]
    lines = [
        "# Paper & Code Grounding Audit Report (Zero-Text-Contamination)",
        "",
        f"- **Final Release Gate**: **{compiled['release_gate']}**",
        f"- **Repository**: `{compiled['repo']}`",
        f"- **Line/Unit Coverage**: {s['audited_units']} / {s['claim_bearing_units']} claim-bearing units ({s['coverage_percent']}%)",
        f"- **Total Atomic Claims Audited**: {s['total_atomic_claims']}",
        f"- **Red Flags**: **{s['red_flag_count']}** (auto-escalated mock/dead-code taints: {s['auto_escalated_mock_taints']})",
        f"- **Formal Validator Errors**: **{s['validation_error_count']}**",
        f"- **Code Authenticity BLOCKERs**: **{s['code_audit_blockers']}**",
        "",
        "## 1. Verdict Breakdown",
        "",
        "| Verdict | Count | Status |",
        "|---|---|---|",
    ]
    for v, cnt in s["verdict_counts"].items():
        status = "RED FLAG" if v in RED_FLAG_VERDICTS else "OK"
        lines.append(f"| `{v}` | {cnt} | {status} |")

    if compiled["validation_errors"]:
        lines.extend(["", "## 2. Formal Validator Errors (Must Fix Before Audit Is Valid)", ""])
        lines.append("| Gate | Unit | Detail |")
        lines.append("|---|---|---|")
        for err in compiled["validation_errors"][:200]:
            det = str(err.get("detail", "")).replace("|", "\\|")
            lines.append(f"| `{err.get('gate', '')}` | `{err.get('unit_id', '')}` | {det} |")

    lines.extend(["", "## 3. Red-Flag Register (Zero-Tolerance Hallucination / Mock / Contradiction List)", ""])
    if not compiled["red_flags"]:
        lines.append("No red-flag claims detected.")
    else:
        lines.append("| Unit | Severity | Verdict | Atomic Claim | Evidence / Counter-Evidence | Note |")
        lines.append("|---|---|---|---|---|---|")
        for rf in compiled["red_flags"]:
            cl = str(rf.get("claim", "")).replace("|", "\\|")[:140]
            ev = ", ".join(rf.get("evidence", [])).replace("|", "\\|")
            nt = str(rf.get("note", "")).replace("|", "\\|")
            lines.append(f"| `{rf['unit_id']}` | **{rf['severity']}** | `{rf['verdict']}` | {cl} | `{ev}` | {nt} |")

    lines.extend(["", "## 4. Complete Line-by-Line Dual-Reference Ledger", ""])
    lines.append("| Unit | Section | Verdict | Atomic Claim | Verified Executable Code / Artifact Evidence |")
    lines.append("|---|---|---|---|---|")
    for entry in compiled["line_by_line_ledger"]:
        sec = str(entry.get("section", "")).replace("|", "\\|")[:40]
        for c in entry["claims"]:
            cl = str(c.get("claim", "") or entry.get("text", "")).replace("|", "\\|")[:120]
            ev = ", ".join(c.get("evidence", [])).replace("|", "\\|")
            lines.append(f"| `{entry['unit_id']}` | {sec} | `{c['verdict']}` | {cl} | `{ev}` |")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate 100% audit coverage, evidence authenticity, and mock taint, then compile final report.")
    parser.add_argument("--repo", default=".", help="Project repository root directory")
    parser.add_argument("--ledger", required=True, help="Path to paper-ledger.json from extract_thesis_lines.py")
    parser.add_argument("--verdicts", required=True, help="Path to verdict JSON file or directory of chunk_*_verdict.json files")
    parser.add_argument("--code-audit", default=None, help="Path to code-authenticity-report.json from audit_code_authenticity.py")
    parser.add_argument("--index", default=None, help="Optional path to code-grounding-index.json")
    parser.add_argument("--paper", default=None, help="Optional target paper path (blocked from self-citation)")
    parser.add_argument("--exclude", action="append", default=[], help="Extra exclusions")
    parser.add_argument("--out-json", required=True, help="Output compiled JSON report path")
    parser.add_argument("--out-md", required=True, help="Output compiled Markdown report path")
    parser.add_argument("--no-fail-exit", action="store_true", help="Exit 0 even if release_gate is FAIL (useful when generating diagnostic reports)")
    args = parser.parse_args()

    compiled = validate_and_compile(
        repo=Path(args.repo),
        ledger_path=Path(args.ledger).resolve(),
        verdicts_path=Path(args.verdicts).resolve(),
        code_audit_path=Path(args.code_audit).resolve() if args.code_audit else None,
        index_path=Path(args.index).resolve() if args.index else None,
        paper_path=Path(args.paper).resolve() if args.paper else None,
        extra_excludes=args.exclude,
    )

    out_json = Path(args.out_json).resolve()
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(compiled, ensure_ascii=False, indent=2), encoding="utf-8")

    out_md = Path(args.out_md).resolve()
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(render_report_md(compiled), encoding="utf-8")

    print(f"Compiled audit report: {out_md} (gate={compiled['release_gate']})")
    print(json.dumps(compiled["summary"], ensure_ascii=False, indent=2))

    if compiled["release_gate"] != "PASS" and not args.no_fail_exit:
        sys.exit(1)


if __name__ == "__main__":
    main()
