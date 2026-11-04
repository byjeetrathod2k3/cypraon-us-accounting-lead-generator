"""AccountingNearYou listing-page parsing.

Selectors are deliberately structure-agnostic: each firm card is found by walking up
from its 'View profile' link, because class names on the live site were not verified.
"""
import re
from datetime import date
from typing import List, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from models import Listing

_WS = re.compile(r"\s+")


def clean(t: str) -> str:
    return _WS.sub(" ", t or "").strip()


def _link_by_text(root, pattern: str):
    rx = re.compile(pattern, re.I)
    for a in root.find_all("a", href=True):
        if rx.search(clean(a.get_text())):
            return a
    return None


def _card_for(link):
    """Smallest ancestor that contains exactly one 'View profile' link and a heading."""
    node = link
    for _ in range(8):
        node = node.parent
        if node is None:
            return None
        profiles = [a for a in node.find_all("a", href=True)
                    if re.search(r"view\s*profile", a.get_text(), re.I)]
        if len(profiles) == 1 and node.find(re.compile(r"^h[1-6]$")):
            return node
        if len(profiles) > 1:
            return None
    return None


def parse_listing_page(html: str, page_url: str) -> List[Listing]:
    soup = BeautifulSoup(html, "lxml")
    out: List[Listing] = []
    seen = set()
    today = date.today().isoformat()

    for vp in soup.find_all("a", href=True):
        if not re.search(r"view\s*profile", vp.get_text(), re.I):
            continue
        profile_url = urljoin(page_url, vp["href"])
        if profile_url in seen:
            continue
        card = _card_for(vp)
        if card is None:
            continue
        seen.add(profile_url)

        heading = card.find(re.compile(r"^h[1-6]$"))
        name = clean(heading.get_text()) if heading else ""
        text = clean(card.get_text(" "))
        is_cpa = bool(re.search(r"\bCPA\s*FIRM\b", text, re.I))
        # strip "★ CPA FIRM" badge if it sits inside the heading
        name = re.sub(r"\s*★?\s*CPA\s*FIRM\s*$", "", name, flags=re.I).strip()

        site = _link_by_text(card, r"visit\s*website")
        website = urljoin(page_url, site["href"]) if site else ""

        desc = ""
        for p in card.find_all("p"):
            t = clean(p.get_text())
            if len(t) > 40:
                desc = t
                break

        # chips: short text elements that are not buttons/headings/the description
        chips, location = [], ""
        for el in card.find_all(["span", "li", "div", "a"]):
            if el.find(["span", "li", "div", "a", "p", "h1", "h2", "h3"]):
                continue  # leaf elements only
            t = clean(el.get_text())
            if not t or len(t) > 60 or re.search(r"view\s*profile|visit\s*website|cpa\s*firm", t, re.I):
                continue
            if t == name or t in chips:
                continue
            if "📍" in t or re.search(r",\s*[A-Z]{2}\b", t):
                location = location or t.replace("📍", "").strip()
            else:
                chips.append(t)

        out.append(Listing(
            name=name, description=desc, profile_url=profile_url, website_url=website,
            services=chips, location=location, is_cpa=is_cpa,
            source_url=page_url, date_collected=today,
        ))
    return out


def find_next_page(html: str, page_url: str, current: int) -> Optional[str]:
    """Return next page URL from a rel=next / 'Next' link; else None."""
    soup = BeautifulSoup(html, "lxml")
    a = soup.find("a", rel=lambda v: v and "next" in v, href=True) \
        or _link_by_text(soup, r"^\s*(next|›|»|next page)\s*$")
    if a and a["href"] and not a["href"].startswith("#"):
        return urljoin(page_url, a["href"])
    return None
