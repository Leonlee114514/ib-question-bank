"""Assemble the V2 question bank from geometrically-segmented boundaries.

Truth-source hierarchy (highest first):
  1. VLM transcript  (data/v2full/VLM_TRANSCRIPTS.jsonl) — faithful bitmap read
  2. native_text      (data/v2full/BOUNDARIES.jsonl)     — flagged LOW_QUALITY
  3. volume answer    (data/VOLUME_ANSWERS.csv)          — fallback markscheme

Join answers from PAIRS.csv on (question_file, qnum) — V2 qnum is the real
1..N question number from the Viterbi chain, so this is an exact key, not the
old fragile text-LCP join.

Outputs (all under data/v2full/):
  QBANK_V2.csv          one row per question, utf-8-sig + injection guard
  QBANK_V2.jsonl        same, full fidelity (formulas/structures/chart)
  QBANK_V2.db           sqlite: questions + provenance
  QBANK_V2_STATS.json   counts + quality gates
  QBANK_V2_UNMATCHED.csv  boundaries with no VLM/native/volume signal
"""
import sys, csv, json, re, sqlite3, collections, argparse, hashlib
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
ap = argparse.ArgumentParser()
ap.add_argument("--v2-dir", default="data/v2full")
a = ap.parse_args()
V2 = Path(a.v2_dir)
if not V2.is_absolute():
    V2 = ROOT / V2

# m05089: native 行没有 VLM 转录，但选项与分值本来就印在文本层里。
# 复用 classify_v2 的内联抽取器（与 classify/build_study/build_explorer 同源），
# 把 A./B./C./D. 还原成 options、把 [n] 序列还原成 marks，让 QBANK_V2.csv
# 自身就是完整可消费的（此前每个下游各自抽一遍，CSV 列一直是空的）。
sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify_v2 import parse_choices  # noqa: E402

MARK_SEQ_RX = re.compile(r"\[\d{1,2}(?:\s*[\u2013-]\s*\d{1,2})?\]")
# Paper 1/1A 的选择题卷面上本就不印分值，只有 2/3 才有逐小问 [n]。
MARKS_PAPERS = ("paper_1b", "paper_2", "paper_3")

def rd(name):
    p = D / name
    return list(csv.DictReader(open(p, encoding="utf-8-sig", newline=""))) if p.exists() else []

def jl(name):
    p = V2 / name
    if not p.exists():
        return []
    out = []
    for line in open(p, encoding="utf-8"):
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out

def guard(v):
    s = "" if v is None else str(v)
    return ("'" + s) if s[:1] in ("=", "+", "-", "@") else s

def stem_of_file(fname):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", fname)[:56]

def crop_path(r):
    return V2 / "crops" / stem_of_file(r["file"]) / ("q%03d.png" % int(r["qnum"]))

# ---------------------------------------------------------------- load inputs
MAN = rd("PDF_MANIFEST.csv")
by_file = {m["filename"]: m for m in MAN}
boundaries = jl("BOUNDARIES.jsonl")
transcripts = jl("VLM_TRANSCRIPTS.jsonl")
pairs = rd("PAIRS.csv")
volans = rd("VOLUME_ANSWERS.csv")
lang_excl = rd("EXCLUDED_NON_ENGLISH.csv")
excl_files = {r["filename"] for r in lang_excl}
# m04068: single source of truth for non-question PDFs (reference
# booklets, IA planning sheets, syllabus safety clauses). Viterbi
# mis-reads their numbered rows as questions; exclude at assembly
# time and keep the raw boundaries/crops on disk for traceability.
NONQ_FILES = {r["filename"] for r in rd("EXCLUDED_NON_QUESTION.csv")}

# Manual / low-confidence review queue (m02013): records that failed the
# schema / pydantic / latex gate after retries. They must NEVER enter the bank.
review = jl("REVIEW_QUEUE.jsonl")
review_imgs = {(r.get("_meta") or {}).get("image") or r.get("image") or "" for r in review}

def low_quality_tx(t):
    """Defense in depth (m02013): a transcript that passed the schema but
    self-reports near-zero confidence or is a navigation/markscheme fragment
    must NOT become a high-quality question. Historical pre-gate rows are
    caught here; new ones are routed to REVIEW_QUEUE by transcribe_vlm.py."""
    try:
        c = float(t.get("confidence", 0) or 0)
    except (TypeError, ValueError):
        c = 0.0
    if c < 0.2:
        return True
    s = str(t.get("stem") or "")
    if s.count("/") >= 3 and ("IB Chem" in s or "IB Bio" in s or "Paper" in s):
        return True
    return any(m in s for m in ("IB Chem/", "IB Bio/", "/Paper 2 Section",
                                "/Paper 1 Section", "Mark Scheme",
                                "Section A/Higher", "Q# "))


