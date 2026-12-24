"""Stream CSV or build an on-disk, bounded-memory Excel workbook."""

import csv
from io import StringIO
from tempfile import TemporaryFile

import xlsxwriter

FIELDS = ("code", "name", "department", "device", "raw", "at", "direction",
          "correction", "reason", "id")
TITLES = ("Employee ID", "Name", "Department", "Device", "Original time", "UTC time",
          "Verified direction", "Local correction (UTC)", "Reason", "Event ID")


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


DAILY_COLUMNS = (
    ("sno", "S.No", 6, "left"),
    ("date", "Date", 12, "left"),
    ("employee", "Employee", 24, "left"),
    ("punch_in", "Punch In", 10, "center"),
    ("punch_out", "Punch Out", 10, "center"),
    ("gross_duration", "Gross Duration", 11, "center"),
    ("break_duration", "Break", 9, "center"),
    ("surplus", "Surplus", 9, "center"),
    ("shortfall", "Shortfall", 9, "center"),
    ("net_duration", "Net Duration", 11, "center"),
    ("working_hour_status", "Working Hour Status", 22, "center"),
    ("attendance_status", "Attendance Status", 16, "left"),
    ("remarks", "Remarks", 34, "left"),
    ("punch_status", "Punch Status", 13, "left"),
)

BAND_COLORS = {
    "meets": "#C8E6C9",
    "needs_attention": "#F7C6CE",
    "exceeds": "#FCE89C",
    "missed_out": "#E5E7EB",
    "absent": "#F3F4F6",
}


def export_daily_report_xlsx(report: dict):
    """Build a styled daily attendance summary workbook matching the report layout."""
    handle = TemporaryFile()
    try:
        with xlsxwriter.Workbook(handle, {"strings_to_formulas": False, "strings_to_urls": False}) as book:
            sheet = book.add_worksheet("Attendance (daily)")
            sheet.set_landscape()
            sheet.fit_to_pages(1, 0)
            sheet.freeze_panes(3, 0)

            for col_idx, (_, _, width, _) in enumerate(DAILY_COLUMNS):
                sheet.set_column(col_idx, col_idx, width)

            title_fmt = book.add_format({
                "font_name": "Arial",
                "font_size": 14,
                "font_color": "#1F2937",
                "valign": "vcenter",
                "align": "left",
            })
            legend_text_fmt = book.add_format({
                "font_name": "Arial",
                "font_size": 10,
                "font_color": "#1F2937",
                "valign": "vcenter",
                "align": "left",
            })
            swatch_formats = {
                band: book.add_format({
                    "bg_color": color,
                    "border": 1,
                    "border_color": "#6B7280",
                })
                for band, color in BAND_COLORS.items()
            }

            sheet.set_row(0, 24)
            sheet.set_row(1, 8)
            sheet.set_row(2, 28)

            sheet.merge_range(0, 1, 0, 2, "Attendance (daily)", title_fmt)
            sheet.write(0, 3, "", swatch_formats["meets"])
            sheet.merge_range(0, 4, 0, 5, "7:45 - 8:15 Hours", legend_text_fmt)
            sheet.write(0, 6, "", swatch_formats["needs_attention"])
            sheet.merge_range(0, 7, 0, 8, "Less Than 7:45 Hours", legend_text_fmt)
            sheet.write(0, 9, "", swatch_formats["exceeds"])
            sheet.merge_range(0, 10, 0, 11, "Greater Than 8:15 Hours", legend_text_fmt)
            if report.get("as_of"):
                sheet.merge_range(0, 12, 0, 13, f"Calculated as of {report['as_of']}", legend_text_fmt)

            header_formats = {}
            for align in ("left", "center"):
                header_formats[align] = book.add_format({
                    "font_name": "Arial",
                    "font_size": 10,
                    "bold": True,
                    "font_color": "#FFFFFF",
                    "bg_color": "#005F5F",
                    "text_wrap": True,
                    "valign": "vcenter",
                    "align": align,
                    "border": 1,
                    "border_color": "#004747",
                })

            for col_idx, (_, title, _, align) in enumerate(DAILY_COLUMNS):
                sheet.write(2, col_idx, title, header_formats[align])

            cell_formats = {}
            for band, bg_color in BAND_COLORS.items():
                for align in ("left", "center"):
                    cell_formats[(band, align)] = book.add_format({
                        "font_name": "Arial",
                        "font_size": 10,
                        "font_color": "#111827",
                        "bg_color": bg_color,
                        "text_wrap": True,
                        "valign": "vcenter",
                        "align": align,
                        "bottom": 1,
                        "bottom_color": "#E5E7EB",
                    })

            for row_offset, row in enumerate(report.get("rows", []), start=3):
                band = row.get("band", "needs_attention")
                if band not in BAND_COLORS:
                    band = "needs_attention"
                for col_idx, (field, _, _, align) in enumerate(DAILY_COLUMNS):
                    sheet.write(row_offset, col_idx, row.get(field, ""), cell_formats[(band, align)])

        handle.seek(0)
    except Exception:
        handle.close()
        raise
    return _file(handle)
