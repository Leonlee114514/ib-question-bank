"""按 PDF_MANIFEST.csv 下载二进制资源到 data/pdfs/<source>/。

设计要点（分离式下载，qbank spider 只负责清单）：
  - 幂等：已存在且非空的 .part/.pdf 直接跳过，重复跑不重下
  - 断点：先写 .part，成功后 os.replace 为正式文件
  - 限速：每个请求之间 sleep(DELAY)，按 source 分组落盘
  - 校验：仅接受 HTTP 200 且 Content-Type 是 pdf/zip/octet-stream，或文件头
          %PDF / PK；HTML 拦截页(Cloudflare/Drive 确认页)会被识别并记为 skipped
  - 可验证：--limit / --source / --dry-run / --sample 控制规模，产出 download_report.json

用法：
  .venv/Scripts/python.exe scripts/download_pdfs.py --dry-run            # 只看计划
  .venv/Scripts/python.exe scripts/download_pdfs.py --sample 2           # 每源抽样 2 个，验证链路
  .venv/Scripts/python.exe scripts/download_pdfs.py --source iblaurel    # 单源全量
  .venv/Scripts/python.exe scripts/download_pdfs.py                      # 全量
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import os
import sys
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

# Windows 控制台默认 GBK，网页标题里的零宽/非常见字符 print 会触发
# UnicodeEncodeError 中断整个下载（已实测）。强制 stdout/stderr 用 utf-8
# 且对无法编码字符 replace，保证进度日志不会拖垮下载主流程。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PDF_DIR = DATA / "pdfs"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
DELAY = 0.6
MAX_BYTES = 200 * 1024 * 1024  # 单文件上限 200MB，防止误下超大文件


def load_manifest(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def is_binary(head: bytes, content_type: str) -> tuple[bool, str]:
    ct = (content_type or "").lower()
    if head[:4] == b"%PDF":
        return True, "pdf"
    if head[:2] == b"PK":
        return True, "zip"
    if "pdf" in ct:
        return True, "pdf(content-type)"
    if "zip" in ct or "octet-stream" in ct:
        return True, "binary(content-type)"
    if head[:1] == b"<" or b"<html" in head[:400].lower():
        return False, "html-interstitial"
    return False, f"unknown(head={head[:12]!r},ct={ct})"


def download(url: str, dest: Path, dry_run: bool, timeout: int = 90) -> dict:
    base = {"url": url, "dest": str(dest.relative_to(ROOT)).replace("\\", "/")}
    if dry_run:
        return {**base, "status": "dry-run"}
    if dest.exists() and dest.stat().st_size > 0:
        return {**base, "status": "exists", "bytes": dest.stat().st_size}

    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ct = r.headers.get("Content-Type", "")
            enc = (r.headers.get("Content-Encoding") or "").lower()
            chunks, total = [], 0
            while True:
                b = r.read(65536)
                if not b:
                    break
                chunks.append(b)
                total += len(b)
                if total > MAX_BYTES:
                    return {**base, "status": "too-large", "bytes": total}
            raw = b"".join(chunks)
            if "gzip" in enc:
                try:
                    raw = gzip.decompress(raw)
                except OSError:
                    pass
            ok, why = is_binary(raw[:512], ct)
            if not ok:
                part.unlink(missing_ok=True)
                return {**base, "status": "skipped", "reason": why,
                        "content_type": ct, "bytes": len(raw)}
            part.write_bytes(raw)
            os.replace(str(part), str(dest))
            return {**base, "status": "downloaded", "bytes": len(raw), "check": why,
                    "content_type": ct}
    except Exception as e:
        part.unlink(missing_ok=True)
        return {**base, "status": "error", "reason": f"{type(e).__name__}: {e}"}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default="PDF_MANIFEST.csv")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sample", type=int, default=0, help="每源最多下 N 个（抽样验证）")
    ap.add_argument("--limit", type=int, default=0, help="全局最多 N 个")
    ap.add_argument("--source", default="", help="只下某个 source")
    a = ap.parse_args()

    mf = DATA / a.manifest
    if not mf.exists():
        print(f"[download] manifest not found: {mf}")
        return 2
    rows = load_manifest(mf)
    if a.source:
        rows = [r for r in rows if r["source"] == a.source]
    if a.sample:
        per, picked = defaultdict(int), []
        for r in rows:
            if per[r["source"]] < a.sample:
                picked.append(r)
                per[r["source"]] += 1
        rows = picked
    if a.limit:
        rows = rows[: a.limit]

    report, counts = [], defaultdict(int)
    for i, r in enumerate(rows, 1):
        src = r["source"] or "misc"
        fn = r.get("filename") or f"file_{i}"
        dest = PDF_DIR / src / fn
        res = download(r["url"], dest, a.dry_run)
        res["source"] = src
        res["name"] = r.get("name", "")
        report.append(res)
        counts[res["status"]] += 1
        print(f"  [{i}/{len(rows)}] {src:18s} {res['status']:11s} "
              f"{(res.get('bytes') or ''):>9} {fn[:50]}")
        if not a.dry_run and res["status"] not in ("exists",):
            time.sleep(DELAY)

    out = DATA / ("download_report.json" if not a.dry_run else "download_report_dryrun.json")
    out.write_text(json.dumps({"total": len(rows), "counts": dict(counts),
                               "results": report}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(f"[download] total={len(rows)} counts={dict(counts)} -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
