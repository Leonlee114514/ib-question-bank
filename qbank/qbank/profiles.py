"""Load & validate a site profile JSON.

A profile is the ONLY thing you need to write for a new question-bank site:
selectors / dotted paths, pagination and a few Scrapy setting overrides.
No spider code changes.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

PROFILES_DIR = Path(__file__).parent / "profiles"


class ProfileError(ValueError):
    pass


def profile_path(name_or_path: str) -> Path:
    p = Path(name_or_path)
    if p.suffix == ".json" or p.exists():
        return p
    candidate = PROFILES_DIR / f"{name_or_path}.json"
    if candidate.exists():
        return candidate
    raise ProfileError(f"profile not found: {name_or_path} (looked in {PROFILES_DIR})")


def list_profiles() -> list[str]:
    if not PROFILES_DIR.exists():
        return []
    return sorted(p.stem for p in PROFILES_DIR.glob("*.json")
                  if not p.stem.startswith("_"))


def load_profile(name_or_path: str | dict[str, Any]) -> dict[str, Any]:
    """Accept a dict, a path, or a profile name. Always returns a validated dict."""
    if isinstance(name_or_path, dict):
        prof = dict(name_or_path)
    else:
        path = profile_path(name_or_path)
        with path.open("r", encoding="utf-8") as fh:
            prof = json.load(fh)
    validate(prof)
    return prof


def validate(p: dict[str, Any]) -> None:
    for key in ("name", "source", "mode"):
        if not p.get(key):
            raise ProfileError(f"profile missing required key: {key!r}")
    mode = p["mode"]
    if mode not in ("html", "json"):
        raise ProfileError(f"profile.mode must be html|json, got {mode!r}")

    if not p.get("start_urls") and not (p.get("paging") or {}).get("max"):
        # start_urls OR param-paging must be able to produce the first request
        raise ProfileError("profile needs start_urls or paging{param,start,max}")

    lst = p.get("list") or {}
    if mode == "html":
        if not (lst.get("links") or {}).get("sel"):
            raise ProfileError("html profile needs list.links.sel")
    else:
        if not lst.get("items_path"):
            raise ProfileError("json profile needs list.items_path")
        # json must be able to build items: either inline fields or a detail follow
        if not lst.get("detail_url") and not (lst.get("fields") or p.get("detail")):
            raise ProfileError(
                "json profile needs list.detail_url (two-step) or list.fields/detail (inline)"
            )

    if not (p.get("detail") or lst.get("fields")):
        raise ProfileError("profile needs detail mapping or list.fields")

    # Merge per-profile setting overrides; validate keys are strings.
    ov = p.get("settings") or {}
    if not isinstance(ov, dict):
        raise ProfileError("profile.settings must be an object")


def default_profile_name() -> str:
    return os.environ.get("QBANK_PROFILE", "demo_html")


def hosts_from_urls(urls: list[str]) -> list[str]:
    """Derive allowed_domains from start_urls when the profile omits them."""
    from urllib.parse import urlparse
    hosts = set()
    for u in urls:
        h = urlparse(u).hostname
        if h:
            hosts.add(h)
    return sorted(hosts)
