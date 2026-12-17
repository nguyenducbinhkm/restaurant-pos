"""IReportExporter — xuất báo cáo PDF (ReportLab) & Excel (openpyxl) cho UC-20 (BC-20)."""
from __future__ import annotations

import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


@dataclass
class ReportDTO:
    title: str
    columns: list[str]
    rows: list[list[Any]]
    subtitle: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    exported_by: str = ""


class IReportExporter(ABC):
    @abstractmethod
    def export_pdf(self, report: ReportDTO, template_code: str = "BC-20") -> bytes: ...

    @abstractmethod
    def export_excel(self, report: ReportDTO, sheet_name: str = "BaoCao") -> bytes: ...


def _fmt(v: Any) -> str:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"{v:,.0f}".replace(",", ".")
    return "" if v is None else str(v)


class ReportExporter(IReportExporter):
    def __init__(self, font_path: str | None = None) -> None:
        self.font = "Helvetica"
        if font_path and Path(font_path).exists():   # font TTF có dấu tiếng Việt (vd Arial của Windows)
            pdfmetrics.registerFont(TTFont("VN", font_path))
            self.font = "VN"

    def export_pdf(self, report: ReportDTO, template_code: str = "BC-20") -> bytes:
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4), title=report.title)
        styles = getSampleStyleSheet()
        for s in ("Title", "Normal"):
            styles[s].fontName = self.font
        story = [Paragraph(f"{report.title} ({template_code})", styles["Title"])]
        if report.subtitle:
            story.append(Paragraph(report.subtitle, styles["Normal"]))
        for k, v in report.summary.items():
            story.append(Paragraph(f"<b>{k}:</b> {_fmt(v)}", styles["Normal"]))
        story.append(Spacer(1, 12))
        data = [report.columns] + [[_fmt(c) for c in row] for row in report.rows]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), self.font),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D97706")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ]))
        story.append(table)
        if report.exported_by:
            story += [Spacer(1, 12), Paragraph(f"Người xuất: {report.exported_by}", styles["Normal"])]
        doc.build(story)
        return buf.getvalue()

    def export_excel(self, report: ReportDTO, sheet_name: str = "BaoCao") -> bytes:
        wb = Workbook()
        ws = wb.active
        ws.title = sheet_name[:31]
        ws.append([report.title])
        ws["A1"].font = Font(bold=True, size=14)
        if report.subtitle:
            ws.append([report.subtitle])
        for k, v in report.summary.items():
            ws.append([k, v])
        ws.append([])
        header_row = ws.max_row + 1
        ws.append(report.columns)
        for cell in ws[header_row]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="D97706")
            cell.alignment = Alignment(horizontal="center")
        for row in report.rows:
            ws.append(row)
        for i, col in enumerate(report.columns, start=1):
            width = max([len(str(col))] + [len(_fmt(r[i - 1])) for r in report.rows if len(r) >= i])
            ws.column_dimensions[get_column_letter(i)].width = min(max(width + 2, 10), 50)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
