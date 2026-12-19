"""V2 question segmentation kernel — Layer 0-2 of the viable architecture.

Truth source = PAGE GEOMETRY, not pdftotext's 1-D character stream.

  Layer 0  pypdfium2 renders each page to a bitmap; pdfplumber extracts every
           character with (x0, top, size, fontname, bold); vector-graphic
           density decides whether a question needs VLM transcription.
  Layer 1  high-recall question-head candidates across THREE anchor families
           (IB "12." / iBLaurel "Q3." / Smashing "Q# 194"), then a Viterbi
           decode of the strictly-increasing integer sequence 1..N. The
           sequence prior is what kills the noise (page numbers, marks,
           copyright codes, reference tails) instead of a fragile rule.
  Layer 2  crop the exact (page, y0)-(page, y1) region from the bitmap and
           rebuild the in-region native text. Both are stored per question so
           a VLM can later transcribe the crop with correct reading order.

Output (data/v2/):
  BOUNDARIES.csv / .jsonl   one row per question, with page+bbox provenance
  crops/<stem>/qNNN.png     optional --crops
  NATIVE_TEXT.jsonl         the (imperfect) native text track, for cross-check
  SEGMENT_V2_STATS.json     corpus summary

Usage:
  .venv/Scripts/python.exe scripts/segment_v2.py --file "Chemistry paper 1 TZ1 HL_d55b1957.pdf" --crops
  .venv/Scripts/python.exe scripts/segment_v2.py --sample 8 --crops
  .venv/Scripts/python.exe scripts/segment_v2.py --all
"""
import sys, csv, json, re, time, collections, argparse
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
import pdfplumber
import pypdfium2 as pdfium

ap = argparse.ArgumentParser()
ap.add_argument("--file", default="")
ap.add_argument("--sample", type=int, default=0, help="stratified N files")
ap.add_argument("--all", action="store_true")
ap.add_argument("--crops", action="store_true")
ap.add_argument("--scale", type=float, default=2.0)
ap.add_argument("--out-dir", default="data/v2", help="isolate full-corpus runs from the verified PoC")
a = ap.parse_args()
V2 = Path(a.out_dir)
if not V2.is_absolute():
    V2 = ROOT / V2
V2.mkdir(parents=True, exist_ok=True)

MAN = list(csv.DictReader(open(D / "PDF_MANIFEST.csv", encoding="utf-8-sig", newline="")))
# m-bio: 生物项目没有旧 v1 文本管线的 QUESTIONS.csv；old_rows 仅作对照，缺失按 0。
_qold_path = D / "QUESTIONS.csv"
QOLD = (list(csv.DictReader(open(_qold_path, encoding="utf-8-sig", newline="")))
        if _qold_path.exists() else [])
old_by_file = collections.defaultdict(int)
for r in QOLD:
    old_by_file[r["file"]] += 1
by_name = {m["filename"]: m for m in MAN}

def find(fname):
    p = D / "pdfs" / by_name.get(fname, {}).get("source", "") / fname
    if p.exists():
        return p
    for p in (D / "pdfs").rglob(fname):
        return p
    return None

# ------------------------------------------------------------------ Layer 0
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

# ------------------------------------------------- Layer 1: anchor families
# Each family maps a line head -> question number. Tried independently; the
# family whose Viterbi chain is longest (then lowest cost) wins.
FAMILIES = {
    "ib_num": re.compile(r"^(\d{1,2})\s*[.)]"),
    "ib_q":   re.compile(r"^Q\s*(\d{1,3})\s*[.)]", re.I),
    "ib_qhash": re.compile(r"^Q\s*#\s*(\d{1,3})\b", re.I),
}

SEC_RX = re.compile(r"^([A-Z])\s*(\d{1,2})\s*[.)]")

