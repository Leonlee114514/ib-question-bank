"""把 6 个第一档站点的 qbank ledger + ibdocs 详情页抽取结果合成统一交付物。

产物（全部落在 qbank/data/）：
  IB_CHEM_RESOURCES.csv  — 统一资源/入口清单（每个资源一行，含绝对 URL）
  PDF_MANIFEST.csv       — 仅可下载的二进制直链（pdf/zip），供 download_pdfs.py 用
  ib_chem_all.db         — 合并后的 SQLite（表 resources），便于 SQL 查询
  bundle_stats.json      — 逐源计数，供 CRAWL_REPORT.md 与验收核对

用法：
  .venv/Scripts/python.exe scripts/build_bundle.py
  .venv/Scripts/python.exe scripts/build_bundle.py --detail-db data/_validate_ibdocs_detail.db  # 小样本自检
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 站点基础清单 DB（由 6 个 ib_* profile 实跑产出）
BASE_DBS = {
    "iblaurel":        ("ib_iblaurel.db",      "https://www.iblaurel.com/"),
    "smashing_science":("ib_smashing.db",      "https://www.smashingscience.org/"),
    "ibdocs":          ("ib_ibdocs.db",        "https://ibdocs.re/"),
    "revisionprep":    ("ib_revisionprep.db",  "https://revisionprep.com/"),
    "crushchemistry":  ("ib_crushchem.db",     "https://sites.google.com/"),
    "ibmaster":        ("ib_ibmaster.db",      "https://ibmaster.cn/"),
}
DETAIL_DB_DEFAULT = "ib_ibdocs_detail.db"

# Crush Chemistry 导航页把两个 PDF 内嵌在 Google Drive（HTML 文本里的 uc 链接，
# 不是 <a href>，故无法由通用 profile 抽到；probe4/probe7 实测确认这两个 id）。
CRUSH_DRIVE_FILES = [
    ("Chemistry data book 2025.pdf", "15WvL7--UD4K6VpqAfQz53QumNMFtRSEk"),
    ("IB Chem Guide 2025.pdf",       "1WWvyNdc6d7XPZ-gXt53LJyKH1I3PMt_I"),
]

CATALOG_FIELDS = ("source", "site", "kind", "title", "url", "binary_url", "qid")
MANIFEST_FIELDS = ("source", "kind", "name", "url", "filename", "note")

_BAD = re.compile(r'[\\/:*?"<>|\r\n\t]+')


def sanitize(name: str) -> str:
    import unicodedata
    name = unquote(name or "")
    # 去掉零宽/格式/控制/代理等不可见字符（网页标题常带 \u200b，
    # 会随文件名进入 GBK 控制台触发 UnicodeEncodeError）。category 首字母
    # 'C' = Cc/Cf/Cs/Co/Cn，覆盖 \u200b(ZWSP)、\ufeff(BOM)、\u2060 等。
    name = "".join(ch for ch in name
                   if unicodedata.category(ch)[0] != "C")
    name = _BAD.sub("_", name).strip(" ._")
    return (name or "unnamed")[:180]


_SEEN_FILENAMES: set[str] = set()


def make_filename(title: str, url: str, qid: str, keep_url_name: bool = False) -> str:
    """人类可读且全局唯一的文件名：标题 + qid 前缀 + 扩展名 + 冲突计数。"""
    ext = Path(unquote(urlparse(url).path)).suffix.lower() or ".pdf"
    if ext not in (".pdf", ".zip"):
        ext = ".pdf"
    if keep_url_name:
        base = sanitize(Path(unquote(urlparse(url).path)).name)
        stem = base[: -len(ext)] if base.lower().endswith(ext) else base
    else:
        stem = sanitize(title)[:70]
    # 标题里已带 .pdf / .zip 时去掉，避免出现 xxx.pdf_tag.pdf
    for e in (".pdf", ".zip"):
        if stem.lower().endswith(e):
            stem = stem[: -len(e)]
            break
    tag = (qid or "")[:8] or "x"
    candidate = f"{stem}_{tag}{ext}"
    n = 2
    while candidate.lower() in _SEEN_FILENAMES:
        candidate = f"{stem}_{tag}-{n}{ext}"
        n += 1
    _SEEN_FILENAMES.add(candidate.lower())
    return candidate


def read_rows(db_path: Path) -> list[dict]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = [dict(r) for r in conn.execute("SELECT * FROM questions")]
    conn.close()
    return rows


def jlist(v) -> list[str]:
    if not v:
        return []
    if isinstance(v, list):
        return [str(x) for x in v]
    try:
        x = json.loads(v)
        return [str(i) for i in x] if isinstance(x, list) else [str(x)]
    except (ValueError, TypeError):
        return [str(v)]


def first(v) -> str:
    a = jlist(v)
    return a[0] if a else ""


def content_url(stem_html: str) -> str | None:
    m = re.search(r'"contentUrl"\s*:\s*"([^"]+)"', stem_html or "")
    return m.group(1) if m else None


def doc_name(stem_html: str, fallback: str) -> str:
    m = re.search(r'"@type"\s*:\s*"DigitalDocument"\s*,\s*"name"\s*:\s*"([^"]+)"', stem_html or "")
    if not m:
        m = re.search(r'"name"\s*:\s*"([^"]+)"', stem_html or "")
    return m.group(1) if m else fallback


def build_catalog(detail_rows: list[dict]) -> tuple[list[dict], list[dict], dict]:
    _SEEN_FILENAMES.clear()
    catalog: list[dict] = []
    manifest: list[dict] = []
    stats: dict[str, dict] = {}

    # ---- 6 个基础站 ----
    for source, (dbname, site) in BASE_DBS.items():
        p = DATA / dbname
        if not p.exists():
            stats[source] = {"db": dbname, "error": "missing"}
            continue
        rows = read_rows(p)
        n_pdf = 0
        for r in rows:
            stem = r.get("stem") or ""
            imgs = jlist(r.get("images"))
            binary = imgs[0] if imgs else ""
            title = first(r.get("tags")) or stem
            url = urljoin(site, stem) if stem.startswith("/") else (stem or urljoin(site, binary))
            kind = "entry"
            if source in ("iblaurel", "smashing_science"):
                kind = "zip" if ".zip" in binary.lower() else "pdf"
            elif source == "ibdocs":
                kind = "doc_page"
            elif source == "crushchemistry":
                kind = "external_link"
            elif source in ("revisionprep", "ibmaster"):
                kind = "entry"
            catalog.append({
                "source": source, "site": site, "kind": kind, "title": title,
                "url": url, "binary_url": binary if kind in ("pdf", "zip") else "",
                "qid": r.get("qid", ""),
            })
            if kind in ("pdf", "zip") and binary:
                manifest.append({
                    "source": source, "kind": kind, "name": title,
                    "url": binary,
                    "filename": make_filename(title, binary, r.get("qid", ""),
                                             keep_url_name=(source == "iblaurel")),
                    "note": "",
                })
                n_pdf += 1
        stats[source] = {"db": dbname, "rows": len(rows), "binary": n_pdf}

    # ---- ibdocs 详情页 -> contentUrl ----
    detail_db = DATA / DETAIL_DB_DEFAULT
    dp = detail_db
    if DETAIL_OVERRIDE:
        dp = DATA / DETAIL_OVERRIDE
    if dp.exists():
        drows = read_rows(dp)
        ok = 0
        for r in drows:
            sh = r.get("stem_html") or ""
            cu = content_url(sh)
            canonical = r.get("stem") or ""
            name = doc_name(sh, first(r.get("tags")) or canonical)
            if not cu:
                continue
            fn = make_filename(name, cu, r.get("qid", ""))
            catalog.append({
                "source": "ibdocs", "site": "https://ibdocs.re/", "kind": "pdf",
                "title": name, "url": canonical, "binary_url": cu,
                "qid": r.get("qid", ""),
            })
            manifest.append({
                "source": "ibdocs", "kind": "pdf", "name": name,
                "url": cu, "filename": fn, "note": "ld+json contentUrl",
            })
            ok += 1
        stats["ibdocs_detail"] = {"db": dp.name, "rows": len(drows), "contentUrl": ok}
    else:
        stats["ibdocs_detail"] = {"db": dp.name, "error": "missing (still crawling?)"}

    # ---- Crush Chemistry 内嵌 Drive PDF ----
    for name, fid in CRUSH_DRIVE_FILES:
        url = f"https://drive.google.com/uc?id={fid}&export=download"
        catalog.append({
            "source": "crushchemistry", "site": "https://sites.google.com/", "kind": "pdf",
            "title": name, "url": url, "binary_url": url, "qid": "",
        })
        manifest.append({
            "source": "crushchemistry", "kind": "pdf", "name": name,
            "url": url, "filename": make_filename(name, url, "gdrive"),
            "note": "Google Drive embedded PDF",
        })
    stats["crushchemistry_drive"] = {"rows": len(CRUSH_DRIVE_FILES)}

    # 去重 manifest（同 source+url）
    seen, uniq = set(), []
    for m in manifest:
        k = (m["source"], m["url"])
        if k in seen:
            continue
        seen.add(k)
        uniq.append(m)
    return catalog, uniq, stats


DETAIL_OVERRIDE = ""


def main() -> int:
    global DETAIL_OVERRIDE
    ap = argparse.ArgumentParser()
    ap.add_argument("--detail-db", default="", help="override detail db filename (self-test)")
    a = ap.parse_args()
    DETAIL_OVERRIDE = a.detail_db

    catalog, manifest, stats = build_catalog([])

    # unified CSV
    out = DATA / ("IB_CHEM_RESOURCES.csv" if not a.detail_db else "_selftest_resources.csv")
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CATALOG_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in catalog:
            w.writerow({k: ("'" + v if isinstance(v, str) and v[:1] in "=+-@" else v)
                        for k, v in r.items()})

    mout = DATA / ("PDF_MANIFEST.csv" if not a.detail_db else "_selftest_manifest.csv")
    with mout.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=MANIFEST_FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in manifest:
            w.writerow(r)

    # merged SQLite
    dbout = DATA / ("ib_chem_all.db" if not a.detail_db else "_selftest_all.db")
    conn = sqlite3.connect(str(dbout))
    conn.execute("DROP TABLE IF EXISTS resources")
    conn.execute("CREATE TABLE resources (source TEXT, site TEXT, kind TEXT, title TEXT, "
                 "url TEXT, binary_url TEXT, qid TEXT)")
    conn.executemany(
        "INSERT INTO resources VALUES (:source,:site,:kind,:title,:url,:binary_url,:qid)", catalog)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_res_source ON resources(source)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_res_kind ON resources(kind)")
    conn.commit()
    conn.close()

    (DATA / ("bundle_stats.json" if not a.detail_db else "_selftest_stats.json")).write_text(
        json.dumps({"catalog_rows": len(catalog), "manifest_rows": len(manifest),
                    "per_source": stats}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"catalog={len(catalog)} manifest={len(manifest)}")
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print(f"  -> {out.name}, {mout.name}, {dbout.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
