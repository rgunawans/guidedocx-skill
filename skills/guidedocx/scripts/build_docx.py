#!/usr/bin/env python3
"""Builds the selected documents from the checked analysis files. Python 3.9+, python-docx.

  python build_docx.py <workdir> [--type user|admin|deployment]

Reads the outline of each document type that was selected at the start and writes the documents into <workdir>, never
into the repository. Nothing is written while a check of check_analysis.py fails. Colors come from templates/themes,
titles and page headers from templates/document-types; the layout follows references/docx-style-spec.md.
"""
import argparse
import os
import re
import sys
from pathlib import Path

import check_analysis as checks
import guidedocx_config as config
import guidedocx_tools as tools
from guidedocx_tools import NOT_DECLARED, ToolError

try:
    import docx
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Emu, Inches, Pt, RGBColor
except ImportError:
    docx = None

# {name: (primary, accent, soft tint, zebra row)}
THEMES = {t["name"]: tuple(t[c] for c in config.COLORS) for t in config.THEMES.values()}
CALLOUTS = {"screenshot": ("EFF6FF", "2563EB", "1E3A8A"), "note": ("FFFBEB", "D97706", "92400E"), "support": ("F0FDF4", "16A34A", "166534")}
PAGE_SIZES = {"Letter": (8.5, 11), "A4": (8.27, 11.69)}
MARGIN, FONT, CODE_FONT, TEXT, MUTED = 0.8, "Segoe UI", "Consolas", "1F2937", "64748B"
LABELS = {
    "en": {
        "application_name": "Application Name", "application_version": "Application Version", "document_title": "Document Title",
        "document_revision": "Document Revision", "document_date": "Document Date", "roles": "Target User Roles", "item": "Item", "value": "Value",
        "history": "Revision History", "date": "Date", "summary": "Summary of Changes", "author": "Author", "contents": "Contents",
        "page": "Page", "of": "of", "purpose": "Purpose", "access": "Required access", "open": "How to open", "steps": "Steps",
        "result": "Expected result", "message": "Message", "meaning": "Meaning and action", "note": "Note", "support": "Support",
        "feature": "Feature", "role": "Role", "menu": "Menu", "page_access": "Page", "data": "Data",
        "view": "View", "create": "Create", "edit": "Edit", "delete": "Delete",
        "CONFIRMED_ALLOW": "Yes", "CONFIRMED_DENY": "No", "CONDITIONAL": "Conditional", "UNKNOWN": "Not confirmed",
        "static_note": "This table comes from the access rules in the application. It was not tested by signing in with each role.",
        "mixed_note": "Cells marked * were tested by signing in with that role. The others come from the access rules in the application.",
        "conditions": "Conditions",
    },
    "id": {
        "application_name": "Nama Aplikasi", "application_version": "Versi Aplikasi", "document_title": "Judul Dokumen",
        "document_revision": "Revisi Dokumen", "document_date": "Tanggal Dokumen", "roles": "Peran Pengguna", "item": "Informasi", "value": "Isi",
        "history": "Riwayat Revisi", "date": "Tanggal", "summary": "Ringkasan Perubahan", "author": "Penyusun", "contents": "Daftar Isi",
        "page": "Halaman", "of": "dari", "purpose": "Tujuan", "access": "Akses yang diperlukan", "open": "Cara membuka", "steps": "Langkah",
        "result": "Hasil yang diharapkan", "message": "Pesan", "meaning": "Arti dan tindakan", "note": "Catatan", "support": "Bantuan",
        "feature": "Fitur", "role": "Peran", "menu": "Menu", "page_access": "Halaman", "data": "Data",
        "view": "Lihat", "create": "Tambah", "edit": "Ubah", "delete": "Hapus",
        "CONFIRMED_ALLOW": "Ya", "CONFIRMED_DENY": "Tidak", "CONDITIONAL": "Bersyarat", "UNKNOWN": "Belum dikonfirmasi",
        "static_note": "Tabel ini berasal dari aturan akses di aplikasi dan belum diuji dengan masuk sebagai setiap peran.",
        "mixed_note": "Sel bertanda * sudah diuji dengan masuk sebagai peran tersebut. Sel lain berasal dari aturan akses di aplikasi.",
        "conditions": "Ketentuan",
    },
}


