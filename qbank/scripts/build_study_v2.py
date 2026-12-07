#!/usr/bin/env python
"""Build IB_CHEM_STUDY_V2.html — the offline study app.

Sole data source: data/v2full/QBANK_V2.csv (language == 'en'), joined by qid
with the freshly recomputed V2_CLASSIFIED.csv (L0 form/cognitive/study_type +
L2 nomic topic top3). The old QUESTIONS.csv / PAIRS.csv / IB_CHEM_EXPLORER.html
pipeline is deliberately NOT imported.

Output is one self-contained HTML file; crop PNGs are referenced by relative
paths, so opening the file with file:// still shows the bitmap truth layer.
"""
import sys
import json
import csv
import re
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
BLOCKS = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"   # m04050
GLUED = V2 / "GLUED_ANSWER_SPLITS.csv"         # m04050
PSEUDO = V2 / "ANSWER_PSEUDO_EXCLUDE.csv"      # m04050
SMASH_ANS = V2 / "SMASHING_ANSWER_ONLY.csv"    # m04820
TPL = ROOT / "ui" / "study_v2.template.html"
OUT = ROOT / "IB_CHEM_STUDY_V2.html"
B = chr(92)
STEM_CAP = 2200

sys.path.insert(0, str(Path(__file__).resolve().parent))
from classify_v2 import parse_choices, INLINE_OPT_RX  # noqa: E402


CHROME_LINE_RX = re.compile(
    r"(?i)(?:^\s*Q\s*#\s*\d+\s*/|^\s*Chem\s*\d*\s*$|^\s*IB\s*CHEM\s*/\s*\d{4}"
    r"|smashingscience\.org|patrick\s+brannac|page\s+\d+\s+of\s+\d+"
    r"|was\s+not\s+published|^\s*:o\)\s*$)")
TRAIL_NUM_RX = re.compile(r"(?m)^\s*\d{1,3}\.\s*$")
BITMAP_NOTE = "（此题文字层只含版面页头，完整题目见下方裁图位图 / PDF 原件）"
MIN_STEM_HEAD = 40   # m05089: 裁掉内联选项尾巴后至少保留这么多题干字符


def display_stem(stem: str, ch_src: str) -> str:
    """Strip Smashing bundle page chrome and the inline A./B./C./D. tail.

    Two dialects exist: "Q# N/ IB CHEM/2016/w/... Patrick Brannac Page 60 of 90"
    and "Q# N/ Chem 1 IB Chem/2020/s/... www.SmashingScience.org :o) Was not
    published". Line-based removal covers both without eating real question
    text. Option buttons already render the choices, so an inline A-D tail in
    the stem is noise too. The crop PNG is always the authoritative full
    rendering; when nothing readable remains we say so explicitly.
    """
    lines = [ln for ln in (stem or "").splitlines()
             if ln.strip() and not CHROME_LINE_RX.search(ln)]
    s = "\n".join(lines)
    # m05089: 不再依赖 ch_src —— m05089 起 QBANK_V2.csv 的 options 列已被回写，
    # parse_choices 会走 JSON 分支返回 "vlm"，若仍按 ch_src=="inline" 判断，
    # 题干里的 A-D 尾巴就再也不会被裁、与按钮重复出现。改为「只要发现完整
    # A→B→C→D 串就裁」，但保留 MIN_STEM_HEAD 下限：法/西语卷有题干全在选项
    # 里的极端行（head 仅 2-3 字符），此时宁可尾部重复也不丢题干。
    want = "A"
    start = None
    for m in INLINE_OPT_RX.finditer(s):
        if m.group(1) == want:
            if want == "A":
                start = m.start()
            want = chr(ord(want) + 1)
            if want > "D":
                break
    if start and start > 0 and len(s[:start].strip()) >= MIN_STEM_HEAD:
        s = s[:start]
    s = TRAIL_NUM_RX.sub("", s)
    s = re.sub(r"[ \t]+\n", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s).strip()
    return s if s else BITMAP_NOTE


def rd(p: Path) -> list[dict]:
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def urlpath(p: str) -> str:
    return (p or "").replace(B, "/").replace("//", "/")


def pdf_file_url(p: str) -> str:
    """路径统一为相对项目根（洗白后形态）；旧的 file:/// 绝对 URL 也兼容。"""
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


def jarr(s: str) -> list:
    try:
        v = json.loads(s) if s else []
        return v if isinstance(v, list) else []
    except Exception:
        return [s] if s else []


def answer_form(r: dict, blocks: set, glued: set) -> str:
    """m04050: what this page can actually reveal for this question.

    Same vocabulary as the explorer facet (`aform` in build_explorer_v2.py):
    a letter answer, an exact qnum-anchored answer block, a glued answer
    bitmap, or nothing. QBANK_V2.csv's own `answer_type` column only records
    the two-file pairing lineage, so 1974 rows that DO ship an exact answer
    block still read "answer_type = (empty)" here.
    """
    qid = r["qid"]
    if qid in glued:
        return "glued_bitmap"
    if (r["answer"] or "").strip():
        return (r["answer_type"] or "").strip() or "answer_text"
    if qid in blocks:
        return "exact_block"
    return "none"


