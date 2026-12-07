"""m04804: 标出 smashing_science 合订本里「被当成题目切出来的答案区切片」。

背景
----
19 份 smashing_science 合订本（markscheme 汇编 / revision book）里，题目区与答案区
都用 `Q# N/ <出处标签>` 作页眉，`segment_v2` 的 `ib_qhash` 族（`^Q\\s*#\\s*(\\d{1,3})`）
把答案区的题号头当成题干切了 —— 于是 508 行 "题目" 的 crop 其实是 markscheme 表格
或讲义 Solution 面板，`answer` 列永远为空。

判据
----
1. 分区界 `divider`：文件内 `Q# 1/` 第二次出现的页（答案区首页）；没有则回退到
   第一行同时满足 `mark scheme` 子串、`size >= 9`、长度 < 90、页号 > 2 的页。
2. `page_start >= divider` → `answer_zone_slice`（markscheme 答案区切片）。
3. `page_start <  divider`（或 divider 为 None）→ `intro_junk`（合订本导语页 /
   成绩说明页，crop 只有页眉残片或无关图表）。

输出 `data/v2full/SMASHING_ANSWER_ONLY.csv`，供 `build_study_v2.py` 在装载时剔除。
qbANK / IMAGE_VIEWER 不动（前者是溯源底账，后者是位图浏览器，忠实于源文件）。
"""
from __future__ import annotations

import csv
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import segment_v2 as S  # noqa: E402

import pdfplumber  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
OUT = V2 / "SMASHING_ANSWER_ONLY.csv"

Q_ONE = re.compile(r"^Q#\s*1\s*/", re.I)
MS_LINE = re.compile(r"mark\s*scheme", re.I)
FIELDS = ["qid", "file", "qnum", "page_start", "divider", "kind", "crop_h", "stem0"]


def crop_height(rel: str) -> int:
    """PNG 高度，只读 IHDR（字节 16..24 是两个大端 uint32）。"""
    p = ROOT / rel
    if not p.is_file():
        return -1
    try:
        return struct.unpack(">II", p.read_bytes()[16:24])[1]
    except Exception:
        return -1


def divider_page(pdf: Path) -> int | None:
    with pdfplumber.open(pdf) as doc:
        lines = [S.char_lines(page) for page in doc.pages]
    ones = [i for i, ls in enumerate(lines, 1) if any(Q_ONE.match(l["text"]) for l in ls)]
    ms = [
        i
        for i, ls in enumerate(lines, 1)
        for l in ls
        if MS_LINE.search(l["text"]) and l["size"] >= 9.0 and len(l["text"]) < 90 and i > 2
    ]
    cands = ([ones[1]] if len(ones) > 1 else []) + ms[:1]
    return min(cands) if cands else None


def main() -> int:
    bank = list(csv.DictReader(BANK.open(encoding="utf-8-sig", newline="")))
    rows = [r for r in bank if (r["source"] or "") == "smashing_science"]
    files = sorted({r["file"] for r in rows})
    print("smashing rows=%d files=%d" % (len(rows), len(files)))

    div: dict[str, int | None] = {}
    for f in files:
        div[f] = divider_page(S.find(f))
        print("  divider=%-5s %s" % (div[f], f[:70]))

    out = []
    for r in rows:
        d = div.get(r["file"])
        ps = int(r["page_start"])
        kind = "answer_zone_slice" if (d is not None and ps >= d) else "intro_junk"
        out.append(
            {
                "qid": r["qid"],
                "file": r["file"],
                "qnum": r["qnum"],
                "page_start": ps,
                "divider": "" if d is None else d,
                "kind": kind,
                "crop_h": crop_height(r["crop"]),
                "stem0": (r["stem"] or "").replace("\n", " ")[:80],
            }
        )

    with OUT.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS, lineterminator="\r\n")
        w.writeheader()
        w.writerows(out)

    kinds: dict[str, int] = {}
    for o in out:
        kinds[o["kind"]] = kinds.get(o["kind"], 0) + 1
    print("kinds=%r" % kinds)
    print("WROTE %s (%d rows)" % (OUT.name, len(out)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())