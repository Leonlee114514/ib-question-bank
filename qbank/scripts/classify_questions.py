"""题型 + 知识点双层分类原型（全量可跑，零新增第三方依赖）。

L0 规则层  : 题型（form / cognitive / paper / level）——元数据 + 正则，100% 覆盖
L1 标签体系: 从官方 IB Chemistry Guide (first assessment 2025) 抽受控词表
L2 语义召回: 本机 Ollama nomic-embed-text，题干 vs 标签描述余弦 top-k
L3 拒判    : margin 小的样本标 review，交给本地 qwen3:14b / 人工复核

用法:
  .venv/Scripts/python.exe scripts/classify_questions.py            # 已配对的 3444 题
  .venv/Scripts/python.exe scripts/classify_questions.py --all      # 全部题干侧 9949 行（不需要答案）
  .venv/Scripts/python.exe scripts/classify_questions.py --limit 200
  .venv/Scripts/python.exe scripts/classify_questions.py --no-embed # 只出 L0 + taxonomy

--all 说明：分类只需要题干文本 + 元数据（RED 回路证明答案增强收益≈0），
所以不必限制在 PAIRS.csv。QUESTIONS.csv 里 doc_type ∈ {practice,compiled_book,
question_paper} 的 9949 行全部可分类；--all 输出 *_ALL.csv 不覆盖已交付的 3444 版。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
GUIDE_PDF = DATA / "pdfs" / "crushchemistry" / "IB Chem Guide 2025_gdrive.pdf"
GUIDE_TXT = DATA / "IB_CHEM_GUIDE_2025.txt"
OLLAMA = "http://127.0.0.1:11434/api/embed"
EMBED_MODEL = "nomic-embed-text"
BATCH = 96
MAX_CHARS = 1100

# ---------------------------------------------------------------- L1 taxonomy
CODE_RX = re.compile(r"(?m)^((?:Structure|Reactivity)\s+(\d)\.(\d)(?:\.(\d))?)—([^\r\n]+)")
NOISE_RX = re.compile(
    r"(?i)(© International|Chemistry guide\s*$|First assessment 2025\s*$|"
    r"^–\s*\d+\s*–|www\.|ibo\.org|Turn over|all rights reserved)"
)


def guide_text() -> str:
    if GUIDE_TXT.exists() and GUIDE_TXT.stat().st_size > 100_000:
        return GUIDE_TXT.read_text(encoding="utf-8")
    p = subprocess.run(
        ["pdftotext", "-layout", "-enc", "UTF-8", str(GUIDE_PDF), "-"],
        capture_output=True,
    )
    if p.returncode != 0:
        raise RuntimeError("pdftotext failed: " + p.stderr.decode("utf-8", "replace")[:200])
    t = p.stdout.decode("utf-8", "replace")
    GUIDE_TXT.write_text(t, encoding="utf-8")
    return t


def build_taxonomy(t: str) -> list[dict]:
    hits = list(CODE_RX.finditer(t))
    out: list[dict] = []
    for i, m in enumerate(hits):
        code = re.sub(r"\s+", " ", m.group(1)).strip()
        title = m.group(5).strip()
        end = hits[i + 1].start() if i + 1 < len(hits) else min(len(t), m.end() + 3000)
        body = t[m.end():end]
        lines = [
            re.sub(r"\s{2,}", " ", ln).strip()
            for ln in body.splitlines()
            if len(ln.strip()) > 25 and not NOISE_RX.search(ln)
        ]
        desc = " ".join(lines)[:900]
        parts = [x for x in (m.group(2), m.group(3), m.group(4)) if x]
        out.append({
            "code": code,
            "strand": code.split()[0],
            "level": len(parts),
            "title": title,
            "description": desc,
            "doc_text": (code + " — " + title + ". " + desc)[:MAX_CHARS],
        })
    # 去重（正文里同一 code 会因跨页重复出现），保留描述最长的
    best: dict[str, dict] = {}
    for r in out:
        if r["code"] not in best or len(r["description"]) > len(best[r["code"]]["description"]):
            best[r["code"]] = r
    return sorted(best.values(), key=lambda r: r["code"])


# ---------------------------------------------------------------- L0 question type
CALC_TERMS = r"calculate|determine|deduce|compute|estimate|derive|evaluate\s+numerically"
EXPL_TERMS = r"explain|suggest|discuss|justify|account for|outline\s+why"
RECALL_TERMS = r"state|identify|define|list|name|give|write|state\s+the"
DATA_TERMS = r"graph|table|data|sketch|plot|deduce from|using the|from the|curve|axis|intercept|gradient|trend"
DRAW_TERMS = r"draw|sketch|annotate|label|construct"
COMP_TERMS = r"compare|distinguish|contrast|difference|similarit"
OPT_RX = re.compile(r"(?s)\bA[.)]\s*.{0,600}?\bB[.)]\s*.{0,600}?\bC[.)]\s*.{0,600}?\bD[.)]")
UNIT_RX = re.compile(
    r"\b\d+(?:\.\d+)?\s*(?:mol|g\b|cm3|dm3|kJ|K\b|Pa|V\b|atm|ppm|%|mol\s*dm|kJ\s*mol|g\s*mol)",
    re.I,
)
MARKS_RX = re.compile(r"\[\s*\d+\s*\]|\(\s*\d+\s*marks?\s*\)", re.I)
STMT_RX = re.compile(r"\b(?:I|II|III)\.\s|which statements|which of the following", re.I)


def paper_of(vk: str) -> str:
    m = re.findall(r"paper[_-]?(\d[ab]?)", vk, re.I)
    return m[0].lower() if m else "none"


def level_of(vk: str, qf: str, af: str) -> str:
    s = (vk + " " + qf + " " + af).lower()
    has_hl, has_sl = bool(re.search(r"(?:^|[^a-z])hl(?:$|[^a-z])", s)), bool(
        re.search(r"(?:^|[^a-z])sl(?:$|[^a-z])", s)
    )
    return "HL" if has_hl and not has_sl else ("SL" if has_sl and not has_hl else "unknown")


FORM_BY_PAPER = {
    "1": "mcq_single", "1a": "mcq_single", "1b": "data_based",
    "2": "structured_extended", "3": "old_syllabus_option",
}


def classify_type(r: dict) -> dict:
    q = r["question_text"]
    vk = r["volume_key"]
    paper = paper_of(vk)
    form = FORM_BY_PAPER.get(paper, "practice")
    if r["answer_type"] == "mcq_letter":
        form = "mcq_single" if form in ("practice", "old_syllabus_option") else form
        if paper in ("none", "3"):
            form = "mcq_single"
    elif r["answer_type"] == "iblaurel_key":
        form = "practice_short"
    elif r["answer_type"] == "markscheme_text":
        form = form if form != "practice" else "structured_extended"
    if r.get("question_doc_type") == "compiled_book" and r["answer_type"] == "none":
        form = "compiled_book"

    low = q.lower()
    terms = {
        "calculation": bool(re.search(CALC_TERMS, low)),
        "explanation": bool(re.search(EXPL_TERMS, low)),
        "recall": bool(re.search(RECALL_TERMS, low)),
        "data_interpretation": bool(re.search(DATA_TERMS, low)) or "graph" in vk.lower() or "data" in vk.lower(),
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

    n_opt = len(re.findall(r"(?<![A-Za-z])[A-D][.)]\s", q))
    evidence = []
    if OPT_RX.search(q):
        evidence.append("ABCD")
    if terms["calculation"]:
        evidence.append("calc_cmd")
    if terms["data_interpretation"]:
        evidence.append("data")
    if UNIT_RX.search(q):
        evidence.append("unit")
    if MARKS_RX.search(q):
        evidence.append("marks")
    if STMT_RX.search(q):
        evidence.append("stmt_III")
    for k, v in terms.items():
        if v and k not in ("calculation", "data_interpretation"):
            evidence.append("cmd_" + k)
    return {
        "pair_id": r["pair_id"], "qnum": r["qnum"],
        "paper": paper, "level": level_of(vk, r["question_file"], r["answer_file"]),
        "form": form, "cognitive": cog, "answer_type": r["answer_type"],
        "n_options_letters": min(n_opt, 8),
        "has_ABCD": int(bool(OPT_RX.search(q))),
        "has_unit": int(bool(UNIT_RX.search(q))),
        "has_marks": int(bool(MARKS_RX.search(q))),
        "has_stmt_III": int(bool(STMT_RX.search(q))),
        "n_marks": r["n_marks"], "n_subparts": r["n_subparts"],
        "session": r["session"],
        "rule_confidence": "high" if (OPT_RX.search(q) or paper != "none") else "medium",
        "evidence": "|".join(dict.fromkeys(evidence)),
        "question_file": r["question_file"],
        "question_text": q, "answer_text": r.get("answer_text", ""),
    }


# ---------------------------------------------------------------- L2 embedding
def embed_batch(texts: list[str]) -> list[list[float]]:
    payload = json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8")
    req = urllib.request.Request(
        OLLAMA, data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        d = json.loads(resp.read())
    v = d.get("embeddings", [])
    if len(v) != len(texts):
        raise RuntimeError("embed count mismatch: %d vs %d" % (len(v), len(texts)))
    return v


def embed_all(texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), BATCH):
        out.extend(embed_batch(texts[i:i + BATCH]))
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
            w.writerow({
                k: (("'" + str(v)) if isinstance(v, str)
                    and v[:1] in ("=", "+", "-", "@") else v)
                for k, v in r.items()
            })


# ---------------------------------------------------------------- --all 输入
STEM_TYPES = {"practice", "compiled_book", "question_paper"}


def vk_of(url: str) -> str:
    """卷身份：unquote 后小写，保留 paper_1 / hl 等供 paper_of / level_of 匹配。"""
    return unquote(url).split("?")[0].lower()


def session_of(url: str) -> str:
    """与 pair_questions.py 相同的考季抽取。"""
    u = unquote(url)
    y = re.search(r"/(\d{4})\s*Examination\s*Session", u, re.I)
    s = re.search(r"/(May|November|More\s*Papers)\s*((?:M|N)?\d{2,4})", u, re.I)
    year = y.group(1) if y else ""
    label = (s.group(1)[:1].upper() + s.group(2)) if s else ""
    return year + ("/" + label if label else "")


def all_rows() -> list[dict]:
    """QUESTIONS.csv 全部题干侧行 → 与 PAIRS 兼容的记录（答案字段留空）。"""
    man = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(encoding="utf-8-sig")))
    by_name = {(m["source"], m["filename"]): m["url"] for m in man}
    qs = list(csv.DictReader((DATA / "QUESTIONS.csv").open(encoding="utf-8-sig")))
    out: list[dict] = []
    hit = 0
    for i, r in enumerate(qs, 1):
        if r["doc_type"] not in STEM_TYPES:
            continue
        url = by_name.get((r["source"], r["file"]), "")
        hit += bool(url)
        out.append({
            "pair_id": "A%06d" % i,
            "qnum": r["qnum"],
            "question_text": r["text"],
            "answer_type": "none",
            "volume_key": vk_of(url),
            "question_file": r["file"],
            "answer_file": "",
            "n_marks": r["n_marks"], "n_subparts": r["n_subparts"],
            "session": session_of(url),
            "question_doc_type": r["doc_type"],
            "source": r["source"],
        })
    print("all_rows: stem=%d manifest_url_hit=%d (%.1f%%)" % (
        len(out), hit, 100.0 * hit / max(len(out), 1)), flush=True)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--no-embed", action="store_true")
    ap.add_argument("--all", action="store_true",
                    help="分类全部题干侧 9949 行（QUESTIONS.csv），不需答案")
    ap.add_argument("--margin", type=float, default=0.025, help="review 阈值(top1-top2)")
    a = ap.parse_args()

    suffix = "_ALL" if a.all else ""
    pairs = all_rows() if a.all else list(
        csv.DictReader((DATA / "PAIRS.csv").open(encoding="utf-8-sig")))
    if a.limit:
        pairs = pairs[:a.limit]
    print("mode=%s rows=%d" % ("all" if a.all else "paired", len(pairs)), flush=True)

    # L0
    types = [classify_type(r) for r in pairs]
    csv_write(DATA / ("QUESTION_TYPES%s.csv" % suffix), types)
    print("L0 form=%s" % dict(Counter(r["form"] for r in types)), flush=True)
    print("L0 cognitive=%s" % dict(Counter(r["cognitive"] for r in types)), flush=True)

    # L1
    tax = build_taxonomy(guide_text())
    csv_write(DATA / ("TOPIC_TAXONOMY%s.csv" % suffix), tax)
    print("L1 taxonomy=%d (level2=%d level3=%d)" % (
        len(tax), sum(r["level"] == 2 for r in tax), sum(r["level"] == 3 for r in tax)
    ), flush=True)
    if not tax:
        print("FAIL: empty taxonomy", flush=True)
        return 2

    if a.no_embed:
        print("SKIP L2 (--no-embed)", flush=True)
        return 0

    # L2 —— Nomic 官方前缀：query 用 search_query，document 用 search_document
    docs = ["search_document: " + r["doc_text"] for r in tax]
    qs = ["search_query: " + re.sub(r"\s+", " ", r["question_text"])[:MAX_CHARS] for r in pairs]
    print("L2 embedding %d docs + %d queries via %s" % (len(docs), len(qs), EMBED_MODEL), flush=True)
    dv = [norm(v) for v in embed_all(docs)]
    qv = [norm(v) for v in embed_all(qs)]
    print("L2 dim=%d" % len(dv[0]), flush=True)

    rows: list[dict] = []
    for i, r in enumerate(pairs):
        scores = [sum(x * y for x, y in zip(qv[i], d)) for d in dv]
        top = sorted(range(len(scores)), key=lambda j: -scores[j])[:3]
        s1, s2 = scores[top[0]], scores[top[1]]
        margin = s1 - s2
        rows.append({
            "pair_id": r["pair_id"], "qnum": r["qnum"],
            "source": r.get("source", ""), "session": r.get("session", ""),
            "top1_code": tax[top[0]]["code"], "top1_score": round(s1, 4),
            "top2_code": tax[top[1]]["code"], "top2_score": round(s2, 4),
            "top3_code": tax[top[2]]["code"], "top3_score": round(scores[top[2]], 4),
            "margin": round(margin, 4),
            "decision": "auto" if margin >= a.margin else "review",
            "method": "nomic-embed-text cosine / zero-shot",
            "form": types[i]["form"], "cognitive": types[i]["cognitive"],
            "question_text": re.sub(r"\s+", " ", r["question_text"])[:400],
        })
    csv_write(DATA / ("QUESTION_TOPICS%s.csv" % suffix), rows)

    stats = {
        "mode": "all" if a.all else "paired",
        "pairs": len(pairs),
        "taxonomy_labels": len(tax),
        "taxonomy_by_strand": dict(Counter(r["strand"] for r in tax)),
        "form": dict(Counter(r["form"] for r in types)),
        "cognitive": dict(Counter(r["cognitive"] for r in types)),
        "level": dict(Counter(r["level"] for r in types)),
        "rule_confidence": dict(Counter(r["rule_confidence"] for r in types)),
        "topic_decision": dict(Counter(r["decision"] for r in rows)),
        "margin_min": min(r["margin"] for r in rows),
        "margin_median": sorted(r["margin"] for r in rows)[len(rows) // 2],
        "top1_distribution": dict(Counter(r["top1_code"] for r in rows).most_common(20)),
        "embed_model": EMBED_MODEL, "embed_dim": len(dv[0]),
        "prefixes": {"query": "search_query: ", "document": "search_document: "},
    }
    (DATA / ("CLASSIFY_STATS%s.json" % suffix)).write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("DONE stats=%s" % json.dumps({
        k: stats[k] for k in ("pairs", "taxonomy_labels", "topic_decision",
                              "margin_median", "rule_confidence")
    }, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