# VLM transcripts keyed by crop image path (absolute-ish string as emitted)
tx_by_img = {}
for t in transcripts:
    img = (t.get("_meta") or {}).get("image") or t.get("image") or ""
    vflag = t.get("_validation")
    if img and not t.get("error") and img not in review_imgs \
            and vflag in (None, "", "pass") and not low_quality_tx(t):   # reject non-passing / low-confidence records
        tx_by_img[Path(img).name + "|" + str(Path(img).parent.name)] = t

# PAIRS exact (file, qnum) -> best answer (prefer high confidence / mcq_letter)
pair_idx = {}
for p in pairs:
    k = (p["question_file"], str(int(p["qnum"])) if p["qnum"].isdigit() else p["qnum"])
    cur = pair_idx.get(k)
    score = (p.get("confidence") == "high", p.get("answer_type") == "mcq_letter",
             len(p.get("answer_text") or ""))
    if cur is None or score > cur[0]:
        pair_idx[k] = (score, p)

# VOLUME_ANSWERS by question_file (卷级 markscheme fallback)
vol_by_qfile = {}
for v in volans:
    vol_by_qfile.setdefault(v["question_file"], v)

# m03600: per-question letters re-parsed from the answer-sheet PDFs themselves.
# The old fallback pasted `answer_full_text` (the upstream slice of the whole
# markscheme) into EVERY row of the volume: for 4-column answer keys the slice
# is column-major, so 108 rows carried the whole table and 1208 rows carried a
# stray "A". Only an indexed (answer_file, qnum) letter may now be injected.
vol_letters = {}
if (D / "VOLUME_LETTERS.csv").exists():
    for _r in rd("VOLUME_LETTERS.csv"):
        vol_letters.setdefault((_r["answer_file"], str(_r["qnum"]).strip()), _r["letter"].strip())

def session_of(url):
    u = url.replace("%20", " ")
    m = re.search(r"(\d{4})\s+Examination\s+Session", u)
    s = re.search(r"/(May|November|More\s*Papers)\s*((?:M|N)?\d{2,4})", u, re.I)
    if not m:
        return ""
    return "%s/%s" % (m.group(1), s.group(2)) if s else m.group(1)

def paper_level(fname):
    f = fname.lower()
    paper = ""
    m = re.search(r"paper\s*(1a|1b|2|3|1)", f)
    if m:
        paper = "paper_" + m.group(1)
    lvl = "HL" if re.search(r"(?:^|[^a-z])hl(?:$|[^a-z])", f) else (
        "SL" if re.search(r"(?:^|[^a-z])sl(?:$|[^a-z])", f) else "unknown")
    return paper, lvl

# ---------------------------------------------------------------- assemble
def is_answer_side(fname):
    # Answer keys / markschemes are NOT questions. Viterbi reads their MCQ
    # answer grid ("1. C  16. B ...") or mark points as numbered questions.
    # Round-4 audit: 313 such PDFs produced 4972 of 16480 boundaries (30%).
    # Answers still reach the bank through PAIRS / VOLUME_ANSWERS, so dropping
    # these boundary rows loses no answer data.
    s = str(fname or "").lower()
    return ("markscheme" in s or "mark scheme" in s or "answer" in s
            or s.endswith("_ms.pdf") or "_ms_" in s)

