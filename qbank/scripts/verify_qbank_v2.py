"""Verification gate for the full-corpus V2 question bank (data/v2full).

Run AFTER: segment_v2.py --all --crops --out-dir data/v2full
           transcribe_vlm.py --v2-dir data/v2full --all-crops (can be partial)
           build_qbank_v2.py --v2-dir data/v2full

Flexible: passes with native-fallback bank too, but asserts every structural
invariant (boundaries, provenance, qid uniqueness, injection guard, joins).
"""
import sys, csv, json, re, sqlite3, collections
from pathlib import Path
csv.field_size_limit(2**31 - 1)  # native_text in BOUNDARIES.csv can exceed 128 KiB
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2full"
fail = []
n = 0

def ck(cond, msg):
    global n
    n += 1
    if not cond:
        fail.append(msg)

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
            except Exception as e:
                fail.append("%s bad json: %s" % (name, str(e)[:80]))
    return out

def rows(name):
    p = V2 / name
    if not p.exists():
        return []
    return list(csv.DictReader(open(p, encoding="utf-8-sig", newline="")))

def exists(name):
    return (V2 / name).exists()

def _lc(v):
    try:
        return float(v) < 0.2
    except (TypeError, ValueError):
        return False

def _frag(s):
    s = str(s or "")
    if s.count("/") >= 3 and ("IB Chem" in s or "Paper" in s):
        return True
    return any(m in s for m in ("IB Chem/", "/Paper 2 Section",
                                "/Paper 1 Section", "Mark Scheme",
                                "Section A/Higher", "Q# "))

# --- 1. segmentation artifacts ---
for f in ["BOUNDARIES.csv", "BOUNDARIES.jsonl", "SEGMENT_V2_STATS.json",
          "SEGMENT_V2_FILES.json", "crops"]:
    ck(exists(f), "missing %s" % f)

bd = jl("BOUNDARIES.jsonl")
bc = rows("BOUNDARIES.csv")
ck(len(bd) > 5000, "boundaries too few: %d" % len(bd))
ck(len(bd) == len(bc), "BOUNDARIES jsonl/csv mismatch %d/%d" % (len(bd), len(bc)))

FIELDS = ["file", "qnum", "page_start", "y_start", "page_end", "y_end",
          "head_bold", "head_size", "n_chars_native", "n_gfx_objects",
          "needs_vlm", "anchor_family", "native_text"]
ck(all(k in bd[0] for k in FIELDS), "boundary fields missing")
ck(all(k in bc[0] for k in FIELDS), "boundary csv fields missing")

# provenance: page+y present, qnum positive, page_end >= page_start
bad_prov = sum(1 for r in bd if not r.get("page_start") or not r.get("y_start")
               or int(r.get("page_end") or 0) < int(r.get("page_start") or 0))
ck(bad_prov == 0, "bad provenance rows: %d" % bad_prov)
ck(all(int(r["qnum"]) > 0 for r in bd), "non-positive qnum")

# per-file chain continuity (Viterbi signature)
per = collections.defaultdict(list)
for r in bd:
    per[r["file"]].append(int(r["qnum"]))
perfect = sum(1 for f, qs in per.items()
              if qs == list(range(1, len(qs) + 1)) and len(qs) >= 3)
ck(perfect / max(1, len(per)) > 0.85,
   "perfect chain rate %.3f too low" % (perfect / max(1, len(per))))

# anchor families present
fams = set(r["anchor_family"] for r in bd)
ck("ib_num" in fams, "ib_num family missing")

# --- 2. stats sanity ---
st = json.load(open(V2 / "SEGMENT_V2_STATS.json", encoding="utf-8")) if exists("SEGMENT_V2_STATS.json") else {}
ck(st.get("crops") is True, "stats: crops flag not True (full job did not finish with --crops)")
ck(st.get("total_questions") == len(bd), "stats total_questions != boundaries")
ck(st.get("files", 0) >= 960, "stats files too few (99.37%% survey was 969 pdf): %s" % st.get("files"))

# --- 3. crops ---
crops = list((V2 / "crops").rglob("q*.png"))
ck(len(crops) > 5000, "too few crops: %d" % len(crops))
ck(all(p.stat().st_size > 1000 for p in crops[:200]), "empty crop in first 200")

