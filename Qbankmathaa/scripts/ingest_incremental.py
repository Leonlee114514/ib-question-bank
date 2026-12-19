"""增量入库：逐份跑 segment_v2 到隔离目录，立即合并进 v2full，再清空隔离目录。

为什么必须逐份：`scripts/segment_v2.py` 的 main() 是**覆盖写** BOUNDARIES.csv /
BOUNDARIES.jsonl / NATIVE_TEXT.jsonl，`--all` 跑一次就会把已有的增量合并结果抹平。
所以这里每份卷先跑到 `data/tmp/v2inc`，再「读旧 + 拒冲突 + 追加」。

用法（默认只预览，不写盘）：

    # 1) 先看这批卷会被切成几题（不写任何数据文件）
    .venv/Scripts/python.exe -B scripts/ingest_incremental.py --dry-run \
        "Chemistry paper 1A TZ1 HL_658d3f50.pdf" "Chemistry paper 3 TZ2 HL_b7a53639.pdf"

    # 2) 确认后真跑
    .venv/Scripts/python.exe -B scripts/ingest_incremental.py \
        "Chemistry paper 1A TZ1 HL_658d3f50.pdf" "Chemistry paper 3 TZ2 HL_b7a53639.pdf"

前置条件（缺一样都会静默出错）：
  * PDF 必须落在 `data/pdfs/<source>/` 子树下（segment_v2.find() 只认这里）；
  * `data/PDF_MANIFEST.csv` 必须有对应行，`url` 带 `<YEAR> Examination Session` 段；
  * 题卷与 markscheme 同 url 目录、名字严格差 " markscheme"（答案侧配对靠这个）。

跑完继续：build_qbank_v2 → classify_v2 → rebuild_structured_answer_blocks →
build_explorer_v2 → build_study_v2 → build_v2_viewer，再 `rm -rf scripts/__pycache__`
后跑九闸门 verify。
"""
import argparse
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(".").resolve()
INC = ROOT / "data/tmp/v2inc"
DST = ROOT / "data/v2full"
FIELDS = ["file", "qnum", "page_start", "y_start", "page_end", "y_end",
          "head_bold", "head_size", "n_chars_native", "n_gfx_objects",
          "needs_vlm", "anchor_family", "native_text"]


def _jl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def _guard(v):
    s = "" if v is None else str(v)
    return ("'" + s) if s[:1] in ("=", "+", "-", "@") else s


def merge(inc, dry, replace=False):
    """把隔离目录里的分段结果并进 v2full。返回 (新增行数, 新增 crop 数, 合并后总行数)。

    replace=True 用于**重切已有文件**（例如 m04320 给 segment_v2 加了 answer_zone
    约束后，四份 iBLaurel 讲义需要改用练习题区重新锚定）：旧文件的行会被新的
    整批替换，而不是报 REFUSE。
    """
    old = _jl(DST / "BOUNDARIES.jsonl")
    old_files = {r["file"] for r in old}
    clash = sorted({r["file"] for r in inc} & old_files)
    if clash and not replace:
        raise SystemExit("REFUSE: already segmented: %s" % clash)
    if clash:
        replaced = set(clash)
        old = [r for r in old if r["file"] not in replaced]
        print("  REPLACED %d file(s): %s" % (len(replaced), clash))
    merged = old + inc
    n_png = sum(1 for stem in (INC / "crops").iterdir() for _ in stem.glob("*.png")) \
        if (INC / "crops").is_dir() else 0
    if dry:
        return len(inc), n_png, len(merged)

    with open(DST / "BOUNDARIES.jsonl", "w", encoding="utf-8") as f:
        for r in merged:
            f.write(json.dumps({k: r.get(k) for k in FIELDS}, ensure_ascii=False) + "\n")

    nt = _jl(DST / "NATIVE_TEXT.jsonl")
    if replace:
        nt = [r for r in nt if r.get("file") not in {x["file"] for x in inc}]
    with open(DST / "NATIVE_TEXT.jsonl", "w", encoding="utf-8") as f:
        for r in nt + [{"file": r["file"], "qnum": r["qnum"], "text": r["native_text"]}
                       for r in inc]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    with open(DST / "BOUNDARIES.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(FIELDS)
        for r in merged:
            w.writerow([_guard(r.get(k, "")) for k in FIELDS])

    if (INC / "crops").is_dir():
        for stem in (INC / "crops").iterdir():
            tgt = DST / "crops" / stem.name
            if replace and tgt.is_dir():
                # 重切可能让题数变少，旧的多余 PNG 必须清掉，否则 crops 与 boundaries 不一致
                shutil.rmtree(tgt)
            tgt.mkdir(parents=True, exist_ok=True)
            for png in stem.glob("*.png"):
                shutil.copy2(png, tgt / png.name)
    return len(inc), n_png, len(merged)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+", help="BOUNDARIES 里用的文件名（manifest 的 filename 字段）")
    ap.add_argument("--dry-run", action="store_true",
                    help="只切分并报告题数，不写 BOUNDARIES / NATIVE_TEXT / crops")
    ap.add_argument("--replace", action="store_true",
                    help="重切已有文件：用新结果整批替换旧行（不加则遇到已分段会 REFUSE）")
    args = ap.parse_args()

    total = 0
    for fname in args.files:
        if INC.exists():
            shutil.rmtree(INC)
        INC.mkdir(parents=True)
        r = subprocess.run([sys.executable, "-u", "scripts/segment_v2.py",
                            "--file", fname, "--crops",
                            "--out-dir", str(INC.relative_to(ROOT)).replace("\\", "/")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = [l for l in (r.stdout or "").splitlines()
                if l.startswith("[1/1]") or "WROTE" in l]
        print("RUN %-52s %s" % (fname[:52], " | ".join(tail)[:110]))
        if r.returncode != 0:
            print("  STDERR", (r.stderr or "")[-400:])
            continue
        p = INC / "BOUNDARIES.jsonl"
        if not p.is_file():
            print("  NO OUTPUT")
            continue
        inc = _jl(p)
        try:
            n, n_png, tot = merge(inc, args.dry_run, replace=args.replace)
        except SystemExit as ex:
            print(" ", ex)
            continue
        total += n
        print("  %s +%d rows (crops +%d) -> total %d"
              % ("WOULD MERGE" if args.dry_run else "MERGED", n, n_png, tot))

    shutil.rmtree(INC, ignore_errors=True)
    print("\n%s %d rows" % ("DRY-RUN would add" if args.dry_run else "DONE added", total))
    if args.dry_run:
        print("确认无误后去掉 --dry-run 重跑；跑之前先备份 "
              "data/v2full/{BOUNDARIES.csv,BOUNDARIES.jsonl,NATIVE_TEXT.jsonl,SEGMENT_V2_STATS.json}")


if __name__ == "__main__":
    main()
