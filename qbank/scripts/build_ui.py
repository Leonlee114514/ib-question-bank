#!/usr/bin/env python3
"""Build a self-contained local web UI for the IB Chemistry question bank.

Reads the delivered CSV/JSON artifacts in qbank/data and writes a single
IB_CHEM_EXPLORER.html that works from file:// with zero dependencies and zero
network access. Regenerate after any upstream pipeline rerun.

    .venv/Scripts/python.exe scripts/build_ui.py
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
UI = ROOT / "ui"
OUT = ROOT / "IB_CHEM_EXPLORER.html"
TEMPLATE = UI / "index.template.html"

# pdftotext maps some LaTeX symbol fonts into the Unicode private-use area.
# These are typographic glyphs, not content; normalise them for display only.
# chr() keeps the source free of ambiguous backslash-u escapes.
PUA = re.compile("[" + chr(0xE000) + "-" + chr(0xF8FF) + "]")
FIX = {
    chr(0xFFFD): chr(0x00B7),   # replacement char -> placeholder dot
    chr(0xF067): chr(0x00B7),
    chr(0xF0B4): chr(0x00D7),   # multiply
    chr(0xF0AD): chr(0x2013),   # en dash
    chr(0xF0D7): chr(0x2212),   # minus sign
}
DOT = chr(0x00B7)
# pdftotext emits long runs of U+FFFD / PUA glyphs (plus \x08 backspaces)
# for embedded images and ruled answer spaces. One old Paper 3 row carries
# 876 replacement chars. Collapse C0 controls and dot runs for display.
DROP_CTRL = {c: None for c in list(range(0, 9)) + [11] + list(range(14, 32)) + [127]}
DOT_RUN = re.compile(re.escape(DOT) + r"{2,}")

# ibdocs.re stores the official multilingual versions of the SAME exam paper
# side by side in one folder. The language token appears in BOTH the filename
# and the contentUrl; filename and URL agree on all 314 foreign files.
LANG_PATTERNS = [
    ("es", r"spanish|\besp\b|\(spa\)|\[spa\]|_sp_|espanol|espa\u00f1ol"),
    ("fr", r"french|\bfra\b|\(fr\)|\[fr\]|francais|fran\u00e7ais"),
    ("de", r"german|deutsch|\(ger\)|\[ger\]|\bdeu\b"),
]


def lang_of(s: str) -> str:
    x = unquote(str(s)).lower()
    for lg, pat in LANG_PATTERNS:
        if re.search(pat, x):
            return lg
    return ""


def strip_lang(s: str) -> str:
    x = unquote(str(s))
    for _lg, pat in LANG_PATTERNS:
        x = re.sub(pat, " ", x, flags=re.I)
    return x


def clean(s: str | None) -> str:
    if not s:
        return ""
    s = (s.replace("\r\n", "\n").replace("\r", "\n")
          .replace(chr(0x0C), "\n"))
    s = s.translate(DROP_CTRL)
    for k, v in FIX.items():
        s = s.replace(k, v)
    s = PUA.sub(DOT, s)
    return DOT_RUN.sub(DOT, s)


def read(name: str) -> list[dict]:
    p = DATA / name
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def fnum(v: str | None) -> float:
    try:
        return float(v or 0)
    except ValueError:
        return 0.0


def lcp(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--include-non-english", action="store_true",
                    help="keep Spanish/French/German translations (default: drop them)")
    a = ap.parse_args()

    types_all = read("QUESTION_TYPES_ALL.csv")
    topics_all = read("QUESTION_TOPICS_ALL.csv")
    pairs_all = read("PAIRS.csv")
    rerank = read("TOPIC_RERANK.csv")
    volans_all = read("VOLUME_ANSWERS.csv")
    volumes_all = read("VOLUMES.csv")
    manifest = read("PDF_MANIFEST.csv")
    taxonomy = read("TOPIC_TAXONOMY_ALL.csv")
    ocr_all = read("OCR_REQUIRED.csv")
    questions_all = read("QUESTIONS.csv")
    stats_all = json.loads((DATA / "CLASSIFY_STATS_ALL.json").read_text(encoding="utf-8"))

    # Language gate. ibdocs.re keeps the official es/fr/de translations of the
    # SAME exam alongside the English master in one folder; they are duplicates
    # by content, not new items. Drop them from the browsing UI by default.
    lang = {r["filename"]: lang_of(r["filename"]) for r in manifest}
    non_en = {f for f, lg in lang.items() if lg}
    excluded = []
    if not a.include_non_english:
        for f in sorted(non_en):
            r = next((x for x in manifest if x["filename"] == f), {})
            n_q = sum(1 for x in types_all if x["question_file"] == f)
            excluded.append({
                "filename": f, "lang": lang[f], "source": r.get("source", ""),
                "url": r.get("url", ""), "question_rows": n_q,
                "note": "official translation of the English paper in the same exam folder",
            })
        ex_rows = []
        for x in excluded:
            ex_rows.append([x["filename"], x["lang"], x["source"], x["url"],
                            x["question_rows"], x["note"]])
        with (DATA / "EXCLUDED_NON_ENGLISH.csv").open(
                "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["filename", "lang", "source", "url", "question_rows", "note"])
            for row in ex_rows:
                guarded = [("'" + c) if isinstance(c, str) and c[:1] in "=+-@"
                           else c for c in row]
                w.writerow(guarded)

    def keep_t(row):
        return a.include_non_english or row["question_file"] not in non_en

    types = [r for r in types_all if keep_t(r)]
    kept_type_ids = {r["pair_id"] for r in types}
    topics = [r for r in topics_all
              if a.include_non_english or r["pair_id"] in kept_type_ids]
    pairs = [r for r in pairs_all if a.include_non_english
             or r["question_file"] not in non_en]
    volans = [r for r in volans_all if a.include_non_english
              or r["question_file"] not in non_en]
    volumes = [r for r in volumes_all if a.include_non_english
               or r["question_file"] not in non_en]
    ocr = [r for r in ocr_all if a.include_non_english
           or r["filename"] not in non_en]
    # TOPIC_RERANK.csv uses the P###### key space (same as PAIRS.csv), so keep
    # only reranks whose paired question survived the language gate.
    kept_pair_ids = {p["pair_id"] for p in pairs}
    rerank = [r for r in rerank
              if a.include_non_english or r["pair_id"] in kept_pair_ids]

    topic_by_id = {r["pair_id"]: r for r in topics}
    rerank_by_pair = {r["pair_id"]: r for r in rerank}

    # PAIRS.csv was built from QUESTIONS.csv; the *_ALL.csv ids are a separate
    # A##### key space (QUESTIONS.csv 1-based row numbers). Join by content.
    # Upstream text_to_questions split a few questions into a stem row plus a
    # "References: / SDBS" tail row with the SAME (file, qnum); a naive
    # (file, qnum) fallback mis-attaches the answer to those tails and to an
    # unrelated Paper 2 sub-item. Resolve 1:1 by longest common prefix inside
    # each (file, qnum) group: each PAIRS row -> exactly one ALL row.
    all_text = [clean(t.get("question_text", "")) for t in types]
    idx_by_fq: dict[tuple, list[int]] = {}
    for i, t in enumerate(types):
        idx_by_fq.setdefault((t["question_file"], t["qnum"]), []).append(i)

    answer_by_idx: dict[int, dict] = {}
    method_by_idx: dict[int, str] = {}
    for p in pairs:
        ptxt = clean(p.get("question_text", ""))
        cands = idx_by_fq.get((p["question_file"], p["qnum"]), [])
        if not cands:
            continue
        best = max(cands, key=lambda i: lcp(ptxt, all_text[i]))
        if best in answer_by_idx:          # 1:1 guard (never fires on this data)
            continue
        answer_by_idx[best] = p
        method_by_idx[best] = ("exact" if all_text[best][:160] == ptxt[:160]
                               else "lcp")
    assert len(answer_by_idx) == len(pairs), (
        "pair join mismatch: matched %d of %d" % (len(answer_by_idx), len(pairs)))

    vol_by_file: dict[str, dict] = {}
    for r in volans:
        vol_by_file.setdefault(r["question_file"], r)
    # Store volume-level markschemes once (227) instead of repeating multi-KB
    # text on every question row that shares a paper.
    volans_map: dict[str, dict] = {}
    for k, r in vol_by_file.items():
        volans_map[k] = {
            "af": clean(r.get("answer_file", "")),
            "doc": r.get("answer_doc_type", ""),
            "qnums": r.get("answer_qnums", ""),
            "n": r.get("answer_qnum_count", ""),
            "text": clean(r.get("answer_full_text", "")),
        }
    volume_by_file: dict[str, dict] = {}
    for r in volumes:
        volume_by_file.setdefault(r["question_file"], r)

    # PDF_MANIFEST.csv filenames are unique across the whole bundle.
    pdf_by_file = {r["filename"]: r for r in manifest}

    tax = {
        r["code"]: {"title": clean(r["title"]),
                    "desc": clean(r["description"])[:420]}
        for r in taxonomy
    }

    joined_exact = joined_lcp = reranked = with_answer = with_volans = pdf_link = 0
    pua_seen: Counter = Counter()

    rows: list[list] = []
    for ri, t in enumerate(types):
        pid = t["pair_id"]
        tp = topic_by_id.get(pid, {})
        qfile = t["question_file"]
        qtext = clean(t.get("question_text", ""))
        for ch in t.get("question_text", ""):
            if ch in FIX or PUA.match(ch):
                pua_seen[ch] += 1

        p = answer_by_idx.get(ri)
        how = method_by_idx.get(ri, "")
        if p:
            if how == "exact":
                joined_exact += 1
            else:
                joined_lcp += 1
            with_answer += 1

        rr = rerank_by_pair.get(p["pair_id"], {}) if p else {}
        if rr:
            reranked += 1

        va = vol_by_file.get(qfile, {})
        if va:
            with_volans += 1
        vol = volume_by_file.get(qfile, {})

        m = pdf_by_file.get(qfile, {})
        src = clean(tp.get("source") or (p or {}).get("source") or m.get("source", ""))
        local = ""
        if m:
            local = "data/pdfs/%s/%s" % (m["source"], qfile)
            pdf_link += 1

        ans = clean((p or {}).get("answer_text", ""))
        rows.append([
            pid,                                              # 0 id
            t["qnum"],                                        # 1 qnum
            src,                                              # 2 source
            clean(t["session"] or tp.get("session", "")),     # 3 session
            qfile,                                            # 4 file
            clean(t.get("page", "") or (p or {}).get("question_page", "")),  # 5 page
            t.get("paper", ""),                              # 6 paper
            t.get("level", ""),                              # 7 level
            t.get("form", ""),                               # 8 form
            t.get("cognitive", ""),                          # 9 cognitive
            (p or {}).get("answer_type", "none"),            # 10 answer_type
            t.get("rule_confidence", ""),                    # 11 rule_conf
            clean(t.get("evidence", "")),                    # 12 evidence
            t.get("n_marks", "0"),                           # 13 n_marks
            t.get("n_subparts", "0"),                        # 14 n_subparts
            qtext,                                           # 15 question
            ans,                                             # 16 answer
            (p or {}).get("confidence", ""),                 # 17 pair_conf
            (p or {}).get("quality_flag", ""),               # 18 quality_flag
            clean((p or {}).get("answer_file", "")),         # 19 answer_file
            (p or {}).get("volume_key", "") or vol.get("volume_key", ""),  # 20 volume_key
            tp.get("top1_code", ""),                        # 21 top1
            fnum(tp.get("top1_score")),                     # 22 top1_score
            tp.get("top2_code", ""),                        # 23 top2
            fnum(tp.get("top2_score")),                     # 24 top2_score
            tp.get("top3_code", ""),                        # 25 top3
            fnum(tp.get("top3_score")),                     # 26 top3_score
            fnum(tp.get("margin")),                         # 27 margin
            tp.get("decision", ""),                         # 28 decision
            clean(rr.get("final_code", "")),                # 29 rerank_code
            rr.get("final_source", ""),                     # 30 rerank_source
            clean(rr.get("reason", ""))[:600],              # 31 rerank_reason
            (rr.get("model", "") or "qwen3:8b") if rr else "",  # 32 rerank_model
            clean(va.get("answer_file", "")),               # 33 volume_answer_file
            local,                                          # 34 local pdf
            clean(m.get("url", "")),                        # 35 remote url
        ])

    cols = ["id", "qnum", "src", "sess", "file", "page", "paper", "level",
            "form", "cog", "atype", "conf", "ev", "nmarks", "nsub", "q",
            "ans", "pconf", "qflag", "ansfile", "volkey",
            "t1", "t1s", "t2", "t2s", "t3", "t3s", "margin", "dec",
            "rrcode", "rrsrc", "rrreason", "rrmodel",
            "volansfile", "pdf", "url"]

    facets = {}
    for name, idx in [("source", 2), ("session", 3), ("paper", 6),
                      ("level", 7), ("form", 8), ("cognitive", 9),
                      ("decision", 28), ("answer_type", 10)]:
        c = Counter(str(r[idx]) for r in rows)
        facets[name] = sorted([[k, v] for k, v in c.items() if k],
                              key=lambda x: (-x[1], x[0]))
    strand = Counter("Reactivity" if str(r[21]).startswith("Reactivity")
                     else "Structure" if str(r[21]).startswith("Structure")
                     else "" for r in rows)
    topcodes = Counter(str(r[21]) for r in rows if r[21])

    # Recompute the distribution counters from the ACTUAL rows shipped in the
    # payload, so the "数据说明" bar charts always agree with what the user can
    # filter. Reusing CLASSIFY_STATS_ALL.json verbatim would show pre-filter
    # totals that include the dropped translations.
    stats = dict(stats_all)
    stats["mode"] = "all" if a.include_non_english else "all-english-only"
    stats["pairs"] = len(rows)
    for key, idx in [("form", 8), ("cognitive", 9), ("level", 7),
                     ("rule_confidence", 11), ("topic_decision", 28)]:
        stats[key] = dict(Counter(str(r[idx]) for r in rows if r[idx]))
    margins = sorted(fnum(str(r[27])) for r in rows)
    if margins:
        stats["margin_min"] = margins[0]
        stats["margin_median"] = margins[len(margins) // 2]
    stats["top1_distribution"] = dict(
        Counter(str(r[21]) for r in rows if r[21]).most_common(12)
    )
    stats["language_filter"] = {
        "enabled": not a.include_non_english,
        "excluded_files": len(excluded),
        "excluded_rows": sum(x["question_rows"] for x in excluded),
        "by_lang": dict(Counter(x["lang"] for x in excluded)),
    }

    # Pipeline provenance numbers for the "数据说明" table. Counted from the
    # source artifacts, not hardcoded, so the view never drifts from the data.
    answer_side = sum(1 for r in questions_all
                      if r["doc_type"] in ("mcq_answer_key", "markscheme"))
    stem_side = sum(1 for r in questions_all
                    if r["doc_type"] in ("question_paper", "compiled_book",
                                         "practice"))
    era_old = sum(1 for r in rows if str(r[3]) and not
                  re.search(r"202[5-9]", str(r[3])))
    pipeline = {
        "pdf_resources": len(manifest),
        "text_rows": len(questions_all),
        "answer_side_rows": answer_side,
        "stem_side_rows": stem_side,
        "stem_after_filter": len(rows),
        "era_old_pct": round(100.0 * era_old / max(1, len(rows)), 1),
    }

    payload = {
        "cols": cols,
        "rows": rows,
        "tax": tax,
        "facets": facets,
        "volansMap": volans_map,
        "stats": stats,
        "strand": [[k, v] for k, v in strand.items() if k],
        "topcodes": [[k, v] for k, v in topcodes.most_common(40)],
        "ocr": [clean(r["filename"]) for r in ocr],
        "pipeline": pipeline,
        "meta": {
            "questions": len(rows),
            "paired": with_answer,
            "reranked": reranked,
            "volume_answers": with_volans,
            "pdf_links": pdf_link,
            "taxonomy": len(tax),
            "volumes": len(volumes),
            "ocr_pending": len(ocr),
            "excluded_files": len(excluded),
            "excluded_rows": sum(x["question_rows"] for x in excluded),
            "excluded_by_lang": dict(Counter(x["lang"] for x in excluded)),
        },
    }

    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # Inside <script type="application/json"> the HTML tokenizer treats a
    # literal "</script>" as the closing tag even mid-JSON-string. Encode the
    # three HTML-significant chars as JSON \uXXXX escapes: JSON.parse restores
    # them, but the raw HTML never contains "</script>". chr(92) = backslash.
    B = chr(92)
    raw = (raw.replace("<", B + "u003c").replace(">", B + "u003e")
              .replace("&", B + "u0026")
              .replace(chr(0x2028), B + "u2028")
              .replace(chr(0x2029), B + "u2029"))
    tpl = TEMPLATE.read_text(encoding="utf-8")
    assert "__QBANK_DATA__" in tpl, "template placeholder missing"
    OUT.write_text(tpl.replace("__QBANK_DATA__", raw), encoding="utf-8")

    print("rows=%d paired=%d (exact=%d lcp=%d) reranked=%d volans=%d pdf=%d"
          % (len(rows), with_answer, joined_exact, joined_lcp,
             reranked, with_volans, pdf_link))
    print("excluded_files=%d excluded_rows=%d by_lang=%s"
          % (len(excluded), sum(x["question_rows"] for x in excluded),
             dict(Counter(x["lang"] for x in excluded))))
    print("taxonomy=%d ocr=%d pua_chars=%d out=%s %.2f MB"
          % (len(tax), len(ocr), len(pua_seen), OUT.name,
             OUT.stat().st_size / 1024 / 1024))
    if pua_seen:
        print("pua=%s" % ", ".join("U+%04X:%d" % (ord(k), v)
                                   for k, v in pua_seen.most_common(8)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
