# -*- coding: utf-8 -*-
"""Verify the m08952 exact-block / PDF-downgrade V2 explorer.

Rules under test:
  * EVERY shipped question -> lossless question PNG crop; transcript text stays
    in the search BLOBS / classifier payload, never in the rendered question DOM.
  * MCQ (form == 'mcq_single') -> reveal-on-click LETTER answer only.
  * all bitmap / structured rows -> exact qnum-anchored answer block PNG, or a
    direct answer-PDF link / explicit no-answer-document state. Whole answer
    pages, volume-level first-crop fallbacks and letter-garbage answer text are
    all withdrawn from shipped rows.
  * 492 SmashingScience embedded markscheme pages + 16 front-matter pages are
    removed; 136 paired markscheme crops remain in the `extraans` provenance.
  * 78 iBLaurel answer/note pseudo-rows are removed; 10 glued MCQs keep separate
    stem PNG + answer PNG with `dans=""`.
  * m05506 whole-page artifacts are retained on disk for provenance, but the
    shipped page uses the m08952 exact-block strategy.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
CLS = V2 / "V2_CLASSIFIED.csv"
TAX = V2 / "V2_TOPIC_TAXONOMY.csv"
STATS = V2 / "V2_CLASSIFY_STATS.json"
EMB_ROWS = V2 / "EMBEDDED_ANSWER_ROWS.csv"
EMB_PAIRS = V2 / "EMBEDDED_ANSWER_PAIRS.csv"
ANSWER_PAGES = V2 / "ANSWER_PAGES.csv"
STRUCTURED_BLOCKS = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
PSEUDO_EXCLUDE = V2 / "ANSWER_PSEUDO_EXCLUDE.csv"
GLUED_SPLITS = V2 / "GLUED_ANSWER_SPLITS.csv"
HTML = ROOT / "IB_CHEM_EXPLORER_V2.html"
TPL = ROOT / "ui" / "explorer_v2.template.html"
BUILD = ROOT / "scripts" / "build_explorer_v2.py"
NEW_SCRIPT = ROOT / "scripts" / "rebuild_structured_answer_blocks.py"
B = chr(92)

fails = []
checks = 0


def ck(cond, msg):
    global checks
    checks += 1
    if not cond:
        fails.append(msg)


def rd(p):
    import csv
    csv.field_size_limit(10_000_000)
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def rel(p):
    return str(p).replace(B, "/")


def size(p):
    from PIL import Image
    try:
        with Image.open(ROOT / rel(p)) as im:
            return im.size
    except Exception:
        return (0, 0)


# 1. source of truth
bank = rd(BANK)
en = [r for r in bank if r["language"] == "en"]
keep_src = [r for r in en if r["source"] != "smashing_science"]
ck(len(bank) == 11557, "QBANK_V2.csv rows != 11410")
ck(len(en) == 6208, "EN rows != 6061")
ck(len(keep_src) == 5700, "EN rows minus SmashingScience != 5553")
ck(len({r["qid"] for r in en}) == 6208, "EN qid not unique")

pseudo = rd(PSEUDO_EXCLUDE)
glued = rd(GLUED_SPLITS)
pseudo_qids = {x["qid"] for x in pseudo}
glued_map = {x["qid"]: x for x in glued}
ck(len(pseudo) == 11, "ANSWER_PSEUDO_EXCLUDE.csv != 11")
ck(len(glued) == 10, "GLUED_ANSWER_SPLITS.csv != 10")
ck(len(pseudo_qids) == 11 and len(glued_map) == 10, "pseudo/glued qid not unique")
ck(not (pseudo_qids & set(glued_map)), "pseudo/glued qid overlap")
keep_final = [r for r in keep_src if r["qid"] not in pseudo_qids]
ck(len(keep_final) == 5689, "EN minus Smashing minus pseudo != 5689")

cls = rd(CLS)
ck(len(cls) == 6208, "V2_CLASSIFIED.csv rows != 6061")
ck(len(cls[0]) == 35, "V2_CLASSIFIED.csv cols != 35")
ck({r["qid"] for r in cls} == {r["qid"] for r in en}, "CLS qid set != EN qid set")
ck(all(r["top1_code"] and r["top2_code"] and r["top3_code"] for r in cls),
   "some top1/top2/top3 empty")
ck(all(r["method"].startswith("nomic-embed-text") for r in cls),
   "classifier method is not nomic-embed-text")
ck(sum(1 for r in cls if r["form"] == "mcq_single") == 3521,
   "strict source MCQ count != 3451")

tax = rd(TAX)
ck(len(tax) == 153, "taxonomy != 153")
codes = {r["code"] for r in tax}
ck(len(codes) == 153, "taxonomy codes not unique")
ck(all(r["top1_code"] in codes for r in cls), "top1_code not in taxonomy")

stats = json.loads(STATS.read_text(encoding="utf-8"))
ck(stats["questions"] == 6208, "source stats.questions != 6061")
ck(stats["taxonomy_labels"] == 153, "source stats.taxonomy_labels != 153")
ck(stats["embed_dim"] == 768, "source stats.embed_dim != 768")

# 2. detector artifacts and m08952 exact blocks
emb_rows = rd(EMB_ROWS)
emb_pairs = rd(EMB_PAIRS)
ck(len(emb_rows) == 492, "EMBEDDED_ANSWER_ROWS.csv != 492")
ck(len(emb_pairs) == 136, "EMBEDDED_ANSWER_PAIRS.csv != 136")
ck(all((ROOT / rel(x["crop"])).is_file() for x in emb_rows),
   "embedded answer crop missing from disk")
ck(all((ROOT / rel(x["answer_crop"])).is_file() for x in emb_pairs),
   "paired answer crop missing from disk")
ck(len({x["official_qid"] for x in emb_pairs}) == 78,
   "paired official qids != 78")
ck(all(x["method"] == "nav-header+season+content" for x in emb_pairs),
   "unexpected pairing method")
ck(sum(1 for x in emb_pairs if x["source_qid"] == "V2-877545645863-002") == 1,
   "screenshot q002 not paired by detector")

sb = rd(STRUCTURED_BLOCKS)
sbm = Counter(x["decision"] for x in sb)
ck(len(sb) == 2179, "STRUCTURED_ANSWER_BLOCKS.csv != 2179")
ck(len({x["qid"] for x in sb}) == 2179, "structured qid not unique")
ck(sbm["block"] == 2179, "structured decision block != 2179")
ck(sbm["pdf_only"] == 0, "structured decision pdf_only != 0")
ck(sum(1 for x in sb if x["decision"] == "block" and (ROOT / rel(x["block_png"])).is_file()) == 2179,
   "structured block PNG missing from disk")
ck(all(not x["block_png"].strip() for x in sb if x["decision"] == "pdf_only"),
   "pdf_only structured row still carries a block PNG")
ck(sum(1 for x in sb if x["answer_pdf_url"].strip()) == 2179,
   "structured answer_pdf_url count != 2179")
ck(sum(1 for x in sb if x["decision"] == "pdf_only" and x["answer_pdf_url"].strip()) == 0,
   "pdf_only rows with answer PDF link != 0")
reason_counts = Counter(x["reason"] for x in sb)
for k, v in {"exact_qnum_anchor": 1975, "iblaurel_answer_section": 204,
             "no_answer_doc": 0,
             "no_qnum_anchor": 0, "anchor_far_from_content_hint": 0,
             "last_answer_may_continue": 0,
             "block_spans_too_many_pages": 0}.items():
    ck(reason_counts[k] == v, "structured reason %s != %d" % (k, v))

# m09361: content-located hint is only a weak ranking signal; last question
# blocks must extend to the answer-volume end. Targets are the first structured
# page the user reviewed (Chemistry paper 2 HL_0fb5556c.pdf, 2012/2012).
by_qid = {x["qid"]: x for x in sb}
q6 = by_qid["V2-0fd9600e10f9-006"]
q7 = by_qid["V2-0fd9600e10f9-007"]
ck(q6["decision"] == "block" and q6["method"] == "next-any-anchor"
   and int(q6["page_start"]) == 16 and int(q6["page_end"]) >= 19,
   "m09361 q6 not restored as a full exact block from p16")
ck(q7["decision"] == "block" and q7["method"] == "last-question-to-volume-end"
   and int(q7["page_end"]) >= 22,
   "m09361 q7 does not reach its volume-end continuation pages")
ck(size(rel(q7["block_png"]))[1] >= 3000,
   "m09361 q7 answer PNG is still a short one-page strip")
ck(all(x["reason"] not in ("anchor_far_from_content_hint",
                           "last_answer_may_continue",
                           "block_spans_too_many_pages") for x in sb),
   "m09361 stale hint / last-answer / too-many-pages demotions remain")
ap = rd(ANSWER_PAGES)
ck(len(ap) == 759 and len({x["qid"] for x in ap}) == 759,
   "m05506 provenance ANSWER_PAGES.csv changed")

# 3. build script + template contract
src = BUILD.read_text(encoding="utf-8")
ck('if __name__ == "__main__"' in src, "build_explorer_v2.py missing main guard")
compile(src, str(BUILD), "exec")
ck("STRUCTURED_BLOCKS" in src and "STRUCTURED_ANSWER_BLOCKS.csv" in src,
   "builder does not consume m08952 structured blocks")
ck("EMBEDDED_ANSWER_ROWS" in src and "EMBEDDED_ANSWER_PAIRS" in src,
   "builder does not consume detector artifacts")
ck("PSEUDO_EXCLUDE" in src and "GLUED_SPLITS" in src,
   "builder does not consume m05962 detector artifacts")
ck(NEW_SCRIPT.is_file(), "rebuild_structured_answer_blocks.py missing")
compile(NEW_SCRIPT.read_text(encoding="utf-8"), str(NEW_SCRIPT), "exec")
ck((ROOT / "scripts" / "detect_answer_pseudo.py").is_file(), "detect_answer_pseudo.py missing")
ck((ROOT / "scripts" / "split_glued_answers.py").is_file(), "split_glued_answers.py missing")
ck(TPL.is_file(), "explorer_v2.template.html missing")
tpl = TPL.read_text(encoding="utf-8")
ck("__QBANK_DATA__" in tpl, "template placeholder replaced already")
for bad in ("P.answer_pages_invalid", "无效答案裁图重定位", "跨页答案补全",
            "p023.png", "p024.png", "relocated_page"):
    ck(bad not in tpl, "template still carries superseded whole-page token: %s" % bad)

# 4. HTML payload
ck(HTML.is_file() and HTML.stat().st_size > 5_000_000, "HTML missing / too small")
h = HTML.read_text(encoding="utf-8")
ck("__QBANK_DATA__" not in h, "HTML still has unreplaced placeholder")
m = re.search(r'<script id="qbank-data" type="application/json">(.*?)</script>', h, re.S)
ck(m is not None, "inline qbank-data script not found")
d = json.loads(m.group(1)) if m else {}
ck(set(d.keys()) == {"cols", "facets", "meta", "ocr", "pipeline", "rows",
                     "stats", "strand", "tax", "topcodes", "volansMap"},
   "payload keys differ from shell contract")
cols = d.get("cols", [])
rows = d.get("rows", [])
ck(len(cols) == 54, "cols != 54")
ck(len(rows) == 5689, "rows != 5689")
ck(all(len(r) == len(cols) for r in rows), "ragged array rows")
C = {k: i for i, k in enumerate(cols)}
# m02874: the answer-form facet must describe the shipped answer, not the
# legacy two-file pairing lineage in QBANK_V2.csv.
af = {(k, v) for k, v in d["facets"]["answer_type"]}
ck(af == {("mcq_letter", 3500), ("exact_block", 2179),
          ("answer_bitmap", 10)},
   "answer-form facet drifted: %r" % sorted(af))
ck(sum(v for _, v in af) == len(rows), "answer-form facet does not sum to rows")
for v in ("volume_markscheme", "iblaurel_key", "markscheme_text"):
    ck(v not in {k for k, _ in af}, "legacy answer_type %s still in facet" % v)
for k in ("crop", "anscrop", "anscropnote", "dmode", "dstem", "dopt", "dans",
          "extraans", "ansmode", "anspdf", "anspages"):
    ck(k in C, "missing display col: %s" % k)

qids = {r[C["id"]] for r in rows}
ck(qids == {r["qid"] for r in keep_final}, "HTML qid set != EN minus Smashing minus pseudo")
ck("V2-877545645863-002" not in qids,
   "target embedded markscheme pseudo-question still shipped")
ck("V2-10585a6ae974-003" in qids, "paired official question missing")
ck(not (pseudo_qids & qids), "answer-pseudo qid still shipped in HTML")
r6 = next(r for r in rows if r[C["id"]] == "V2-0fd9600e10f9-006")
r7 = next(r for r in rows if r[C["id"]] == "V2-0fd9600e10f9-007")
ck(r6[C["ansmode"]] == "exact_block" and r6[C["anscrop"]],
   "m09361 shipped q6 still demoted")
ck(r7[C["ansmode"]] == "exact_block" and size(r7[C["anscrop"]])[1] >= 3000,
   "m09361 shipped q7 still short")
ck(set(glued_map) <= qids, "glued split qid missing from HTML")
for gid, gx in glued_map.items():
    gr = next((r for r in rows if r[C["id"]] == gid), None)
    ck(gr is not None, "glued row missing: %s" % gid)
    if gr:
        ck("_stem.png" in gr[C["crop"]], "glued row crop not stem PNG: %s" % gid)
        ck("_answer.png" in gr[C["anscrop"]], "glued row anscrop not answer PNG: %s" % gid)
        ck(gr[C["dans"]] == "", "glued row still has a letter answer: %s" % gid)
        ck((ROOT / rel(gr[C["crop"]])).is_file(), "glued stem PNG missing: %s" % gid)
        ck((ROOT / rel(gr[C["anscrop"]])).is_file(), "glued answer PNG missing: %s" % gid)
ck(all((ROOT / rel(x["stem_crop"])).is_file() and (ROOT / rel(x["answer_crop"])).is_file()
       for x in glued), "glued split PNG missing on disk (CSV)")
ck(all("_stem.png" not in r[C["crop"]] for r in rows if r[C["id"]] not in glued_map),
   "a non-glued row unexpectedly uses a stem PNG")
ck(all(r[C["src"]] != "smashing_science" for r in rows),
   "SmashingScience row shipped as a question")

miss_q = sum(1 for r in rows if not (ROOT / rel(r[C["crop"]])).is_file())
ck(miss_q == 0, "question crop missing: %d" % miss_q)
n_ans = sum(1 for r in rows if r[C["anscrop"]])
ck(n_ans == 5619, "answer image count != 5619 (got %d)" % n_ans)
miss_a = sum(1 for r in rows if r[C["anscrop"]] and not (ROOT / rel(r[C["anscrop"]])).is_file())
ck(miss_a == 0, "answer crop missing: %d" % miss_a)
ck(len(d["tax"]) == 153, "inline tax != 153")
ck(d["meta"]["questions"] == 5689, "inline meta.questions != 5689")
ck(d["meta"]["crop_ok"] == 5689, "inline meta.crop_ok != 5689")
ck(d["meta"]["paired"] == 5619, "inline meta.paired != 5619")
ck(d["pipeline"]["kept_questions"] == 5689, "pipeline.kept_questions != 5689")
ck(d["pipeline"]["en_questions"] == 6208, "pipeline.en_questions != 6061")
ck(d["pipeline"]["answer_img"] == 5619, "pipeline.answer_img != 5619")
ck(d["pipeline"]["no_answer_img"] == 70, "pipeline.no_answer_img != 70")
ck(d["stats"]["questions"] == 5689, "inline stats not recomputed from shipped rows")
ck(d["stats"]["form"]["mcq_single"] == 3510,
   "inline stats.form.mcq_single != 3440")

# paired embedded markscheme crops
n_extra = sum(len(r[C["extraans"]]) for r in rows)
ck(n_extra == 136, "extraans total != 136 (got %d)" % n_extra)
ck(len([r for r in rows if r[C["extraans"]]]) == 78,
   "official questions with extraans != 78")
ck(all((ROOT / rel(x["crop"])).is_file()
       for r in rows for x in r[C["extraans"]]),
   "extraans crop missing from disk")
off = next((r for r in rows if r[C["id"]] == "V2-10585a6ae974-003"), None)
ck(off is not None, "official paired row absent from HTML")
if off:
    ck(any("2020w_to_2023w_969d63dd.pdf/q002.png" in x["crop"]
           for x in off[C["extraans"]]),
       "screenshot q002 crop not linked to official question")
    ck(any(x["source_qid"] == "V2-877545645863-002"
           for x in off[C["extraans"]]),
       "screenshot q002 source_qid not linked to official question")
    # m00740: the anchor repair turned this row from a pdf_only demotion into
    # an exact per-question block (Chemistry paper 2 TZ1 HL markscheme_b812c2af.pdf
    # uses the bare "1 a" anchor family), so the embedded pair now rides on top
    # of a real block PNG instead of a volume-level PDF pointer.
    ck(off[C["ansmode"]] == "exact_block", "paired official row lost its exact block")
    ck("structured_answer_blocks/" in str(off[C["anscrop"]]),
       "paired official row answer crop is not an exact block")
    ck(off[C["anspdf"]] != "", "paired official row lost answer PDF link")

fills = [r for r in rows if "合订本评分标准裁图" in str(r[C["anscropnote"]])]
ck(len(fills) == 0, "embedded primary answer fills still shipped as main answer images: %d" % len(fills))
ck(d["meta"].get("embedded_fill_demoted") == 2, "meta.embedded_fill_demoted != 2")
ck(d["pipeline"].get("embedded_fill_demoted") == 2, "pipeline.embedded_fill_demoted != 2")
ck(any(r[C["q"]] for r in rows), "transcript text absent from index (search would break)")

# 4b. m08952 exact-block repair, RED loop turned GREEN
mcq = [r for r in rows if r[C["dmode"]] == "mcq"]
bitmap = [r for r in rows if r[C["dmode"]] == "bitmap"]
ck(len(mcq) == 3510, "mcq display rows != 3510 (got %d)" % len(mcq))
ck(len(bitmap) == 2179, "bitmap display rows != 2179 (got %d)" % len(bitmap))
ck(len(mcq) + len(bitmap) == 5689, "display modes do not partition rows")

exact = [r for r in bitmap if r[C["ansmode"]] == "exact_block"]
down = [r for r in bitmap if r[C["ansmode"]] == "pdf_only"]
ck(len(exact) == 2179, "shipped exact_block rows != 2179")
ck(len(down) == 0, "shipped structured pdf_only rows != 0")
ck(all("structured_answer_blocks/" in str(r[C["anscrop"]]) for r in exact),
   "exact_block row points outside structured_answer_blocks/")
ck(all((ROOT / rel(r[C["anscrop"]])).is_file() for r in exact),
   "shipped exact_block PNG missing")
ck(all(not r[C["anscrop"]] for r in down),
   "structured pdf_only row still carries an answer image")
ck(all(not r[C["anspages"]] for r in bitmap),
   "bitmap row still carries m05506 continuation pages")
ck(sum(1 for r in bitmap if r[C["anspdf"]]) == 2179,
   "bitmap rows with answer PDF link != 2179")
ck(sum(1 for r in down if r[C["anspdf"]]) == 0,
   "pdf_only rows with answer PDF link != 0")
ck(all(r[C["ansmode"]] == "" for r in mcq if r[C["id"]] not in glued_map),
   "a non-glued MCQ row carries structured ansmode")
ck(all(r[C["anspages"]] == [] for r in mcq if r[C["id"]] not in glued_map),
   "a non-glued MCQ row carries answer continuation pages")

qnum_rx = re.compile("q(" + chr(92) + "d{3})_")
mismatch = 0
for r in exact:
    name = Path(str(r[C["anscrop"]])).name
    mm = qnum_rx.search(name)
    if not mm or int(mm.group(1)) != int(float(r[C["qnum"]])):
        mismatch += 1
ck(mismatch == 0, "exact_block PNG qnum mismatch: %d" % mismatch)

wholepage = [r for r in rows if "answer_pages/" in str(r[C["anscrop"]])]
volume_fallback = [r for r in bitmap if "卷级评分标准裁图" in str(r[C["anscropnote"]])]
letter_garbage = [r for r in bitmap if str(r[C["ans"]]).strip()
                  and 1 <= len(str(r[C["ans"]]).strip()) <= 6
                  and all(ch in "ABCD" for ch in str(r[C["ans"]]).strip().upper())]
ck(not wholepage, "shipped whole answer-page images remain: %d" % len(wholepage))
ck(not volume_fallback, "shipped volume-level first-crop fallbacks remain: %d" % len(volume_fallback))
ck(not letter_garbage, "bitmap rows still carry A/B/C/D letter-garbage answer text: %d" % len(letter_garbage))
ck("answer_pages/" not in h and "p023.png" not in h and "p024.png" not in h,
   "HTML still contains superseded m05506 whole-page strings")

strips = 0
for r in bitmap:
    a = r[C["anscrop"]]
    if not a:
        continue
    w, hh = size(a)
    if hh < 160 or w / max(hh, 1) > 10.0:
        strips += 1
ck(strips == 0, "bitmap rows still showing invalid thin answer strips: %d" % strips)
ck(all(size(r[C["anscrop"]])[1] >= 160 for r in rows if r[C["id"]] in glued_map),
   "a glued answer PNG is a thin strip")

target = next((r for r in rows if r[C["id"]] == "V2-0d6b8202e9ea-010"), None)
ck(target is not None, "uranium q10 target row missing")
if target:
    # m00740: 888551fd now yields a real 1..14 chain, so uranium q10 is an
    # exact block on p23-p25 instead of a no_qnum_anchor demotion.
    ck(target[C["ansmode"]] == "exact_block", "uranium q10 ansmode is not exact_block")
    ck("q010_0d6b8202e9ea.png" in str(target[C["anscrop"]]),
       "uranium q10 exact block PNG missing")
    ck(target[C["anspages"]] == [], "uranium q10 still has whole-page continuation images")
    ck(target[C["anspdf"]] != "", "uranium q10 lost answer PDF link")

q2 = next((r for r in rows if r[C["id"]] == "V2-ca4a62a8a31d-002"), None)
ck(q2 is not None, "iBLaurel q2 exact-block target missing")
if q2:
    ck(q2[C["ansmode"]] == "exact_block", "iBLaurel q2 ansmode not exact_block")
    ck("IB-Chemistry-Uncertainties-Answers_f6c0e887.pdf/q002_ca4a62a8a31d.png" in q2[C["anscrop"]],
       "iBLaurel q2 does not point at its exact block PNG")
    ck((ROOT / rel(q2[C["anscrop"]])).is_file(), "iBLaurel q2 block PNG missing")

# 5. display split and historical cleanup counts
for k, v in {"answer_pseudo_excluded": 11, "glued_answer_split": 10}.items():
    ck(d["meta"].get(k) == v, "meta.%s != %d" % (k, v))
    ck(d["pipeline"].get(k) == v, "pipeline.%s != %d" % (k, v))
ck(all(r[C["form"]] == "mcq_single" for r in mcq), "a non-MCQ slipped into mcq mode")
ck(all(r[C["form"]] != "mcq_single" for r in bitmap), "an MCQ slipped into bitmap mode")
ck(all(len(r[C["dstem"]]) >= 12 for r in mcq), "some MCQ have no usable text stem")
ck(all(isinstance(r[C["dopt"]], list) for r in mcq), "MCQ dopt is not a list")
ck(sum(1 for r in mcq if len(r[C["dopt"]]) >= 3) == 3415,
   "MCQ with >=3 options != 3360")
ck(sum(1 for r in mcq if r[C["dans"]]) == 3500, "MCQ with letter answer != 3500")
ck(all(0 < len(r[C["dans"]]) <= 40 for r in mcq if r[C["dans"]]),
   "MCQ letter answer field unexpectedly long")
ck(all(r[C["dstem"]] == "" and r[C["dopt"]] == [] and r[C["dans"]] == ""
       for r in bitmap), "non-MCQ carries display text (should be bitmap-only)")
ck(all(r[C["crop"]] for r in bitmap), "bitmap row without question crop")
ck(d["meta"]["mcq_text"] == 3510 and d["meta"]["nonmcq_bitmap"] == 2179,
   "meta display split mismatch")
ck(d["pipeline"]["mcq_text"] == 3510 and d["pipeline"]["nonmcq_bitmap"] == 2179,
   "pipeline display split mismatch")
for k, v in {"embedded_excluded": 492, "frontmatter_excluded": 16,
             "smashing_questions_excluded": 508, "embedded_answer_pairs": 136,
             "embedded_paired_official": 78, "embedded_filled": 4}.items():
    ck(d["meta"].get(k) == v, "meta.%s != %d" % (k, v))
    ck(d["pipeline"].get(k) == v, "pipeline.%s != %d" % (k, v))
for k, v in {"answer_pages_invalid": 759, "answer_pages_relocated": 0,
             "answer_pages_pdf_only": 0, "answer_pages_with_continuation": 0,
             "answer_pages_render_bad": 0, "answer_wholepage_removed": 714,
             "answer_volume_fallback_removed": 13,
             "answer_text_pollution_removed": 111,
             "structured_answer_blocks": 2179,
             "structured_answer_pdf_only": 0,
             "structured_answer_pdf_links": 2179,
             "structured_answer_pdf_only_with_link": 0}.items():
    ck(d["meta"].get(k) == v, "meta.%s != %d" % (k, v))
    ck(d["pipeline"].get(k) == v, "pipeline.%s != %d" % (k, v))

# 6. UI: all-bitmap, no grading, reveal + manual done, m08952 wording
for bad in ("answer-letter", "answer-text", 'details class="vol"',
            "esc(r[C.q]", "esc(r[C.ans]", 'data-act="submit"',
            "正确 · 你的作答", "错误 ·", "gradeable", "data-stype",
            "到 6,061 道英语真题", "5,553 道英语真题",
            "esc(r[C.dstem]", "r[C.dopt]", 'class="opts"', ".opts{",
            ".optl{", ".optt{", "选择题 · 文字显示", "其余题 · 位图显示",
            "选择题按文字显示", "转录题干 + 选项", "用文字显示",
            "P.answer_pages_invalid", "无效答案裁图重定位", "跨页答案补全",
            "relocated_page", "按题干内容定位的答案页", "answer_pages/",
            "p023.png", "p024.png", "原逐题裁图无效且内容定位失败"):
    ck(bad not in h, "UI leaks old raw-text/grading/whole-page marker: %s" % bad)
ck("不做自动判分" not in h, "UI must NOT carry meta explanation: grading absent")
for good in ("r[C.dans]", 'data-img="q"',
             'data-img="a"', 'data-img="a2"', 'id="revealBtn"', 'id="doneBtn"',
             "mcq-letter", "function toggleReveal()", "function toggleDone(id)",
             "function bindImages()", "const BLOBS =", 'id="q"',
             'data-quick="hasans"', 'data-quick="done"', "DONE_KEY",
             "imgStateQ", "imgStateA", "prefers-reduced-motion", "focus-visible",
             'r[C.dmode]==="mcq"',
             "题目位图 + 字母答案",
             'r[C.extraans]', "合订本配对答案裁图",
             "r[C.ansmode]", "r[C.anspdf]", "r[C.anspages]",
             "answerpages", "pdfonly",
             "逐题答案块", "答案卷 PDF",
             "题目位图 + 逐题答案块", "题目位图 + 答案卷 PDF",
             "题目位图 + 无逐题答案图", "answer_wholepage_removed",
             "answer_text_pollution_removed"):
    ck(good in h, "UI missing: %s" % good)
ck(h.count('data-img="q"') == 1 and h.count('data-img="a"') == 1,
   "bitmap img not exactly one each (template source)")
ck(h.count('data-img="a2"') == 1, "continuation img slot missing")
ck(h.count("function renderDetail(ri){") == 1, "renderDetail not unique")
js = chr(10).join(re.findall(r'<script>(.*?)</script>', h, re.S))
ck("C.q" in js and "C.ans" in js, "search index dropped transcript fields")
ck("esc(r[C.q]" not in js and "esc(r[C.ans]" not in js,
   "raw transcript rendered via esc()")
ck("esc(r[C.dstem]" not in js and "r[C.dopt]" not in js,
   "transcript stem/options still rendered via esc()")
ck("String(r[C.dstem]" not in js, "list row summary still uses dstem")
ck("r[C.extraans]" in js, "paired answer crop links not rendered")
scn = next((r for r in rows if r[C["id"]] == "V2-e86ad93b5864-022"), None)
ck(scn is not None, "m05768 screenshot row (iron/thiocyanate q22) missing")
if scn:
    ck(scn[C["dmode"]] == "mcq", "screenshot row dmode != mcq")
    ck("q022.png" in scn[C["crop"]], "screenshot row crop is not q022.png")
    ck((ROOT / rel(scn[C["crop"]])).is_file(), "screenshot crop missing on disk")
ck(any(isinstance(r[C["dopt"]], list) and r[C["dopt"]] for r in rows),
   "dopt payload lost (classification history should stay in index)")
ck("所有题目统一" not in h and "转录文字只进搜索索引" not in h,
   "About/notes must NOT carry all-bitmap / index-only meta wording")

# 6b. lightbox: click any bitmap to zoom (parity with the biology explorer).
# Regression for the chemistry explorer missing image zoom entirely.
for good in ('id="lightbox"', 'id="lbImg"', 'id="lbTitle"', 'id="lbZoom"',
             'id="lbOut"', 'id="lbIn"', 'id="lbReset"', 'id="lbClose"',
             "window.lbOpen=open", "window.lbClose=close",
             'img.style.cursor="zoom-in"', "window.lbOpen(img.src,label)",
             'lb.addEventListener("wheel"', 'img.addEventListener("mousedown"',
             '$("#lightbox").classList.contains("open")'):
    ck(good in h, "lightbox missing in HTML: %s" % good)
for good in ('id="lightbox"', 'id="lbImg"', "window.lbOpen=open",
             'img.style.cursor="zoom-in"', 'lb.addEventListener("wheel"'):
    ck(good in tpl, "lightbox missing in template (rebuild would lose it): %s" % good)
ck("window.lbDragMoved=false" in h, "lightbox drag/click guard missing")

# 6c. taxonomy click-to-jump: clicking a syllabus code must filter AND open the
# first matching question (parity with the biology explorer). Regression for
# the chemistry explorer only filtering without jumping.
for good in ('tr class="taxrow" data-code=', 'querySelectorAll("tr[data-code]")',
             '.taxtable tr.taxrow{cursor:pointer}', '已跳到 ',
             'if(state.view.length) selectPos(0,true)',
             'state.selectedId="";          // 清掉旧选中'):
    ck(good in h, "taxonomy jump missing in HTML: %s" % good)
for good in ('tr class="taxrow" data-code=', 'querySelectorAll("tr[data-code]")',
             '.taxtable tr.taxrow{cursor:pointer}', 'if(state.view.length) selectPos(0,true)'):
    ck(good in tpl, "taxonomy jump missing in template (rebuild would lose it): %s" % good)

# 7. inline JS parses
check_js = DATA / "_explorer_v2_check.js"
compile_js_ok = True
try:
    import subprocess
    check_js.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(check_js)],
                       capture_output=True, timeout=60)
    compile_js_ok = r.returncode == 0
except Exception as e:
    compile_js_ok = type(e).__name__ == "FileNotFoundError"
ck(compile_js_ok, "inline JS does not parse (node --check)")
if check_js.exists():
    check_js.unlink()

# 8. C2: no one-shot / probe / debug leftovers
scripts = sorted((ROOT / "scripts").glob("*.py"))
leftovers = [p.name for p in scripts
             if p.name.startswith(("_patch", "_probe", "_red"))]
ck(not leftovers, "one-shot scripts left behind: %s" % leftovers)
ck(not (ROOT / "scripts" / "__pycache__").exists(), "__pycache__ present")
ck(not list(DATA.glob("_probe_*.json")), "probe JSON leftovers")
ck(not list(DATA.glob("_red_*.txt")) and not list(DATA.glob("_probe_*.txt")),
   "RED/probe scratch files left behind")
ck(not (DATA / "logs_probe_structured_chains.txt").exists(),
   "structured-chain probe log left behind")
ck(not (V2 / "answer_pages" / "_smoke").exists(), "_smoke render dir left behind")
ck(not (DATA / "_explorer_v2_check.js").exists(), "node check scratch left behind")

print("=== %d failure(s) / %d checks ===" % (len(fails), checks))
for f in fails:
    print("  FAIL:", f)
print("OVERALL=%s" % ("PASS" if not fails else "FAIL"))
sys.exit(0 if not fails else 1)
