"""FastAPI backend and SPA router for Cypraon US Accounting Lead Generator."""
import asyncio
import copy
import logging
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import CONFIG, Config
from data_cleaner import dedupe
from main import load_checkpoint, run as run_scraper
from models import Lead

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Cypraon LeadGen", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


class _RingLogHandler(logging.Handler):
    """Captures log lines into a bounded deque for live UI polling."""

    def __init__(self, buffer: deque):
        super().__init__()
        self.buffer = buffer

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.buffer.append(self.format(record))
        except Exception:
            pass


class RunManager:
    """Manages background scraper execution, progress logs, and last run stats."""

    def __init__(self) -> None:
        self.status: str = "idle"
        self.started_at: Optional[str] = None
        self.finished_at: Optional[str] = None
        self.error: Optional[str] = None
        self.stats: Dict[str, Any] = {}
        self.logs: deque = deque(maxlen=200)
        self._task: Optional[asyncio.Task] = None

    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def snapshot(self) -> Dict[str, Any]:
        cp = load_checkpoint(CONFIG)
        return {
            "status": "running" if self.is_running() else self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "error": self.error,
            "stats": self.stats,
            "counters": cp.get("counters", {}),
            "leads_in_checkpoint": len(cp.get("leads", {})),
            "errors_in_checkpoint": len(cp.get("errors", [])),
            "logs": list(self.logs),
        }

    async def start(self, cfg: Config, fresh: bool = False) -> None:
        if self.is_running():
            raise HTTPException(status_code=409, detail="A scraper run is already in progress.")

        self.status = "running"
        self.started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.finished_at = None
        self.error = None
        self.stats = {}
        self.logs.clear()

        handler = _RingLogHandler(self.logs)
        handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%H:%M:%S"))
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        async def _runner() -> None:
            try:
                _, stats = await run_scraper(cfg, fresh=fresh)
                self.stats = stats
                self.status = "completed"
            except Exception as exc:
                self.error = str(exc)
                self.status = "failed"
            finally:
                self.finished_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                root_logger.removeHandler(handler)

        self._task = asyncio.create_task(_runner())


RUN_MANAGER = RunManager()


class RunRequest(BaseModel):
    state: str = Field(default="CA", min_length=2, max_length=2)
    cpa_only: bool = True
    service: str = ""
    industry: str = ""
    keyword: str = ""
    max_firms: int = Field(default=10, ge=0, le=5000)
    max_pages: int = Field(default=2, ge=0, le=500)
    max_site_pages: int = Field(default=6, ge=1, le=20)
    fresh: bool = False
    test_mode: bool = False


def _load_leads() -> List[Lead]:
    cp = load_checkpoint(CONFIG)
    raw_leads = cp.get("leads", {}).values()
    leads = []
    for item in raw_leads:
        try:
            leads.append(Lead(**item))
        except TypeError:
            continue
    deduped, _ = dedupe(leads)
    return deduped


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok"}


@app.get("/api/overview")
def overview() -> Dict[str, Any]:
    cp = load_checkpoint(CONFIG)
    leads = _load_leads()
    total = len(leads)
    complete = sum(1 for l in leads if l.completeness >= 80)
    with_email = sum(1 for l in leads if l.emails)
    with_phone = sum(1 for l in leads if l.phones)
    with_linkedin = sum(1 for l in leads if l.linkedin_company)
    avg_score = round(sum(l.completeness for l in leads) / total, 1) if total else 0.0

    states: Dict[str, int] = {}
    for l in leads:
        st = (l.state or l.directory_location or "Unknown").strip() or "Unknown"
        states[st] = states.get(st, 0) + 1
    state_breakdown = [
        {"state": k, "count": v}
        for k, v in sorted(states.items(), key=lambda x: (-x[1], x[0]))[:8]
    ]

    recent = [l.to_dict() for l in list(reversed(leads))[:8]]
    return {
        "kpis": {
            "total_leads": total,
            "complete_leads": complete,
            "with_email": with_email,
            "with_phone": with_phone,
            "with_linkedin": with_linkedin,
            "avg_completeness": avg_score,
            "error_count": len(cp.get("errors", [])),
        },
        "state_breakdown": state_breakdown,
        "recent_leads": recent,
        "run": RUN_MANAGER.snapshot(),
    }


