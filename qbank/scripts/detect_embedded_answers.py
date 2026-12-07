"""Detect answer pages that were mis-cut as questions inside compiled revision books.

m05248: Smashing Science "EQ / revision book" PDFs mix a question section and a
"Mark Scheme" section in ONE file. The Viterbi boundary decoder cut the continuous
Q# 1..N numbering of the ANSWER section into "questions", so those rows are really
markscheme fragments (often carrying "Award [N]" inside an embedded vector/image).

The literal word "award" is NOT in the PDF text layer (it lives inside the image),
so the robust detector is a PAGE-LEVEL "Mark Scheme" section start plus VLM/REVIEW
transcript signatures as supporting evidence. The nav header printed on each
answer crop (IB Chem/YYYY/(w|s)/TZx/Paper N/(Higher|Standard) Level/Qm) is used to
pair that answer crop back to the official ibdocs exam question.

Outputs (single source of truth for build_explorer_v2.py):
  data/v2full/EMBEDDED_ANSWER_ROWS.csv  - rows to drop from the question payload
  data/v2full/EMBEDDED_ANSWER_PAIRS.csv - answer_crop -> official_qid pairing
"""
from __future__ import annotations
import csv
import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(10_000_000)

ROOT = Path(__file__).resolve().parent.parent
V2 = ROOT / "data" / "v2full"
BANK = V2 / "QBANK_V2.csv"
REVIEW = V2 / "REVIEW_QUEUE.jsonl"
TX = V2 / "VLM_TRANSCRIPTS.jsonl"
OUT_ROWS = V2 / "EMBEDDED_ANSWER_ROWS.csv"
OUT_PAIRS = V2 / "EMBEDDED_ANSWER_PAIRS.csv"

# full-page text: a real answer SECTION starts with a "Mark Scheme" header in the
# first few lines (a table-of-contents mention is filtered by requiring rows to
# physically start at/after that page).
MS = re.compile(r"mark\s*scheme|markscheme|marking\s+scheme", re.I)
STRICT_HEAD = re.compile(r"^\s*(?:mark\s*scheme|markscheme|marking\s+scheme)\b", re.I)

# transcript signatures (supporting evidence, recorded in `why`)
AWARD = re.compile(r"\baward\b", re.I)
ALT = re.compile(r"alternative\s*\d|\bOR\b|/\s*OR\b", re.I)
GUI = re.compile(r"[\u00ab\u00bb]")
CHK = re.compile(r"[\u2714\u221a]")
BRACKET = re.compile(r"\[\s*\d\s*\]")
YIELD = re.compile(r"expected yield|percentage yield|mol\b|mass\b|Mr\b", re.I)

# nav header on each answer crop
NAV = re.compile(
    r"Q\s*#\s*\d+\s*/\s*(?:Chem\s*\d*\s*)?IB\s*Chem\s*/\s*(\d{4})\s*/\s*([ws])"
    r"\s*/\s*TZ\w*\s*/\s*Paper\s*(\d)(?:\s*Section\s*[AB])?\s*/\s*"
    r"(Higher|Standard)?\s*(?:Level)?\s*/\s*Q(\d+)", re.I)
NAV2 = re.compile(
    r"Q\s*#\s*\d+\s*/\s*(?:Chem\s*\d*\s*)?IB\s*/\s*Paper\s*(\d)\s*/\s*"
    r"(\d{4})\s*/\s*([ws])\s*/\s*TZ\w*\s*/\s*(HL|SL)", re.I)

STOP = set(("the a an of is are to in for be can with by from this what which "
            "following given calculate determine state explain deduce that "
            "question solution correct only many different point using used "
            "shown below value values number total show give name").split())


def rd_csv(p: Path) -> list[dict]:
    with p.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def jl(p: Path) -> list[dict]:
    out = []
    with p.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception:
                    pass
    return out


def img_key(p: str) -> str:
    """(dir, filename) composite key; basename alone collides across books."""
    parts = Path(str(p).replace("\\", "/")).parts
    return "/".join(parts[-2:]) if len(parts) >= 2 else "/".join(parts)


def page_text(pdf: str) -> list[str]:
    r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", pdf, "-"],
                       capture_output=True)
    return r.stdout.decode("utf-8", "replace").split("\f")


def ms_header_pages(pages: list[str]) -> list[int]:
    """Pages mentioning 'Mark Scheme' anywhere in the page text.

    Whole-page matching is deliberate: a strict line-1 header misses books whose
    answer section header sits lower on the page (ESAT revision book). TOC
    mentions are harmless because main() keeps only the LAST such page at/before
    the first row page and requires rows to physically sit at/after S-1.
    """
    return [i for i, t in enumerate(pages, 1) if MS.search(t)]


def transcript_notes() -> dict[str, str]:
    notes = {}
    for d in jl(REVIEW) + jl(TX):
        meta = d.get("_meta") or {}
        im = meta.get("image") or d.get("image") or ""
        if not im:
            continue
        txt = " ".join([
            str(d.get("stem") or ""),
            str(d.get("notes") or ""),
            " ".join(map(str, d.get("formulas") or [])),
            str(d.get("native_hint") or ""),
        ])
        notes[img_key(im)] = txt
    return notes


def signatures(t: str) -> list[str]:
    s = []
    if AWARD.search(t):
        s.append("award")
    if ALT.search(t):
        s.append("alternative/OR")
    if GUI.search(t):
        s.append("guillemets")
    if CHK.search(t):
        s.append("check-mark")
    if BRACKET.search(t):
        s.append("[N]-marks")
    if YIELD.search(t):
        s.append("worked-calculation")
    return s


