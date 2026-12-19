"""IB Physics explorer 交付页验证闸门。

化学版 verify_explorer_v2.py 有 364 项真值断言（5689 行 / 2179 块 / ...），
生物版只断结构不变量 + 交付完整性：
  - 单文件 HTML、内联 JSON 可解析、54 列契约
  - rows == 题库 EN 行；qid 唯一；裁图/答案块 100% 在盘
  - dmode ∈ {mcq, bitmap}；bitmap 行的答案图必须来自 structured_answer_blocks
  - 无 base64 图片内联；无 </script> 注入泄漏
"""
import sys, json, re, collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
HTML = ROOT / "IB_PHYSICS_EXPLORER_V2.html"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


ck(HTML.is_file(), "IB_PHYSICS_EXPLORER_V2.html missing")
if fails:
    print("FAIL", fails[0])
    sys.exit(1)

h = HTML.read_text(encoding="utf-8")
ck("qbank-data" in h, "qbank-data script block missing")
ck("base64" not in h, "base64 payload leaked into page")
m = re.search(r'<script id="qbank-data" type="application/json">(.*?)</script>', h, re.S)
ck(m is not None, "cannot locate inline JSON")
d = json.loads(m.group(1))
C = {k: i for i, k in enumerate(d["cols"])}
rows = d["rows"]
ck(len(d["cols"]) == 54, "column contract != 54: %d" % len(d["cols"]))
for col in ("id", "qnum", "file", "crop", "anscrop", "dmode", "ansmode",
            "anspdf", "t1", "strand", "atype"):
    ck(col in C, "missing column: %s" % col)

import csv
bank = [r for r in csv.DictReader((V2 / "QBANK_V2.csv").open(encoding="utf-8-sig", newline=""))
        if (r["language"] or "").strip() == "en"]
ck(len(rows) == len(bank), "explorer rows != EN bank rows: %d vs %d"
   % (len(rows), len(bank)))

ids = [r[C["id"]] for r in rows]
ck(len(set(ids)) == len(ids), "duplicate qid in page rows")
ck(set(ids) == {r["qid"] for r in bank}, "page qid set != bank qid set")

n_crop = n_block_img = 0
for r in rows:
    cp = r[C["crop"]]
    ck(cp and (ROOT / cp).is_file(), "missing question crop: %s" % r[C["id"]])
    n_crop += 1
    ck(r[C["dmode"]] in ("mcq", "bitmap"), "bad dmode: %s" % r[C["dmode"]])
    if r[C["dmode"]] == "bitmap":
        ck(r[C["ansmode"]] in ("exact_block", "pdf_only"),
           "bad ansmode: %s" % r[C["ansmode"]])
        ap = r[C["anscrop"]]
        if ap:
            ck("structured_answer_blocks/" in ap,
               "bitmap row shows non-exact answer image: %s" % ap)
            ck((ROOT / ap).is_file(), "missing answer block png: %s" % ap)
            n_block_img += 1
    else:
        # MCQ 必须能给出一个字母答案
        ck(re.fullmatch(r"[A-D]", str(r[C["dans"]] or "")) is not None,
           "mcq row without letter answer: %s" % r[C["id"]])

n_mcq = sum(1 for r in rows if r[C["dmode"]] == "mcq")
n_bm = len(rows) - n_mcq
print("rows=%d mcq=%d bitmap=%d answer_block_imgs=%d"
      % (len(rows), n_mcq, n_bm, n_block_img))
print("aform=%s" % dict(collections.Counter(r[C["atype"]] for r in rows)))

ck(not (ROOT / "scripts" / "__pycache__").exists(),
   "scripts/__pycache__ present (clean before verify)")

if fails:
    for f in fails[:30]:
        print("FAIL", f)
    print("total fails: %d" % len(fails))
    sys.exit(1)
print("verify_explorer_v2: ALL GREEN (%d rows)" % len(rows))


