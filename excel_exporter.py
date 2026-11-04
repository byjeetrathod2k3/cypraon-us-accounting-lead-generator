"""Excel (3 sheets) + CSV export."""
from pathlib import Path
from typing import Dict, List

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from models import COLUMNS, URL_COLUMNS, Lead

HEADER_FILL = PatternFill("solid", fgColor="1F4E3D")
WIDTHS = {"Company Description": 60, "Services": 40, "Industries Served": 30, "Full Address": 40,
          "Phone Numbers": 28, "Phone Types": 36, "Email Addresses": 34, "Source Page URLs": 50,
          "Missing Fields": 36, "Error Notes": 40, "Company Name": 30, "Additional Office Addresses": 40}
TEXT_COLS = {"Phone Numbers", "Mobile Numbers", "Business Phone Numbers", "Phone Types", "ZIP Code"}
WRAP_COLS = {"Company Description", "Services", "Full Address", "Missing Fields", "Error Notes",
             "Source Page URLs", "Industries Served"}


def leads_dataframe(leads: List[Lead]) -> pd.DataFrame:
    rows = [{hdr: str(getattr(l, attr)) if attr != "completeness" else l.completeness
             for attr, hdr in COLUMNS} for l in leads]
    return pd.DataFrame(rows, columns=[h for _, h in COLUMNS])


def _style(ws, df, hyperlinks=True):
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = HEADER_FILL
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, col in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = WIDTHS.get(col, 22)
        for cell in ws[get_column_letter(i)][1:]:
            if col in TEXT_COLS:
                cell.number_format = "@"
            if col in WRAP_COLS:
                cell.alignment = Alignment(wrap_text=True, vertical="top")
            if hyperlinks and col in URL_COLUMNS and cell.value and str(cell.value).startswith("http"):
                first = str(cell.value).split(",")[0].strip()
                cell.hyperlink = first
                cell.font = Font(color="0563C1", underline="single")


def build_summary(stats: Dict) -> pd.DataFrame:
    return pd.DataFrame([{"Metric": k, "Value": v} for k, v in stats.items()])


def export_workbook(path: Path, leads: List[Lead], stats: Dict, errors: List[Dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    df = leads_dataframe(leads)
    err_cols = ["Company", "URL", "Error Category", "HTTP Status", "Attempts", "Timestamp", "Retry Eligible"]
    edf = pd.DataFrame(errors, columns=err_cols)
    sdf = build_summary(stats)
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        df.to_excel(xw, sheet_name="All Leads", index=False)
        sdf.to_excel(xw, sheet_name="Scraping Summary", index=False)
        edf.to_excel(xw, sheet_name="Errors and Retry Queue", index=False)
        _style(xw.sheets["All Leads"], df)
        _style(xw.sheets["Scraping Summary"], sdf, hyperlinks=False)
        xw.sheets["Scraping Summary"].column_dimensions["A"].width = 46
        xw.sheets["Scraping Summary"].column_dimensions["B"].width = 30
        _style(xw.sheets["Errors and Retry Queue"], edf, hyperlinks=False)
    df.to_csv(path.with_suffix(".csv"), index=False, encoding="utf-8-sig")
