"""并发版 PDF 下载器（生物项目）：与 download_pdfs.py 同契约，加线程池。

背景：串行 + 0.6s sleep 实测约 1.5 份/分钟，970 份要约 10 小时。
ibdocs.re 是静态托管，6 路并发是礼貌且足够的（每路仍带 UA、校验文件头、
.part + os.replace 断点原子写、已存在跳过——与串行版完全一致的幂等语义）。

用法：
  .venv/Scripts/python.exe scripts/download_pdfs_par.py            # 全量
  .venv/Scripts/python.exe scripts/download_pdfs_par.py --workers 8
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
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
PDF_DIR = DATA / "pdfs"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
MAX_BYTES = 200 * 1024 * 1024
RETRIES = 3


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
    return False, "unknown(head=%r,ct=%s)" % (head[:12], ct)


def download(row: dict) -> dict:
    src = row["source"] or "misc"
    fn = row.get("filename") or "file"
    dest = PDF_DIR / src / fn
    base = {"url": row["url"], "source": src, "name": row.get("name", ""),
            "dest": str(dest.relative_to(ROOT)).replace("\\", "/")}
    if dest.exists() and dest.stat().st_size > 0:
        return {**base, "status": "exists", "bytes": dest.stat().st_size}
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    last_err = ""
    for attempt in range(RETRIES):
        try:
            req = urllib.request.Request(
                row["url"], headers={"User-Agent": UA,
                                     "Accept-Encoding": "gzip, deflate"})
            with urllib.request.urlopen(req, timeout=120) as r:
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
                return {**base, "status": "skipped", "reason": why,
                        "content_type": ct, "bytes": len(raw)}
            part.write_bytes(raw)
            os.replace(str(part), str(dest))
            return {**base, "status": "downloaded", "bytes": len(raw),
                    "check": why}
        except Exception as e:  # noqa: BLE001
            last_err = "%s: %s" % (type(e).__name__, e)
            part.unlink(missing_ok=True)
            time.sleep(1.5 * (attempt + 1))
    return {**base, "status": "error", "reason": last_err}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args()

    rows = list(csv.DictReader((DATA / "PDF_MANIFEST.csv").open(
        encoding="utf-8-sig", newline="")))
    todo = [r for r in rows
            if not ((PDF_DIR / (r["source"] or "misc") / r["filename"]).exists()
                    and (PDF_DIR / (r["source"] or "misc") / r["filename"]).stat().st_size > 0)]
    print("[download] manifest=%d todo=%d workers=%d" % (len(rows), len(todo), args.workers),
          flush=True)

    counts: Counter = Counter()
    results = []
    t0 = time.time()
    done = 0
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(download, r) for r in todo]
        for f in as_completed(futs):
            res = f.result()
            results.append(res)
            counts[res["status"]] += 1
            done += 1
            if done % 25 == 0 or done == len(todo):
                el = time.time() - t0
                print("[%d/%d] %s  %.0f files/min" % (
                    done, len(todo), dict(counts), done / max(el, 1) * 60),
                    flush=True)

    out = DATA / "download_report.json"
    out.write_text(json.dumps({"total": len(todo), "counts": dict(counts),
                               "results": results}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print("[download] DONE total=%d counts=%s -> %s" % (len(todo), dict(counts), out.name),
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
