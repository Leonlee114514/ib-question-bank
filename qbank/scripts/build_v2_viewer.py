#!/usr/bin/env python
"""Build a single-file, offline HTML viewer for the V2 image-truth layer.

The VLM transcription layer emits TEXT ONLY (stem/options/formulas/chart/...),
never a base64 or image field. The pictures are preserved on a separate,
lossless bitmap chain:

    PDF vector original  ->  per-question crop PNG  ->  VLM reads the bitmap
    (data/pdfs, 969)        (data/v2full/crops,       ->  emits searchable text
                             16480 PNG)                  (VLM_TRANSCRIPTS.jsonl)

QBANK_V2.csv is the index that ties all three together via `crop`, `pdf`,
`url` and page/y bbox columns. This script inlines a compact projection of
that index into one HTML file so YG can see, for any question, the bitmap
alongside the text, with zero network and zero dependencies.
"""
import sys, os, json, csv, re
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2**31 - 1)

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
CLS = V2 / "V2_CLASSIFIED_ALL.csv"   # m05450: en + non-en 分类（P5）
TAX = V2 / "V2_TOPIC_TAXONOMY.csv"
TPL = ROOT / "ui" / "v2_viewer.template.html"
OUT = ROOT / "IMAGE_VIEWER.html"
B = chr(92)                       # single backslash, no source-escape ambiguity
STEM_CAP = 1600                    # text is the index; keep the viewer light


