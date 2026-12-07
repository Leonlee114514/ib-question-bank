"""V2 单次收敛守护 / 最终交付入口。可重复调用，不打断长跑。

用法:
  python -B scripts/finalize_qbank_v2.py            # 打印收敛进度 + 重建题库 + 6 闸门
  python -B scripts/finalize_qbank_v2.py --check   # 只打印收敛进度（几秒的 red/green 回路）

双口径收敛：
  --scope goal (默认) = goal-③ 字面口径，只统计英语 needs_vlm=True 真题裁图
      (BOUNDARIES 16480 去掉 answer-side / 非真题文档 / 非英语译本后的
       needs_vlm 子集 = 3748)。长跑 --all-needs-vlm 已跳过译本，跑的正是这一批；
       这批收敛即 goal③ 完成。
  --scope all = 全部真题裁图 11410 张（含 needs_vlm=False 的 4427 张），
      需再跑一轮 --all-crops 补齐，才是「全 VLM 题库」。
收敛(>=0.99) 且 6 闸门全绿时写 FINAL_DELIVERY.json，记录两个口径进度。
未收敛时打印 REMAINING 并返回 0（阶段性产物照常重建，属预期）。

语言口径：题库每行带 language=en/non-en。非英语卷是同一套英语卷的官方
译本（LANG_EQUIV_REPORT.md），已打标可过滤。m03570 起本地 VLM 长跑跳过译本
省 GPU（transcribe_vlm.py 的 SKIP non-English guard），故 --scope goal 的收敛
分母只统计英语 needs_vlm 裁图（3748）；题库仍保留全部译本行，不删数据。
"""
import argparse
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)
ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V2 = DATA / "v2full"
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")


def jl(name):
    p = V2 / name
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def img(r):
    m = r.get("_meta")
    if isinstance(m, dict) and m.get("image"):
        return str(m["image"]).replace(chr(92), "/")
    return str(r.get("image") or "").replace(chr(92), "/")


def sname(f):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", f)[:56]


