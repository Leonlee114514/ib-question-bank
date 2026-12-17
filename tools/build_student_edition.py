# -*- coding: utf-8 -*-
"""
生成「IB题库-学生版」：学生解压后双击 index.html 即可离线用，无 git/LFS/Python/服务器。

做法：
  1. HTML / 入口页 / 启动脚本原样复制（保持相对目录结构，链接零改动）
  2. data/v2full 下的图片：PNG 无损转 WebP，但保留 .png 文件名
     —— 浏览器按文件头嗅探识别 WebP，实测 file:// 下正常显示，故 HTML 一个字不用改
  3. 非图片文件原样复制
  4. 目标已存在且非空则跳过 —— 支持断点续跑

用法:
  python build_student_edition.py
日志: 控制台 + build_student_edition.log
"""
import os, sys, io, shutil, time, threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from PIL import Image

_HERE = os.path.dirname(os.path.abspath(__file__))          # 工作区/IB题库（tools/ 下的副本取其上一级）
SRC = _HERE if os.path.isdir(os.path.join(_HERE, "qbank")) else os.path.dirname(_HERE)
DST = os.path.join(SRC, "student-edition")                    # 产物留在工作区，不落桌面
WORKERS = 4          # 内存只剩 ~1GB，实测 4 线程已到 10.5 张/s（单线程 5 张/s）
IMG_SUBDIRS = ("crops", "structured_answer_blocks", "glued_questions", "glued_answers")
SUBJECTS = {
    "chem":    ["qbank"],
    "bio":     ["Qbankbio"],
    "mathaa":  ["Qbankmathaa"],
    "physics": ["Qbankphysics"],
}
TOP_FILES = []
HTML_FILES = {
    "qbank":        ["IB_CHEM_EXPLORER_V2.html"],
    "Qbankbio":     ["IB_BIO_EXPLORER_V2.html"],
    "Qbankmathaa":  ["IB_MATHAA_EXPLORER_V2.html"],
    "Qbankphysics": ["IB_PHYSICS_EXPLORER_V2.html"],
}

_lock = threading.Lock()
_stats = {"png": 0, "webp": 0, "copy": 0, "skip": 0, "err": 0, "bytes_src": 0, "bytes_dst": 0}
_errors = []
_t0 = time.time()


def log(msg):
    line = f"[{time.strftime('%H:%M:%S')}] {msg}"
    print(line, flush=True)
    with open(os.path.join(SRC, "build_student_edition.log"), "a", encoding="utf-8") as f:
        f.write(line + "\n")


def convert_one(src, dst):
    """PNG -> WebP（保留 .png 名）。已存在则跳过。返回 ('skip'|'webp'|'copy'|'err', dsize)。"""
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        return "skip", 0
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    ssz = os.path.getsize(src)
    try:
        if src.lower().endswith(".png"):
            with Image.open(src) as im:
                im = im.convert("RGB")
                buf = io.BytesIO()
                im.save(buf, "WEBP", lossless=True, method=6)
            data = buf.getvalue()
            with open(dst, "wb") as f:
                f.write(data)
            return "webp", (ssz, len(data))
        else:
            shutil.copy2(src, dst)
            return "copy", (ssz, ssz)
    except Exception as e:
        return "err", f"{src}: {e}"


def main():
    log("=" * 60)
    log(f"学生版构建开始 | 源={SRC} | 目标={DST} | 并发={WORKERS}")
    os.makedirs(DST, exist_ok=True)

    # 1. 顶层文件
    for fn in TOP_FILES:
        s = os.path.join(SRC, fn)
        d = os.path.join(DST, fn)
        if os.path.exists(s):
            shutil.copy2(s, d)
            log(f"复制顶层文件: {fn}")

    # 2. 每个学科的 HTML
    for subj, dirs in SUBJECTS.items():
        for d in dirs:
            for fn in HTML_FILES[d]:
                s = os.path.join(SRC, d, fn)
                os.makedirs(os.path.join(DST, d), exist_ok=True)
                shutil.copy2(s, os.path.join(DST, d, fn))
                log(f"复制 HTML: {d}/{fn}")

    # 3. 图片：先列出所有任务
    tasks = []
    for subj, dirs in SUBJECTS.items():
        for d in dirs:
            for sub in IMG_SUBDIRS:
                srcdir = os.path.join(SRC, d, "data", "v2full", sub)
                if not os.path.isdir(srcdir):
                    continue
                for dp, _, fns in os.walk(srcdir):
                    for fn in fns:
                        s = os.path.join(dp, fn)
                        rel = os.path.relpath(s, os.path.join(SRC, d))
                        tasks.append((s, os.path.join(DST, d, rel)))
    log(f"图片任务总数: {len(tasks)}")
    log(f"起始状态: {_stats}")

    # 4. 并发转换
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        futs = {ex.submit(convert_one, s, d): (s, d) for s, d in tasks}
        for fut in as_completed(futs):
            kind, info = fut.result()
            with _lock:
                if kind == "skip":
                    _stats["skip"] += 1
                elif kind == "err":
                    _stats["err"] += 1
                    _errors.append(info)
                elif kind == "webp":
                    _stats["webp"] += 1
                    _stats["bytes_src"] += info[0]
                    _stats["bytes_dst"] += info[1]
                else:
                    _stats["copy"] += 1
                done += 1
                if done % 500 == 0:
                    el = time.time() - _t0
                    ratio = _stats["bytes_dst"] / _stats["bytes_src"] if _stats["bytes_src"] else 0
                    log(f"进度 {done}/{len(tasks)} | webp={_stats['webp']} skip={_stats['skip']} "
                        f"err={_stats['err']} | 压缩比={ratio*100:.1f}% | 用时={el/60:.1f}min "
                        f"| 剩余≈{(len(tasks)-done)/(done/el)/60:.1f}min" if done else "")

    el = time.time() - _t0
    ratio = _stats["bytes_dst"] / _stats["bytes_src"] if _stats["bytes_src"] else 0
    log("=" * 60)
    log(f"完成! 用时={el/60:.1f}min | {_stats}")
    log(f"压缩比: {ratio*100:.1f}% | 源 {_stats['bytes_src']/1e9:.2f}GB -> 目标 {_stats['bytes_dst']/1e9:.2f}GB")
    if _errors:
        log(f"错误 {len(_errors)} 条，前 10 条:")
        for e in _errors[:10]:
            log("  " + e)
    else:
        log("零错误")


if __name__ == "__main__":
    main()
