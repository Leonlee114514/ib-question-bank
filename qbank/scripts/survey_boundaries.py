"""Corpus-wide feasibility survey for the V2 segmentation kernel.

For EVERY question-bearing PDF in the corpus, run the exact production kernel
(high-recall font-geometry candidates -> Viterbi decode of the strictly
increasing 1..N sequence) and report how often it yields a perfect boundary
chain, how much candidate noise it discards, and where it fails.

This is the number that decides whether the architecture is viable at scale,
not a single hand-picked 21-page paper. Output: data/BOUNDARY_SURVEY.json.

Usage:
  .venv/Scripts/python.exe scripts/survey_boundaries.py            # all files
  .venv/Scripts/python.exe scripts/survey_boundaries.py --limit 60 # quick
"""
import sys, csv, json, re, time, collections, argparse
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
import pdfplumber

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=0)
a = ap.parse_args()

Q = list(csv.DictReader(open(D / "QUESTIONS.csv", encoding="utf-8-sig", newline="")))
# one record per (source, file, doc_type); doc_type tells us what the file is
files = {}
for r in Q:
    k = (r["source"], r["file"], r["doc_type"])
    files.setdefault(k, 0)
    files[k] += 1
rows = [{"source": s, "file": f, "doc_type": t, "old_rows": n}
        for (s, f, t), n in files.items()]
rows.sort(key=lambda x: x["file"])
if a.limit:
    # stratified: rotate doc_types so a small --limit still covers all families
    by = collections.defaultdict(list)
    for r in rows:
        by[r["doc_type"]].append(r)
    picked, i = [], 0
    while len(picked) < a.limit:
        added = False
        for t in sorted(by):
            if i < len(by[t]):
                picked.append(by[t][i]); added = True
                if len(picked) >= a.limit:
                    break
        if not added:
            break
        i += 1
    rows = picked

def find(fname):
    for p in (D / "pdfs").rglob(fname):
        return p
    return None

def char_lines(page):
    buckets = {}
    for c in page.chars:
        buckets.setdefault(round(c["top"], 0), []).append(c)
    lines = []
    for top, cs in sorted(buckets.items()):
        cs.sort(key=lambda c: c["x0"])
        head = [c for c in cs if c["text"].strip()][:4]
        lines.append({
            "top": top, "x0": round(cs[0]["x0"], 1),
            "size": round(head[0]["size"], 1) if head else 0,
            "bold": any(bool(re.search(r"bold|heavy|black", c["fontname"], re.I)) for c in head),
            "text": re.sub(r"\s+", " ", "".join(c["text"] for c in cs)).strip(),
        })
    return lines

CAND = re.compile(r"^(\d{1,2})\s*[.)]")

def candidates(all_lines):
    cands = []
    for pi, lines in enumerate(all_lines, start=1):
        for l in lines:
            m = CAND.match(l["text"])
            if not m:
                continue
            n = int(m.group(1))
            if not (1 <= n <= 60) or l["x0"] > 90 or not (8.0 <= l["size"] <= 14.0):
                continue
            score = (2.0 if l["bold"] else 0.0) + (1.5 if l["x0"] < 55 else 0.0) \
                    + (1.0 if re.match(r"^\d{1,2}\s*[.)]\s*$", l["text"]) else 0.0) \
                    + (0.5 if l["size"] >= 10.5 else 0.0)
            cands.append({"page": pi, "top": l["top"], "n": n, "score": score})
    return cands

def decode(cands, nmax=60):
    by_num = {}
    for i, c in enumerate(cands):
        by_num.setdefault(c["n"], []).append(i)
    pos = [(c["page"], c["top"]) for c in cands]
    best = {}
    for i in by_num.get(1, []):
        best[(1, i)] = (0.0, -1)
    for n in range(2, nmax + 1):
        for j in by_num.get(n, []):
            pj = pos[j]; bc, bp = 1e18, -1
            for i in by_num.get(n - 1, []):
                if (n - 1, i) not in best or pj <= pos[i]:
                    continue
                gap = (pj[0] - pos[i][0]) * 1000 + (pj[1] - pos[i][1])
                cost = best[(n - 1, i)][0] + abs(gap - 120) / 1000.0 - cands[j]["score"]
                if cost < bc:
                    bc, bp = cost, i
            if bp >= 0:
                best[(n, j)] = (bc, bp)
    terminal = [(v[0], n, j) for (n, j), v in best.items()
                if not any(k[0] == n + 1 for k in best)]
    if not terminal:
        return []
    terminal.sort(key=lambda x: (-x[1], x[0]))
    _, N, j = terminal[0]
    nums = []
    while j >= 0:
        nums.append(cands[j]["n"])
        key = next(((n, jj) for (n, jj), v in best.items() if jj == j and v[1] >= 0), None)
        j = best[key][1] if key else -1
    return list(reversed(nums))

t0 = time.time()
out = []
for idx, r in enumerate(rows, 1):
    path = find(r["file"])
    rec = dict(r)
    if not path:
        rec["found"] = False
        out.append(rec); continue
    try:
        with pdfplumber.open(str(path)) as pdf:
            n_pages = len(pdf.pages)
            all_lines = [char_lines(p) for p in pdf.pages]
            n_chars = sum(len(p.chars) for p in pdf.pages)
        cands = candidates(all_lines)
        nums = decode(cands)
        rec.update({
            "found": True, "pages": n_pages, "n_chars": n_chars,
            "candidates": len(cands), "chain_len": len(nums),
            "perfect_1_to_N": bool(nums) and nums == list(range(1, len(nums) + 1)),
            "noise_ratio": round(1 - len(nums) / len(cands), 3) if cands else None,
            "text_layer": n_chars > 200,
        })
    except Exception as e:
        rec.update({"found": True, "error": str(e)[:120]})
    out.append(rec)
    if idx % 25 == 0:
        print("  ...%d/%d  %.1fs" % (idx, len(rows), time.time() - t0), flush=True)

secs = time.time() - t0
ok = [r for r in out if r.get("found") and "error" not in r]
textlayer = [r for r in ok if r.get("text_layer")]
qp = [r for r in textlayer if r["doc_type"] in ("question_paper", "practice")]
perfect_qp = [r for r in qp if r["perfect_1_to_N"]]
summary = {
    "files_total": len(out), "files_ok": len(ok),
    "files_with_text_layer": len(textlayer),
    "question_paper_files": len(qp),
    "question_paper_perfect_chain": len(perfect_qp),
    "question_paper_perfect_rate": round(len(perfect_qp) / len(qp), 4) if qp else None,
    "question_paper_mean_noise": round(sum(r["noise_ratio"] or 0 for r in qp) / len(qp), 4) if qp else None,
    "by_doc_type": {},
    "secs": round(secs, 1),
}
for t in sorted(set(r["doc_type"] for r in ok)):
    g = [r for r in ok if r["doc_type"] == t]
    summary["by_doc_type"][t] = {
        "files": len(g),
        "text_layer": sum(1 for r in g if r.get("text_layer")),
        "perfect": sum(1 for r in g if r["perfect_1_to_N"]),
        "mean_noise": round(sum(r["noise_ratio"] or 0 for r in g) / len(g), 3),
    }
json.dump({"summary": summary, "files": out},
          open(D / "BOUNDARY_SURVEY.json", "w", encoding="utf-8"),
          ensure_ascii=False, indent=1)
print("\n=== CORPUS SURVEY (%d files, %.1fs) ===" % (len(out), secs))
print(json.dumps(summary, ensure_ascii=False, indent=1))
print("WROTE data/BOUNDARY_SURVEY.json")