def child(parent, tag, **attributes):
    element = OxmlElement(tag)
    for key, value in attributes.items():
        element.set(qn(f"w:{key}"), str(value))
    parent.append(element)
    return element


def shade(cell, fill):
    child(cell._tc.get_or_add_tcPr(), "w:shd", val="clear", color="auto", fill=fill)


def padding(cell, top, side):
    margins = child(cell._tc.get_or_add_tcPr(), "w:tcMar")
    for edge, value in (("top", top), ("left", side), ("bottom", top), ("right", side)):
        child(margins, f"w:{edge}", w=value, type="dxa")


def borders(table, **edges):
    """Replace the table borders; an edge that is not named has none."""
    properties = table._tbl.tblPr
    element = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        size, color = edges.get(edge, (0, "auto"))
        child(element, f"w:{edge}", val="single" if size else "nil", sz=size, space=0, color=color)
    # Word ignores table properties that are out of schema order: borders come before layout and cell margins.
    following = next((e for e in properties if e.tag in (qn("w:shd"), qn("w:tblLayout"), qn("w:tblCellMar"), qn("w:tblLook"))), None)
    if following is not None:
        following.addprevious(element)
    else:
        properties.append(element)


def field(paragraph, code):
    for kind, text in (("begin", None), (None, code), ("separate", None), ("text", "1"), ("end", None)):
        run = paragraph.add_run(text if kind == "text" else "")
        if kind in ("begin", "separate", "end"):
            child(run._r, "w:fldChar", fldCharType=kind)
        elif kind is None:
            instruction = child(run._r, "w:instrText")
            instruction.set(qn("xml:space"), "preserve")
            instruction.text = f" {text} "


def bookmark(number):
    return "_Toc" + number.strip(".").replace(".", "_")