# m04210: iBLaurel handouts carry the practice questions AND their worked
# answers in the same PDF, both written as "NN." lines, and the answer block is
# the LONGER chain -- so the plain Viterbi happily segments the answer key and
# every stem ends up holding an answer. When a handout has a
# "N Practice questions" header followed by an "N Answers & mark-scheme notes"
# header, question heads must come from the practice section only.
# Section headings only ("11 Answers & mark-scheme notes"), never body text:
# the intro line "Full answers and mark-scheme notes follow in Section 11"
# sits on the practice page itself and would otherwise hide every candidate.
PRACTICE_RX = re.compile(r"^\s*\d{1,2}\s+practice\s+questions\b", re.I)
ANSWERS_RX = re.compile(r"^\s*\d{1,2}\s+answers?\s*(?:&|and)\s*mark[\s-]?scheme", re.I)


def answer_zone(all_lines):
    """First answer-section page of an iBLaurel handout, else (None, None)."""
    prac = ans = None
    for pi, lines in enumerate(all_lines, start=1):
        for l in lines:
            if prac is None and PRACTICE_RX.search(l["text"]) and l["size"] >= 9.0:
                prac = pi
            if prac and ans is None and pi >= prac and ANSWERS_RX.search(l["text"]):
                ans = pi
    if prac is None or ans is None:
        return None, None
    return prac, set(range(ans, len(all_lines) + 1))

def section_chain(all_lines):
    """Option papers (A1, A2 … B1 … G5) restart numbering inside each section.

    The plain Viterbi decoder needs one strictly increasing 1..N run, so those
    papers score 0.  Here the section letter supplies the outer order: sort by
    (letter first-appearance, number) and relabel the result 1..N.
    """
    raw = []
    for pi, lines in enumerate(all_lines, start=1):
        for l in lines:
            m = SEC_RX.match(l["text"])
            if not m:
                continue
            if l["x0"] > 95 or not (8.0 <= l["size"] <= 14.0):
                continue
            raw.append({"page": pi, "top": l["top"], "size": l["size"],
                        "bold": l["bold"], "x0": l["x0"],
                        "sec": m.group(1), "n": int(m.group(2)),
                        "head": l["text"][:48]})
    if not raw:
        return [], 0.0
    order = {}
    for c in raw:
        order.setdefault(c["sec"], len(order))
    seen, keep = set(), []
    for c in raw:                      # first occurrence of each (section, n)
        k = (c["sec"], c["n"])
        if k in seen:
            continue
        seen.add(k)
        keep.append(c)
    keep.sort(key=lambda c: (order[c["sec"]], c["n"]))
    chain = []
    for c in keep:                     # keep the monotone subsequence
        if chain and (order[c["sec"]], c["n"]) <= (order[chain[-1]["sec"]], chain[-1]["n"]):
            continue
        chain.append(c)
    for i, c in enumerate(chain, start=1):
        c["n"] = i
    return chain, 0.0

# m06707: IB Math papers print question heads as "N... [Maximum mark: X]".
# In the text layer the even-numbered heads often lose their "N." prefix,
# leaving only "[Maximum mark: X]".  The numeric Viterbi therefore sees a
# broken 1,3,5,... sequence and scores 0-1 questions.  Treat every standalone
# Maximum-mark line as one question and renumber 1..N in page order; skip the
# cover line "... maximum mark for this examination paper is [...]".
MAXMARK_RX = re.compile(r"\[\s*maximum\s+mark\s*:\s*\d+\s*\]", re.I)

def maxmark_chain(all_lines):
    raw = []
    for pi, lines in enumerate(all_lines, start=1):
        for l in lines:
            t = l["text"]
            if "examination paper" in t.lower() or not MAXMARK_RX.search(t):
                continue
            raw.append({"page": pi, "top": l["top"], "size": l["size"],
                        "bold": l["bold"], "x0": l["x0"], "n": 0,
                        "head": t[:48]})
    if not raw:
        return [], 0.0
    raw.sort(key=lambda c: (c["page"], c["top"]))
    chain = []
    for c in raw:
        if (chain and c["page"] == chain[-1]["page"]
                and abs(c["top"] - chain[-1]["top"]) < 8):
            continue
        chain.append(c)
    for i, c in enumerate(chain, start=1):
        c["n"] = i
    return chain, 0.0

