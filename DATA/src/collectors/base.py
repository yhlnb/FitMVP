from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from src.config import MAX_RETRIES, MIN_REQUEST_INTERVAL_SEC, REQUEST_TIMEOUT_SEC, USER_AGENT


@dataclass
class CandidateLook:
    brand: str
    brand_slug: str
    source: str
    image_url: str
    source_page_url: str
    season: str = "unknown"
    collection: str = ""
    look_number: Optional[int] = None
    gender: str = "unisex"
    extra_tags: List[str] = field(default_factory=list)


class PoliteHttpClient:
    """Rate-limited, robots.txt-respecting HTTP client.

    Never bypasses authentication, CAPTCHAs, WAF challenges, or robots.txt disallow rules.
    """

    def __init__(
        self,
        min_interval: float = MIN_REQUEST_INTERVAL_SEC,
        timeout: float = REQUEST_TIMEOUT_SEC,
        max_retries: int = MAX_RETRIES,
    ) -> None:
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._lock = threading.Lock()
        self._host_locks: Dict[str, threading.Lock] = {}
        self._last_request_by_host: Dict[str, float] = {}
        self._robots_cache: Dict[str, Optional[RobotFileParser]] = {}
        self._client = httpx.Client(
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9,ja;q=0.8",
            },
            timeout=timeout,
            follow_redirects=True,
            http2=False,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "PoliteHttpClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _get_host_lock(self, host: str) -> threading.Lock:
        with self._lock:
            lock = self._host_locks.get(host)
            if lock is None:
                lock = threading.Lock()
                self._host_locks[host] = lock
            return lock

    def _throttle(self, url: str) -> None:
        host = urlparse(url).netloc.lower()
        host_lock = self._get_host_lock(host)
        with host_lock:
            now = time.monotonic()
            last = self._last_request_by_host.get(host)
            if last is not None:
                wait = self.min_interval - (now - last)
                if wait > 0:
                    time.sleep(wait)
            self._last_request_by_host[host] = time.monotonic()

    def _get_robots(self, url: str) -> Optional[RobotFileParser]:
        parsed = urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        with self._lock:
            if origin in self._robots_cache:
                return self._robots_cache[origin]

        robots_url = f"{origin}/robots.txt"
        rp = RobotFileParser()
        result: Optional[RobotFileParser] = None
        try:
            self._throttle(robots_url)
            resp = self._client.get(robots_url, timeout=10.0)
            if resp.status_code == 200 and "<html" not in resp.text[:300].lower():
                rp.parse(resp.text.splitlines())
                result = rp
        except Exception:
            result = None
        with self._lock:
            self._robots_cache[origin] = result
        return result

    def is_allowed(self, url: str) -> bool:
        rp = self._get_robots(url)
        if rp is None:
            return True
        return rp.can_fetch(USER_AGENT, url) and rp.can_fetch("*", url)

    def get(
        self,
        url: str,
        *,
        check_robots: bool = True,
        referer: Optional[str] = None,
    ) -> Tuple[Optional[httpx.Response], Optional[str]]:
        if check_robots and not self.is_allowed(url):
            return None, "disallowed_by_robots_txt"

        headers = {}
        if referer:
            headers["Referer"] = referer

        last_err: Optional[str] = None
        for attempt in range(self.max_retries + 1):
            try:
                self._throttle(url)
                resp = self._client.get(url, headers=headers)
                if resp.status_code == 200:
                    return resp, None
                if resp.status_code in (401, 403, 406, 451):
                    return resp, f"blocked_http_{resp.status_code}"
                if resp.status_code == 429:
                    if attempt < self.max_retries:
                        time.sleep(1.5 * (attempt + 1))
                        continue
                    return resp, "rate_limited_429"
                if resp.status_code >= 500 and attempt < self.max_retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                return resp, f"http_{resp.status_code}"
            except httpx.TimeoutException:
                last_err = "timeout"
            except Exception as exc:
                last_err = f"error:{type(exc).__name__}"
            if attempt < self.max_retries:
                time.sleep(0.8)
        return None, last_err or "unknown_error"


def looks_like_waf_challenge(text: str) -> bool:
    sample = text[:4000].lower()
    markers = [
        "just a moment...",
        "cf-browser-verification",
        "attention required! | cloudflare",
        "perimeterx",
        "px-captcha",
        "access denied",
        "akamaighost",
        "enable javascript and cookies to continue",
        "verify you are human",
        "datadome",
    ]
    return any(m in sample for m in markers)
