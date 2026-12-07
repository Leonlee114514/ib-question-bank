#!/usr/bin/env python3
"""Verify the self-contained IB Chemistry Explorer HTML.

    .venv/Scripts/python.exe scripts/verify_ui.py

Checks the generated file's inline JSON payload, HTML-script safety,
display normalisation, join counts, PDF traceability and the page-grid
regression. No network, no browser, no third-party dependencies.
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "IB_CHEM_EXPLORER.html"
TPL = ROOT / "ui" / "index.template.html"
DATA = ROOT / "data"
OPEN = '<script id="qbank-data" type="application/json">'

EXPECT = {
    "questions": 5970,          # 9949 stem rows - 3979 official es/fr/de translations
    "paired": 3401,             # 3444 - 43 foreign-file pairs
    "reranked": 2212,           # 2246 - 34 reranks on foreign files
    "volume_answers": 4654,
    "pdf_links": 5970,
    "taxonomy": 153,
    "volumes": 220,             # 227 - 7 foreign volumes
    "ocr_pending": 28,          # 38 - 10 Spanish image-only papers
    "excluded_files": 314,
    "excluded_rows": 3979,
    "excluded_by_lang": {"es": 184, "fr": 84, "de": 46},
}

LANG_RX = re.compile(
    r"spanish|\besp\b|\(spa\)|\[spa\]|_sp_|espanol|espa\u00f1ol|"
    r"french|\bfra\b|\(fr\)|\[fr\]|francais|fran\u00e7ais|"
    r"german|deutsch|\(ger\)|\[ger\]|\bdeu\b", re.I)

fails: list[str] = []


def ck(cond: bool, label: str) -> None:
    if not cond:
        fails.append(label)
    print(("  ok   " if cond else "  FAIL ") + label)


def main() -> int:
    print("== verify_ui ==")
    ck(HTML.exists(), "IB_CHEM_EXPLORER.html exists")
    ck(TPL.exists(), "ui/index.template.html exists")
    if not HTML.exists():
        print("=== %d failure(s) ===" % len(fails))
        return 1

    s = HTML.read_text(encoding="utf-8")
    ck(s.count(OPEN) == 1, "exactly one inline data script")
    ck(s.count("</script>") == 2, "exactly two </script> tags (data + app)")
    ck("__QBANK_DATA__" not in s, "template placeholder fully replaced")
    ck('type="application/json"' in s, "data script is application/json")

    i = s.find(OPEN)
    st = i + len(OPEN)
    en = s.find("</script>", st)
    blob = s[st:en]
    ck(en > st, "data blob boundaries resolved")
    ck("</script>" not in blob, "no literal </script> breakout in data blob")
    ck("<" not in blob and ">" not in blob, "HTML-significant chars escaped in blob")
    ck(chr(92) + chr(92) + "u003c" not in blob, "no double-backslash escaping")

    try:
        d = json.loads(blob)
        parsed = True
    except Exception as e:  # noqa: BLE001
        d = {}
        parsed = False
        print("  json.loads error: %s" % e)
    ck(parsed, "inline JSON parses cleanly")
    if not parsed:
        print("=== %d failure(s) ===" % len(fails))
        return 1

    ck(set(d.keys()) == {"cols", "rows", "tax", "facets", "volansMap", "stats",
                         "strand", "topcodes", "ocr", "meta", "pipeline"},
       "payload has all 11 sections")
    ck(len(d["cols"]) == 36, "36 columns declared")
    rows = d["rows"]
    ck(len(rows) == EXPECT["questions"], "5970 English-only rows")
    ck(all(len(r) == 36 for r in rows), "every row has 36 fields")

    c = {k: n for n, k in enumerate(d["cols"])}
    n_ans = sum(1 for r in rows if str(r[c["ans"]]).strip())
    n_rr = sum(1 for r in rows if str(r[c["rrcode"]]).strip())
    n_pdf = sum(1 for r in rows if str(r[c["pdf"]]).strip())
    n_volans = sum(1 for r in rows if str(r[c["volansfile"]]).strip())
    ck(n_ans == EXPECT["paired"], "3401 rows carry a per-question answer")
    ck(n_rr == EXPECT["reranked"], "2212 rows carry an LLM rerank result")
    ck(n_pdf == EXPECT["pdf_links"], "5970 rows have a local PDF link")
    ck(n_volans == EXPECT["volume_answers"], "4654 rows fall back to volume markscheme")
    ck(len(d["tax"]) == EXPECT["taxonomy"], "153 syllabus labels")
    ck(len(d["volansMap"]) == EXPECT["volumes"], "220 volume markschemes stored once")
    ck(len(d["ocr"]) == EXPECT["ocr_pending"], "28 OCR-pending PDFs listed")
    ck(d["meta"] == EXPECT, "meta counts match expectations")

    # language gate: no es/fr/de translation files survive anywhere
    foreign_rows = [r for r in rows if LANG_RX.search(str(r[c["file"]]))
                    or LANG_RX.search(str(r[c["url"]]))]
    ck(not foreign_rows, "no Spanish/French/German paper rows remain (%d)" % len(foreign_rows))
    ck(not any(LANG_RX.search(str(x)) for x in d["ocr"]),
       "no foreign filename in OCR-pending list")
    ck(not any(LANG_RX.search(str(k)) for k in d["volansMap"]),
       "no foreign filename in volume markscheme map")
    ck(d["stats"]["language_filter"]["enabled"] is True,
       "stats report the language filter as active")
    ck(d["stats"]["pairs"] == EXPECT["questions"],
       "stats.pairs recomputed from the filtered rows")
    ck(sum(d["stats"]["form"].values()) == EXPECT["questions"],
       "form distribution sums to the filtered row count")

    # pipeline provenance counters must reconcile with the filter
    p = d["pipeline"]
    ck(p["stem_side_rows"] - p["stem_after_filter"] == EXPECT["excluded_rows"],
       "pipeline: 9949 - 5970 = 3979 excluded rows")
    ck(p["text_rows"] == 13678 and p["pdf_resources"] == 972,
       "pipeline: upstream totals unchanged (13678 / 972)")

    # exclusion audit trail exists and enumerates every dropped file
    ex = DATA / "EXCLUDED_NON_ENGLISH.csv"
    ck(ex.exists(), "EXCLUDED_NON_ENGLISH.csv audit trail exists")
    if ex.exists():
        import csv
        with ex.open(encoding="utf-8-sig", newline="") as fh:
            exr = list(csv.DictReader(fh))
        ck(len(exr) == EXPECT["excluded_files"],
           "audit trail lists 314 excluded files")
        ck(sum(int(x["question_rows"]) for x in exr) == EXPECT["excluded_rows"],
           "audit trail question_rows sums to 3979")
        ck(all(LANG_RX.search(x["filename"]) for x in exr),
           "audit trail only contains language-marked files")

    # all paired rows must have the right answer-shaped metadata
    ck(all(str(r[c["atype"]]) != "none" for r in rows if str(r[c["ans"]]).strip()),
       "every answered row has an answer_type")
    ck(all(str(r[c["pconf"]]) for r in rows if str(r[c["ans"]]).strip()),
       "every answered row has pairing confidence")

    # 1:1 join integrity: no two rows share a (file, qnum, answer) triple
    seen = [(r[c["file"]], r[c["qnum"]], r[c["ans"]]) for r in rows
            if str(r[c["ans"]]).strip()]
    ck(len(seen) == len(set(seen)), "no duplicate answer assignment (LCP 1:1 join)")

    # display hygiene
    bad_ctrl = re.compile(r"[\x00-\x08\x0b\x0e-\x1f\x7f]")
    ck(not any(chr(0xFFFD) in str(r[c["q"]]) for r in rows),
       "no U+FFFD replacement chars in question text")
    ck(not any(bad_ctrl.search(str(r[c["q"]])) for r in rows),
       "no C0 control chars in question text")
    ck(not any("·" * 4 in str(r[c["q"]]) for r in rows),
       "placeholder-dot runs collapsed")

    # local PDF traceability: every declared link resolves on disk
    missing = [r[c["pdf"]] for r in rows
               if str(r[c["pdf"]]).strip()
               and not os.path.isfile(ROOT / str(r[c["pdf"]]))]
    ck(not missing, "all local PDF links resolve (missing=%d)" % len(missing))

    # grid regression: secondary views must span the whole second row
    t = TPL.read_text(encoding="utf-8")
    ck("grid-column:1/-1;grid-row:2" in t, "page views pinned to full-width row 2")
    ck(".page{grid-column:2/-1}" not in t, "no stale 2/-1 page placement")

    # C2: no leftover probes
    ck(not (DATA / "ui_probe.json").exists(), "one-off ui_probe.json removed")
    for name in ("lang_equiv_probe.json", "lang_equiv_probe2.json",
                 "lang_equiv_probe3.json", "lang_equiv_probe4.json",
                 "lang_equiv_probe5.json", "lang_equiv_probe6.json"):
        ck(not (DATA / name).exists(), "one-off %s removed" % name)

    print("=== %d failure(s) ===" % len(fails))
    if fails:
        for f in fails:
            print(" - " + f)
        return 1
    print("OVERALL=PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
