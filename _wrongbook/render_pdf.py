#!/usr/bin/env python3
"""Render a wrong-book handoff bundle to an A4 image PDF using Pillow.

The manifest.json in the bundle is authoritative. This module can be imported
by the local server or run directly by an external agent:

    python render_pdf.py <bundle-folder> [output.pdf]
"""
from __future__ import annotations
from pathlib import Path
from functools import lru_cache
import json, sys, datetime

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception as exc:  # pragma: no cover
    raise SystemExit("Pillow is required to render PDFs: " + str(exc))

DPI = 150
W, H = 1240, 1754
M = 52
BG = "#FBFAF5"
INK = "#17252C"
INK2 = "#4D6068"
MUTED = "#7D8F94"
RULE = "#D8DED8"
GOLD = "#B36A25"
GOLD2 = "#E7AB68"
DARK = "#102027"
SUBJECT_COLORS = {"chem":"#22977E", "bio":"#B86C26", "math":"#6E5AB5", "phys":"#287FA3", "bm":"#A8476C"}
SUBJECT_NAMES = {"chem":"化学 Chemistry", "bio":"生物 Biology", "math":"数学 Math AA", "phys":"物理 Physics", "bm":"商管 Business Management SL"}
SUBJECT_SHORT = {"chem":"化学", "bio":"生物", "math":"数学 AA", "phys":"物理", "bm":"商管 SL"}

