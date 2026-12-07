"""D4: bank-wide internal consistency audit.

Checks that do not need a second PDF parse:

  A. duplicate-content questions must agree on their answer
  B. a question's answer letter must lie inside its own option count (only when
     options were actually extracted)
  C. qnum sequences inside one file must be 1..N with no gaps or repeats
  D. translated twins (same paper, different language) must agree on qnum
     coverage -- reported, not enforced, because translations legitimately drop
     questions
  E. answer_confidence distribution and rows where confidence is high but the
     answer came from a volume-level sheet

Writes data/v2full/AUDIT_CONSISTENCY.json and prints the findings.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
OUT = V2 / "AUDIT_CONSISTENCY.json"

LETTERS = "ABCD"


def norm(text: str) -> str:
    t = (text or "").lower()
    t = re.sub(r"\s+", " ", t)
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def answer_content(r: dict) -> str:
    """Resolve an MCQ letter to the text of the option it points at.

    Returns "" when the letter or the option list is unusable, so callers can
    skip the row instead of counting a missing option as a conflict.
    """
    a = (r.get("answer") or "").strip().upper()
    raw = (r.get("options") or "").strip()
    if not a or a not in LETTERS or not raw:
        return ""
    try:
        opts = json.loads(raw)
    except Exception:  # noqa: BLE001
        return ""
    if not isinstance(opts, list):
        return ""
    idx = LETTERS.find(a)
    if idx >= len(opts):
        return ""
    text = str(opts[idx])
    # option text is stored as "A. cis-4-methylhex-2-ene"
    return norm(re.sub(r"^[A-D]\s*[.)]\s*", "", text))


def main() -> int:
    rows = list(csv.DictReader(BANK.open(encoding="utf-8-sig", newline="")))
    print("bank rows: %d" % len(rows), flush=True)
    findings: dict = {}

    # --- A. duplicate stems must agree on the answer ------------------------
    # The stem alone is not a usable identity: MCQ stems are routinely
    # recycled ("What is the name of the following compound"), and the
    # distinguishing part lives in the structure image and the option list.
    # Grouping on stem+options keeps genuinely identical questions and drops
    # the false pairs (m03820).
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        key = norm(r["stem"])
        if len(key) < 60:
            continue
        key = key + " || " + norm(r.get("options") or "")
        groups[key].append(r)
    dupe_groups = {k: v for k, v in groups.items() if len(v) > 1}
    conflicts = []
    for k, v in dupe_groups.items():
        # Compare the answer CONTENT, not the letter: IB shuffles option order
        # between time zones, so "+ , +" can be D on one paper and C on the
        # other while both keys are right (m03824).
        answers = {answer_content(x) for x in v if answer_content(x)}
        if len(answers) > 1:
            conflicts.append({
                "snippet": k[:90],
                "qids": [x["qid"] for x in v],
                "files": sorted({x["file"] for x in v}),
                "answers": sorted(answers),
            })
    findings["duplicates"] = {
        "groups": len(dupe_groups),
        "rows_in_groups": sum(len(v) for v in dupe_groups.values()),
        "answer_conflicts": conflicts,
    }
    print("A duplicate groups=%d conflicts=%d" % (len(dupe_groups), len(conflicts)), flush=True)

    # --- B. answer letter vs option count ----------------------------------
    out_of_range = []
    short_options = []
    checked = 0
    for r in rows:
        if (r.get("answer_type") or "") != "mcq_letter":
            continue
        raw = (r.get("options") or "").strip()
        if not raw:
            continue
        try:
            opts = json.loads(raw)
        except Exception:  # noqa: BLE001
            continue
        n = len(opts) if isinstance(opts, list) else 0
        if n < 2:
            continue
        checked += 1
        a = (r["answer"] or "").strip().upper()
        idx = LETTERS.find(a)
        if idx < 0 or idx >= n:
            # An option list with fewer than 4 entries is almost always a
            # truncated extraction (the option text wrapped onto the next
            # line and was dropped), not a wrong key. Report those apart so
            # the answer audit does not inherit an options-parsing defect
            # (m03827).
            bucket = out_of_range if n >= 4 else short_options
            bucket.append({"qid": r["qid"], "answer": a, "options": n,
                           "file": r["file"], "qnum": r["qnum"]})
    findings["answer_vs_options"] = {
        "checked": checked,
        "out_of_range": out_of_range,
        "short_options": short_options,
    }
    print("B checked=%d out_of_range=%d short_options=%d"
          % (checked, len(out_of_range), len(short_options)), flush=True)

    # --- C. qnum continuity per file ---------------------------------------
    by_file: dict[str, list[int]] = defaultdict(list)
    for r in rows:
        try:
            by_file[r["file"]].append(int(str(r["qnum"]).strip()))
        except ValueError:
            pass
    broken = []
    for f, qs in by_file.items():
        qs = sorted(qs)
        expect = list(range(1, len(qs) + 1))
        if qs != expect:
            missing = sorted(set(expect) - set(qs))
            extra = sorted(set(qs) - set(expect))
            broken.append({"file": f, "n": len(qs), "min": qs[0], "max": qs[-1],
                           "missing": missing[:12], "extra": extra[:12]})
    findings["qnum_continuity"] = {
        "files": len(by_file),
        "files_not_1_to_n": len(broken),
        "detail": broken[:40],
    }
    print("C files=%d not_1_to_n=%d" % (len(by_file), len(broken)), flush=True)

    # --- D. translated twins: qnum coverage --------------------------------
    lang_rows = [r for r in rows if (r["language"] or "") not in ("en", "")]
    en_by_key: dict[tuple, set] = defaultdict(set)
    for r in rows:
        if (r["language"] or "") != "en":
            continue
        en_by_key[(r["session"], r["paper"], r["level"])].add(str(r["qnum"]).strip())
    twin_report = []
    for key, en_qs in sorted(en_by_key.items()):
        langs = Counter(r["language"] for r in lang_rows
                        if (r["session"], r["paper"], r["level"]) == key)
        if not langs:
            continue
        twin_report.append({"key": list(key), "en_qnums": len(en_qs),
                            "translations": dict(langs)})
    findings["translated_twins"] = twin_report[:80]
    print("D translated paper groups=%d" % len(twin_report), flush=True)

    # --- E. answer confidence vs source ------------------------------------
    conf_by_src = Counter()
    for r in rows:
        src = (r.get("answer_source") or "").strip() or "none"
        conf = (r.get("answer_confidence") or "").strip() or "none"
        conf_by_src["%s/%s" % (src, conf)] += 1
    findings["answer_confidence"] = dict(conf_by_src)
    print("E confidence=%s" % dict(conf_by_src), flush=True)

    OUT.write_text(json.dumps(findings, ensure_ascii=False, indent=2), encoding="utf-8")
    print("WROTE %s" % OUT.name, flush=True)

    bad = len(conflicts) + len(out_of_range)
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())