import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FX = Path(__file__).parent / "fixtures"

from config import Config  # noqa: E402
from contact_extractor import extract_page  # noqa: E402
from data_cleaner import build_lead, dedupe  # noqa: E402
from directory_scraper import find_next_page, parse_listing_page  # noqa: E402
from excel_exporter import export_workbook  # noqa: E402
from models import Lead  # noqa: E402
from profile_scraper import parse_profile  # noqa: E402
from website_crawler import SiteResult, discover_links, normalize_url, reg_domain  # noqa: E402


def read(n):
    return (FX / n).read_text(encoding="utf-8")


# ---- directory
def test_listing_parse():
    items = parse_listing_page(read("listing.html"), "https://accountingnearyou.com/firms?state=CA")
    assert len(items) == 2
    a = items[0]
    assert a.name == "5 Star Tax Pros"
    assert a.profile_url == "https://accountingnearyou.com/firms/5-star-tax-pros"
    assert a.website_url == "https://5startaxpros.com"
    assert a.is_cpa and "Los Angeles, CA" in a.location
    assert "Bookkeeping" in a.services
    assert a.description.startswith("5 Star Tax Pros is a full-service")


def test_next_page():
    nxt = find_next_page(read("listing.html"), "https://accountingnearyou.com/firms", 1)
    assert nxt.endswith("page=2")


def test_listing_url_config():
    c = Config()
    c.state, c.cpa_only = "TX", True
    assert "state=TX" in c.listing_url(1) and "cpa=1" in c.listing_url(1)
    assert "page=3" in c.listing_url(3)


# ---- profile
def test_profile_parse():
    p = parse_profile(read("profile.html"), "https://accountingnearyou.com/firms/5-star-tax-pros")
    assert p["name"] == "5 Star Tax Pros"
    assert p["about"].startswith("5 Star Tax Pros is a full-service")
    assert "Payroll" in p["services"]
    assert "CPA" in p["credentials"] and "Enrolled Agent" in p["credentials"]
    assert p["remote"] == "Yes"
    assert "Los Angeles" in p["service_area"]
    assert p["website"] == "https://5startaxpros.com"
    assert p["industries"] == []  # empty on the sample: left blank, not invented


# ---- contacts
def test_extract_page():
    d = extract_page(read("site_home.html"))
    nums = {p["number"]: p["type"] for p in d["phones"]}
    assert len(nums) == 2                         # deduped; fax excluded
    assert nums["+1 310-555-0142"] == "Business"
    assert nums["+1 323-555-0188"] == "Mobile"    # only because labelled "Mobile"
    assert "+1 310-555-0199" not in nums
    assert d["emails"] == ["info@5startaxpros.com", "billing@5startaxpros.com"]
    addr = d["addresses"][0]
    assert addr["street"] == "1234 Wilshire Blvd" and addr["suite"] == "Suite 500"
    assert (addr["city"], addr["state"], addr["zip"]) == ("Los Angeles", "CA", "90010")
    s = d["social"]
    assert s["linkedin_company"] == ["https://www.linkedin.com/company/5-star-tax-pros"]
    assert s["linkedin_profiles"] == ["https://www.linkedin.com/in/jane-doe"]
    assert s["facebook"] == ["https://www.facebook.com/5startaxpros"]
    assert s["other"] == []                       # share/intent link ignored


def test_missing_contacts_and_city_only_not_address():
    d = extract_page("<html><body><p>Serving Los Angeles, CA 90010 and Remote</p></body></html>")
    assert d["emails"] == [] and d["phones"] == [] and d["addresses"] == []


# ---- urls
def test_urls_and_discovery():
    assert normalize_url("5startaxpros.com/") == "https://5startaxpros.com"
    assert reg_domain("https://www.blog.example.co.uk/x") == "example.co.uk"
    links = discover_links(read("site_home.html"), "https://5startaxpros.com")
    urls = [u for _, _, u in links]
    assert urls[0] == "https://5startaxpros.com/contact-us"       # contact ranks first
    assert "https://5startaxpros.com/about-us" in urls
    assert all("other.com" not in u for u in urls)               # external excluded


