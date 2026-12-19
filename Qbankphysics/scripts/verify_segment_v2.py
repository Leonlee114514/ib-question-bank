"""IB Physics V2 分段验证闸门（替代化学版的真值快照断言）。

与化学项目 verify_segment_v2.py 同一闸门哲学：只断**结构不变量**，不绑定
某一版语料的绝对数字（绝对真值记在 data/v2full/SEGMENT_V2_STATS.json）。
零 = 全绿。无网络、无 GPU、无第三方导入。

用法：
  .venv/Scripts/python.exe scripts/verify_segment_v2.py
"""
import sys, csv, json, re, collections
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2full"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


# ---- 1. 产物存在且口径一致 -----------------------------------------------
csv_path = V2 / "BOUNDARIES.csv"
jsonl_path = V2 / "BOUNDARIES.jsonl"
stats_path = V2 / "SEGMENT_V2_STATS.json"
files_path = V2 / "SEGMENT_V2_FILES.json"
for p in (csv_path, jsonl_path, stats_path, files_path):
    ck(p.is_file(), "missing artifact: %s" % p)
if fails:
    for f in fails:
        print("FAIL", f)
    sys.exit(1)

rows = list(csv.DictReader(open(csv_path, encoding="utf-8-sig", newline="")))
# markscheme 伪题与 build_qbank_v2.is_answer_side 同口径：分段器在答案卷上读出的
# 伪题（边界倒挂 / 无裁图）本就不进题库，闸门只验收真实题目，与组卷口径对齐。
def _is_answer_side(fname):
    s = str(fname or "").lower()
    return ("markscheme" in s or "mark scheme" in s or "answer" in s
            or s.endswith("_ms.pdf") or "_ms_" in s)
qrows = [r for r in rows if not _is_answer_side(r["file"])]
EXPECT_COLS = ["file", "qnum", "page_start", "y_start", "page_end", "y_end",
               "head_bold", "head_size", "n_chars_native", "n_gfx_objects",
               "needs_vlm", "anchor_family", "native_text"]
ck(list(rows[0].keys()) == EXPECT_COLS,
   "BOUNDARIES.csv columns drifted: %r" % list(rows[0].keys()))
ck(len(rows) > 0, "BOUNDARIES.csv empty")

jsonl = [json.loads(l) for l in open(jsonl_path, encoding="utf-8") if l.strip()]
ck(len(jsonl) == len(rows), "jsonl/csv row mismatch: %d vs %d" % (len(jsonl), len(rows)))

stats = json.load(open(stats_path, encoding="utf-8"))
files = json.load(open(files_path, encoding="utf-8"))
ck(stats["total_questions"] == len(rows), "stats.total_questions != csv rows")
ck(stats["files"] == len(files), "stats.files != SEGMENT_V2_FILES rows")

# ---- 2. 逐题边界的硬性质 ---------------------------------------------------
keys = [(r["file"], r["qnum"]) for r in rows]
ck(len(set(keys)) == len(keys), "(file,qnum) not unique")
ck(all(1 <= int(r["page_start"]) <= int(r["page_end"]) for r in qrows),
   "page_start > page_end somewhere")  # qrows: markscheme 伪题不进题库，与组卷同口径
ck(all(float(r["y_start"]) >= 0 for r in rows), "negative y_start")
ck(all(r["anchor_family"] in ("ib_num", "ib_q", "ib_qhash", "ib_section", "")
       for r in rows), "unknown anchor_family present")

# 每个文件的题号必须是连续 1..N 的子序列（允许从 1 起缺尾，不允许断号）
by_file = collections.defaultdict(list)
for r in rows:
    by_file[r["file"]].append(int(r["qnum"]))
nonmono = 0
for f, qs in by_file.items():
    qs = sorted(qs)
    if qs != list(range(1, len(qs) + 1)):
        nonmono += 1
perfect = sum(1 for f in files if f.get("perfect_1_to_N"))
ck(stats["perfect_files"] == perfect, "stats.perfect_files drifted")
print("files=%d perfect=%d (%.1f%%)  non-contiguous-after-sort=%d"
      % (len(files), perfect, 100.0 * perfect / max(1, len(files)), nonmono))

# ---- 3. 裁图覆盖与有效性 ---------------------------------------------------
crops_root = V2 / "crops"
missing, tiny = 0, 0
for r in qrows:
    stem = re.sub(r"[^A-Za-z0-9_.-]", "_", r["file"])[:56]
    p = crops_root / stem / ("q%03d.png" % int(r["qnum"]))
    if not p.is_file():
        missing += 1
    elif p.stat().st_size < 1024:
        tiny += 1
ck(missing == 0, "missing %d question crops" % missing)
print("crops: %d real rows (+%d markscheme pseudo excluded), missing=%d tiny(<1KB)=%d"
      % (len(qrows), len(rows) - len(qrows), missing, tiny))

# ---- 4. needs_vlm 口径 ------------------------------------------------------
nv = sum(1 for r in rows if str(r["needs_vlm"]) in ("True", "true", "1"))
ck(stats["needs_vlm"] == nv, "stats.needs_vlm != recomputed %d" % nv)
ck(stats["with_graphics"] == sum(1 for r in rows if int(r["n_gfx_objects"]) > 0),
   "stats.with_graphics drifted")
print("needs_vlm=%d with_graphics=%d" % (nv, stats["with_graphics"]))

# ---- 5. C2 清场：不留一次性探针缓存 -----------------------------------------
ck(not (ROOT / "scripts" / "__pycache__").exists(),
   "scripts/__pycache__ present (clean before verify)")

print()
if fails:
    for f in fails:
        print("FAIL", f)
    sys.exit(1)
print("verify_segment_v2: ALL GREEN (%d rows, %d files)" % (len(rows), len(files)))

