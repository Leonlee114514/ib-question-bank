#!/usr/bin/env python3
"""Verify the language-equivalence claim and write the audit evidence.

Question answered: are the Spanish/French/German IB Chemistry papers
translations of the English papers, or genuinely new questions?

    .venv/Scripts/python.exe scripts/verify_lang_equiv.py

Four independent, language-agnostic signals, strongest last:
  1. marker integrity   - filename and contentUrl language tags agree on all files
  2. exam co-residence  - foreign papers sit in the SAME exam folder as English
  3. strict twin        - same folder + same basename, language token stripped
  4. per-question       - match the EXACT English twin (folder + paper + level
                          + timezone), then compare qnum and numeric tokens.
                          Numeric tokens are language-independent; a shared
                          run of >=2 identical numbers is decisive. ABCD option
                          letters are NOT used (all MCQs have them).

Writes data/LANG_EQUIV.json (machine-readable evidence + gold side-by-side
samples) and asserts every headline number. No network, no third-party deps.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
OUT = D / "LANG_EQUIV.json"

# Language tokens used by ibdocs.re in both the filename and contentUrl.
PAT = [
    ("es", r"spanish|\besp\b|\(spa\)|\[spa\]|_sp_|espanol|espa\u00f1ol"),
    ("fr", r"french|\bfra\b|\(fr\)|\[fr\]|francais|fran\u00e7ais"),
    ("de", r"german|deutsch|\(ger\)|\[ger\]|\bdeu\b"),
]


def rd(name: str) -> list[dict]:
    with (D / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def lang(s: str) -> str:
    x = unquote(str(s)).lower()
    for lg, p in PAT:
        if re.search(p, x):
            return lg
    return ""


def strip_lang(s: str) -> str:
    x = unquote(str(s))
    for _lg, p in PAT:
        x = re.sub(p, " ", x, flags=re.I)
    return x


def d_of(u: str) -> str:
    return unquote(u).rsplit("/", 1)[0]


def paper_key(u: str) -> tuple[str, str, str]:
    """(paper, level, timezone) of a paper, language tokens removed."""
    b = strip_lang(u.rsplit("/", 1)[-1]).lower()
    p = re.search(r"paper[ _]?(1a|1b|1|2|3)\b", b)
    lv = re.search(r"(?:^|[^a-z])(hl|sl)(?:[^a-z]|$)", b)
    tz = re.search(r"tz[ _]?([0-3a-z])", b)
    return (p.group(1) if p else "?", lv.group(1) if lv else "?",
            tz.group(1) if tz else "?")


def norm_core(s: str) -> str:
    x = re.sub(r"_[0-9a-f]{8}(?=\.(pdf|zip))", "", strip_lang(s).lower())
    x = re.sub(r"\.(pdf|zip)$", "", x)
    return re.sub(r"[^a-z0-9]+", "", x)


def cp(a: str, b: str) -> int:
    """Longest common prefix of two language-stripped basenames."""
    a, b = norm_core(a), norm_core(b)
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1
    return i


DEC = re.compile(r"(?<=\d),(?=\d)")           # decimal comma -> point
CODE = re.compile(r"\b(?:22\d{2}|88\d{2}|9540|6207)\b")  # exam serials


def numset(t: str) -> set:
    t = CODE.sub(" ", t.replace("\u00a0", " "))
    t = DEC.sub(".", t)
    return set(re.findall(r"\d+(?:\.\d+)?", t))


def main() -> int:
    M, Q, T, P = (rd("PDF_MANIFEST.csv"), rd("QUESTIONS.csv"),
                  rd("QUESTION_TYPES_ALL.csv"), rd("PAIRS.csv"))
    L = {r["filename"]: lang(r["filename"]) for r in M}
    by = {r["filename"]: r for r in M}

    # ---- 1. marker integrity -------------------------------------------
    disagree = [f for f in by if lang(f) != lang(by[f]["url"])]
    marked = {f for f, v in L.items() if v}
    lang_counts = dict(Counter(L[f] for f in marked))

    # ---- co-residence ---------------------------------------------------
    folders = defaultdict(Counter)
    for r in M:
        folders[d_of(r["url"])][L[r["filename"]] or "en"] += 1
    foreign_folders = [d for d, c in folders.items()
                       if c["es"] or c["fr"] or c["de"]]
    mixed = [d for d in foreign_folders if folders[d]["en"]]

    # ---- 2. strict twin -------------------------------------------------
    en_twin = defaultdict(list)
    for f, v in L.items():
        if not v:
            en_twin[(d_of(by[f]["url"]), norm_core(by[f]["url"]))].append(f)
    exact = fuzzy = no_twin = 0
    no_twin_files = []
    for f in marked:
        k = (d_of(by[f]["url"]), norm_core(by[f]["url"]))
        if en_twin.get(k):
            exact += 1
            continue
        cand = [x for x, v in L.items()
                if not v and d_of(by[x]["url"]) == d_of(by[f]["url"])]
        cand.sort(key=lambda x: cp(f, x), reverse=True)
        if cand and cp(f, cand[0]) >= 10:
            fuzzy += 1
        else:
            no_twin += 1
            no_twin_files.append(f)

    # ---- 3/4. per-question against the EXACT English twin ---------------
    qrows = defaultdict(dict)
    for r in Q:
        if r["doc_type"] == "question_paper":
            qrows[r["file"]][r["qnum"]] = r["text"]

    # (folder, paper, level, timezone) -> {en: [...], fo: [...]}
    groups = defaultdict(lambda: {"en": [], "fo": []})
    for f in by:
        if not qrows.get(f):        # image-only PDFs (no text layer) contribute 0
            continue
        k = (d_of(by[f]["url"]),) + paper_key(by[f]["url"])
        groups[k]["fo" if L[f] else "en"].append(f)

    tot = same_qnum = ge2 = ge3 = 0
    per_lang_tot = Counter()
    per_lang_qnum = Counter()
    per_lang_ge2 = Counter()
    gold = []
    gold_want = {"es": 2, "fr": 2, "de": 2}
    gold_have = Counter()
    groups_both = 0
    for k, g in groups.items():
        if not g["en"] or not g["fo"]:
            continue
        groups_both += 1
        for ff in g["fo"]:
            # with a TZ-exact key there is normally exactly one English twin;
            # if several, pick the one with the most qnums in common
            best = max(g["en"],
                       key=lambda e: len(set(qrows[ff]) & set(qrows.get(e, {}))))
            for q, ft in qrows[ff].items():
                tot += 1
                per_lang_tot[L[ff]] += 1
                et = qrows.get(best, {}).get(q)
                if et is None:
                    continue
                same_qnum += 1
                per_lang_qnum[L[ff]] += 1
                ov = len(numset(ft) & numset(et))
                if ov >= 2:
                    ge2 += 1
                    per_lang_ge2[L[ff]] += 1
                if ov >= 3:
                    ge3 += 1
                lg = L[ff]
                if (gold_have[lg] < gold_want[lg] and ov >= 3
                        and re.search(r"[A-D][.)]\s", ft[:900])):
                    gold.append({
                        "lang": lg, "qnum": q,
                        "shared_numbers": ov,
                        "twin_key": list(k[1:]),
                        "foreign_file": ff, "english_file": best,
                        "foreign": re.sub(r"\s+", " ", ft)[:240],
                        "english": re.sub(r"\s+", " ", et)[:240],
                    })
                    gold_have[lg] += 1

    # ---- answer-side coverage confirmation ------------------------------
    pairs_foreign = sum(1 for r in P if r["question_file"] in marked)

    result = {
        "question": "Are es/fr/de papers translations of English papers or new items?",
        "verdict": "official translations of the SAME exam papers, not new questions",
        "1_marker_integrity": {
            "foreign_files": len(marked),
            "by_lang": lang_counts,
            "filename_vs_url_disagreements": len(disagree),
        },
        "2_exam_co_residence": {
            "folders_with_foreign": len(foreign_folders),
            "folders_with_english_and_foreign": len(mixed),
            "rate": round(len(mixed) / max(1, len(foreign_folders)), 4),
        },
        "3_strict_twin": {
            "exact_same_folder_and_basename": exact,
            "fuzzy_same_folder": fuzzy,
            "no_twin": no_twin,
            "no_twin_files": no_twin_files,
        },
        "4_per_question": {
            "groups_with_both_languages": groups_both,
            "foreign_question_rows": tot,
            "english_twin_has_same_qnum": same_qnum,
            "qnum_coverage": round(same_qnum / max(1, tot), 4),
            "shared_2plus_numeric_tokens": ge2,
            "numeric_rate_of_covered": round(ge2 / max(1, same_qnum), 4),
            "shared_3plus_numeric_tokens": ge3,
            "per_lang_total": dict(per_lang_tot),
            "per_lang_same_qnum": dict(per_lang_qnum),
            "per_lang_shared_2plus": dict(per_lang_ge2),
            "note": ("residual rows are figure/graph-based items whose numbers "
                     "sit in images, plus pdftotext decimal-comma artifacts"),
        },
        "5_answer_side": {
            "pairs_total": len(P),
            "pairs_on_foreign_files": pairs_foreign,
            "pairs_on_english_files": len(P) - pairs_foreign,
        },
        "gold_side_by_side": gold,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                   encoding="utf-8")

    # ---- assertions (red loop) -----------------------------------------
    fails = []

    def ck(cond, label):
        print(("  ok   " if cond else "  FAIL ") + label)
        if not cond:
            fails.append(label)

    print("== verify_lang_equiv ==")
    ck(len(marked) == 314, "314 foreign files marked")
    ck(lang_counts == {"es": 184, "fr": 84, "de": 46},
       "es=184 fr=84 de=46")
    ck(len(disagree) == 0, "filename/url language tags agree on every file")
    ck(len(mixed) == len(foreign_folders), "every foreign folder also has English")
    ck(exact + fuzzy >= 313, ">=313/314 foreign papers have an English twin")
    ck(result["4_per_question"]["qnum_coverage"] >= 0.98,
       ">=98% of foreign questions share a qnum with exact English twin")
    ck(result["4_per_question"]["numeric_rate_of_covered"] >= 0.75,
       ">=75% of covered questions share >=2 numeric tokens (translated, not new)")
    ck(len(gold) >= 6, "gold side-by-side samples for es/fr/de")
    ck(all(g["shared_numbers"] >= 3 for g in gold),
       "every gold sample shares >=3 numeric tokens")
    ck(pairs_foreign == 43, "only 43 paired answers sat on foreign files")
    print("wrote", OUT)
    print("=== %d failure(s) ===" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