# --- 4. VLM transcripts (may be partial / absent; structural contract only) ---
tx = jl("VLM_TRANSCRIPTS.jsonl")
if tx:
    good = [t for t in tx if not t.get("error") and not t.get("dry_run")]
    ck(len(good) > 0, "transcripts exist but none valid")
    keys = {"qnum", "stem", "options", "formulas", "structures",
            "structure_captions", "structure_mode", "structure_truth", "chart",
            "marks", "has_visual", "confidence", "notes"}
    missing_keys = sum(1 for t in good if not keys.issubset(set(t.keys())))
    ck(missing_keys == 0, "%d transcripts missing contract keys" % missing_keys)
    ck(all("_meta" in t and t["_meta"].get("image") for t in good),
       "transcript missing _meta.image (resume key)")
    stem_bad = sum(1 for t in good if not (t.get("stem") or "").strip())
    ck(stem_bad == 0, "%d transcripts with empty stem" % stem_bad)
    repl = sum(1 for t in good if "\ufffd" in (t.get("stem") or ""))
    ck(repl == 0, "%d VLM stems contain U+FFFD" % repl)
    # STRUCTURE GATE: no unverifiable SMILES anywhere. No OCSR / RDKit
    # canonicalize validator exists, so machine-readable structures are banned.
    smiles_leak = sum(1 for t in good
                      if (t.get("structures") or []) not in ([], None))
    ck(smiles_leak == 0, "%d transcripts leaked SMILES into structures[]" % smiles_leak)
    bad_mode = sum(1 for t in good
                   if t.get("structure_mode") not in ("unsupported_structure", "none"))
    ck(bad_mode == 0, "%d transcripts with invalid structure_mode" % bad_mode)
    bad_truth = sum(1 for t in good
                    if t.get("structure_mode") == "unsupported_structure"
                    and t.get("structure_truth") != "crop_bitmap")
    ck(bad_truth == 0, "%d unsupported_structure rows without crop_bitmap truth" % bad_truth)

# --- 4b. VALIDATION GATE regression (m02013) ---
# temperature=0 / format:"json" do NOT prevent hallucination. The transcription
# script must actually carry constrained decoding + pydantic + latex_lint + a
# manual review queue. Assert on the shipped source, not just on the data.
src = (ROOT / "scripts" / "transcribe_vlm.py").read_text(encoding="utf-8") \
      if (ROOT / "scripts" / "transcribe_vlm.py").exists() else ""
ck("RESPONSE_SCHEMA" in src and '"format": RESPONSE_SCHEMA' in src,
   "transcribe_vlm.py missing guided-decoding schema (format=RESPONSE_SCHEMA)")
ck("class Transcript" in src and 'extra="forbid"' in src,
   "transcribe_vlm.py missing pydantic Transcript(extra=forbid)")
ck("def validate_contract" in src and "def latex_lint" in src,
   "transcribe_vlm.py missing validate_contract / latex_lint")
ck("REVIEW_QUEUE.jsonl" in src and "needs_review" in src,
   "transcribe_vlm.py missing manual / low-confidence review queue")
ck('"maxItems": 0' in src,
   "RESPONSE_SCHEMA does not hard-cap structures[] to 0 (SMILES could leak)")
# RDKit is intentionally a documented NO-OP until OCSR lands in Phase-2.
ck("NO-OP" in src or "no-op" in src.lower(),
   "RDKit-canonicalize Phase-2 caveat not documented")
ck("LOW_CONF" in src and "looks_fragment" in src,
   "transcribe_vlm.py missing low-confidence / fragment gate (m02013)")
bsrc = open(ROOT / "scripts" / "build_qbank_v2.py", encoding="utf-8").read()
ck("low_quality_tx" in bsrc,
   "build_qbank_v2.py missing low-confidence tx rejection (defense in depth)")
# m03570: non-English official translations are excluded from the LOCAL VLM
# work queue (NOT deleted from the bank). The skip guard must be shipped.
ck("SKIP non-English official translations" in src,
   "transcribe_vlm.py missing non-English translation skip guard (m03570)")

if tx:
    bad_validation = sum(1 for t in good
                         if "_validation" in t and t.get("_validation") != "pass")
    ck(bad_validation == 0,
       "%d transcripts carry a non-pass _validation flag" % bad_validation)
    gated = sum(1 for t in good if t.get("_validation") == "pass")
    print("validation_gate: %d/%d transcripts explicitly gated=pass" % (gated, len(good)))

