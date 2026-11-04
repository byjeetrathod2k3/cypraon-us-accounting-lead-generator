"""Extract phones, emails, addresses and social links from one parsed page.

Nothing is guessed: every value comes from tel:/mailto: links, visible text, JSON-LD
or social-icon hrefs on the page.
"""
import html as htmllib
import json
import re
from typing import Dict, List, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse, unquote

import phonenumbers
from bs4 import BeautifulSoup

_WS = re.compile(r"\s+")

# ---------------------------------------------------------------- emails
EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
OBFUSCATED_RX = re.compile(
    r"([A-Za-z0-9._%+-]+)\s*[\[\(]\s*at\s*[\]\)]\s*([A-Za-z0-9-]+(?:\s*[\[\(]\s*dot\s*[\]\)]\s*[A-Za-z0-9-]+)+)",
    re.I)
JUNK_EMAIL_PARTS = ("example.com", "domain.com", "sentry", "wixpress", "yourdomain",
                    "email.com", "test.com", "u003e", "your@")
JUNK_EMAIL_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")


def valid_email(e: str) -> bool:
    e = e.lower().strip(".,;:")
    if any(p in e for p in JUNK_EMAIL_PARTS) or e.endswith(JUNK_EMAIL_SUFFIX):
        return False
    return bool(re.fullmatch(r"[a-z0-9._%+-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}", e))


def extract_emails(soup: BeautifulSoup, text: str) -> List[str]:
    found: List[str] = []

    def add(e):
        e = htmllib.unescape(e).strip().strip(".,;:<>()").lower()
        if valid_email(e) and e not in found:
            found.append(e)

    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("mailto:"):
            raw = unquote(a["href"][7:]).split("?")[0]
            for part in re.split(r"[,;]", raw):
                add(part)
    for m in EMAIL_RX.findall(text):
        add(m)
    for user, dom in OBFUSCATED_RX.findall(text):
        dom = re.sub(r"\s*[\[\(]\s*dot\s*[\]\)]\s*", ".", dom, flags=re.I)
        add(f"{user}@{dom}")
    for data in _jsonld(soup):
        for obj in _walk(data):
            em = obj.get("email") if isinstance(obj, dict) else None
            if isinstance(em, str):
                add(em.replace("mailto:", ""))
    return found


# ---------------------------------------------------------------- phones
LABEL_MOBILE = re.compile(r"\b(mobile|cell|cellular|text us|sms)\b", re.I)
LABEL_FAX = re.compile(r"\bfax\b", re.I)
LABEL_BUSINESS = re.compile(r"\b(office|main|phone|tel|telephone|call|direct|toll[- ]?free)\b", re.I)


def _fmt(num) -> str:
    return phonenumbers.format_number(num, phonenumbers.PhoneNumberFormat.INTERNATIONAL)


def _classify(context: str) -> str:
    if LABEL_FAX.search(context):
        return "Fax"
    if LABEL_MOBILE.search(context):
        return "Mobile"
    if LABEL_BUSINESS.search(context):
        return "Business"
    return "Unknown"


def extract_phones(soup: BeautifulSoup, text: str, region: str = "US") -> List[Dict]:
    """Return [{'number': '+1 310-555-0142', 'type': 'Business'|'Mobile'|'Unknown'}]."""
    results: Dict[str, str] = {}
    fax = set()

    def add(raw: str, ctx: str):
        try:
            n = phonenumbers.parse(raw, region)
        except phonenumbers.NumberParseException:
            return
        if not phonenumbers.is_valid_number(n):
            return
        f = _fmt(n)
        t = _classify(ctx)
        if t == "Fax":
            fax.add(f)
            return
        # explicit labels outrank "Unknown"; never infer mobile from area code
        if f not in results or results[f] == "Unknown":
            results[f] = t

    for a in soup.find_all("a", href=True):
        if a["href"].lower().startswith("tel:"):
            raw = unquote(a["href"][4:])
            ctx = (a.parent.get_text(" ") if a.parent else "") + " " + a.get_text(" ")
            add(raw, ctx[:120])

    for m in phonenumbers.PhoneNumberMatcher(text, region):
        ctx = text[max(0, m.start - 30): m.start]
        after = text[m.end: m.end + 6]
        add(m.raw_string, ctx + " " + after)

    for data in _jsonld(soup):
        for obj in _walk(data):
            if isinstance(obj, dict) and isinstance(obj.get("telephone"), str):
                add(obj["telephone"], "phone")

    return [{"number": k, "type": v} for k, v in results.items() if k not in fax]


# ---------------------------------------------------------------- addresses
STREET = (r"(?P<street>\d{1,6}\s+(?:[A-Za-z0-9.'#-]+\s+){0,5}?"
          r"(?:Street|St|Avenue|Ave|Boulevard|Blvd|Road|Rd|Drive|Dr|Lane|Ln|Way|Court|Ct|Place|Pl|"
          r"Plaza|Parkway|Pkwy|Highway|Hwy|Circle|Cir|Square|Sq|Terrace|Ter)\b\.?)")
SUITE = r"(?:,?\s*(?P<suite>(?:Suite|Ste\.?|Unit|Floor|Fl\.?|Room|Rm\.?|#)\s*[A-Za-z0-9-]+))?"
CITYSTZIP = (r",?\s*(?P<city>[A-Z][A-Za-z.'-]*(?:\s[A-Z][A-Za-z.'-]*){0,3}),?\s+"
             r"(?P<state>[A-Z]{2})\.?,?\s+(?P<zip>\d{5}(?:-\d{4})?)")
