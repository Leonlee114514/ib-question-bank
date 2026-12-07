"""Field extraction for both HTML (parsel/CSS) and JSON (dotted path) modes.

A profile declares, per logical field, either:
  - a CSS selector string (html mode), or
  - a dotted path into the JSON document (json mode),
optionally overriding the default extraction rule.

HTML_FIELD_DEFAULTS centralizes the per-field convention so a new site's
profile only needs to list selectors, not extraction mechanics.
"""
from __future__ import annotations

import re
from typing import Any

from .normalizers import clean_text

# Logical field -> how to turn matched nodes into a value.
#   extract: "text" (descendant text) | "html" (raw markup) | "attr" | "raw"
#   multi:   True -> list[str]; False -> single str
HTML_FIELD_DEFAULTS: dict[str, dict[str, Any]] = {
    "stem":         {"extract": "text", "multi": False},
    "stem_html":    {"extract": "html", "multi": False},
    "options":      {"extract": "text", "multi": True},
    "answer":       {"extract": "text", "multi": False},
    "explanation":  {"extract": "text", "multi": False},
    "subject":      {"extract": "text", "multi": False},
    "source_id":    {"extract": "attr", "attr": "data-qid", "multi": False},
    "images":       {"extract": "attr", "attr": "src", "multi": True},
    "tags":         {"extract": "text", "multi": True},
}

_JSON_LIST_FIELDS = {"options", "images", "tags"}


def dig(obj: Any, path: str) -> Any:
    """Follow a dotted path; list indices are numeric segments.

    data.items.0.stem -> obj["data"]["items"][0]["stem"]
    Missing keys / bad indices return None instead of raising.
    """
    cur = obj
    for part in str(path).split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, (list, tuple)):
            try:
                cur = cur[int(part)]
            except (ValueError, IndexError):
                return None
        else:
            return None
    return cur


def _node_text(node) -> str:
    return clean_text(" ".join(node.xpath(".//text()").getall()))


def _spec(field: str, declared: Any) -> dict[str, Any]:
    """Merge a profile's per-field declaration with the default rule."""
    base = dict(HTML_FIELD_DEFAULTS.get(field, {"extract": "text", "multi": False}))
    if isinstance(declared, dict):
        base.update(declared)
        sel = declared.get("sel", "")
    else:
        sel = declared
    base["sel"] = sel
    return base


def extract_html(selector, mapping: dict[str, Any]) -> dict[str, Any]:
    """Apply an HTML profile's `detail` mapping against a parsel Selector."""
    out: dict[str, Any] = {}
    for field, declared in mapping.items():
        sp = _spec(field, declared)
        sel, mode = sp["sel"], sp["extract"]
        if not sel:
            out[field] = [] if sp["multi"] else ""
            continue
        nodes = selector.css(sel)
        if mode == "html":
            val = nodes.get() or "" if not sp["multi"] else [n.get() for n in nodes]
        elif mode == "attr":
            attr = sp.get("attr", "src")
            vals = [n.attrib.get(attr, "") for n in nodes]
            vals = [v for v in vals if v]
            val = vals if sp["multi"] else (vals[0] if vals else "")
        elif mode == "raw":
            val = nodes.getall() if sp["multi"] else (nodes.get() or "")
        else:  # text
            vals = [_node_text(n) for n in nodes]
            vals = [v for v in vals if v]
            val = vals if sp["multi"] else " ".join(vals)
        out[field] = val
    return out


def extract_json(doc: Any, mapping: dict[str, Any]) -> dict[str, Any]:
    """Apply a JSON profile's `detail` mapping (dotted paths) to one record."""
    out: dict[str, Any] = {}
    for field, path in mapping.items():
        val = dig(doc, path if isinstance(path, str) else path.get("path", ""))
        if field in _JSON_LIST_FIELDS:
            if val is None:
                val = []
            elif not isinstance(val, (list, tuple)):
                val = [val]
            out[field] = [clean_text(v) for v in val]
        else:
            out[field] = clean_text(val)
    return out


def iter_json_records(doc: Any, items_path: str) -> list[Any]:
    """Return the list of question records from a list-style JSON response."""
    if items_path in ("", None, "$"):
        records = doc
    else:
        records = dig(doc, items_path)
    if records is None:
        return []
    if isinstance(records, dict):
        return [records]
    if isinstance(records, (list, tuple)):
        return list(records)
    return [records]


def render(template: str, record: Any, base_url: str = "") -> str:
    """Expand {dotted.path} tokens in a detail URL template from a JSON record."""
    def repl(m: "re.Match[str]") -> str:
        val = dig(record, m.group(1))
        return "" if val is None else str(val)
    return re.sub(r"\{([^}]+)\}", repl, template)
