"""Layer 3 - faithful VLM transcription of one cropped question image.

The crop comes from segment_v2.py (data/v2full/crops/<stem>/qNNN.png). A vision
model reads it in natural human reading order and emits STRUCTURED JSON. The
`structures` field is DISABLED (always []): no OCSR / RDKit canonicalize
validator exists in this pipeline, so machine-readable SMILES are forbidden.
The cropped bitmap is the ONLY authoritative structure record; every row
carrying a drawn structure is marked structure_mode=unsupported_structure.

Validation gate (temperature=0 alone does NOT stop hallucination):
  * guided decoding - `format` carries the full RESPONSE_SCHEMA as a JSON
    Schema dict, enforced by Ollama 0.40.13 as real constrained decoding
    (verified: an adversarial prompt demanding a STRING `n` still returned an
    INTEGER). `structures` has maxItems:0, so SMILES cannot be emitted at all.
  * pydantic Transcript (extra=forbid) re-validates every record.
  * latex_lint checks formula brace/bracket/dollar balance.
  * RDKit canonicalize is a NO-OP here - structures are hard-disabled, so
    there is no SMILES to validate. It becomes mandatory in Phase-2 when OCSR
    (MolScribe/DECIMER) is added under WSL2 aarch64; until then crop_bitmap is
    the sole structure truth.
  * a record failing extraction/validation is retried (tries=2); after
    exhausting retries it is flagged needs_review and written to
    REVIEW_QUEUE.jsonl (the manual / low-confidence queue), never silently
    into the bank.

Backend: Ollama /api/chat with qwen2.5vl:7b on the local Blackwell GPU.
Resume: re-run the same command; completed images are skipped via _meta.image.
Full corpus: --v2-dir data/v2full --all-crops --workers 2
"""
import sys, json, base64, argparse, urllib.request, time, os, threading, csv
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from pydantic import BaseModel, ConfigDict, Field, ValidationError
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parents[1]

def relpath(p):
    """相对项目根的路径（洗白后形态）；绝对路径与相对路径都兼容。"""
    try:
        return Path(p).resolve().relative_to(ROOT).as_posix()
    except (ValueError, OSError):
        return str(p).replace(chr(92), "/")

D = ROOT / "data"
OLLAMA = "http://127.0.0.1:11434/api/chat"
V2 = D / "v2"
_HINTS = {}

# --- 1) guided-decoding schema (Ollama `format` accepts a JSON Schema dict). ---
# T2 adversarial probe: prompt demanded n="seven" (string) while schema says
# integer -> model still returned {"n":7,...}. This is real constrained decoding,
# not the weak `format:"json"` mode. No vLLM needed on this box.
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "qnum": {"type": ["integer", "null"]},
        "stem": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "formulas": {"type": "array", "items": {"type": "string"}},
        "structures": {"type": "array", "items": {"type": "string"},
                       "maxItems": 0},
        "structure_captions": {"type": "array", "items": {"type": "string"}},
        "chart": {"type": "string"},
        "marks": {"type": "string"},
        "has_visual": {"type": "boolean"},
        "confidence": {"type": "number"},
        "notes": {"type": "string"},
    },
    "required": ["qnum", "stem", "options", "formulas", "structures",
                 "structure_captions", "chart", "marks", "has_visual",
                 "confidence", "notes"],
    "additionalProperties": False,
}

# --- 2) pydantic contract (independent of Ollama; extra=forbid) ---
class Transcript(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qnum: int | None = None
    stem: str = ""
    options: list[str] = Field(default_factory=list)
    formulas: list[str] = Field(default_factory=list)
    structures: list[str] = Field(default_factory=list)
    structure_captions: list[str] = Field(default_factory=list)
    chart: str = ""
    marks: str = ""
    has_visual: bool = False
    confidence: float = 0.0
    notes: str = ""

PROSE_PREFIXES = ("A ", "The ", "This ", "It ", "In ", "For ", "When ",
                  "Which ", "What ", "How ", "Because ")
SMILES_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                   "0123456789@+-[]()=#/%.*:")

