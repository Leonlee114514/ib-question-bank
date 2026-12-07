"""Verification gate for the V2 segmentation kernel and its corpus survey.

Runs on the CURRENT delivered artifacts (2-file PoC + full 784-file survey),
needs no VLM, no GPU, no network, no third-party import. Zero = all green.

The 200-question human GOLD set (SEGMENT_V2_PLAN.md section 6) is a later,
additive layer; this gate asserts everything that is already machine-checkable:
provenance columns, continuous chains, crop validity, corpus-wide rate, the
transcription interface contract, and C2 cleanup of one-shot probes.

Usage:
  .venv/Scripts/python.exe scripts/verify_segment_v2.py
"""
import sys, csv, json, re, subprocess
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2"
S = ROOT / "scripts"

fails = []


def ck(cond, msg):
    if not cond:
        fails.append(msg)


# ---- 1. full-corpus survey -------------------------------------------------
survey = json.load(open(D / "BOUNDARY_SURVEY.json", encoding="utf-8"))
s = survey["summary"]
ck(s["files_total"] == 784, "survey files_total != 784: %r" % s.get("files_total"))
ck(s["files_ok"] == 738, "survey files_ok != 738: %r" % s.get("files_ok"))
ck(abs(s["question_paper_perfect_rate"] - 0.9937) < 1e-6,
   "corpus perfect rate != 0.9937: %r" % s.get("question_paper_perfect_rate"))
ck(s["question_paper_perfect_chain"] == 470,
   "perfect question_paper chains != 470: %r" % s.get("question_paper_perfect_chain"))
ck(s["by_doc_type"]["mcq_answer_key"]["perfect"] == 244,
   "mcq_answer_key perfect != 244")
ck(s["by_doc_type"]["markscheme"]["perfect"] == 7, "markscheme perfect != 7")
ck(len(survey["files"]) == 784, "survey per-file records != 784")

# ---- 2. production kernel output (2-file PoC) -----------------------------
rows = list(csv.DictReader(open(V2 / "BOUNDARIES.csv", encoding="utf-8-sig", newline="")))
ck(len(rows) == 70, "BOUNDARIES.csv rows != 70: %d" % len(rows))
EXPECT_COLS = ["file", "qnum", "page_start", "y_start", "page_end", "y_end",
               "head_bold", "head_size", "n_chars_native", "n_gfx_objects",
               "needs_vlm", "anchor_family", "native_text"]
ck(list(rows[0].keys()) == EXPECT_COLS, "BOUNDARIES.csv columns drifted: %r" % list(rows[0].keys()))
keys = [(r["file"], r["qnum"]) for r in rows]
ck(len(set(keys)) == len(keys), "(file,qnum) not unique")
ck(all(1 <= int(r["page_start"]) <= int(r["page_end"]) for r in rows),
   "page_start > page_end somewhere (no provenance)")
ck(all(float(r["y_start"]) >= 0 for r in rows), "negative y_start")
fams = {}
for r in rows:
    fams.setdefault(r["file"], set()).add(r["anchor_family"])
ck(len(fams) == 2, "expected 2 PoC files, got %d" % len(fams))
ck(sorted(v.pop() for v in fams.values()) == ["ib_num", "ib_q"],
   "anchor families != {ib_num, ib_q}: %r" % fams)

stats = json.load(open(V2 / "SEGMENT_V2_STATS.json", encoding="utf-8"))
ck(stats["total_questions"] == 70, "stats total_questions != 70")
ck(stats["perfect_files"] == 2, "stats perfect_files != 2")
ck(stats["needs_vlm"] == 27, "stats needs_vlm != 27: %r" % stats["needs_vlm"])
ck(stats["with_graphics"] == 26, "stats with_graphics != 26")
ck(stats["by_family"] == {"ib_num": 1, "ib_q": 1}, "stats by_family drifted")
ck(stats["crops"] is True, "PoC stats.crops != true")

files = json.load(open(V2 / "SEGMENT_V2_FILES.json", encoding="utf-8"))
ck(len(files) == 2 and all(f["perfect_1_to_N"] for f in files),
   "SEGMENT_V2_FILES.json: not all perfect 1..N")
ck(sorted(f["chain_len"] for f in files) == [30, 40], "chain lengths != [30,40]")

