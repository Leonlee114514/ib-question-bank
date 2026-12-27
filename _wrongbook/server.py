#!/usr/bin/env python3
"""Local-only static server + wrong-book store/exporter for the IB question bank.

Run by 启动IB题库.bat. Serves only 127.0.0.1:8931. The wrong-book store is a
plain JSON file under _wrongbook/store, and exports are ordinary folders + ZIP
files under _wrongbook/exports so a human or an external agent can inspect them.
"""
from __future__ import annotations
from pathlib import Path
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, unquote, quote
from urllib.request import urlopen
from collections import Counter, defaultdict
import json, sys, os, re, time, threading, traceback, zipfile, hashlib, shutil, datetime, uuid
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STORE = HERE / "store" / "wrongbook.json"
CATS = HERE / "catalogs"
EXPORT_ROOT = HERE / "exports"
HOST, PORT = "127.0.0.1", 8931
LOCK = threading.Lock()
sys.path.insert(0, str(HERE))
import render_pdf

SUBJECT_ORDER = ["chem","bio","math","phys","bm"]
SUBJECT_NAMES = {"chem":"化学 Chemistry","bio":"生物 Biology","math":"数学 AA","phys":"物理 Physics","bm":"商管 Business Management SL"}
SUBJECT_COLORS = {"chem":(34,151,126),"bio":(184,108,38),"math":(110,90,181),"phys":(40,127,163),"bm":(168,71,108)}
_CATALOGS = {}

def now_utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

def load_catalog(subject):
    if subject not in SUBJECT_ORDER: raise KeyError(subject)
    if subject not in _CATALOGS:
        _CATALOGS[subject] = json.loads((CATS / f"catalog-{subject}.json").read_text(encoding="utf-8"))
    return _CATALOGS[subject]

def load_store():
    if STORE.exists():
        try: return json.loads(STORE.read_text(encoding="utf-8"))
        except Exception: pass
    return {"version":1,"updatedAt":None,"items":[]}

def save_store(store):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    store["updatedAt"] = now_utc()
    tmp = STORE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(STORE)

def counts_by_subject(items):
    return dict(Counter(x["subject"] for x in items))

def sha256(path):
    h = hashlib.sha256()
    with open(path,"rb") as f:
        for b in iter(lambda:f.read(1024*1024), b""): h.update(b)
    return h.hexdigest()

def image_meta(path: Path, rel: str, kind: str = None):
    ext = path.suffix.lower().lstrip(".")
    mime = {"png":"image/png","webp":"image/webp","jpg":"image/jpeg","jpeg":"image/jpeg"}.get(ext,"application/octet-stream")
    try:
        with Image.open(path) as im: w,h = im.size
    except Exception:
        w=h=None
    d = {"path":rel,"mime":mime,"bytes":path.stat().st_size,"width":w,"height":h,"sha256":sha256(path)}
    if kind: d["kind"] = kind
    return d

def safe_copy_to(src: Path, dest: Path):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)

