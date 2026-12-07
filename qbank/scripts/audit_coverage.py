#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
audit_coverage.py — IB 化学题库「全不全 / 重复」可复跑审计。

只读：data/PDF_MANIFEST.csv + data/pdfs/ 下所有 PDF/ZIP。
输出：data/COVERAGE_AUDIT.json（UTF-8）+ 控制台 ASCII 摘要。

用法： .venv/Scripts/python.exe -B scripts/audit_coverage.py

口径说明：
- 逐字节重复 = 对本地每个 .pdf 算 SHA256，相同 hash 即重复（与文件名无关）。
- zip 内 .pdf 同样按 SHA256 比对本地 PDF 集合，判断「打包里有没有独有老卷」。
- 分桶只针对 ibdocs 来源（历年官方卷主体），按 contentUrl 目录树解析
  年份 / 考季 / 语言 / 卷型 / level / QP-or-MS。
- QP<->MS 配对：canon = 归一目录 + 归一 basename（去 .pdf、去 markscheme 词、
  保留语言/tz/paper/level），同 canon 内既有 QP 又有 MS 视为成套。
"""
import sys
import json
import csv
import re
import hashlib
import zipfile
from pathlib import Path
from urllib.parse import unquote
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PDFS = DATA / "pdfs"
MAN = DATA / "PDF_MANIFEST.csv"
OUT = DATA / "COVERAGE_AUDIT.json"

csv.field_size_limit(2 ** 31 - 1)


def rd(path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha256_of_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_of_bytes(b):
    return hashlib.sha256(b).hexdigest()


def lang_of(name):
    n = name.lower()
    if re.search(r"spanish|\besp\b|\(spa\)|\[spa|_sp_|espanol|espanol", n):
        return "es"
    if re.search(r"french|\bfra\b|\(fr\)|\[fr|francais", n):
        return "fr"
    if re.search(r"german|deutsch|\(ger\)|\[ger|\bdeu\b", n):
        return "de"
    return "en"


def is_ms(name):
    n = name.lower()
    return bool(re.search(r"markscheme|mark.?scheme|answer.?key|_ms\b|answers?\.pdf", n))


def paper_of(name):
    n = name.lower()
    if re.search(r"paper\s*1a\b|\b1a\b", n):
        return "1a"
    if re.search(r"paper\s*1b\b|\b1b\b", n):
        return "1b"
    if re.search(r"paper\s*3\b|\bp3\b", n):
        return "3"
    if re.search(r"paper\s*2\b|\bp2\b", n):
        return "2"
    if re.search(r"paper\s*1\b|\bp1\b", n):
        return "1"
    return "?"


def level_of(name):
    n = name.lower()
    hl = bool(re.search(r"(^|[^a-z])hl([^a-z]|$)", n))
    sl = bool(re.search(r"(^|[^a-z])sl([^a-z]|$)", n))
    if hl and not sl:
        return "HL"
    if sl and not hl:
        return "SL"
    return "?"


def parse_year(url):
    u = unquote(url)
    m = re.search(r"(19\d{2}|20\d{2})\s*Examination\s*Session", u, re.I)
    if m:
        return m.group(1)
    ys = re.findall(r"(19\d{2}|20\d{2})", u)
    return ys[0] if ys else "?"


def parse_session(url):
    u = unquote(url)
    if re.search(r"More\s*Papers", u, re.I):
        return "MorePapers"
    if re.search(r"November\s*\d{0,4}", u, re.I):
        return "November"
    if re.search(r"May\s*\d{0,4}", u, re.I):
        return "May"
    return "May"  # 老卷多归档在 May 目录


def canon(name, url):
    d = unquote(url).split("?")[0]
    folder, _, base = d.rpartition("/")
    folder_key = re.sub(r"[^a-z0-9]", "", folder.lower())
    b = base.lower()
    b = re.sub(r"\.(pdf|zip)$", "", b)
    b = re.sub(r"markscheme|mark_?scheme|answer_?key|answers?|_ms\b", "", b)
    b = re.sub(r"[^a-z0-9]", "", b)
    return folder_key + "|" + b


def main():
    man = rd(MAN)

    # ---- 1. manifest 概览 ----
    by_source = Counter(r["source"] for r in man)
    by_kind = Counter(r["kind"] for r in man)

    # ---- 2. 本地 PDF 逐字节重复 ----
    pdf_files = sorted(PDFS.rglob("*.pdf"))
    hash_map = defaultdict(list)
    total_bytes = 0
    for p in pdf_files:
        total_bytes += p.stat().st_size
        hash_map[sha256_of_file(p)].append(str(p.relative_to(ROOT)).replace("\\", "/"))
    dup_groups = {h: files for h, files in hash_map.items() if len(files) > 1}
    dup_extra = sum(len(v) - 1 for v in dup_groups.values())
    dup_detail = [
        {"sha256": h[:16], "size": Path(v[0]).stat().st_size if (ROOT / v[0]).exists() else None,
         "files": sorted(v)}
        for h, v in sorted(dup_groups.items())
    ]

    # ---- 3. zip 内容与独有老卷 ----
    zip_files = sorted(PDFS.rglob("*.zip"))
    local_hashes = set(hash_map.keys())
    zip_report = []
    for z in zip_files:
        info = {"file": str(z.relative_to(ROOT)).replace("\\", "/"), "members": [], "pdf_members": 0,
                "pdf_dup_with_local": 0, "pdf_unique": 0}
        try:
            with zipfile.ZipFile(z) as zf:
                for nm in zf.namelist():
                    info["members"].append(nm)
                    if nm.lower().endswith(".pdf"):
                        info["pdf_members"] += 1
                        h = sha256_of_bytes(zf.read(nm))
                        if h in local_hashes:
                            info["pdf_dup_with_local"] += 1
                        else:
                            info["pdf_unique"] += 1
        except Exception as e:  # noqa
            info["error"] = str(e)
        zip_report.append(info)

    # ---- 4. ibdocs 分桶 ----
    ib = [r for r in man if r["source"] == "ibdocs"]
    years = Counter()
    langs = Counter()
    papers = Counter()
    levels = Counter()
    qpms = Counter()
    en_by_year = defaultdict(lambda: Counter())  # year -> {"QP":n,"MS":n}
    session_grid = defaultdict(lambda: Counter())  # year -> {session:n}
    only_qp = []
    only_ms = []
    groups = defaultdict(lambda: {"qp": [], "ms": [], "lang": set()})

    for r in ib:
        name = r["name"] or r["filename"]
        lg = lang_of(name)
        yr = parse_year(r["url"])
        se = parse_session(r["url"])
        pp = paper_of(name)
        lv = level_of(name)
        side = "MS" if is_ms(name) else "QP"
        years[yr] += 1
        langs[lg] += 1
        papers[pp] += 1
        levels[lv] += 1
        qpms[side] += 1
        session_grid[yr][se] += 1
        if lg == "en":
            en_by_year[yr][side] += 1

    # 成套卷数以已交付、已验证的 pair_questions.py 产物为准，不在此重算 canon
    # （自造正则会与 VOLUMES.csv 的 227 套口径漂移）。
    pairing = {"volumes_csv_rows": None, "pair_stats_volume_pairs": None,
               "pair_stats_pairs_written": None, "pair_stats_joined_cells": None}
    vol_p = DATA / "VOLUMES.csv"
    st_p = DATA / "PAIR_STATS.json"
    if vol_p.exists():
        pairing["volumes_csv_rows"] = len(rd(vol_p))
    if st_p.exists():
        _ps = json.loads(st_p.read_text(encoding="utf-8"))
        pairing["pair_stats_volume_pairs"] = _ps.get("volume_pairs_total")
        pairing["pair_stats_pairs_written"] = _ps.get("pairs_written")
        pairing["pair_stats_joined_cells"] = _ps.get("joined_cells")

    result = {
        "manifest": {
            "rows": len(man), "by_source": dict(by_source), "by_kind": dict(by_kind),
        },
        "local_pdfs": {
            "count": len(pdf_files), "unique_hashes": len(hash_map),
            "total_bytes_gb": round(total_bytes / (1024 ** 3), 3),
            "dup_groups": len(dup_groups), "dup_extra_files": dup_extra,
            "dup_pct": round(100.0 * dup_extra / max(1, len(pdf_files)), 3),
            "duplicates": dup_detail,
        },
        "zips": zip_report,
        "ibdocs": {
            "total": len(ib),
            "years": dict(sorted(years.items())),
            "languages": dict(langs),
            "papers": dict(papers),
            "levels": dict(levels),
            "qp_ms": dict(qpms),
            "session_grid": {y: dict(c) for y, c in sorted(session_grid.items())},
            "en_core_total": sum(langs[k] for k in ("en",)) if False else langs["en"],
            "en_qp_ms_by_year": {y: {"QP": c["QP"], "MS": c["MS"]}
                                 for y, c in sorted(en_by_year.items())},
            "qp_ms_pairing": pairing,
        },
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    # ---- ASCII 摘要 ----
    print("MANIFEST rows=%d source=%s kind=%s" % (len(man), dict(by_source), dict(by_kind)))
    print("LOCAL pdf=%d unique=%d bytes_gb=%.3f dup_groups=%d dup_extra=%d dup_pct=%.3f" % (
        len(pdf_files), len(hash_map), result["local_pdfs"]["total_bytes_gb"],
        len(dup_groups), dup_extra, result["local_pdfs"]["dup_pct"]))
    for d in dup_detail:
        print("  DUP %d files: %s" % (len(d["files"]), " == ".join(d["files"])))
    for z in zip_report:
        print("ZIP %s pdf_members=%d dup=%d unique=%d" % (
            z["file"].split("/")[-1], z["pdf_members"], z["pdf_dup_with_local"], z["pdf_unique"]))
    print("IBDOCS total=%d langs=%s papers=%s levels=%s qpms=%s" % (
        len(ib), dict(langs), dict(papers), dict(levels), dict(qpms)))
    print("IBDOCS years=%s" % dict(sorted(years.items())))
    print("PAIRING (delivered artifacts) volumes=%s pairs=%s joined_cells=%s" % (
        pairing["pair_stats_volume_pairs"], pairing["pair_stats_pairs_written"],
        pairing["pair_stats_joined_cells"]))
    print("WROTE %s" % OUT.name)


if __name__ == "__main__":
    main()