def parse_nav(s: str):
    m = NAV.search(s or "")
    if m:
        y, ws, p, lvl, q = m.groups()
        return (y, ws.lower(), "paper_" + p,
                "HL" if lvl and lvl[0].lower() == "h" else ("SL" if lvl else None), q)
    m = NAV2.search(s or "")
    if m:
        p, y, ws, lvl = m.groups()
        return (y, ws.lower(), "paper_" + p, lvl.upper(), None)
    return None


def toks(t: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", t.lower()) if w not in STOP}


def sim(a: str, b: str) -> float:
    A, B = toks(a), toks(b)
    return len(A & B) / (len(A | B) or 1)


def main() -> int:
    bank = rd_csv(BANK)
    en = [r for r in bank if r["language"] == "en"]
    sm = [r for r in en if r["source"] == "smashing_science"]
    ib = [r for r in en if r["source"] == "ibdocs"]

    by_file: dict[str, list[dict]] = defaultdict(list)
    for r in sm:
        by_file[r["file"]].append(r)

    # official question index for pairing
    idx: dict[tuple, list[dict]] = defaultdict(list)
    for r in ib:
        idx[((r["session"] or "")[:4], r["paper"], r["level"], str(r["qnum"]))].append(r)

    notes = transcript_notes()

    embedded: list[dict] = []
    pairs: list[dict] = []
    verdict: dict[str, dict] = {}

    for f, rows in sorted(by_file.items()):
        pages = page_text(rows[0]["pdf"])
        msp = ms_header_pages(pages)
        row_pages = sorted({int(float(r["page_start"])) for r in rows if r["page_start"]})
        fp = row_pages[0] if row_pages else 0
        # answer-section start = last MS header at/before (first row page + 2)
        cand = [p for p in msp if p <= fp + 2]
        S = max(cand) if cand else None
        # A TOC may mention "Mark Scheme" on p1/p2; require the section start to
        # sit at most ONE page before the first cut row.  fp-2 wrongly swallowed
        # `HIGHER LEVEL Paper 2 (2019 to 2015)` whose 3 real question rows are on
        # p4 while the TOC mention is on p2.
        is_ans = S is not None and S >= fp - 1
        verdict[f] = {"rows": len(rows), "pages": len(pages), "ms": msp,
                      "first_row_page": fp, "section_start": S, "answer_file": is_ans}

        for r in rows:
            if not is_ans:
                continue
            try:
                ps = int(float(r["page_start"]))
            except Exception:
                ps = 0
            if ps < S - 1:
                continue
            crop = r["crop"].replace("\\", "/")
            note = notes.get(img_key(crop), "")
            sig = signatures(note)
            embedded.append({
                "qid": r["qid"], "file": f, "qnum": r["qnum"],
                "page": str(ps), "section_start": str(S),
                "crop": crop,
                "why": "ms-section-header@%d|%s" % (S, "+".join(sig) if sig else "no-transcript-signature"),
            })
            # pairing
            p = parse_nav(r["stem"] or "")
            if not p or not p[4]:
                continue
            y, ws, paper, lvl, q = p
            c = idx.get((y, paper, lvl, q), [])
            if not c:
                continue
            season = "november" if ws == "w" else "may"
            cs = [x for x in c if season in (x["url"] or "").lower()] or c
            best = max(cs, key=lambda x: sim(x["stem"] or "", note))
            sc = sim(best["stem"] or "", note)
            pairs.append({
                "answer_crop": crop, "official_qid": best["qid"],
                "year": y, "season": season, "paper": paper, "level": lvl or "",
                "official_qnum": q, "method": "nav-header+season+content",
                "n_candidates": str(len(c)), "n_after_season": str(len(cs)),
                "content_score": "%.3f" % sc,
                "source_qid": r["qid"],
            })

    # write durable artifacts
    with OUT_ROWS.open("w", encoding="utf-8-sig", newline="") as fo:
        w = csv.DictWriter(fo, fieldnames=["qid", "file", "qnum", "page",
                                           "section_start", "crop", "why"])
        w.writeheader()
        w.writerows(embedded)
    with OUT_PAIRS.open("w", encoding="utf-8-sig", newline="") as fo:
        w = csv.DictWriter(fo, fieldnames=["answer_crop", "official_qid", "year",
                                           "season", "paper", "level", "official_qnum",
                                           "method", "n_candidates", "n_after_season",
                                           "content_score", "source_qid"])
        w.writeheader()
        w.writerows(pairs)

    ans_files = sum(1 for v in verdict.values() if v["answer_file"])
    print("FILES scanned:", len(verdict), "answer-section files:", ans_files)
    for f, v in sorted(verdict.items(), key=lambda z: -z[1]["rows"]):
        tag = "ANS " if v["answer_file"] else "KEEP"
        print("  %s %-46s rows=%-3d pages=%-4d ms=%-18s first=%-4d S=%s"
              % (tag, f[:46], v["rows"], v["pages"], str(v["ms"][:6]),
                 v["first_row_page"], v["section_start"]))
    print("EMBEDDED answer rows:", len(embedded), "of sm EN", len(sm),
          "-> kept sm questions:", len(sm) - len(embedded))
    print("PAIRED answer crops:", len(pairs))
    sigc = defaultdict(int)
    for e in embedded:
        for s in e["why"].split("|", 1)[-1].split("+"):
            sigc[s] += 1
    print("SIGNATURES:", dict(sigc))
    # target guard
    tgt = [e for e in embedded if e["qid"] == "V2-877545645863-002"]
    tp = [p for p in pairs if p["source_qid"] == "V2-877545645863-002"]
    print("TARGET q002 embedded:", bool(tgt), "-> pair:",
          (tp[0]["official_qid"] if tp else None))
    print("WROTE", OUT_ROWS.name, OUT_PAIRS.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
