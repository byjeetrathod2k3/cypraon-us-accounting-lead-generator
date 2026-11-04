"""Entry point.

  python main.py --test            # 5 firms, 1 listing page
  python main.py                   # uses config / .env
  python main.py --state TX --max-firms 100 --max-pages 10
  python main.py --fresh           # ignore checkpoint
"""
import argparse
import asyncio
import json
import logging
import sys
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from config import CONFIG, Config
from data_cleaner import build_lead, dedupe, now
from directory_scraper import find_next_page, parse_listing_page
from excel_exporter import export_workbook
from fetcher import Fetcher
from models import Lead, Listing
from profile_scraper import parse_profile
from website_crawler import crawl_site

log = logging.getLogger("main")


def setup_logging(cfg: Config):
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    logfile = cfg.log_dir / f"run_{datetime.now():%Y%m%d_%H%M%S}.log"
    logging.basicConfig(
        level=getattr(logging, cfg.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        handlers=[logging.FileHandler(logfile, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
    )
    return logfile


def load_checkpoint(cfg: Config) -> dict:
    p = cfg.checkpoint_path
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            log.warning("Checkpoint unreadable; starting fresh")
    return {"leads": {}, "errors": [], "counters": {}, "listings_seen": 0}


def save_checkpoint(cfg: Config, cp: dict):
    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    tmp = cfg.checkpoint_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cp, ensure_ascii=False), encoding="utf-8")
    tmp.replace(cfg.checkpoint_path)


async def discover(fetcher: Fetcher, cfg: Config, cp: dict):
    listings, seen, url, page = [], set(), cfg.listing_url(1), 1
    while url:
        if cfg.max_listing_pages and page > cfg.max_listing_pages:
            break
        res = await fetcher.get(url, "DIRECTORY")
        if not res.ok:
            log.error("Listing page failed: %s (%s)", url, res.error or res.status)
            break
        items = parse_listing_page(res.html, res.final_url or url)
        new = [i for i in items if i.profile_url not in seen]
        log.info("Listing page %d: %d firms (%d new)", page, len(items), len(new))
        cp["counters"]["listings_discovered"] = cp["counters"].get("listings_discovered", 0) + len(items)
        if not new:
            break
        for i in new:
            seen.add(i.profile_url)
            listings.append(i)
        if cfg.max_firms and len(listings) >= cfg.max_firms:
            break
        nxt = find_next_page(res.html, res.final_url or url, page)
        page += 1
        url = nxt or cfg.listing_url(page)  # fall back to ?page=N
    return listings[: cfg.max_firms] if cfg.max_firms else listings


async def process_listing(fetcher: Fetcher, cfg: Config, lst: Listing, cp: dict) -> Lead:
    c = cp["counters"]
    profile, perr = None, ""
    res = await fetcher.get(lst.profile_url, lst.name)
    if res.ok:
        c["profiles_opened"] = c.get("profiles_opened", 0) + 1
        profile = parse_profile(res.html, res.final_url or lst.profile_url)
    else:
        perr = f"profile_failed:{res.error or res.status}"

    website = (profile or {}).get("website") or lst.website_url
    site = None
    if website:
        c["websites_found"] = c.get("websites_found", 0) + 1
        site = await crawl_site(fetcher, cfg, website, lst.name)
        if site.ok:
            c["websites_crawled"] = c.get("websites_crawled", 0) + 1
    return build_lead(lst, profile, site, perr, lst.date_collected)


def make_stats(cfg, leads, removed, cp, errors, start, end):
    n = len(leads)
    return {
        "Total directory listings discovered": cp["counters"].get("listings_discovered", 0),
        "Unique firms identified": n,
        "Profiles successfully opened": cp["counters"].get("profiles_opened", 0),
        "Official websites found": cp["counters"].get("websites_found", 0),
        "Websites successfully crawled": cp["counters"].get("websites_crawled", 0),
        "Firms with business phone numbers": sum(1 for l in leads if l.business_phones),
        "Firms with any phone number": sum(1 for l in leads if l.phones),
        "Firms with explicitly identified mobile numbers": sum(1 for l in leads if l.mobiles),
        "Firms with email addresses": sum(1 for l in leads if l.emails),
        "Firms with full postal addresses": sum(1 for l in leads if l.full_address),
        "Firms with LinkedIn company links": sum(1 for l in leads if l.linkedin_company),
        "Duplicate records removed": removed,
        "Failed pages": len(errors),
        "Incomplete records (score < 80)": sum(1 for l in leads if l.completeness < 80),
        "Average completeness score": round(sum(l.completeness for l in leads) / n, 1) if n else 0,
        "Run start": start, "Run end": end,
        "Filters": f"state={cfg.state}; cpa_only={cfg.cpa_only}; service={cfg.service or '-'}; "
                   f"industry={cfg.industry or '-'}; keyword={cfg.keyword or '-'}",
    }


async def run(cfg: Config, fresh: bool = False):
    logfile = setup_logging(cfg)
    start = now()
    cp = {"leads": {}, "errors": [], "counters": {}} if fresh else load_checkpoint(cfg)
    cp.setdefault("counters", {})
    log.info("Run started | state=%s cpa=%s max_firms=%s | log=%s", cfg.state, cfg.cpa_only, cfg.max_firms, logfile)

    async with Fetcher(cfg) as fetcher:
        listings = await discover(fetcher, cfg, cp)
        log.info("Discovered %d unique listings", len(listings))
        todo = [l for l in listings if l.profile_url not in cp["leads"]]
        log.info("%d already done (resume), %d to process", len(listings) - len(todo), len(todo))

        for idx, lst in enumerate(todo, 1):
            try:
                lead = await process_listing(fetcher, cfg, lst, cp)
                cp["leads"][lst.profile_url] = lead.to_dict()
                log.info("[%d/%d] %s | score=%d | %s", idx, len(todo), lead.company_name,
                         lead.completeness, lead.collection_status)
            except Exception as e:  # one bad firm must never stop the run
                log.exception("Unhandled error for %s", lst.name)
                fetcher.errors.append({"Company": lst.name, "URL": lst.profile_url,
                                       "Error Category": f"unhandled:{type(e).__name__}", "HTTP Status": "",
                                       "Attempts": 1, "Timestamp": now(), "Retry Eligible": "Yes"})
            if idx % cfg.checkpoint_every == 0:
                cp["errors"] += fetcher.errors
                fetcher.errors = []
                save_checkpoint(cfg, cp)
        cp["errors"] += fetcher.errors

    leads = [Lead(**d) for d in cp["leads"].values()]
    leads, removed = dedupe(leads)
    end = now()
    stats = make_stats(cfg, leads, removed, cp, cp["errors"], start, end)
    save_checkpoint(cfg, cp)
    export_workbook(cfg.output_path, leads, stats, cp["errors"])
    log.info("Saved %s (%d leads) and CSV", cfg.output_path, len(leads))
    for k, v in stats.items():
        log.info("  %s: %s", k, v)
    return leads, stats


def cli():
    ap = argparse.ArgumentParser(description="Accounting firm lead scraper")
    ap.add_argument("--test", action="store_true", help="small run: 5 firms, 1 listing page")
    ap.add_argument("--state"); ap.add_argument("--service"); ap.add_argument("--industry")
    ap.add_argument("--keyword"); ap.add_argument("--all-firms", action="store_true", help="include non-CPA")
    ap.add_argument("--max-firms", type=int); ap.add_argument("--max-pages", type=int)
    ap.add_argument("--max-site-pages", type=int); ap.add_argument("--output")
    ap.add_argument("--headed", action="store_true"); ap.add_argument("--fresh", action="store_true")
    a = ap.parse_args()

    cfg = CONFIG
    if a.test:
        cfg.max_firms, cfg.max_listing_pages = 5, 1
    if a.state: cfg.state = a.state.upper()
    if a.service is not None: cfg.service = a.service
    if a.industry is not None: cfg.industry = a.industry
    if a.keyword is not None: cfg.keyword = a.keyword
    if a.all_firms: cfg.cpa_only = False
    if a.max_firms is not None: cfg.max_firms = a.max_firms
    if a.max_pages is not None: cfg.max_listing_pages = a.max_pages
    if a.max_site_pages: cfg.max_website_pages = a.max_site_pages
    if a.output: cfg.output_filename = a.output
    if a.headed: cfg.headless = False
    asyncio.run(run(cfg, a.fresh))


if __name__ == "__main__":
    cli()