def font(size, bold=False):
    candidates = []
    if bold:
        candidates += [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"]
    candidates += [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return ImageFont.load_default()

def mono(size, bold=False):
    for p in ([r"C:\Windows\Fonts\consolab.ttf"] if bold else []) + [r"C:\Windows\Fonts\consola.ttf", r"C:\Windows\Fonts\msyh.ttc"]:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size=size)
            except Exception:
                pass
    return font(size, bold)

def fit_text(draw, text, fnt, maxw):
    text = str(text or "")
    if draw.textlength(text, font=fnt) <= maxw:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if draw.textlength(text[:mid].rstrip() + ell, font=fnt) <= maxw:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ell

def wrap_text(draw, text, fnt, maxw):
    """Word-aware wrapping that also works for CJK text."""
    text = str(text or "").strip()
    if not text:
        return [""]
    import re
    tokens = re.findall(r"[\u3400-\u9fff]|[^\s\u3400-\u9fff]+|\s+", text)
    lines, cur = [], ""
    for tok in tokens:
        if tok.isspace():
            if cur and not cur.endswith(" "): cur += " "
            continue
        test = cur + tok
        if draw.textlength(test, font=fnt) <= maxw or not cur:
            cur = test
        else:
            lines.append(cur.rstrip())
            cur = tok
    if cur.strip():
        lines.append(cur.rstrip())
    # hard-split an overlong token (URLs etc.)
    out = []
    for line in lines:
        while draw.textlength(line, font=fnt) > maxw and len(line) > 1:
            hi = len(line)
            while hi > 1 and draw.textlength(line[:hi], font=fnt) > maxw:
                hi -= 1
            out.append(line[:hi])
            line = line[hi:]
        out.append(line)
    return out or [""]

def draw_wrapped(draw, text, fnt, fill, x, y, maxw, line_h, max_lines=None):
    lines = wrap_text(draw, text, fnt, maxw)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = fit_text(draw, lines[-1] + "…", fnt, maxw)
    for ln in lines:
        draw.text((x, y), ln, font=fnt, fill=fill)
        y += line_h
    return y

@lru_cache(maxsize=32)
def open_image(path_str):
    im = Image.open(path_str)
    if im.mode == "RGBA":
        bg = Image.new("RGB", im.size, "#FFFFFF")
        bg.paste(im, mask=im.split()[-1])
        im = bg
    elif im.mode != "RGB":
        im = im.convert("RGB")
    else:
        im = im.copy()
    im.thumbnail((2400, 3300), Image.Resampling.LANCZOS)
    return im

def draw_cover(title, manifest):
    im = Image.new("RGB", (W, H), DARK)
    d = ImageDraw.Draw(im)
    # Quiet geometric decoration.
    d.ellipse((W-460, -190, W+170, 440), fill="#18333A")
    d.ellipse((W-300, -30, W+80, 350), outline="#2A4B51", width=3)
    d.ellipse((-260, H-390, 330, H+200), fill="#142C33")
    d.rectangle((M, 118, M+86, 125), fill=GOLD2)
    d.text((M, 152), "IB QUESTION BANK", font=mono(22, True), fill=GOLD2)
    d.text((M, 196), "学习复习册  /  STUDY COMPANION", font=font(22), fill="#9FB4B5")
    y = 340
    tf = font(68, True)
    for ln in wrap_text(d, title, tf, W-2*M)[:5]:
        d.text((M, y), ln, font=tf, fill="#F4F1E8")
        y += 94
    y += 24
    d.rectangle((M, y, M+140, y+5), fill=GOLD2)
    y += 42
    d.text((M, y), "精选错题与对应参考答案", font=font(35, True), fill=GOLD2)
    y += 61
    d.text((M, y), "A4 图文整理本 · 题目与评分标准对照", font=font(25), fill="#B8C8C6")
    # Subject breakdown cards
    stats = manifest.get("stats", {})
    by_subject = stats.get("bySubject", {})
    y = 810
    d.text((M, y), "本册收录", font=font(22), fill="#91ABAD")
    y += 44
    total = stats.get("total", 0)
    d.text((M, y), str(total), font=font(82, True), fill="#F4F1E8")
    d.text((M+170, y+48), "个错题条目", font=font(27), fill="#C5D2D0")
    y += 132
    order = ["chem","bio","math","phys","bm"]
    x = M
    row_y = y
    for si, sid in enumerate(order):
        n = by_subject.get(sid, {}).get("count", 0) if isinstance(by_subject.get(sid), dict) else by_subject.get(sid, 0)
        nm = SUBJECT_SHORT.get(sid, sid)
        f = font(24, True)
        chip_w = int(d.textlength(nm, font=f)) + 82
        col = x
        if col + chip_w > W - M:
            x = M; row_y += 62; col = x
        fill = "#1C373E" if n else "#152B31"
        d.rounded_rectangle((col, row_y, col+chip_w, row_y+47), radius=10, fill=fill)
        d.ellipse((col+17, row_y+16, col+33, row_y+32), fill=SUBJECT_COLORS[sid] if n else "#456168")
        d.text((col+44, row_y+7), f"{nm}  {n}", font=f, fill="#E7ECE6" if n else "#72898E")
        x = col + chip_w + 12
    y = row_y + 100
    layout = manifest.get("pdfRequest", {}).get("layout", "paired")
    layout_zh = "题目后紧跟对应答案" if layout == "paired" else "先全部题目，再全部答案"
    info = [
        ("装订顺序", layout_zh),
        ("生成日期", manifest.get("createdAt", "")[:10]),
        ("导出编号", manifest.get("exportId", "")),
    ]
    for k, v in info:
        d.text((M, y), k, font=font(19, True), fill="#91ABAD")
        d.text((M+128, y-2), v, font=font(22), fill="#D7E1DF")
        y += 43
    d.line((M, H-125, W-M, H-125), fill="#315058", width=2)
    d.text((M, H-98), "由 IB 题库 · 错题本生成", font=font(21), fill="#91ABAD")
    d.text((W-M, H-98), "题目与评分标准版权归原作者所有 · 仅供个人学习", font=font(19), fill="#789195", anchor="ra")
    return im

def draw_divider(title, subtitle, color):
    im = Image.new("RGB", (W, H), DARK)
    d = ImageDraw.Draw(im)
    d.rectangle((M, 510, M+105, 517), fill=color)
    d.text((M, 560), title, font=font(63, True), fill="#F4F1E8")
    d.text((M, 670), subtitle, font=font(30), fill="#AFC5C4")
    d.text((M, H-110), "IB QUESTION BANK · 错题本", font=font(22, True), fill="#748F94")
    return im

def render_image_page(task, subject, title, subline, label, accent, page_no, total_pages, bundle_dir):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 8), fill=accent)
    # Header: subject + item marker
    d.text((M, 24), f"错题本 · {SUBJECT_NAMES.get(subject, subject)}", font=font(25, True), fill=INK)
    d.text((W-M, 27), task.get("marker", ""), font=mono(22, True), fill=INK2, anchor="ra")
    tf = font(21, True)
    d.text((M, 63), fit_text(d, title, tf, W-2*M), font=tf, fill=INK)
    d.text((M, 96), fit_text(d, subline, font(16), W-2*M-230), font=font(16), fill=MUTED)
    d.text((W-M, 91), label, font=font(21, True), fill=accent, anchor="ra")
    d.line((M, 126, W-M, 126), fill=RULE, width=2)
    # Content image, centered and fitted.
    img_path = bundle_dir / task["path"]
    photo = open_image(str(img_path))
    box_w, box_h = W - 2*M, H - 126 - 77
    scale = min(box_w / photo.width, box_h / photo.height)
    nw, nh = max(1, int(photo.width * scale)), max(1, int(photo.height * scale))
    if scale != 1.0:
        photo = photo.resize((nw, nh), Image.Resampling.LANCZOS)
    px = (W - nw) // 2
    # Top-align the excerpt below the header: short question crops then sit
    # naturally at the top of the page instead of floating in the lower half.
    py = 142
    # subtle paper shadow / border
    d.rounded_rectangle((px-2, py-2, px+nw+1, py+nh+1), radius=3, fill="#D9DED8")
    im.paste(photo, (px, py))
    # Footer
    d.line((M, H-63, W-M, H-63), fill=RULE, width=1)
    d.text((M, H-45), task.get("footer", ""), font=font(17), fill=INK2)
    d.text((W-M, H-45), f"第 {page_no} / {total_pages} 页", font=mono(17), fill=MUTED, anchor="ra")
    return im

