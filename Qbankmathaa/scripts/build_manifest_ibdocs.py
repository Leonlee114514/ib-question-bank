"""从 ibdocs.re 生物科目目录页构建 PDF_MANIFEST.csv（MathAA 版）。

链路（对应化学项目的 ib_ibdocs / ib_ibdocs_detail 两个 profile，合成一个
stdlib 脚本，零 Scrapy 依赖）：

  1. GET https://ibdocs.re/past-papers-by-subject/mathematics-analysis-and-approaches
     列表页里每个文件一行 ``<a class="file-row" href="/documents/...">``。
  2. 逐个 GET 详情页，从 ``<script type="application/ld+json">`` 里取
     ``contentUrl``（PDF 直链）与 ``<title>``（显示名，如
     ``Biology paper 1A TZ1 HL | IB Documents``）。
  3. 文件名 ``<name>_<sha1(url)[:8]>.pdf``：同 URL 重跑得同名，幂等。

幂等：已存在于 manifest 的 filename 直接跳过；中断后重跑只补缺的详情页
（详情页响应缓存在 data/tmp/ibdocs_mathaa_detail/<slug>.html）。

用法：
  .venv/Scripts/python.exe scripts/build_manifest_ibdocs.py --dry-run
  .venv/Scripts/python.exe scripts/build_manifest_ibdocs.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import html as html_mod
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = DATA / "tmp" / "ibdocs_mathaa_detail"
MAN = DATA / "PDF_MANIFEST.csv"

LIST_URL = "https://ibdocs.re/past-papers-by-subject/mathematics-analysis-and-approaches"
BASE = "https://ibdocs.re"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
DELAY = 0.4

ROW_RX = re.compile(r'<a class="file-row" href="(/documents/[^"]+)"')
TITLE_RX = re.compile(r"<title>(.*?)\| IB Documents", re.S)


def fetch(url: str, timeout: int = 60) -> bytes:
    # urllib 在本机 Python(ARM64) 对 ibdocs.re 的 TLS 握手会抛
    # ssl.SSLEOFError: EOF occurred in violation of protocol；curl 同址稳定 200。
    import subprocess
    p = subprocess.run(
        ["curl.exe", "-sS", "-L", "--max-time", str(timeout),
         "-A", UA, url],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    if p.returncode != 0:
        raise RuntimeError(f"curl failed for {url}: {p.stderr.decode('utf-8','replace')[:200]}")
    return p.stdout


def detail(url: str, slug: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    cp = CACHE / (slug + ".html")
    if cp.exists() and cp.stat().st_size > 0:
        return cp.read_text(encoding="utf-8", errors="replace")
    raw = fetch(url)
    text = raw.decode("utf-8", errors="replace")
    cp.write_text(text, encoding="utf-8")
    time.sleep(DELAY)
    return text


def parse_detail(text: str) -> tuple[str, str]:
    """返回 (name, contentUrl)；失败返回 ('', '')。"""
    m = TITLE_RX.search(text)
    name = html_mod.unescape(m.group(1)).strip() if m else ""
    # ld+json 可能不止一个 script，也可能有 HTML 转义；直接找 contentUrl 键。
    u = re.search(r'"contentUrl"\s*:\s*"([^"]+\.pdf[^"]*)"', text)
    if not u:
        return name, ""
    url = u.group(1).replace("\\/", "/")
    return name, url


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    html = fetch(LIST_URL).decode("utf-8", errors="replace")
    hrefs = list(dict.fromkeys(ROW_RX.findall(html)))
    print("[manifest] list rows: %d" % len(hrefs))
    if args.limit:
        hrefs = hrefs[: args.limit]

    existing = set()
    if MAN.exists():
        with MAN.open(encoding="utf-8-sig", newline="") as fh:
            existing = {r["filename"] for r in csv.DictReader(fh)}

    rows, bad = [], []
    for i, href in enumerate(hrefs, 1):
        slug = href.rsplit("/", 1)[-1]
        text = detail(BASE + href, slug)
        name, url = parse_detail(text)
        if not url:
            bad.append(slug)
            continue
        h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:8]
        fname = "%s_%s.pdf" % (name, h)
        rows.append({
            "source": "ibdocs", "kind": "pdf", "name": name,
            "url": url, "filename": fname, "note": "ld+json contentUrl",
        })
        if i % 50 == 0 or i == len(hrefs):
            print("  [%d/%d] ok=%d bad=%d" % (i, len(hrefs), len(rows), len(bad)),
                  flush=True)

    new_rows = [r for r in rows if r["filename"] not in existing]
    print("[manifest] parsed=%d bad=%d new=%d (existing=%d)"
          % (len(rows), len(bad), len(new_rows), len(existing)))
    if bad:
        print("[manifest] BAD slugs:", bad[:20])
    if args.dry_run:
        for r in rows[:5]:
            print("  ", r["filename"], "->", r["url"][:100])
        print("DRY-RUN: nothing written")
        return 0

    fields = ["source", "kind", "name", "url", "filename", "note"]
    write_header = not MAN.exists() or MAN.stat().st_size == 0
    with MAN.open("a", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        if write_header:
            w.writeheader()
        w.writerows(new_rows)
    print("WROTE %s (+%d rows, total %d)" % (MAN.name, len(new_rows),
                                             len(existing) + len(new_rows)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


