"""Fast red/green loop for install + pure-python core, no Scrapy runtime needed.

Run:  .venv/Scripts/python.exe scripts/verify_core.py
Exit 0 = all green. Any failure prints the exact assertion line.
"""
from __future__ import annotations

import importlib
import sys
from pathlib import Path

# scripts/ is sys.path[0] when invoked as `python scripts/verify_core.py`;
# the qbank package lives at the project root, so add it explicitly.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

FAILS: list[str] = []


def check(label: str, fn):
    try:
        fn()
        print(f"  OK   {label}")
    except Exception as exc:  # noqa: BLE001
        FAILS.append(f"{label}: {type(exc).__name__}: {exc}")
        print(f"  FAIL {label}: {type(exc).__name__}: {exc}")


def versions():
    import scrapy, cryptography, lxml, parsel
    assert scrapy.__version__ == "2.20.0", scrapy.__version__
    assert cryptography.__version__ == "46.0.3", cryptography.__version__
    assert lxml.__version__ == "6.1.3", lxml.__version__
    assert parsel.__version__ == "1.12.1", parsel.__version__


def optional():
    for name in ("selectolax", "playwright", "scrapy_playwright", "scrapling"):
        importlib.import_module(name)


def norm_dedup():
    from qbank.normalizers import norm, make_qid, clean_text
    assert clean_text("  a \n  b  ") == "a b"
    assert norm("第 1 题：A．甲") == norm("第1题A.甲"), (norm("第 1 题：A．甲"), norm("第1题A.甲"))
    assert make_qid("同一题干", ["A. 甲", "B. 乙"], "site") == \
           make_qid("同 一 题 干 ", ["A．甲", "B．乙"], "site")
    assert make_qid("题干", ["A. 甲"], "site") != make_qid("题干", ["A. 丙"], "site")


def options():
    from qbank.normalizers import normalize_options
    assert normalize_options(["甲", "乙"]) == ["A. 甲", "B. 乙"]
    assert normalize_options({"A": "甲", "B": "乙"}) == ["A. 甲", "B. 乙"]
    assert normalize_options([{"key": "A", "value": "甲"}]) == ["A. 甲"]
    assert normalize_options("甲\n乙") == ["A. 甲", "B. 乙"]


def qtype_answer():
    from qbank.normalizers import detect_qtype, normalize_answer
    assert detect_qtype("下列说法正确的是", ["A. 甲", "B. 乙"], "AB") == "multiple"
    assert detect_qtype("1+1=2", ["A. 对", "B. 错"], "A") == "judge"
    assert detect_qtype("填空 ____ 是 2", [], "") == "blank"
    assert normalize_answer("答案：ABD", []) == "ABD"
    assert normalize_answer(["A", "B"], []) == "AB"
    assert normalize_answer("正确", []) == "对"


def extract_json():
    from qbank.extract import dig, extract_json, iter_json_records, render
    doc = {"data": {"items": [{"id": 7, "q": {"stem": "题"}}]}}
    assert dig(doc, "data.items.0.q.stem") == "题"
    assert dig(doc, "data.items.9.q.stem") is None
    assert iter_json_records(doc, "data.items")[0]["id"] == 7
    assert extract_json(doc["data"]["items"][0], {"stem": "q.stem", "source_id": "id"}) == \
        {"stem": "题", "source_id": "7"}
    assert render("/api/q/{id}?s={q.stem}", doc["data"]["items"][0]) == "/api/q/7?s=题"


def extract_html():
    from parsel import Selector
    from qbank.extract import extract_html
    html = ('<div class="q"><div class="stem">1+1=<b>2</b></div>'
            '<ul class="opts"><li>甲</li><li>乙</li></ul>'
            '<p class="ans">答案：A</p><img class="pic" src="/f.png"></div>')
    m = {
        "stem": ".stem", "options": ".opts li", "answer": ".ans",
        "images": {"sel": ".pic", "extract": "attr", "attr": "src", "multi": True},
    }
    out = extract_html(Selector(html), m)
    assert out["stem"] == "1+1= 2", out
    assert out["options"] == ["甲", "乙"], out
    assert out["answer"] == "答案：A", out
    assert out["images"] == ["/f.png"], out


def profile_validate():
    from qbank.profiles import validate, ProfileError, list_profiles
    validate({"name": "x", "source": "x", "mode": "html",
              "start_urls": ["http://a"], "list": {"links": {"sel": "a"}},
              "detail": {"stem": ".s"}})
    try:
        validate({"name": "x", "source": "x", "mode": "wat", "start_urls": ["http://a"]})
    except ProfileError:
        pass
    else:
        raise AssertionError("bad mode must raise")
    assert "demo_html" in list_profiles()
    assert "demo_json" in list_profiles()


def ledger_idempotent():
    # SQLite's in-memory DB needs no temp files at all, so this check also runs
    # when the skill snapshot lives in a read-only directory (~/.dsh/skills/).
    from qbank.items import QuestionItem
    from qbank.pipelines import NormalizePipeline, LedgerPipeline

    norm = NormalizePipeline()
    led = LedgerPipeline(":memory:")
    led.open_spider(None)
    for _ in range(3):
        it = QuestionItem(stem="同一道题", options=["甲", "乙"], answer="答案：A",
                          source="demo", source_url="http://a/1")
        led.process_item(norm.process_item(it, None), None)
    n = led.conn.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    led.close_spider(None)
    assert n == 1, f"expected 1 row after 3 identical writes, got {n}"


if __name__ == "__main__":
    print("=== qbank core verification ===")
    for label, fn in [
        ("versions (scrapy 2.20 / cryptography 46.0.3 / lxml 6.1.3)", versions),
        ("optional deps import", optional),
        ("normalize + qid dedup", norm_dedup),
        ("options normalization", options),
        ("qtype + answer normalization", qtype_answer),
        ("json extraction", extract_json),
        ("html extraction (parsel)", extract_html),
        ("profile validation", profile_validate),
        ("SQLite ledger idempotency", ledger_idempotent),
    ]:
        check(label, fn)
    print(f"=== {len(FAILS)} failure(s) ===")
    for f in FAILS:
        print(" -", f)
    sys.exit(1 if FAILS else 0)
