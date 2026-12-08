# -*- coding: utf-8 -*-
"""打包学生版：化学 / 生物各一个 zip（均 <2GiB），且各带一个只列本科的入口页。
转换脚本跑完后执行。"""
import os, zipfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DST = os.path.join(os.path.dirname(ROOT), "ib-qbank-student")
SRC = ROOT

# 每科需要打进 zip 的顶层/子目录文件
PACKAGES = {
    "化学": {
        "out": "ib-chem-student.zip",
        "files": ["index.html"],          # 用改造后的化学专属入口替换
        "dirs": ["qbank"],
    },
    "生物": {
        "out": "ib-bio-student.zip",
        "files": ["index.html"],          # 用改造后的生物专属入口替换
        "dirs": ["Qbankbio"],
    },
}

# 生成单科入口页：把原 index.html 里的 grid 精简为本科卡片
def make_entry(name, keep_ids, out_path):
    html = open(os.path.join(SRC, "index.html"), encoding="utf-8").read()
    # 用注释标记卡片边界，按 id 保留
    import re
    # 移除不需要的 <a class="card ..."> ... </a> 块
    cards = re.findall(r'<a class="card[^>]*id="([^"]+)"[\s\S]*?</a>', html)
    for cid in cards:
        if cid not in keep_ids:
            html = re.sub(
                r'<a class="card[^>]*id="%s"[\s\S]*?</a>\s*' % re.escape(cid),
                "", html, count=1)
    html = html.replace("<h1>IB 题库</h1><span class=\"sub\">化学 + 生物 · 全题位图</span>",
                        f"<h1>IB 题库</h1><span class=\"sub\">{name} · 学生版</span>")
    html = html.replace("化学 + 生物两套题库，点击进入。", f"{name}题库，点击进入。")
    html = re.sub(r"题库数据：[\s\S]*?</footer>",
                  f"{name}题库，双击下方卡片即可离线使用，无需安装任何软件。</footer>", html)
    open(out_path, "w", encoding="utf-8").write(html)
    return out_path


def zip_one(out_name, files, dirs, tmp_entry):
    out = os.path.join(SRC, out_name)
    t0 = time.time()
    n = 0
    # WebP 本身已高压缩，再 deflate 无收益且极慢 -> 图片用 STORED；HTML 文本才 deflate
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
        for f in files:
            p = tmp_entry if f == "index.html" else os.path.join(DST, f)
            if os.path.exists(p):
                z.write(p, f, compress_type=zipfile.ZIP_DEFLATED); n += 1
        for d in dirs:
            base = os.path.join(DST, d)
            for dp, _, fns in os.walk(base):
                for fn in fns:
                    p = os.path.join(dp, fn)
                    ct = zipfile.ZIP_DEFLATED if fn.lower().endswith(".html") else zipfile.ZIP_STORED
                    z.write(p, os.path.relpath(p, DST), compress_type=ct)
                    n += 1
                    if n % 5000 == 0:
                        print(f"  {out_name}: {n} 文件 {time.time()-t0:.0f}s", flush=True)
    print(f"完成 {out_name}: {n} 文件, {os.path.getsize(out)/1e9:.2f} GB, {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    c_entry = make_entry("化学", {"chem-e"}, os.path.join(DST, "_chem_index.html"))
    b_entry = make_entry("生物", {"bio-e", "bio-study-e"}, os.path.join(DST, "_bio_index.html"))
    zip_one(PACKAGES["化学"]["out"], PACKAGES["化学"]["files"], PACKAGES["化学"]["dirs"], c_entry)
    zip_one(PACKAGES["生物"]["out"], PACKAGES["生物"]["files"], PACKAGES["生物"]["dirs"], b_entry)