class Guide:
    def __init__(self, outline, screenshots, matrix, evidence, image_folder, kind="user", default_theme="corporate-cobalt"):
        self.info, self.kind = outline["document"], kind
        language = "id" if re.match(r"(?i)(id\b|bahasa|indones)", self.info["language"]) else "en"
        self.t = {**LABELS[language], "header": config.DOCUMENT_TYPES[kind]["header"][language], **(self.info.get("labels") or {})}
        self.shots = {s["id"]: s for s in (screenshots or {}).get("screenshots", [])}
        self.matrix, self.images = matrix, image_folder
        self.names = {f["id"]: f["name"] for f in evidence["features"]}
        self.primary, self.accent, self.tint, self.zebra = config.find_theme(self.info.get("theme") or default_theme)
        size = self.info.get("page_size") or "Letter"
        if size not in PAGE_SIZES:
            raise ToolError(f"page_size must be one of: {', '.join(PAGE_SIZES)}")
        self.width = PAGE_SIZES[size][0] - 2 * MARGIN
        self.document = docx.Document()
        section = self.document.sections[0]
        section.page_width, section.page_height = (Inches(v) for v in PAGE_SIZES[size])
        for side in ("top_margin", "bottom_margin", "left_margin", "right_margin"):
            setattr(section, side, Inches(MARGIN))
        self.styles()
        self.header_footer(section)
        self.cover()
        self.contents(outline)
        for number, chapter in enumerate(outline["chapters"], 1):
            self.chapter(number, chapter)
        core = self.document.core_properties
        core.title = f"{self.info['application_name']} - {self.info['title']}"
        core.version, core.author = self.info["revision"], self.info.get("author") or ""
        core.comments = f"Application Version: {self.info['application_version']}"
        core.language = "id-ID" if language == "id" else self.info["language"][:20]

    # --- styles and page furniture

    def styles(self):
        for name, size, color, before, after in (("Normal", 10.5, TEXT, 0, 4), ("Heading 1", 14, self.primary, 18, 8), ("Heading 2", 11.5, "0F172A", 12, 4),
                                                 ("List Number", 10.5, TEXT, 0, 3), ("List Bullet", 10.5, TEXT, 0, 3)):
            style = self.document.styles[name]
            style.font.name, style.font.size, style.font.color.rgb = FONT, Pt(size), RGBColor.from_string(color)
            fonts = style.element.get_or_add_rPr().get_or_add_rFonts()
            for key in list(fonts.attrib):
                if "Theme" in key:
                    del fonts.attrib[key]
            for script in ("ascii", "hAnsi", "eastAsia", "cs"):
                fonts.set(qn(f"w:{script}"), FONT)
            style.paragraph_format.space_before, style.paragraph_format.space_after = Pt(before), Pt(after)
            style.paragraph_format.line_spacing = 1.15
            if name.startswith("Heading"):
                style.font.bold = True
                style.paragraph_format.keep_with_next = True
        edge = OxmlElement("w:pBdr")
        child(edge, "w:bottom", val="single", sz=8, space=4, color=self.primary)
        properties = self.document.styles["Heading 1"].element.get_or_add_pPr()
        properties.insert_element_before(edge, "w:shd", "w:spacing", "w:ind", "w:jc", "w:outlineLvl")


    def header_footer(self, section):
        section.different_first_page_header_footer = True
        header = section.header.paragraphs[0]
        header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        header.add_run(f"{self.info['application_name'].upper()} — {self.t['header']}")
        parts = [f"{self.t['document_revision']} {self.info['revision']}"]
        if self.info["application_version"] != NOT_DECLARED:
            parts.insert(0, f"{self.t['application_version']} {self.info['application_version']}")
        for footer in (section.footer, section.first_page_footer):
            line = footer.paragraphs[0]
            line.alignment = WD_ALIGN_PARAGRAPH.CENTER
            line.add_run("  •  ".join(parts) + f"  •  {self.t['page']} ")
            field(line, "PAGE")
            line.add_run(f" {self.t['of']} ")
            field(line, "NUMPAGES")
        for paragraph in (header, section.footer.paragraphs[0], section.first_page_footer.paragraphs[0]):
            for run in paragraph.runs:
                run.font.size, run.font.color.rgb = Pt(8.5), RGBColor.from_string(MUTED)

    # --- building blocks

    def rich(self, paragraph, text, size=None, color=None, bold=False):
        """**bold** everywhere; `code` only in a deployment guide, because a user guide may quote a label with backticks."""
        for piece in re.split(r"(\*\*.+?\*\*|`[^`]+`)" if self.kind == "deployment" else r"(\*\*.+?\*\*)", str(text)):
            if piece:
                strong, code = re.fullmatch(r"\*\*(.+)\*\*", piece), self.kind == "deployment" and re.fullmatch(r"`(.+)`", piece)
                run = paragraph.add_run((strong or code)[1] if strong or code else piece)
                run.bold = True if strong or bold else None
                if code:
                    run.font.name = CODE_FONT
                if size:
                    run.font.size = Pt(size)
                if color:
                    run.font.color.rgb = RGBColor.from_string(color)
        return paragraph

    def paragraph(self, text, label=None):
        paragraph = self.document.add_paragraph()
        if label:
            self.rich(paragraph, f"{label}: ", bold=True)
        return self.rich(paragraph, text)

    def gap(self, points=6):
        """Word joins tables that touch, so a small paragraph separates them."""
        paragraph = self.document.add_paragraph()
        paragraph.paragraph_format.space_after = Pt(0)
        paragraph.paragraph_format.line_spacing = Pt(points)

    def grid(self, rows, widths):
        """An unstyled fixed-width table; widths are shares of the printable width."""
        table = self.document.add_table(rows, len(widths))
        table.autofit, table.alignment = False, WD_TABLE_ALIGNMENT.CENTER
        for column, share in zip(table.columns, widths):
            column.width = Inches(self.width * share / sum(widths))
            for cell in column.cells:
                cell.width = column.width
        return table

    def table(self, header, rows, widths, size=9.5, side=110):
        table = self.grid(len(rows) + 1, widths)
        line = (4, "E2E8F0")
        borders(table, top=line, bottom=line, insideH=line)
        for index, (row, values) in enumerate(zip(table.rows, [header, *rows])):
            properties = row._tr.get_or_add_trPr()
            child(properties, "w:cantSplit")
            if index == 0:
                child(properties, "w:tblHeader")
            for cell, value in zip(row.cells, values):
                shade(cell, self.primary if index == 0 else self.zebra if index % 2 == 0 else "FFFFFF")
                padding(cell, 75, side)
                paragraph = cell.paragraphs[0]
                paragraph.paragraph_format.space_after = Pt(0)
                paragraph.paragraph_format.keep_with_next = index == 0
                self.rich(paragraph, value, size, "FFFFFF" if index == 0 else None, bold=index == 0)
        self.gap()

    def callout(self, kind, title, text):
        fill, edge, color = CALLOUTS[kind]
        table = self.grid(1, [1])
        borders(table, left=(24, edge))
        child(table.rows[0]._tr.get_or_add_trPr(), "w:cantSplit")
        cell = table.cell(0, 0)
        shade(cell, fill)
        padding(cell, 110, 160)
        self.rich(cell.paragraphs[0], title, 10, color, bold=True)
        cell.paragraphs[0].paragraph_format.space_after = Pt(2)
        body = cell.add_paragraph()
        body.paragraph_format.space_after = Pt(0)
        self.rich(body, text, 9.5)
        self.gap()

    def code(self, lines):
        table = self.grid(1, [1])
        borders(table, left=(24, self.accent))
        child(table.rows[0]._tr.get_or_add_trPr(), "w:cantSplit")
        cell = table.cell(0, 0)
        shade(cell, "F1F5F9")
        padding(cell, 90, 160)
        for index, line in enumerate(lines):
            paragraph = cell.add_paragraph() if index else cell.paragraphs[0]
            paragraph.paragraph_format.space_after = Pt(0)
            run = paragraph.add_run(line)
            run.font.name, run.font.size = CODE_FONT, Pt(9)
        self.gap()

    def numbered(self, items):
        """Each list gets its own numbering instance, so every procedure starts at 1."""
        numbering = self.document.part.numbering_part.element
        style = self.document.styles["List Number"].element
        source = numbering.num_having_numId(style.pPr.numPr.numId.val)
        number = numbering.add_num(source.abstractNumId.val)
        number.add_lvlOverride(ilvl=0).add_startOverride(1)
        for item in items:
            paragraph = self.rich(self.document.add_paragraph(style="List Number"), item)
            properties = paragraph._p.get_or_add_pPr().get_or_add_numPr()
            properties.get_or_add_ilvl().val = 0
            properties.get_or_add_numId().val = number.numId

    def screenshot(self, name):
        shot = self.shots[name]
        if shot["status"] == "PLACEHOLDER":
            title = shot.get("title") or self.names[shot["feature_id"]]
            self.callout("screenshot", f"[SCREENSHOT: {title}]", shot["placeholder"]["description"])
            return
        path = self.images / shot["filename"]
        if tools.sha256(path) != shot["sha256"]:
            raise ToolError(f"{shot['filename']} changed after it was checked; run check_analysis.py screenshots again")
        pixels = shot["image_size"]
        portrait = pixels["height"] > pixels["width"] * 1.2
        # 96 pixels per inch is natural size; a small dialog must not be enlarged until it blurs.
        width = 2.7 if portrait else min(6.3, self.width, pixels["width"] / 96)
        width = min(width, 7.0 * pixels["width"] / pixels["height"])
        paragraph = self.document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.paragraph_format.space_before = Pt(6)
        picture = paragraph.add_run().add_picture(str(path), width=Inches(width))
        picture._inline.docPr.set("descr", shot.get("title") or self.names[shot["feature_id"]])
        properties = picture._inline.graphic.graphicData.pic.spPr
        line = OxmlElement("a:ln")
        line.set("w", str(Emu(Pt(1))))
        fill = OxmlElement("a:solidFill")
        color = OxmlElement("a:srgbClr")
        color.set("val", "CBD5E1")
        fill.append(color)
        line.append(fill)
        properties.append(line)
        # Without room for the frame, Word cuts off its upper edge at the top of a page.
        room = OxmlElement("wp:effectExtent")
        for edge in "ltrb":
            room.set(edge, str(Pt(1)))
        picture._inline.extent.addnext(room)
        if shot.get("title"):
            paragraph.paragraph_format.keep_with_next = True
            caption = self.document.add_paragraph()
            caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
            caption.paragraph_format.space_after = Pt(8)
            self.rich(caption, shot["title"], 9, MUTED)

    # --- content

    def cover(self):
        info, t = self.info, self.t
        banner = self.grid(1, [1])
        borders(banner)
        cell = banner.cell(0, 0)
        shade(cell, self.primary)
        padding(cell, 220, 240)
        self.rich(cell.paragraphs[0], info["application_name"], 20, "FFFFFF", bold=True)
        self.rich(cell.add_paragraph(), info.get("tagline") or info["title"], 11, self.tint)
        self.gap(10)
        self.table((t["item"], t["value"]), [
            (t["application_name"], info["application_name"]), (t["application_version"], info["application_version"]),
            (t["document_title"], info["title"]), (t["document_revision"], info["revision"]), (t["document_date"], info["date"]),
            *([(t["roles"], ", ".join(info["roles"]))] if info.get("roles") else [])], [3, 7])
        self.rich(self.document.add_paragraph(), t["history"], 11.5, "0F172A", bold=True).paragraph_format.keep_with_next = True
        self.table((t["document_revision"], t["date"], t["application_version"], t["summary"], t["author"]),
                   [(h["revision"], h.get("date", "-"), h.get("application_version", "-"), h.get("summary", "-"), h.get("author", "-"))
                    for h in info["history"]], [1.4, 1.9, 1.8, 2.8, 2.1])

    def feature_title(self, item):
        return item.get("title") or self.names[item["feature_id"]]

    def contents(self, outline):
        """A Word table of contents with links. It has no page numbers (\\n), because only Word knows them and old ones would mislead."""
        entries = []
        for number, chapter in enumerate(outline["chapters"], 1):
            entries.append((f"{number}.", chapter["title"], 0))
            entries += [(f"{number}.{i}", self.feature_title(f), 0.3) for i, f in enumerate(chapter.get("features") or [], 1)]
        self.rich(self.document.add_paragraph(), self.t["contents"], 11.5, "0F172A", bold=True).paragraph_format.keep_with_next = True
        for index, (number, title, indent) in enumerate(entries):
            paragraph = self.document.add_paragraph()
            form = paragraph.paragraph_format
            form.space_after, form.left_indent = Pt(1), Inches(indent)
            form.tab_stops.add_tab_stop(Inches(indent + 0.35))
            if index == 0:
                child(paragraph.add_run()._r, "w:fldChar", fldCharType="begin")
                code = child(paragraph.add_run()._r, "w:instrText")
                code.set(qn("xml:space"), "preserve")
                code.text = ' TOC \\o "1-2" \\n \\h '
                child(paragraph.add_run()._r, "w:fldChar", fldCharType="separate")
            run = paragraph.add_run(f"{number}\t{title}")
            child(paragraph._p, "w:hyperlink", anchor=bookmark(number), history=1).append(run._r)
            if index == len(entries) - 1:
                child(paragraph.add_run()._r, "w:fldChar", fldCharType="end")

    def heading(self, number, title, level):
        paragraph = self.document.add_heading(f"{number} {title}", level)
        self.bookmarks = getattr(self, "bookmarks", 0) + 1
        start = OxmlElement("w:bookmarkStart")
        start.set(qn("w:id"), str(self.bookmarks))
        start.set(qn("w:name"), bookmark(number))
        paragraph.runs[0]._r.addprevious(start)
        child(paragraph._p, "w:bookmarkEnd", id=self.bookmarks)

    def chapter(self, number, chapter):
        self.heading(f"{number}.", chapter["title"], 1)
        for block in chapter.get("body") or []:
            kind = block["type"]
            if kind == "paragraph":
                self.paragraph(block["text"])
            elif kind == "note":
                support = chapter["type"] == "support"
                self.callout("support" if support else "note", block.get("title") or self.t["support" if support else "note"], block["text"])
            elif kind == "steps":
                self.numbered(block["items"])
            elif kind == "code":
                self.code(block["lines"])
            elif kind == "bullets":
                for item in block["items"]:
                    self.rich(self.document.add_paragraph(style="List Bullet"), item)
            elif kind == "table":
                self.table(block["header"], block["rows"], block.get("widths") or [1] * len(block["header"]))
            elif kind == "screenshot":
                self.screenshot(block["id"])
        if chapter["type"] == "roles":
            self.role_matrix()
        for index, feature in enumerate(chapter.get("features") or [], 1):
            self.feature(f"{number}.{index}", feature)

    def feature(self, number, item):
        t = self.t
        self.heading(number, self.feature_title(item), 2)
        for key, label in (("purpose", "purpose"), ("access", "access"), ("how_to_open", "open")):
            if item.get(key):
                self.paragraph(item[key], t[label])
        self.rich(self.document.add_paragraph(), t["steps"], bold=True).paragraph_format.keep_with_next = True
        self.numbered(item["steps"])
        if item.get("expected_result"):
            self.paragraph(item["expected_result"], t["result"])
        for name in item["screenshots"]:
            self.screenshot(name)
        if item.get("messages"):
            self.table((t["message"], t["meaning"]), [(m["text"], m.get("meaning", "-")) for m in item["messages"]], [1, 1])
        for note in item.get("notes") or []:
            self.callout("note", t["note"], note)

    def role_matrix(self):
        """Unknown permissions stay visible as not confirmed; they are never shown as a refusal."""
        t, operations, rows, conditions, tested = self.t, [], [], [], []
        entries = [(f, p) for f in self.matrix["features"] for p in f["permissions"]]
        for _, permission in entries:
            operations += [o for o in permission.get("operations") or {} if o not in operations]
        operations.sort(key=lambda o: ("view", "create", "edit", "delete").index(o) if o in ("view", "create", "edit", "delete") else 9)
        # A column that was not identified for any role carries no information; one that needs verification does.
        columns = [("menu", "menu", t["menu"]), ("page", "page", t["page_access"]), *(("operation", o, t.get(o, o)) for o in operations), ("data", "data", t["data"])]
        table = [{name: cell for name, _, cell in checks.cells(p)} for _, p in entries]
        columns = [c for c in columns if any(row.get(c[1], {}).get("status", "NOT_IDENTIFIED") != "NOT_IDENTIFIED" for row in table)]
        for (feature, permission), found in zip(entries, table):
            row = [self.names[feature["feature_id"]], permission["role"]]
            for _, name, title in columns:
                cell = found.get(name) or {}
                text = t.get(cell.get("status"), t["UNKNOWN"])
                if cell.get("status") == "CONDITIONAL":
                    conditions.append(f"{row[0]}, {row[1]}, {title}: {cell['condition']}")
                if cell.get("basis") == "RUNTIME":
                    tested.append(name)
                    text += " *"
                row.append(text)
            rows.append(row)
        self.table((t["feature"], t["role"], *(c[2] for c in columns)), rows, [1.7, 1.4, *[1.2] * len(columns)],
                   *((8, 60) if len(columns) > 4 else ()))
        if conditions:
            self.rich(self.document.add_paragraph(), t["conditions"], bold=True).paragraph_format.keep_with_next = True
            for text in dict.fromkeys(conditions):
                self.rich(self.document.add_paragraph(style="List Bullet"), text)
        self.callout("note", t["note"], t["mixed_note" if tested else "static_note"])


