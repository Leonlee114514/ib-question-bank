# -*- coding: utf-8 -*-
"""卷级 MCQ 答案表 -> 逐题字母索引 (m03600)

背景：`scripts/pair_questions.py` 的 `volume_answers()` 把答案卷上游切分文本
整段塞进 `answer_full_text`，`scripts/build_qbank_v2.py` 又把这整段当每一行的
答案（`answer_type=volume_markscheme`）。对 4 列答案表（`1. D 16. C 31. D ...`）
上游切分读成了列序，导致 108 行把整表塞进单行、1208 行拿到残渣字母 "A"。

本脚本不经上游切分，直接从答案卷 PDF 按题号解析出 `(answer_file, qnum, letter)`，
只有当一份答案卷能解析出 >= MIN_QNUMS 个题号时才认定为 MCQ 答案表（Paper 2/3
的文本型 markscheme 解析不出字母表，自然被排除）。产物 `data/VOLUME_LETTERS.csv`
供 `build_qbank_v2.py` 的卷级兜底按题号取单题字母。
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
OUT = DATA / "VOLUME_LETTERS.csv"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_answer_key as A  # noqa: E402

# 一份真正的 MCQ 答案表至少有这么多题号；Paper 2/3 的文本 markscheme 只有
# 零星命中（实测 117 份只解析出 1 个题号），低于阈值即判为「不是答案表」。
MIN_QNUMS = 20


def parse_letters(pdf: Path) -> dict[int, str]:
    try:
        return A.parse_text_table(pdf)
    except Exception as exc:  # noqa: BLE001
        print("  PARSE-ERR %-56s %s" % (pdf.name, type(exc).__name__))
        return {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    vol = list(csv.DictReader(open(DATA / "VOLUME_ANSWERS.csv", encoding="utf-8-sig", newline="")))
    files = sorted({v["answer_file"] for v in vol if v["answer_file"]})
    print("answer files referenced by VOLUME_ANSWERS: %d" % len(files))

    rows: list[dict] = []
    skipped: Counter = Counter()
    cache: dict[str, dict[int, str]] = {}
    for i, fname in enumerate(files, 1):
        pdf = A.resolve(fname)
        if pdf is None:
            skipped["no_pdf"] += 1
            continue
        letters = parse_letters(pdf)
        cache[fname] = letters
        if len(letters) < MIN_QNUMS:
            skipped["not_answer_table"] += 1
            continue
        for q in sorted(letters):
            rows.append({
                "answer_file": fname,
                "qnum": q,
                "letter": letters[q],
                "parse_method": "text_table",
            })
        if i % 25 == 0:
            print("  ... %d/%d" % (i, len(files)), flush=True)

    usable = len({r["answer_file"] for r in rows})
    print("mcq answer tables: %d files, %d letters" % (usable, len(rows)))
    print("skipped:", dict(skipped))

    # Manual patches for answer cells that are image-embedded (no text glyph).
    # data/VOLUME_LETTERS_PATCH.csv columns: answer_file,qnum,letter
    patch = OUT.with_name("VOLUME_LETTERS_PATCH.csv")
    if patch.exists():
        have = {(r["answer_file"], r["qnum"]) for r in rows}
        added = 0
        with patch.open(encoding="utf-8-sig") as fh:
            for pr in csv.DictReader(fh):
                key = (pr["answer_file"], pr["qnum"])
                if key in have:
                    continue
                rows.append({"answer_file": pr["answer_file"], "qnum": pr["qnum"],
                             "letter": pr["letter"].strip().upper(),
                             "parse_method": "image_cell_manual"})
                added += 1
        if added:
            print("applied %d manual patch(es) from %s" % (added, patch.name))

    if args.dry_run:
        print("DRY-RUN: would write %d rows -> %s" % (len(rows), OUT))
        return

    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["answer_file", "qnum", "letter", "parse_method"],
                           lineterminator="\r\n")
        w.writeheader()
        w.writerows(rows)
    print("WROTE %s (%d rows)" % (OUT.name, len(rows)))


if __name__ == "__main__":
    main()