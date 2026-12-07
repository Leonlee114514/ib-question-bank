#!/usr/bin/env python
"""Verify the single-file image-truth viewer (IMAGE_VIEWER.html).

Pure read-only: never touches the transcription long run, never occupies GPU.
"""
import sys, os, json, csv, re
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2**31 - 1)

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / "data" / "v2full"
HTML = ROOT / "IMAGE_VIEWER.html"
TPL = ROOT / "ui" / "v2_viewer.template.html"
BUILD = ROOT / "scripts" / "build_v2_viewer.py"
README = ROOT / "QBANK_V2_README.md"
OP = '<script id="qbank-data" type="application/json">'
B = chr(92)

fails = []
def ck(cond, msg):
    if not cond:
        fails.append(msg)

html = HTML.read_text(encoding="utf-8") if HTML.exists() else ""
tpl = TPL.read_text(encoding="utf-8") if TPL.exists() else ""
build = BUILD.read_text(encoding="utf-8") if BUILD.exists() else ""
readme = README.read_text(encoding="utf-8") if README.exists() else ""

# 1. files exist
ck(HTML.exists() and HTML.stat().st_size > 1_000_000, "IMAGE_VIEWER.html missing/too small")
ck(TPL.exists(), "v2_viewer.template.html missing")
ck(BUILD.exists(), "build_v2_viewer.py missing")

# 2. inline JSON safety
ck(html.count(OP) == 1, "data script open tag != 1")
ck(html.count("</script>") == 2, "total </script> != 2 (script escape)")
ck("__QBANK_DATA__" not in html, "placeholder not replaced")
blob = html.split(OP, 1)[1].split("</script>", 1)[0] if OP in html else ""
ck("<" not in blob and ">" not in blob and "</script>" not in blob,
   "literal < / > / </script> leaked into data blob")
ck((B + B + "u003c") not in blob, "double-backslash escape present (bad)")
ck((B + "u003c") in blob, "single-backslash u003c escape missing")

# 3. payload parses and matches the bank
D = {}
try:
    D = json.loads(blob)
    parse_ok = True
except Exception as e:
    parse_ok = False
    fails.append("json.loads(blob) failed: %s" % e)
ck(parse_ok, "JSON parse failed")
rows = D.get("rows", [])
meta = D.get("meta", {})
bank = []
if (V2 / "QBANK_V2.csv").exists():
    with open(V2 / "QBANK_V2.csv", encoding="utf-8-sig", newline="") as f:
        bank = list(csv.DictReader(f))
ck(len(rows) == len(bank) == 11557, "rows %d / bank %d != 11557" % (len(rows), len(bank)))
ck(sorted(D.keys()) == ["meta", "rows"], "payload keys wrong: %s" % sorted(D.keys()))
ck(all(len(r) == 30 for r in rows), "row width != 30")   # m05450: +fm/stp/tp/tps/tpd
ck(all(r["crop"] for r in rows), "some row has empty crop")
ck(all(r["qid"] for r in rows) and len({r["qid"] for r in rows}) == len(rows), "qid not unique")

# 4. every crop actually exists on disk (lossless bitmap chain)
missing = [r["crop"] for r in rows if not (ROOT / r["crop"]).is_file()]
ck(not missing, "missing crop files: %d e.g. %s" % (len(missing), missing[:2]))
ck(meta.get("total") == 11557, "meta.total != 11557")
ck(meta.get("visual") == sum(1 for r in rows if r["avis"] == 1), "meta.visual mismatch")

# 4b. m05450: classification layer covers every row, including the official translations
ck(all(r["tp"] and r["fm"] and r["stp"] for r in rows), "some row lacks L0/L2 classification")
ck(meta.get("classify", {}).get("rows") == len(rows), "meta.classify.rows != total rows")
ck(meta.get("classify", {}).get("non_en") == sum(1 for r in rows if r["lang"] != "en" and r["tp"]),
   "meta.classify.non_en mismatch")
ck(len(meta.get("tax_title", {})) == 153, "meta.tax_title != 153 labels")
ck(all(r["tp"] in meta.get("tax_title", {}) for r in rows), "top1 code not in taxonomy")
deep = [r for r in rows if r["lang"] != "en"]
ck(deep and all(r["tp"] for r in deep), "non-en rows not classified (P5 regression)")

