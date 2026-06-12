"""Polite HTTP client: disk cache, global rate limit, retries with backoff.

Every page fetched is cached under data/raw/ so re-runs never re-hit the
site (idempotent scraping). Live requests are spaced REQUEST_INTERVAL_SECONDS
apart -- required to stay within FBref's scraping policy.
"""
import hashlib
import logging
import time

import requests

from config import RAW_DIR, REQUEST_INTERVAL_SECONDS, USER_AGENT

log = logging.getLogger(__name__)
_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
_last_request_at = 0.0


def _cache_path(url: str):
    digest = hashlib.sha1(url.encode()).hexdigest()
    return RAW_DIR / f"{digest}.html"


def get(url: str, max_retries: int = 3, use_cache: bool = True) -> str:
    """Fetch a URL, honoring the cache and the global rate limit."""
    global _last_request_at
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cache = _cache_path(url)
    if use_cache and cache.exists():
        log.debug("cache hit: %s", url)
        return cache.read_text(encoding="utf-8")

    for attempt in range(1, max_retries + 1):
        wait = REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_request_at)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = _session.get(url, timeout=30)
            _last_request_at = time.monotonic()
            if resp.status_code == 429:
                raise requests.HTTPError("429 rate limited", response=resp)
            resp.raise_for_status()
            cache.write_text(resp.text, encoding="utf-8")
            log.info("fetched: %s", url)
            return resp.text
        except requests.RequestException as exc:
            backoff = 30 * attempt if "429" in str(exc) else 5 * attempt
            log.warning("attempt %d failed for %s (%s); sleeping %ds",
                        attempt, url, exc, backoff)
            if attempt == max_retries:
                raise
            time.sleep(backoff)
    raise RuntimeError("unreachable")