# A record can PASS the schema yet still be garbage: the model may self-report
# near-zero confidence, or the "stem" may be a Smashing compilation navigation
# header / markscheme fragment rather than a question. temperature=0 + guided
# decoding cannot prevent this. Route such rows to the manual / low-confidence
# REVIEW_QUEUE (after the retry loop) instead of the bank. [m02013]
LOW_CONF = 0.2
FRAG_MARKERS = ("IB Chem/", "/Paper 2 Section", "/Paper 1 Section",
                "Mark Scheme", "Section A/Higher", "Q# ")


def looks_fragment(stem):
    s = str(stem or "")
    if s.count("/") >= 3 and ("IB Chem" in s or "Paper" in s):
        return True
    return any(m in s for m in FRAG_MARKERS)

PROMPT = """You are transcribing ONE exam question from a cropped page image.
The image is the ONLY truth source. Read it in natural top-to-bottom reading
order. Reproduce the question faithfully, including any graph, spectrum,
molecular structure, table, or formula you can SEE.

Return ONLY a JSON object (no markdown fence) with these keys:
{
  "qnum": <integer or null>,
  "stem": "<full question text, verbatim>",
  "options": ["A. ...", "B. ...", ...] or [],
  "formulas": ["<LaTeX or plain-text reaction/equation/expression WITH real symbols>", ...],
  "structures": [],
  "structure_captions": ["<readable plain-language name of each DRAWN structure, e.g. 'propan-2-ol skeleton', 'C=C with Br and Cl substituents'>", ...],
  "chart": "<describe any spectrum/graph/diagram: axes, scale, peaks, labels>",
  "marks": "<[N] or '(a) [2]' etc, or empty>",
  "has_visual": true/false,
  "confidence": <0.0-1.0>,
  "notes": "<anything ambiguous, or empty>"
}
CRITICAL STRUCTURE RULE: "structures" MUST be an empty array. NEVER emit
SMILES, InChI, or any machine-readable chemical notation. This pipeline has NO
OCSR model (MolScribe/DECIMER/OSRA) and NO RDKit canonicalize validator, so any
SMILES you invent would be unverifiable and wrong. The cropped image itself is
the authoritative structure record; describe drawn structures only in plain
English in "structure_captions". Put chemical formulas/equations in "formulas",
and NEVER put prose sentences into "formulas".
Other rules: do NOT guess content that is not visible. Do NOT merge the next
question (this crop already ends at the next question boundary). Keep chemical
formulas with real subscripts where possible (e.g. CH3COOCH3). For a 1H-NMR
spectrum, report the ppm scale direction and the position/height of every peak."""


