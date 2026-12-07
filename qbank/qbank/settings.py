"""Global Scrapy settings for qbank. Site-specific overrides live in profiles.

Everything here is overridable from the command line with -s NAME=VALUE.
"""
from __future__ import annotations

import os

BOT_NAME = "qbank"
SPIDER_MODULES = ["qbank.spiders"]
NEWSPIDER_MODULE = "qbank.spiders"

# Politeness defaults. Raise per site in its profile's `settings` block.
ROBOTSTXT_OBEY = True
USER_AGENT = "qbank/1.0 (+local research crawler; contact: local)"
DOWNLOAD_DELAY = 0.8
CONCURRENT_REQUESTS = 16
CONCURRENT_REQUESTS_PER_DOMAIN = 4
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 1.0
AUTOTHROTTLE_MAX_DELAY = 20.0
AUTOTHROTTLE_TARGET_CONCURRENCY = 2.0
AUTOTHROTTLE_DEBUG = False
RETRY_ENABLED = True
RETRY_TIMES = 5
RETRY_HTTP_CODES = [403, 408, 429, 500, 502, 503, 504]
DOWNLOAD_TIMEOUT = 30
HTTPCACHE_ENABLED = False
COOKIES_ENABLED = True
DEFAULT_REQUEST_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# Pipelines: validate/normalize BEFORE writing. FEEDS writes JSONL as a
# secondary audit trail; SQLite ledger (below) is the source of truth.
ITEM_PIPELINES = {
    "qbank.pipelines.NormalizePipeline": 300,
    "qbank.pipelines.LedgerPipeline": 400,
}
FEEDS = {
    "data/questions.jsonl": {
        "format": "jsonlines",
        "encoding": "utf8",
        "store_empty": False,
        "mode": "append",
    },
}
FEED_EXPORT_FIELDS = [
    "qid", "source", "source_url", "subject", "qtype", "stem",
    "options", "answer", "explanation", "images", "crawled_at",
]

# Ledger
QBANK_DB = "data/questions.db"
QBANK_STORE_RAW = True

# Which profile to crawl. `-a profile=NAME` overrides this (the spider's
# class-level update_settings reads it back via from_crawler). Setting it at
# the project layer keeps profile selection in ONE place and lets per-profile
# settings flow through Scrapy's normal priority ladder:
#   default(0) < command(10) < project(20) < spider(30) < cmdline(-s, 40)
QBANK_PROFILE = os.environ.get("QBANK_PROFILE", "demo_html")
# Optional: retarget profile start_urls at a local fixture / mirror.
QBANK_BASE_URL = os.environ.get("QBANK_BASE_URL", "")

# scrapy-playwright is installed but DISABLED by default (10x slower).
# A profile sets "playwright": true; the spider then injects the handlers.
DOWNLOAD_HANDLERS = {}
TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
REQUEST_FINGERPRINTER_IMPLEMENTATION = "2.7"
LOG_LEVEL = "INFO"
# A local multi-profile crawler has no use for the interactive telnet console,
# and a fixed port (6023) collides when two crawls run back-to-back.
TELNETCONSOLE_ENABLED = False

# Keeps JOBDIR resume working across Scrapy versions.
SCHEDULER_DISK_QUEUE = "scrapy.squeues.PickleFifoDiskQueue"
SCHEDULER_MEMORY_QUEUE = "scrapy.squeues.FifoMemoryQueue"
DUPEFILTER_CLASS = "scrapy.dupefilters.RFPDupeFilter"

# Scrapy 2.20's RemoteControl writes a job file into %LOCALAPPDATA%\scrapy on
# every crawl. On this non-admin Windows box that path is not writable
# (WinError 5) and remote control is useless for a local crawler. Disable it.
EXTENSIONS = {
    "scrapy.extensions.remote_control.RemoteControl": None,
    # Windows has no stdlib `resource`; without psutil Scrapy 2.20 logs a
    # "Disabled MemoryUsage" warning on every run. A local crawler needs none
    # of it, so switch the extension off explicitly.
    "scrapy.extensions.memusage.MemoryUsage": None,
}
