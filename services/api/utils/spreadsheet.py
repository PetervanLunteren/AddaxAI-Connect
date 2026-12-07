"""
Text in a downloaded sheet never starts a formula.

A lot of what the exports write is typed by a person or comes from a device:
a species name, a tag, camera notes, custom fields, a site name, a file name.
A spreadsheet program reads a cell that starts with `=`, `+`, `-` or `@` as a
formula, so such a text would run on the computer of whoever opens the file,
and a formula can show one thing while it sends other cells elsewhere
(addax-audit #12, finding 3).

Every writer of a CSV, TSV or XLSX file goes through this module, so there is
one rule and no export to forget. The rule sits at the output on purpose: it
covers every source at once, also text that was stored before it existed.
"""
import csv
from typing import Any, Iterable

# The characters OWASP lists for CSV injection.
# https://owasp.org/www-community/attacks/CSV_Injection
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r", "\n")


def safe_cell(value: Any) -> Any:
    """
    A value for a CSV or TSV cell. A text that could start a formula gets a
    single quote in front, which makes a spreadsheet program read it as text.

    Everything else comes back unchanged: numbers, and a text that is only a
    number, such as a custom field holding "-2", which cannot be a formula.
    """
    if not isinstance(value, str) or not value.startswith(FORMULA_STARTS):
        return value
    try:
        float(value)
    except ValueError:
        return "'" + value
    return value


class SafeCsvWriter:
    """csv.writer, with safe_cell on every cell. Use it wherever a download
    is written with the csv module."""

    def __init__(self, output, **kwargs) -> None:
        self._writer = csv.writer(output, **kwargs)

    def writerow(self, row: Iterable[Any]) -> None:
        self._writer.writerow([safe_cell(value) for value in row])

    def writerows(self, rows: Iterable[Iterable[Any]]) -> None:
        for row in rows:
            self.writerow(row)


def write_xlsx_rows(ws, rows: Iterable[Iterable[Any]]) -> None:
    """
    Write rows to an openpyxl sheet, from its first row down.

    openpyxl stores a text that starts with `=` as a formula. Such a cell is
    set back to text here. An XLSX cell has a type, so no quote is needed
    and the value stays exactly as it was typed. The exports never write a
    formula on purpose.

    Cell by cell and not with ws.append: finding the row that append just
    wrote makes openpyxl walk the whole sheet, for every row.
    """
    for row_number, row in enumerate(rows, start=1):
        for column_number, value in enumerate(row, start=1):
            cell = ws.cell(row=row_number, column=column_number, value=value)
            if cell.data_type == "f":
                cell.data_type = "s"
