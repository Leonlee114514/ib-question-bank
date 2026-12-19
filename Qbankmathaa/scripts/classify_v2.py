#!/usr/bin/env python
"""V2 英语题库分类重算：题型(L0 规则) + 知识点(L2 语义召回)。

唯一输入：data/v2full/QBANK_V2.csv 中 language=='en' 的行。
输出（全部落在 data/v2full/，不碰旧管线 *_ALL.csv）：
  V2_CLASSIFIED.csv        逐题题型 + 知识点 top3 + margin + decision
  V2_TOPIC_TAXONOMY.csv    官方 2025 考纲受控词表（153 标签，自包含副本）
  V2_CLASSIFY_STATS.json   口径/分布统计

刻意不 import classify_questions.py：旧分类器的键空间属于
QUESTIONS.csv / PAIRS.csv，与 V2 的 34 列不兼容。这里只复用同一套
规则正则与同一个 nomic 嵌入协议，保证口径可对照而不共享脏数据。

用法:
  .venv/Scripts/python.exe scripts/classify_v2.py --limit 60   # 红回路
  .venv/Scripts/python.exe scripts/classify_v2.py              # 全量 6061
  .venv/Scripts/python.exe scripts/classify_v2.py --no-embed   # 仅 L0
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2**31 - 1)

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
V2 = DATA / "v2full"
BANK = V2 / "QBANK_V2.csv"
BLOCKS_CSV = V2 / "STRUCTURED_ANSWER_BLOCKS.csv"
TAX_SRC = DATA / "TOPIC_TAXONOMY.csv"

OLLAMA = "http://127.0.0.1:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"
BATCH = 96
MAX_CHARS = 1100
MARGIN_DEFAULT = 0.025

# ------------------------------------------------------------ L0 规则（与旧管线同源）
CALC_TERMS = r"calculate|determine|deduce|compute|estimate|derive|evaluate\s+numerically"
EXPL_TERMS = r"explain|suggest|discuss|justify|account for|outline\s+why"
RECALL_TERMS = r"state|identify|define|list|name|give|write|state\s+the"
DATA_TERMS = r"graph|table|data|sketch|plot|deduce from|using the|from the|curve|axis|intercept|gradient|trend"
DRAW_TERMS = r"draw|sketch|annotate|label|construct"
COMP_TERMS = r"compare|distinguish|contrast|difference|similarit"
UNIT_RX = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mol|g\b|cm3|dm3|kJ|K\b|Pa|V\b|atm|ppm|%|mol\s*dm|kJ\s*mol|g\s*mol)",
    re.I,
)
MARKS_RX = re.compile(r"\[\s*\d+\s*\]|\(\s*\d+\s*marks?\s*\)", re.I)
STMT_RX = re.compile(r"\b(?:I|II|III)\.\s|which statements|which of the following", re.I)
SINGLE_RX = re.compile(r"^\s*[A-Da-d]\s*$")
INLINE_OPT_RX = re.compile(r"(?<![\w>])([A-D])\s*[.)]\s+")
TAG_RX = re.compile(r"<[^>]+>")

FORM_BY_PAPER = {
    # IB Math AA 没有 MCQ：Paper 1/2 全是结构化大题。旧值 paper_1=mcq_single
    # 是从化学库照搬的，把 717 道 (a)(b) 结构题错标成单选且 options 全空。
    "paper_1": "structured_extended", "paper_1a": "structured_extended", "paper_1b": "data_based",
    "paper_2": "structured_extended", "paper_3": "old_syllabus_option",
}
COG_LABEL = {
    "calculation": "计算", "drawing_representation": "作图/表征",
    "data_interpretation": "数据解读", "explanation_evaluation": "解释/评价",
    "comparison": "比较辨析", "recall_definition": "识记/定义",
    "conceptual_mcq": "概念选择", "other": "综合/其他",
}
FORM_LABEL = {
    "mcq_single": "单选", "data_based": "数据题", "structured_extended": "结构化大题",
    "old_syllabus_option": "老考纲 Option", "practice_short": "简答练习",
    "unknown_form": "未归类",
}


def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(TAG_RX.sub(" ", s or ""))).strip()


def parse_choices(stem: str, options_json: str) -> tuple[list[list[str]], str]:
    """归一化为 [[letter, text], ...]；返回 (choices, 来源)。"""
    arr: list = []
    if options_json:
        try:
            v = json.loads(options_json)
            arr = v if isinstance(v, list) else []
        except Exception:
            arr = []
    clean = []
    for x in arr:
        if not isinstance(x, str):
            continue
        t = re.sub(r"^\s*[A-Da-d]\s*[.)]\s*", "", x).strip()
        if t:
            clean.append(t)
    if len(clean) >= 3:
        return [[chr(65 + i), t[:400]] for i, t in enumerate(clean[:6])], "vlm"

    # 退路：题干里内联的 A./B./C./D.（native_fallback 常见）
    ms = list(INLINE_OPT_RX.finditer(stem or ""))
    picked = []
    want = "A"
    for m in ms:
        if m.group(1) == want:
            picked.append(m)
            want = chr(ord(want) + 1)
            if want > "D":
                break
    if len(picked) >= 3:
        out = []
        for i, m in enumerate(picked[:4]):
            end = picked[i + 1].start() if i + 1 < len(picked) else min(len(stem), m.end() + 400)
            t = re.sub(r"\s+", " ", stem[m.end():end]).strip()[:400]
            out.append([m.group(1), t])
        return out, "inline"
    return [], "none"


# m03690: rows whose exact per-question answer block PNG exists are answerable
# even when the `answer` text column is empty. Without this the study type
# called 1974 rows with a rendered answer block "reference" (i.e. unusable).
BLOCK_QIDS: set = set()
# m04180: rows whose stem/answer were split out of one glued scan carry a
# rendered answer crop too, so they are self-markable as well.
GLUED_QIDS: set = set()

def load_block_qids():
    if not BLOCKS_CSV.exists():
        return set()
    rows = csv.DictReader(BLOCKS_CSV.open(encoding="utf-8-sig", newline=""))
    return {r["qid"] for r in rows
            if (r.get("decision") or "") == "block" and (r.get("block_png") or "").strip()}


def load_glued_qids():
    p = V2 / "GLUED_ANSWER_SPLITS.csv"
    if not p.exists():
        return set()
    rows = csv.DictReader(p.open(encoding="utf-8-sig", newline=""))
    return {r["qid"] for r in rows if (r.get("answer_crop") or "").strip()}


def classify_l0(r: dict) -> dict:
    stem = r["stem"] or ""
    plain = strip_tags(stem + " " + (r["options"] or ""))
    low = plain.lower()
    ans = (r["answer"] or "").strip()
    single = bool(SINGLE_RX.match(ans))
    ch, ch_src = parse_choices(stem, r["options"])

    paper = r["paper"] or ""
    form = FORM_BY_PAPER.get(paper, "")
    if not form:
        at = r["answer_type"]
        form = ("mcq_single" if at in ("mcq_letter",) or single
                else "practice_short" if at == "iblaurel_key"
                else "structured_extended" if at in ("volume_markscheme", "markscheme_text")
                else "unknown_form")

    terms = {
        "calculation": bool(re.search(CALC_TERMS, low)),
        "explanation": bool(re.search(EXPL_TERMS, low)),
        "recall": bool(re.search(RECALL_TERMS, low)),
        "data_interpretation": bool(re.search(DATA_TERMS, low)) or bool((r["chart"] or "").strip()),
        "drawing": bool(re.search(DRAW_TERMS, low)),
        "comparison": bool(re.search(COMP_TERMS, low)),
    }
    if terms["calculation"]:
        cog = "calculation"
    elif terms["drawing"]:
        cog = "drawing_representation"
    elif terms["data_interpretation"]:
        cog = "data_interpretation"
    elif terms["explanation"]:
        cog = "explanation_evaluation"
    elif terms["comparison"]:
        cog = "comparison"
    elif terms["recall"]:
        cog = "recall_definition"
    else:
        cog = "conceptual_mcq" if form == "mcq_single" else "other"

    if single:
        stype = "graded"
    elif ans or r["qid"] in BLOCK_QIDS or r["qid"] in GLUED_QIDS:
        # m03690: a rendered exact answer block is a self-marking answer.
        # m04180: a glued answer crop counts the same way.
        stype = "self_mark"
    else:
        stype = "reference"

    ev = []
    if ch_src == "vlm":
        ev.append("ABCD_vlm")
    elif ch_src == "inline":
        ev.append("ABCD_inline")
    if terms["calculation"]:
        ev.append("calc_cmd")
    if terms["data_interpretation"]:
        ev.append("data")
    if UNIT_RX.search(plain):
        ev.append("unit")
    if MARKS_RX.search(plain) or (r["marks"] or "").strip():
        ev.append("marks")
    if STMT_RX.search(plain):
        ev.append("stmt_III")
    if (r["structure_truth"] or "") == "crop_bitmap":
        ev.append("bitmap_truth")

    return {
        "qid": r["qid"], "qnum": r["qnum"], "paper": paper, "level": r["level"] or "unknown",
        "session": r["session"] or "", "form": form, "form_label": FORM_LABEL.get(form, form),
        "cognitive": cog, "cognitive_label": COG_LABEL.get(cog, cog),
        "study_type": stype, "gradeable": int(single),
        "answer_letter": ans.upper() if single else "",
        "n_options": len(ch), "choices_src": ch_src,
        "has_unit": int(bool(UNIT_RX.search(plain))),
        "has_marks": int(bool(MARKS_RX.search(plain) or (r["marks"] or "").strip())),
        "has_stmt_III": int(bool(STMT_RX.search(plain))),
        "evidence": "|".join(dict.fromkeys(ev)),
        "rule_confidence": "high" if (paper or ch_src != "none" or single) else "medium",
        "quality": "high" if r["stem_source"] == "vlm" else "low",
        "stem_source": r["stem_source"], "answer_type": r["answer_type"],
        "has_visual": int(r["has_visual"] == "1"),
    }


# ------------------------------------------------------------ L2 embedding
def embed_batch(texts: list[str]) -> list[list[float]]:
    payload = json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(OLLAMA, data=payload,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            d = json.loads(resp.read())
    except urllib.error.HTTPError as _e:
        _body = _e.read().decode(errors="replace")[:300]
        print("EMBED-HTTP%d n=%d body=%s" % (_e.code, len(texts), _body), flush=True)
        raise
    v = d.get("embeddings", [])
    if len(v) != len(texts):
        raise RuntimeError("embed count mismatch: %d vs %d" % (len(v), len(texts)))
    return v


def embed_all(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        out.extend(embed_batch(texts[i:i + BATCH]))
        if (len(out) // BATCH) % 8 == 0 or len(out) == len(texts):
            print("  embedded %d/%d" % (len(out), len(texts)), flush=True)
    return out


def norm(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def csv_write(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: (("'" + str(v)) if isinstance(v, str)
                            and v[:1] in ("=", "+", "-", "@") else v)
                        for k, v in r.items()})


def load_bank(all_langs: bool = False) -> list[dict]:
    rows = list(csv.DictReader(BANK.open(encoding="utf-8-sig", newline="")))
    if all_langs:
        return rows
    return [r for r in rows if (r["language"] or "").strip() == "en"]


def l2_text(r: dict) -> str:
    """嵌入用文本：题干 + 选项 + 化学式 + 图表说明（与既有口径一致）。"""
    return strip_tags((r["stem"] or "") + " " + (r["options"] or "") + " "
                      + (r["formulas"] or "") + " " + (r["chart"] or ""))


def l2_score(l0: list[dict], texts: list[str], tax: list[dict],
             dv: list[list[float]], margin: float) -> None:
    """把 top1..3 / margin / decision 原地写进 l0（texts 与 l0 顺序对齐）。"""
    qs = [("search_query: " + t)[:MAX_CHARS] for t in texts]
    print("L2 embedding %d queries via %s" % (len(qs), EMBED_MODEL), flush=True)
    qv = [norm(v) for v in embed_all(qs)]
    # m-bio perf: N*T*768 pure-Python dot products took >5 min and hit
    # the tool timeout. numpy float64 matmul is numerically the same operation
    # and finishes in ~1 s; .tolist() keeps Python float semantics for
    # round()/json.dumps/CSV downstream.
    import numpy as np
    score_matrix = (np.asarray(qv, dtype=np.float64)
                    @ np.asarray(dv, dtype=np.float64).T).tolist()
    for i, x in enumerate(l0):
        scores = score_matrix[i]
        top = sorted(range(len(scores)), key=lambda j: -scores[j])[:3]
        s1, s2 = scores[top[0]], scores[top[1]]
        c1 = tax[top[0]]["code"]
        # verify_classify checks (margin>=0.025)==(decision=='auto') using the
        # ROUNDED margin/top scores written to CSV. Decide on the same rounded
        # value so the shipped row is self-consistent (raw s1-s2 could be
        # 0.024999..., round to 0.025, but decide "review" -> contradiction).
        m_rounded = round(s1 - s2, 4)
        # m-bio: 生物编号是 "A1.1.1" 无空格；strand 直接取词表列，
        # topic2 取前两段编号（如 A1.1）。化学版按空格切分的写法不适用。
        parts = c1.split(".")
        x.update({
            "top1_code": c1, "top1_title": tax[top[0]].get("title", ""),
            "top1_score": round(s1, 4),
            "top2_code": tax[top[1]]["code"], "top2_score": round(s2, 4),
            "top3_code": tax[top[2]]["code"], "top3_score": round(scores[top[2]], 4),
            "margin": m_rounded,
            "topic_decision": "auto" if m_rounded >= margin else "review",
            "strand": tax[top[0]].get("strand", ""),
            "topic2": ".".join(parts[:2]) if len(parts) >= 2 else c1,
            "method": "nomic-embed-text cosine / zero-shot / 2025 syllabus",
        })


def load_tax() -> list[dict]:
    return list(csv.DictReader(TAX_SRC.open(encoding="utf-8-sig", newline="")))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-embed", action="store_true")
    ap.add_argument("--margin", type=float, default=MARGIN_DEFAULT)
    ap.add_argument("--all-langs", action="store_true",
                    help="m05390: 同时给 non-en 行跑 L0+L2，写 V2_CLASSIFIED_ALL.csv")
    a = ap.parse_args()

    global BLOCK_QIDS, GLUED_QIDS
    BLOCK_QIDS = load_block_qids()
    GLUED_QIDS = load_glued_qids()
    print("answer-block qids=%d glued answer qids=%d" % (len(BLOCK_QIDS), len(GLUED_QIDS)), flush=True)
    en = load_bank()
    # m05390: non-en rows inherit nothing -- TZ1/TZ2 keep ~75% identical stems, so
    # file-level pairing to an English paper is undecidable. They get their own pass.
    ne = ([r for r in load_bank(all_langs=True) if (r["language"] or "").strip() != "en"]
          if a.all_langs else [])
    if a.limit:
        en = en[:a.limit]
        ne = ne[:a.limit]
    print("V2 EN rows=%d non-EN rows=%d" % (len(en), len(ne)), flush=True)
    if not en:
        print("FAIL: no english rows", flush=True)
        return 2

    l0 = [classify_l0(r) for r in en]
    l0_ne = [classify_l0(r) for r in ne]
    if l0_ne:
        print("L0 non-EN form=%s" % dict(Counter(x["form"] for x in l0_ne)), flush=True)
        print("L0 non-EN study_type=%s" % dict(Counter(x["study_type"] for x in l0_ne)), flush=True)
    print("L0 form=%s" % dict(Counter(x["form"] for x in l0)), flush=True)
    print("L0 study_type=%s" % dict(Counter(x["study_type"] for x in l0)), flush=True)

    tax = load_tax()
    csv_write(V2 / "V2_TOPIC_TAXONOMY.csv", tax)
    print("L1 taxonomy=%d" % len(tax), flush=True)
    if not tax:
        print("FAIL: empty taxonomy", flush=True)
        return 2
    by_code = {t["code"]: t for t in tax}

    if a.no_embed:
        for x in l0:
            x.update({"top1_code": "", "top1_title": "", "top1_score": "",
                      "top2_code": "", "top2_score": "", "top3_code": "", "top3_score": "",
                      "margin": "", "topic_decision": "no_embed", "strand": "", "topic2": "",
                      "method": "L0 only"})
        csv_write(V2 / "V2_CLASSIFIED.csv", l0)
        if l0_ne:
            for x in l0_ne:
                x.update({"top1_code": "", "top1_title": "", "top1_score": "",
                          "top2_code": "", "top2_score": "", "top3_code": "", "top3_score": "",
                          "margin": "", "topic_decision": "no_embed", "strand": "", "topic2": "",
                          "method": "L0 only"})
            csv_write(V2 / "V2_CLASSIFIED_ALL.csv", l0 + l0_ne)
            print("WROTE V2_CLASSIFIED_ALL.csv (%d rows, no_embed)"
                  % (len(l0) + len(l0_ne)), flush=True)
        print("SKIP L2 (--no-embed)", flush=True)
        return 0

    docs = ["search_document: " + t["doc_text"] for t in tax]
    print("L2 embedding %d docs via %s" % (len(docs), EMBED_MODEL), flush=True)
    dv = [norm(v) for v in embed_all(docs)]
    print("L2 dim=%d" % len(dv[0]), flush=True)

    l2_score(l0, [l2_text(r) for r in en], tax, dv, a.margin)
    csv_write(V2 / "V2_CLASSIFIED.csv", l0)
    if l0_ne:
        l2_score(l0_ne, [l2_text(r) for r in ne], tax, dv, a.margin)
        csv_write(V2 / "V2_CLASSIFIED_ALL.csv", l0 + l0_ne)
        print("WROTE V2_CLASSIFIED_ALL.csv (%d rows: %d EN + %d non-EN)"
              % (len(l0) + len(l0_ne), len(l0), len(l0_ne)), flush=True)

    stats = {
        "source": "data/v2full/QBANK_V2.csv (language=='en')",
        "questions": len(l0),
        "taxonomy_labels": len(tax),
        "study_type": dict(Counter(x["study_type"] for x in l0)),
        "form": dict(Counter(x["form"] for x in l0)),
        "cognitive": dict(Counter(x["cognitive"] for x in l0)),
        "level": dict(Counter(x["level"] for x in l0)),
        "paper": dict(Counter(x["paper"] or "unknown" for x in l0)),
        "quality": dict(Counter(x["quality"] for x in l0)),
        "choices_src": dict(Counter(x["choices_src"] for x in l0)),
        "rule_confidence": dict(Counter(x["rule_confidence"] for x in l0)),
        "topic_decision": dict(Counter(x["topic_decision"] for x in l0)),
        "strand": dict(Counter(x["strand"] or "none" for x in l0)),
        "topic2": dict(Counter(x["topic2"] or "none" for x in l0)),
        "margin_median": sorted(x["margin"] for x in l0)[len(l0) // 2],
        "top1_distribution": dict(Counter(x["top1_code"] for x in l0).most_common(20)),
        "embed_model": EMBED_MODEL, "embed_dim": len(dv[0]),
        "prefixes": {"query": "search_query: ", "document": "search_document: "},
        "margin_threshold": a.margin,
        "non_en": ({"questions": len(l0_ne),
                    "study_type": dict(Counter(x["study_type"] for x in l0_ne)),
                    "form": dict(Counter(x["form"] for x in l0_ne)),
                    "topic_decision": dict(Counter(x["topic_decision"] for x in l0_ne)),
                    "inherit": "none (own L0+L2 pass; TZ1/TZ2 stems overlap ~75%)"}
                   if l0_ne else {}),
    }
    (V2 / "V2_CLASSIFY_STATS.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print("DONE stats=%s" % json.dumps({
        k: stats[k] for k in ("questions", "taxonomy_labels", "study_type",
                              "topic_decision", "margin_median")
    }, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