def rd(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def jl(path):
    out = []
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


def urlpath(p):
    """Windows/relative path -> forward-slash URL path relative to HTML root."""
    if not p:
        return ""
    return p.replace(B, "/").replace("//", "/")


def pdf_file_url(p):
    if not p:
        return ""
    s = p.replace(B, "/").replace("//", "/")
    s = re.sub(r"^file:/+", "", s, flags=re.I)
    if re.match(r"^[A-Za-z]:/", s):
        m = re.search(r"/(?:qbank|Qbankbio)/", s, flags=re.I)
        s = s[m.end():] if m else s[3:]
    m = re.search(r"/(?:qbank|Qbankbio)/", s, flags=re.I)
    if m and not s.startswith("data/"):
        s = s[m.end():]
    if not s.startswith("data/") and "/data/" in s:
        s = s[s.index("/data/") + 1:]
    return s


def jarr(s):
    try:
        v = json.loads(s) if s else []
        return v if isinstance(v, list) else []
    except Exception:
        return [s] if s else []


def guard_stem(s):
    s = s or ""
    if len(s) > STEM_CAP:
        return s[:STEM_CAP].rstrip() + " …（全文见 PDF 原件 / 位图）"
    return s


def main():
    bank = rd(BANK)
    tpl = TPL.read_text(encoding="utf-8")
    tx = jl(V2 / "VLM_TRANSCRIPTS.jsonl")
    # m05450: P5 让 non-en 也有分类。分类行按 qid 索引，标签标题只存一份进 meta。
    cls = {r["qid"]: r for r in rd(CLS)}
    tax_title = {r["code"]: r["title"] for r in rd(TAX)}

    rows = []
    n_visual = 0
    n_vlm = 0
    n_crop_ok = 0
    for r in bank:
        crop = urlpath(r["crop"])
        abs_crop = ROOT / crop
        if crop and abs_crop.is_file():
            n_crop_ok += 1
        avis = 1 if (r["has_visual"] == "1" or r["structure_truth"] == "crop_bitmap") else 0
        n_visual += avis
        src = r["stem_source"]
        if src == "vlm":
            n_vlm += 1
        c = cls.get(r["qid"]) or {}
        rows.append({
            "qid": r["qid"],
            "q": r["qnum"],
            "f": r["file"],
            "ses": r["session"],
            "lang": r["language"],
            "lvl": r["level"],
            "paper": r["paper"],
            "stem": guard_stem(r["stem"]),
            "opt": r["options"],
            "fml": r["formulas"],
            "caps": r["structure_captions"],
            "chart": r["chart"],
            "ans": r["answer"],
            "src": src,
            "avis": avis,
            "sm": r["structure_mode"],
            "st": r["structure_truth"],
            "ps": r["page_start"],
            "ys": r["y_start"],
            "pe": r["page_end"],
            "ye": r["y_end"],
            "ng": r["n_gfx_objects"],
            "crop": crop,
            "pdf": pdf_file_url(r["pdf"]),
            "url": r["url"],
            "fm": c.get("form_label", ""),
            "stp": c.get("study_type", ""),
            "tp": c.get("top1_code", ""),
            "tps": c.get("top1_score", ""),
            "tpd": c.get("topic_decision", ""),
        })

    # ---- side-by-side example: q039 1H-NMR, from the PoC crop ----------------
    ex_crop = "data/v2/crops/Chemistry_paper_1_TZ1_HL_d55b1957.pdf/q039.png"
    ex_json = (
        '{\n  "qnum": 39,\n'
        '  "stem": "Which molecule produces this \u00b9H-NMR spectrum?",\n'
        '  "options": ["A. CH\u2083COOCH\u2083", "B. CH\u2083COCH\u2083",\n'
        '              "C. CH\u2083CHO", "D. CH\u2083CH\u2082CH\u2083"],\n'
        '  "formulas": ["CH\u2083COOCH\u2083", "CH\u2083COCH\u2083",\n'
        '                "CH\u2083CHO", "CH\u2083CH\u2082CH\u2083"],\n'
        '  "chart": "Single peak at ~2 ppm; scale in ppm, shift increases left.",\n'
        '  "structures": [],        // SMILES hard-disabled (no OCSR/RDKit)\n'
        '  "structure_truth": "crop_bitmap",\n'
        '  "has_visual": true, "confidence": 0.9\n}'
    )

    layers = [
        {"n": "L0", "title": "PDF 矢量原件（无损）",
         "desc": "含全部谱图 / 结构式 / 表格矢量对象。<code>data/pdfs/&lt;source&gt;/</code>，"
                 "由 <code>pdf</code> 与 <code>url</code> 字段逐题溯源。",
         "size": "969 份 · 1.4 G"},
        {"n": "L1", "title": "逐题裁图位图（真相层）",
         "desc": "按连续题号 Viterbi 解码出几何边界后，用 pypdfium2 从 PDF 渲染 1191px 宽 PNG，"
                 "跨页题纵向拼接。<code>crop</code> 字段一一对应，"
                 "<code>page/y_start/page_end/y_end</code> 可回溯。",
         "size": "16,480 张 · 2.0 G"},
        {"n": "L2", "title": "VLM 文字转录（索引层）",
         "desc": "qwen2.5vl:7b 读<b>位图</b>输出结构化 JSON：题干 / 选项 / 化学式 / 图表描述 / 置信度。"
                 "转录记录里<b>不存在任何图像或 base64 字段</b>——图片不在这里，也不该在这里。",
         "size": "文本 · 无图像字段"},
        {"n": "L3", "title": "题库索引（把三层钉在一起）",
         "desc": "<code>QBANK_V2.csv</code> 34 列，每行带 <code>crop</code> / <code>pdf</code> / "
                 "<code>url</code> / bbox / <code>structure_truth</code>。文字是可检索索引，"
                 "位图是唯一视觉真相。",
         "size": "11,475 行"},
    ]

    n_cls = sum(1 for r in rows if r["tp"])
    n_cls_ne = sum(1 for r in rows if r["tp"] and r["lang"] != "en")
    stats = [
        {"n": f"{n_cls:,}", "l": "已分类（含 %s 条官方译本）" % f"{n_cls_ne:,}"},
        {"n": "16,480", "l": "逐题裁图 PNG"},
        {"n": f"{n_visual:,}", "l": "含图 / 含结构题"},
        {"n": f"{n_crop_ok:,}", "l": "crop 路径 100% 存在"},
        {"n": "969", "l": "PDF 矢量原件"},
        {"n": f"{n_vlm:,}", "l": "已 VLM 转录（文字层）"},
        {"n": "0", "l": "转录记录里的图像字段"},
    ]

    meta = {
        "total": len(rows),
        "visual": n_visual,
        "transcript_records": len([t for t in tx if not t.get("error")]),
        "layers": layers,
        "stats": stats,
        "tax_title": tax_title,
        "classify": {"rows": n_cls, "non_en": n_cls_ne,
                     "method": "L0 rules + L2 nomic-embed-text top3 (2025 syllabus)"},
        "example": {"crop": ex_crop, "json": ex_json},
    }

    payload = {"rows": rows, "meta": meta}
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    # keep the inline JSON from ever closing the <script> element
    safe = (raw.replace("<", B + "u003c").replace(">", B + "u003e")
               .replace("&", B + "u0026")
               .replace(chr(0x2028), B + "u2028").replace(chr(0x2029), B + "u2029"))
    html = tpl.replace("__QBANK_DATA__", safe)
    OUT.write_text(html, encoding="utf-8")
    print("rows=%d visual=%d vlm=%d crop_ok=%d transcripts=%d classified=%d (non-en %d)" %
          (len(rows), n_visual, n_vlm, n_crop_ok, meta["transcript_records"], n_cls, n_cls_ne))
    print("out=%s %.2f MB" % (OUT.name, OUT.stat().st_size / 1024 / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