out = []
ref_excluded = []
ans_excluded = []
for r in boundaries:
    fname = r["file"]
    qn = int(r["qnum"])
    cp = crop_path(r)
    key = cp.name + "|" + cp.parent.name
    tx = tx_by_img.get(key)
    native = (r.get("native_text") or "").strip()
    man = by_file.get(fname, {})
    # m04068: reference booklets / IA sheets / syllabus clauses are NOT exam
    # questions. EXCLUDED_NON_QUESTION.csv is the single source of truth
    # (4 files, 98 boundaries); the old source=="crushchemistry" check only
    # caught 33 of them and let 65 Smashing non-question rows into the bank.
    if fname in NONQ_FILES:
        ref_excluded.append(fname)
        continue
    if is_answer_side(fname):
        ans_excluded.append(fname)
        continue
    url = man.get("url", "")
    paper, lvl = paper_level(fname)
    session = session_of(url)

    if tx:
        stem = (tx.get("stem") or "").strip()
        opts = tx.get("options") or []
        formulas = tx.get("formulas") or []
        # structures is HARD-DISABLED downstream: no OCSR / RDKit validator
        # exists, so machine-readable SMILES are forbidden. The crop bitmap is
        # the sole authoritative record of any drawn chemical structure.
        structures = []                       # never accept VLM SMILES
        structure_captions = tx.get("structure_captions") or []
        chart = tx.get("chart") or ""
        marks = tx.get("marks") or ""
        has_visual = bool(tx.get("has_visual"))
        conf = tx.get("confidence")
        notes = tx.get("notes") or ""
        stem_source = "vlm"
        quality = "high"
    else:
        stem = native
        opts, formulas, structures, structure_captions, chart = [], [], [], [], ""
        marks, has_visual, conf, notes = "", bool(int(r.get("n_gfx_objects") or 0)), None, ""
        stem_source = "native_fallback"
        quality = "low_untranscribed"
        _ch, _csrc = parse_choices(stem, "")
        if _csrc == "inline":
            opts = ["%s. %s" % (ltr, txt) for ltr, txt in _ch]
        if paper in MARKS_PAPERS:
            _ms = MARK_SEQ_RX.findall(stem)
            if _ms:
                # 下界语义：stem 只含本页可见的小问，跨页题的后续小问在下一行。
                marks = " ".join(_ms)
                notes = "marks_from_native_stem_lower_bound"
    # m05089: 119 条 marks 是页脚页码被当成分值（"'- 15 -"、"[N]"、"B"）。
    # marks 没有单一数值语义，唯一可靠的判据是「必须含 [n]」，其余一律置空并留痕。
    if marks and not MARK_SEQ_RX.search(marks):
        notes = (notes + " | " if notes else "") + "marks_dropped_page_footer_or_garbage"
        marks = ""

    # structure status is explicit for EVERY row so no consumer can mistake a
    # caption for a validated structure; has_visual/captions -> unsupported.
    has_drawn = bool(structure_captions) or bool(has_visual) or bool(int(r.get("n_gfx_objects") or 0))
    structure_mode = "unsupported_structure" if has_drawn else "none"
    structure_truth = "crop_bitmap" if has_drawn else ""

    # answer: exact (file,qnum) from PAIRS, else volume-level
    ans, ans_type, ans_src, ans_conf = "", "", "", ""
    pk = (fname, str(qn))
    if pk in pair_idx:
        p = pair_idx[pk][1]
        ans = (p.get("answer_text") or "").strip()
        ans_type = p.get("answer_type", "")
        ans_conf = p.get("confidence", "")
        ans_src = "pairs_exact"
    elif fname in vol_by_qfile:
        v = vol_by_qfile[fname]
        _letter = vol_letters.get((v.get("answer_file", ""), str(qn)))
        if _letter:
            # m03600: a real single-letter answer read straight off the answer
            # sheet, keyed by qnum. Same shape as a PAIRS mcq_letter answer.
            ans = _letter
            ans_type = "mcq_letter"
            ans_conf = "high"
            ans_src = "volume_letter"

    # The 16-char text prefix collides across the many "Chemistry paper 1 HL_*"
    # volumes (all truncate to "Chemistrypaper1H"). Hash the FULL filename so
    # qid is globally unique while staying short and stable across rebuilds.
    qid = "V2-%s-%03d" % (hashlib.sha1(fname.encode("utf-8")).hexdigest()[:12], qn)
    out.append({
        "qid": qid, "source": man.get("source", ""), "file": fname,
        "qnum": qn, "session": session, "paper": paper, "level": lvl,
        "language": "non-en" if fname in excl_files else "en",
        "stem": stem, "options": json.dumps(opts, ensure_ascii=False) if opts else "",
        "formulas": json.dumps(formulas, ensure_ascii=False) if formulas else "",
        "structures": "[]",          # hard-disabled, kept for schema stability
        "structure_captions": json.dumps(structure_captions, ensure_ascii=False) if structure_captions else "",
        "structure_mode": structure_mode,
        "structure_truth": structure_truth,
        "chart": chart, "marks": marks,
        "answer": ans, "answer_type": ans_type, "answer_source": ans_src,
        "answer_confidence": ans_conf,
        "stem_source": stem_source, "quality": quality,
        "has_visual": int(has_visual), "vlm_confidence": conf if conf is not None else "",
        "notes": notes,
        "page_start": r["page_start"], "y_start": r["y_start"],
        "page_end": r["page_end"], "y_end": r["y_end"],
        "n_gfx_objects": r["n_gfx_objects"],
        "crop": str(cp.relative_to(ROOT)) if cp.exists() else "",
        "pdf": ((D / "pdfs" / man.get("source", "") / fname).resolve().relative_to(ROOT).as_posix()) if man.get("source") else "",
        "url": url,
    })

