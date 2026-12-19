"""IB Physics 题库（QBANK_V2）验证闸门。

化学版 verify_qbank_v2.py 的 72 项检查里有大量该语料的真值快照
（11557 行 / en 6208 / ...）。生物版只断**结构不变量**，绝对真值记在
data/v2full/QBANK_V2_STATS.json（断言即文档：真值变了先改 stats，不是改断言）。

用法：
  .venv/Scripts/python.exe scripts/verify_qbank_v2.py
"""
import sys, csv, json, re, sqlite3, collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2full"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


BANK = V2 / "QBANK_V2.csv"
for p in (BANK, V2 / "QBANK_V2.jsonl", V2 / "QBANK_V2.db",
          V2 / "QBANK_V2_STATS.json"):
    ck(p.is_file(), "missing artifact: %s" % p)
if fails:
    for f in fails:
        print("FAIL", f)
    sys.exit(1)

FIELDS = ["qid", "source", "file", "qnum", "session", "paper", "level", "language",
          "stem", "options", "formulas", "structures", "structure_captions",
          "structure_mode", "structure_truth", "chart", "marks",
          "answer", "answer_type", "answer_source", "answer_confidence",
          "stem_source", "quality", "has_visual", "vlm_confidence", "notes",
          "page_start", "y_start", "page_end", "y_end", "n_gfx_objects",
          "crop", "pdf", "url"]

rows = list(csv.DictReader(BANK.open(encoding="utf-8-sig", newline="")))
ck(list(rows[0].keys()) == FIELDS, "column drift: %r" % list(rows[0].keys()))
ck(len(rows) > 0, "empty bank")

# 唯一性与主键形态
qids = [r["qid"] for r in rows]
ck(len(set(qids)) == len(qids), "qid not unique")
ck(all(re.fullmatch(r"V2-[0-9a-f]{12}-\d{3}", q) for q in qids),
   "qid shape drifted")
fq = [(r["file"], r["qnum"]) for r in rows]
ck(len(set(fq)) == len(fq), "(file,qnum) not unique")

# 每行落实：crop / pdf / bbox / url
missing_crop = [r["qid"] for r in rows
                if not r["crop"] or not (ROOT / r["crop"]).is_file()]
ck(not missing_crop, "missing crop for %d rows (e.g. %s)"
   % (len(missing_crop), missing_crop[:3]))
missing_pdf = [r["qid"] for r in rows
               if not r["pdf"] or not Path(r["pdf"]).is_file()]
ck(not missing_pdf, "missing pdf for %d rows" % len(missing_pdf))
ck(all(r["page_start"] and r["y_start"] != "" for r in rows), "bbox incomplete")
ck(all(r["url"].startswith("http") for r in rows), "url missing")

# 语言标记与排除名单一致
excl = set()
p_excl = D / "EXCLUDED_NON_ENGLISH.csv"
if p_excl.exists():
    excl = {r["filename"] for r in csv.DictReader(p_excl.open(encoding="utf-8-sig", newline=""))}
for r in rows:
    want = "non-en" if r["file"] in excl else "en"
    ck(r["language"] == want, "language mismatch on %s" % r["qid"])
ck(all(r["language"] in ("en", "non-en") for r in rows), "bad language value")

# 答案形态
for r in rows:
    if r["answer_type"] == "mcq_letter":
        ck(re.fullmatch(r"[A-D]", r["answer"].strip()) is not None,
           "mcq_letter answer not a letter: %s -> %r" % (r["qid"], r["answer"]))
ck(all(r["structures"] == "[]" for r in rows), "structures must stay []")
ck(all(r["stem_source"] in ("vlm", "native_fallback") for r in rows),
   "stem_source drifted")
ck(all(r["quality"] in ("high", "low_untranscribed") for r in rows),
   "quality drifted")
ck(all((r["stem_source"] == "vlm") == (r["quality"] == "high") for r in rows),
   "stem_source/quality inconsistent")
ck(all(int(r["page_start"]) <= int(r["page_end"]) for r in rows), "page order")

# marks 必须含 [n] 或为空
MARK_SEQ_RX = re.compile(r"\[\d{1,2}(?:\s*[\u2013-]\s*\d{1,2})?\]")
ck(all(not r["marks"] or MARK_SEQ_RX.search(r["marks"]) for r in rows),
   "marks without [n] pattern")

# stats 文件与重算一致
stats = json.load(open(V2 / "QBANK_V2_STATS.json", encoding="utf-8"))
ck(stats["questions"] == len(rows), "stats.questions != csv rows")
ck(stats["qid_unique"] == len(set(qids)), "stats.qid_unique drifted")
ck(stats["languages"] == dict(collections.Counter(r["language"] for r in rows)),
   "stats.languages drifted")
ck(stats["sources"] == dict(collections.Counter(r["source"] for r in rows)),
   "stats.sources drifted")
ck(stats["with_crop"] == len(rows), "stats.with_crop != rows")
ck(stats["with_answer"] == sum(1 for r in rows if r["answer"]),
   "stats.with_answer drifted")

# SQLite 与 CSV 行数一致
con = sqlite3.connect(str(V2 / "QBANK_V2.db"))
n_db = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
con.close()
ck(n_db == len(rows), "db rows != csv rows: %d vs %d" % (n_db, len(rows)))

# 分桶速览（报告用，不作闸门）
print("rows=%d  lang=%s" % (len(rows), stats["languages"]))
print("paper=%s" % dict(collections.Counter(r["paper"] or "?" for r in rows)))
print("level=%s" % dict(collections.Counter(r["level"] for r in rows)))
print("answer_type=%s" % dict(collections.Counter(r["answer_type"] or "none" for r in rows)))
print("empty_stem=%d  with_marks=%d  with_answer=%d"
      % (sum(1 for r in rows if not r["stem"].strip()),
         sum(1 for r in rows if r["marks"]),
         sum(1 for r in rows if r["answer"])))

ck(not (ROOT / "scripts" / "__pycache__").exists(),
   "scripts/__pycache__ present (clean before verify)")

print()
if fails:
    for f in fails[:30]:
        print("FAIL", f)
    print("total fails: %d" % len(fails))
    sys.exit(1)
print("verify_qbank_v2: ALL GREEN (%d rows)" % len(rows))

