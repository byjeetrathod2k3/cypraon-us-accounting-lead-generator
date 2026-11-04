"""Central configuration. Every value can be overridden via environment / .env."""
import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:  # dotenv optional
    pass


def _b(name: str, default: bool) -> bool:
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes")


def _i(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass
class Config:
    base_url: str = "https://accountingnearyou.com"
    state: str = os.getenv("STATE", "CA")
    cpa_only: bool = _b("CPA_ONLY", True)
    service: str = os.getenv("SERVICE", "")
    industry: str = os.getenv("INDUSTRY", "")
    keyword: str = os.getenv("KEYWORD", "")

    max_firms: int = _i("MAX_FIRMS", 10)            # 0 = unlimited
    max_listing_pages: int = _i("MAX_LISTING_PAGES", 2)  # 0 = unlimited
    max_website_pages: int = _i("MAX_WEBSITE_PAGES", 6)

    timeout_s: int = _i("TIMEOUT_S", 25)
    retries: int = _i("RETRIES", 3)
    request_delay: float = _f("REQUEST_DELAY", 1.5)
    concurrency: int = _i("CONCURRENCY", 3)
    headless: bool = _b("HEADLESS", True)
    use_playwright_fallback: bool = _b("PLAYWRIGHT_FALLBACK", True)
    respect_robots: bool = _b("RESPECT_ROBOTS", True)

    checkpoint_every: int = _i("CHECKPOINT_EVERY", 5)
    output_dir: Path = Path(os.getenv("OUTPUT_DIR", "output"))
    output_filename: str = os.getenv("OUTPUT_FILENAME", "Accounting_CPA_Leads_US.xlsx")
    log_dir: Path = Path(os.getenv("LOG_DIR", "logs"))
    log_level: str = os.getenv("LOG_LEVEL", "INFO")

    user_agent: str = os.getenv(
        "USER_AGENT",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36 LeadResearchBot/1.0",
    )

    # Domains never treated as a firm's official website
    blocked_site_domains: tuple = (
        "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
        "linkedin.com", "accountingnearyou.com",
    )

    def listing_url(self, page: int = 1) -> str:
        from urllib.parse import urlencode
        params = {
            "q": self.keyword, "service": self.service, "industry": self.industry,
            "state": self.state,
        }
        if self.cpa_only:
            params["cpa"] = "1"
        if page > 1:
            params["page"] = str(page)
        return f"{self.base_url}/firms?{urlencode(params)}"

    @property
    def output_path(self) -> Path:
        return self.output_dir / self.output_filename

    @property
    def checkpoint_path(self) -> Path:
        return self.output_dir / "checkpoint.json"


CONFIG = Config()
