#!/usr/bin/env python
"""Live progress dashboard for the qbank V2 VLM transcription long run.

Two modes (zero third-party dependencies, Python stdlib only):

    python -B scripts/progress_dashboard.py --once
        Print a one-shot plain-text progress report to the terminal and exit.

    python -B scripts/progress_dashboard.py
        Serve a self-refreshing dashboard at http://127.0.0.1:8767/ .
        The page fetches /api/progress every --refresh seconds; the JSON is
        recomputed from the live logs/jsonl on every request (no cached state).

Why an HTTP server instead of a static HTML: file:// pages cannot fetch a local
JSON file (Chrome blocks it), so a real-time view needs a tiny local server.
This server only reads files and runs `nvidia-smi`; it never touches the GPU
work queue, never writes, and never restarts either background job.

Data sources (all read-only, all inside qbank/):
    data/v2full/BOUNDARIES.jsonl        ground-truth question boundaries
    data/EXCLUDED_NON_ENGLISH.csv       es/fr/de official translations (parked)
    data/logs_watch_convergence.txt     daemon poll history -> covered + rate
    data/logs_transcribe_full.txt       current long-run [n/m] cursor + samples
    data/v2full/VLM_TRANSCRIPTS.jsonl   successful transcript records
    data/v2full/REVIEW_QUEUE.jsonl      manual-review queue
    data/v2full/FINAL_DELIVERY.json     written only when converged + gates green
    nvidia-smi (optional)              GPU util / VRAM / pstate / clock / watts
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")
csv.field_size_limit(2 ** 31 - 1)

ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data"
V2 = D / "v2full"
WATCH_LOG = D / "logs_watch_convergence.txt"
RUN_LOG = D / "logs_transcribe_full.txt"
TRANSCRIPTS = V2 / "VLM_TRANSCRIPTS.jsonl"
REVIEW = V2 / "REVIEW_QUEUE.jsonl"
FINAL = V2 / "FINAL_DELIVERY.json"
EXCL = D / "EXCLUDED_NON_ENGLISH.csv"
NONQ = D / "EXCLUDED_NON_QUESTION.csv"
BOUNDARIES = V2 / "BOUNDARIES.jsonl"

POLL_RX = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}) poll: converged=(\w+)"
    r" \| covered \(vlm\+review\)\s*:\s*(\d+) = ([\d.]+)%"
)
CURSOR_RX = re.compile(r"\[(\d+)/(\d+)\]\s+(OK|REVIEW|ERR)\s+(\S+)\s*(.*)$")


def _tail(path: Path, n: int = 400) -> list[str]:
    if not path.exists():
        return []
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except OSError:
        return []


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def poll_history() -> list[dict]:
    out = []
    for line in _tail(WATCH_LOG, 400):
        m = POLL_RX.match(line.strip())
        if not m:
            continue
        out.append({
            "ts": m.group(1),
            "epoch": datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S").timestamp(),
            "converged": m.group(2) == "True",
            "covered": int(m.group(3)),
            "pct": float(m.group(4)),
        })
    # m03570 changed the convergence denominator from "all languages" to
    # "English only". The daemon log keeps BOTH eras, so covered can drop
    # sharply at that switch (e.g. 2663 -> 1363). The sparkline and rate must
    # only use the monotonic segment AFTER the last such reset.
    cut = 0
    for i in range(1, len(out)):
        if out[i]["covered"] + 50 < out[i - 1]["covered"]:
            cut = i
    return out[cut:]


def run_state() -> dict:
    lines = _tail(RUN_LOG, 400)
    cursor = {"done": 0, "todo": 0, "total": 0, "last": "", "samples": []}
    for line in lines:
        m = CURSOR_RX.search(line)
        if m:
            cursor["done"] = int(m.group(1))
            cursor["todo"] = int(m.group(2))
            cursor["last"] = m.group(4)
            txt = m.group(5).strip()
            if txt:
                cursor["samples"].append((m.group(3), m.group(4), txt[:140]))
    head = []
    try:
        with open(RUN_LOG, encoding="utf-8", errors="replace") as f:
            for _ in range(6):
                head.append(f.readline().rstrip())
    except OSError:
        pass
    cursor["total"] = cursor["todo"]
    cursor["skip_answer_side"] = next((x for x in head if "SKIP answer-side" in x), "")
    cursor["skip_non_en"] = next((x for x in head if "SKIP non-English" in x), "")
    cursor["resume"] = next((x for x in head if x.startswith("RESUME:")), "")
    cursor["finished"] = any(x.startswith("WROTE ") for x in lines[-40:])
    cursor["samples"] = cursor["samples"][-6:]
    # Full-log tally (NOT the 400-line tail): the tail window can be dominated
    # by one homogeneous batch of REVIEW crops and look like "everything fails".
    tally = {"OK": 0, "REVIEW": 0, "ERR": 0}
    try:
        with open(RUN_LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                mm = CURSOR_RX.search(line)
                if mm and mm.group(3) in tally:
                    tally[mm.group(3)] += 1
    except OSError:
        pass
    cursor["ok_n"] = tally["OK"]
    cursor["review_n"] = tally["REVIEW"]
    cursor["err_n"] = tally["ERR"]
    return cursor


def coverage_split() -> dict:
    """Instant decomposition of the English needs_vlm goal, same口径 as
    finalize_qbank_v2.py: done = good | reviewed, REVIEW also counts as
    covered. Returns how much of 'covered' is a real VLM transcript vs a
    gate-rejected crop (fragment / navigation / low-confidence)."""
    excl = set()
    if EXCL.exists():
        with open(EXCL, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                excl.add(r["filename"])
    ref = set()
    if NONQ.exists():
        with open(NONQ, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ref.add(r["filename"])

    def is_ans(name):
        s = str(name or "").lower()
        return ("markscheme" in s or "mark scheme" in s or "answer" in s
                or s.endswith("_ms.pdf") or "_ms_" in s)

    def sname(f):
        return re.sub(r"[^A-Za-z0-9_.-]", "_", str(f))[:56]

    def pairs(path: Path, drop_error: bool) -> set:
        out = set()
        if not path.exists():
            return out
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    t = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if drop_error and t.get("error"):
                    continue
                meta = t.get("_meta") or {}
                img = (meta.get("image") if isinstance(meta, dict) else None) \
                      or t.get("image") or ""
                p = str(img).replace("\\", "/").split("/")
                if len(p) >= 2:
                    out.add((p[-2], p[-1]))
        return out

    good_p = pairs(TRANSCRIPTS, True)   # finalize: {img(t) if not t.error}
    rev_p = pairs(REVIEW, False)        # whole manual-review queue
    target = g = rv = both = none = 0
    if BOUNDARIES.exists():
        with open(BOUNDARIES, encoding="utf-8") as f:
            for line in f:
                try:
                    b = json.loads(line)
                except (ValueError, TypeError):
                    continue
                name = b.get("file", "")
                if not (b.get("needs_vlm") and not is_ans(name)
                        and name not in ref and name not in excl):
                    continue
                target += 1
                k = (sname(name), "q%03d.png" % int(b["qnum"]))
                hg, hr = k in good_p, k in rev_p
                if hg and hr:
                    both += 1
                elif hg:
                    g += 1
                elif hr:
                    rv += 1
                else:
                    none += 1
    return {"target": target, "good": g, "review_only": rv, "both": both,
            "not_covered": none, "covered": g + rv + both}


def counts() -> dict:
    def jl(p: Path) -> list[dict]:
        out = []
        if not p.exists():
            return out
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                try:
                    out.append(json.loads(line))
                except (ValueError, TypeError):
                    pass
        return out
    tx = jl(TRANSCRIPTS)
    rq = jl(REVIEW)
    return {
        "transcripts_total": len(tx),
        "transcripts_good": sum(1 for r in tx if not r.get("error") and not r.get("needs_review")),
        "transcripts_error": sum(1 for r in tx if r.get("error")),
        "review_rows": len(rq),
    }


def goal_target() -> int:
    """English-only needs_vlm real questions == the daemon's convergence target."""
    excl = set()
    if EXCL.exists():
        with open(EXCL, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                excl.add(r["filename"])
    ref = set()
    if NONQ.exists():
        with open(NONQ, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                ref.add(r["filename"])

    def is_ans(name):
        s = str(name or "").lower()
        return ("markscheme" in s or "mark scheme" in s or "answer" in s
                or s.endswith("_ms.pdf") or "_ms_" in s)

    n = 0
    if BOUNDARIES.exists():
        with open(BOUNDARIES, encoding="utf-8") as f:
            for line in f:
                try:
                    b = json.loads(line)
                except (ValueError, TypeError):
                    continue
                name = b["file"]
                if (b.get("needs_vlm") and not is_ans(name)
                        and name not in ref and name not in excl):
                    n += 1
    return n


def gpu() -> dict:
    try:
        p = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=utilization.gpu,memory.used,memory.total,pstate,clocks.sm,power.draw,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=6,
        )
        if p.returncode != 0 or not p.stdout.strip():
            return {"ok": False}
        first = p.stdout.strip().splitlines()[0]
        parts = [x.strip() for x in first.split(",")]
        return {
            "ok": True,
            "util": parts[0], "mem_used": parts[1], "mem_total": parts[2],
            "pstate": parts[3], "clock": parts[4],
            "watts": parts[5], "temp": parts[6],
        }
    except (OSError, subprocess.SubprocessError, IndexError):
        return {"ok": False}


def _fmt_eta(secs: float | None) -> str:
    if secs is None or secs <= 0 or secs > 30 * 86400:
        return "—"
    td = timedelta(seconds=int(secs))
    h, rem = divmod(int(td.total_seconds()), 3600)
    m = rem // 60
    if h >= 24:
        return "%dd %dh" % (h // 24, h % 24)
    if h:
        return "%dh %02dm" % (h, m)
    return "%dm" % max(1, m)


def snapshot() -> dict:
    hist = poll_history()
    target = goal_target()
    covered = hist[-1]["covered"] if hist else 0
    # m04068: the daemon log still carries the pre-cleanup 3758
    # denominator; after excluding 10 non-question crops the goal is
    # 3748, so a stale poll can read covered > target. Clamp the
    # headline number; coverage_split() below is the instant truth.
    covered = min(covered, target)
    pct = (100.0 * covered / target) if target else 0.0

    # Rate from the last <=8 daemon polls (same口径 as the convergence guard).
    rate = None
    window = hist[-8:] if len(hist) >= 2 else hist
    if len(window) >= 2:
        dc = window[-1]["covered"] - window[0]["covered"]
        dt = window[-1]["epoch"] - window[0]["epoch"]
        if dt > 0 and dc >= 0:
            rate = dc / dt
    eta = ((target - covered) / rate) if (rate and rate > 0 and target > covered) else None

    now = time.time()
    run = run_state()
    return {
        "now": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target": target,
        "covered": covered,
        "remaining": max(0, target - covered),
        "pct": round(pct, 1),
        "rate_per_min": round(rate * 60, 2) if rate else None,
        "rate_per_hour": round(rate * 3600, 1) if rate else None,
        "eta": _fmt_eta(eta),
        "history": [{"ts": h["ts"][11:16], "covered": h["covered"]} for h in hist[-40:]],
        "run": run,
        "counts": counts(),
        "coverage": coverage_split(),
        "gpu": gpu(),
        "final_delivery": FINAL.exists(),
        "run_alive": (now - _mtime(RUN_LOG)) < 300,
        "daemon_alive": (now - _mtime(WATCH_LOG)) < 420,
        "run_log_age_s": int(now - _mtime(RUN_LOG)) if _mtime(RUN_LOG) else None,
        "watch_log_age_s": int(now - _mtime(WATCH_LOG)) if _mtime(WATCH_LOG) else None,
        "last_poll": hist[-1]["ts"] if hist else "—",
    }


def report(s: dict) -> str:
    bar_n = 44
    filled = int(bar_n * s["pct"] / 100.0)
    bar = "#" * filled + "." * (bar_n - filled)
    r = s["run"]
    g = s["gpu"]
    lines = [
        "=== qbank V2 转录长跑 @ %s ===" % s["now"],
        "",
        "英语 needs_vlm 收敛  [%s] %5.1f%%  %d / %d" % (bar, s["pct"], s["covered"], s["target"]),
        "  剩余 %d 题 | 速率 %s 题/分钟 | ETA %s" % (
            s["remaining"],
            s["rate_per_min"] if s["rate_per_min"] is not None else "—",
            s["eta"],
        ),
        "",
        "本轮长跑   %d / %d 张 (todo 队列)" % (r["done"], r["todo"]),
        "转录文件   good %d | error %d | REVIEW 队列 %d" % (
            s["counts"]["transcripts_good"], s["counts"]["transcripts_error"], s["counts"]["review_rows"]),
        "本轮累计   OK %d | REVIEW %d | ERR %d（尾部 REVIEW 多为合订本目录/答案键碎片）" % (
            r.get("ok_n", 0), r.get("review_n", 0), r.get("err_n", 0)),
        "覆盖分解   真 VLM %d + 闸门拒收(计入 covered) %d = %d / %d，未覆盖 %d" % (
            s["coverage"]["good"] + s["coverage"]["both"], s["coverage"]["review_only"],
            s["coverage"]["covered"], s["coverage"]["target"], s["coverage"]["not_covered"]),
        "外语闸门   %s" % (r["skip_non_en"] or "(未生效)"),
        "答案侧闸门 %s" % (r["skip_answer_side"] or "(未生效)"),
        "",
        "长跑进程   %s (日志 %s 秒前更新)" % (
            "活跃" if s["run_alive"] else "近 5 分钟无更新",
            s["run_log_age_s"],
        ),
        "守护进程   %s (最后轮询 %s)" % (
            "活跃" if s["daemon_alive"] else "近 7 分钟无轮询", s["last_poll"]),
        "最终交付   %s" % ("已生成 FINAL_DELIVERY.json" if s["final_delivery"] else "未生成（未收敛）"),
        "GPU        %s" % (
            "%s%% util | %s/%s MiB | %s | %s MHz | %s W | %s C" % (
                g["util"], g["mem_used"], g["mem_total"], g["pstate"],
                g["clock"], g["watts"], g["temp"]) if g.get("ok") else "nvidia-smi 不可用"),
        "",
        "最近转录样例（仅尾部窗口，连续 REVIEW 不代表整体失败）:",
    ]
    for status, name, txt in r["samples"][-5:]:
        lines.append("  [%-6s] %-12s %s" % (status, name, txt[:100]))
    if r["samples"] == []:
        lines.append("  (暂无)")
    return "\n".join(lines)


PAGE = r"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>qbank V2 转录长跑 · 实时进度</title>
<style>
:root{
  --paper:#F1F3F1; --paper2:#FBFCFA; --paper3:#E6E9E5;
  --ink:#16222B; --ink2:#3D4D57; --ink3:#55636C;
  --rule:#CFD6D2; --rule2:#DDE3DF;
  --accent:#1E6257; --accent2:#2E8B7A; --warn:#8A4E1D; --warn2:#F2E3D3;
  --mono:ui-monospace,"Cascadia Mono",Consolas,monospace;
  --read:"Iowan Old Style",Palatino,Georgia,serif;
  --ui:-apple-system,BlinkMacSystemFont,"Segoe UI","Microsoft YaHei",sans-serif;
}
:root[data-theme="bench"]{
  --paper:#141C22; --paper2:#1B252C; --paper3:#24313A;
  --ink:#E8E4D9; --ink2:#C3CFCB; --ink3:#9AA8B0;
  --rule:#33424B; --rule2:#2A3841;
  --accent:#7FCDBB; --accent2:#9ADFCF; --warn:#E0B27C; --warn2:#3A2E20;
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:var(--paper);color:var(--ink);font-family:var(--ui)}
body{font-size:14px;line-height:1.55;-webkit-font-smoothing:antialiased}
*{scrollbar-color:var(--rule) var(--paper);scrollbar-width:thin}
::-webkit-scrollbar{width:10px;height:10px}
::-webkit-scrollbar-track{background:var(--paper)}
::-webkit-scrollbar-thumb{background:var(--rule);border:2px solid var(--paper);border-radius:6px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{max-width:1120px;margin:0 auto;padding:0 26px 70px}
header{display:flex;align-items:center;gap:16px;padding:20px 0 18px;border-bottom:1px solid var(--rule)}
h1{font-family:var(--read);font-size:22px;font-weight:600;margin:0;letter-spacing:.2px}
.sub{color:var(--ink3);font-size:12px;margin-left:2px}
.spacer{flex:1}
.pill{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--rule);
  border-radius:999px;padding:5px 12px;font-size:12px;color:var(--ink2);background:var(--paper2)}
.dot{width:8px;height:8px;border-radius:50%;background:var(--accent2);flex:none}
.dot.off{background:var(--warn)}
button.theme{border:1px solid var(--rule);background:var(--paper2);color:var(--ink2);
  border-radius:8px;padding:6px 12px;font-size:12px;cursor:pointer;font-family:var(--ui)}
button.theme:hover{border-color:var(--accent)}
.hero{margin:30px 0 10px}
.hero .label{font-size:12px;color:var(--ink3);letter-spacing:.4px}
.big{display:flex;align-items:baseline;gap:14px;margin:6px 0 14px;flex-wrap:wrap}
.big .pct{font-family:var(--read);font-size:56px;line-height:1;font-weight:600;color:var(--accent);
  font-variant-numeric:tabular-nums}
.big .frac{font-family:var(--mono);font-size:16px;color:var(--ink2);font-variant-numeric:tabular-nums}
.track{height:14px;border:1px solid var(--rule);border-radius:8px;background:var(--paper3);overflow:hidden}
.fill{height:100%;background:var(--accent2);width:0;transition:width .6s ease}
.hero .cap{display:flex;justify-content:space-between;gap:12px;margin-top:8px;
  font-size:12px;color:var(--ink3);font-family:var(--mono)}
.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:22px 0}
.cell{border:1px solid var(--rule);border-radius:10px;background:var(--paper2);padding:14px 16px}
.cell .k{font-size:12px;color:var(--ink3)}
.cell .v{font-family:var(--read);font-size:26px;font-weight:600;margin-top:4px;font-variant-numeric:tabular-nums}
.cell .v.sm{font-size:19px}
.cell .n{font-size:12px;color:var(--ink3);margin-top:2px;font-family:var(--mono)}
section{border-top:1px solid var(--rule);margin-top:26px;padding-top:18px}
h2{font-family:var(--read);font-size:17px;font-weight:600;margin:0 0 12px}
.runline{display:flex;align-items:center;gap:12px;font-family:var(--mono);font-size:12px;color:var(--ink2)}
.runline .track{flex:1;height:9px}
.kv{display:grid;grid-template-columns:150px 1fr;gap:6px 14px;font-size:13px;margin-top:14px}
.kv .k{color:var(--ink3)}
.kv .v{font-family:var(--mono);font-size:12px;word-break:break-all;color:var(--ink)}
svg.spark{width:100%;height:96px;display:block}
svg.spark .ln{fill:none;stroke:var(--accent2);stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
svg.spark .ar{fill:var(--accent2);opacity:.12}
svg.spark .ax{stroke:var(--rule);stroke-width:1}
.sparkcap{display:flex;justify-content:space-between;font-size:12px;color:var(--ink3);font-family:var(--mono)}
ul.samp{list-style:none;padding:0;margin:0}
ul.samp li{border-bottom:1px solid var(--rule2);padding:9px 0;display:flex;gap:12px;align-items:baseline}
ul.samp .tag{font-family:var(--mono);font-size:12px;color:var(--accent);flex:none;width:56px}
ul.samp .fn{font-family:var(--mono);font-size:12px;color:var(--ink3);flex:none;width:96px}
ul.samp .tx{font-family:var(--read);font-size:15px;color:var(--ink);overflow:hidden;
  text-overflow:ellipsis;white-space:nowrap}
footer{margin-top:34px;padding-top:16px;border-top:1px solid var(--rule);
  font-size:12px;color:var(--ink3);line-height:1.8}
code{font-family:var(--mono);background:var(--paper3);padding:1px 5px;border-radius:4px;font-size:12px}
@media(max-width:820px){.grid{grid-template-columns:repeat(2,1fr)}.wrap{padding:0 16px 50px}
  .big .pct{font-size:44px}.kv{grid-template-columns:110px 1fr}}
@media(max-width:520px){.grid{grid-template-columns:1fr}header{flex-wrap:wrap}}
</style>
</head>
<body data-theme="paper">
<div class="wrap">
<header>
  <h1>qbank V2 · 转录长跑</h1>
  <span class="sub" id="clock">—</span>
  <span class="spacer"></span>
  <span class="pill"><span class="dot" id="runDot"></span><span id="runTxt">长跑 —</span></span>
  <span class="pill"><span class="dot" id="daemonDot"></span><span id="daemonTxt">守护 —</span></span>
  <button class="theme" id="themeBtn" type="button">切换主题</button>
</header>

<div class="hero">
  <div class="label">英语真题 · needs_vlm 视觉转录收敛（守护进程判据口径）</div>
  <div class="big"><span class="pct" id="pct">—</span><span class="frac" id="frac">— / —</span></div>
  <div class="track"><div class="fill" id="fill"></div></div>
  <div class="cap"><span id="capL">—</span><span id="capR">—</span></div>
</div>

<div class="grid">
  <div class="cell"><div class="k">剩余题数</div><div class="v" id="remaining">—</div><div class="n" id="rate">速率 —</div></div>
  <div class="cell"><div class="k">预计完成 (ETA)</div><div class="v sm" id="eta">—</div><div class="n" id="etaNote">按最近 8 次守护轮询实测速率</div></div>
  <div class="cell"><div class="k">REVIEW 人工队列</div><div class="v" id="review">—</div><div class="n" id="txGood">转录 —</div></div>
  <div class="cell"><div class="k">GPU 利用率</div><div class="v" id="gpuUtil">—</div><div class="n" id="gpuPstate">—</div></div>
  <div class="cell"><div class="k">显存</div><div class="v sm" id="gpuMem">—</div><div class="n" id="gpuClock">—</div></div>
  <div class="cell"><div class="k">最终交付</div><div class="v sm" id="final">—</div><div class="n" id="finalNote">—</div></div>
</div>

<section>
  <h2>本轮长跑队列</h2>
  <div class="runline"><span id="runFrac">—</span><div class="track"><div class="fill" id="runFill"></div></div>
    <span id="runPct">—</span></div>
  <div class="kv">
    <div class="k">本轮累计</div><div class="v" id="tally">—</div>
    <div class="k">覆盖分解</div><div class="v" id="covSplit">—</div>
    <div class="k">答案侧剔除</div><div class="v" id="skipAns">—</div>
    <div class="k">非英语剔除</div><div class="v" id="skipLang">—</div>
    <div class="k">断点续跑</div><div class="v" id="resume">—</div>
    <div class="k">日志年龄</div><div class="v" id="logAge">—</div>
  </div>
</section>

<section>
  <h2>收敛曲线（守护进程历史）</h2>
  <svg class="spark" id="spark" viewBox="0 0 1000 96" preserveAspectRatio="none" aria-label="covered history">
    <line class="ax" x1="0" y1="94" x2="1000" y2="94"></line>
    <polygon class="ar" id="sparkArea" points=""></polygon>
    <polyline class="ln" id="sparkLine" points=""></polyline>
  </svg>
  <div class="sparkcap"><span id="sparkL">—</span><span id="sparkR">—</span></div>
</section>

<section>
  <h2>最近转录样例 <span class="sub" id="sampNote"></span></h2>
  <ul class="samp" id="samples"><li><span class="tx">载入中…</span></li></ul>
</section>

<footer>
  数据来源（全部只读）：<code>data/logs_watch_convergence.txt</code> ·
  <code>data/logs_transcribe_full.txt</code> · <code>data/v2full/VLM_TRANSCRIPTS.jsonl</code> ·
  <code>data/v2full/REVIEW_QUEUE.jsonl</code> · <code>data/v2full/BOUNDARIES.jsonl</code> · <code>nvidia-smi</code>。<br>
  每 <span id="refreshSec">10</span> 秒自动刷新 · 页面不触碰 GPU 队列，不写任何文件 ·
  终端一次性报告：<code>python -B scripts/progress_dashboard.py --once</code>
</footer>
</div>

<script>
"use strict";
var REFRESH = __REFRESH__;
var $ = function(id){ return document.getElementById(id); };
function txt(el, v){ el.textContent = (v === null || v === undefined || v === "") ? "—" : String(v); }
function setDot(dot, label, ok, detail){
  dot.className = ok ? "dot" : "dot off";
  txt(label, detail);
}
function render(s){
  txt($("clock"), s.now);
  setDot($("runDot"), $("runTxt"), s.run_alive, s.run_alive ? "长跑 活跃" : "长跑 无更新");
  setDot($("daemonDot"), $("daemonTxt"), s.daemon_alive, s.daemon_alive ? "守护 活跃" : "守护 无轮询");

  txt($("pct"), s.pct.toFixed(1) + "%");
  txt($("frac"), s.covered.toLocaleString("en-US") + " / " + s.target.toLocaleString("en-US"));
  $("fill").style.width = Math.min(100, s.pct) + "%";
  var cv = s.coverage || {};
  txt($("capL"), "即时覆盖 " + (cv.covered||0).toLocaleString("en-US") + " 题 = 真 VLM "
      + ((cv.good||0)+(cv.both||0)).toLocaleString("en-US") + " + 闸门拒收 "
      + (cv.review_only||0).toLocaleString("en-US")
      + "（计入 covered；上方百分比取守护轮询值，略滞后）");
  txt($("capR"), "阈值 99% · 最后轮询 " + s.last_poll);

  txt($("remaining"), s.remaining.toLocaleString("en-US"));
  txt($("rate"), "速率 " + (s.rate_per_min === null ? "—" : s.rate_per_min + " 题/分钟")
      + " · " + (s.rate_per_hour === null ? "—" : s.rate_per_hour + " 题/小时"));
  txt($("eta"), s.eta);
  txt($("review"), s.counts.review_rows);
  txt($("txGood"), "good " + s.counts.transcripts_good + " · error " + s.counts.transcripts_error);

  var g = s.gpu || {};
  txt($("gpuUtil"), g.ok ? g.util + "%" : "—");
  txt($("gpuPstate"), g.ok ? g.pstate + " · " + g.watts + " W · " + g.temp + " C" : "nvidia-smi 不可用");
  txt($("gpuMem"), g.ok ? g.mem_used + " / " + g.mem_total + " MiB" : "—");
  txt($("gpuClock"), g.ok ? "SM " + g.clock + " MHz" : "—");
  txt($("final"), s.final_delivery ? "已生成" : "未生成");
  txt($("finalNote"), s.final_delivery ? "FINAL_DELIVERY.json" : "收敛 ≥99% 且 7 闸门全绿后自动写");

  var r = s.run || {};
  var todo = r.todo || 0, done = r.done || 0;
  var rp = todo ? Math.min(100, 100 * done / todo) : 0;
  txt($("runFrac"), done + " / " + todo);
  txt($("runPct"), rp.toFixed(1) + "%");
  $("runFill").style.width = rp + "%";
  txt($("skipAns"), r.skip_answer_side || "未生效");
  txt($("skipLang"), r.skip_non_en || "未生效");
  txt($("resume"), r.resume || "—");
  txt($("logAge"), (s.run_log_age_s === null ? "—" : s.run_log_age_s + " 秒前")
      + " · 守护 " + (s.watch_log_age_s === null ? "—" : s.watch_log_age_s + " 秒前"));
  txt($("tally"), "OK " + (r.ok_n||0) + " · REVIEW " + (r.review_n||0) + " · ERR " + (r.err_n||0));
  txt($("covSplit"), "真 VLM " + ((cv.good||0)+(cv.both||0)) + " + 闸门拒收 " + (cv.review_only||0)
      + " = " + (cv.covered||0) + " / " + (cv.target||0) + "，未覆盖 " + (cv.not_covered||0));
  txt($("sampNote"), "本轮 OK " + (r.ok_n||0) + " / REVIEW " + (r.review_n||0)
      + "；尾部若连续 REVIEW，是撞上合订本碎片批次，非整体失败");

  var h = s.history || [];
  if (h.length >= 2){
    var lo = Math.min.apply(null, h.map(function(x){return x.covered;}));
    var hi = Math.max.apply(null, h.map(function(x){return x.covered;}));
    var span = Math.max(1, hi - lo);
    var pts = h.map(function(x, i){
      var px = 1000 * i / (h.length - 1);
      var py = 88 - 78 * (x.covered - lo) / span;
      return px.toFixed(1) + "," + py.toFixed(1);
    });
    $("sparkLine").setAttribute("points", pts.join(" "));
    $("sparkArea").setAttribute("points", "0,94 " + pts.join(" ") + " 1000,94");
    txt($("sparkL"), h[0].ts + " · " + h[0].covered);
    txt($("sparkR"), h[h.length-1].ts + " · " + h[h.length-1].covered + " · 窗口 +" + (hi-lo));
  } else {
    $("sparkLine").setAttribute("points", "");
    txt($("sparkL"), "历史点不足"); txt($("sparkR"), "");
  }

  var ul = $("samples");
  ul.textContent = "";
  (r.samples || []).slice(-5).forEach(function(row){
    var li = document.createElement("li");
    [["tag", row[0]], ["fn", row[1]], ["tx", row[2]]].forEach(function(pair){
      var sp = document.createElement("span");
      sp.className = pair[0];
      sp.textContent = pair[1];
      li.appendChild(sp);
    });
    ul.appendChild(li);
  });
  if (!(r.samples || []).length){
    var li2 = document.createElement("li");
    var sp2 = document.createElement("span");
    sp2.className = "tx"; sp2.textContent = "暂无样例";
    li2.appendChild(sp2); ul.appendChild(li2);
  }
}
function load(){
  fetch("/api/progress?t=" + Date.now(), {cache:"no-store"})
    .then(function(r){ return r.json(); })
    .then(render)
    .catch(function(e){
      txt($("clock"), "刷新失败：" + e.message + "（服务器还在吗？）");
    });
}
document.getElementById("themeBtn").addEventListener("click", function(){
  var cur = document.documentElement.getAttribute("data-theme");
  var nxt = cur === "paper" ? "bench" : "paper";
  document.documentElement.setAttribute("data-theme", nxt);
  try { localStorage.setItem("qbank-progress-theme", nxt); } catch(e){}
});
try {
  var saved = localStorage.getItem("qbank-progress-theme");
  if (saved) document.documentElement.setAttribute("data-theme", saved);
} catch(e){}
txt($("refreshSec"), REFRESH);
load();
setInterval(load, REFRESH * 1000);
</script>
</body>
</html>
"""


def make_handler(refresh: int):
    html = PAGE.replace("__REFRESH__", str(refresh)).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, code, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?")[0]
            if path == "/api/progress":
                try:
                    body = json.dumps(snapshot(), ensure_ascii=False).encode("utf-8")
                    self._send(200, body, "application/json; charset=utf-8")
                except Exception as exc:  # pragma: no cover - surface, never crash server
                    body = json.dumps({"error": str(exc)}, ensure_ascii=False).encode("utf-8")
                    self._send(500, body, "application/json; charset=utf-8")
            elif path in ("/", "/index.html"):
                self._send(200, html, "text/html; charset=utf-8")
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")

    return Handler


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="print one text report and exit")
    ap.add_argument("--json", action="store_true", help="with --once, emit raw JSON instead")
    ap.add_argument("--port", type=int, default=8767)
    ap.add_argument("--refresh", type=int, default=10, help="browser auto-refresh seconds")
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args()
    if a.once:
        s = snapshot()
        print(json.dumps(s, ensure_ascii=False, indent=2) if a.json else report(s))
        return 0
    srv = ThreadingHTTPServer((a.host, a.port), make_handler(a.refresh))
    url = "http://%s:%d/" % (a.host, a.port)
    print("qbank V2 进度仪表盘已启动:", url, flush=True)
    print("自动刷新 %d 秒 · Ctrl+C 停止 · 只读，不触碰长跑" % a.refresh, flush=True)
    print(report(snapshot()), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