# ---------------------------------------------------------------- write
FIELDS = ["qid", "source", "file", "qnum", "session", "paper", "level", "language",
          "stem", "options", "formulas", "structures", "structure_captions",
          "structure_mode", "structure_truth", "chart", "marks",
          "answer", "answer_type", "answer_source", "answer_confidence",
          "stem_source", "quality", "has_visual", "vlm_confidence", "notes",
          "page_start", "y_start", "page_end", "y_end", "n_gfx_objects",
          "crop", "pdf", "url"]
with open(V2 / "QBANK_V2.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(FIELDS)
    for r in out:
        w.writerow([guard(r[k]) for k in FIELDS])
with open(V2 / "QBANK_V2.jsonl", "w", encoding="utf-8") as f:
    for r in out:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")

db = V2 / "QBANK_V2.db"
con = sqlite3.connect(str(db))
con.execute("DROP TABLE IF EXISTS questions")
con.execute("CREATE TABLE questions (%s)" % ", ".join(
    '"%s" TEXT' % k for k in FIELDS))
con.executemany("INSERT INTO questions VALUES (%s)" % ",".join("?" * len(FIELDS)),
                [[str(r[k]) for k in FIELDS] for r in out])
con.execute("CREATE INDEX IF NOT EXISTS ix_file_q ON questions(file, qnum)")
con.execute("CREATE INDEX IF NOT EXISTS ix_quality ON questions(quality)")
con.commit(); con.close()

unmatched = [r for r in out if r["quality"] == "low_untranscribed" and not r["answer"]]
with open(V2 / "QBANK_V2_UNMATCHED.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f); w.writerow(["qid", "file", "qnum", "crop", "reason"])
    for r in unmatched:
        w.writerow([guard(r["qid"]), guard(r["file"]), r["qnum"], guard(r["crop"]),
                    "no VLM transcript and no answer"])

stats = {
    "boundaries": len(boundaries),
    "transcripts": len(transcripts),
    "questions": len(out),
    "reference_excluded": len(ref_excluded),
    "reference_files": sorted(set(ref_excluded)),
    "answer_side_excluded": len(ans_excluded),
    "answer_side_files": len(set(ans_excluded)),
    "qid_unique": len({r["qid"] for r in out}),
    "stem_source": dict(collections.Counter(r["stem_source"] for r in out)),
    "quality": dict(collections.Counter(r["quality"] for r in out)),
    "answer_source": dict(collections.Counter(r["answer_source"] or "none" for r in out)),
    "with_answer": sum(1 for r in out if r["answer"]),
    "with_visual": sum(1 for r in out if r["has_visual"]),
    "with_crop": sum(1 for r in out if r["crop"]),
    "with_formula": sum(1 for r in out if r["formulas"]),
    "structure_gate": {
        "structures_nonempty": sum(1 for r in out if r["structures"] != "[]"),
        "structure_mode": dict(collections.Counter(r["structure_mode"] for r in out)),
        "with_structure_captions": sum(1 for r in out if r["structure_captions"]),
        "policy": "no OCSR/RDKit validator -> SMILES forbidden; crop_bitmap only",
    },
    "empty_stem": sum(1 for r in out if not r["stem"].strip()),
    "replacement_char_rows": sum(1 for r in out if "\ufffd" in r["stem"]),
    "low_quality_no_answer": len(unmatched),
    "low_confidence_rejected": sum(1 for t in transcripts
                                   if not t.get("error") and low_quality_tx(t)),
    "review_queue_excluded": len(review_imgs),
    "validation_gate": {
        "transcripts_accepted": sum(1 for r in out if r["stem_source"] == "vlm"),
        "policy": "RESPONSE_SCHEMA guided decoding + pydantic(extra=forbid) + "
                  "latex_lint + low-confidence/fragment gate; failures retried then routed to REVIEW_QUEUE.jsonl",
    },
    "languages": dict(collections.Counter(r["language"] for r in out)),
    "sources": dict(collections.Counter(r["source"] for r in out)),
    "sessions": len({r["session"] for r in out if r["session"]}),
}
json.dump(stats, open(V2 / "QBANK_V2_STATS.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print(json.dumps(stats, ensure_ascii=False, indent=1))
print("WROTE", V2 / "QBANK_V2.csv", "(%d rows)" % len(out))
