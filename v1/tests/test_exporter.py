"""Unit tests for exporter.py."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from openpyxl import load_workbook
from exporter import export
from parsers import COLUMNS


def _sample_rows(n: int = 3) -> list[dict]:
    rows = []
    for i in range(n):
        row = {c: None for c in COLUMNS}
        row["listing_id"] = 1000 + i
        row["title"] = f"Unit {i}"
        row["price_sgd"] = 1_000_000 + i * 50_000
        row["price_psf"] = 1200.0 + i
        row["bedrooms"] = 3
        row["bathrooms"] = 2
        row["is_verified"] = True
        row["is_new_project"] = False
        row["page_scraped"] = 1
        rows.append(row)
    return rows


def test_creates_file():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(_sample_rows(), path)
        assert os.path.exists(path)


def test_sheets_present():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(_sample_rows(), path)
        wb = load_workbook(path)
        assert "Listings" in wb.sheetnames
        assert "Summary" in wb.sheetnames


def test_row_and_column_count():
    rows = _sample_rows(5)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(rows, path)
        wb = load_workbook(path)
        ws = wb["Listings"]
        assert ws.max_row == 6           # 1 header + 5 data
        assert ws.max_column == len(COLUMNS)


def test_header_values():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(_sample_rows(1), path)
        wb = load_workbook(path)
        ws = wb["Listings"]
        headers = [ws.cell(row=1, column=i).value for i in range(1, len(COLUMNS) + 1)]
        assert headers[0] == "Listing Id"
        assert headers[1] == "Title"


def test_bool_rendered_as_yes_no():
    rows = _sample_rows(1)
    rows[0]["is_verified"] = True
    rows[0]["is_new_project"] = False
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(rows, path)
        wb = load_workbook(path)
        ws = wb["Listings"]
        col_names = [ws.cell(row=1, column=i).value for i in range(1, len(COLUMNS) + 1)]
        verified_col = col_names.index("Is Verified") + 1
        new_proj_col = col_names.index("Is New Project") + 1
        assert ws.cell(row=2, column=verified_col).value == "Yes"
        assert ws.cell(row=2, column=new_proj_col).value == "No"


def test_summary_row_count():
    rows = _sample_rows(10)
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export(rows, path)
        wb = load_workbook(path)
        s = wb["Summary"]
        assert s["B1"].value == 10


def test_empty_rows():
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "out.xlsx")
        export([], path)
        assert os.path.exists(path)
        wb = load_workbook(path)
        assert wb["Listings"].max_row == 1  # header only
