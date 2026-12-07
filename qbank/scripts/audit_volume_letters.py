"""D3: audit every mcq_letter answer in the bank against a fresh parse of the
answer-sheet PDF it came from.

Unlike audit_answer_key.py (which only covers PAIRS.csv pairings), this walks
QBANK_V2.csv and re-parses each referenced answer-sheet PDF from scratch, so
volume_letter answers and pairs_exact answers are held to the same standard.

Writes data/v2full/AUDIT_VOLUME_LETTERS.csv and prints a verdict tally.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
OUT = V2 / "AUDIT_VOLUME_LETTERS.csv"

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_answer_key as A  # noqa: E402


def answer_pdf(r):
    """Resolve the answer document for one bank row.

    build_qbank_v2 stores the answer document in `pdf`/`url` for the answer
    side of a pair; volume_letter rows point at the answer sheet through
    PAIRS via answer_file. We try both, file name first.
    """
    af = (r.get("answer_file") or "").strip()
    if af:
        p = A.resolve(af)
        if p:
            return af, p
    ap = (r.get("answer_pdf") or "").strip()
    if ap:
        p = Path(ap)
        if p.exists():
            return p.name, p
    return "", None


def main() -> int:
    rows = list(csv.DictReader(BANK.open(encoding="utf-8-sig", newline="")))
    targets = [r for r in rows if (r.get("answer_type") or "") == "mcq_letter"]
    print("mcq_letter rows: %d" % len(targets), flush=True)

    cache: dict[str, dict[int, str]] = {}
    out = []
    verdicts = Counter()
    methods = Counter()

    # answer_file is not a column of QBANK_V2.csv. Passed questions resolve it
    # from PAIRS; volume_letter rows resolve it from VOLUME_ANSWERS (m03770).
    pairs = list(csv.DictReader((DATA / "PAIRS.csv").open(encoding="utf-8-sig", newline="")))
    by_pair_qfile = {}
    for p in pairs:
        by_pair_qfile.setdefault((p["question_file"], str(p["qnum"]).strip()), p["answer_file"])
    by_vol_qfile = {}
    for v in csv.DictReader((DATA / "VOLUME_ANSWERS.csv").open(encoding="utf-8-sig", newline="")):
        by_vol_qfile.setdefault(v["question_file"], v["answer_file"])

    for r in targets:
        qid = r["qid"]
        qfile = r["file"]
        qn = str(r["qnum"]).strip()
        want = (r["answer"] or "").strip().upper()

        af = by_pair_qfile.get((qfile, qn), "")
        p = A.resolve(af) if af else None
        if p is None:
            # volume-level answer sheet; the letter table covers every qnum
            af = by_vol_qfile.get(qfile, "")
            p = A.resolve(af) if af else None

        if p is None:
            verdicts["NO_ANSWER_PDF"] += 1
            out.append({
                "qid": qid, "file": qfile, "qnum": qn, "answer_file": af,
                "answer_text": want, "reparsed": "", "verdict": "NO_ANSWER_PDF",
                "parse_method": "",
            })
            continue

        key = str(p)
        if key not in cache:
            try:
                # Both helpers return a bare dict (qnum -> letter). iBLaurel
                # handouts carry a Q | Ans | Reasoning table, where the plain
                # text regex happily harvests bare A-D letters out of the
                # Reasoning column, so those files must go through the
                # coordinate path (m03770).
                if p.parent.name == "iblaurel":
                    table = A.parse_coord_table(p)
                    how = "coord_table"
                else:
                    table = A.parse_text_table(p)
                    how = "text_table"
                    if len(table) < 3:
                        t2 = A.parse_coord_table(p)
                        if len(t2) > len(table):
                            table, how = t2, "coord_table"
            except Exception as e:  # noqa: BLE001
                print("PARSE-ERR %s %s" % (p.name, type(e).__name__), flush=True)
                table, how = {}, "error"
            cache[key] = table
            methods[how] += 1
        table = cache[key]

        got = (table.get(int(qn)) or "").strip().upper() if qn.isdigit() else ""
        if not got:
            verdict = "NOT_IN_TABLE"
        elif got == want:
            verdict = "MATCH"
        else:
            verdict = "MISMATCH"
        verdicts[verdict] += 1
        out.append({
            "qid": qid, "file": qfile, "qnum": qn, "answer_file": af,
            "answer_text": want, "reparsed": got, "verdict": verdict,
            "parse_method": how,
        })

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()), lineterminator="\r\n")
        w.writeheader()
        w.writerows(out)

    print("verdicts: %s" % dict(verdicts), flush=True)
    print("parse methods used on %d distinct answer PDFs: %s" % (len(cache), dict(methods)), flush=True)
    print("WROTE %s (%d rows)" % (OUT.name, len(out)), flush=True)
    bad = verdicts["MISMATCH"]
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())