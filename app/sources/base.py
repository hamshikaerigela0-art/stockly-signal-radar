"""Base class for every source connector.

Gives each source for free:
- a cache of raw responses (data/cache/<source>/), so a run can be reproduced
- retries with backoff on 429 / 5xx / network errors
- a polite minimum gap between live requests
- counting in the run log
"""

import gzip
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

from app.models import Document
from app.runlog import RunLog

# Never stored in the cache or used in the cache key.
SECRET_PARAMS = {"app_id", "app_key", "api_key", "key", "token"}


class SourceError(Exception):
    """Raised when a request fails for good (a 404/403, or all retries used up)."""


class BaseSource:
    """Parent of every connector (Adzuna, Greenhouse, Lever, SEC EDGAR).

    A connector only has to set `name` / `source_type` and write `fetch()`.
    Caching, retries and rate limiting live here, so each connector stays small.
    """

    name = "base"
    source_type = "job_posting"
    min_interval = 0.5  # seconds between live requests (be polite)

    def __init__(self, cfg: dict, runlog: RunLog, http_cfg: dict | None = None,
                 cache_dir: str = "data/cache", use_cache: bool = True):
        """Store this source's settings, make its cache folder (data/cache/<name>/), open the HTTP client."""
        self.cfg = cfg or {}
        self.runlog = runlog
        http_cfg = http_cfg or {}
        self.timeout = http_cfg.get("timeout_seconds", 30)
        self.max_retries = http_cfg.get("max_retries", 3)
        self.backoff = http_cfg.get("backoff_seconds", 2)
        self.cache_dir = Path(cache_dir) / self.name
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.use_cache = use_cache
        self._last_request = 0.0
        self.client = httpx.Client(
            timeout=self.timeout,
            follow_redirects=True,
            headers={"User-Agent": "stockly-signal-radar/0.1"},
        )

    # ---- every source implements this ----
    def fetch(self) -> list[Document]:
        """Download from this source and return a list of Document objects. Each connector overrides this."""
        raise NotImplementedError

    # ---- helpers ----
    def title_ok(self, title: str) -> bool:
        """Keep only roles in config `title_filter` (empty list = keep all)."""
        words = self.cfg.get("title_filter") or []
        if not words:
            return True
        t = (title or "").lower()
        return any(w.lower() in t for w in words)

    def get_json(self, url: str, params: dict | None = None, headers: dict | None = None):
        """GET a URL (cache first, then live) and return the response parsed as JSON."""
        return json.loads(self.get_text(url, params, headers))

    def get_text(self, url: str, params: dict | None = None, headers: dict | None = None) -> str:
        """GET a URL and return the raw text.

        If the answer is already in the cache, read it from disk (no internet call).
        Otherwise call the server and save the answer to the cache for next time.
        """
        path, safe_params = self._cache_path(url, params)
        if self.use_cache and path.exists():
            self.runlog.add(self.name, "cache_hits")
            with gzip.open(path, "rt", encoding="utf-8") as f:
                return json.load(f)["body"]

        body = self._live_get(url, params, headers)
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump({
                "url": url,
                "params": safe_params,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
                "body": body,
            }, f)
        return body

    def _cache_path(self, url: str, params: dict | None):
        """Return (cache file path, params without secrets). The file name is a hash of the URL + params."""
        safe = {k: v for k, v in sorted((params or {}).items()) if k not in SECRET_PARAMS}
        key = hashlib.sha1((url + json.dumps(safe, sort_keys=True, default=str)).encode()).hexdigest()
        return self.cache_dir / f"{key}.json.gz", safe

    def _live_get(self, url: str, params: dict | None, headers: dict | None) -> str:
        """Make a real internet request with a polite delay and retries.

        Retries on 429 / 5xx / network errors (waiting longer each time).
        Raises SourceError on other HTTP errors or when retries run out.
        """
        last_err = "unknown"
        for attempt in range(self.max_retries + 1):
            wait = self.min_interval - (time.monotonic() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

            self.runlog.add(self.name, "requests")
            if attempt:
                self.runlog.add(self.name, "retries")

            try:
                r = self.client.get(url, params=params, headers=headers)
            except httpx.HTTPError as e:
                last_err = type(e).__name__
            else:
                if r.status_code == 200:
                    return r.text
                if r.status_code not in (429, 500, 502, 503, 504):
                    # 404 / 403 etc: retrying will not help
                    raise SourceError(f"HTTP {r.status_code} for {url}")
                last_err = f"HTTP {r.status_code}"

            if attempt < self.max_retries:
                time.sleep(self.backoff * (2 ** attempt))

        raise SourceError(f"gave up after {self.max_retries} retries ({last_err}) for {url}")
