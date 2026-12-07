"""Pure-Python field normalizers. No Scrapy imports so unit tests run in seconds.

These functions encode the two things that make a *large* question bank crawl
work: stable cross-page de-duplication and predictable field shapes.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

# Punctuation that varies between the same question rendered on different pages
# (full-width vs half-width, smart quotes, list markers, LaTeX-ish dashes).
_STRIP_PUNCT_RE = re.compile(
    r"[，,。.；;：:！!？?（）()\[\]【】{}<>“”\"'‘’、·\-—_~～/\\|]"
)
_WS_RE = re.compile(r"\s+")
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def clean_text(value: Any) -> str:
    """Collapse any scalar / None into a single-line stripped string."""
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        value = " ".join(clean_text(v) for v in value)
    elif isinstance(value, dict):
        value = " ".join(clean_text(v) for v in value.values())
    elif not isinstance(value, str):
        value = str(value)
    return _WS_RE.sub(" ", value).strip()


def norm(value: Any) -> str:
    """NFKC + whitespace + punctuation folding, used ONLY for dedup hashing.

    Keeps CJK/letters/digits so that two genuinely different questions never
    collide, while '第 1 题' and '第1题' / 'A．' and 'A.' fold to one key.
    """
    s = unicodedata.normalize("NFKC", clean_text(value))
    s = _WS_RE.sub("", s)
    return _STRIP_PUNCT_RE.sub("", s)


def make_qid(stem: Any, options: Any = None, source: str = "") -> str:
    """20-hex-char stable id. Options participate so '同题干不同选项' stay distinct."""
    payload = norm(stem) + "|" + norm(options) + "|" + clean_text(source)
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:20]


def normalize_options(raw: Any) -> list[str]:
    """Accept list[str] | list[dict] | dict[A..] | str -> ['A. ...', ...]."""
    if raw is None:
        return []
    if isinstance(raw, str):
        parts = [p for p in re.split(r"[\n;；]", raw) if p.strip()]
        return _label([clean_text(p) for p in parts])
    if isinstance(raw, dict):
        # {"A": "甲", "B": "乙"} or {"key": "A", "value": "甲"} shaped lists
        items = []
        for k in sorted(raw.keys()):
            items.append((str(k), clean_text(raw[k])))
        return _label_from_pairs(items) if items else []
    if isinstance(raw, (list, tuple)):
        out: list[tuple[str, str]] = []
        for entry in raw:
            if isinstance(entry, dict):
                key = clean_text(entry.get("key") or entry.get("label") or entry.get("option") or "")
                val = clean_text(entry.get("value") or entry.get("text") or entry.get("content") or "")
                out.append((key, val))
            else:
                out.append(("", clean_text(entry)))
        return _label_from_pairs(out) if any(k for k, _ in out) else _label([v for _, v in out])
    return _label([clean_text(raw)])


def _label(values: list[str]) -> list[str]:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    return [f"{letters[i]}. {v}" if i < 26 else f"{i+1}. {v}"
            for i, v in enumerate(values) if v]


def _label_from_pairs(pairs: list[tuple[str, str]]) -> list[str]:
    out = []
    for key, val in pairs:
        if not val:
            continue
        out.append(f"{key}. {val}" if key and not val.startswith(key + ".") else val)
    return out


_JUDGE_STEM_RE = re.compile(r"(判断|对错|正确与否|正误|true or false)", re.I)
_JUDGE_VALUES = {"对", "错", "正确", "错误", "是", "否", "TRUE", "FALSE", "T", "F"}


def _strip_option_label(option: str) -> str:
    """'A. 正确' -> '正确', so judge detection reads the option's meaning."""
    return clean_text(re.sub(r"^[A-Z0-9]+\s*[.、．:：]?\s*", "", clean_text(option)))


def detect_qtype(stem: str, options: list[str], answer: str = "") -> str:
    """single | multiple | judge | blank | essay.

    Judge questions are recognized from the STEM *or* from option content
    (a real bank often writes '1+1=2' with options ['A. 对','B. 错']).
    """
    s = clean_text(stem)
    a = clean_text(answer).upper()
    if not options:
        if "____" in s or "（  ）" in s or "___" in s:
            return "blank"
        if re.search(r"(论述|简答|试述|作文|why|explain)", s, re.I):
            return "essay"
        if _JUDGE_STEM_RE.search(s):
            return "judge"
        return "essay"

    vals = [_strip_option_label(o).upper() for o in options]
    is_judge_opts = (
        len(vals) <= 2
        and all(v in _JUDGE_VALUES for v in vals if v)
        and any(vals)
    )
    if is_judge_opts or (_JUDGE_STEM_RE.search(s) and len(options) <= 2):
        return "judge"

    letters = re.findall(r"[A-Z]", a)
    if len(set(letters)) > 1 and all(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" for c in letters):
        return "multiple"
    if re.search(r"(多选|不定项|至少有两个|select all)", s, re.I):
        return "multiple"
    return "single"


def normalize_answer(raw: Any, options: list[str]) -> str:
    """Fold '答案：ABD' / ['A','B'] / '对' into a canonical string."""
    if isinstance(raw, (list, tuple)):
        raw = "".join(clean_text(x) for x in raw)
    s = clean_text(raw)
    s = re.sub(r"^(答案|正确答案|参考答案)\s*[:：]?\s*", "", s)
    letters = "".join(sorted(set(re.findall(r"\b[A-Z]\b", s.upper()))))
    if letters:
        return letters
    for word in ("正确", "对", "TRUE", "T", "YES"):
        if s.upper() == word.upper():
            return "对"
    for word in ("错误", "错", "FALSE", "F", "NO"):
        if s.upper() == word.upper():
            return "错"
    return s


def html_to_text(fragment: str) -> str:
    """Cheap tag-strip for stem text; preserves <img alt> markers."""
    if not fragment:
        return ""
    fragment = re.sub(
        r"<img[^>]*\balt=[\"']([^\"']*)[\"'][^>]*>", r" [IMG:\1] ", fragment, flags=re.I
    )
    fragment = re.sub(r"<img[^>]*>", " [IMG] ", fragment, flags=re.I)
    fragment = re.sub(r"<br\s*/?>|</p>|</div>|</li>", " ", fragment, flags=re.I)
    return clean_text(_HTML_TAG_RE.sub(" ", fragment))
