"""Run every answer-correctness audit in one reproducible pass.

D1  audit_answer_key.py       mcq_letter answers vs a fresh parse of the answer sheet
D2  audit_answer_blocks.py    exact answer blocks: geometry, PNG on disk, anchor qnum
D3  audit_volume_letters.py   every mcq_letter row in the bank, volume_letter included
D4  audit_consistency.py      duplicates, options, qnum continuity, confidence

Each audit re-parses the source PDFs from scratch and never trusts the values
already stored in the CSVs, so a regression in the build chain shows up here
instead of being silently reproduced.

Usage:
    .venv/Scripts/python.exe -u scripts/audit_all.py            # all four
    .venv/Scripts/python.exe -u scripts/audit_all.py d1 d2      # a subset

Exit code is the number of failed audits.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "data" / "v2full"
PY = sys.executable

AUDITS = [
    ("d1", "audit_answer_key.py", "mcq_letter answers vs answer-sheet re-parse"),
    ("d2", "audit_answer_blocks.py", "exact answer blocks: geom / png / anchor"),
    ("d3", "audit_volume_letters.py", "all bank mcq_letter rows vs re-parse"),
    ("d4", "audit_consistency.py", "duplicates / options / qnum / confidence"),
]


def main() -> int:
    want = [a.lower() for a in sys.argv[1:]] or [k for k, _, _ in AUDITS]
    fails = 0
    print("=== AUDIT ALL ===", flush=True)
    for key, script, blurb in AUDITS:
        if key not in want:
            continue
        path = ROOT / "scripts" / script
        if not path.exists():
            print("SKIP %s  (%s missing)" % (key, script), flush=True)
            fails += 1
            continue
        t0 = time.time()
        print("\n--- %s  %s  [%s]" % (key.upper(), script, blurb), flush=True)
        r = subprocess.run([PY, "-u", str(path)], cwd=str(ROOT))
        took = time.time() - t0
        status = "PASS" if r.returncode == 0 else "FAIL"
        print("--- %s  %s  %.1fs" % (key.upper(), status, took), flush=True)
        if r.returncode != 0:
            fails += 1

    print("\n=== %d audit(s) failed ===" % fails, flush=True)
    return fails


if __name__ == "__main__":
    raise SystemExit(main())