@app.get("/api/leads")
def list_leads(
    q: str = Query(default=""),
    state: str = Query(default=""),
    status: str = Query(default=""),
    min_score: int = Query(default=0, ge=0, le=100),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
) -> Dict[str, Any]:
    leads = _load_leads()
    ql = q.strip().lower()
    st_filter = state.strip().upper()
    status_filter = status.strip().lower()

    filtered = []
    for l in leads:
        if ql:
            haystack = " ".join([
                l.company_name, l.city, l.state, l.emails, l.phones,
                l.website, l.services, l.credentials,
            ]).lower()
            if ql not in haystack:
                continue
        if st_filter and (l.state or "").upper() != st_filter:
            continue
        if status_filter and (l.collection_status or "").lower() != status_filter:
            continue
        if l.completeness < min_score:
            continue
        filtered.append(l)

    available_states = sorted({(l.state or "").upper() for l in leads if l.state})
    total = len(filtered)
    start = (page - 1) * page_size
    items = [l.to_dict() for l in filtered[start : start + page_size]]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
        "states": available_states,
    }


@app.get("/api/leads/{lead_id}")
def get_lead(lead_id: str) -> Dict[str, Any]:
    for l in _load_leads():
        if l.lead_id == lead_id:
            return l.to_dict()
    raise HTTPException(status_code=404, detail="Lead not found")


@app.post("/api/runs", status_code=202)
async def start_run(req: RunRequest) -> Dict[str, Any]:
    cfg = copy.deepcopy(CONFIG)
    cfg.state = req.state.upper()
    cfg.cpa_only = req.cpa_only
    cfg.service = req.service.strip()
    cfg.industry = req.industry.strip()
    cfg.keyword = req.keyword.strip()
    cfg.max_website_pages = req.max_site_pages
    if req.test_mode:
        cfg.max_firms = 5
        cfg.max_listing_pages = 1
    else:
        cfg.max_firms = req.max_firms
        cfg.max_listing_pages = req.max_pages

    await RUN_MANAGER.start(cfg, fresh=req.fresh)
    return RUN_MANAGER.snapshot()


@app.get("/api/runs/status")
def run_status() -> Dict[str, Any]:
    return RUN_MANAGER.snapshot()


@app.get("/api/errors")
def list_errors() -> Dict[str, Any]:
    cp = load_checkpoint(CONFIG)
    errors = cp.get("errors", [])
    return {"items": list(reversed(errors)), "total": len(errors)}


@app.get("/api/exports")
def list_exports() -> Dict[str, Any]:
    out_dir = CONFIG.output_dir
    if not out_dir.exists():
        return {"items": []}
    files = []
    for p in sorted(out_dir.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_file() and p.suffix.lower() in (".xlsx", ".csv"):
            st = p.stat()
            files.append({
                "name": p.name,
                "size_bytes": st.st_size,
                "modified_at": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M:%S"),
                "ext": p.suffix.lower().lstrip("."),
            })
    return {"items": files}


@app.get("/api/exports/download/{filename}")
def download_export(filename: str) -> FileResponse:
    if Path(filename).name != filename or Path(filename).suffix.lower() not in (".xlsx", ".csv"):
        raise HTTPException(status_code=400, detail="Invalid export filename")
    target = (CONFIG.output_dir / filename).resolve()
    out_root = CONFIG.output_dir.resolve()
    if out_root not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="Export file not found")
    return FileResponse(path=str(target), filename=target.name)


def _serve_spa() -> HTMLResponse:
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="UI not built")
    return HTMLResponse(index_file.read_text(encoding="utf-8"))


@app.get("/")
@app.get("/runs")
@app.get("/leads")
@app.get("/leads/{lead_id}")
@app.get("/exports")
@app.get("/errors")
def spa_routes(lead_id: Optional[str] = None) -> HTMLResponse:
    return _serve_spa()
