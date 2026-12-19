#!/usr/bin/env python
"""Build IB_PHYSICS_EXPLORER_V2.html — all-bitmap V2 exam browser (IB Physics).

Derived from the IB Chemistry project's build_explorer_v2.py (m08952/m09361
final form), simplified for a clean ibdocs-only corpus:

  * SmashingScience embedded-answer pages, iBLaurel pseudo rows, glued
    question+answer splits and ANSWER_PAGES relocation were repairs for
    artefacts of the chemistry corpus. The biology corpus starts clean
    (official ibdocs papers + markschemes only), so that machinery is removed;
    if a non-official source is ever added, port the relevant detector back.
  * Display rule kept: EVERY question renders its per-question crop PNG; the
    transcript text is a search/classification index only, never the DOM.
    MCQ (form == 'mcq_single') -> reveal-on-click letter answer.
    Everything else -> exact qnum-anchored markscheme block, else PDF link.
  * Answer-block coverage comes from STRUCTURED_ANSWER_BLOCKS.csv, produced by
    rebuild_structured_answer_blocks.py which READS THIS HTML (two-pass,
    QB_ALLOW_DRIFT=1 on pass 1) — same circular dependency as the chemistry
    pipeline, same escape valve (PLAYBOOK M9).

Assertions are structural invariants (uniqueness, crop existence, coverage);
the truth values live in data/v2full/*_STATS.json (断言即文档).
"""
from __future__ import annotations

import sys
import json
import csv
import re
import os
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify_v2 import parse_choices  # noqa: E402
from build_study_v2 import BITMAP_NOTE, display_stem  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)

DRIFT = os.environ.get("QB_ALLOW_DRIFT") == "1"

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
CLS = V2 / "V2_CLASSIFIED.csv"
TAX = V2 / "V2_TOPIC_TAXONOMY.csv"
STATS = V2 / "V2_CLASSIFY_STATS.json"
STRUCTURED_BLOCKS = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
TPL = ROOT / "ui" / "explorer_v2.template.html"
OUT = ROOT / "IB_PHYSICS_EXPLORER_V2.html"
B = chr(92)


def rd(p: Path) -> list[dict]:
    if not p.exists():
        return []
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def urlpath(p: str) -> str:
    return (p or "").replace(B, "/").replace("//", "/")


def pdf_file_url(p: str) -> str:
    """路径统一为相对项目根（洗白后形态）；旧的 file:/// 绝对 URL 也兼容。"""
    if not p:
        return ""
    s = p.replace(B, "/").replace("//", "/")
    # 历史产物里残留的 file:/// 绝对 URL → 剥掉盘符前缀，退回相对路径
    s = re.sub(r"^file:/+[A-Za-z]:/[^/]+/[^/]+/", "", s, flags=re.I)
    if re.match(r"^[A-Za-z]:/", s):
        # 仍是一条绝对路径：尽量剥到项目根之后
        s = re.sub(r"^.*?/Qbankphysics/", "", s, flags=re.I)
    return s


def fnum(s) -> float:
    try:
        return float(s)
    except (TypeError, ValueError):
        return 0.0


def live_stats(rows: list[list], base: dict) -> dict:
    """Recompute About-page distributions from the actually shipped rows."""
    s = dict(base)
    def dist(idx: int) -> dict:
        return dict(Counter(str(r[idx]) for r in rows if str(r[idx] or "")))
    s.update({
        "questions": len(rows),
        "form": dist(8),
        "cognitive": dist(9),
        "level": dist(7),
        "topic_decision": dist(28),
        "rule_confidence": dist(11),
        "quality": dist(42),
        "study_type": dist(39),
        "strand": dist(45),
        "paper": dist(6),
    })
    return s


