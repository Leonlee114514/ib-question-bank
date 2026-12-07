"""One data-driven spider for every question-bank site.

The spider reads a profile (see qbank/profiles.py) and does NOT contain any
site-specific CSS. Modes:

  html  : list page -> links -> detail page -> CSS selectors
  json  : list API  -> records (dotted paths), optionally follow a detail_url
          template built from each record, then JSON selectors on the detail

Both modes emit the same QuestionItem; normalization + SQLite dedup happen in
pipelines.py. `JOBDIR` (see README) gives request-level resume for free.
"""
from __future__ import annotations

import json
import os
from typing import Any, Iterable
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse

import scrapy
from scrapy.http import Request, Response

from ..extract import (
    dig,
    extract_html,
    extract_json,
    iter_json_records,
    render,
)
from ..items import QuestionItem
from ..profiles import (
    hosts_from_urls,
    load_profile,
)


class BankSpider(scrapy.Spider):
    name = "bank"

    # ------------------------------------------------------------------ NOTE
    # Scrapy 2.20 calls the CLASS method `spidercls.update_settings(settings)`
    # in crawler.py:155, i.e. BEFORE `from_crawler()` instantiates the spider.
    # Assigning `self.custom_settings` in __init__ is therefore too late and
    # silently does nothing (that was the E2E bug: FEEDS/QBANK_DB/robots all
    # kept their global values). Profile settings must be injected through the
    # classmethod below, at priority "spider" (30) so `-s NAME=...` (40) wins.
    #
    # CLI: scrapy crawl bank -s QBANK_PROFILE=demo_html -a max_pages=3
    #      -s QBANK_BASE_URL=http://127.0.0.1:8123
    #      -a base_url=http://127.0.0.1:PORT (same thing, per-run override)
    # ------------------------------------------------------------------------
    _profile: dict = {}
    _profile_name: str = ""
    _base_url: str = ""

    @classmethod
    def update_settings(cls, settings) -> None:
        super().update_settings(settings)
        name = settings.get("QBANK_PROFILE") or "demo_html"
        prof = load_profile(name)
        # Hand the resolved profile to __init__ (settings are not reachable
        # from self until _set_crawler() runs, AFTER __init__).
        cls._profile = prof
        cls._profile_name = name
        cls._base_url = settings.get("QBANK_BASE_URL") or ""

        ov = dict(prof.get("settings") or {})
        if prof.get("playwright"):
            ov["DOWNLOAD_HANDLERS"] = {
                "http": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
                "https": "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler",
            }
            ov.setdefault("PLAYWRIGHT_BROWSER_TYPE", "chromium")
        # Never let a profile silently disable the normalization + ledger.
        ov.setdefault("ITEM_PIPELINES", {
            "qbank.pipelines.NormalizePipeline": 300,
            "qbank.pipelines.LedgerPipeline": 400,
        })
        # Isolate each profile's artifacts. FEEDS is REPLACED (not merged), so
        # the global data/questions.jsonl is no longer written as well.
        ov.setdefault("QBANK_DB", f"data/{name}.db")
        ov.setdefault("FEEDS", {
            f"data/{name}.jsonl": {
                "format": "jsonlines", "encoding": "utf8",
                "store_empty": False, "mode": "overwrite",
            },
        })
        settings.setdict(ov, priority="spider")

    def __init__(self, profile: str | None = None, max_pages: str | None = None,
                 start_page: str | None = None, base_url: str | None = None,
                 *args, **kwargs):
        super().__init__(*args, **kwargs)
        p = self._profile
        self.profile = p
        self.profile_name = self._profile_name
        if profile and profile != self._profile_name:
            self.logger.warning(
                "[qbank] -a profile=%s ignored: settings were resolved before "
                "the spider was constructed. Use -s QBANK_PROFILE=%s instead.",
                profile, profile,
            )

        self.mode = p["mode"]
        self.list_cfg = p.get("list") or {}
        self.detail_map = p.get("detail") or {}
        self.paging = p.get("paging") or {}

        self.start_urls = list(p.get("start_urls") or [])
        self.base_url = base_url or self._base_url
        if self.base_url:
            b = urlparse(self.base_url)
            self.start_urls = [
                urlunparse(urlparse(u)._replace(scheme=b.scheme, netloc=b.netloc))
                for u in self.start_urls
            ]
        self.allowed_domains = list(p.get("allowed_domains") or hosts_from_urls(self.start_urls))

        self._start_page = int(start_page) if start_page else None
        if self._start_page is not None:
            self.paging = dict(self.paging)
            self.paging["start"] = self._start_page
        self._max_pages = int(max_pages) if max_pages else None

        self.logger.info("[qbank] profile=%s mode=%s pages_cap=%s",
                         self.profile_name, self.mode, self._max_pages)

    # ---------------------------------------------------------------- start
    def start_requests(self) -> Iterable[Request]:
        # `param` paging generates every page up front (deterministic, JOBDIR-safe).
        # `lazy: true` emits only start_urls and follows has_more_path instead.
        if self.paging.get("param") and not self.paging.get("lazy"):
            for url in self._paged_urls():
                yield self._request(url, self.parse, page_kind="list")
        else:
            for url in self.start_urls:
                yield self._request(url, self.parse, page_kind="list")

    def _paged_urls(self) -> list[str]:
        pg = self.paging
        start = int(pg.get("start", 1))
        mx = int(pg.get("max", 1))
        if self._max_pages is not None:
            mx = min(mx, start + self._max_pages - 1)
        step = int(pg.get("step", 1))
        param = pg["param"]
        out = []
        for n in range(start, mx + 1, step):
            parts = urlparse(self.start_urls[0])
            q = dict(parse_qsl(parts.query, keep_blank_values=True))
            q[param] = str(n)
            out.append(urlunparse(parts._replace(query=urlencode(q))))
        return out

    def _request(self, url: str, callback, **meta) -> Request:
        if self.profile.get("playwright"):
            meta["playwright"] = True
            meta["playwright_include_page"] = False
        headers = self.profile.get("headers") or {}
        cookies = self.profile.get("cookies") or {}
        return Request(url, callback=callback, meta=meta,
                       headers=headers, cookies=cookies, dont_filter=False)

    # ---------------------------------------------------------------- list
    def parse(self, response: Response, **kwargs):
        if self.mode == "html":
            yield from self._parse_html_list(response)
        else:
            yield from self._parse_json_list(response)

    def _parse_html_list(self, response: Response):
        links_cfg = self.list_cfg.get("links") or {}
        sel = links_cfg.get("sel", "")
        detail_sel = links_cfg.get("detail_sel") or sel
        hrefs = response.css(detail_sel).getall() if "::attr" in detail_sel else \
            [h.attrib.get("href", "") for h in response.css(sel)]
        for href in hrefs:
            if not href:
                continue
            yield self._request(response.urljoin(href), self.parse_detail,
                                page_kind="detail")

        nxt_sel = (self.list_cfg.get("next") or {}).get("sel")
        if nxt_sel and self._max_pages is None:
            nxt = response.css(nxt_sel).get()
            if nxt:
                yield self._request(response.urljoin(nxt), self.parse, page_kind="list")

        # Optional: items are fully rendered on the list page (no detail request).
        if self.list_cfg.get("inline") and self.list_cfg.get("item_sel"):
            for node in response.css(self.list_cfg["item_sel"]):
                yield self._item_from_fields(
                    extract_html(node, self.list_cfg.get("fields") or {}),
                    response.url,
                    response,
                )

    def _parse_json_list(self, response: Response):
        try:
            doc = json.loads(response.text)
        except (ValueError, TypeError) as exc:
            self.logger.error("[qbank] bad JSON at %s: %s", response.url, exc)
            return

        records = iter_json_records(doc, self.list_cfg.get("items_path", ""))
        self.logger.info("[qbank] %s -> %d records", response.url, len(records))
        for rec in records:
            detail_url_tpl = self.list_cfg.get("detail_url")
            if detail_url_tpl:
                url = render(detail_url_tpl, rec, response.url)
                if url:
                    yield self._request(response.urljoin(url), self.parse_json_detail,
                                        page_kind="detail", rec_meta=rec)
            else:
                fields = self.list_cfg.get("fields") or self.detail_map
                yield self._item_from_fields(extract_json(rec, fields), response.url,
                                             response, rec)

        # Optional JSON-side paging via response field (e.g. "has_more": true).
        # Used by the `lazy` mode: page N+1 is only requested once page N's
        # has_more flag is observed, which makes the loop naturally terminating
        # on real sites whose page count is unknown up front.
        has_more_path = self.paging.get("has_more_path")
        if self.paging.get("param") and has_more_path and dig(doc, has_more_path):
            parts = urlparse(response.url)
            q = dict(parse_qsl(parts.query, keep_blank_values=True))
            cur = int(q.get(self.paging["param"], self.paging.get("start", 1)))
            step = int(self.paging.get("step", 1))
            mx = self._computed_max()
            if cur + step <= mx:
                q[self.paging["param"]] = str(cur + step)
                yield self._request(urlunparse(parts._replace(query=urlencode(q))),
                                    self.parse, page_kind="list")

    def _computed_max(self) -> int:
        pg = self.paging
        start = int(pg.get("start", 1))
        mx = int(pg.get("max", start))
        if self._max_pages is not None:
            mx = min(mx, start + self._max_pages - 1)
        return mx

    # ---------------------------------------------------------------- detail
    def parse_detail(self, response: Response, **kwargs):
        fields = extract_html(response.selector, self.detail_map)
        yield self._item_from_fields(fields, response.url, response)

    def parse_json_detail(self, response: Response, **kwargs):
        rec = response.meta.get("rec_meta") or {}
        try:
            doc = json.loads(response.text)
        except (ValueError, TypeError) as exc:
            self.logger.error("[qbank] bad detail JSON at %s: %s", response.url, exc)
            return
        fields = extract_json(doc, self.detail_map)
        # Merge list-side fields the detail response may not repeat.
        for k, v in extract_json(rec, self.list_cfg.get("fields") or {}).items():
            fields.setdefault(k, v)
        yield self._item_from_fields(fields, response.url, response, rec)

    # ---------------------------------------------------------------- item
    def _item_from_fields(self, fields: dict[str, Any], url: str,
                          response: Response, rec: Any = None) -> QuestionItem:
        item = QuestionItem()
        item["source"] = self.profile["source"]
        item["source_url"] = url
        item["subject"] = fields.get("subject") or self.profile.get("subject") or ""
        for key in ("source_id", "stem", "stem_html", "options", "answer",
                    "explanation", "images", "tags"):
            if key in fields:
                item[key] = fields[key]
        item["raw_html"] = response.text if self.profile.get("store_raw", True) else ""
        # Absolute-ize image URLs.
        imgs = item.get("images") or []
        item["images"] = [response.urljoin(u) for u in imgs] if imgs else []
        return item
