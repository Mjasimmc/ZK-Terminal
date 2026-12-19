"""Stream CSV or build an on-disk, bounded-memory Excel workbook."""

import csv
from io import StringIO
from tempfile import TemporaryFile

import xlsxwriter

FIELDS = ("code", "name", "department", "device", "raw", "at", "punch", "status", "direction",
          "correction", "reason", "id")
TITLES = ("Employee ID", "Name", "Department", "Device", "Original time", "UTC time", "Punch",
          "Status", "Verified direction", "Local correction (UTC)", "Reason", "Event ID")


def _csv(rows):
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(TITLES)
    yield "\ufeff" + buffer.getvalue()
    for row in rows:
        buffer.seek(0)
        buffer.truncate()
        values = (row[k] for k in FIELDS)
        writer.writerow(["'" + v if isinstance(v, str) and v.lstrip().startswith(("=", "+", "-", "@")) else v
                         for v in values])
        yield buffer.getvalue()


def _file(handle):
    with handle:
        while block := handle.read(65536):
            yield block


def export_stream(rows, kind):
    if kind == "csv":
        return _csv(rows)
    handle = TemporaryFile()
    try:
        with xlsxwriter.Workbook(handle, {"constant_memory": True, "strings_to_formulas": False,
                                          "strings_to_urls": False}) as book:
            bold = book.add_format({"bold": True, "bg_color": "#D1FAE5"})

            def next_sheet():
                sheet = book.add_worksheet()
                sheet.freeze_panes(1, 0)
                sheet.set_column(0, len(FIELDS) - 1, 24)
                sheet.write_row(0, 0, TITLES, bold)
                return sheet

            sheet = next_sheet()
            for i, row in enumerate(rows):
                index = i % 1048575
                if i and not index:
                    sheet = next_sheet()
                sheet.write_row(index + 1, 0, [row[k] for k in FIELDS])
        handle.seek(0)
    except Exception:
        handle.close()
        raise
    return _file(handle)
