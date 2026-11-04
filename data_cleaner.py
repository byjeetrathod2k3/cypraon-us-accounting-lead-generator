"""Lead assembly, scoring and deduplication."""
import hashlib
import re
from datetime import datetime
from typing import Dict, List, Optional

from directory_scraper import clean
from models import Lead, Listing
from website_crawler import SiteResult, reg_domain

SCORE_WEIGHTS = [  # data completeness only - NOT verification or qualification
    ("company_name", 10, "Company Name"), ("website", 15, "Official Website"),
    ("emails", 20, "Email Addresses"), ("phones", 20, "Phone Numbers"),
    ("full_address", 20, "Full Address"), ("linkedin_company", 15, "LinkedIn Company URL"),
]
TRACKED_MISSING = ["description", "services", "industries", "credentials", "service_area",
                   "full_address", "phones", "emails", "linkedin_company", "website"]
LABELS = {"description": "Company Description", "services": "Services", "industries": "Industries Served",
          "credentials": "Credentials", "service_area": "Service Area", "full_address": "Full Address",
          "phones": "Phone Numbers", "emails": "Email Addresses",
          "linkedin_company": "LinkedIn Company URL", "website": "Official Website"}


def now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def lead_id(profile_url: str, name: str) -> str:
    return "L-" + hashlib.sha1((profile_url or name).encode()).hexdigest()[:8].upper()


def norm_name(n: str) -> str:
    n = re.sub(r"\b(llp|llc|inc|corp|co|pc|cpas?|p\.?c\.?|ltd|group|associates|and|&)\b", " ", n.lower())
    return re.sub(r"[^a-z0-9]", "", n)


def score(lead: Lead) -> int:
    return sum(w for attr, w, _ in SCORE_WEIGHTS if getattr(lead, attr))


def build_lead(listing: Listing, profile: Optional[Dict], site: Optional[SiteResult],
               profile_error: str = "", date_collected: str = "") -> Lead:
    p = profile or {}
    L = Lead()
    L.company_name = p.get("name") or listing.name
    L.description = p.get("about") or listing.description
    L.services = ", ".join(p.get("services") or listing.services)
    L.industries = ", ".join(p.get("industries") or [])
    creds = p.get("credentials") or (["CPA"] if listing.is_cpa else [])
    L.credentials = ", ".join(creds)
    L.directory_location = p.get("directory_location") or listing.location
    L.service_area = p.get("service_area", "")
    L.remote_service = p.get("remote", "")
    L.directory_profile_url = listing.profile_url
    L.directory_listing_url = listing.source_url
    L.website = (site.final_url if site and site.final_url else
                 p.get("website") or listing.website_url)
    L.lead_id = lead_id(listing.profile_url, L.company_name)
    L.date_collected = date_collected or listing.date_collected or now()
    L.date_checked = now()

    notes: List[str] = []
    sources: List[str] = [listing.profile_url] + list(p.get("sources", []))
    if profile_error:
        notes.append(profile_error)
    if site:
        notes += site.errors
        phones = site.phones
        L.phones = ", ".join(phones)
        L.mobiles = ", ".join(n for n, v in phones.items() if v["type"] == "Mobile")
        L.business_phones = ", ".join(n for n, v in phones.items() if v["type"] == "Business")
        L.phone_types = "; ".join(f"{n}: {v['type']}" for n, v in phones.items())
        L.emails = ", ".join(site.emails)
        if site.addresses:
            a = site.addresses[0]
            L.street, L.suite, L.city = a.get("street", ""), a.get("suite", ""), a.get("city", "")
            L.state, L.zip_code, L.country = a.get("state", ""), a.get("zip", ""), a.get("country", "")
            L.full_address = a["full"]
            L.additional_addresses = " | ".join(x["full"] for x in site.addresses[1:])
        L.linkedin_company = ", ".join(site.social["linkedin_company"])
        L.linkedin_profiles = ", ".join(site.social["linkedin_profiles"])
        L.facebook = ", ".join(site.social["facebook"])
        L.other_social = ", ".join(site.social["other"])
        L.contact_page = site.page_urls.get("contact", "")
        L.about_page = site.page_urls.get("about", "")
        L.locations_page = site.page_urls.get("locations", "")
        sources += [pg["url"] for pg in site.pages]
    L.source_pages = " | ".join(dict.fromkeys(s for s in sources if s))

    if profile_error and not site:
        L.collection_status = "Profile failed"
    elif site is None or not site.ok:
        L.collection_status = "Website not crawled" if not L.website else "Website unreachable"
    else:
        L.collection_status = "Complete" if score(L) >= 80 else "Partial"
    L.missing_fields = ", ".join(LABELS[f] for f in TRACKED_MISSING if not getattr(L, f))
    L.completeness = score(L)
    L.error_notes = "; ".join(dict.fromkeys(notes))
    return L


def dedupe(leads: List[Lead]) -> (List[Lead], int):
    """Same directory profile, or same domain AND same normalised name => duplicate.
    Same domain with different names is kept (may be separate legal entities) and flagged."""
    seen_profile, seen_pair, dom_names = {}, {}, {}
    out, removed = [], 0
    for l in leads:
        dom = reg_domain(l.website) if l.website else ""
        pair = (dom, norm_name(l.company_name)) if dom else None
        dup_of = seen_profile.get(l.directory_profile_url) or (seen_pair.get(pair) if pair else None)
        if dup_of is not None:
            removed += 1
            continue
        if l.directory_profile_url:
            seen_profile[l.directory_profile_url] = l.lead_id
        if pair:
            seen_pair[pair] = l.lead_id
            if dom in dom_names and dom_names[dom] != pair[1]:
                l.error_notes = (l.error_notes + "; " if l.error_notes else "") + \
                    f"Shares domain {dom} with another firm (kept separate)"
            dom_names.setdefault(dom, pair[1])
        out.append(l)
    return out, removed