def candidates(all_lines, rx, nmax):
    cands = []
    for pi, lines in enumerate(all_lines, start=1):
        for l in lines:
            m = rx.match(l["text"])
            if not m:
                continue
            n = int(m.group(1))
            if not (1 <= n <= nmax) or l["x0"] > 90 or not (8.0 <= l["size"] <= 14.0):
                continue
            score = (2.0 if l["bold"] else 0.0) + (1.5 if l["x0"] < 55 else 0.0) \
                    + (1.0 if re.match(r"^(?:Q\s*#?\s*)?\d{1,3}\s*[.)]?\s*$", l["text"], re.I) else 0.0) \
                    + (0.5 if l["size"] >= 10.5 else 0.0)
            cands.append({"page": pi, "top": l["top"], "n": n,
                          "size": l["size"], "bold": l["bold"], "score": score,
                          "head": l["text"][:48]})
    return cands

def decode(cands, nmax=60):
    """Longest strictly-increasing (page,top) path with numbers exactly 1..N."""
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
        return [], 0.0
    terminal.sort(key=lambda x: (-x[1], x[0]))
    cost, N, j = terminal[0]
    chain = []
    while j >= 0:
        chain.append(cands[j])
        key = next(((n, jj) for (n, jj), v in best.items() if jj == j and v[1] >= 0), None)
        j = best[key][1] if key else -1
    chain.reverse()
    return chain, cost

def best_family(all_lines):
    best = (None, [], 1e18)
    _prac, _drop = answer_zone(all_lines)   # m04210
    for fam, rx in FAMILIES.items():
        cs = candidates(all_lines, rx, nmax=60)
        if _drop:
            cs = [c for c in cs if c["page"] not in _drop]
        ch, cost = decode(cs)
        # prefer longer chain; tie-break by lower normalised cost
        key = (-len(ch), cost / max(1, len(ch)))
        if key < (-len(best[1]), best[2] / max(1, len(best[1]))):
            best = (fam, ch, cost)
    # Option papers (A1/B1/… sections) restart numbering per section, so the
    # 1..N Viterbi above always returns an empty chain for them. Fall back to
    # the section-ordered chain when it yields strictly more questions.
    sch, scost = section_chain(all_lines)
    if _drop:
        sch = [c for c in sch if c["page"] not in _drop]
    if len(sch) > len(best[1]):
        best = ("ib_section", sch, scost)
    # m06707: Math papers whose even heads lose the "N." prefix.
    mch, mcost = maxmark_chain(all_lines)
    if _drop:
        mch = [c for c in mch if c["page"] not in _drop]
    if len(mch) > len(best[1]):
        best = ("ib_maxmark", mch, mcost)
    return best

# -------------------------------------------------------------- Layer 2
def in_region_text(all_chars, c, nxt, page_h, pages):
    p0, y0 = c["page"], c["top"]
    p1, y1 = (nxt["page"], nxt["top"]) if nxt else (p0, page_h)
    out = []
    for pi in range(p0, min(p1, pages) + 1):
        lo = y0 if pi == p0 else 0
        hi = y1 if pi == p1 else 10 ** 9
        rows = collections.defaultdict(list)
        for ch in all_chars[pi - 1]:
            if lo - 1 <= ch["top"] < hi - 1:
                rows[round(ch["top"], 0)].append(ch)
        for top in sorted(rows):
            cs = sorted(rows[top], key=lambda x: x["x0"])
            out.append("".join(x["text"] for x in cs))
    t = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return re.sub(r"[^\S\n]{2,}", " ", t)