ADDRESS_RX = re.compile(STREET + SUITE + CITYSTZIP)
US_STATES = set("AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
                "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC PR".split())


def extract_addresses(soup: BeautifulSoup, text: str) -> List[Dict]:
    out: List[Dict] = []

    def push(d: Dict):
        if not d.get("street"):
            return  # city-only / service-area strings are NOT postal addresses
        d["full"] = ", ".join(x for x in (
            d["street"], d.get("suite", ""), d.get("city", ""),
            f"{d.get('state', '')} {d.get('zip', '')}".strip()) if x)
        key = re.sub(r"\W+", "", d["full"].lower())
        if all(re.sub(r"\W+", "", o["full"].lower()) != key for o in out):
            d.setdefault("country", "US")
            out.append(d)

    # 1) JSON-LD PostalAddress
    for data in _jsonld(soup):
        for obj in _walk(data):
            if isinstance(obj, dict) and obj.get("@type") == "PostalAddress":
                street = _WS.sub(" ", str(obj.get("streetAddress", ""))).strip()
                m = re.search(r"(?:,?\s*)((?:Suite|Ste\.?|Unit|Floor|Fl\.?|#)\s*[A-Za-z0-9-]+)$", street, re.I)
                suite = m.group(1) if m else ""
                if m:
                    street = street[: m.start()].strip(" ,")
                country = obj.get("addressCountry", "US")
                if isinstance(country, dict):
                    country = country.get("name", "US")
                push({"street": street, "suite": suite, "city": str(obj.get("addressLocality", "")),
                      "state": str(obj.get("addressRegion", "")),
                      "zip": str(obj.get("postalCode", "")), "country": str(country or "US")})

    # 2) <address> elements, then 3) whole-page text
    chunks = [_WS.sub(" ", a.get_text(" ")) for a in soup.find_all("address")] + [text]
    for chunk in chunks:
        for m in ADDRESS_RX.finditer(chunk):
            if m.group("state") not in US_STATES:
                continue
            push({"street": m.group("street").strip(), "suite": (m.group("suite") or "").strip(),
                  "city": m.group("city").strip(), "state": m.group("state"), "zip": m.group("zip")})
    return out


# ---------------------------------------------------------------- social
TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "fbclid",
            "gclid", "igshid", "trk", "trkInfo", "originalSubdomain", "rcm", "lipi"}


def clean_social(url: str) -> str:
    p = urlparse(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if k not in TRACKING]
    path = p.path.rstrip("/") if p.path != "/" else p.path
    return urlunparse((p.scheme or "https", p.netloc.lower().replace("www.", "www."),
                       path, "", urlencode(q), ""))


def extract_social(soup: BeautifulSoup) -> Dict[str, List[str]]:
    res = {"linkedin_company": [], "linkedin_profiles": [], "facebook": [], "other": []}

    def add(key, url):
        if url not in res[key]:
            res[key].append(url)

    candidates = [a["href"] for a in soup.find_all("a", href=True)]
    for data in _jsonld(soup):
        for obj in _walk(data):
            if isinstance(obj, dict) and obj.get("sameAs"):
                sa = obj["sameAs"]
                candidates += [sa] if isinstance(sa, str) else [s for s in sa if isinstance(s, str)]

    for href in candidates:
        h = href.strip()
        if not h.lower().startswith("http"):
            continue
        host = urlparse(h).netloc.lower()
        path = urlparse(h).path.lower()
        if "linkedin.com" in host:
            if re.match(r"^/(company|school)/[^/]+", path):
                add("linkedin_company", clean_social(h))
            elif re.match(r"^/(in|pub)/[^/]+", path):
                add("linkedin_profiles", clean_social(h))
        elif "facebook.com" in host:
            if not re.search(r"/(sharer|share|dialog|plugins|tr)\b", path):
                add("facebook", clean_social(h))
        elif any(d in host for d in ("twitter.com", "x.com", "instagram.com", "youtube.com", "tiktok.com")):
            if not re.search(r"/(share|intent|sharer)\b", path) and path not in ("", "/"):
                add("other", clean_social(h))
    return res


# ---------------------------------------------------------------- JSON-LD
def _jsonld(soup: BeautifulSoup):
    for s in soup.find_all("script", type="application/ld+json"):
        try:
            yield json.loads(s.string or s.get_text() or "")
        except Exception:
            continue


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


# ---------------------------------------------------------------- page-level
def extract_page(html: str) -> Dict:
    soup = BeautifulSoup(html, "lxml")
    jsonld_soups = soup  # JSON-LD must be read before scripts are stripped
    emails_ld = extract_emails(jsonld_soups, "")  # cheap pre-pass keeps structured emails
    for tag in soup(["script", "style", "noscript"]):
        if tag.get("type") == "application/ld+json":
            continue
        tag.extract()
    text = _WS.sub(" ", soup.get_text(" "))
    return {
        "emails": list(dict.fromkeys(emails_ld + extract_emails(soup, text))),
        "phones": extract_phones(soup, text),
        "addresses": extract_addresses(soup, text),
        "social": extract_social(soup),
    }
