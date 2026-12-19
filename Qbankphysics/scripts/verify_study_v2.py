"""IB Physics study 刷题页验证闸门。

结构不变量：单文件 HTML、qdata JSON 可解析、行集 == 题库 EN 行、
裁图 100% 在盘、空题干 0（display_stem 的 BITMAP_NOTE 兜底）、
答案形态分布合法（graded 行必须有 A-D 字母）。
"""
import sys, json, re, csv, collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)
ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
HTML = ROOT / "IB_PHYSICS_STUDY_V2.html"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


ck(HTML.is_file(), "IB_PHYSICS_STUDY_V2.html missing")
if fails:
    print("FAIL", fails[0])
    sys.exit(1)

h = HTML.read_text(encoding="utf-8")
ck('id="qdata"' in h, "qdata script block missing")
ck("base64" not in h, "base64 payload leaked into page")
m = re.search(r'<script id="qdata" type="application/json">(.*?)</script>', h, re.S)
ck(m is not None, "cannot locate inline JSON")
d = json.loads(m.group(1))
rows = d["rows"]

bank = [r for r in csv.DictReader((V2 / "QBANK_V2.csv").open(encoding="utf-8-sig", newline=""))
        if (r["language"] or "").strip() == "en"]
ck(len(rows) == len(bank), "study rows != EN bank rows: %d vs %d"
   % (len(rows), len(bank)))
qids = [r["qid"] for r in rows]
ck(len(set(qids)) == len(qids), "duplicate qid")

empty_stem = 0
for r in rows:
    if not (r["stem"] or "").strip():
        empty_stem += 1
    ck(r["crop"] and (ROOT / r["crop"]).is_file(),
       "missing crop: %s" % r["qid"])
    ck(r["at"] in ("mcq_letter", "exact_block", "iblaurel_key", "glued_bitmap",
                   "answer_text", "volume_letter", "pairs_exact", "none"),
       "bad answer form: %s" % r["at"])
    if r["grade"]:
        ck(re.fullmatch(r"[A-D]", str(r["ansL"] or "")) is not None,
           "gradeable row without letter: %s" % r["qid"])
    ck(r["top1"], "top1 empty: %s" % r["qid"])
ck(empty_stem == 0, "empty stems: %d" % empty_stem)

print("rows=%d aform=%s" % (len(rows), dict(collections.Counter(r["at"] for r in rows))))
print("stype=%s" % dict(collections.Counter(r["stype"] for r in rows)))

ck(not (ROOT / "scripts" / "__pycache__").exists(),
   "scripts/__pycache__ present (clean before verify)")

if fails:
    for f in fails[:30]:
        print("FAIL", f)
    print("total fails: %d" % len(fails))
    sys.exit(1)
print("verify_study_v2: ALL GREEN (%d rows)" % len(rows))


