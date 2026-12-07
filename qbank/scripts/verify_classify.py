"""分类交付物最终验证：断言全部数据产物、公式注入 guard、脚本可跑、证据齐全。"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
D = Path(__file__).resolve().parent.parent / "data"
fails: list[str] = []
checks = 0


def ck(cond: bool, label: str) -> None:
    global checks
    checks += 1
    if not cond:
        fails.append(label)
    print(("  OK   " if cond else "  FAIL ") + label)


def rows(name: str) -> list[dict]:
    with (D / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def guard_ok(name: str) -> bool:
    bad = 0
    with (D / name).open(encoding="utf-8-sig", newline="") as f:
        for r in csv.reader(f):
            for c in r:
                if c[:1] in ("=", "+", "-", "@") and not c.startswith("'"):
                    bad += 1
    return bad == 0


t = rows("QUESTION_TYPES.csv")
tax = rows("TOPIC_TAXONOMY.csv")
q = rows("QUESTION_TOPICS.csv")
p = rows("PAIRS.csv")
ck(len(t) == 3444, "QUESTION_TYPES.csv = 3444 rows")
ck(len(tax) == 153, "TOPIC_TAXONOMY.csv = 153 labels")
ck(len(q) == 3444, "QUESTION_TOPICS.csv = 3444 rows")
ck(len(p) == 3584, "PAIRS.csv = 3584 rows")
ck(all(r["form"] and r["cognitive"] for r in t), "every question has form + cognitive")
ck(all(r["code"] and r["doc_text"] for r in tax), "every label has code + doc_text")
ck(all(r["top1_code"] and r["decision"] in ("auto", "review") for r in q),
   "every topic row has top1 + valid decision")
ck({r["pair_id"] for r in t} == {r["pair_id"] for r in q}
   and {r["pair_id"] for r in t} <= {r["pair_id"] for r in p},
   "QUESTION_TYPES/TOPICS pair_ids must be identical subsets of PAIRS")
# m03060: 140 answer-table pairs (Paper 1A letter keys) were appended to PAIRS after
# the V1 classify pass; the type/topic CSVs cover the original 3444 pairs only.
for f in ("QUESTION_TYPES.csv", "TOPIC_TAXONOMY.csv", "QUESTION_TOPICS.csv"):
    ck(guard_ok(f), f + " formula-injection guard")

stats = json.loads((D / "CLASSIFY_STATS.json").read_text(encoding="utf-8"))
ck(stats["pairs"] == 3444 and stats["taxonomy_labels"] == 153, "CLASSIFY_STATS numbers")
ck(stats["embed_dim"] == 768, "embed dim 768")

# 全量 --all 口径（9949 道题干）
if (D / "QUESTION_TYPES_ALL.csv").exists():
    ta = rows("QUESTION_TYPES_ALL.csv")
    qa = rows("QUESTION_TOPICS_ALL.csv")
    taxa = rows("TOPIC_TAXONOMY_ALL.csv")
    ck(len(ta) == 9949, "QUESTION_TYPES_ALL.csv = 9949 rows")
    ck(len(qa) == 9949, "QUESTION_TOPICS_ALL.csv = 9949 rows")
    ck(len(taxa) == 153, "TOPIC_TAXONOMY_ALL.csv = 153 labels")
    ck({r["pair_id"] for r in ta} == {r["pair_id"] for r in qa},
       "ALL pair_id sets identical")
    ck(all(r["top1_code"] and r["decision"] in ("auto", "review") for r in qa),
       "every ALL topic row has top1 + valid decision")
    sa = json.loads((D / "CLASSIFY_STATS_ALL.json").read_text(encoding="utf-8"))
    ck(sa["pairs"] == 9949 and sa["mode"] == "all", "CLASSIFY_STATS_ALL numbers/mode")
    for f in ("QUESTION_TYPES_ALL.csv", "QUESTION_TOPICS_ALL.csv"):
        ck(guard_ok(f), f + " formula-injection guard")
    ck(len({r["pair_id"] for r in qa}) > len({r["pair_id"] for r in q}),
       "ALL superset of paired (9949 > 3444)")
for f in ("classify_red.json", "decision_probe.json", "era_crosswalk_probe.json",
          "IB_CHEM_GUIDE_2025.txt", "OCR_REQUIRED.csv"):
    ck((D / f).exists(), "evidence kept: " + f)
for s in ("classify_questions.py", "rerank_topics.py"):
    ck((D.parent / "scripts" / s).exists(), "deliverable script: " + s)
ck(not list((D.parent / "scripts").glob("probe_*.py")), "C2: no probe_*.py left")
ck(not list((D.parent / "scripts").glob("_dump_gold.py")), "C2: no temp dump script")

print("=== %d failure(s) / %d checks ===" % (len(fails), checks))
for f in fails:
    print("FAIL:", f)
sys.exit(1 if fails else 0)
