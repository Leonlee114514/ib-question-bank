#!/usr/bin/env python
"""m05962: split the 10 glued "Chem SL Paper 1 Leak" MCQ crops.

The original per-question PNGs for this leaked paper contain the question AND
its "Solution: X" explanation on the same bitmap (the segmenter only cut at
question numbers, not at the Solution line). The user chose "clean + re-crop":
the question crop must show ONLY the stem, and the answer is saved separately
and displayed on the existing reveal-on-click interaction.

Input : data/v2full/GLUED_ANSWER_SPLITS.csv (produced by detect_answer_pseudo.py)
Output: data/v2full/glued_questions/<stem>/qNNN_stem.png   (question only)
        data/v2full/glued_answers/<stem>/qNNN_answer.png    (Solution onward)

No PDF re-render: the existing 2x-rendered crop PNG is already the lossless
ground truth. We only cut it horizontally at split_offset (crop pixel row),
which detect_answer_pseudo.py derived from the pdfplumber "Solution" word top
converted into the original stitched-crop pixel space. Idempotent.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
SPLITS = V2 / "GLUED_ANSWER_SPLITS.csv"


def main() -> int:
    rows = list(csv.DictReader(SPLITS.open(encoding="utf-8-sig")))
    assert len(rows) == 10, "GLUED_ANSWER_SPLITS.csv rows != 10 (%d)" % len(rows)

    done = 0
    for r in rows:
        src = ROOT / r["crop_original"]
        stem_p = ROOT / r["stem_crop"]
        ans_p = ROOT / r["answer_crop"]
        off = int(r["split_offset"])
        assert src.is_file(), "missing original glued crop: %s" % src
        im = Image.open(src).convert("RGB")
        w, h = im.size
        assert w == int(r["crop_w"]) and h == int(r["crop_h"]), \
            "crop size mismatch for %s: got %sx%s csv %sx%s" % (
                r["qid"], w, h, r["crop_w"], r["crop_h"])
        assert 80 <= off <= h - 80, "split offset out of range for %s: %d of %d" % (
            r["qid"], off, h)

        stem_p.parent.mkdir(parents=True, exist_ok=True)
        ans_p.parent.mkdir(parents=True, exist_ok=True)
        im.crop((0, 0, w, off)).save(stem_p)
        im.crop((0, off, w, h)).save(ans_p)

        s = Image.open(stem_p)
        a = Image.open(ans_p)
        assert s.size == (w, off), "stem PNG size wrong for %s" % r["qid"]
        assert a.size == (w, h - off), "answer PNG size wrong for %s" % r["qid"]
        done += 1
        print("SPLIT q%-2s %dx%d -> stem %dx%d + answer %dx%d  (off=%d)"
              % (r["qnum"], w, h, w, off, w, h - off, off))

    print("WROTE %d stem + %d answer PNGs" % (done, done))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
