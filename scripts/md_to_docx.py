"""Chuyển tài liệu Markdown của đồ án sang .docx (GĐ13.5) — không cần pandoc.

    server\\.venv\\Scripts\\python.exe scripts\\md_to_docx.py               # tạo lại mọi .docx có .md cùng tên
    server\\.venv\\Scripts\\python.exe scripts\\md_to_docx.py a.md b.md     # chỉ các tệp chỉ định

Hỗ trợ: tiêu đề #…######, đoạn văn, **đậm**, *nghiêng*, `mã`, [liên kết](url), <br>, danh sách - / 1., trích dẫn >,
bảng GFM (kể cả \\| trong ô), khối mã ``` (mermaid / plantuml giữ dạng mã), ảnh ![](đường_dẫn) nhúng nếu tệp tồn tại, ---.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[2]          # E:\PTTKHT
BODY_FONT, CODE_FONT = "Times New Roman", "Consolas"
INLINE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\*[^*\s][^*]*\*|\[[^\]]+\]\([^)]+\)|<br\s*/?>)")


def _shade(cell_or_par, hex_color: str) -> None:
    el = cell_or_par._tc.get_or_add_tcPr() if hasattr(cell_or_par, "_tc") else cell_or_par._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_color)
    el.append(shd)


def add_inline(par, text: str, *, bold: bool = False, size: float | None = None) -> None:
    text = text.replace("\\|", "|").replace("&nbsp;", " ")
    for part in INLINE.split(text):
        if not part:
            continue
        if re.fullmatch(r"<br\s*/?>", part):
            par.add_run().add_break()
            continue
        run_text, b, i, code = part, bold, False, False
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            run_text, b = part[2:-2], True
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            run_text, code = part[1:-1], True
        elif part.startswith("[") and "](" in part and part.endswith(")"):
            run_text = part[1:part.index("](")]
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            run_text, i = part[1:-1], True
        if "**" in run_text and not code and run_text != part:   # lồng: *nghiêng **đậm*** (không lặp vô hạn)
            add_inline(par, run_text, bold=b, size=size)
            continue
        r = par.add_run(run_text)
        r.bold, r.italic = b, i
        if code:
            r.font.name = CODE_FONT
            r.font.color.rgb = RGBColor(0x9A, 0x34, 0x12)
        if size:
            r.font.size = Pt(size)


def add_table(doc: Document, rows: list[list[str]]) -> None:
    header, body = rows[0], [r for r in rows[2:]] if len(rows) > 1 and re.fullmatch(r"[\s:|-]+", "|".join(rows[1])) else rows[1:]
    ncol = len(header)
    t = doc.add_table(rows=1, cols=ncol)
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    for j, h in enumerate(header):
        cell = t.rows[0].cells[j]
        cell.paragraphs[0].text = ""
        add_inline(cell.paragraphs[0], h.strip(), bold=True, size=10)
        _shade(cell, "FCE7C8")
    for r in body:
        cells = t.add_row().cells
        for j in range(ncol):
            add_inline(cells[j].paragraphs[0], (r[j] if j < len(r) else "").strip(), size=10)
    doc.add_paragraph()


def split_row(line: str) -> list[str]:
    line = line.strip().strip("|")
    out, cur, i = [], "", 0
    while i < len(line):
        if line[i] == "\\" and i + 1 < len(line) and line[i + 1] == "|":
            cur += "\\|"
            i += 2
            continue
        if line[i] == "|":
            out.append(cur)
            cur = ""
        else:
            cur += line[i]
        i += 1
    out.append(cur)
    return out


def convert(md_path: Path) -> Path:
    lines = md_path.read_text(encoding="utf-8").splitlines()
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name, st.font.size = BODY_FONT, Pt(12)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)
    for sec in doc.sections:
        sec.left_margin = sec.right_margin = Cm(2)
        sec.top_margin = sec.bottom_margin = Cm(2)
    i, table_buf = 0, []
    while i < len(lines):
        line = lines[i]
        if table_buf and not line.strip().startswith("|"):
            add_table(doc, table_buf)
            table_buf = []
        s = line.strip()
        if s.startswith("```"):
            lang = s[3:].strip()
            code = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            if lang in ("mermaid", "plantuml"):
                cap = doc.add_paragraph()
                add_inline(cap, f"*Sơ đồ ({lang}) — xem bản hiển thị trong tệp .md / thư mục diagrams:*", size=10)
            p = doc.add_paragraph()
            _shade(p, "F3F4F6")
            r = p.add_run("\n".join(code))
            r.font.name, r.font.size = CODE_FONT, Pt(8.5)
        elif s.startswith("|"):
            table_buf.append(split_row(s))
        elif m := re.match(r"^(#{1,6})\s+(.*)", s):
            level = len(m.group(1))
            h = doc.add_heading(level=min(level, 4) if level > 1 else 0)
            add_inline(h, m.group(2))
        elif m := re.match(r"^!\[([^\]]*)\]\(([^)]+)\)", s):
            img = (md_path.parent / m.group(2)).resolve()
            if not img.is_file():                    # đường dẫn tương đối lệch thư mục ⇒ tìm theo tên tệp trong đồ án
                img = next((p for p in ROOT.rglob(Path(m.group(2)).name) if "rtsms" not in p.parts), img)
            if img.is_file():
                doc.add_picture(str(img), width=Cm(16))
                cap = doc.add_paragraph()
                add_inline(cap, f"*{m.group(1)}*", size=10)
            else:
                add_inline(doc.add_paragraph(), f"[Hình: {m.group(1)}]")
        elif re.fullmatch(r"-{3,}|\*{3,}", s):
            p = doc.add_paragraph()
            p.add_run("─" * 40).font.color.rgb = RGBColor(0xCB, 0xD5, 0xE1)
        elif s.startswith(">"):
            p = doc.add_paragraph(style="Intense Quote" if "Intense Quote" in doc.styles else None)
            add_inline(p, s.lstrip("> ").strip())
        elif m := re.match(r"^(\s*)[-*+]\s+(.*)", line):
            p = doc.add_paragraph(style="List Bullet 2" if len(m.group(1)) >= 2 else "List Bullet")
            add_inline(p, m.group(2))
        elif m := re.match(r"^(\s*)\d+[.)]\s+(.*)", line):
            p = doc.add_paragraph(style="List Number")
            add_inline(p, m.group(2))
        elif s:
            add_inline(doc.add_paragraph(), s)
        i += 1
    if table_buf:
        add_table(doc, table_buf)
    out = md_path.with_suffix(".docx")
    doc.save(out)
    return out


def main(args: list[str]) -> None:
    targets = [Path(a).resolve() for a in args] or sorted(
        p.with_suffix(".md") for p in ROOT.rglob("*.docx")
        if "rtsms" not in p.parts and not p.name.startswith("~$") and p.with_suffix(".md").exists())
    for md in targets:
        out = convert(md)
        print(f"✔ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
