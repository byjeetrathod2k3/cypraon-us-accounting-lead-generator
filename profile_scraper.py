"""AccountingNearYou individual profile page parsing (About / Services / Industries /
credential badges / 'At a glance' -> Serves)."""
import re
from typing import Dict, List
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from directory_scraper import clean

CREDENTIALS = ("CPA", "Enrolled Agent", "EA", "CFP", "CMA", "CGMA", "CFE", "MBA")


def _section_after(soup, title: str):
    """Return the siblings/descendants following a heading whose text == title."""
    for h in soup.find_all(re.compile(r"^h[1-6]$")):
        if clean(h.get_text()).lower() == title.lower():
            return h
    return None


def _chips_after(heading) -> List[str]:
    if heading is None:
        return []
    chips = []
    for sib in heading.find_next_siblings():
        if sib.name and re.match(r"^h[1-6]$", sib.name):
            break
        for el in sib.find_all(["a", "span", "li", "div"]):
            if el.find(["a", "span", "li", "div", "p"]):
                continue
            t = clean(el.get_text())
            if t and len(t) < 80 and t not in chips:
                chips.append(t)
    return chips


def parse_profile(html: str, profile_url: str) -> Dict:
    soup = BeautifulSoup(html, "lxml")
    data: Dict = {"profile_url": profile_url}

    h1 = soup.find("h1")
    data["name"] = clean(h1.get_text()) if h1 else ""

    # About
    about = _section_after(soup, "About")
    about_text = ""
    if about:
        parts = []
        for sib in about.find_next_siblings():
            if sib.name and re.match(r"^h[1-6]$", sib.name):
                break
            parts.append(clean(sib.get_text(" ")))
        about_text = clean(" ".join(parts))
    data["about"] = about_text

    data["services"] = _chips_after(_section_after(soup, "Services"))
    data["industries"] = _chips_after(_section_after(soup, "Industries"))

    # Badges near h1 (credentials + location)
    header = h1.parent if h1 else soup
    header_text = clean(header.get_text(" ")) if header else ""
    creds = []
    for c in CREDENTIALS:
        if re.search(rf"(?<![A-Za-z]){re.escape(c)}(?![A-Za-z])", header_text):
            creds.append(c)
    data["credentials"] = creds
    m = re.search(r"([A-Z][A-Za-z .'-]+,\s*[A-Z]{2})(\s*\+\s*Remote)?", header_text)
    data["directory_location"] = clean(m.group(0)) if m else ""
    data["remote"] = "Yes" if re.search(r"remote", header_text, re.I) else ""

    # At a glance -> "Serves"
    serves = ""
    for el in soup.find_all(string=re.compile(r"^\s*Serves\s*$", re.I)):
        row = el.parent.parent if el.parent else None
        if row:
            t = clean(row.get_text(" ")).replace("Serves", "", 1).strip()
            if t:
                serves = t
                break
    data["service_area"] = serves
    if re.search(r"remote", serves, re.I):
        data["remote"] = "Yes"

    # Official website: 'Visit website' button
    site = None
    for a in soup.find_all("a", href=True):
        if re.search(r"visit\s*website", a.get_text(), re.I):
            site = urljoin(profile_url, a["href"])
            break
    data["website"] = site or ""

    # Sources list (public source references shown on the profile)
    sources = []
    det = soup.find("details")
    if det:
        for a in det.find_all("a", href=True):
            sources.append(urljoin(profile_url, a["href"]))
    data["sources"] = sources
    return data
