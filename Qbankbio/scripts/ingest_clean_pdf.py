"""把一份干净文本层 PDF 落进 `data/pdfs/<source>/` 并补 `data/PDF_MANIFEST.csv` 行。

为什么需要这一步：`segment_v2.find()` 只认 `data/pdfs/<source>/<filename>` 或
`data/pdfs` 子树下的 rglob，`build_qbank_v2` 靠 manifest 取 `source/url/session`，
`rebuild_structured_answer_blocks.pdf_index()` 只扫 `data/pdfs` 子树 —— 文件放在别处
（如 `data/pdfs_clean/`）会静默得到空 `url` / 空 `session` / 配不上答案卷。

命名沿用 ibdocs 既有约定 `Name_<sha1前8>.pdf`，因此同一份内容重复落盘会得到同名文件、
manifest 也靠 filename 去重（可安全重跑）。

用法（默认 dry-run，只打印将写入什么）：

    .venv/Scripts/python.exe -B scripts/ingest_clean_pdf.py --dry-run \
        --src data/pdfs_clean/m26__Chemistry_paper_1A_TZ1_HL.pdf \
        --name "Chemistry paper 1A TZ1 HL" \
        --url "https://ibdocs.re/p/IB PAST PAPERS - YEAR/2026 Examination Session/May 2026 Examination Session/Experimental sciences/Chemistry_paper_1A_TZ1_HL.pdf"

`--url` 必须是真链且带 `<YEAR> Examination Session` 段（`session_of()` 靠它取年份与季）；
题卷与它的 markscheme 必须落在**同一个 url 目录**、显示名严格差 ` markscheme`
（`manifest_pairs()` 靠这个配对），否则答案侧会退化成 `pdf_only`。
"""
import argparse
import csv
import hashlib
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(".").resolve()
MAN = ROOT / "data" / "PDF_MANIFEST.csv"


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--src", required=True, help="干净 PDF 的现有路径")
    ap.add_argument("--name", required=True,
                    help='显示名，如 "Chemistry paper 1A TZ1 HL"（markscheme 结尾加 " markscheme"）')
    ap.add_argument("--url", required=True, help="题目/答案卷在来源站的真实 URL")
    ap.add_argument("--source", default="ibdocs", help="落盘子目录名，默认 ibdocs")
    ap.add_argument("--note", default="", help="manifest note 字段")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不复制不写 manifest")
    args = ap.parse_args()

    src = Path(args.src)
    if not src.is_absolute():
        src = ROOT / src
    if not src.is_file():
        raise SystemExit("MISSING src: %s" % src)
    if " Examination Session" not in args.url:
        print("WARN: url 缺少 '<YEAR> Examination Session' 段，"
              "build_qbank_v2.session_of() 会得到空 session")

    data = src.read_bytes()
    h = hashlib.sha1(data).hexdigest()[:8]
    fname = "%s_%s.pdf" % (args.name.strip(), h)
    dst_dir = ROOT / "data" / "pdfs" / args.source
    dst = dst_dir / fname

    rows = list(csv.DictReader(open(MAN, encoding="utf-8-sig", newline="")))
    fields = list(rows[0].keys())
    dup = [r for r in rows if r["filename"] == fname]

    print("src   %s (%d bytes)" % (src.relative_to(ROOT), len(data)))
    print("dst   %s%s" % (dst.relative_to(ROOT), "" if dst.exists() else "  (will copy)"))
    print("url   %s" % args.url)
    if dup:
        print("MANIFEST-ALREADY: %s  (%s / %s)" % (fname, dup[0]["source"], dup[0]["name"]))
    else:
        print("manifest: append 1 row")

    if args.dry_run:
        print("\nDRY-RUN: nothing written")
        return
    if dup:
        print("\nnothing to do")
        return

    dst_dir.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        shutil.copy2(src, dst)
    row = {"source": args.source, "kind": "pdf", "name": args.name.strip(),
           "url": args.url, "filename": fname, "note": args.note}
    with open(MAN, "a", encoding="utf-8", newline="") as f:
        csv.DictWriter(f, fieldnames=fields).writerow(row)
    print("\nappended; manifest now %d rows" % (len(rows) + 1))


if __name__ == "__main__":
    main()