# REVIEW_QUEUE rows must be flagged and must NOT have leaked into the bank feed.
rq = jl("REVIEW_QUEUE.jsonl")
if rq:
    ck(all(r.get("needs_review") for r in rq),
       "REVIEW_QUEUE has rows without needs_review flag")
    reviewed = {r.get("_meta", {}).get("image") or r.get("image") for r in rq}
    leaked = sum(1 for t in good
                 if t.get("_meta", {}).get("image") in reviewed)
    ck(leaked == 0, "%d review-queued images leaked into VLM_TRANSCRIPTS" % leaked)

# --- 5. assembled bank ---
ck(exists("QBANK_V2.csv"), "missing QBANK_V2.csv")
ck(exists("QBANK_V2.jsonl"), "missing QBANK_V2.jsonl")
qb = rows("QBANK_V2.csv")
qbj = jl("QBANK_V2.jsonl")
MAN = list(csv.DictReader(open(D / "PDF_MANIFEST.csv", encoding="utf-8-sig", newline="")))
ref_files = {r["filename"] for r in csv.DictReader(
    open(D / "EXCLUDED_NON_QUESTION.csv", encoding="utf-8-sig", newline=""))}
ref_bd = sum(1 for r in bd if r["file"] in ref_files)
def is_ans_file(f):
    s = str(f or "").lower()
    return ("markscheme" in s or "mark scheme" in s or "answer" in s
            or s.endswith("_ms.pdf") or "_ms_" in s)
ans_bd = sum(1 for r in bd if r["file"] not in ref_files and is_ans_file(r["file"]))
ck(len(qb) == len(bd) - ref_bd - ans_bd,
   "QBANK_V2 rows %d != boundaries %d - reference %d - answer-side %d" % (
       len(qb), len(bd), ref_bd, ans_bd))
ck(ref_bd == 98, "expected 98 non-question boundaries, got %d" % ref_bd)
ck(ans_bd > 4000, "expected >4000 answer-side boundaries, got %d" % ans_bd)
ck(all(r["file"] not in ref_files for r in qb), "non-question docs leaked into bank")
ck(all(not is_ans_file(r["file"]) for r in qb), "answer-side docs leaked into bank")
ck(len(qb) == len(qbj), "QBANK_V2 csv/jsonl mismatch")
ck(len({r["qid"] for r in qb}) == len(qb), "qid not unique")

QF = ["qid", "source", "file", "qnum", "session", "paper", "level", "language",
      "stem", "options", "formulas", "structures", "structure_captions",
      "structure_mode", "structure_truth", "chart", "marks",
      "answer", "answer_type", "answer_source", "answer_confidence",
      "stem_source", "quality", "has_visual", "vlm_confidence", "notes",
      "page_start", "y_start", "page_end", "y_end", "n_gfx_objects",
      "crop", "pdf", "url"]
ck(all(k in qb[0] for k in QF), "QBANK_V2 fields missing")

# provenance completeness + crop existence
no_prov = sum(1 for r in qb if not r["page_start"] or not r["y_start"])
ck(no_prov == 0, "%d bank rows without page/y provenance" % no_prov)
missing_crop = sum(1 for r in qb if r["crop"] and not (ROOT / r["crop"]).exists())
ck(missing_crop == 0, "%d bank rows point to missing crop" % missing_crop)

# injection guard: no unguarded =+-@ cell
inject = 0
for r in qb:
    for k in QF:
        v = r.get(k, "")
        if v[:1] in ("=", "+", "-", "@"):
            inject += 1
ck(inject == 0, "%d unguarded formula-injection cells" % inject)

# stem_source / quality consistency
ck(all(r["stem_source"] in ("vlm", "native_fallback") for r in qb),
   "bad stem_source value")
ck(all((r["stem_source"] == "vlm") == (r["quality"] == "high") for r in qb),
   "quality not aligned with stem_source")
# m02013 low-confidence / fragment gate: no VLM row that passed the schema but
# self-reported near-zero confidence or a navigation fragment may enter the bank.
low_conf_bank = sum(1 for r in qb
                    if r["stem_source"] == "vlm" and _lc(r["vlm_confidence"]))
ck(low_conf_bank == 0, "%d low-confidence VLM rows leaked into bank" % low_conf_bank)
frag_bank = sum(1 for r in qb
                if r["stem_source"] == "vlm" and _frag(r["stem"]))
