"""HTTP fetching with retries, robots.txt, and optional Playwright fallback.

Never bypasses CAPTCHAs, logins, or blocks: 401/403/429 are recorded and skipped.
"""
import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from config import Config

log = logging.getLogger("fetcher")


@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status: int = 0
    html: str = ""
    error: str = ""
    used_browser: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.html) and 200 <= self.status < 300


class Fetcher:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._client: Optional[httpx.AsyncClient] = None
        self._sem = asyncio.Semaphore(cfg.concurrency)
        self._robots: Dict[str, Optional[RobotFileParser]] = {}
        self._last_hit: Dict[str, float] = {}
        self._pw = None
        self._browser = None
        self._context = None
        self.errors = []  # list of dicts for the Errors sheet

    async def __aenter__(self):
        self._client = httpx.AsyncClient(
            headers={"User-Agent": self.cfg.user_agent, "Accept-Language": "en-US,en;q=0.9"},
            timeout=self.cfg.timeout_s, follow_redirects=True,
        )
        return self

    async def __aexit__(self, *exc):
        if self._client:
            await self._client.aclose()
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._pw:
            await self._pw.stop()

    # ---------- robots ----------
    async def allowed(self, url: str) -> bool:
        if not self.cfg.respect_robots:
            return True
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        if origin not in self._robots:
            rp = RobotFileParser()
            try:
                r = await self._client.get(origin + "/robots.txt")
                if r.status_code == 200:
                    rp.parse(r.text.splitlines())
                    self._robots[origin] = rp
                else:  # no robots.txt -> allowed
                    self._robots[origin] = None
            except Exception:
                self._robots[origin] = None
        rp = self._robots[origin]
        return True if rp is None else rp.can_fetch(self.cfg.user_agent, url)

    async def _polite_wait(self, url: str):
        host = urlparse(url).netloc
        wait = self.cfg.request_delay - (time.monotonic() - self._last_hit.get(host, 0))
        if wait > 0:
            await asyncio.sleep(wait)
        self._last_hit[host] = time.monotonic()

    def _record(self, company: str, url: str, category: str, status: int, attempts: int):
        retry = category in ("timeout", "network", "http_429", "http_5xx")
        self.errors.append({
            "Company": company, "URL": url, "Error Category": category,
            "HTTP Status": status or "", "Attempts": attempts,
            "Timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "Retry Eligible": "Yes" if retry else "No",
        })

    # ---------- main fetch ----------
    async def get(self, url: str, company: str = "", force_browser: bool = False) -> FetchResult:
        if not await self.allowed(url):
            self._record(company, url, "blocked_by_robots", 0, 0)
            return FetchResult(url, error="blocked_by_robots")

        res = FetchResult(url)
        if not force_browser:
            res = await self._http_get(url, company)
            if res.ok and not self._looks_empty(res.html):
                return res
            if res.status in (401, 403, 429):  # do not try to circumvent
                return res
        if self.cfg.use_playwright_fallback and (force_browser or res.ok or not res.status):
            br = await self._browser_get(url, company)
            if br.ok:
                return br
            return br if not res.ok else res
        return res

    @staticmethod
    def _looks_empty(html: str) -> bool:
        low = html.lower()
        return len(low) < 1500 and ("<noscript" in low or "enable javascript" in low)

    async def _http_get(self, url: str, company: str) -> FetchResult:
        attempts, status, err = 0, 0, ""
        async with self._sem:
            for attempt in range(1, self.cfg.retries + 1):
                attempts = attempt
                await self._polite_wait(url)
                try:
                    r = await self._client.get(url)
                    status = r.status_code
                    if status == 200:
                        return FetchResult(url, str(r.url), status, r.text)
                    if status in (401, 403, 404, 410):
                        err = f"http_{status}"
                        break
                    err = "http_429" if status == 429 else ("http_5xx" if status >= 500 else f"http_{status}")
                except httpx.TimeoutException:
                    err = "timeout"
                except Exception as e:
                    err = "network"
                    log.debug("net error %s: %s", url, e)
                await asyncio.sleep(2 ** attempt)
        self._record(company, url, err or "unknown", status, attempts)
        return FetchResult(url, status=status, error=err)

    async def _ensure_browser(self):
        if self._context:
            return True
        try:
            from playwright.async_api import async_playwright
            self._pw = await async_playwright().start()
            self._browser = await self._pw.chromium.launch(headless=self.cfg.headless)
            self._context = await self._browser.new_context(
                user_agent=self.cfg.user_agent, locale="en-US", viewport={"width": 1440, "height": 900})
            return True
        except Exception as e:
            log.warning("Playwright unavailable: %s", e)
            self.cfg.use_playwright_fallback = False
            return False

    async def _browser_get(self, url: str, company: str) -> FetchResult:
        if not await self._ensure_browser():
            return FetchResult(url, error="playwright_unavailable")
        async with self._sem:
            await self._polite_wait(url)
            page = await self._context.new_page()
            try:
                resp = await page.goto(url, wait_until="domcontentloaded",
                                       timeout=self.cfg.timeout_s * 1000)
                try:
                    await page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
                status = resp.status if resp else 0
                html = await page.content()
                if status and status >= 400:
                    self._record(company, url, f"http_{status}", status, 1)
                    return FetchResult(url, page.url, status, "", f"http_{status}", True)
                return FetchResult(url, page.url, status or 200, html, "", True)
            except Exception as e:
                self._record(company, url, "browser_error", 0, 1)
                return FetchResult(url, error=f"browser_error: {str(e)[:80]}", used_browser=True)
            finally:
                await page.close()