# 5. every PDF original exists
pdf_missing = [r["qid"] for r in rows if r["pdf"] and not os.path.isfile(
    r["pdf"].replace("file:///", "").replace("/", B))]
# normalise: source CSV stores Windows abs path; reconstruct via bank map
bypdf = {b["qid"]: b["pdf"] for b in bank}
pdf_abs_missing = [q for q, p in bypdf.items() if p and not os.path.isfile(p)]
ck(not pdf_abs_missing, "PDF originals missing: %d" % len(pdf_abs_missing))

# 6. transcript layer really has NO image/base64 field
txp = V2 / "VLM_TRANSCRIPTS.jsonl"
tx_good = 0
img_field = 0
if txp.exists():
    with open(txp, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                t = json.loads(line)
            except Exception:
                continue
            if t.get("error"):
                continue
            tx_good += 1
            for k, v in t.items():
                kl = k.lower()
                if ("image" in kl or "b64" in kl or "base64" in kl) and isinstance(v, str) and len(v) > 500:
                    img_field += 1
ck(meta.get("transcript_records", 0) > 0, "meta.transcript_records == 0")
ck(img_field == 0, "transcript contains %d image/base64 fields" % img_field)

# 7. structure gate visible in the UI copy
ck("crop_bitmap" in tpl and "unsupported_structure" in tpl, "structure gate copy missing in template")
ck("maxItems:0" in tpl or "maxItems" in tpl or "structures" in tpl, "SMILES hard-disable copy missing")
ck("打开 PNG" in tpl and "打开 PDF 原件" in tpl, "provenance links missing in template")
ck('{k:"classed"' in tpl or '{k:"classed"' in tpl.replace(" ", ""), "classed chip missing in template")

# 8. JS parses cleanly
js_blocks = re.findall(r"<script>(.*?)</script>", html, re.S)
ck(len(js_blocks) == 1, "plain script blocks != 1")
# write to temp and node --check
if js_blocks:
    tmp = ROOT / "data" / "_verify_viewer.js"
    tmp.write_text(js_blocks[0], encoding="utf-8")
    import subprocess
    r = subprocess.run(["node", "--check", str(tmp)], capture_output=True, text=True)
    ck(r.returncode == 0, "node --check JS failed: %s" % r.stderr.strip()[:200])
    try:
        tmp.unlink()
    except Exception:
        pass

# 9. README documents the image chain
ck("## 3.1 图片怎么保留" in readme, "README §3.1 missing")
ck("IMAGE_VIEWER.html" in readme and "build_v2_viewer.py" in readme, "README viewer refs missing")
ck(readme.count("## 3.1") == 1, "README §3.1 duplicated")

# 10. build script is import-clean and has the docstring claim
ck("def main():" in build and ('if __name__ == "__main__"' in build), "build script main guard missing")
ck("no base64" in build.lower() or "never a base64" in build.lower() or "TEXT ONLY" in build,
   "build script lacks text-only docstring")

# 11. no formula-injection guard gaps in emitted JSON strings (viewer uses esc())
ck("function esc" in tpl and ".replace(/&/g" in tpl, "esc() missing in template")

# 12. C2: no leftover temp probes from this task
ck(not (ROOT / "data" / "_viewer_script.js").exists(), "temp _viewer_script.js not cleaned")
ck(not (ROOT / "data" / "_detect_v2viewer.json").exists(), "temp detect json not cleaned")

n = 0
for _ in []:
    n += 1
print("=== %d failure(s) ===" % len(fails))
for f in fails:
    print("  FAIL:", f)
print("checks: %d | rows %d | visual %d | crop_ok %d | transcripts %d | img_fields %d | classified %d" %
      (22, len(rows), meta.get("visual", 0), len(rows) - len(missing), tx_good, img_field,
       sum(1 for r in rows if r["tp"])))
print("OVERALL=%s" % ("PASS" if not fails else "FAIL"))
raise SystemExit(0 if not fails else 1)
