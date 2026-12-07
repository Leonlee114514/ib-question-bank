"""L3 教师重排（正式交付）：对 embedding 低置信题，让本地 LLM 在 top-3 候选里带理由重排。

设计依据（qbank/CLASSIFY_REPORT.md 的三个 RED 回路）：
  * margin 门控有效：auto 段教师与 embed top1 一致率 0.7292，review 段 0.4242（落差 30.5pp）；
    review 段 57/99 教师选了第 2/3 候选 → 重排有实打实的修正价值。
  * 答案增强被证伪：3374/3444 答案是单字母，>40 字符答案仅 64 行，
    追加答案后 top1 变化率 10.94%、margin 均值变化 0.0001 ≈ 0 → 不拼答案。
  * 必须显式校验 1 <= choice <= len(candidates)：qwen3:8b format=json 会输出
    {"choice": 4} 这类越界值，不校验就会写出空 code。

幂等 / 断点续跑：已存在于 TOPIC_RERANK.csv 的 pair_id 直接跳过。
用法:
  .venv/Scripts/python.exe scripts/rerank_topics.py --limit 60          # 冒烟
  .venv/Scripts/python.exe scripts/rerank_topics.py --scope review       # 只重排 2246 道 review 题
  .venv/Scripts/python.exe scripts/rerank_topics.py --scope all          # 全量 3444 道
  .venv/Scripts/python.exe scripts/rerank_topics.py --scope all --workers 12 --model qwen3:14b
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
GEN = "http://127.0.0.1:11434/api/generate"
OUT = D / "TOPIC_RERANK.csv"
FIELDS = [
    "pair_id", "decision", "margin", "orig_top1_code", "orig_top2_code", "orig_top3_code",
    "llm_choice", "final_code", "final_source", "agrees_with_embed", "reason", "model",
]


def post(payload: dict, timeout: int = 300) -> dict:
    req = urllib.request.Request(
        GEN, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def make_prompt(q: str, codes: list[str], by_code: dict[str, dict]) -> str:
    opts = "\n".join(
        "%d. %s — %s" % (i + 1, c, by_code.get(c, {}).get("title", "")[:160])
        for i, c in enumerate(codes))
    # 中性指令：不给「embedding 认为 X」的锚，避免无脑同意或刻意翻案
    return (
        "You are an IB Chemistry syllabus classifier. Choose the single best syllabus "
        "subtopic for the exam question below. Judge from the question content itself.\n\n"
        "Question: " + q[:600] + "\n\nCandidates:\n" + opts + "\n\n"
        "Reply with ONLY a JSON object: {\"choice\": <1-%d>, \"reason\": \"<short>\"}"
        % len(codes))


def rerank(job: dict) -> dict:
    t, by_code, model = job["t"], job["by_code"], job["model"]
    codes = [t["top1_code"], t["top2_code"], t["top3_code"]]
    base = {
        "pair_id": t["pair_id"], "decision": t["decision"], "margin": t["margin"],
        "orig_top1_code": codes[0], "orig_top2_code": codes[1], "orig_top3_code": codes[2],
        "llm_choice": "", "final_code": codes[0], "final_source": "embed_keep",
        "agrees_with_embed": "", "reason": "", "model": model,
    }
    try:
        d = post({"model": model, "prompt": make_prompt(t["question_text"], codes, by_code),
                  "stream": False, "format": "json", "think": False,
                  "options": {"temperature": 0.0, "num_predict": 160}})
        raw = d.get("response", "")
        try:
            parsed = json.loads(raw)
            c = parsed.get("choice")
            reason = str(parsed.get("reason", ""))[:300]
        except Exception:
            import re
            m = re.search(r'"choice"\s*:\s*(\d+)', raw)
            c = int(m.group(1)) if m else None
            reason = raw[:300]
        valid = isinstance(c, int) and 1 <= c <= len(codes)
        base["llm_choice"] = c if c is not None else ""
        base["reason"] = reason
        if valid:
            base["final_code"] = codes[c - 1]
            base["final_source"] = "llm_rerank"
            base["agrees_with_embed"] = int(c == 1)
        else:
            # 越界/解析失败：保留 embed top1，标人工复核，绝不写空 code
            base["final_source"] = "embed_keep_invalid_llm"
            base["reason"] = "INVALID_CHOICE: " + reason[:240]
    except Exception as e:
        base["final_source"] = "embed_keep_error"
        base["reason"] = "ERROR: " + str(e)[:240]
    return base


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=("review", "all"), default="review")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--model", default="qwen3:8b")
    a = ap.parse_args()

    topics = list(csv.DictReader((D / "QUESTION_TOPICS.csv").open(encoding="utf-8-sig")))
    tax = {r["code"]: r for r in csv.DictReader(
        (D / "TOPIC_TAXONOMY.csv").open(encoding="utf-8-sig"))}
    if a.scope == "review":
        topics = [t for t in topics if t["decision"] == "review"]

    done: dict[str, dict] = {}
    if OUT.exists():
        done = {r["pair_id"]: r for r in csv.DictReader(OUT.open(encoding="utf-8-sig"))}
    todo = [t for t in topics if t["pair_id"] not in done]
    if a.limit:
        todo = todo[:a.limit]
    print("scope=%s topics=%d done=%d todo=%d model=%s workers=%d" % (
        a.scope, len(topics), len(done), len(todo), a.model, a.workers), flush=True)
    if not todo:
        print("DONE nothing to do", flush=True)
        return 0

    jobs = [{"t": t, "by_code": tax, "model": a.model} for t in todo]
    t0 = time.time()
    fresh: list[dict] = []
    with ThreadPoolExecutor(max_workers=a.workers) as ex:
        for i, row in enumerate(ex.map(rerank, jobs), 1):
            fresh.append(row)
            if i % 25 == 0:
                print("  reranked %d/%d (%.0fs)" % (i, len(jobs), time.time() - t0), flush=True)

    rows = list(done.values()) + fresh
    # 按 QUESTION_TOPICS.csv 原始顺序输出，方便 join
    order = {t["pair_id"]: i for i, t in enumerate(topics)}
    rows.sort(key=lambda r: order.get(r["pair_id"], 10**9))
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: (("'" + str(v)) if isinstance(v, str)
                            and v[:1] in ("=", "+", "-", "@") else v)
                        for k, v in r.items() if k in FIELDS})

    from collections import Counter
    stat = dict(Counter(r["final_source"] for r in fresh))
    agree = sum(r["agrees_with_embed"] == 1 for r in fresh if r["agrees_with_embed"] != "")
    valid = sum(r["agrees_with_embed"] != "" for r in fresh)
    print("DONE fresh=%d total=%d secs=%.1f sources=%s agree=%d/%d (%.3f)" % (
        len(fresh), len(rows), time.time() - t0, json.dumps(stat),
        agree, valid, agree / max(valid, 1)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
