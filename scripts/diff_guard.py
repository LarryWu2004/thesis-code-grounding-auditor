"""Anti-tampering diff guard for post-audit paper polishing.

Ensures verified numbers, percentages, latency/size metrics, display equations,
code/file identifiers, and citation indices are NOT silently altered during prose edits.
Works across Chinese and English Markdown or LaTeX manuscripts.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


def _strip_bibliography(text: str) -> str:
    for marker in (
        "\n# 参考文献",
        "\n## 参考文献",
        "\n# References",
        "\n## References",
        "\\begin{thebibliography}",
    ):
        if marker in text:
            return text.split(marker, 1)[0]
    return text


def extract_invariants(text: str) -> dict[str, set[str]]:
    body = _strip_bibliography(text)
    display_eqs = set(re.findall(r"\$\$.*?\$\$", body, re.S))
    display_eqs.update(re.findall(r"\\begin\{(?:equation|align)\*?\}.*?\\end\{(?:equation|align)\*?\}", body, re.S))

    cites: set[str] = set()
    for m in re.finditer(r"\[(\d+(?:(?:,\s*|[-–])\d+)*)\]", body):
        for part in re.split(r",\s*", m.group(1)):
            if "-" in part or "–" in part:
                parts = re.split(r"[-–]", part)
                if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
                    cites.update(str(x) for x in range(int(parts[0]), int(parts[1]) + 1))
            elif part.isdigit():
                cites.add(part)
    for m in re.finditer(r"\\cite\{([^}]+)\}", body):
        for key in m.group(1).split(","):
            if key.strip():
                cites.add(key.strip())

    key_nums = set(
        re.findall(
            r"\b\d+(?:,\d{3})*(?:\.\d+%?|\s*%|\s*ms\b|\s*MB\b|\s*GB\b|\s*KB\b|\s*mm\b|\s*s\b|\s*Hz\b)",
            body,
        )
    )
    code_tokens = set(re.findall(r"`([A-Za-z0-9_./:\-]{3,80})`", body))
    return {
        "display_eqs": display_eqs,
        "cites": cites,
        "key_nums": key_nums,
        "code_tokens": code_tokens,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify polish edits did not alter verified numbers, equations, code tokens, or citations.")
    parser.add_argument("--before", required=True, help="Original verified manuscript path")
    parser.add_argument("--after", required=True, help="Edited manuscript path")
    args = parser.parse_args()

    inv_a = extract_invariants(Path(args.before).read_text(encoding="utf-8"))
    inv_b = extract_invariants(Path(args.after).read_text(encoding="utf-8"))

    failed = False
    for k in ("display_eqs", "cites", "key_nums", "code_tokens"):
        removed = sorted(inv_a[k] - inv_b[k])
        added = sorted(inv_b[k] - inv_a[k])
        if removed or added:
            failed = True
            print(f"[DIFF] {k}:")
            if removed:
                print(f"  REMOVED: {removed}")
            if added:
                print(f"  ADDED:   {added}")

    if failed:
        sys.exit(1)
    print("PASS: All display equations, citation indices, code tokens, and quantitative metrics preserved.")


if __name__ == "__main__":
    main()