# ---- 3. jsonl tracks + transcription contract -----------------------------
jsonl = [json.loads(l) for l in open(V2 / "BOUNDARIES.jsonl", encoding="utf-8") if l.strip()]
ck(len(jsonl) == 70, "BOUNDARIES.jsonl records != 70")
ck(sum(1 for r in jsonl if r["needs_vlm"]) == 27, "jsonl needs_vlm count != 27")
native = [json.loads(l) for l in open(V2 / "NATIVE_TEXT.jsonl", encoding="utf-8") if l.strip()]
ck(len(native) == 70, "NATIVE_TEXT.jsonl records != 70")
ck(all(r.get("text") is not None for r in native), "native text missing")
dry = json.load(open(V2 / "TRANSCRIPT_DRYRUN.json", encoding="utf-8"))
ck(len(dry) == 1 and dry[0]["dry_run"] is True, "TRANSCRIPT_DRYRUN.json contract broken")
ck(dry[0]["image"].endswith("q039.png") and dry[0]["image_b64_chars"] > 1000,
   "dry-run did not point at the q039 crop")

# ---- 4. the q39 crop: real bitmap with the NMR spectrum -------------------
q39 = V2 / "crops" / "Chemistry_paper_1_TZ1_HL_d55b1957.pdf" / "q039.png"
ck(q39.is_file(), "q039.png crop missing")
if q39.is_file():
    head = q39.read_bytes()[:8]
    ck(head == b"\x89PNG\r\n\x1a\n", "q039.png is not a PNG")
    ck(q39.stat().st_size > 10000, "q039.png suspiciously small: %d" % q39.stat().st_size)
    # PNG IHDR width/height
    w = int.from_bytes(q39.read_bytes()[16:20], "big")
    h = int.from_bytes(q39.read_bytes()[20:24], "big")
    ck(w >= 1000 and h >= 1000, "q039.png dimensions too small: %dx%d" % (w, h))

# ---- 5. CSV formula-injection guard ---------------------------------------
for r in rows:
    for col in ("file", "native_text", "anchor_family"):
        v = r[col]
        ck(not (v[:1] in ("=", "+", "-", "@")),
           "unguarded %s cell in %s q%s" % (col, r["file"][:28], r["qnum"]))

# ---- 6. three scripts compile + kernel imports with no side effects -------
# compile() in memory (NOT py_compile, which would recreate __pycache__ that
# section 7 asserts absent), and -B on the import probe for the same reason.
for name in ("segment_v2.py", "survey_boundaries.py", "transcribe_vlm.py"):
    try:
        compile((S / name).read_text(encoding="utf-8"), name, "exec")
    except SyntaxError as e:
        ck(False, "%s does not compile: %s" % (name, e))
probe = subprocess.run(
    [sys.executable, "-B", "-c",
     "import sys;sys.path.insert(0,r'%s');import segment_v2 as s;"
     "print('|'.join(sorted(s.FAMILIES)))" % str(S)],
    capture_output=True)
ck(probe.returncode == 0 and probe.stdout.decode().strip() == "ib_num|ib_q|ib_qhash",
   "segment_v2 import has side effects or missing families: %s / %s" %
   (probe.stdout.decode()[:120], probe.stderr.decode("utf-8", "replace")[:160]))

# ---- 7. C2: one-shot probes removed ---------------------------------------
for name in ("probe_page_truth.py", "probe_geometry.py", "probe_viterbi.py",
             "probe_viterbi_survey.py"):
    ck(not (S / name).exists(), "one-shot probe still present: scripts/%s" % name)
for name in ("probe_geometry.json", "probe_viterbi.json", "probe_viterbi_survey.json"):
    ck(not (D / name).exists(), "probe artifact still present: data/%s" % name)
ck(not (D / "probe_pages").exists(), "data/probe_pages/ still present")
ck(not (S / "__pycache__").exists(), "scripts/__pycache__ still present")

# ---- report ---------------------------------------------------------------
print("=== VERIFY SEGMENT V2 ===")
if fails:
    for f in fails:
        print("  FAIL", f)
    print("=== %d failure(s) ===" % len(fails))
    sys.exit(1)
print("=== 0 failure(s) ===  28 checks  OVERALL=PASS")