def render_manifest(bundle_dir, output_pdf=None, overwrite=True):
    bundle_dir = Path(bundle_dir)
    manifest = json.loads((bundle_dir / "manifest.json").read_text(encoding="utf-8"))
    if output_pdf is None:
        output_pdf = bundle_dir / "wrongbook.pdf"
    else:
        output_pdf = Path(output_pdf)
    if output_pdf.exists() and not overwrite:
        return output_pdf
    items = manifest.get("items", [])
    layout = manifest.get("pdfRequest", {}).get("layout", "paired")
    include_cover = manifest.get("pdfRequest", {}).get("includeCover", True)
    tasks = []
    if include_cover:
        tasks.append({"kind": "cover"})
    def add_question(it):
        for j, img in enumerate(it.get("questionImages", [])):
            tasks.append({"kind":"q", "item":it, "path":img["path"], "marker":f"Q {it['index']:02d} / {len(items):02d}", "label":f"题目 · QUESTION{('  '+str(j+1)+'/'+str(len(it.get('questionImages',[])))) if len(it.get('questionImages',[]))>1 else ''}", "footer":f"题目 · Question {it['index']} of {len(items)}  ·  {SUBJECT_SHORT.get(it['subject']['id'],'')}"})
    def add_answer(it):
        ans = it.get("answer", {})
        imgs = ans.get("images", [])
        for j, img in enumerate(imgs):
            tasks.append({"kind":"a", "item":it, "path":img["path"], "marker":f"A {it['index']:02d} / {len(items):02d}", "label":f"参考答案 · ANSWER{('  '+str(j+1)+'/'+str(len(imgs))) if len(imgs)>1 else ''}", "footer":f"参考答案 · Answer {it['index']} of {len(items)}  ·  {SUBJECT_SHORT.get(it['subject']['id'],'')}"})
    if layout == "two_sections":
        for it in items: add_question(it)
        tasks.append({"kind":"divider_q"})
        for it in items: add_answer(it)
    else:
        for it in items:
            add_question(it); add_answer(it)
    total = len(tasks)
    pages = []
    for idx, task in enumerate(tasks, 1):
        k = task["kind"]
        if k == "cover":
            pages.append(draw_cover(manifest.get("title","错题本 · 精选错题与参考答案"), manifest)); continue
        if k == "divider_q":
            pages.append(draw_divider("第一部分 · 题目 / QUESTIONS", "先独立作答，再翻到第二部分核对评分标准。", GOLD2)); continue
        it = task["item"]
        subject = it["subject"]["id"]
        accent = SUBJECT_COLORS.get(subject, GOLD) if k == "q" else GOLD
        pages.append(render_image_page(task, subject, it.get("title",""), it.get("subtitle",""), task["label"], accent, idx, total, bundle_dir))
    if not pages:
        pages = [Image.new("RGB",(W,H),BG)]
    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_pdf.with_suffix(".pdf.part")
    pages[0].save(tmp, "PDF", save_all=True, append_images=pages[1:], resolution=float(DPI), title=manifest.get("title","错题本"), author="IB Question Bank · Wrongbook", subject="Selected wrong questions and answers")
    tmp.replace(output_pdf)
    return output_pdf

if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python render_pdf.py <bundle-folder> [output.pdf]")
    out = render_manifest(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(out)