def ollama_chat(model, image_b64, timeout=300):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": PROMPT, "images": [image_b64]}],
        "stream": False,
        "format": RESPONSE_SCHEMA,          # guided decoding, not "json"
        "options": {"temperature": 0, "num_predict": 1800},
    }
    req = urllib.request.Request(
        OLLAMA, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def parse_json(s):
    s = s.strip()
    if "```" in s:
        s = s.replace("```json", "").replace("```", "").strip()
    i, j = s.find("{"), s.rfind("}")
    if i >= 0 and j > i:
        s = s[i:j + 1]
    try:
        return json.loads(s)
    except json.JSONDecodeError:
        pass
    # Salvage a generation truncated mid-string by num_predict: progressively
    # cut back to the last complete boundary and close the object/brackets.
    for cut in range(len(s), max(0, len(s) - 4000), -1):
        cand = s[:cut]
        if cand.count('"') % 2 == 1:
            cand += '"'
        cand = cand.rstrip().rstrip(",")
        opens = cand.count("{") - cand.count("}")
        arrs = cand.count("[") - cand.count("]")
        cand += "]" * max(0, arrs) + "}" * max(0, opens)
        try:
            obj = json.loads(cand)
            if "stem" in obj:
                return obj
        except Exception:
            continue
    raise ValueError("unrecoverable truncated JSON (%d chars)" % len(s))


def img_b64(path):
    """Encode crop for the VLM with aspect normalisation.

    qwen2.5vl's vision encoder rejects non-standard aspect ratios:
      * ultra-short strips (h~50px, a data-book ToC row) -> HTTP 500
      * tall stitched cross-page crops (h>2400px)         -> HTTP 400
    Pad short strips onto a white canvas up to MIN_H, then down-scale tall /
    huge crops to h<=2048 and <=6M pixels. Verified on the 6 degraded
    REVIEW_QUEUE images (3 short + 3 tall).
    """
    from PIL import Image
    import io
    im = Image.open(path).convert("RGB")
    w, h = im.size
    MIN_H = 160
    if h < MIN_H:
        canvas = Image.new("RGB", (w, MIN_H), "white")
        canvas.paste(im, (0, (MIN_H - h) // 2))
        im = canvas
        w, h = im.size
    scale = min(1.0, 2048.0 / max(1, h), (6_000_000.0 / max(1, w * h)) ** 0.5)
    if scale < 1.0:
        im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def latex_lint(formulas):
    """Return a list of problems (empty = clean). Guards against truncated LaTeX
    that guided decoding cannot detect (the schema only enforces the TYPE).
    Only dollar-sign pairs and curly braces are structural. Bare square
    brackets are NOT counted (legitimate in chemistry: complex ions, mark
    labels). Delimiter-word counting was removed too (round-4b): common
    chemistry arrow commands start with those same words, so counting them
    produced false imbalance verdicts on real equations; the pre-fix red loop
    caught this. Dollar / brace checks alone still catch truncated LaTeX."""
    problems = []
    for f in formulas:
        s = str(f)
        if s.count("$") % 2:
            problems.append("odd $-count: " + s[:48])
        if s.count("{") != s.count("}"):
            problems.append("brace imbalance: " + s[:48])
    return problems


def validate_contract(obj):
    """Hard validation gate. Raise ValueError on ANY breach; return obj unchanged.
    Runs AFTER extraction, BEFORE normalize_rec, so a bad model output is caught
    by the retry loop instead of leaking a hallucinated record into the bank."""
    try:
        tx = Transcript.model_validate(obj)
    except ValidationError as e:
        raise ValueError("pydantic: " + str(e)[:220])
    if tx.structures:
        raise ValueError("structures non-empty (SMILES unverifiable, no OCSR/RDKit)")
    probs = latex_lint(tx.formulas)
    if probs:
        raise ValueError("latex_lint: " + "; ".join(probs[:3]))
    if not tx.stem.strip():
        raise ValueError("empty stem")
    try:
        cval = float(tx.confidence)
    except (TypeError, ValueError):
        cval = 0.0
    if cval < LOW_CONF:
        raise ValueError("low confidence %.2f -> manual review" % cval)
    if looks_fragment(tx.stem):
        raise ValueError("fragment / navigation stem -> manual review")
    return obj


def looks_smilesish(s):
    return (bool(s) and " " not in s and len(s) < 120
            and all(ch in SMILES_CHARS for ch in s))


def normalize_rec(rec):
    if rec.get("error") or rec.get("needs_review") or rec.get("dry_run"):
        return rec
    # 1) hard-disable machine-readable structures (defense in depth)
    leaked = [s for s in (rec.get("structures") or []) if str(s).strip()]
    rec["structures"] = []
    # 2) readable captions: keep prose only, demote any compact SMILES-like token
    caps = []
    for s in (rec.get("structure_captions") or []):
        s = str(s).strip()
        if not s:
            continue
        if looks_smilesish(s):
            s = "drawn structure: " + s
        caps.append(s)
    rec["structure_captions"] = caps
    # 3) explicit schema status for downstream consumers
    has_drawn = bool(caps) or bool(rec.get("has_visual"))
    rec["structure_mode"] = "unsupported_structure" if has_drawn else "none"
    rec["structure_truth"] = "crop_bitmap" if has_drawn else ""
    if leaked:
        rec["_structure_leak_blocked"] = len(leaked)
    # 4) formulas must be formulas, not prose sentences
    rec["formulas"] = [f for f in (rec.get("formulas") or [])
                       if str(f).strip()
                       and not str(f).strip().startswith(PROSE_PREFIXES)]
    for k in ("qnum", "stem", "options", "formulas", "structures",
              "structure_captions", "chart", "marks", "has_visual",
              "confidence", "notes"):
        rec.setdefault(k, [] if k in ("options", "formulas", "structures",
                                      "structure_captions") else
                       ("" if k in ("stem", "chart", "marks", "notes") else
                        (False if k == "has_visual" else None)))
    return rec


def safe_stem(name):
    return "".join(ch if (ch.isalnum() or ch in "._-") else "_" for ch in name)[:56]


def load_hints():
    bf = V2 / "BOUNDARIES.jsonl"
    if not bf.exists():
        return
    for line in open(bf, encoding="utf-8"):
        r = json.loads(line)
        _HINTS[(safe_stem(r["file"]), int(r["qnum"]))] = (r.get("native_text") or "")[:300]


def native_hint(path):
    st = path.stem                         # e.g. "q039"
    if not (st.startswith("q") and st[1:].isdigit()):
        return ""
    return _HINTS.get((path.parent.name, int(st[1:])), "")


def transcribe(path, dry, model, tries=2):
    b64 = img_b64(path)
    if dry:
        return {"image": relpath(path), "prompt_chars": len(PROMPT),
                "image_b64_chars": len(b64), "dry_run": True, "model": model}
    last = ""
    for attempt in range(tries):
        t0 = time.time()
        try:
            resp = ollama_chat(model, b64)
            msg = resp.get("message", {}).get("content", "")
            obj = parse_json(msg)
            validate_contract(obj)                 # <-- the new gate
            obj = normalize_rec(obj)
            obj["_validation"] = "pass"
            obj["_meta"] = {
                "image": relpath(path), "model": model,
                "secs": round(time.time() - t0, 1),
                "eval_count": resp.get("eval_count"),
                "attempt": attempt + 1,
            }
            return obj
        except Exception as e:
            last = str(e)[:240]
            time.sleep(1.0 + attempt)
    # exhausted retries -> manual / low-confidence queue, NOT the bank
    return {"image": relpath(path), "error": last, "needs_review": True,
            "reason": "validation/extraction failed after %d tries: %s" % (tries, last),
            "_meta": {"model": model, "attempt": tries}}


def one(p, dry, model):
    rec = normalize_rec(transcribe(p, dry, model))
    if not dry:
        rec["native_hint"] = native_hint(p)
    rec.setdefault("_meta", {})["image"] = relpath(p)
    return p, rec


def main():
    global V2
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default="")
    ap.add_argument("--model", default="qwen2.5vl:7b")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--all-needs-vlm", action="store_true",
                    help="transcribe only rows flagged needs_vlm in BOUNDARIES.jsonl")
    ap.add_argument("--all-crops", action="store_true",
                    help="transcribe EVERY crop (native layer is unreliable for all)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="")
    ap.add_argument("--migrate", action="store_true",
                    help="normalize an existing VLM_TRANSCRIPTS.jsonl to the current "
                         "schema (hard-disable structures, add structure_mode) and exit")
    ap.add_argument("--v2-dir", default="data/v2",
                    help="boundary/crop dir; use data/v2full for the full corpus")
    a = ap.parse_args()
    V2 = Path(a.v2_dir)
    if not V2.is_absolute():
        V2 = ROOT / V2
    model = a.model

    if a.migrate:
        p = Path(a.out) if a.out else (V2 / "VLM_TRANSCRIPTS.jsonl")
        if p.exists():
            recs = [normalize_rec(json.loads(l))
                    for l in open(p, encoding="utf-8") if l.strip()]
            tmp = p.with_suffix(p.suffix + ".migrating")
            with open(tmp, "w", encoding="utf-8") as f:
                for r in recs:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
            os.replace(tmp, p)
            print("MIGRATED", p, "records", len(recs),
                  "structures_nonempty", sum(1 for r in recs if r.get("structures")),
                  flush=True)
        else:
            print("MIGRATE: nothing to do (missing", p, ")", flush=True)
        return

    if a.image:
        paths = [Path(a.image)]
    elif a.all_crops:
        paths = sorted((V2 / "crops").rglob("q*.png"))
        if a.limit:
            paths = paths[:a.limit]
    elif a.all_needs_vlm:
        need = set()
        for line in open(V2 / "BOUNDARIES.jsonl", encoding="utf-8"):
            r = json.loads(line)
            if r.get("needs_vlm"):
                need.add((safe_stem(r["file"]), int(r["qnum"])))
        paths = []
        for stem, q in sorted(need):
            p = V2 / "crops" / stem / ("q%03d.png" % q)
            if p.exists():
                paths.append(p)
        if a.limit:
            paths = paths[:a.limit]
    else:
        ap.error("give --image or --all-crops or --all-needs-vlm")

    # Round-4: answer-side PDFs (markscheme / answer keys) are NOT questions.
    # Build the EXACT stem set from BOUNDARIES.jsonl (folder names are sanitized
    # + truncated, so guessing from p.parent.name would miss long filenames).
    if a.all_needs_vlm or a.all_crops:
        def is_answer_side(fname):
            s = str(fname or "").lower()
            return ("markscheme" in s or "mark scheme" in s or "answer" in s
                    or s.endswith("_ms.pdf") or "_ms_" in s)
        bad_stems = set()
        for line in open(V2 / "BOUNDARIES.jsonl", encoding="utf-8"):
            r = json.loads(line)
            if is_answer_side(r["file"]):
                bad_stems.add(safe_stem(r["file"]))
        before = len(paths)
        paths = [p for p in paths if p.parent.name not in bad_stems]
        if before != len(paths):
            print("SKIP answer-side crops: %d -> %d paths" % (before, len(paths)), flush=True)

    # m03570: es/fr/de official translations are the SAME questions as the
    # English papers (LANG_EQUIV_REPORT.md, five-layer proof). The bank KEEPS
    # them with language=non-en; the LOCAL VLM job must not burn GPU
    # re-transcribing duplicate content. Skip their crops in the work queue.
    if a.all_needs_vlm or a.all_crops:
        excl_csv = D / "EXCLUDED_NON_ENGLISH.csv"
        excl_stems = set()
        if excl_csv.exists():
            with open(excl_csv, encoding="utf-8-sig") as ef:
                for row in csv.DictReader(ef):
                    excl_stems.add(safe_stem(row["filename"]))
        before = len(paths)
        paths = [p for p in paths if p.parent.name not in excl_stems]
        if before != len(paths):
            print("SKIP non-English official translations: %d -> %d paths" % (before, len(paths)), flush=True)

    # m04068: third selection guard - non-question PDFs (data booklet,
    # syllabus guide, IA planning sheet, safety clauses). Same single
    # source of truth as build / finalize / verify / dashboard. Stage-2
    # --all-crops must not burn GPU re-transcribing these 98 crops.
    if a.all_needs_vlm or a.all_crops:
        nonq_csv = D / "EXCLUDED_NON_QUESTION.csv"
        nonq_stems = set()
        if nonq_csv.exists():
            with open(nonq_csv, encoding="utf-8-sig") as nf:
                for row in csv.DictReader(nf):
                    nonq_stems.add(safe_stem(row["filename"]))
        before = len(paths)
        paths = [p for p in paths if p.parent.name not in nonq_stems]
        if before != len(paths):
            print("SKIP non-question docs: %d -> %d paths" % (before, len(paths)), flush=True)

    dest = Path(a.out) if a.out else (V2 / ("TRANSCRIPT_DRYRUN.json" if a.dry_run else "VLM_TRANSCRIPTS.jsonl"))

    # Resumable: skip images already transcribed (single image / dry-run never resume).
    done = set()
    batch = a.all_needs_vlm or a.all_crops
    resumable = batch and not a.dry_run and dest.exists() and dest.suffix == ".jsonl"
    if resumable:
        for line in open(dest, encoding="utf-8"):
            try:
                rec = json.loads(line)
                if not rec.get("error") and rec.get("_meta", {}).get("image"):
                    done.add(rec["_meta"]["image"])
            except Exception:
                pass
        # REVIEW_QUEUE rows (low-confidence / fragment / extraction failures from
        # m02013) are deliberately NOT retried: they were already judged and
        # routed to the manual queue. Adding them to `done` keeps resumable
        # restarts from burning GPU on known-bad crops.
        rq0 = V2 / "REVIEW_QUEUE.jsonl"
        if rq0.exists():
            for line in open(rq0, encoding="utf-8"):
                try:
                    q = json.loads(line)
                    if q.get("needs_review"):
                        k = (q.get("_meta") or {}).get("image") or q.get("image")
                        if k:
                            done.add(relpath(k))
                except Exception:
                    pass
        if done:
            print("RESUME: %d already transcribed/reviewed, skipping" % len(done), flush=True)
    todo = [p for p in paths if relpath(p) not in done]

    print("TRANSCRIBE: %d total / %d todo / workers=%d / model=%s / dry=%s" % (
        len(paths), len(todo), a.workers, model, a.dry_run), flush=True)
    t0 = time.time()
    results = []
    review = []

    if a.dry_run:
        for p in todo:
            results.append(one(p, True, model)[1])
        if dest.suffix == ".json":
            json.dump(results, open(dest, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        else:
            with open(dest, "w", encoding="utf-8") as f:
                for r in results:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    else:
        load_hints()
        wlock = threading.Lock()
        mode = "a" if resumable else "w"
        rq_path = V2 / "REVIEW_QUEUE.jsonl"
        # Keep the manual queue across resumable restarts (m02013). Each REVIEW
        # row is appended immediately below so a crash mid-way cannot lose it;
        # the end-of-batch rewrite dedups by image.
        rq_known = set()
        if rq_path.exists():
            for line in open(rq_path, encoding="utf-8"):
                try:
                    q = json.loads(line)
                    if q.get("needs_review"):
                        k = (q.get("_meta") or {}).get("image") or q.get("image")
                        if k:
                            rq_known.add(k)
                            review.append(q)
                except Exception:
                    pass
        with open(dest, mode, encoding="utf-8") as f:
            with ThreadPoolExecutor(a.workers) as ex:
                futs = [ex.submit(one, p, False, model) for p in todo]
                for i, fu in enumerate(as_completed(futs), 1):
                    p, rec = fu.result()
                    with wlock:
                        if rec.get("needs_review"):
                            review.append(rec)          # manual / low-confidence queue
                            key = (rec.get("_meta") or {}).get("image") or rec.get("image")
                            if key not in rq_known:
                                rq_known.add(key)
                                with open(rq_path, "a", encoding="utf-8") as _q:
                                    _q.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            status = "REVIEW"
                        else:
                            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                            f.flush()
                            status = "ERR" if "error" in rec else "OK"
                        results.append(rec)
                    print("[%d/%d] %-6s %-42s %s" % (i, len(todo), status, p.name,
                          (rec.get("stem", "") or rec.get("reason", "")
                           or rec.get("error", ""))[:60]), flush=True)
        # REVIEW_QUEUE is rewritten each batch (dedup by image) so re-runs retry
        # these images but never duplicate queue rows.
        seen = {}
        for r in review:
            key = r.get("_meta", {}).get("image") or r.get("image")
            seen[key] = r
        with open(V2 / "REVIEW_QUEUE.jsonl", "w", encoding="utf-8") as rf:
            for r in seen.values():
                rf.write(json.dumps(r, ensure_ascii=False) + "\n")

    n_ok = sum(1 for r in results if not r.get("error") and not r.get("dry_run"))
    n_rev = sum(1 for r in results if r.get("needs_review"))
    print("WROTE", dest, "records", len(results), "ok", n_ok,
          "review_queued", n_rev, "elapsed %.1fs" % (time.time() - t0))


if __name__ == "__main__":
    main()