ck(frag_bank == 0, "%d fragment VLM stems leaked into bank" % frag_bank)

# STRUCTURE GATE at the bank level: structures column must be empty for ALL
# rows, and every unsupported_structure row must declare crop_bitmap truth.
bank_smiles = sum(1 for r in qb if r["structures"] not in ("", "[]"))
ck(bank_smiles == 0, "%d bank rows carry unverifiable structures" % bank_smiles)
bank_modes = set(r["structure_mode"] for r in qb)
ck(bank_modes.issubset({"unsupported_structure", "none"}),
   "bad bank structure_mode values: %s" % sorted(bank_modes))
bank_badtruth = sum(1 for r in qb
                    if r["structure_mode"] == "unsupported_structure"
                    and r["structure_truth"] != "crop_bitmap")
ck(bank_badtruth == 0, "%d bank rows miss crop_bitmap structure truth" % bank_badtruth)

# no U+FFFD in VLM-derived stems
vlm_repl = sum(1 for r in qb if r["stem_source"] == "vlm" and "\ufffd" in r["stem"])
ck(vlm_repl == 0, "%d VLM bank stems contain U+FFFD" % vlm_repl)

# answers joined with exact (file,qnum) — spot-check high-confidence mcq
ans_exact = sum(1 for r in qb if r["answer_source"] == "pairs_exact")
ck(ans_exact > 3000, "pairs_exact answers too few: %d" % ans_exact)

# jsonl embedded structured fields parse
bad_json = 0
for r in qbj:
    for k in ("options", "formulas", "structures", "structure_captions"):
        if r.get(k) and not isinstance(json.loads(r[k]), list):
            bad_json += 1
ck(bad_json == 0, "%d malformed embedded JSON fields" % bad_json)

# --- 6. SQLite ---
if exists("QBANK_V2.db"):
    con = sqlite3.connect(str(V2 / "QBANK_V2.db"))
    cnt = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    ck(cnt == len(qb), "sqlite rows %d != csv %d" % (cnt, len(qb)))
    con.close()

# --- 7. stats file ---
if exists("QBANK_V2_STATS.json"):
    s = json.load(open(V2 / "QBANK_V2_STATS.json", encoding="utf-8"))
    ck(s.get("questions") == len(qb), "QBANK_V2_STATS questions mismatch")
    ck(s.get("qid_unique") == len(qb), "QBANK_V2_STATS qid_unique mismatch")
    ck(s.get("boundaries") == len(bd), "QBANK_V2_STATS boundaries mismatch")
    ck(s.get("reference_excluded") == ref_bd,
       "QBANK_V2_STATS reference_excluded %s != %d" % (s.get("reference_excluded"), ref_bd))
    ck(s.get("answer_side_excluded") == ans_bd,
       "QBANK_V2_STATS answer_side_excluded %s != %d" % (s.get("answer_side_excluded"), ans_bd))
    sg = s.get("structure_gate") or {}
    ck(sg.get("structures_nonempty") == 0,
       "QBANK_V2_STATS structure_gate leaked SMILES: %s" % sg.get("structures_nonempty"))
    ck(bool(sg.get("policy")), "QBANK_V2_STATS structure_gate.policy missing")
    ck("low_confidence_rejected" in s, "QBANK_V2_STATS missing low_confidence_rejected counter")

# --- 8. language gate (region text is multilingual; flag must be present) ---
langs = set(r["language"] for r in qb)
ck("en" in langs, "no English rows")
ck("non-en" in langs, "translation rows lost their non-en flag (m03570 deleted data?)")

print("=== VERIFY QBANK V2 ===")
print("boundaries=%d files=%d perfect=%.4f crops=%d transcripts=%d bank=%d" % (
    len(bd), len(per), perfect / max(1, len(per)), len(crops), len(tx), len(qb)))
print("stem_source=%s" % dict(collections.Counter(r["stem_source"] for r in qb)))
print("answer_source=%s" % dict(collections.Counter(r["answer_source"] or "none" for r in qb)))
print("=== %d failure(s) === / %d checks" % (len(fail), n))
for f in fail:
    print(" -", f)
print("OVERALL=%s" % ("PASS" if not fail else "FAIL"))
sys.exit(1 if fail else 0)
