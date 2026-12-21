"""The answer of the three table exports (routers/export.py, _table_response).

The observations, cameras and service visits downloads once each wrote their
own answer, and they drifted apart: only two CSVs had the byte order mark
Excel needs, and every workbook named its sheet "Observations"
(addax-audit #17, finding 3).
"""
import io
import sys
from datetime import date
from pathlib import Path

import pytest
from openpyxl import load_workbook

_api = Path(__file__).resolve().parents[2] / "services" / "api"
if str(_api) not in sys.path:
    sys.path.insert(0, str(_api))

from routers.export import _slugify, _table_response  # noqa: E402

HEADERS = ["species", "site_name"]
ROWS = [["Écureuil roux", "Bükk"]]


def _answer(format):
    return _table_response(HEADERS, ROWS, format, "cameras", "Cameras", "Parc des Écrins")


def test_csv_starts_with_the_byte_order_mark_excel_needs():
    response = _answer("csv")
    assert response.body.startswith(b"\xef\xbb\xbf")
    assert response.body.decode("utf-8-sig").splitlines()[1] == "Écureuil roux,Bükk"
    assert response.media_type == "text/csv; charset=utf-8"


def test_tsv_has_no_byte_order_mark():
    response = _answer("tsv")
    assert response.body.decode("utf-8").splitlines()[1] == "Écureuil roux\tBükk"
    assert response.media_type == "text/tab-separated-values; charset=utf-8"


def test_xlsx_names_the_sheet_after_its_table():
    sheet = load_workbook(io.BytesIO(_answer("xlsx").body)).active
    assert sheet.title == "Cameras"
    assert [cell.value for cell in sheet[2]] == ["Écureuil roux", "Bükk"]


@pytest.mark.parametrize("format", ["csv", "tsv", "xlsx"])
def test_the_file_name_has_the_table_the_project_and_the_day(format):
    disposition = _answer(format).headers["content-disposition"]
    slug = _slugify("Parc des Écrins")
    assert disposition == f'attachment; filename="cameras-{slug}-{date.today().isoformat()}.{format}"'
