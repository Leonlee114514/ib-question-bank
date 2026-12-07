"""题干 <-> 答案配对流水线。

输入：
  data/QUESTIONS.csv        13678 行逐题文本（text_to_questions.py 产出）
  data/PDF_MANIFEST.csv      972 行，含每个 PDF 的原始 contentUrl（配对键来源）
输出：
  data/PAIRS.csv            一行一道「题干+答案」，utf-8-sig + 公式注入 guard
  data/PAIRS.jsonl          同上，JSON Lines
  data/VOLUMES.csv          卷级配对清单（哪套题卷配上了哪套答案卷）
  data/VOLUME_ANSWERS.csv   卷级答案兜底：一卷一行 + 该卷完整 markscheme 文本
  data/UNPAIRED.csv         未逐题配上的题干/答案，带 reason
  data/PAIRS.db             SQLite：pairs / volumes / unpaired / volume_answers 四张表
  data/PAIR_STATS.json      汇总数字
  PAIR_REPORT.md            方法 + 数字 + 边界

配对键（本机实测，见 pair_probe*.json 的探测结论，已清理）：
  1) 严格卷键 canon(url)：把 contentUrl 反转义（%20 -> 空格），
     目录树归一化（小写、去空格/下划线），basename 去掉 markscheme/MS/_M
     等后缀并去掉非字母数字。QP 与 MS 的 canon 值相等即为同一套卷。
     实测 226 套、0 歧义。
     为什么不用正文卷号：QP 抬头是 N18/4/CHEMI/HPM/... 或 2225-6207，
     MS 抬头是 8824-9540M / Markscheme May 2025...，两套编号不同源。
     为什么不用文件名：同年份同 paper 的 HL/SL/TZ/语言变体会撞键，
     必须带上 contentUrl 的考季目录（2010 Examination Session / May 2010 ...）。
  2) iBLaurel 特例：Questions PDF 与 Answers PDF 是两个文件，
     Answers 被 text_to_questions.py 也切成了 practice（Q1.-Q30. 锚点），
     按 topic 显式配对 30 题。

用法：
  .venv/Scripts/python.exe scripts/pair_questions.py                 # 全量
  .venv/Scripts/python.exe scripts/pair_questions.py --sample 5      # 每卷抽 5 题
  .venv/Scripts/python.exe scripts/pair_questions.py --limit 200     # 输出上限
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

QP_TYPES = {"question_paper", "compiled_book", "practice"}
MS_TYPES = {"mcq_answer_key", "markscheme"}

MS_WORDS = re.compile(r"(?:marks?\s*scheme|_?ms\b|answer\s*key|_M\b|answers?)", re.I)
NOISE_DIR = re.compile(r"[^a-z0-9]+")


def guard(v: object) -> object:
    """CSV 公式注入 guard：以 = + - @ 开头的文本前置单引号。"""
    if isinstance(v, str) and v and v[0] in "=+-@\t\r":
        return "'" + v
    return v


def canon(url: str) -> str:
    """卷身份：归一化目录树 + 去 markscheme 后缀的 basename。"""
    u = unquote(url).split("?")[0]
    parts = u.rsplit("/", 1)
    d = parts[0].rstrip("/") if len(parts) > 1 else ""
    b = parts[-1]
    b = re.sub(r"\.(pdf|zip)$", "", b, flags=re.I)
    b = MS_WORDS.sub("", b).lower()
    b = NOISE_DIR.sub("", b)
    d = NOISE_DIR.sub("", d.lower())
    return d + "/" + b


def session(url: str) -> str:
    """从 contentUrl 抽考季标签，如 2010/M2010、2025/N2025、2026/M26。"""
    u = unquote(url)
    y = re.search(r"/(\d{4})\s*Examination\s*Session", u, re.I)
    s = re.search(r"/(May|November|More\s*Papers)\s*((?:M|N)?\d{2,4})", u, re.I)
    year = y.group(1) if y else ""
    label = (s.group(1)[:1].upper() + s.group(2)) if s else ""
    return year + ("/" + label if label else "")


def is_ms_filename(name: str) -> bool:
    return bool(re.search(r"marks?\s*scheme|answers?|_M\b|\bMS\b", name, re.I))


def side(fname: str, doc_type: str, source: str) -> str | None:
    """判定一行属于题干侧还是答案侧。文件名优先级高于 doc_type。"""
    if source == "iblaurel":
        if re.search(r"answers?", fname, re.I):
            return "ms"
        if re.search(r"questions", fname, re.I):
            return "qp"
        return "qp"
    if doc_type in MS_TYPES:
        return "ms"
    if doc_type in QP_TYPES:
        return "qp"
    return None


def iblaurel_topic(fname: str) -> str:
    b = re.sub(r"_[0-9a-f]{8}\.(pdf|zip)$", "", fname, flags=re.I)
    b = re.sub(r"[_\s-]*(questions?|answers?)\s*$", "", b, flags=re.I)
    return NOISE_DIR.sub("", b.lower())


def load() -> tuple[list[dict], dict[str, str], dict[str, str], dict[str, str]]:
    qs = list(csv.DictReader((DATA / "QUESTIONS.csv").open(encoding="utf-8-sig")))
    man = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(encoding="utf-8-sig")))
    url_by_file = {r["filename"]: r["url"] for r in man}
    src_by_file = {r["filename"]: r["source"] for r in man}
    kind_by_file = {r["filename"]: r["kind"] for r in man}
    return qs, url_by_file, src_by_file, kind_by_file


def volume_index(qs: list[dict], url_by_file: dict[str, str],
                 src_by_file: dict[str, str]) -> tuple[dict, dict, dict]:
    """strict: canon(url) 相同的 QP/MS 卷；iblaurel: 同 topic 的 Questions/Answers。"""
    qp_vol: dict[str, list[str]] = defaultdict(list)
    ms_vol: dict[str, list[str]] = defaultdict(list)
    seen_type: dict[str, str] = {}

    for r in qs:
        f = r["file"]
        if f not in url_by_file:
            continue
        s = side(f, r["doc_type"], src_by_file.get(f, ""))
        if s is None:
            continue
        k = canon(url_by_file[f])
        (qp_vol if s == "qp" else ms_vol)[k].append(f)
        seen_type[f] = s

    # 去重成文件集合
    qp_vol = {k: sorted(set(v)) for k, v in qp_vol.items()}
    ms_vol = {k: sorted(set(v)) for k, v in ms_vol.items()}

    strict = sorted(k for k in qp_vol if k in ms_vol
                    and len(qp_vol[k]) == 1 and len(ms_vol[k]) == 1)

    # iBLaurel 显式：Questions <-> Answers 同 topic
    ibq: dict[str, str] = {}
    ibm: dict[str, str] = {}
    for f, s in seen_type.items():
        if src_by_file.get(f) != "iblaurel":
            continue
        if s == "qp":
            ibq[iblaurel_topic(f)] = f
        else:
            ibm[iblaurel_topic(f)] = f
    ib = sorted(t for t in ibq if t in ibm)

    return {"qp": qp_vol, "ms": ms_vol, "strict": strict}, {"ib": ib, "qp": ibq, "ms": ibm}, seen_type


def answer_kind(doc_type: str, text: str, source: str) -> str:
    if source == "iblaurel":
        return "iblaurel_key"
    if doc_type == "mcq_answer_key":
        return "mcq_letter"
    if doc_type == "markscheme":
        return "markscheme_text"
    return "other"


# 上游 text_to_questions.py 的锚点偶尔会把下一题吞进当前题段
# （如 Q2 段里出现 "3. 12 molecules..."）。检测出来打标，便于过滤/复核。
QNUM_IN_TEXT = re.compile(r"(?<![\w.])(\d{1,2})\.\s+(?=[A-Z«(])")


def quality_flag(qnum: str, qtext: str) -> str:
    try:
        cur = int(qnum)
    except ValueError:
        return ""
    nums = [int(n) for n in QNUM_IN_TEXT.findall(qtext) if n.isdigit()]
    # 出现「下一题号」= 题段粘连
    if any(cur < n <= cur + 3 for n in nums):
        return "spillover_next_qnum"
    return ""


def confidence(method: str, akind: str) -> str:
    if method in ("exact_url", "iblaurel_topic") and akind in ("mcq_letter", "iblaurel_key"):
        return "high"
    if method == "exact_url" and akind == "markscheme_text":
        return "medium"
    return "low"


def volume_answers(qs: list[dict], volume_rows: list[dict]) -> list[dict]:
    """卷级答案兜底表：一卷一行，附上该答案卷的完整文本。

    用途：Paper 2/3 的 markscheme 是表格体，上游切分器把整卷折叠成单个
    qnum，逐题 join 拿不到 q2..qN 的答案行。这张表让用户按 volume_key
    就能取到该卷完整 markscheme，再手工/二次解析定位到具体小题。
    """
    by_file: dict[str, list[dict]] = defaultdict(list)
    for r in qs:
        by_file[r["file"]].append(r)
    out: list[dict] = []
    for v in volume_rows:
        af = v["answer_file"]
        rows = sorted(by_file.get(af, []), key=lambda r: int(r["page"] or 0))
        qnums = sorted({r["qnum"] for r in rows if r["qnum"]},
                       key=lambda x: int(x) if x.isdigit() else 10**6)
        full = "\n".join(r["text"] for r in rows).strip()
        out.append({
            "volume_key": v["volume_key"],
            "pair_method": v["pair_method"],
            "session": v["session"],
            "source": v["source"],
            "question_file": v["question_file"],
            "answer_file": af,
            "answer_doc_type": rows[0]["doc_type"] if rows else "",
            "answer_qnum_count": len(qnums),
            "answer_qnums": ",".join(qnums),
            "answer_char_count": len(full),
            "answer_full_text": full,
        })
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=0, help="每卷最多输出 N 题")
    ap.add_argument("--limit", type=int, default=0, help="总输出行数上限")
    args = ap.parse_args()

    qs, url_by_file, src_by_file, kind_by_file = load()
    vols, ib, seen_type = volume_index(qs, url_by_file, src_by_file)

    print("questions rows:", len(qs), "| manifest urls:", len(url_by_file))
    print("strict volume pairs:", len(vols["strict"]), "| iblaurel pairs:", len(ib["ib"]))

    # ---- 卷级清单 ----
    volume_rows: list[dict] = []
    qp_file2vol: dict[str, str] = {}
    ms_file2vol: dict[str, str] = {}
    vol_meta: dict[str, dict] = {}

    for k in vols["strict"]:
        qf, mf = vols["qp"][k][0], vols["ms"][k][0]
        qp_file2vol[qf] = k
        ms_file2vol[mf] = k
        meta = {
            "volume_key": k, "pair_method": "exact_url", "session": session(url_by_file[qf]),
            "source": src_by_file.get(qf, ""),
            "question_file": qf, "answer_file": mf,
            "question_url": url_by_file[qf], "answer_url": url_by_file[mf],
        }
        vol_meta[k] = meta
        volume_rows.append(meta)

    for t in ib["ib"]:
        qf, mf = ib["qp"][t], ib["ms"][t]
        k = "iblaurel/" + t
        qp_file2vol[qf] = k
        ms_file2vol[mf] = k
        meta = {
            "volume_key": k, "pair_method": "iblaurel_topic", "session": "",
            "source": "iblaurel",
            "question_file": qf, "answer_file": mf,
            "question_url": url_by_file[qf], "answer_url": url_by_file[mf],
        }
        vol_meta[k] = meta
        volume_rows.append(meta)
        vol_meta[k]["pair_method"] = "iblaurel_topic"

    # ---- 逐题收集 ----
    qcells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    mcells: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for r in qs:
        f = r["file"]
        if f not in url_by_file or not r["qnum"]:
            continue
        s = side(f, r["doc_type"], src_by_file.get(f, ""))
        if s == "qp" and f in qp_file2vol:
            qcells[(qp_file2vol[f], r["qnum"])].append(r)
        elif s == "ms" and f in ms_file2vol:
            mcells[(ms_file2vol[f], r["qnum"])].append(r)

    joined = sorted((k for k in qcells if k in mcells),
                    key=lambda x: (x[0], int(x[1]) if x[1].isdigit() else 10**6, x[1]))
    if args.sample:
        cnt: Counter = Counter()
        kept = []
        for k in joined:
            cnt[k[0]] += 1
            if cnt[k[0]] <= args.sample:
                kept.append(k)
        joined = kept
    if args.limit:
        joined = joined[:args.limit]

    print("QP cells:", len(qcells), "| MS cells:", len(mcells),
          "| joined:", len(joined))

    # ---- 输出行 ----
    FIELDS = ("pair_id", "confidence", "pair_method", "answer_type", "quality_flag",
              "source", "session", "volume_key", "qnum",
              "question_file", "question_doc_type", "question_page", "question_text",
              "answer_file", "answer_doc_type", "answer_text",
              "n_marks", "n_subparts", "n_question_lines", "n_answer_lines")

    out_rows: list[dict] = []
    for i, (vol, qnum) in enumerate(joined, 1):
        qrows = sorted(qcells[(vol, qnum)], key=lambda r: int(r["page"] or 0))
        arows = sorted(mcells[(vol, qnum)], key=lambda r: int(r["page"] or 0))
        qtext = "\n".join(r["text"] for r in qrows).strip()
        atext = "\n".join(r["text"] for r in arows).strip()
        meta = vol_meta[vol]
        akind = answer_kind(arows[0]["doc_type"], atext, meta["source"])
        out_rows.append({
            "pair_id": f"P{i:06d}",
            "confidence": confidence(meta["pair_method"], akind),
            "pair_method": meta["pair_method"],
            "answer_type": akind,
            "quality_flag": quality_flag(qnum, qtext),
            "source": meta["source"],
            "session": meta["session"],
            "volume_key": vol,
            "qnum": qnum,
            "question_file": qrows[0]["file"],
            "question_doc_type": qrows[0]["doc_type"],
            "question_page": qrows[0]["page"],
            "question_text": qtext,
            "answer_file": arows[0]["file"],
            "answer_doc_type": arows[0]["doc_type"],
            "answer_text": atext,
            "n_marks": qrows[0]["n_marks"],
            "n_subparts": qrows[0]["n_subparts"],
            "n_question_lines": len(qrows),
            "n_answer_lines": len(arows),
        })

    # ---- 未配对 ----
    un_rows: list[dict] = []
    for (vol, qnum), rows in qcells.items():
        if (vol, qnum) in mcells:
            continue
        has_ms_cells = any(v == vol for (v, _q) in mcells)
        un_rows.append({
            "side": "question", "volume_key": vol, "qnum": qnum,
            "file": rows[0]["file"], "doc_type": rows[0]["doc_type"],
            "reason": "no_matching_answer_qnum" if has_ms_cells else "no_markscheme_volume",
            "text": "\n".join(r["text"] for r in rows)[:400],
        })
    for (vol, qnum), rows in mcells.items():
        if (vol, qnum) in qcells:
            continue
        has_qp_cells = any(v == vol for (v, _q) in qcells)
        un_rows.append({
            "side": "answer", "volume_key": vol, "qnum": qnum,
            "file": rows[0]["file"], "doc_type": rows[0]["doc_type"],
            "reason": "no_matching_question_qnum" if has_qp_cells else "no_question_volume",
            "text": "\n".join(r["text"] for r in rows)[:400],
        })

    # ---- 写 CSV / JSONL ----
    def write_csv(path: Path, fields: tuple, rows: list[dict]) -> int:
        n = 0
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(fields))
            w.writeheader()
            for r in rows:
                w.writerow({k: guard(r.get(k, "")) for k in fields})
                n += 1
        return n

    n_pairs = write_csv(DATA / "PAIRS.csv", FIELDS, out_rows)
    with (DATA / "PAIRS.jsonl").open("w", encoding="utf-8") as fh:
        for r in out_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    VF = ("volume_key", "pair_method", "session", "source",
          "question_file", "answer_file", "question_url", "answer_url")
    n_vols = write_csv(DATA / "VOLUMES.csv", VF, volume_rows)

    UF = ("side", "volume_key", "qnum", "file", "doc_type", "reason", "text")
    n_un = write_csv(DATA / "UNPAIRED.csv", UF, un_rows)

    va_rows = volume_answers(qs, volume_rows)
    VAF = ("volume_key", "pair_method", "session", "source",
           "question_file", "answer_file", "answer_doc_type",
           "answer_qnum_count", "answer_qnums", "answer_char_count",
           "answer_full_text")
    n_va = write_csv(DATA / "VOLUME_ANSWERS.csv", VAF, va_rows)

    # ---- SQLite ----
    db = DATA / "PAIRS.db"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    for table, fields, rows in (("pairs", FIELDS, out_rows),
                                ("volumes", VF, volume_rows),
                                ("unpaired", UF, un_rows),
                                ("volume_answers", VAF, va_rows)):
        cols = ", ".join(f'"{c}" TEXT' for c in fields)
        con.execute(f"CREATE TABLE {table} ({cols})")
        con.executemany(
            f"INSERT INTO {table} VALUES ({','.join('?' * len(fields))})",
            [tuple(str(r.get(c, "")) for c in fields) for r in rows])
    con.execute("CREATE INDEX idx_pairs_vol ON pairs(volume_key, qnum)")
    con.execute("CREATE INDEX idx_pairs_conf ON pairs(confidence)")
    con.commit()
    con.close()

    # ---- 统计 ----
    stats = {
        "input_question_rows": len(qs),
        "input_manifest_urls": len(url_by_file),
        "volume_pairs_strict": len(vols["strict"]),
        "volume_pairs_iblaurel": len(ib["ib"]),
        "volume_pairs_total": len(volume_rows),
        "qp_cells": len(qcells), "ms_cells": len(mcells),
        "joined_cells": len(joined),
        "pairs_written": n_pairs,
        "volumes_written": n_vols,
        "unpaired_written": n_un,
        "volume_answers_written": n_va,
        "by_confidence": dict(Counter(r["confidence"] for r in out_rows)),
        "by_answer_type": dict(Counter(r["answer_type"] for r in out_rows)),
        "by_pair_method": dict(Counter(r["pair_method"] for r in out_rows)),
        "by_quality_flag": dict(Counter(r["quality_flag"] or "clean" for r in out_rows)),
        "unpaired_by_reason": dict(Counter(r["reason"] for r in un_rows)),
        "unpaired_by_side": dict(Counter(r["side"] for r in un_rows)),
        "volumes_by_session": dict(Counter(r["session"] for r in volume_rows)),
        "volume_answers_by_doc_type": dict(Counter(r["answer_doc_type"] for r in va_rows)),
        "volume_answers_by_qnum_count": dict(Counter(
            "collapsed_1" if int(r["answer_qnum_count"]) <= 1
            else ("partial_2_9" if int(r["answer_qnum_count"]) < 10 else "full_10plus")
            for r in va_rows)),
    }
    (DATA / "PAIR_STATS.json").write_text(
        json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print("pairs:", n_pairs, "| volumes:", n_vols,
          "| volume_answers:", n_va, "| unpaired:", n_un)
    print("confidence:", stats["by_confidence"])
    print("answer_type:", stats["by_answer_type"])
    print("quality:", stats["by_quality_flag"])
    print("unpaired reason:", stats["unpaired_by_reason"])
    print("-> PAIRS.csv / PAIRS.jsonl / VOLUMES.csv / VOLUME_ANSWERS.csv / "
          "UNPAIRED.csv / PAIRS.db / PAIR_STATS.json")


if __name__ == "__main__":
    main()
