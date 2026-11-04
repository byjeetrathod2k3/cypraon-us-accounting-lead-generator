"""Crawl a firm's official website: homepage first, then contact/location/about pages
discovered from real internal links (path guesses are only a fallback)."""
import logging
import re
from typing import Dict, List, Tuple
from urllib.parse import urljoin, urlparse, urldefrag

import tldextract
from bs4 import BeautifulSoup

from config import Config
from contact_extractor import extract_page
from fetcher import Fetcher

log = logging.getLogger("crawler")
_tld = tldextract.TLDExtract(suffix_list_urls=())  # bundled snapshot, no network

# (kind, priority, regex on link text or path)
PAGE_KINDS = [
    ("contact", 1, re.compile(r"contact", re.I)),
    ("locations", 2, re.compile(r"locations?|offices?|find[- ]us|visit[- ]us|directions", re.I)),
    ("about", 3, re.compile(r"about|who[- ]we[- ]are|our[- ]firm|our[- ]story", re.I)),
    ("team", 4, re.compile(r"team|leadership|people|partners|staff|our[- ]cpas?", re.I)),
]
FALLBACK_PATHS = [("contact", "/contact"), ("contact", "/contact-us"), ("locations", "/locations"),
                  ("about", "/about"), ("about", "/about-us")]
SKIP_EXT = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".zip", ".doc", ".docx", ".xls", ".xlsx", ".mp4")


def reg_domain(url: str) -> str:
    e = _tld(urlparse(url).netloc)
    return (e.top_domain_under_public_suffix or e.domain or "").lower()


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    url, _ = urldefrag(url)
    p = urlparse(url)
    return p._replace(netloc=p.netloc.lower()).geturl().rstrip("/") if p.path in ("", "/") else p._replace(netloc=p.netloc.lower()).geturl()


def discover_links(html: str, base_url: str) -> List[Tuple[str, int, str]]:
    """Return [(kind, priority, absolute_url)] for same-site links, best first."""
    soup = BeautifulSoup(html, "lxml")
    site = reg_domain(base_url)
    found: Dict[str, Tuple[str, int]] = {}
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith(("mailto:", "tel:", "javascript:", "#")):
            continue
        absu, _ = urldefrag(urljoin(base_url, href))
        if urlparse(absu).scheme not in ("http", "https") or reg_domain(absu) != site:
            continue
        if absu.lower().split("?")[0].endswith(SKIP_EXT):
            continue
        label = f"{a.get_text(' ', strip=True)} {urlparse(absu).path}"
        for kind, prio, rx in PAGE_KINDS:
            if rx.search(label):
                if absu not in found or prio < found[absu][1]:
                    found[absu] = (kind, prio)
                break
    return sorted(((k, p, u) for u, (k, p) in found.items()), key=lambda t: (t[1], len(t[2])))


class SiteResult:
    def __init__(self):
        self.ok = False
        self.final_url = ""
        self.pages: List[Dict] = []          # {'url','kind','status'}
        self.emails: Dict[str, str] = {}     # value -> source page
        self.phones: Dict[str, Dict] = {}    # number -> {'type','source'}
        self.addresses: List[Dict] = []      # each with 'source'
        self.social: Dict[str, Dict[str, str]] = {"linkedin_company": {}, "linkedin_profiles": {},
                                                  "facebook": {}, "other": {}}
        self.page_urls: Dict[str, str] = {}  # kind -> url
        self.errors: List[str] = []

    def merge(self, data: Dict, url: str):
        for e in data["emails"]:
            self.emails.setdefault(e, url)
        for p in data["phones"]:
            cur = self.phones.get(p["number"])
            if cur is None:
                self.phones[p["number"]] = {"type": p["type"], "source": url}
            elif cur["type"] == "Unknown" and p["type"] != "Unknown":
                cur["type"] = p["type"]
        have = {re.sub(r"\W+", "", a["full"].lower()) for a in self.addresses}
        for a in data["addresses"]:
            if re.sub(r"\W+", "", a["full"].lower()) not in have:
                self.addresses.append({**a, "source": url})
        for k, v in data["social"].items():
            for u in v:
                self.social[k].setdefault(u, url)


async def crawl_site(fetcher: Fetcher, cfg: Config, website: str, company: str) -> SiteResult:
    res = SiteResult()
    start = normalize_url(website)
    if not start:
        res.errors.append("no_website")
        return res

    home = await fetcher.get(start, company)
    if not home.ok:
        res.errors.append(f"homepage_unreachable:{home.error or home.status}")
        return res
    res.ok = True
    res.final_url = home.final_url or start
    res.pages.append({"url": res.final_url, "kind": "home", "status": home.status})
    res.merge(extract_page(home.html), res.final_url)

    candidates = discover_links(home.html, res.final_url)
    origin = f"{urlparse(res.final_url).scheme}://{urlparse(res.final_url).netloc}"
    for kind, path in FALLBACK_PATHS:  # fallbacks go AFTER discovered links
        candidates.append((kind, 9, origin + path))

    visited = {res.final_url.rstrip("/")}
    budget = max(0, cfg.max_website_pages - 1)
    for kind, _prio, url in candidates:
        if budget <= 0:
            break
        if url.rstrip("/") in visited:
            continue
        visited.add(url.rstrip("/"))
        if kind in res.page_urls and _prio == 9:
            continue  # already found a real page of this kind; skip guessed path
        page = await fetcher.get(url, company)
        if not page.ok:
            if _prio != 9:  # guessed 404s are expected, discovered ones are worth logging
                res.errors.append(f"page_failed:{url}:{page.error or page.status}")
            continue
        budget -= 1
        res.pages.append({"url": page.final_url or url, "kind": kind, "status": page.status})
        res.page_urls.setdefault(kind, page.final_url or url)
        res.merge(extract_page(page.html), page.final_url or url)
    return res
