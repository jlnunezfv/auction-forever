"""Save a table as CSV or as an Excel workbook (.xlsx).

The .xlsx file is written by hand (it is a zip of a few XML files), so no
extra library is needed. Money is written in gold, as a number, so Excel
can add it up and sort it.
"""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

# Column kinds (see gui.widgets.Col) written as numbers.
NUMBER_KINDS = {"int", "money", "pct", "signed", "trend", "rate", "days", "hours_dur", "num",
                "dur"}


def export_value(kind: str, value):
    """The value written for a cell: numbers stay numbers, money is in gold."""
    if value is None:
        return ""
    if kind == "money":
        return round(value / 10000, 4)
    if kind in NUMBER_KINDS and isinstance(value, (int, float)):
        return value
    return str(value)


def export_title(kind: str, title: str) -> str:
    if kind == "money":
        return f"{title} (gold)"
    if kind in ("pct", "signed", "trend"):
        return f"{title} (fraction)"
    return title


def table_rows(columns, rows, text=None) -> tuple[list[str], list[list]]:
    """columns: (key, title, kind); rows: dicts. Time columns use `text`
    (a function key, row -> shown text) when given."""
    header = [export_title(kind, title) for _key, title, kind in columns]
    body = []
    for row in rows:
        line = []
        for key, _title, kind in columns:
            if kind in NUMBER_KINDS or text is None:
                line.append(export_value(kind, row.get(key)))
            else:
                line.append(text(key, row))
        body.append(line)
    return header, body


def write_csv(path: Path, header: list[str], body: list[list]) -> None:
    # utf-8 with BOM so that Excel shows accents and symbols correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(header)
        writer.writerows(body)


def _col_name(i: int) -> str:
    name = ""
    i += 1
    while i:
        i, rest = divmod(i - 1, 26)
        name = chr(65 + rest) + name
    return name


def _cell(ref: str, value) -> str:
    if isinstance(value, bool):
        value = int(value)
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = escape(str(value))
    return f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def write_xlsx(path: Path, header: list[str], body: list[list], sheet: str = "Data") -> None:
    rows_xml = []
    for r, values in enumerate([header] + body, 1):
        cells = "".join(_cell(f"{_col_name(c)}{r}", v) for c, v in enumerate(values)
                        if v != "")
        rows_xml.append(f'<row r="{r}">{cells}</row>')
    sheet_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                 '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2"'
                 ' activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
                 f'<sheetData>{"".join(rows_xml)}</sheetData></worksheet>')
    files = {
        "[Content_Types].xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
            'relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
            'officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.'
            'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
            ' xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{escape(sheet[:31])}" sheetId="1" r:id="rId1"/></sheets>'
            '</workbook>',
        "xl/_rels/workbook.xml.rels":
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet_xml,
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in files.items():
            zf.writestr(name, content)


def save_table(path: Path, header: list[str], body: list[list]) -> None:
    """Write .xlsx or .csv depending on the file name."""
    path = Path(path)
    if path.suffix.lower() == ".xlsx":
        write_xlsx(path, header, body)
    else:
        write_csv(path, header, body)
