"""IB 生物分类验证闸门（classify_v2 产物）。

结构不变量：分类行集 == 题库 EN 行集、taxonomy 与 TOPIC_TAXONOMY 一致、
L2 top1-3 全填且 code 在词表内、decision ∈ {auto, review}、strand 合法。
"""
import sys, csv, json, collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2full"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


bank = [r for r in csv.DictReader((V2 / "QBANK_V2.csv").open(encoding="utf-8-sig", newline=""))
        if (r["language"] or "").strip() == "en"]
cls = list(csv.DictReader((V2 / "V2_CLASSIFIED.csv").open(encoding="utf-8-sig", newline="")))
tax = list(csv.DictReader((V2 / "V2_TOPIC_TAXONOMY.csv").open(encoding="utf-8-sig", newline="")))
tax_src = list(csv.DictReader((D / "TOPIC_TAXONOMY.csv").open(encoding="utf-8-sig", newline="")))
stats = json.load(open(V2 / "V2_CLASSIFY_STATS.json", encoding="utf-8"))

ck(len(cls) == len(bank), "classified rows != EN bank rows: %d vs %d"
   % (len(cls), len(bank)))
ck({r["qid"] for r in cls} == {r["qid"] for r in bank}, "qid set mismatch")
ck([t["code"] for t in tax] == [t["code"] for t in tax_src],
   "V2_TOPIC_TAXONOMY.csv out of sync with data/TOPIC_TAXONOMY.csv")

codes = {t["code"] for t in tax}
for r in cls:
    ck(r["top1_code"] in codes, "top1 not in taxonomy: %s" % r["top1_code"])
    ck(r["top2_code"] in codes and r["top3_code"] in codes,
       "top2/top3 not in taxonomy: %s" % r["qid"])
    ck(r["topic_decision"] in ("auto", "review"), "bad decision: %s" % r["topic_decision"])
    ck(r["strand"] in ("Unity and diversity", "Form and function",
                       "Interaction and interdependence", "Continuity and change"),
       "bad strand: %r" % r["strand"])
    try:
        s1, s2, m = float(r["top1_score"]), float(r["top2_score"]), float(r["margin"])
        ck(abs((s1 - s2) - m) < 0.001, "margin mismatch: %s" % r["qid"])
        ck((m >= 0.025) == (r["topic_decision"] == "auto"),
           "decision/margin inconsistent: %s" % r["qid"])
    except ValueError:
        ck(False, "non-numeric scores: %s" % r["qid"])

ck(stats["questions"] == len(cls), "stats.questions drifted")
ck(stats["taxonomy_labels"] == len(tax), "stats.taxonomy_labels drifted")
ck(stats.get("embed_model") == "nomic-embed-text", "embed model drifted")

print("classified=%d taxonomy=%d decision=%s margin_median=%s"
      % (len(cls), len(tax), dict(collections.Counter(r["topic_decision"] for r in cls)),
         stats.get("margin_median")))
print("strand=%s" % dict(collections.Counter(r["strand"] for r in cls)))
print("study_type=%s" % dict(collections.Counter(r["study_type"] for r in cls)))
print("form=%s" % dict(collections.Counter(r["form"] for r in cls)))

ck(not (ROOT / "scripts" / "__pycache__").exists(),
   "scripts/__pycache__ present (clean before verify)")

print()
if fails:
    for f in fails[:30]:
        print("FAIL", f)
    print("total fails: %d" % len(fails))
    sys.exit(1)
print("verify_classify: ALL GREEN (%d rows, %d labels)" % (len(cls), len(tax)))