def is_answer_side(f):
    fl = f.lower()
    return any(k in fl for k in ("markscheme", "mark scheme", "answer", "_ms.pdf", "_ms_"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="print convergence only, no rebuild/gates")
    ap.add_argument("--threshold", type=float, default=0.99)
    ap.add_argument("--scope", choices=["goal", "all"], default="goal",
                    help="goal = ENGLISH needs_vlm crops (3748, translations skipped); all = every real-question crop (11410)")
    a = ap.parse_args()

    bd = jl("BOUNDARIES.jsonl")
    man = list(csv.DictReader(open(DATA / "PDF_MANIFEST.csv", encoding="utf-8-sig")))
    # m04068: single source of truth (4 non-question PDFs / 98 boundaries);
    # the old source=="crushchemistry" filter missed 65 Smashing rows.
    ref_files = {r["filename"] for r in csv.DictReader(
        open(DATA / "EXCLUDED_NON_QUESTION.csv", encoding="utf-8-sig"))}
    excl = rd_excl = set()
    p = DATA / "EXCLUDED_NON_ENGLISH.csv"
    if p.exists():
        rd_excl = {r["filename"] for r in csv.DictReader(open(p, encoding="utf-8-sig"))}
        excl = rd_excl

    real = [r for r in bd if not is_answer_side(r["file"]) and r["file"] not in ref_files]

    def nvlm(r):
        return str(r.get("needs_vlm")).strip().lower() in ("true", "1", "yes")

    goal_all_langs = [r for r in real if nvlm(r)]
    # m03570: the local VLM job skips es/fr/de translations, so the goal-③
    # convergence denominator counts ENGLISH needs_vlm crops only. The bank
    # still keeps every translation row (language=non-en); none are deleted.
    goal = [r for r in real if nvlm(r) and r["file"] not in excl]
    target = goal if a.scope == "goal" else real

    tx = jl("VLM_TRANSCRIPTS.jsonl")
    rq = jl("REVIEW_QUEUE.jsonl")
    good = {img(t) for t in tx if not t.get("error")}
    reviewed = {img(r) for r in rq}
    done = good | reviewed

    def key(r):
        return (sname(r["file"]), "q%03d.png" % int(r["qnum"]))

    def hit(r):
        s, q = key(r)
        return any(s in d and q in d for d in done)

    cov_rows = [r for r in target if hit(r)]
    remaining = [r for r in target if not hit(r)]
    cov = len(cov_rows) / max(1, len(target))

    # language split of the convergence target + its covered part
    def lang(f):
        return "non-en" if f in excl else "en"

    tgt_lang = Counter(lang(r["file"]) for r in target)
    cov_lang = Counter(lang(r["file"]) for r in cov_rows)
    rem_lang = Counter(lang(r["file"]) for r in remaining)

    print("=== V2 CONVERGENCE (goal-83a5fd8d round guard) ===")
    print("boundaries total      :", len(bd))
    print("answer-side excluded  :", sum(1 for r in bd if is_answer_side(r["file"])))
    print("reference excluded    :", sum(1 for r in bd if r["file"] in ref_files))
    print("scope                 :", a.scope, "(goal=needs_vlm / all=every real crop)")
    print("goal③ needs_vlm target:", len(goal), "(ENGLISH only; translations skipped)")
    print("goal③ (all langs)    :", len(goal_all_langs), "(kept in bank, not in VLM work queue)")
    print("all real-question     :", len(real))
    print("REAL-QUESTION target  :", len(target))
    print("transcripts good      :", len(good), "| review queue:", len(reviewed))
    print("covered (vlm+review)  :", len(cov_rows), "=", "%.1f%%" % (100 * cov))
    print("REMAINING             :", len(remaining))
    print("target  lang split    :", dict(tgt_lang))
    print("covered lang split    :", dict(cov_lang))
    print("remaining lang split  :", dict(rem_lang))
    print("non-en share of target:", "%.1f%%" % (100 * tgt_lang["non-en"] / max(1, len(target))))
    converged = cov >= a.threshold
    print("CONVERGED             :", converged, "(threshold %.2f)" % a.threshold)

    if a.check:
        print("CHECK_ONLY=1 (no rebuild, no gates)")
        return 0

    # Incremental rebuild: absorb however many transcripts have landed so far.
    b = subprocess.run([PY, "-B", "scripts/build_qbank_v2.py", "--v2-dir", "data/v2full"],
                       cwd=str(ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace")
    print("BUILD_EXIT=", b.returncode, "|", (b.stdout.strip().splitlines() or [""])[-1])
    if b.returncode != 0:
        print(b.stderr[-800:])
        return 1

    gates = ["verify_core", "verify_classify", "verify_ui",
             "verify_lang_equiv", "verify_segment_v2", "verify_qbank_v2"]
    all_green = True
    for g in gates:
        r = subprocess.run([PY, "-B", "scripts/%s.py" % g], cwd=str(ROOT),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        tail = [l for l in (r.stdout + r.stderr).splitlines() if "failure(s)" in l or "OVERALL" in l]
        ok = r.returncode == 0 and not re.search(r"[1-9]\d* failure", r.stdout + r.stderr)
        all_green = all_green and ok
        print("GATE %-22s EXIT=%d %s | %s" % (g, r.returncode, "OK" if ok else "FAIL", " ".join(tail[-2:])))
    print("ALL_GATES_GREEN       :", all_green)

    stats = json.load(open(V2 / "QBANK_V2_STATS.json", encoding="utf-8"))
    print("BANK questions        :", stats["questions"], "| with_answer:", stats["with_answer"],
          "| stem_source:", stats["stem_source"])
    print("BANK languages        :", stats.get("languages"))

    if converged and all_green:
        out = {
            "language_scope": "en-only (es/fr/de translations kept in bank, excluded from local VLM work queue)",
            "converged": True, "coverage": round(cov, 4), "scope": a.scope,
            "target": len(target), "covered": len(cov_rows), "remaining": len(remaining),
            "goal_stage": "needs_vlm crops complete" if a.scope == "goal" else "all crops complete",
            "all_real_questions": len(real),
            "stage2_pending": sum(1 for r in real if r["file"] not in excl and not nvlm(r) and not hit(r)),
            "transcripts_good": len(good), "review_queue": len(reviewed),
            "bank_questions": stats["questions"], "with_answer": stats["with_answer"],
            "stem_source": stats["stem_source"], "languages": stats.get("languages"),
            "all_gates_green": True,
        }
        (V2 / "FINAL_DELIVERY.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        print("WROTE FINAL_DELIVERY.json (ready for final present)")
    else:
        print("STAGE DELIVERY (long run still converging; goal stays active)")

    print("FINALIZE_EXIT=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