def main() -> int:
    pseudo = {r["qid"] for r in rd(PSEUDO)}
    # m04820: smashing 合订本里被切成"题目"的答案区切片与导语页垃圾，
    # 两类都不是真题（crop 是 markscheme 表 / Solution 面板 / 成绩说明图）。
    smash = {r["qid"] for r in rd(SMASH_ANS)}
    blocks = {r["qid"] for r in rd(BLOCKS)
              if (r["decision"] or "").strip() == "block"
              and (r["block_png"] or "").strip()}
    glued = {r["qid"] for r in rd(GLUED)}
    bank = [r for r in rd(BANK) if (r["language"] or "").strip() == "en"
            and r["qid"] not in pseudo
            and r["qid"] not in smash]
    cls = {r["qid"]: r for r in rd(CLS)}
    tax = rd(TAX)
    stats = json.loads(STATS.read_text(encoding="utf-8")) if STATS.exists() else {}

    # m04820: 5689 = 6208 EN - 11 pseudo - 508 smashing 答案区切片/导语页
    # m04050: 6197 = 6208 EN rows minus the 11 ANSWER_PSEUDO_EXCLUDE rows
    # (the pseudo list shrank from 78 to 11 after the four handouts were
    # re-segmented on their practice-question sections, m04500)
    # (those crops hold answer text, not questions).
    assert len(bank) == 5689, "expected 5689 EN V2 rows, got %d" % len(bank)
    assert len(smash) == 508, "SMASHING_ANSWER_ONLY.csv != 508 (%d)" % len(smash)
    assert {r["qid"] for r in bank} <= set(cls), "qid set mismatch bank vs V2_CLASSIFIED.csv"
    assert len(pseudo) == 11, "ANSWER_PSEUDO_EXCLUDE.csv != 11 (%d)" % len(pseudo)
    assert len(glued) == 10, "GLUED_ANSWER_SPLITS.csv != 10 (%d)" % len(glued)
    assert len(blocks) == 2179, "structured answer blocks != 2179 (%d)" % len(blocks)
    assert all(c.get("top1_code") for c in cls.values()), "L2 topics not computed"
    assert len(tax) == 153, "taxonomy != 153"

    rows = []
    n_crop = 0
    for r in bank:
        c = cls[r["qid"]]
        crop = urlpath(r["crop"])
        if crop and (ROOT / crop).is_file():
            n_crop += 1
        ch, ch_src = parse_choices(r["stem"], r["options"])
        stem = display_stem(r["stem"] or "", ch_src)
        if len(stem) > STEM_CAP:
            stem = stem[:STEM_CAP].rstrip() + " …（长题干已截断，完整内容见位图 / PDF 原件）"
        rows.append({
            "qid": r["qid"], "qn": r["qnum"], "f": r["file"], "ses": r["session"],
            "paper": r["paper"], "lvl": r["level"] or "unknown", "src": r["source"],
            "stem": stem, "ch": ch, "chs": ch_src,
            "fml": jarr(r["formulas"]), "caps": jarr(r["structure_captions"]),
            "chart": r["chart"], "ans": r["answer"],
            "at": answer_form(r, blocks, glued), "asrc": r["answer_source"],
            "qual": r["quality"], "ssrc": r["stem_source"],
            "avis": 1 if (r["has_visual"] == "1" or r["structure_truth"] == "crop_bitmap") else 0,
            "crop": crop, "pdf": pdf_file_url(r["pdf"]), "url": r["url"],
            "ps": r["page_start"], "ys": r["y_start"],
            "pe": r["page_end"], "ye": r["y_end"], "ng": r["n_gfx_objects"],
            "form": c["form"], "formL": c["form_label"],
            "cog": c["cognitive"], "cogL": c["cognitive_label"],
            "stype": c["study_type"], "grade": int(c["gradeable"]),
            "ansL": c["answer_letter"], "nopt": int(c["n_options"]),
            "rconf": c["rule_confidence"], "ev": c["evidence"],
            "top1": c["top1_code"], "top1t": c["top1_title"],
            "top2": c["top2_code"], "top3": c["top3_code"],
            "margin": c["margin"], "dec": c["topic_decision"],
            "strand": c["strand"], "topic2": c["topic2"],
        })

    assert len(rows) == 5689 and n_crop == 5689, "crop coverage < 100%% (%d)" % n_crop
    payload = {
        "rows": rows,
        "tax": [{"code": t["code"], "title": t["title"],
                 "strand": t["strand"], "desc": t.get("description", "")[:300]}
                for t in tax],
        "stats": stats,
        "meta": {
            "total": len(rows), "crop_ok": n_crop, "taxonomy": len(tax),
            "graded": sum(r["grade"] for r in rows),
            "self_mark": sum(r["stype"] == "self_mark" for r in rows),
            "reference": sum(r["stype"] == "reference" for r in rows),
            "vlm": sum(r["ssrc"] == "vlm" for r in rows),
            "native": sum(r["ssrc"] == "native_fallback" for r in rows),
            "aform": dict(Counter(r["at"] for r in rows)),   # m04050
            "source": "data/v2full/QBANK_V2.csv (language=='en') + V2_CLASSIFIED.csv",
            "classifier": "classify_v2.py L0 rules + nomic-embed-text cosine top3 / 2025 syllabus",
        },
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    safe = (raw.replace("<", B + "u003c").replace(">", B + "u003e")
               .replace("&", B + "u0026")
               .replace(chr(0x2028), B + "u2028").replace(chr(0x2029), B + "u2029"))
    html = TPL.read_text(encoding="utf-8").replace("__QBANK_DATA__", safe)
    OUT.write_text(html, encoding="utf-8")
    print("rows=%d crop_ok=%d graded=%d taxonomy=%d" %
          (len(rows), n_crop, payload["meta"]["graded"], len(tax)))
    print("out=%s %.2f MB" % (OUT.name, OUT.stat().st_size / 1024 / 1024))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
