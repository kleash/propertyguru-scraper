"""Excel export logic."""
import time
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from parsers import COLUMNS as parsers_columns

COL_WIDTHS = {
    "listing_id": 12, "title": 30, "full_address": 25, "district_code": 12,
    "district_name": 28, "region": 28, "unit_type": 22, "build_year_text": 18,
    "build_year": 10, "tenure_code": 12, "tenure": 20, "bedrooms": 10,
    "bathrooms": 10, "floor_area_sqft": 15, "price_sgd": 14, "price_pretty": 16,
    "price_psf_text": 16, "price_psf": 12, "nearest_mrt": 35, "is_verified": 11,
    "is_new_project": 14, "is_developer_listing": 18, "listing_status": 14,
    "posted_on": 14, "agent_name": 22, "agency_name": 30, "listing_url": 60,
    "page_scraped": 12,
}


def export(rows: list[dict], filename: str, filter_summary: str = "", extra_columns: list[str] | None = None):
    # commute / detail columns right after the title: they are what you sort by
    COLUMNS = [*parsers_columns[:2], *(extra_columns or []), *parsers_columns[2:]]
    wb = Workbook()
    ws = wb.active
    ws.title = "Listings"

    header_fill = PatternFill("solid", fgColor="C00000")
    header_font = Font(bold=True, color="FFFFFF", size=10)
    zebra_fill  = PatternFill("solid", fgColor="F9F0F0")

    for i, col in enumerate(COLUMNS, start=1):
        c = ws.cell(row=1, column=i, value=col.replace("_", " ").title())
        c.fill      = header_fill
        c.font      = header_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 30

    for r, row in enumerate(rows, start=2):
        for i, col in enumerate(COLUMNS, start=1):
            val = row.get(col)
            if isinstance(val, bool):
                val = "Yes" if val else "No"
            cell = ws.cell(row=r, column=i, value=val)
            if r % 2 == 0:
                cell.fill = zebra_fill

    for i, col in enumerate(COLUMNS, start=1):
        ws.column_dimensions[get_column_letter(i)].width = COL_WIDTHS.get(col, 15)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    s = wb.create_sheet("Summary")
    info = [
        ("Total Listings Scraped", len(rows)),
        ("Scrape Date", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Source", "PropertyGuru.com.sg"),
    ]
    if filter_summary:
        info.append(("Filters", filter_summary))
    for r, (k, v) in enumerate(info, start=1):
        s[f"A{r}"] = k
        s[f"B{r}"] = v
        s[f"A{r}"].font = Font(bold=True)
    s.column_dimensions["A"].width = 25
    s.column_dimensions["B"].width = 50

    wb.save(filename)