def make_letter_card(path: Path, subject: str, qid: str, letter: str):
    w,h = 1240,620
    im = Image.new("RGB",(w,h),"#FBF8F0")
    d = ImageDraw.Draw(im)
    col = SUBJECT_COLORS.get(subject,(35,125,112))
    d.rectangle((0,0,w,10),fill=col)
    d.rounded_rectangle((54,58,w-54,h-58),radius=20,outline="#D9CFBB",width=3,fill="#FFFEFB")
    d.text((92,88),"参考答案 · ANSWER KEY",font=render_pdf.font(28,True),fill=col)
    d.text((w-92,94),SUBJECT_NAMES.get(subject,subject),font=render_pdf.font(23),fill="#6D7777",anchor="ra")
    d.text((w//2,332),str(letter or "—"),font=render_pdf.font(168,True),fill="#1B2B32",anchor="mm")
    d.text((w//2,490),"选择题标准答案 · Multiple-choice answer",font=render_pdf.font(25),fill="#5B6B70",anchor="mm")
    d.text((92,h-92),f"Source item: {qid}",font=render_pdf.mono(17),fill="#8B9594")
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path,"PNG",optimize=True)

def make_placeholder_card(path: Path, subject: str, item: dict):
    w,h = 1240,700
    im = Image.new("RGB",(w,h),"#FBF5EA")
    d = ImageDraw.Draw(im)
    col = (179,106,37)
    d.rectangle((0,0,w,10),fill=col)
    d.rounded_rectangle((54,58,w-54,h-58),radius=20,outline="#DECBAA",width=3,fill="#FFFDF8")
    d.text((92,92),"参考答案 · ANSWER REFERENCE",font=render_pdf.font(29,True),fill=col)
    d.text((w-92,98),SUBJECT_NAMES.get(subject,subject),font=render_pdf.font(23),fill="#6D7777",anchor="ra")
    d.text((92,186),"本档案条目没有逐题答案裁图 / 字母答案。",font=render_pdf.font(36,True),fill="#2B3638")
    y=258
    for ln in render_pdf.wrap_text(d,"No pre-cut per-question answer image or answer letter is available in the source archive for this item. Do not invent an answer. If a markscheme PDF is listed below, locate the answer by the original paper/question number; otherwise treat the answer as unavailable.",render_pdf.font(24),w-184):
        d.text((92,y),ln,font=render_pdf.font(24),fill="#586366"); y+=37
    y+=22
    pdf = item.get("answerPdf") or ""
    d.text((92,y),"答案卷参考 / Source PDF:",font=render_pdf.font(22,True),fill="#5F6663"); y+=36
    d.text((92,y),pdf or "档案未提供直接答案卷路径（not provided）",font=render_pdf.mono(18),fill="#7D7568")
    d.text((92,h-96),f"Question: {item.get('id')}  ·  {item.get('subtitle','')}",font=render_pdf.mono(17),fill="#8B8274")
    path.parent.mkdir(parents=True,exist_ok=True)
    im.save(path,"PNG",optimize=True)

def build_readme(manifest):
    lines = [
        "# 错题本交给外部 Agent 的拼卷说明 / PDF Assembly Handoff",
        "",
        f"- 标题：**{manifest.get('title')}**",
        f"- 导出 ID：`{manifest.get('exportId')}`",
        f"- 生成时间：{manifest.get('createdAt')}",
        f"- 题目数量：**{manifest.get('stats',{}).get('total',0)}**",
        f"- 排版顺序：**{'题目后紧跟对应答案 (paired)' if manifest.get('pdfRequest',{}).get('layout')=='paired' else '先全部题目，再全部答案 (two_sections)'}**",
        "",
        "## 包内结构 / What is in this bundle",
        "",
        "- `manifest.json`：唯一权威清单。`items` 已按最终 PDF 的题目顺序排列，序号从 1 开始。",
        "- `images/questions/`：按序号命名的题目图片。`manifest.items[i].questionImages` 是这道题的全部题图。",
        "- `images/answers/`：按序号命名的对应答案图片。`manifest.items[i].answer.images` 是该题的全部答案图。",
        "- `export-request.json`：本次导出的用户选择与选项。",
        "- `wrongbook.pdf`（如已生成）：本包内置的现成 PDF，可直接使用，也可作为外部 Agent 的排版参考。",
        "- `render_pdf.py`：可选的参考渲染器（需要 Python + Pillow）；外部 Agent 可以运行它，也可用自己的方式生成 PDF。",
        "",
        "## 交给外部 Agent 的核心提示词 / Copy-ready prompt",
        "",
        "```text",
        "你是一名 PDF 排版助手。请读取本文件夹的 manifest.json，并严格按其中 items 的 index 顺序、pdfRequest.layout 的排版方式，把每道题的 questionImages 和对应 answer.images 合成为一份清晰、可打印的 A4 PDF。",
        "标题使用 manifest.title。建议加封面，写明标题、日期、题目总数、各科数量与排版方式。每道题另起一页；如果题目或答案有多张图，按数组顺序全部保留在同一题组内。图片等比缩放、居中，不许裁掉内容；为每题加清晰页眉（序号、科目、年份/试卷/Q题号、Question 或 Answer）与页码。",
        "layout=paired：对每个 item 先放 questionImages，再紧接着放 answer.images，然后才进入下一题。",
        "layout=two_sections：先按 index 放完所有题目的 questionImages，再加一个明显的“参考答案”分隔页，之后按同样的 index 顺序放所有 answer.images。",
        "answer.images 中可能包含：原评分标准裁图、由官方题库答案字母生成的答案卡，或明确注明无逐题答案图的占位提示。不得臆造或改写标准答案。answer.available=false 时请在答案页保留提示，并可在附录列出（如有）sourcePdf。",
        "输出 PDF 到本文件夹或其 `out/` 子目录。完成后验证：总题数、顺序、每题题图和答案图数量与 manifest 完全一致，页面无图片丢失。",
        "```",
        "",
        "## 给自动化助手的技术检查 / Machine checks",
        "",
        "- 权威字段：`items[].index`、`items[].questionImages[].path`、`items[].answer.images[].path`。所有路径相对本交接包根目录。",
        "- 图片 MIME 以 `mime` 为准（部分历史题库把 WebP 存成 `.png` 文件名，导出时已经改用真实扩展名）。",
        "- `items[].answer.available` 表示是否有可用的逐题答案；`answer.kind` 区分裁剪答案图、答案字母生成卡、整页评分标准、PDF-only 占位等。",
        "- 参考渲染器：`python render_pdf.py .`（原环境使用 Python + Pillow；外部 Agent 可直接采用自己的 PDF 库）。",
        "- 本包不包含任何账号、网络请求或远端依赖，可整体复制/ZIP 传输。",
        "",
        "## 版权",
        "",
        "历年题目与评分标准版权归 IB 及原作者所有，仅供个人学习复习使用。",
    ]
    return "\n".join(lines) + "\n"

def safe_id(s):
    return re.sub(r"[^A-Za-z0-9._-]+","_",str(s))[:80]

def do_export(payload):
    raw_items = payload.get("items") or []
    if not isinstance(raw_items,list) or not raw_items: raise ValueError("没有选择任何错题")
    if len(raw_items) > 5000: raise ValueError("一次选择的题量过大")
    title = str(payload.get("title") or "错题本 · 精选错题与参考答案").strip()[:100] or "错题本 · 精选错题与参考答案"
    layout = payload.get("layout") or "paired"
    if layout not in ("paired","two_sections"): layout = "paired"
    include_cover = bool(payload.get("includeCover",True))
    build_pdf = bool(payload.get("buildPdf",True))
    seen=set(); selected=[]
    for row in raw_items:
        if not isinstance(row,dict): continue
        subject, qid = row.get("subject"), row.get("id")
        if subject not in SUBJECT_ORDER or not qid: continue
        key=(subject,qid)
        if key in seen: continue
        seen.add(key); selected.append(key)
    if not selected: raise ValueError("所选错题无效")
    # Resolve all items first (fail before creating output).
    resolved=[]
    for subject,qid in selected:
        cat=load_catalog(subject)
        item=next((x for x in cat["items"] if x["id"]==qid),None)
        if not item: raise ValueError(f"题目不存在：{subject}/{qid}")
        resolved.append((subject,item,cat["meta"]))

    EXPORT_ROOT.mkdir(parents=True,exist_ok=True)
    stamp=datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    export_id=f"{stamp}-{uuid.uuid4().hex[:5]}"
    bundle=EXPORT_ROOT/export_id
    (bundle/"images/questions").mkdir(parents=True)
    (bundle/"images/answers").mkdir(parents=True)
    manifest_items=[]; by_subj=Counter(); with_answer=0; missing_answer=0
    for idx,(subject,item,meta) in enumerate(resolved,1):
        by_subj[subject]+=1
        sid=safe_id(item["id"])
        stem=f"{idx:04d}_{subject}_{sid}"
        q_urls = item.get("questionImagesAll") or [item.get("qImage")]
        q_entries=[]
        for j,u in enumerate(q_urls):
            src=ROOT/unquote(u).lstrip("/")
            if not src.is_file(): raise FileNotFoundError(f"缺少题图：{src}")
            ext=render_pdf_ext(src)
            dest=bundle/"images/questions"/f"{stem}_q{j+1:02d}{ext}"
            safe_copy_to(src,dest)
            e=image_meta_relative(bundle,dest,"question_crop" if len(q_urls)==1 else "question_page")
            e["originalUrl"]=u; e["order"]=j+1; q_entries.append(e)
        amode=item.get("answerMode"); aimgs=item.get("answerImages") or []
        a_entries=[]; available=amode in ("letter","image","text","pages")
        if amode=="letter" and item.get("answerLetter"):
            dest=bundle/"images/answers"/f"{stem}_answer.png"
            make_letter_card(dest,subject,item["id"],item["answerLetter"])
            a_entries.append(image_meta_relative(bundle,dest,"generated_answer_card"))
            note=f"由题库记录的选择题标准答案字母 {item['answerLetter']} 生成答案卡。"
        elif amode=="text" and item.get("answerText"):
            dest=bundle/"images/answers"/f"{stem}_answer.png"
            make_letter_card(dest,subject,item["id"],item["answerText"][:60])
            a_entries.append(image_meta_relative(bundle,dest,"generated_answer_card"))
            note="由题库中的参考答案文本生成答案卡。"
        elif amode in ("image","pages") and aimgs:
            for j,u in enumerate(aimgs):
                src=ROOT/unquote(u).lstrip("/")
                if not src.is_file(): raise FileNotFoundError(f"缺少答案图：{src}")
                ext=render_pdf_ext(src)
                dest=bundle/"images/answers"/f"{stem}_answer{j+1:02d}{ext}"
                safe_copy_to(src,dest)
                kind="markscheme_page" if amode=="pages" else "answer_crop"
                e=image_meta_relative(bundle,dest,kind); e["originalUrl"]=u; e["order"]=j+1; a_entries.append(e)
            note=item.get("answerNote") or ("评分标准原始页面，可能包含相邻题目的评分要点。" if amode=="pages" else "题库中的逐题答案裁图。")
        else:
            # No usable cropped answer in the archive: make an explicit visual placeholder.
            dest=bundle/"images/answers"/f"{stem}_answer_placeholder.png"
            make_placeholder_card(dest,subject,item)
            a_entries.append(image_meta_relative(bundle,dest,"placeholder_no_answer_image"))
            available=False; note="原题库未提供可定位的逐题答案裁图或字母答案；已生成占位提示卡，未编造答案。"
        if available: with_answer+=1
        else: missing_answer+=1
        units=[]
        for uk in item.get("unitKeys",[]):
            label=next((x["label"] for x in meta.get("units",[]) if x["id"]==uk),uk)
            units.append({"id":uk,"label":label})
        manifest_items.append({
            "index":idx,"subject":{"id":subject,"name":meta.get("name"),"nameEn":meta.get("nameEn")},
            "questionId":item["id"],"title":item.get("title",""),"year":item.get("year"),
            "session":item.get("session",""),"paper":item.get("paper",""),"level":item.get("level",""),
            "questionNumber":item.get("questionNumber",""),"subtitle":item.get("subtitle",""),
            "units":units,"topicCodes":item.get("topicCodes",[]),"topicTitles":item.get("topicTitles",[]),
            "questionImages":q_entries,
            "answer":{"kind":amode,"available":available,"letter":item.get("answerLetter",""),"text":item.get("answerText",""),"images":a_entries,"note":note,"sourcePdf":item.get("answerPdf") or None},
            "sourcePdf":item.get("sourcePdf") or None,
        })
    created=datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    manifest={
        "schema":"ib-wrongbook-handoff/v1","exportId":export_id,"title":title,"createdAt":created,
        "pdfRequest":{"pageSize":"A4","orientation":"portrait","layout":layout,"includeCover":include_cover,
                      "header":"科目 · 年份/考季 · Paper · 原题号 · Question/Answer","answerStyle":"紧随题目或集中后附，按 manifest.items 顺序"},
        "stats":{"total":len(manifest_items),"bySubject":{s:{"name":SUBJECT_NAMES[s],"count":by_subj.get(s,0)} for s in SUBJECT_ORDER if by_subj.get(s,0)},"withAnswerImageOrCard":with_answer,"missingPerQuestionAnswer":missing_answer},
        "items":manifest_items,
        "agentInstructions":[
            "Treat manifest.items order and pdfRequest.layout as authoritative.",
            "For each item include every questionImages entry followed by every answer.images entry in array order; never crop text or diagrams; preserve aspect ratio.",
            "If layout=two_sections, place all questions first, then a clear Answers divider, then all answers in the same item order.",
            "answer.available=false means no per-question answer was available in the archive. Keep the placeholder notice; never invent an answer.",
            "Add cover, per-item headers (Q number, subject, original year/paper/question), and page numbers. Verify counts after rendering."
        ]
    }
    (bundle/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    (bundle/"export-request.json").write_text(json.dumps({"title":title,"layout":layout,"includeCover":include_cover,"buildPdf":build_pdf,"selectedItems":[{"subject":s,"id":q} for s,q in selected]},ensure_ascii=False,indent=2),encoding="utf-8")
    (bundle/"README_FOR_AGENT.md").write_text(build_readme(manifest),encoding="utf-8")
    shutil.copyfile(HERE/"render_pdf.py",bundle/"render_pdf.py")
    pdf_path=None
    if build_pdf:
        pdf_path=bundle/"wrongbook.pdf"
        render_pdf.render_manifest(bundle,pdf_path)
    # zip after PDF is written (and excludes itself)
    zip_path=bundle/f"{export_id}.zip"
    with zipfile.ZipFile(zip_path,"w",zipfile.ZIP_DEFLATED,compresslevel=6) as zf:
        for f in sorted(bundle.rglob("*")):
            if f.is_file() and f != zip_path and not f.name.endswith(".zip.tmp"):
                zf.write(f, f.relative_to(bundle).as_posix())
    rel_dir=f"_wrongbook/exports/{export_id}"
    result={"ok":True,"exportId":export_id,"title":title,"layout":layout,"total":len(manifest_items),"bySubject":dict(by_subj),
            "withAnswer":with_answer,"missingAnswer":missing_answer,"folder":str(bundle),
            "manifest_url":"/"+quote(rel_dir+"/manifest.json",safe="/"),
            "zip_url":"/"+quote(rel_dir+f"/{export_id}.zip",safe="/"),
            "pdf_url":("/"+quote(rel_dir+"/wrongbook.pdf",safe="/")) if pdf_path else None,
            "pdf_bytes":pdf_path.stat().st_size if pdf_path else None,
            "zip_bytes":zip_path.stat().st_size,
            "pdf_pages_hint":"已生成，可直接使用。",
            "readme":str(bundle/"README_FOR_AGENT.md")}
    return result

def render_pdf_ext(path: Path):
    with open(path,"rb") as f: head=f.read(16)
    if head[:4]==b"RIFF" and head[8:12]==b"WEBP": return ".webp"
    if head[:8]==b"\x89PNG\r\n\x1a\n": return ".png"
    if head[:3]==b"\xff\xd8\xff": return ".jpg"
    return path.suffix.lower() or ".bin"

def image_meta_relative(bundle, path, kind=None):
    rel=path.relative_to(bundle).as_posix()
    return image_meta(path,rel,kind)

class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".webp":"image/webp", ".js":"application/javascript; charset=utf-8",
                      ".json":"application/json; charset=utf-8", ".md":"text/markdown; charset=utf-8", ".pdf":"application/pdf"}
    def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
    def origin_allowed(self):
        origin = self.headers.get("Origin")
        if origin is None: return True
        return origin in (f"http://{HOST}:{PORT}", f"http://localhost:{PORT}")
    def end_headers(self):
        self.send_header("Vary","Origin")
        if self.origin_allowed():
            self.send_header("Access-Control-Allow-Origin",self.headers.get("Origin") or f"http://{HOST}:{PORT}")
            self.send_header("Access-Control-Allow-Headers","Content-Type")
            self.send_header("Access-Control-Allow-Methods","GET,POST,OPTIONS")
        # The data is local; avoid stale HTML/JS across updates without disabling image use.
        if self.path.startswith("/api/") or self.path.endswith((".html","/")): self.send_header("Cache-Control","no-store")
        super().end_headers()
    def do_OPTIONS(self):
        if not self.origin_allowed(): return self.send_json({"ok":False,"error":"forbidden origin"},403)
        self.send_response(204); self.end_headers()
    def send_json(self,obj,status=200):
        body=json.dumps(obj,ensure_ascii=False).encode("utf-8")
        self.send_response(status); self.send_header("Content-Type","application/json; charset=utf-8"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def read_json(self):
        try: n=int(self.headers.get("Content-Length","0"))
        except Exception: n=0
        if n<=0 or n>8*1024*1024: raise ValueError("invalid request body")
        return json.loads(self.rfile.read(n).decode("utf-8"))
    def do_GET(self):
        path=urlparse(self.path).path
        low=unquote(path).lower()
        if low == "/.git" or low.startswith("/.git/") or "/.git/" in low:
            return self.send_json({"ok":False,"error":"not found"},404)
        try:
            if path=="/api/health": return self.send_json({"ok":True,"app":"ib-wrongbook","port":PORT,"time":now_utc()})
            if path=="/api/wrongbook":
                with LOCK: st=load_store()
                return self.send_json({"ok":True,"items":st["items"],"counts":counts_by_subject(st["items"]),"total":len(st["items"]),"updatedAt":st.get("updatedAt")})
            if path=="/api/wrongbook/export-root":
                return self.send_json({"ok":True,"path":str(EXPORT_ROOT)})
            return super().do_GET()
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as exc:
            traceback.print_exc(); return self.send_json({"ok":False,"error":str(exc)},500)
    def do_POST(self):
        if not self.origin_allowed(): return self.send_json({"ok":False,"error":"forbidden origin"},403)
        path=urlparse(self.path).path
        try:
            data=self.read_json()
            if path=="/api/wrongbook/toggle":
                subject=str(data.get("subject") or ""); qid=str(data.get("id") or "")
                if subject not in SUBJECT_ORDER: raise ValueError("unknown subject")
                # Validate against the catalog cheaply (loaded lazily and cached).
                cat=load_catalog(subject)
                if not any(x["id"]==qid for x in cat["items"]): raise ValueError("unknown question")
                with LOCK:
                    st=load_store(); items=st["items"]; found=next((i for i,x in enumerate(items) if x["subject"]==subject and x["id"]==qid),None)
                    if found is None:
                        items.append({"subject":subject,"id":qid,"addedAt":now_utc()}); active=True
                    else:
                        items.pop(found); active=False
                    save_store(st)
                return self.send_json({"ok":True,"active":active,"total":len(st["items"]),"counts":counts_by_subject(st["items"])})
            if path=="/api/wrongbook/remove":
                subject=str(data.get("subject") or ""); qid=str(data.get("id") or "")
                with LOCK:
                    st=load_store(); before=len(st["items"]); st["items"]=[x for x in st["items"] if not (x["subject"]==subject and x["id"]==qid)]; save_store(st)
                return self.send_json({"ok":True,"removed":before-len(st["items"]),"total":len(st["items"]),"counts":counts_by_subject(st["items"])})
            if path=="/api/wrongbook/clear":
                if data.get("confirm") is not True: raise ValueError("confirmation required")
                with LOCK:
                    st={"version":1,"updatedAt":now_utc(),"items":[]}; save_store(st)
                return self.send_json({"ok":True,"total":0,"counts":{}})
            if path=="/api/export":
                with LOCK: res=do_export(data)
                return self.send_json(res)
            return self.send_json({"ok":False,"error":"not found"},404)
        except ValueError as exc:
            return self.send_json({"ok":False,"error":str(exc)},400)
        except (BrokenPipeError,ConnectionResetError):
            return
        except Exception as exc:
            traceback.print_exc(); return self.send_json({"ok":False,"error":str(exc)},500)
    def log_message(self, fmt, *args):
        print("[%s] %s" % (datetime.datetime.now().strftime("%H:%M:%S"), fmt % args), flush=True)

def main():
    if not STORE.exists(): save_store({"version":1,"items":[]})
    try:
        server=ThreadingHTTPServer((HOST,PORT),Handler)
        server.daemon_threads=True
    except OSError as exc:
        try:
            with urlopen(f"http://{HOST}:{PORT}/api/health",timeout=1.2) as r:
                health=json.loads(r.read().decode("utf-8"))
                if health.get("app")=="ib-wrongbook": print("IB wrongbook server already running"); return
        except Exception: pass
        raise
    print(f"IB question bank + wrongbook server: http://{HOST}:{PORT}/",flush=True)
    print(f"Wrongbook store: {STORE}",flush=True)
    print(f"Exports: {EXPORT_ROOT}",flush=True)
    server.serve_forever()

if __name__=="__main__":
    main()