def gfx_in_region(pages_obj, c, nxt, page_h):
    """Vector-graphic objects whose centre falls inside the region."""
    p0, y0 = c["page"], c["top"]
    p1, y1 = (nxt["page"], nxt["top"]) if nxt else (p0, page_h)
    n = 0
    for pi in range(p0, min(p1, len(pages_obj)) + 1):
        p = pages_obj[pi - 1]
        lo = y0 if pi == p0 else 0
        hi = y1 if pi == p1 else 10 ** 9
        for obj in list(p.curves) + list(p.edges) + list(p.rects) + list(p.images):
            cy = (obj.get("top", 0) + obj.get("bottom", 0)) / 2
            if lo - 1 <= cy < hi - 1:
                n += 1
    return n

def process(fname, do_crops):
    path = find(fname)
    if not path:
        return {"file": fname, "found": False}
    t0 = time.time()
    with pdfplumber.open(str(path)) as pdf:
        pages = len(pdf.pages)
        page_h = pdf.pages[0].height
        all_lines = [char_lines(p) for p in pdf.pages]
        all_chars = [p.chars for p in pdf.pages]
        pobj = pdf.pages
        fam, chain, cost = best_family(all_lines)
        rows, gfx_counts = [], []
        for k, c in enumerate(chain):
            nxt = chain[k + 1] if k + 1 < len(chain) else None
            txt = in_region_text(all_chars, c, nxt, page_h, pages)
            g = gfx_in_region(pobj, c, nxt, page_h) if do_crops else 0
            gfx_counts.append(g)
            rows.append({
                "file": fname, "qnum": c["n"],
                "page_start": c["page"], "y_start": c["top"],
                "page_end": nxt["page"] if nxt else c["page"],
                "y_end": nxt["top"] if nxt else page_h,
                "head_bold": c["bold"], "head_size": c["size"],
                "n_chars_native": len(txt),
                "n_gfx_objects": g,
                "needs_vlm": bool(g > 0 or "\ufffd" in txt or len(txt) < 40),
                "native_text": txt,
                "anchor_family": fam,
            })
    if do_crops and chain:
        cdir = V2 / "crops" / re.sub(r"[^A-Za-z0-9_.-]", "_", fname)[:56]
        cdir.mkdir(parents=True, exist_ok=True)
        pdoc = pdfium.PdfDocument(str(path))
        for r in rows:
            # A question may span several pages (Paper 2 extended response).
            # Slice every page in [page_start, page_end] and CONCATENATE the
            # slices vertically, so the VLM receives one continuous image.
            slices = []
            for pno in range(r["page_start"], min(r["page_end"], len(pdoc)) + 1):
                pil = pdoc[pno - 1].render(scale=a.scale).to_pil()
                W, H = pil.size
                y0 = max(0, int((r["y_start"] if pno == r["page_start"] else 0)
                                / page_h * H) - 8)
                y1 = min(H, int((r["y_end"] if pno == r["page_end"] else page_h)
                                / page_h * H))
                if y1 <= y0:
                    y1 = min(H, y0 + 420)
                slices.append(pil.crop((0, y0, W, y1)))
            if not slices:
                continue
            if len(slices) == 1:
                canvas = slices[0]
            else:
                from PIL import Image
                CW = max(s.width for s in slices)
                CH = sum(s.height for s in slices)
                canvas = Image.new("RGB", (CW, CH), "white")
                y = 0
                for s in slices:
                    canvas.paste(s, (0, y)); y += s.height
            canvas.save(str(cdir / ("q%03d.png" % r["qnum"])))
    return {
        "file": fname, "found": True, "pages": pages,
        "anchor_family": fam, "chain_len": len(chain),
        "perfect_1_to_N": bool(chain) and [c["n"] for c in chain] == list(range(1, len(chain) + 1)),
        "old_rows": old_by_file.get(fname, 0),
        "n_needs_vlm": sum(1 for r in rows if r["needs_vlm"]),
        "n_gfx_questions": sum(1 for g in gfx_counts if g > 0),
        "secs": round(time.time() - t0, 2),
        "rows": rows,
    }

