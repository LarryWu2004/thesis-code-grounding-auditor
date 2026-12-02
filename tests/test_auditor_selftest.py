"""Zero-dependency adversarial self-test suite for thesis-code-grounding-auditor.

Run directly:
    python tests/test_auditor_selftest.py
Or via pytest:
    pytest tests/test_auditor_selftest.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
PY = sys.executable


def _run(cmd: list[str], expect_rc: int | None = 0) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if expect_rc is not None and proc.returncode != expect_rc:
        raise AssertionError(
            f"Command failed (expected rc={expect_rc}, got {proc.returncode}): {' '.join(cmd)}\n"
            f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
        )
    return proc


def _write_minimal_docx(path: Path, paragraphs: list[str]) -> None:
    """Create a valid minimal .docx archive using pure stdlib zipfile."""
    p_xml = "".join(
        f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>' for text in paragraphs
    )
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{p_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


def test_full_adversarial_pipeline() -> None:
    with tempfile.TemporaryDirectory(prefix="auditor_selftest_") as tmp:
        root = Path(tmp)
        (root / "src").mkdir()
        (root / "docs").mkdir()
        (root / "paper").mkdir()
        (root / "artifacts").mkdir()
        out = root / "audit-output"

        # 1. Prose docs claiming a fabricated feature (MUST be physically blocked)
        (root / "README.md").write_text(
            "# FakeProject\nSupports QuantumAccelerator with 99.9% accuracy.\n",
            encoding="utf-8",
        )
        (root / "docs" / "design.md").write_text("Uses QuantumAccelerator.\n", encoding="utf-8")

        # 2. Real module with misleading docstring & comments
        (root / "src" / "core.py").write_text(
            '"""Misleading docstring on lines 1-3.\n'
            "Claims fake capability.\n"
            '"""\n'
            "# Comment line 4\n"
            "DEFAULT_TOL = 0.05\n"
            "\n"
            "def real_add(a: float, b: float) -> float:\n"
            '    """Inner docstring."""\n'
            "    return a + b + DEFAULT_TOL\n",
            encoding="utf-8",
        )

        # 3. Entrypoint importing core
        (root / "src" / "main.py").write_text(
            "from src.core import real_add\n"
            "if __name__ == '__main__':\n"
            "    print(real_add(1.0, 2.0))\n",
            encoding="utf-8",
        )

        # 4. Mocked & hardcoded module
        (root / "src" / "fake_eval.py").write_text(
            "from unittest.mock import MagicMock\n"
            "def evaluate_model(model, dataset):\n"
            "    return {'accuracy': 0.999, 'f1': 0.998}\n"
            "def solve_problem(x):\n"
            "    raise NotImplementedError('todo')\n",
            encoding="utf-8",
        )

        # 5. Hardcoded quantitative chart script without data loader
        (root / "src" / "plot_results.py").write_text(
            "import matplotlib.pyplot as plt\n"
            "scores = [0.81, 0.85, 0.91, 0.96, 0.99]\n"
            "plt.plot(scores)\n"
            "plt.savefig('fig1.png')\n",
            encoding="utf-8",
        )

        # 6. Unreachable orphan shelfware module (>= 30 executable LOC)
        orphan_lines = (
            ["def unused_helper(x):"]
            + [f"    v{i} = x + {i}" for i in range(32)]
            + ["    return v31"]
        )
        (root / "src" / "orphan_algo.py").write_text("\n".join(orphan_lines) + "\n", encoding="utf-8")

        # 7. Real structured artifact named summary.json (must NOT be blocked as prose!)
        (root / "artifacts" / "summary.json").write_text(
            json.dumps({"accuracy": 0.912, "samples": 120}),
            encoding="utf-8",
        )

        # 8. Paper formats: Markdown, LaTeX (\input), and DOCX
        paper_md = root / "paper" / "thesis.md"
        paper_md.write_text(
            "# 1. Method\n"
            "Default tolerance is 0.05 in `core.py`.\n"
            "Our evaluator achieves 99.9% accuracy.\n"
            "The system includes QuantumAccelerator.\n"
            "Observed real accuracy is 91.2% on 120 samples.\n"
            "This line will be intentionally skipped to test coverage gate.\n",
            encoding="utf-8",
        )
        (root / "paper" / "sec1.tex").write_text(
            "\\section{Method}\nDefault tolerance is 0.05.\n", encoding="utf-8"
        )
        paper_tex = root / "paper" / "main.tex"
        paper_tex.write_text(
            "\\documentclass{article}\n\\begin{document}\n\\input{sec1}\n\\end{document}\n",
            encoding="utf-8",
        )
        paper_docx = root / "paper" / "thesis.docx"
        _write_minimal_docx(paper_docx, ["Default tolerance is 0.05.", "Observed real accuracy is 91.2%."])

        # --- Test A: Zero-Text-Contamination reader ---
        _run([PY, str(SCRIPTS / "read_stripped_code.py"), "--repo", str(root), "--file", "README.md"], expect_rc=2)
        _run([PY, str(SCRIPTS / "read_stripped_code.py"), "--repo", str(root), "--file", "docs/design.md"], expect_rc=2)
        p_read = _run([PY, str(SCRIPTS / "read_stripped_code.py"), "--repo", str(root), "--file", "src/core.py"])
        assert "Misleading docstring" not in p_read.stdout
        assert "Comment line 4" not in p_read.stdout
        assert "L0005 | DEFAULT_TOL = 0.05" in p_read.stdout
        print("[PASS] Test A: Zero-Text-Contamination reader blocks prose & preserves exact line numbers.")

        # --- Test B: Universal zero-text index (including summary.json!) ---
        _run(
            [
                PY,
                str(SCRIPTS / "build_code_artifact_index.py"),
                "--repo",
                str(root),
                "--paper",
                str(paper_md),
                "--out",
                str(out / "index.json"),
            ]
        )
        idx = json.loads((out / "index.json").read_text(encoding="utf-8"))
        assert idx["artifacts_present"] is True
        assert "artifacts/summary.json" in idx["structured_artifacts"]
        assert "DEFAULT_TOL" in idx["symbol_index"]
        print("[PASS] Test B: Universal index captures code & structured summary.json while excluding prose.")

        # --- Test C: Code authenticity auditor catches all 5 planted defects ---
        _run(
            [
                PY,
                str(SCRIPTS / "audit_code_authenticity.py"),
                "--repo",
                str(root),
                "--out",
                str(out / "code-audit.json"),
                "--md-out",
                str(out / "code-audit.md"),
            ]
        )
        ca = json.loads((out / "code-audit.json").read_text(encoding="utf-8"))
        rules_hit = set(ca["summary"]["by_rule"].keys())
        for rule in (
            "MOCK_IN_PROD",
            "HARDCODED_RESULT_RETURN",
            "EMPTY_OR_STUB_BODY",
            "HARDCODED_PLOT_DATA",
            "UNREACHABLE_ORPHAN_MODULE",
        ):
            assert rule in rules_hit, f"Missing expected rule {rule} in {rules_hit}"
        assert ca["summary"]["code_gate"] == "FAIL"
        print(f"[PASS] Test C: Code authenticity auditor caught all 5 planted defects: {sorted(rules_hit)}")

        # --- Test D: Multi-format paper extraction (.md, .tex \input, .docx) + chunking ---
        _run(
            [
                PY,
                str(SCRIPTS / "extract_thesis_lines.py"),
                "--paper",
                str(paper_md),
                "--index",
                str(out / "index.json"),
                "--out",
                str(out / "ledger-md.json"),
                "--chunks-dir",
                str(out / "chunks"),
                "--chunk-size",
                "3",
            ]
        )
        _run(
            [
                PY,
                str(SCRIPTS / "extract_thesis_lines.py"),
                "--paper",
                str(paper_tex),
                "--index",
                str(out / "index.json"),
                "--out",
                str(out / "ledger-tex.json"),
            ]
        )
        _run(
            [
                PY,
                str(SCRIPTS / "extract_thesis_lines.py"),
                "--paper",
                str(paper_docx),
                "--index",
                str(out / "index.json"),
                "--out",
                str(out / "ledger-docx.json"),
            ]
        )
        assert any("0.05" in r["text"] for r in json.loads((out / "ledger-tex.json").read_text(encoding="utf-8")))
        assert any("91.2%" in r["text"] for r in json.loads((out / "ledger-docx.json").read_text(encoding="utf-8")))
        print("[PASS] Test D: Multi-format extraction (.md, .tex \\input, .docx) & chunking succeeded.")

        # --- Test E: Formal validator enforces all gates & auto-escalates mock taint ---
        bad_verdicts = {
            "entries": [
                {"unit_id": "L0002", "claims": [{"claim": "Tol 0.05", "verdict": "CODE_VERIFIED", "evidence": ["src/core.py:4"]}]},
                {"unit_id": "L0003", "claims": [{"claim": "99.9% acc", "verdict": "CODE_VERIFIED", "evidence": ["src/fake_eval.py:2-3"]}]},
                {"unit_id": "L0004", "claims": [{"claim": "QuantumAccelerator", "verdict": "CODE_VERIFIED", "evidence": ["README.md:2"]}]},
                {"unit_id": "L0005", "claims": [{"claim": "91.2% on 120", "verdict": "ARTIFACT_VERIFIED", "evidence": ["artifacts/summary.json -> accuracy = 0.912"]}]},
            ]
        }
        vdir = out / "verdicts"
        vdir.mkdir(parents=True, exist_ok=True)
        (vdir / "chunk_01_verdict.json").write_text(json.dumps(bad_verdicts, indent=2), encoding="utf-8")

        _run(
            [
                PY,
                str(SCRIPTS / "verify_audit_coverage.py"),
                "--repo",
                str(root),
                "--ledger",
                str(out / "ledger-md.json"),
                "--verdicts",
                str(vdir),
                "--code-audit",
                str(out / "code-audit.json"),
                "--index",
                str(out / "index.json"),
                "--paper",
                str(paper_md),
                "--out-json",
                str(out / "final.json"),
                "--out-md",
                str(out / "final.md"),
            ],
            expect_rc=1,
        )
        compiled = json.loads((out / "final.json").read_text(encoding="utf-8"))
        gates_hit = {e["gate"] for e in compiled["validation_errors"]}
        assert {"COMMENT_OR_BLANK_CITATION", "ZERO_TEXT_CONTAMINATION", "COVERAGE_GAP"} <= gates_hit
        assert compiled["summary"]["auto_escalated_mock_taints"] >= 1
        assert compiled["summary"]["verdict_counts"]["BACKED_BY_MOCK_OR_DEAD_CODE"] >= 1
        assert compiled["release_gate"] == "FAIL"
        print(f"[PASS] Test E: Formal validator enforced {sorted(gates_hit)} & auto-escalated mock taint.")

        # --- Test F: diff_guard detects altered metric and passes identical invariants ---
        paper_edited = root / "paper" / "thesis_edited.md"
        paper_edited.write_text(
            paper_md.read_text(encoding="utf-8").replace("91.2%", "99.1%"), encoding="utf-8"
        )
        _run([PY, str(SCRIPTS / "diff_guard.py"), "--before", str(paper_md), "--after", str(paper_md)], expect_rc=0)
        _run([PY, str(SCRIPTS / "diff_guard.py"), "--before", str(paper_md), "--after", str(paper_edited)], expect_rc=1)
        print("[PASS] Test F: diff_guard preserves verified metrics and catches silent numeric drift.")


if __name__ == "__main__":
    test_full_adversarial_pipeline()
    print("\nALL ADVERSARIAL SELF-TESTS PASSED 100%!")