def main() -> int:
    bank_all = rd(BANK)
    en = [r for r in bank_all if (r["language"] or "").strip() == "en"]
    cls = {r["qid"]: r for r in rd(CLS)}
    tax_rows = rd(TAX)
    base_stats = json.loads(STATS.read_text(encoding="utf-8")) if STATS.exists() else {}
    volumes = rd(DATA / "VOLUMES.csv")
    excl = rd(DATA / "EXCLUDED_NON_ENGLISH.csv")
    structured_rows = rd(STRUCTURED_BLOCKS)

    # ---- structural gates (truth values: data/v2full/*_STATS.json) ----
    assert len(en) > 0, "no EN rows in QBANK_V2.csv"
    assert {r["qid"] for r in en} == set(cls), "qid set mismatch bank vs V2_CLASSIFIED.csv"
    assert all(c.get("top1_code") for c in cls.values()), "L2 topics not computed"
    assert len(tax_rows) > 0, "empty taxonomy"

    sb_by_qid = {x["qid"]: x for x in structured_rows}
    assert len(sb_by_qid) == len(structured_rows), "structured answer qid not unique"
    for x in structured_rows:
        bp = urlpath(x["block_png"])
        assert not bp or (ROOT / bp).is_file(), "missing exact block PNG: %s" % bp

    v2a = {r["question_file"]: r["answer_file"] for r in volumes}
    tax = {t["code"]: {"title": t["title"], "desc": t.get("description", "")[:420]}
           for t in tax_rows}

    rows: list[list] = []
    n_crop = 0
    n_anscrop = 0
    n_pdf = 0
    n_mcq_text = 0
    n_nonmcq_bitmap = 0
    n_sb_bootstrap = 0
    n_structured_block = 0
    n_structured_pdf_only = 0
    n_structured_pdf_link = 0
    n_aform = Counter()
    for r in en:
        c = cls[r["qid"]]
        crop = urlpath(r["crop"])
        if crop and (ROOT / crop).is_file():
            n_crop += 1
        else:
            raise AssertionError("missing question crop for %s: %s" % (r["qid"], crop))

        f = r["file"]
        af = v2a.get(f, "")
        pdf = pdf_file_url(r["pdf"])
        if pdf:
            n_pdf += 1

        ans_field = r["answer"] or ""   # search index only

        ch, chsrc = parse_choices(r["stem"] or "", r["options"] or "")
        clean = display_stem(r["stem"] or "", chsrc)
        letter = (c["answer_letter"] or "").strip()
        ans_raw = (r["answer"] or "").strip()
        if c["form"] == "mcq_single":
            dmode = "mcq"
            if clean and clean != BITMAP_NOTE and len(clean) >= 12:
                dstem = clean
            else:
                dstem = "（本题文字层未解析出题干，请看下方本地 PDF 原件）"
            dopt = ch if ch else []
            dans = letter or (ans_raw if 0 < len(ans_raw) <= 40 else "")
            n_mcq_text += 1
        else:
            dmode = "bitmap"
            dstem = ""
            dopt = []
            dans = ""
            n_nonmcq_bitmap += 1

        anscrop = ""
        anscropnote = ""
        ansmode = ""
        anspdf = ""
        anspages: list[str] = []
        if dmode == "bitmap":
            sb = sb_by_qid.get(r["qid"])
            if sb is None:
                # bootstrap pass: newly segmented rows have no block row yet.
                # Only allowed under QB_ALLOW_DRIFT=1 (pass 1 of the two-pass
                # rebuild; pass 2 replaces it with the real block/pdf_only row).
                if not DRIFT:
                    raise AssertionError("structured answer row missing: %s" % r["qid"])
                n_sb_bootstrap += 1
                sb = {"decision": "pdf_only",
                      "note": "答案块待生成（新增卷首次入库 pass1）",
                      "answer_pdf_url": "", "block_png": ""}
            if sb["decision"] == "block":
                anscrop = urlpath(sb["block_png"])
                assert (ROOT / anscrop).is_file(), "missing exact block: %s" % anscrop
                anscropnote = sb.get("note") or "本题答案块 · 按题号锚点精裁"
                ansmode = "exact_block"
                n_structured_block += 1
            else:
                ansmode = "pdf_only"
                anscropnote = sb.get("note") or "未找到可精确定位的逐题答案块；请按题号在答案卷 PDF 中查阅"
                n_structured_pdf_only += 1
            anspdf = (sb.get("answer_pdf_url") or "").strip()
            if anspdf:
                n_structured_pdf_link += 1
            # bitmap rows never leak single-letter text answers into the index
            _a = ans_field.strip()
            _letters = "".join(ch for ch in _a.upper() if "A" <= ch <= "Z")
            if 1 <= len(_letters) <= 6 and all(ch in "ABCD" for ch in _letters):
                ans_field = ""
        if anscrop:
            n_anscrop += 1

        # answer-form facet derived from what the page can actually reveal
        if dans:
            aform = "mcq_letter"
        elif anscrop and ansmode == "exact_block":
            aform = "exact_block"
        elif anscrop:
            aform = "answer_bitmap"
        else:
            aform = "none"
        n_aform[aform] += 1

        rows.append([
            r["qid"],                                  # 0  id
            str(r["qnum"]),                            # 1  qnum
            r["source"],                               # 2  src
            r["session"],                              # 3  sess
            f,                                         # 4  file
            r["page_start"],                           # 5  page
            r["paper"],                                # 6  paper
            r["level"] or "unknown",                   # 7  level
            c["form"],                                 # 8  form
            c["cognitive"],                            # 9  cog
            aform,                                     # 10 atype (answer form)
            c["rule_confidence"],                      # 11 conf
            c["evidence"],                             # 12 ev
            int(fnum(r["marks"])),                     # 13 nmarks
            0,                                         # 14 nsub
            r["stem"] or "",                           # 15 q   (SEARCH INDEX ONLY)
            ans_field,                                 # 16 ans (SEARCH INDEX ONLY)
            r["answer_confidence"],                    # 17 pconf
            r["quality"],                              # 18 qflag
            af,                                        # 19 ansfile
            "",                                        # 20 volkey
            c["top1_code"],                            # 21 t1
            fnum(c["top1_score"]),                     # 22 t1s
            c["top2_code"],                            # 23 t2
            fnum(c["top2_score"]),                     # 24 t2s
            c["top3_code"],                            # 25 t3
            fnum(c["top3_score"]),                     # 26 t3s
            fnum(c["margin"]),                         # 27 margin
            c["topic_decision"],                       # 28 dec
            "",                                        # 29 rrcode (legacy slot)
            "",                                        # 30 rrsrc
            "",                                        # 31 rrreason
            "",                                        # 32 rrmodel
            "",                                        # 33 volansfile
            pdf,                                       # 34 pdf
            r["url"],                                  # 35 url
            crop,                                      # 36 crop (question bitmap)
            anscrop,                                   # 37 anscrop (answer bitmap)
            anscropnote,                               # 38 anscropnote
            c["study_type"],                           # 39 stype
            c["answer_letter"],                        # 40 ansL
            r["stem_source"],                          # 41 ssrc
            r["quality"],                              # 42 qual
            1 if (r["has_visual"] == "1" or r["structure_truth"] == "crop_bitmap") else 0,  # 43 hasvis
            c["top1_title"],                           # 44 top1t
            c["strand"],                               # 45 strand
            dmode,                                     # 46 dmode mcq|bitmap
            dstem,                                     # 47 dstem (index metadata)
            dopt,                                      # 48 dopt [[letter,text]..]
            dans,                                      # 49 dans letter/short answer
            [],                                        # 50 extraans (none in bio)
            ansmode,                                   # 51 ansmode ""|exact_block|pdf_only
            anspdf,                                    # 52 anspdf direct answer-PDF url
            anspages,                                  # 53 anspages []
        ])

    ids = [r[0] for r in rows]
    assert len(set(ids)) == len(ids), "duplicate qid in shipped rows"
    assert n_crop == len(rows), "question crop coverage < 100%% (%d/%d)" % (n_crop, len(rows))
    assert n_pdf == len(rows), "pdf coverage < 100%% (%d/%d)" % (n_pdf, len(rows))
    assert n_mcq_text + n_nonmcq_bitmap == len(rows), "display mode split mismatch"
    assert sum(n_aform.values()) == len(rows), "answer form split mismatch"
    assert all(("structured_answer_blocks/" in r[37]) for r in rows
               if r[46] == "bitmap" and r[37]), "bitmap row shows a non-exact answer image"
    assert all(r[51] in ("exact_block", "pdf_only") for r in rows
               if r[46] == "bitmap"), "bitmap row has an unexpected ansmode"

    cols = ["id", "qnum", "src", "sess", "file", "page", "paper", "level",
            "form", "cog", "atype", "conf", "ev", "nmarks", "nsub", "q",
            "ans", "pconf", "qflag", "ansfile", "volkey",
            "t1", "t1s", "t2", "t2s", "t3", "t3s", "margin", "dec",
            "rrcode", "rrsrc", "rrreason", "rrmodel",
            "volansfile", "pdf", "url",
            "crop", "anscrop", "anscropnote", "stype", "ansL", "ssrc",
            "qual", "hasvis", "top1t", "strand",
            "dmode", "dstem", "dopt", "dans", "extraans",
            "ansmode", "anspdf", "anspages"]

    facets = {}
    for name, idx in [("source", 2), ("session", 3), ("paper", 6),
                      ("level", 7), ("form", 8), ("cognitive", 9),
                      ("decision", 28), ("answer_type", 10)]:
        cnt = Counter(str(r[idx]) for r in rows)
        facets[name] = sorted([[k, v] for k, v in cnt.items() if k],
                              key=lambda x: (-x[1], x[0]))
    strand = Counter(str(r[45]) for r in rows if r[45])
    topcodes = Counter(str(r[21]) for r in rows if r[21])

    era_old = sum(1 for r in rows if r[3] and not re.search(r"202[5-9]", str(r[3])))
    n_marks_rows = sum(1 for r in rows if r[13])
    pipeline = {
        "pdf_resources": len(bank_all) and len(rd(DATA / "PDF_MANIFEST.csv")),
        "real_questions": len(bank_all),
        "en_questions": len(en),
        "kept_questions": len(rows),
        "answer_img": n_anscrop,
        "no_answer_img": len(rows) - n_anscrop,
        "mcq_text": n_mcq_text,
        "nonmcq_bitmap": n_nonmcq_bitmap,
        "structured_answer_blocks": n_structured_block,
        "structured_answer_pdf_only": n_structured_pdf_only,
        "structured_answer_pdf_links": n_structured_pdf_link,
        "era_old_pct": round(100.0 * era_old / max(1, len(rows)), 1),
    }
    meta = {
        "questions": len(rows),
        "paired": n_anscrop,
        "reranked": 0,
        "volume_answers": 0,
        "pdf_links": n_pdf,
        "taxonomy": len(tax),
        "volumes": len(volumes),
        "ocr_pending": 0,
        "excluded_files": len(excl),
        "excluded_rows": 0,
        "excluded_by_lang": dict(Counter(x["lang"] for x in excl)),
        "crop_ok": n_crop,
        "mcq_text": n_mcq_text,
        "nonmcq_bitmap": n_nonmcq_bitmap,
        "structured_answer_blocks": n_structured_block,
        "structured_answer_pdf_only": n_structured_pdf_only,
        "structured_answer_pdf_links": n_structured_pdf_link,
        "source": "data/v2full/QBANK_V2.csv (language=='en') + V2_CLASSIFIED.csv; "
                  "ibdocs-only corpus; exact answer blocks / PDF downgrade",
        "classifier": "classify_v2.py L0 rules + nomic-embed-text cosine top3 / 2025 syllabus",
    }

    payload = {
        "cols": cols,
        "rows": rows,
        "tax": tax,
        "facets": facets,
        "volansMap": {},
        "stats": live_stats(rows, base_stats),
        "strand": [[k, v] for k, v in strand.items() if k],
        "topcodes": [[k, v] for k, v in topcodes.most_common(40)],
        "ocr": [],
        "pipeline": pipeline,
        "meta": meta,
    }

    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    raw = (raw.replace("<", B + "u003c").replace(">", B + "u003e")
              .replace("&", B + "u0026")
              .replace(chr(0x2028), B + "u2028")
              .replace(chr(0x2029), B + "u2029"))
    tpl = TPL.read_text(encoding="utf-8")
    assert "__QBANK_DATA__" in tpl, "template placeholder missing"
    OUT.write_text(tpl.replace("__QBANK_DATA__", raw), encoding="utf-8")

    print("rows=%d crop_ok=%d anscrop=%d no_answer_img=%d"
          % (len(rows), n_crop, n_anscrop, len(rows) - n_anscrop))
    print("structured answers: exact_block=%d pdf_only=%d pdf_links=%d bootstrap=%d"
          % (n_structured_block, n_structured_pdf_only, n_structured_pdf_link,
             n_sb_bootstrap))
    print("display: mcq_text=%d nonmcq_bitmap=%d" % (n_mcq_text, n_nonmcq_bitmap))
    print("answer_form=%s" % dict(n_aform))
    print("pdf=%d taxonomy=%d volumes=%d excluded=%d"
          % (n_pdf, len(tax), len(volumes), len(excl)))
    print("out=%s %.2f MB" % (OUT.name, OUT.stat().st_size / 1024 / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