# ------------------------------------------------------------------ driver
def main():
    files = []
    if a.file:
        files = [a.file]
    elif a.all:
        files = sorted({m["filename"] for m in MAN if m["kind"] == "pdf"})
    elif a.sample:
        # stratified across sources
        by = collections.defaultdict(list)
        for m in MAN:
            if m["kind"] == "pdf":
                by[m["source"]].append(m["filename"])
        i = 0
        while len(files) < a.sample:
            added = False
            for s in sorted(by):
                if i < len(by[s]):
                    files.append(by[s][i]); added = True
                    if len(files) >= a.sample:
                        break
            if not added:
                break
            i += 1
    else:
        files = []  # m-bio: 默认空，强制显式 --file/--sample/--all

    all_rows, summary = [], []
    for idx, f in enumerate(files, 1):
        try:
            r = process(f, a.crops)
        except Exception as e:  # m06730: one corrupt scan must not kill the whole run
            print("[%d/%d] %-56s FAILED %s: %s" % (
                idx, len(files), f[:56], type(e).__name__, str(e)[:70]), flush=True)
            summary.append({"file": f, "found": True,
                            "failed": type(e).__name__, "anchor_family": None,
                            "chain_len": 0, "perfect_1_to_N": False,
                            "n_needs_vlm": 0, "n_gfx_questions": 0, "secs": 0})
            continue
        rows = r.pop("rows", [])
        all_rows.extend(rows)
        summary.append(r)
        print("[%d/%d] %-56s fam=%-9s chain=%-3s perfect=%-5s needsVLM=%-3s gfxQ=%-3s %.1fs" % (
            idx, len(files), f[:56], r.get("anchor_family"), r.get("chain_len"),
            r.get("perfect_1_to_N"), r.get("n_needs_vlm"), r.get("n_gfx_questions"),
            r.get("secs", 0)), flush=True)

    FIELDS = ["file", "qnum", "page_start", "y_start", "page_end", "y_end",
              "head_bold", "head_size", "n_chars_native", "n_gfx_objects",
              "needs_vlm", "anchor_family", "native_text"]
    def guard(v):
        s = "" if v is None else str(v)
        return ("'" + s) if s[:1] in ("=", "+", "-", "@") else s
    with open(V2 / "BOUNDARIES.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f); w.writerow(FIELDS)
        for r in all_rows:
            w.writerow([guard(r.get(k, "")) for k in FIELDS])
    with open(V2 / "BOUNDARIES.jsonl", "w", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps({k: r.get(k) for k in FIELDS}, ensure_ascii=False) + "\n")
    with open(V2 / "NATIVE_TEXT.jsonl", "w", encoding="utf-8") as f:
        for r in all_rows:
            f.write(json.dumps({"file": r["file"], "qnum": r["qnum"],
                                "text": r["native_text"]}, ensure_ascii=False) + "\n")
    stats = {
        "files": len(summary), "files_ok": sum(1 for r in summary if r.get("found")),
        "total_questions": len(all_rows),
        "perfect_files": sum(1 for r in summary if r.get("perfect_1_to_N")),
        "needs_vlm": sum(1 for r in all_rows if r["needs_vlm"]),
        "with_graphics": sum(1 for r in all_rows if r["n_gfx_objects"] > 0),
        "by_family": dict(collections.Counter(r.get("anchor_family") for r in summary)),
        "crops": a.crops,
    }
    json.dump(stats, open(V2 / "SEGMENT_V2_STATS.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    json.dump(summary, open(V2 / "SEGMENT_V2_FILES.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("\n=== SEGMENT V2 ===")
    print(json.dumps(stats, ensure_ascii=False, indent=1))
    print("WROTE data/v2/BOUNDARIES.csv  (%d rows)" % len(all_rows))


if __name__ == "__main__":
    main()
