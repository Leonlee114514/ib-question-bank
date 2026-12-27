# -*- coding: utf-8 -*-
"""打包学生版：四科各一个自包含 zip（均 <2GiB，满足 GitHub 单资产上限）。
学生下载单科 zip -> 解压 -> 双击 index.html 即用，无 Python/Git/服务器/联网。
每科 zip 顶层一个文件夹，内含单科入口页 + 该科 HTML + data（WebP 图片）+ 英文指南 + LICENSE。
build_student_edition.py 跑完后执行。只做 explorer，不含 study。"""
import os, re, zipfile, time

_HERE = os.path.dirname(os.path.abspath(__file__))
SRC = _HERE if os.path.isdir(os.path.join(_HERE, "qbank")) else os.path.dirname(_HERE)
DST = os.path.join(SRC, "student-edition")
ENTRY_SRC = os.path.join(SRC, "tools", "full-entry.html")
LICENSE_SRC = os.path.join(SRC, "LICENSE")

# key -> (zip 文件名, 顶层文件夹, 学生版目录名, 入口卡片 id, 显示名, 题数)
PACKAGES = {
    "chem":    ("ib-chem-student.zip",    "IB-Qbank-Chemistry", "qbank",        "chem-e", "Chemistry", "5,689"),
    "bio":     ("ib-bio-student.zip",     "IB-Qbank-Biology",   "Qbankbio",     "bio-e",  "Biology",   "5,599"),
    "mathaa":  ("ib-mathaa-student.zip",  "IB-Qbank-MathAA",    "Qbankmathaa",  "math-e", "Math AA",   "1,510"),
    "physics": ("ib-physics-student.zip", "IB-Qbank-Physics",   "Qbankphysics", "phys-e", "Physics",   "5,413"),
}

GUIDE = """# IB Question Bank - {name}

Fully offline. No Python, no Git, no internet, no installation.

## How to use
1. Unzip this file into a folder.
2. Double-click `index.html`. That's it.
3. Pick a card on the entry page to open the question browser.

If a browser asks about local-file access, allow it. If any image looks broken,
make sure you copied the whole folder (index.html must stay next to the subject folder).

## What's inside
- {name} explorer: {count} questions
- Filter by chapter / paper / level / cognitive dimension
- Question and answer images side by side
- Light/dark theme (button top-right or press T); progress saved in your browser

## License
This tool is MIT licensed (see LICENSE). Question papers and images remain the property of their authors.
"""


def make_entry(name, keep_id, out_path):
    """从全科入口页移除其它卡片，生成只列本科的入口页。"""
    html = open(ENTRY_SRC, encoding="utf-8").read()
    cards = re.findall(r'<a class="card[^>]*id="([^"]+)"[\s\S]*?</a>', html)
    for cid in cards:
        if cid != keep_id:
            html = re.sub(
                r'<a class="card[^>]*id="%s"[\s\S]*?</a>\s*' % re.escape(cid),
                "", html, count=1)
    html = html.replace(
        '<div class="brand"><h1>IB Question Bank</h1><span class="sub">Chemistry + Biology + Math AA + Physics</span></div>',
        f'<div class="brand"><h1>IB Question Bank</h1><span class="sub">{name}</span></div>')
    html = html.replace(
        '<p class="lead">Four subjects, fully offline. Pick a card to open the browser.</p>',
        f'<p class="lead">{name} question bank, fully offline. Click the card to open.</p>')
    html = re.sub(
        r'Questions:[\s\S]*?</footer>',
        f'{name} question bank - double-click the card below. No install needed.</footer>', html)
    open(out_path, "w", encoding="utf-8").write(html)
    return out_path


def sanitize_explorer(html):
    """Strip repo-level ../../ injections before packaging a self-contained zip.

    The developer repo overlays _ui/ and _wrongbook/ onto the four explorers via
    ../../ paths. Student packages contain only the subject folder, so those
    links cannot resolve once unzipped and must be removed at pack time.
    """
    patterns = (
        r'(?m)^[ \t]*<link\b[^>]*\bhref="\.\./\.\./[^"]*"[^>]*>[ \t]*\r?\n?',
        r'(?s)<script\b[^>]*\bsrc="\.\./\.\./[^"]*"[^>]*>\s*</script>\s*',
        r'(?s)<a\b[^>]*\bhref="\.\./\.\./[^"]*"[^>]*>[\s\S]*?</a>\s*',
        r'<img\b[^>]*\bsrc="\.\./\.\./[^"]*"[^>]*>',
        r'(?m)^[ \t]*<symbol\b[^>]*\bid="i-home"[^>]*>[\s\S]*?</symbol>[ \t]*\r?\n?',
    )
    for pat in patterns:
        html = re.sub(pat, "", html)
    if "../../" in html:
        raise ValueError("student explorer still contains a repo-level ../../ reference")
    return html


def zip_one(zipname, top, subj_dir, tmp_entry, guide_path):
    out = os.path.join(DST, zipname)
    t0 = time.time()
    n = 0
    def add(path, arc, ct):
        z.write(path, arc, compress_type=ct)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        add(tmp_entry, top + "/index.html", zipfile.ZIP_DEFLATED); n += 1
        add(guide_path, top + "/STUDENT-GUIDE.md", zipfile.ZIP_DEFLATED); n += 1
        if os.path.exists(LICENSE_SRC):
            add(LICENSE_SRC, top + "/LICENSE", zipfile.ZIP_DEFLATED); n += 1
        base = os.path.join(DST, subj_dir)
        for dp, _, fns in os.walk(base):
            for fn in fns:
                p = os.path.join(dp, fn)
                rel = os.path.relpath(p, DST).replace("\\", "/")   # e.g. qbank/data/...
                ct = zipfile.ZIP_DEFLATED if fn.lower().endswith((".html", ".json", ".csv", ".md")) else zipfile.ZIP_STORED
                if fn.lower().endswith(".html"):
                    data = sanitize_explorer(open(p, encoding="utf-8").read()).encode("utf-8")
                    z.writestr(top + "/" + rel, data, compress_type=ct)
                else:
                    add(p, top + "/" + rel, ct)
                n += 1
                if n % 5000 == 0:
                    print(f"  {zipname}: {n} files {time.time()-t0:.0f}s", flush=True)
    print(f"DONE {zipname}: {n} files, {os.path.getsize(out)/1e9:.2f} GB, {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    for key, (zipname, top, subj_dir, card_id, name, count) in PACKAGES.items():
        entry = make_entry(name, card_id, os.path.join(DST, f"_entry_{key}.html"))
        guide = os.path.join(DST, f"_guide_{key}.md")
        open(guide, "w", encoding="utf-8").write(GUIDE.format(name=name, count=count))
        zip_one(zipname, top, subj_dir, entry, guide)