# ---- build / dedupe / export
def _lead(listing_items, profile, html):
    site = SiteResult()
    site.ok, site.final_url = True, "https://5startaxpros.com"
    site.merge(extract_page(html), "https://5startaxpros.com")
    site.page_urls["contact"] = "https://5startaxpros.com/contact-us"
    return build_lead(listing_items[0], profile, site)


def test_build_score_dedupe_export(tmp_path):
    items = parse_listing_page(read("listing.html"), "https://accountingnearyou.com/firms")
    prof = parse_profile(read("profile.html"), items[0].profile_url)
    lead = _lead(items, prof, read("site_home.html"))
    assert lead.completeness == 100 and lead.collection_status == "Complete"
    assert lead.mobiles == "+1 323-555-0188"
    dup = Lead(**lead.to_dict())
    other = Lead(**{**lead.to_dict(), "lead_id": "X", "company_name": "Different LLC",
                    "directory_profile_url": "https://accountingnearyou.com/firms/diff"})
    out, removed = dedupe([lead, dup, other])
    assert removed == 1 and len(out) == 2
    assert "Shares domain" in out[1].error_notes          # same domain, different entity: kept
    p = tmp_path / "t.xlsx"
    export_workbook(p, out, {"Unique firms identified": 2},
                    [{"Company": "X", "URL": "u", "Error Category": "timeout", "HTTP Status": "",
                      "Attempts": 3, "Timestamp": "t", "Retry Eligible": "Yes"}])
    import openpyxl
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames == ["All Leads", "Scraping Summary", "Errors and Retry Queue"]
    ws = wb["All Leads"]
    assert ws.max_row == 3 and ws.freeze_panes == "A2" and ws.max_column == 37
    assert p.with_suffix(".csv").exists()


# ---- fetcher failure handling + resume
class FakeFetcher:
    def __init__(self):
        self.errors = []

    async def get(self, url, company="", force_browser=False):
        from fetcher import FetchResult
        if url.endswith("/contact-us"):
            return FetchResult(url, status=500, error="http_5xx")  # inaccessible
        if url.rstrip("/").endswith("5startaxpros.com"):
            return FetchResult(url, url, 200, read("site_home.html"))
        return FetchResult(url, status=404, error="http_404")


def test_crawl_survives_failed_pages():
    from website_crawler import crawl_site
    cfg = Config()
    res = asyncio.run(crawl_site(FakeFetcher(), cfg, "5startaxpros.com", "5 Star"))
    assert res.ok and len(res.phones) == 2
    assert any("page_failed" in e for e in res.errors)
    dead = asyncio.run(crawl_site(FakeFetcher(), cfg, "dead.example", "Dead"))
    assert not dead.ok and dead.errors


def test_resume_skips_done(tmp_path, monkeypatch):
    import main as m
    cfg = Config()
    cfg.output_dir, cfg.log_dir, cfg.max_firms = tmp_path, tmp_path / "logs", 5
    calls = []

    class F(FakeFetcher):
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass

    items = parse_listing_page(read("listing.html"), "https://accountingnearyou.com/firms")

    async def fake_discover(f, c, cp):
        return items

    async def fake_process(f, c, lst, cp):
        calls.append(lst.profile_url)
        prof = parse_profile(read("profile.html"), lst.profile_url)
        return build_lead(lst, prof, None)

    monkeypatch.setattr(m, "Fetcher", lambda c: F())
    monkeypatch.setattr(m, "discover", fake_discover)
    monkeypatch.setattr(m, "process_listing", fake_process)
    asyncio.run(m.run(cfg, fresh=True))
    assert len(calls) == 2
    leads, _ = asyncio.run(m.run(cfg))          # resume: nothing re-processed
    assert len(calls) == 2 and len(leads) == 2
