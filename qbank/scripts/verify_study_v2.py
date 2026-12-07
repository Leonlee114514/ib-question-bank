#!/usr/bin/env python
"""Fresh verification for the V2 English study app.

Every assertion reads the artifacts as they are on disk right now.
Run:  .venv/Scripts/python.exe -B scripts/verify_study_v2.py
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
CLS = V2 / "V2_CLASSIFIED.csv"
TAX = V2 / "V2_TOPIC_TAXONOMY.csv"
STATS = V2 / "V2_CLASSIFY_STATS.json"
HTML = ROOT / "IB_CHEM_STUDY_V2.html"
TPL = ROOT / "ui" / "study_v2.template.html"
BUILD = ROOT / "scripts" / "build_study_v2.py"
CLASSIFY = ROOT / "scripts" / "classify_v2.py"

FAILS: list[str] = []
N = 0


def ck(cond: bool, msg: str) -> None:
    global N
    N += 1
    if not cond:
        FAILS.append(msg)
        print("FAIL: " + msg)


def rd(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ---- 1. source of truth: V2 English bank -----------------------------------
bank_all = rd(BANK)
en = [r for r in bank_all if (r["language"] or "").strip() == "en"]
ck(len(bank_all) == 11557, "bank rows != 11557 (%d)" % len(bank_all))
ck(len(en) == 6208, "EN rows != 6208 (%d)" % len(en))
ck(len({r["qid"] for r in en}) == 6208, "EN qid not unique")

# ---- 2. recomputed classification ------------------------------------------
cls = rd(CLS)
ck(len(cls) == 6208, "V2_CLASSIFIED.csv rows != 6208 (%d)" % len(cls))
ck({r["qid"] for r in cls} == {r["qid"] for r in en}, "classified qid set != EN bank")
ck(len(cls[0]) == 35, "classified fields != 35 (%d)" % len(cls[0]))
ck(all(r["top1_code"] and r["top2_code"] and r["top3_code"] for r in cls),
   "L2 topic top3 not fully populated")
ck(all(r["method"].startswith("nomic-embed-text") for r in cls),
   "L2 method marker missing (L0-only output leaked)")

st = Counter(r["study_type"] for r in cls)
ck(dict(st) == {"graded": 3611, "self_mark": 2078, "reference": 519},
   "study_type distribution drift: %s" % dict(st))
ck(sum(int(r["gradeable"]) for r in cls) == 3611, "gradeable != 3611")
ck(all((r["answer_letter"] in ("A", "B", "C", "D")) == (r["gradeable"] == "1")
       for r in cls), "answer_letter / gradeable inconsistent")
ck(all(r["form"] and r["cognitive"] and r["rule_confidence"] for r in cls),
   "blank L0 fields")
ck(all(r["topic_decision"] in ("auto", "review") for r in cls),
   "bad topic_decision value")
ck(all(float(r["margin"]) >= 0 for r in cls), "negative margin")

# ---- 3. taxonomy ------------------------------------------------------------
tax = rd(TAX)
ck(len(tax) == 153, "taxonomy != 153 (%d)" % len(tax))
ck(all(t["code"] and t["title"] and t["strand"] for t in tax), "blank taxonomy field")
ck(len({t["code"] for t in tax}) == 153, "taxonomy code not unique")
top1_codes = {r["top1_code"] for r in cls}
ck(top1_codes <= {t["code"] for t in tax}, "top1 code outside taxonomy")

# ---- 4. stats ---------------------------------------------------------------
s = json.loads(STATS.read_text(encoding="utf-8"))
ck(s["questions"] == 6208, "stats.questions != 6208")
ck(s["taxonomy_labels"] == 153, "stats.taxonomy_labels != 153")
ck(s["embed_model"] == "nomic-embed-text", "stats.embed_model drift")
ck(s["embed_dim"] == 768, "stats.embed_dim != 768")
ck(s["margin_threshold"] == 0.025, "stats.margin_threshold != 0.025")
ck(s["study_type"] == dict(st), "stats.study_type != CSV")
ck(s["topic_decision"]["auto"] + s["topic_decision"]["review"] == 6208,
   "stats.topic_decision does not sum to 6208")
ck(s["prefixes"]["query"] == "search_query: " and
   s["prefixes"]["document"] == "search_document: ", "nomic prefixes drift")

# ---- 5. single-file HTML ----------------------------------------------------
ck(HTML.is_file(), "IB_CHEM_STUDY_V2.html missing")
ck(HTML.stat().st_size > 5 * 1024 * 1024, "HTML suspiciously small")
ck(TPL.is_file(), "study_v2.template.html missing")
htext = HTML.read_text(encoding="utf-8")
ck("__QBANK_DATA__" not in htext, "template placeholder not replaced")
ck("IB Chemistry · V2 刷题题库" in htext, "title missing")
m = re.search(r'<script id="qdata" type="application/json">(.*?)</script>',
              htext, re.S)
ck(m is not None, "inline qdata script not found")
if m:
    raw = m.group(1)
    ck("</script" not in raw.lower(), "raw </script inside qdata (injection risk)")
    payload = json.loads(raw)
    rows = payload["rows"]
    # m04050: study page drops the ANSWER_PSEUDO_EXCLUDE rows (crops that hold
    # answer text, not questions). The list shrank from 78 to 11 after the four
    # iBLaurel handouts were re-segmented on their practice sections (m04500),
    # so the page carried 6197 rows; m04820 additionally drops the 508
    # smashing_science rows that are answer-zone slices, not questions
    # (SMASHING_ANSWER_ONLY.csv), leaving 6208 - 11 - 508 = 5689 rows.
    pseudo = {r["qid"] for r in csv.DictReader(
        (V2 / "ANSWER_PSEUDO_EXCLUDE.csv").open(encoding="utf-8-sig", newline=""))}
    ck(len(pseudo) == 11, "ANSWER_PSEUDO_EXCLUDE.csv != 11 (%d)" % len(pseudo))
    smash = {r["qid"] for r in csv.DictReader(
        (V2 / "SMASHING_ANSWER_ONLY.csv").open(encoding="utf-8-sig", newline=""))}
    ck(len(smash) == 508, "SMASHING_ANSWER_ONLY.csv != 508 (%d)" % len(smash))
    ck(len(rows) == 5689, "HTML rows != 5689 (%d)" % len(rows))
    ck(payload["meta"]["total"] == 5689, "HTML meta.total != 5689")
    ck(payload["meta"]["graded"] == 3611, "HTML meta.graded != 3611")
    ck(payload["meta"]["crop_ok"] == 5689, "HTML meta.crop_ok != 5689")
    ck(len(payload["tax"]) == 153, "HTML taxonomy != 153")
    ck({r["qid"] for r in rows} == {r["qid"] for r in en} - pseudo - smash,
       "HTML qid set != EN bank minus pseudo rows")
    ck(not ({r["qid"] for r in rows} & pseudo), "pseudo rows leaked into study page")
    ck(not ({r["qid"] for r in rows} & smash), "smashing answer-zone rows leaked into study page")
    ck(all(r["crop"] for r in rows), "HTML blank crop path")
    ck(all(r["top1"] for r in rows), "HTML blank top1")
    ck(all(r["stype"] in ("graded", "self_mark", "reference") for r in rows),
       "HTML bad stype")
    ck(all(r["grade"] in (0, 1) for r in rows), "HTML bad grade flag")
    # m04050: answer form must reflect what the page can actually reveal,
    # not the pairing-lineage answer_type column.
    ck(dict(Counter(r["at"] for r in rows)) ==
       {"mcq_letter": 3611, "exact_block": 2041,
        "iblaurel_key": 27, "glued_bitmap": 10},
       "HTML answer-form distribution drifted: %r" % dict(Counter(r["at"] for r in rows)))
    ck(payload["meta"]["aform"] == dict(Counter(r["at"] for r in rows)),
       "meta.aform != row answer forms")
    ck(not [r["qid"] for r in rows
            if r["at"] in ("mcq_letter", "iblaurel_key") and not (r["ans"] or "").strip()],
       "letter-answer rows with empty answer text")
    # no image/base64 fields inside the inline payload
    ck(not any(k in raw for k in ('"base64"', '"image_b64"', 'data:image/')),
       "image/base64 leaked into inline payload")
    # crop files really on disk (lossless bitmap truth layer)
    missing = [r["qid"] for r in rows if not (ROOT / r["crop"]).is_file()]
    ck(not missing, "crop missing for %d rows (first %s)" % (len(missing), missing[:3]))
    # choices normalization
    ck(all(isinstance(r["ch"], list) for r in rows), "HTML choices not arrays")
    ck(sum(1 for r in rows if r["stype"] == "graded" and len(r["ch"]) >= 3) >= 3200,
       "graded questions with >=3 choices too few")
    # stem cleaning (display_stem): page chrome stripped, inline A-D tail gone,
    # no empty stems, bitmap-only rows honestly labelled
    ck(all(r["stem"].strip() for r in rows), "empty stem after display_stem")
    chrome_rx = re.compile(r"(?i)smashingscience|patrick brannac|page \d+ of \d+"
                           r"|was not published|^\s*Q\s*#\s*\d+\s*/")
    ck(not [r["qid"] for r in rows if chrome_rx.search(r["stem"])],
       "Smashing page chrome leaked into stem")
    # m05089: QBANK_V2.csv 的 options 列回写后 parse_choices 改走 JSON 分支
    # （chs 变成 "vlm"），所以尾巴裁切改成不依赖 chs —— 这里同步改成检「凡是
    # 完整 A→B→C→D 串且裁完仍 >=40 字符的，stem 里不许残留该尾巴」。
    seq = re.compile(r"(?:^|\s)A\s*[.)]\s+.*?(?:^|\s)B\s*[.)]\s+.*?"
                     r"(?:^|\s)C\s*[.)]\s+.*?(?:^|\s)D\s*[.)]", re.S)
    leaked = [r["qid"] for r in rows
              if (m := seq.search(r["stem"])) and len(r["stem"][:m.start()].strip()) >= 40]
    ck(not leaked, "inline A-D option tail still inside stem (>=40 char head)")
    notes = [r for r in rows if r["stem"].startswith("（此题文字层")]
    ck(notes and all("位图" in r["stem"] for r in notes),
       "bitmap-only rows missing honest label")
    ck(all(r["crop"] for r in notes), "bitmap-only rows lost their crop")

# app JS present + key UI affordances
for token in ('id="q"', 'id="list"', 'id="cardbar"', 'id="taxBody"',
              'data-act="submit"', 'localStorage', 'id="cropImg"',
              'prefers-reduced-motion', 'focus-visible'):
    ck(token in htext, "HTML missing UI token: %s" % token)

# ---- 6. scripts compile + main guard ---------------------------------------
for p in (BUILD, CLASSIFY):
    src = p.read_text(encoding="utf-8")
    try:
        compile(src, str(p), "exec")
        ok = True
    except SyntaxError as e:
        ok = False
        FAILS.append("%s syntax: %s" % (p.name, e))
    ck(ok, "%s does not compile" % p.name)
    ck('if __name__ == "__main__"' in src, "%s missing main guard" % p.name)
ck("from classify_v2 import parse_choices" in BUILD.read_text(encoding="utf-8"),
   "build_study_v2.py lost shared choice normalizer")

# ---- 7. C2 hygiene ----------------------------------------------------------
scripts = sorted((ROOT / "scripts").glob("*.py"))
bad = [p.name for p in scripts if p.name.startswith(("_patch", "_probe", "_red"))]
ck(not bad, "one-shot scripts left behind: %s" % bad)
ck(not (ROOT / "scripts" / "__pycache__").exists(), "__pycache__ left behind")

print("=== %d failure(s) / %d checks ===" % (len(FAILS), N))
print("OVERALL=%s" % ("PASS" if not FAILS else "FAIL"))
sys.exit(1 if FAILS else 0)
