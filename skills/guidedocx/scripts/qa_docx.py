#!/usr/bin/env python3
"""Quality checks for the generated documents. Python 3.9+, python-docx; rendering uses what is installed.

  python qa_docx.py <workdir> [--type user|admin|deployment] [--no-render]

Checks the file, converts it to PDF (Microsoft Word or LibreOffice), renders pages to <workdir>/render
(PyMuPDF or pdftoppm), and writes <workdir>/analysis/qa-report.json. Tools are detected, never installed.
Someone still has to look at every page: the result goes into <workdir>/analysis/visual-review.json, which this
script prepares. An admin or deployment guide has files of its own: render-admin, qa-report.admin.json,
visual-review.admin.json. Exit 0 READY, 1 NOT READY, 2 NEEDS MANUAL INSPECTION; with several documents the worst counts.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit

import build_docx
import check_analysis as checks
import guidedocx_config as config
import guidedocx_tools as tools
from guidedocx_tools import ToolError, read_json
from inspect_project import write_json

SEVERITIES = ("CRITICAL", "HIGH", "MEDIUM", "LOW")
EMU = 914400


def body_blocks(document):
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    from docx.oxml.ns import qn
    for element in document.element.body:
        if element.tag == qn("w:p"):
            yield Paragraph(element, document)
        elif element.tag == qn("w:tbl"):
            yield Table(element, document)


# --- Technical checks: each returns [(severity, text)] ----------------------

def integrity(path):
    if not path.is_file():
        return [("CRITICAL", f"{path.name} does not exist")]
    try:
        with zipfile.ZipFile(path) as archive:
            damaged = archive.testzip()
            names = set(archive.namelist())
    except (zipfile.BadZipFile, zlib.error, EOFError) as error:
        return [("CRITICAL", f"not a readable DOCX archive: {error}")]
    if damaged:
        return [("CRITICAL", f"damaged part: {damaged}")]
    missing = {"[Content_Types].xml", "word/document.xml"} - names
    if missing:
        return [("CRITICAL", f"missing part: {', '.join(sorted(missing))}")]
    try:
        tools.open_docx(path)
    except ToolError:
        raise
    except Exception as error:  # python-docx raises lxml, KeyError and package errors for a corrupt document
        return [("CRITICAL", f"cannot be opened: {error}")]
    return []


def headings(document):
    return [(int(p.style.name.split()[-1]), p.text.strip()) for p in document.paragraphs if re.fullmatch(r"Heading \d", p.style.name)]


def required_sections(document, outline):
    found = [text for level, text in headings(document) if level == 1]
    wanted = [f"{n}. {c['title']}" for n, c in enumerate(outline["chapters"], 1)]
    if found == wanted:
        return []
    problems = [("HIGH", f"missing chapter: {t}") for t in wanted if t not in found]
    problems += [("HIGH", f"chapter not in the outline: {t}") for t in found if t not in wanted]
    return problems or [("HIGH", "chapters are not in the order of the outline")]


def heading_hierarchy(document):
    problems, last = [], 0
    for level, text in headings(document):
        if not text:
            problems.append(("MEDIUM", f"empty heading of level {level}"))
        if level > last + 1:
            problems.append(("MEDIUM", f"\"{text}\" jumps from level {last} to {level}"))
        last = level
    return problems


def page_geometry(document, outline):
    width, height = build_docx.PAGE_SIZES[outline["document"].get("page_size") or "Letter"]
    problems = []
    for section in document.sections:
        for name, wanted in (("page_width", width), ("page_height", height), *((f"{s}_margin", build_docx.MARGIN) for s in ("top", "bottom", "left", "right"))):
            actual = (getattr(section, name) or 0) / EMU
            if abs(actual - wanted) > 0.02:
                problems.append(("MEDIUM", f"{name.replace('_', ' ')} is {actual:.2f} in, expected {wanted} in"))
    return problems


def printable(document):
    section = document.sections[0]
    return section.page_width - section.left_margin - section.right_margin


def table_boundaries(document):
    from docx.oxml.ns import qn
    problems, limit = [], printable(document) + 0.03 * EMU
    for number, table in enumerate(document.tables, 1):
        grid = sum(int(c.get(qn("w:w")) or 0) for c in table._tbl.tblGrid) * 635
        rows = [sum(int(w.get(qn("w:w")) or 0) for w in tr.iter(qn("w:tcW")) if w.get(qn("w:type")) == "dxa") * 635 for tr in table._tbl.tr_lst]
        width = max([grid, *rows])
        if width > limit:
            problems.append(("HIGH", f"table {number} is {width / EMU:.2f} in wide, the printable width is {printable(document) / EMU:.2f} in"))
        if any(h.get(qn("w:hRule")) == "exact" for h in table._tbl.iter(qn("w:trHeight"))):
            problems.append(("HIGH", f"table {number} has a fixed row height, which cuts off longer text"))
    return problems


def images(document, outline, shots):
    from docx.image.image import Image
    from docx.oxml.ns import qn
    problems, count = [], 0
    for inline in document.element.body.iter(qn("wp:inline"), qn("wp:anchor")):
        for blip in inline.iter(qn("a:blip")):
            count += 1
            part = document.part.related_parts.get(blip.get(qn("r:embed")))
            if part is None:
                problems.append(("HIGH", f"image {count} is not embedded in the document"))
                continue
            try:
                image = Image.from_blob(part.blob)
            except Exception as error:  # any parser error means that Word cannot show it either
                problems.append(("HIGH", f"image {count} is damaged: {type(error).__name__}"))
                continue
            extent = inline.find(qn("wp:extent"))
            width, height = int(extent.get("cx")), int(extent.get("cy"))
            ratio = (width / height) / (image.px_width / image.px_height)
            if abs(ratio - 1) > 0.02:
                problems.append(("HIGH", f"image {count} is stretched by {abs(ratio - 1):.0%}"))
            if width > printable(document) + 0.03 * EMU:
                problems.append(("HIGH", f"image {count} is wider than the printable area"))
    used = [shots[n]["status"] for n in used_screenshots(outline) if n in shots]
    if count != used.count("VERIFIED"):
        problems.append(("HIGH", f"{count} images in the document, {used.count('VERIFIED')} verified screenshots in the outline"))
    boxes = sum(t.cell(0, 0).text.startswith("[SCREENSHOT:") for t in document.tables if len(t.rows) == len(t.columns) == 1)
    if boxes != used.count("PLACEHOLDER"):
        problems.append(("HIGH", f"{boxes} placeholder boxes in the document, {used.count('PLACEHOLDER')} in the outline"))
    return problems


def used_screenshots(outline):
    for chapter in outline["chapters"]:
        yield from (b["id"] for b in chapter.get("body") or [] if b["type"] == "screenshot")
        for feature in chapter.get("features") or []:
            yield from feature["screenshots"]


def hyperlinks(document):
    """Form of the address only: nothing is requested over the network."""
    from docx.oxml.ns import qn
    marks = {m.get(qn("w:name")) for m in document.element.body.iter(qn("w:bookmarkStart"))}
    problems = []
    for link in document.element.body.iter(qn("w:hyperlink")):
        anchor, target = link.get(qn("w:anchor")), link.get(qn("r:id"))
        if target:
            address = document.part.rels[target].target_ref if target in document.part.rels else ""
            parts = urlsplit(address)
            if parts.scheme not in ("http", "https", "mailto") or not (parts.netloc or parts.path):
                problems.append(("MEDIUM", f"invalid link address: {address or 'missing'}"))
        elif anchor not in marks:
            problems.append(("MEDIUM", f"link to a missing bookmark: {anchor}"))
    return problems


def page_numbering(document):
    from docx.oxml.ns import qn
    problems = []
    for section in document.sections:
        footers = [("footer", section.footer)] + ([("first page footer", section.first_page_footer)] if section.different_first_page_header_footer else [])
        for name, footer in footers:
            codes = " ".join(t.text or "" for t in footer._element.iter(qn("w:instrText"))).split()
            problems += [("HIGH", f"{name} has no {code} field") for code in ("PAGE", "NUMPAGES") if code not in codes]
    return problems


def empty_paragraphs(document):
    from docx.oxml.ns import qn
    from docx.table import Table
    problems, run = [], 0
    for block in body_blocks(document):
        empty = not isinstance(block, Table) and not block.text.strip() and not list(block._p.iter(qn("w:drawing"), qn("w:sectPr")))
        run = run + 1 if empty else 0
        if run == 2:
            problems.append(("MEDIUM", "several empty paragraphs in a row"))
    return problems


def typography(document, kind="user"):
    allowed = {document.styles["Normal"].font.name, build_docx.CODE_FONT if kind == "deployment" else None}
    base = document.styles["Normal"].font.name
    paragraphs = [*document.paragraphs, *(p for t in document.tables for row in t.rows for c in row.cells for p in c.paragraphs)]
    other = sorted({r.font.name for p in paragraphs for r in p.runs if r.font.name and r.font.name not in allowed})
    return [("MEDIUM", f"other fonts than {base}: {', '.join(other)}")] if other else []


def all_text(document):
    return "\n".join([*(p.text for p in document.paragraphs), *(c.text for t in document.tables for r in t.rows for c in r.cells)])


def leftovers(document, kind="user"):
    """A deployment guide may name files such as manage.py; the other guides may not."""
    text = all_text(document)
    found = [kind != "deployment" and checks.SOURCE_NAME.search(text), re.search(r"\*\*|\{\{|\bTODO\b|\bTBD\b|(?i:lorem ipsum)", text)]
    return [("MEDIUM", f"internal text in the guide: {m[0]}") for m in found if m]


# --- Rendering -------------------------------------------------------------

WORD_SCRIPT = """$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
try {
  $word.Visible = $false; $word.DisplayAlerts = 0; $word.AutomationSecurity = 3
  $document = $word.Documents.Open($env:GUIDEDOCX_IN, $false, $true, $false)
  $document.ExportAsFixedFormat($env:GUIDEDOCX_OUT, 17)
  $document.Close($false)
} finally { $word.Quit($false) }"""


def converters():
    """[(name, program)] of the installed DOCX to PDF converters, Word first because readers will open the guide in it."""
    found = []
    if sys.platform == "win32":
        import winreg
        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
            found.append(("Microsoft Word", shutil.which("powershell") or "powershell"))
        except OSError:
            pass
    usual = (r"C:\Program Files\LibreOffice\program\soffice.exe", "/Applications/LibreOffice.app/Contents/MacOS/soffice")
    office = shutil.which("soffice") or shutil.which("libreoffice") or next((p for p in usual if Path(p).is_file()), None)
    return found + ([("LibreOffice", office)] if office else [])


def convert(path, folder):
    """(pdf or None, converter or reason)."""
    reasons = []
    for name, program in converters():
        pdf = folder / f"{path.stem}.pdf"
        if name == "Microsoft Word":
            command = [program, "-NoProfile", "-NonInteractive", "-Command", WORD_SCRIPT]
        else:
            command = [program, f"-env:UserInstallation={(folder / 'office-profile').as_uri()}", "--headless", "--convert-to", "pdf", "--outdir", str(folder), str(path)]
        try:
            run = subprocess.run(command, capture_output=True, timeout=180, env={**os.environ, "GUIDEDOCX_IN": str(path), "GUIDEDOCX_OUT": str(pdf)})
        except (subprocess.TimeoutExpired, OSError) as error:
            reasons.append(f"{name}: {type(error).__name__}")
            continue
        if pdf.is_file() and pdf.stat().st_size:
            return pdf, name
        reasons.append(f"{name}: {run.stderr.decode(errors='replace').strip()[:200] or 'no PDF was written'}")
    return None, "; ".join(reasons) or "neither Microsoft Word nor LibreOffice is installed"


def pdf_library():
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        return None


def rasterize(pdf, folder):
    """([page images], renderer or reason)."""
    library = pdf_library()
    if library:
        paths = []
        with library.open(pdf) as document:
            for number, page in enumerate(document, 1):
                paths.append(folder / f"page-{number:02}.png")
                page.get_pixmap(dpi=110).save(paths[-1])
        return paths, "PyMuPDF"
    program = shutil.which("pdftoppm")
    if program:
        subprocess.run([program, "-r", "110", "-png", str(pdf), str(folder / "page")], check=True, capture_output=True, timeout=180)
        return sorted(folder.glob("page-*.png")), "pdftoppm"
    return [], "neither PyMuPDF nor pdftoppm is installed"


def overlap(a, b):
    width, height = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    smaller = min((r[2] - r[0]) * (r[3] - r[1]) for r in (a, b))
    return width > 0 and height > 0 and width * height > 0.4 * smaller


def words(text):
    return set(re.findall(r"[^\W\d_]{2,}", unicodedata.normalize("NFKC", text)))


def rendered_layout(pdf, document):
    """Layout problems that the page content shows without looking at it."""
    problems, margin = [], build_docx.MARGIN * 72
    titles = {re.sub(r"\s+", " ", text) for _, text in headings(document)}
    section = document.sections[0]
    # Paragraph texts, because Word may store one word in several runs.
    written = words("\n".join([all_text(document), *(p.text for part in (section.header, section.footer) for p in part.paragraphs)]))
    base = document.styles["Normal"].font.name.replace(" ", "").lower()
    with pdf_library().open(pdf) as rendered:
        fonts = {f[3].split("+")[-1].replace(" ", "").lower() for page in rendered for f in page.get_fonts()}
        if fonts and not any(f.startswith(base) for f in fonts):
            problems.append(("LOW", f"rendered without {document.styles['Normal'].font.name}; line breaks can differ on other computers"))
        for number, page in enumerate(rendered, 1):
            width, height = page.rect.width, page.rect.height
            found = [line for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
            lines = [(tuple(line["bbox"]), " ".join("".join(s["text"] for s in line["spans"]).split())) for line in found]
            # The table of contents repeats the headings in the size of the body text.
            large = {tuple(line["bbox"]) for line in found if max((s["size"] for s in line["spans"]), default=0) > 11}
            lines = [(box, text) for box, text in lines if text]
            body = [(box, text) for box, text in lines if margin - 2 <= box[1] and box[3] <= height - margin + 2]
            pictures = [tuple(i["bbox"]) for i in page.get_image_info()]
            if not body and not pictures:
                problems.append(("HIGH", f"page {number} is empty"))
                continue
            for box, text in lines:
                if box[0] < margin - 8 or box[2] > width - margin + 8 or box[1] < 0 or box[3] > height:
                    problems.append(("HIGH", f"page {number}: text outside the margins: {text[:40]}"))
            broken = sorted(words(" ".join(text for _, text in lines)) - written)
            if broken:
                problems.append(("MEDIUM", f"page {number}: words cut in two: {', '.join(broken[:6])}"))
            for picture in pictures:
                if picture[0] < margin - 8 or picture[2] > width - margin + 8 or picture[3] > height:
                    problems.append(("HIGH", f"page {number}: image outside the margins"))
            for index, (box, text) in enumerate(body):
                if any(overlap(box, other) for other, _ in body[index + 1:]) or any(overlap(box, p) for p in pictures):
                    problems.append(("HIGH", f"page {number}: overlapping text: {text[:40]}"))
                    break
            bottom = max([b[3] for b, _ in body] + [p[3] for p in pictures])
            last = max(body, key=lambda item: item[0][3], default=(None, ""))
            if last[1] in titles and last[0] in large and last[0][3] >= bottom:
                problems.append(("MEDIUM", f"page {number} ends with the heading \"{last[1]}\""))
            if number < len(rendered) and bottom < height * 0.45:
                problems.append(("LOW", f"page {number} is more than half empty"))
            footer = " ".join(text for box, text in lines if box[1] > height - margin)
            if not re.search(rf"\b{number}\b.*\b{len(rendered)}\b", footer):
                problems.append(("HIGH", f"page {number}: the footer does not show page {number} of {len(rendered)}"))
            if number > 1 and not any(box[3] < margin for box, _ in lines):
                problems.append(("MEDIUM", f"page {number} has no header"))
    return problems


def visual_review(path, digest, pages):
    """(status, problems, detail). A review counts only for this exact document and only when it covers every page."""
    review = read_json(path) if path.is_file() else {}
    entries = {p.get("page"): p for p in review.get("pages") or [] if isinstance(p, dict)}
    if review.get("docx_sha256") != digest or set(entries) != set(range(1, pages + 1)):
        write_json(path, {"docx_sha256": digest, "pages": [{"page": n, "result": "", "issues": []} for n in range(1, pages + 1)]})
        return "NOT TESTED", [], f"Manual inspection required. Look at every page image, then fill in {path.name}"
    waiting = [n for n, p in entries.items() if p.get("result") not in ("OK", "ISSUES")]
    if waiting:
        return "NOT TESTED", [], f"Manual inspection required. Pages without a result: {', '.join(map(str, sorted(waiting)))}"
    problems = []
    for number, page in sorted(entries.items()):
        issues = page.get("issues") or []
        if page["result"] == "ISSUES" and not issues:
            issues = [{"severity": "HIGH", "text": "result is ISSUES, but none is described"}]
        for issue in issues:
            severity = issue.get("severity") if issue.get("severity") in SEVERITIES else "HIGH"
            problems.append((severity, f"page {number}: {issue.get('text')}"))
    return ("FAIL" if problems else "PASS"), problems, f"{pages} pages reviewed"


# --- Report ----------------------------------------------------------------

def qa(workdir, render=True, kind=None):
    state = tools.load_state(workdir)
    kind, name = tools.select(state, kind)
    outline, path = checks.load(workdir, tools.typed(checks.OUTLINE, kind)), workdir / name
    shots = {s["id"]: s for s in (checks.load(workdir, checks.SCREENSHOTS, required=False) or {}).get("screenshots", [])}
    report = []

    def add(name, problems, status=None, detail=""):
        report.append({"check": name, "status": status or ("FAIL" if problems else "PASS"), "detail": detail,
                       "issues": [{"severity": s, "text": t} for s, t in problems]})

    add("DOCX Integrity", integrity(path))
    if report[0]["status"] == "PASS":
        document, info = tools.open_docx(path), outline["document"]
        add("Required Sections", required_sections(document, outline))
        add("Heading Hierarchy", heading_hierarchy(document))
        add("Page Size and Margins", page_geometry(document, outline))
        add("Table Boundaries", table_boundaries(document))
        add("Images and Placeholders", images(document, outline, shots))
        add("Hyperlinks", hyperlinks(document), detail="address form only, not requested")
        add("Page Numbering", page_numbering(document))
        add("Version and Revision", [("HIGH", p) for p in tools.docx_check(path, info["application_version"], info["revision"])])
        add("Empty Paragraphs", empty_paragraphs(document))
        add("Typography", typography(document, kind))
        add("Internal Text", leftovers(document, kind))
        folder = workdir / tools.typed("render", kind).replace(".", "-")
        pdf, detail = None, "--no-render was used"
        if render:
            for old in folder.glob("*") if folder.is_dir() else ():
                if old.is_file():
                    old.unlink()
            folder.mkdir(exist_ok=True)
            pdf, detail = convert(path, folder)
        manual = "Manual inspection required."
        required = state["settings"]["quality.require_pdf_rendering"] and not pdf
        add("PDF Rendering", [("HIGH", "quality.require_pdf_rendering is set, but no PDF was made")] if required else [],
            "PASS" if pdf else "FAIL" if required else "NOT TESTED", detail if pdf else f"{detail}. {manual}")
        if pdf and pdf_library():
            add("Rendered Layout", rendered_layout(pdf, document))
        else:
            add("Rendered Layout", [], "NOT TESTED", "needs a PDF and PyMuPDF")
        pages, renderer = rasterize(pdf, folder) if pdf else ([], "no PDF")
        if pages:
            status, problems, detail = visual_review(workdir / "analysis" / tools.typed("visual-review.json", kind), tools.sha256(path), len(pages))
            add("Visual Inspection", problems, status, detail)
        else:
            add("Visual Inspection", [], "NOT TESTED", f"{renderer}. {manual}")
    severities = {i["severity"] for c in report for i in c["issues"]}
    inspected = report[-1]["check"] == "Visual Inspection" and report[-1]["status"] != "NOT TESTED"
    verdict = "NOT READY" if severities & {"CRITICAL", "HIGH"} else "READY" if inspected else "NEEDS MANUAL INSPECTION"
    result = {"schema_version": 1, "document": path.name, "type": kind, "sha256": tools.sha256(path) if path.is_file() else None, "verdict": verdict, "checks": report}
    write_json(workdir / "analysis" / tools.typed("qa-report.json", kind), result)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--type", choices=config.KINDS, help="check only this document")
    parser.add_argument("--no-render", action="store_true", help="skip the PDF conversion and everything that needs it")
    args = parser.parse_args(argv)
    workdir = args.workdir.resolve()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    os.chdir(Path(__file__).resolve().parent)
    verdicts = set()
    for kind in [args.type] if args.type else tools.load_state(workdir)["outputs"]:
        result = qa(workdir, not args.no_render, kind)
        verdicts.add(result["verdict"])
        print(f"{result['document']}\n| QA Check | Status | Detail |\n|---|---|---|")
        for check in result["checks"]:
            print(f"| {check['check']} | {check['status']} | {check['detail']} |")
        for check in result["checks"]:
            for issue in check["issues"]:
                print(f"{issue['severity']}  {check['check']}: {issue['text']}")
        folder = workdir / tools.typed("render", kind).replace(".", "-")
        if folder.is_dir():
            print(f"Page images: {folder}")
        print(f"Verdict: {result['verdict']}")
    return 1 if "NOT READY" in verdicts else 0 if verdicts == {"READY"} else 2


if __name__ == "__main__":
    tools.run_main(main)
