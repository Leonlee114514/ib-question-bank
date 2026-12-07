"""Offline question-bank fixture server (stdlib only).

Serves a realistic static site + a JSON API, including intentional duplicates
across pages so the SQLite ledger's de-dup is exercised end-to-end.

    python fixtures/site/server.py 8123
    -> http://127.0.0.1:8123/list?page=1   (HTML)
    -> http://127.0.0.1:8123/q/1          (HTML detail)
    -> http://127.0.0.1:8123/api/questions?page=1  (JSON list)
    -> http://127.0.0.1:8123/api/q/1      (JSON detail)
"""
from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

QUESTIONS = [
    {"id": 1, "subject": "计算机网络", "stem": "在 TCP/IP 模型中，负责端到端可靠传输的是哪一层？",
     "options": ["网络层", "传输层", "数据链路层", "应用层"], "answer": "B",
     "explanation": "TCP 位于传输层，提供面向连接的可靠字节流服务。",
     "img": "/img/q1.png"},
    {"id": 2, "subject": "计算机网络", "stem": "下列协议中，属于应用层协议的是（多选）？",
     "options": ["HTTP", "TCP", "DNS", "IP"], "answer": "AC",
     "explanation": "HTTP 与 DNS 是应用层；TCP 传输层，IP 网络层。",
     "img": ""},
    {"id": 3, "subject": "数据结构", "stem": "判断：二叉搜索树的中序遍历序列一定是有序的。",
     "options": ["正确", "错误"], "answer": "对",
     "explanation": "中序遍历 BST 得到递增序列。", "img": ""},
    {"id": 4, "subject": "数据结构", "stem": "栈的特点是 ____（后进先出 / 先进先出）。",
     "options": [], "answer": "后进先出",
     "explanation": "LIFO。", "img": ""},
    {"id": 5, "subject": "操作系统", "stem": "简述进程与线程的主要区别。",
     "options": [], "answer": "进程是资源分配单位，线程是 CPU 调度单位",
     "explanation": "线程共享所属进程的地址空间。", "img": "/img/q5.png"},
]

# Page 3 repeats q1 and q2 with different whitespace/punctuation -> must dedup to same qid.
PAGE_IDS = {1: [1, 2], 2: [3, 4, 5], 3: [1, 2, 3]}
MAX_PAGE = 3


def _esc(s: str) -> str:
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def html_list(page: int, base: str) -> str:
    ids = PAGE_IDS.get(page, [])
    # v=page makes repeated questions on later pages arrive via DISTINCT URLs,
    # so Scrapy's request dupefilter cannot hide them and the qid ledger must dedup.
    items = "".join(
        f'<li><a class="q-link" href="{base}/q/{i}?v={page}">第 {i} 题</a></li>' for i in ids
    )
    nxt = f'<a class="next" href="{base}/list?page={page+1}">下一页</a>' if page < MAX_PAGE else ""
    return (f"<!doctype html><html><head><meta charset=utf-8><title>题库 第{page}页</title></head>"
            f"<body><div class=breadcrumb><span class=current>计算机基础</span></div>"
            f"<ul class=question-list>{items}</ul>{nxt}</body></html>")


def html_detail(q: dict, base: str, variant: int = 0) -> str:
    # variant>0 renders the same question with different whitespace/punctuation
    stem = q["stem"]
    if variant:
        stem = stem.replace("？", "?").replace("（", "(").replace("）", ")")
        stem = "  " + stem.replace("，", " , ") + "  "
    opts = "".join(f"<li>{_esc(o)}</li>" for o in q["options"])
    img = f'<img class="q-pic" src="{base}{q["img"]}">' if q["img"] else ""
    return (f'<!doctype html><html><head><meta charset=utf-8><title>题 {q["id"]}</title></head>'
            f'<body><div class=breadcrumb><span class=current>{_esc(q["subject"])}</span></div>'
            f'<div class=q-stem data-qid="{q["id"]}">{_esc(stem)}{img}</div>'
            f'<ul class=q-options>{opts}</ul>'
            f'<p class=q-answer>答案：{_esc(q["answer"])}</p>'
            f'<div class=q-analysis>{_esc(q["explanation"])}</div></body></html>')


def json_list(page: int) -> dict:
    ids = PAGE_IDS.get(page, [])
    return {
        "code": 0,
        "data": {
            "page": page,
            "has_more": page < MAX_PAGE,
            "items": [
                {"id": i, "pg": page, "sk": f"sk-{i}",
                 "title": QUESTIONS[i-1]["stem"][:8]}
                for i in ids
            ],
        },
    }


def json_detail(q: dict, variant: int = 0) -> dict:
    stem = q["stem"]
    if variant:
        stem = stem.replace("？", "?").replace("（", "(").replace("）", ")")
        stem = "  " + stem.replace("，", " , ") + "  "
    return {
        "code": 0,
        "data": {
            "id": q["id"],
            "q": {
                "stem": stem,
                "options": q["options"],
                "answer": q["answer"],
                "explanation": q["explanation"],
                "subject": q["subject"],
                "images": [q["img"]] if q["img"] else [],
            },
        },
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep test output clean
        pass

    def _send(self, body: str, ctype: str, status: int = 200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        u = urlparse(self.path)
        qs = parse_qs(u.query)
        base = f"http://{self.headers.get('Host', '127.0.0.1:8123')}"
        page = int(qs.get("page", ["1"])[0])

        if u.path == "/list":
            return self._send(html_list(page, base), "text/html; charset=utf-8")
        m = re.match(r"^/q/(\d+)$", u.path)
        if m:
            qid = int(m.group(1))
            if not (1 <= qid <= len(QUESTIONS)):
                return self._send("not found", "text/plain", 404)
            variant = 1 if int(qs.get("v", ["1"])[0]) >= 3 else 0
            return self._send(html_detail(QUESTIONS[qid-1], base, variant),
                              "text/html; charset=utf-8")
        if u.path == "/api/questions":
            return self._send(json.dumps(json_list(page), ensure_ascii=False),
                              "application/json; charset=utf-8")
        m = re.match(r"^/api/q/(\d+)$", u.path)
        if m:
            qid = int(m.group(1))
            if not (1 <= qid <= len(QUESTIONS)):
                return self._send("{}", "application/json", 404)
            variant = 1 if int(qs.get("v", ["1"])[0]) >= 3 else 0
            return self._send(
                json.dumps(json_detail(QUESTIONS[qid-1], variant), ensure_ascii=False),
                "application/json; charset=utf-8")
        if u.path.startswith("/img/"):
            # 1x1 transparent PNG, so ImagesPipeline / URL checks have a real asset
            png = bytes.fromhex(
                "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                "1f15c4890000000d49444154789c6360000002000100ffff0300000600"
                "0557bfabd40000000049454e44ae426082")
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(png)))
            self.end_headers()
            self.wfile.write(png)
            return
        self._send("not found", "text/plain", 404)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8123
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"[fixture] serving on http://127.0.0.1:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