def build(workdir, kind=None):
    """Path of the document of one type; without a type, of the first one that was selected."""
    if docx is None:
        raise ToolError("python-docx is not installed; ask the user before installing it")
    state = tools.load_state(workdir)
    kind, name = tools.select(state, kind)
    outline = checks.load(workdir, tools.typed(checks.OUTLINE, kind))
    results = checks.run(workdir, "all")
    problems = [f"{name}: {text}" for name, (found, _) in results.items() for text in found]
    if problems:
        raise ToolError("the analysis files are not consistent, no document was written:\n  " + "\n  ".join(problems))
    guide = Guide(outline, checks.load(workdir, checks.SCREENSHOTS, required=False), checks.load(workdir, checks.ROLES, required=False),
                  checks.load(workdir, checks.EVIDENCE, required=kind != "deployment") or {"features": []}, workdir / "screenshots",
                  kind, state["settings"]["documentation.theme"])
    path = workdir / name
    guide.document.save(str(path))
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--type", choices=config.KINDS, help="build only this document")
    args = parser.parse_args(argv)
    workdir = args.workdir.resolve()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.chdir(Path(__file__).resolve().parent)
    for kind in [args.type] if args.type else tools.load_state(workdir)["outputs"]:
        print(f"Document: {build(workdir, kind)}")
    return 0


if __name__ == "__main__":
    tools.run_main(main)
