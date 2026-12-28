"""Scanner, evidence, roles, outline, screenshots and DOCX QA. Run: python -m unittest discover tests"""
import copy
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "skills" / "guidedocx" / "scripts"
sys.dont_write_bytecode = True
sys.path[:0] = [str(SCRIPTS), str(HERE)]
import build_docx  # noqa: E402
import check_analysis as checks  # noqa: E402
import guidedocx_tools as tools  # noqa: E402
import inspect_project as scanner  # noqa: E402
import qa_docx  # noqa: E402
import sample_guide as sample  # noqa: E402

try:
    import docx
except ImportError:
    docx = None


def png(width=1280, height=800, blank=False):
    """A valid PNG without an image library."""
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    rows = b"".join(b"\0" + bytes(255 if blank else (x * y // 97) % 256 for x in range(width)) for y in range(height))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows, 1)) + chunk(b"IEND", b"")


PICTURE = png(640, 400)


class Case(unittest.TestCase):
    def fixture(self, name, project=".", git=True):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        shutil.copytree(HERE / "fixtures" / name, self.root)
        if git:
            subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        self.workdir, _ = tools.start(self.root / project, "USER_GUIDE.docx")
        self.addCleanup(shutil.rmtree, self.workdir, True)
        return self.workdir

    def scan(self, name, project=".", **options):
        self.fixture(name, project)
        return scanner.inventory(self.workdir, **options)[0]

    def assertProblem(self, problems, text):
        self.assertTrue(any(text in p for p in problems), f"{text!r} not in {problems}")


def by(items, key):
    return {i.get(key): i for i in items}


class Scanner(Case):
    def test_blazor(self):
        found = self.scan("blazor", "src/Event.Web")
        app = found["application"]
        self.assertEqual((app["name"], app["version"], app["framework"], app["framework_version"], app["language"]),
                         ("Sample Event Management", "2.4.1", "Blazor Web App", "net9.0", "C#"))
        roles = {p["manifest"].split("/")[-1]: p["role"] for p in found["projects"]}
        self.assertEqual(roles, {"Event.Web.csproj": "primary", "Event.Application.csproj": "part of primary", "Event.Domain.csproj": "part of primary",
                                 "Event.Infrastructure.csproj": "part of primary", "Event.Tests.csproj": "test"})
        self.assertIn("Clean Architecture", [a["pattern"] for a in found["architecture"]])
        self.assertEqual({p["route"] for p in found["pages"]},
                         {"/", "/participants", "/participants/new", "/participants/{Id:int}", "/check-in", "/reports", "/admin/users"})
        menu = by(found["navigation"], "label")
        self.assertEqual(menu["QR Check-in"]["parents"], ["Event Data", "Check-in"])
        self.assertEqual(menu["QR Check-in"]["visible_to"][0]["roles"], ["Superadmin", "Operator"])
        self.assertEqual(menu["Feedback"]["gap"], "no page found for this route")
        self.assertEqual(menu["Sign In"]["visible_to"][0]["rule"], "NotAuthorized")
        self.assertFalse({"Old Page", "Help Center"} & menu.keys())
        buttons = by(found["buttons"], "label")
        self.assertIn("Save Participant", buttons)
        self.assertEqual(buttons["Cancel"]["kind"], "localization key")
        self.assertEqual(buttons["Delete"]["visible_to"][0]["roles"], ["Superadmin"])
        self.assertEqual(by(found["fields"], "label")["Full Name"]["name"], "name")
        sides = {v.get("message"): v["side"] for v in found["validation"]}
        self.assertEqual((sides["Full name is required."], sides["Email address is already registered."]), ("shared", "server"))
        self.assertNotIn("Commented out rule", sides)

    def test_blazor_authorization_levels(self):
        found = self.scan("blazor", "src/Event.Web")
        rules = found["authorization"]["rules"]
        self.assertEqual({r["level"] for r in rules}, {"menu", "page", "operation", "data"})
        self.assertEqual([r["permission"] for r in rules if r["level"] == "operation"], ['"participants.delete"'])
        admin = by(found["pages"], "route")["/admin/users"]
        self.assertEqual(admin["authorization"][0]["roles"], ["Superadmin"], "inherited from _Imports.razor")
        self.assertIn("/check-in", found["authorization"]["pages_without_rule"])
        self.assertIn("RolePermission", [m["name"] for m in found["authorization"]["mechanisms"]])

    def test_mvc_and_razor_pages(self):
        found = self.scan("mvc")
        self.assertEqual((found["application"]["framework"], found["application"]["version"]), ("ASP.NET Core MVC", tools.NOT_DECLARED))
        pages = by(found["pages"], "route")
        self.assertEqual(set(pages), {"/Invoices/Index", "/Invoices/Create", "/Settings"})
        self.assertNotIn("Finance", json.dumps(pages["/Invoices/Create"]), "the role of the POST action is not the rule of the page")
        self.assertEqual(pages["/Settings"]["authorization"][0]["policy"], "AdminOnly")
        rules = {r.get("symbol"): r for r in found["authorization"]["rules"]}
        self.assertEqual((rules["InvoicesController.Create"]["level"], rules["InvoicesController.Create"]["roles"]), ("operation", ["Finance"]))
        self.assertEqual(rules["InvoicesController.Delete"]["expression"], "Roles.Admin", "a constant is not guessed")
        self.assertIn("/api/Rates/{code}", [e["route"] for e in found["endpoints"]])
        self.assertEqual(by(found["navigation"], "label")["Invoices"]["parents"], ["Billing"])
        self.assertEqual({v["side"] for v in found["validation"]}, {"server", "shared", "client"})

    def test_react_monorepo(self):
        self.fixture("react-monorepo")
        self.assertEqual(len(tools.find_projects(self.root)), 2)
        found = self.scan("react-monorepo", "apps/shop")
        self.assertEqual({p["manifest"]: p["role"] for p in found["projects"]},
                         {"package.json": "supporting", "apps/shop/package.json": "primary", "apps/admin/package.json": "other application",
                          "packages/ui/package.json": "part of primary"})
        pages = by(found["pages"], "route")
        self.assertEqual(set(pages), {"/login", "/", "/orders", "/orders/:id", "/settings"})
        self.assertEqual(pages["/settings"]["authorization"][0]["roles"], ["manager"])
        self.assertIn("not found", pages["/orders/:id"]["gap"])
        self.assertEqual(by(found["navigation"], "label")["Shop Settings"]["parents"], ["Administration"])
        buttons = by(found["buttons"], "label")
        self.assertEqual(buttons["Cancel Order"]["visible_to"][0]["roles"], ["manager"])
        self.assertTrue({"Refresh", "Confirm", "settings.save"} <= buttons.keys())
        self.assertFalse({"Hidden Draft", "Test Only Button"} & buttons.keys())
        admin = self.scan("react-monorepo", "apps/admin")
        self.assertEqual(admin["application"]["version"], tools.NOT_DECLARED)
        self.assertIn("/audit", [p["route"] for p in admin["pages"]])

    def test_vue(self):
        found = self.scan("vue")
        pages = by(found["pages"], "route")
        self.assertEqual([r["rule"] for r in pages["/assets/:id"]["authorization"]], ["requiresAuth", "roles"])
        self.assertEqual(by(found["buttons"], "label")["Add Asset"]["visible_to"][0]["permissions"], ["asset.create"])
        self.assertEqual([r["name"] for r in found["authorization"]["roles"]], ["admin", "auditor"], "a permission is not a role")

    def test_flutter(self):
        found = self.scan("flutter")
        self.assertEqual((found["application"]["framework"], found["application"]["version"]), ("Flutter", "1.8.0+12"))
        self.assertEqual({p["route"] for p in found["pages"]}, {"/login", "/scan"})
        self.assertEqual(by(found["navigation"], "label")["Scan Ticket"]["route"], "/scan")
        self.assertEqual([v["message"] for v in found["validation"]], ["Badge number is required"])
        self.assertTrue({"Sign In", "Void Ticket"} <= by(found["buttons"], "label").keys())

    def test_windows_forms(self):
        found = self.scan("winforms")
        self.assertEqual((found["application"]["framework"], found["application"]["project_type"]), ("Windows Forms", "Desktop application"))
        self.assertEqual([(p["name"], p["title"]) for p in found["pages"]], [("MainForm", "Sample Stock")])
        self.assertEqual(set(by(found["buttons"], "label")), {"Save Item", "Export List"})
        self.assertEqual(found["navigation"][0]["label"], "File")
        self.assertEqual(found["messages"][0]["message"], "Stock list exported.")
        self.assertTrue(checks.Repository(self.workdir).contains("MainForm.Designer.cs", "Save Item"))

    def test_hostile_files_do_not_stall_the_scan(self):
        started = time.monotonic()
        for name, text in (("a.cs", '[A("x")] ' * 20000), ("a.tsx", "<a b={ " * 20000), ("b.tsx", "a<b " * 50000), ("a.js", "{" * 100000),
                           ("b.js", '{path:"/x",label:"A",children:[' * 3000), ("c.tsx", "<li><ul>" * 10000)):
            scanner.File(name, text, True).run()
        self.assertLess(time.monotonic() - started, 40)
        self.assertIn("partly scanned", scanner.File("a.tsx", "<a b={ " * 2000, True).run())

    def test_secrets_ignored_files_and_excluded_folders(self):
        self.fixture("blazor", "src/Event.Web")
        web = self.root / "src" / "Event.Web"
        (self.root / ".gitignore").write_text("Ignored.razor\n")
        for name in ("Ignored.razor", "Legacy/Old.razor", "bin/Built.razor", "node_modules/x/Module.razor"):
            (web / name).parent.mkdir(parents=True, exist_ok=True)
            (web / name).write_text(f'@page "/{Path(name).stem}"\n')
        before = tools.snapshot(self.root)
        found, _ = scanner.inventory(self.workdir, exclude=["*/Legacy/*"])
        self.assertFalse({"/Ignored", "/Old", "/Built", "/Module"} & {p["route"] for p in found["pages"]})
        self.assertNotIn("FIXTURE-SECRET", "".join(p.read_text("utf-8") for p in (self.workdir / "analysis").iterdir()))
        self.assertEqual(tools.snapshot(self.root), before, "the scan writes nothing in the repository")

    def test_repeatable_and_incremental(self):
        self.fixture("vue")
        first, changed = scanner.inventory(self.workdir)
        self.assertIsNone(changed)
        self.assertEqual(scanner.inventory(self.workdir), (first, []))
        view = self.root / "src/views/AssetList.vue"
        view.write_text(view.read_text().replace("Add Asset", "New Asset"))
        second, changed = scanner.inventory(self.workdir)
        self.assertEqual(changed, ["src/views/AssetList.vue"])
        self.assertIn("New Asset", by(second["buttons"], "label"))

    def test_without_git(self):
        self.fixture("flutter", git=False)
        self.assertEqual(len(scanner.inventory(self.workdir)[0]["pages"]), 2)


@unittest.skipUnless(docx, "python-docx is not installed")
class Analysis(Case):
    """The sample guide is valid; every test breaks one thing."""

    def setUp(self):
        self.fixture("blazor", "src/Event.Web")
        scanner.inventory(self.workdir)
        self.evidence, self.matrix, self.shots, self.outline = sample.evidence(), sample.matrix(), sample.screenshots(), sample.outline()
        (self.workdir / "screenshots").mkdir()
        (self.workdir / "screenshots" / "01-participants.png").write_bytes(PICTURE)
        self.text = self.workdir / "screenshots" / "SCREEN-001.txt"
        self.text.write_text("Participants Add Participant participant1@example.test")

    def save(self):
        for name, data in ((checks.EVIDENCE, self.evidence), (checks.ROLES, self.matrix), (checks.SCREENSHOTS, self.shots), (checks.OUTLINE, self.outline)):
            scanner.write_json(self.workdir / "analysis" / name, data)

    def problems(self, name):
        self.save()
        return checks.run(self.workdir, "all")[name][0]


class Evidence(Analysis):
    def test_valid_evidence_and_matrix(self):
        self.assertEqual(self.problems("evidence"), [])
        text = (self.workdir / "analysis" / "evidence-matrix.md").read_text("utf-8")
        for status in ("VERIFIED", "STATICALLY IDENTIFIED", "NEEDS TEAM VERIFICATION"):
            self.assertIn(f"| {status} |", text)
        self.assertTrue(any("/reports" in w for w in checks.run(self.workdir, "all")["evidence"][1]), "an undocumented page is reported")

    def test_unsupported_claims_fail(self):
        first = self.evidence["features"][0]
        for change, message in (
            ({"status": "VERIFIED"}, "VERIFIED needs runtime_evidence"),
            ({"status": "VERIFIED", "runtime_evidence": [{"method": "test"}]}, "without date, observation"),
            ({"status": "PROBABLY"}, "status must be one of"),
            ({"status": "NEEDS_TEAM_VERIFICATION", "gaps": []}, "needs a gap"),
            ({"sources": []}, "needs a source"),
            ({"sources": [{"file": "src/Missing.cs"}]}, "source file not found"),
            ({"sources": [{"file": "../outside.txt"}]}, "source file not found"),
            ({"sources": [{"file": sample.SERVICE, "line_start": 5, "line_end": 999}]}, "do not exist"),
            ({"sources": [{"file": sample.SERVICE, "symbol": "ArchiveAsync"}]}, "ArchiveAsync does not occur"),
            ({"routes": ["/participants/archive"]}, "not in the repository inventory"),
            ({"ui_elements": [sample.label("Archive", sample.LIST)]}, 'label "Archive" does not occur'),
            ({"validations": [{"message": "Commented out rule", "side": "server", "file": sample.SERVICE}]}, "does not occur"),
            ({"validations": [{"message": "Full name is required.", "file": sample.MODEL}]}, "need side"),
        ):
            with self.subTest(message=message, change=change):
                self.evidence["features"][0] = {**first, **change}
                self.assertProblem(self.problems("evidence"), message)


class Roles(Analysis):
    def cell(self, **change):
        self.matrix["features"][0]["permissions"][1]["operations"]["delete"] = change
        return self.problems("roles")

    def test_valid_and_unknown(self):
        self.assertEqual(self.problems("roles"), [])

    def test_menu_does_not_prove_an_operation(self):
        source = {"file": sample.MENU, "line_start": 4}
        self.assertProblem(self.cell(status="CONFIRMED_ALLOW", basis="STATIC", sources=[{**source, "level": "menu"}]), "needs a source of level operation")
        self.assertProblem(self.cell(status="CONFIRMED_ALLOW", basis="STATIC", sources=[{**source, "level": "operation"}]), "is a menu rule, not operation")
        self.assertEqual(self.cell(status="CONFIRMED_DENY", basis="STATIC", sources=[{"file": sample.SERVICE, "line_start": 14, "level": "operation"}]), [])

    def test_missing_evidence(self):
        self.assertProblem(self.cell(status="CONFIRMED_DENY"), "basis must be STATIC or RUNTIME")
        self.assertProblem(self.cell(status="CONFIRMED_DENY", basis="RUNTIME"), "needs an observation")
        self.assertProblem(self.cell(status="CONDITIONAL"), "needs a condition")
        self.assertProblem(self.cell(status="NO"), "status must be one of")
        self.matrix["roles"].append({"name": "Manager", "sources": [{"file": sample.MENU}]})
        self.assertProblem(self.problems("roles"), "role Manager: the name does not occur")


class Outline(Analysis):
    def test_valid(self):
        self.assertEqual(self.problems("outline"), [])

    def test_unsupported_content_fails(self):
        def feature(outline):
            return outline["chapters"][1]["features"][0]

        original = self.outline
        for change, message in (
            (lambda o: o["chapters"].append({"title": "Approval Workflow", "type": "features", "features": []}), "chapter without a feature"),
            (lambda o: o["chapters"].append({"title": "Reports", "type": "features", "features": [{"feature_id": "FEATURE-099"}]}), "no evidence for this feature"),
            (lambda o: o["chapters"].append(copy.deepcopy(o["chapters"][0])), "duplicate chapter"),
            (lambda o: o["chapters"].append({**copy.deepcopy(o["chapters"][1]), "title": "Again"}), "appears twice"),
            (lambda o: feature(o)["steps"].append("Click **Archive**."), '"Archive" is not a label'),
            (lambda o: feature(o).update(expected_result="The participant is saved."), "expected_result needs a VERIFIED feature"),
            (lambda o: feature(o)["messages"].append({"text": "Saved!"}), "is not in the evidence"),
            (lambda o: feature(o).update(purpose="Handled by ParticipantService.cs."), "source file name"),
            (lambda o: feature(o).update(screenshots=["SCREEN-002"]), "belongs to FEATURE-002"),
            (lambda o: feature(o).update(steps=[]), "steps is missing"),
            (lambda o: o["excluded"].clear(), "neither in a chapter nor in excluded"),
            (lambda o: o["document"].update(application_version="1.0.0"), "the detected value"),
            (lambda o: o["document"].update(revision="v1"), "must look like 1.0"),
        ):
            with self.subTest(message=message):
                self.outline = copy.deepcopy(original)
                change(self.outline)
                self.assertProblem(self.problems("outline"), message)

    def test_computed_version_needs_its_file(self):
        project = self.root / "src/Event.Web/Event.Web.csproj"
        project.write_text(project.read_text().replace("2.4.1", "$(BuildVersion)"))
        (self.root / "build.props").write_text("<BuildVersion>2.4.1</BuildVersion>")
        scanner.inventory(self.workdir)
        self.assertProblem(self.problems("outline"), "the detected value")
        self.outline["document"]["version_source"] = "build.props"
        self.assertEqual(self.problems("outline"), [])

    def test_unknown_permissions_keep_the_matrix_out(self):
        for permission in self.matrix["features"][0]["permissions"]:
            for level in ("menu", "page", "data"):
                permission[level] = {"status": "NOT_IDENTIFIED"}
        self.assertProblem(self.problems("outline"), "leave the role matrix out")


class Screenshots(Analysis):
    def shot(self, **change):
        self.shots = sample.screenshots()
        self.shots["screenshots"][0].update(change)
        problems = self.problems("screenshots")
        return problems, checks.load(self.workdir, checks.SCREENSHOTS)["screenshots"][0]["status"]

    def test_verified_and_placeholder(self):
        self.assertEqual(self.shot(), ([], "VERIFIED"))
        self.assertEqual(checks.load(self.workdir, checks.SCREENSHOTS)["screenshots"][1]["status"], "PLACEHOLDER")
        self.assertEqual(self.shot(visual_review={})[1], "NEEDS_REVIEW")

    def test_wrong_page(self):
        for change, message in (({"filename": "none.png"}, "image not found"), ({"filename": "../state.json"}, "image not found"),
                                ({"feature_id": "FEATURE-9"}, "is not in"), ({"final_url": "http://localhost/login"}, "ended on /login"),
                                ({"expected_text": ["Invoices"]}, "expected text not on the page"), ({"visual_review": {"result": "menu covers the table"}}, "visual review")):
            with self.subTest(message):
                problems, status = self.shot(**change)
                self.assertProblem(problems, message)
                self.assertEqual(status, "REJECTED")

    def test_page_text(self):
        for text, message in (("Add Participant 500 Internal Server Error", "error page"), ("Add Participant Password: hunter2-real", "shows a credential"),
                              ("Add Participant eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0", "shows a token")):
            with self.subTest(message):
                self.text.write_text(text)
                problems, _ = self.shot()
                self.assertProblem(problems, message)
                self.assertNotIn("hunter2", str(problems))
        self.text.write_text("Add Participant someone@company.co.id 0812-3456-7890")
        self.assertEqual(self.shot()[0], [], "declared as synthetic data")
        problems, _ = self.shot(data=None)
        self.assertProblem(problems, "real email address")
        self.assertProblem(problems, "real phone number")

    def test_image_file(self):
        path = self.workdir / "screenshots" / "01-participants.png"
        damaged = bytearray(PICTURE)
        damaged[len(damaged) // 2] ^= 0xFF
        for data, message in ((b"<html>", "not a PNG or JPEG"), (PICTURE[:-40], "incomplete"), (bytes(damaged), "damaged PNG"), (png(100, 80), "too small")):
            with self.subTest(message):
                path.write_bytes(data)
                self.assertProblem(self.shot()[0], message)
        path.write_bytes(png(640, 400, blank=True))
        if checks.is_blank(path) is not None:
            self.assertProblem(self.shot()[0], "blank")

    def test_duplicate_image(self):
        self.shots["screenshots"].append({**self.shots["screenshots"][0], "id": "SCREEN-003"})
        self.assertProblem(self.problems("screenshots"), "same image as SCREEN-001")


class Documents(Analysis):
    def build(self, **info):
        self.outline["document"].update(info)
        self.save()
        return build_docx.build(self.workdir)

    def report(self):
        return {c["check"]: c for c in qa_docx.qa(self.workdir, render=False)["checks"]}

    def test_every_theme(self):
        for theme, colors in build_docx.THEMES.items():
            with self.subTest(theme):
                path = self.build(theme=theme)
                self.assertEqual({k for k, c in self.report().items() if c["status"] == "FAIL"}, set())
                self.assertIn(colors[0], zipfile.ZipFile(path).read("word/document.xml").decode())
        spec = (SCRIPTS.parent / "references" / "docx-style-spec.md").read_text("utf-8")
        for theme, colors in build_docx.THEMES.items():
            row = next(line for line in spec.splitlines() if f". {theme}**" in line)
            self.assertEqual([c for c in colors if f"#{c}" not in row], [], theme)

    def test_undeclared_version_language_and_page_size(self):
        self.fixture("mvc")
        scanner.inventory(self.workdir)
        self.evidence = {"schema_version": 1, "features": [{
            "id": "F-1", "name": "Invoices", "description": "Create invoices", "status": "STATICALLY_IDENTIFIED",
            "sources": [{"file": "Views/Invoices/Create.cshtml"}], "ui_elements": [sample.label("Save Invoice", "Views/Invoices/Create.cshtml")]}]}
        self.matrix = {"schema_version": 1}
        self.shots = {"schema_version": 1, "screenshots": [{"id": "S-1", "feature_id": "F-1", "placeholder": {"reason": "declined", "description": "Form"}}]}
        self.outline["chapters"] = [{"title": "Faktur", "type": "features", "features": [
            {"feature_id": "F-1", "purpose": "Membuat faktur.", "steps": ["Klik **Save Invoice**."], "screenshots": ["S-1"]}]}]
        self.outline["document"].update(application_version=tools.NOT_DECLARED, excluded=[])
        self.outline["document"]["history"][0]["application_version"] = tools.NOT_DECLARED
        self.outline["excluded"] = []
        path = self.build(language="Bahasa Indonesia", page_size="A4", theme="#2B579A")
        self.assertEqual({k for k, c in self.report().items() if c["status"] == "FAIL"}, set())
        document = docx.Document(str(path))
        self.assertIn("Versi Aplikasi", [c.text for c in document.tables[1].columns[0].cells])
        self.assertEqual(document.sections[0].footer.paragraphs[0].text.split("  •  ")[0], "Revisi Dokumen 1.0")

    def test_no_document_from_inconsistent_analysis(self):
        self.outline["chapters"][1]["features"][0]["steps"].append("Click **Archive**.")
        with self.assertRaisesRegex(tools.ToolError, "Archive"):
            self.build()
        self.assertFalse((self.workdir / "USER_GUIDE.docx").exists())
        self.outline = sample.outline()
        self.assertRaisesRegex(tools.ToolError, "unknown theme", self.build, theme="Ocean")

    def test_layout_defects_are_found(self):
        from docx.shared import Inches
        path = self.build()

        def heading(d):
            d.add_heading("Deep", 3)
            d.paragraphs[-1].insert_paragraph_before("x", "Heading 1")

        def table(d):
            for column in d.tables[1].columns:
                column.width = Inches(5)

        def stretch(d):
            d.inline_shapes[0].height = Inches(1)

        def footer(d):
            d.sections[0].footer.paragraphs[0].clear()

        def revision(d):
            d.core_properties.version = "2.4.1"

        def margins(d):
            d.sections[0].left_margin = Inches(2)

        def font(d):
            d.add_paragraph().add_run("Text").font.name = "Times New Roman"

        def missing(d):
            next(p for p in d.paragraphs if p.text == "3. Check-in")._p.getparent().remove(next(p for p in d.paragraphs if p.text == "3. Check-in")._p)

        for name, change, severity in (
                ("Required Sections", missing, "HIGH"), ("Heading Hierarchy", heading, "MEDIUM"), ("Table Boundaries", table, "HIGH"),
                ("Images and Placeholders", stretch, "HIGH"), ("Page Numbering", footer, "HIGH"), ("Version and Revision", revision, "HIGH"),
                ("Page Size and Margins", margins, "MEDIUM"), ("Typography", font, "MEDIUM"),
                ("Empty Paragraphs", lambda d: [d.add_paragraph() for _ in range(3)], "MEDIUM"),
                ("Internal Text", lambda d: d.add_paragraph("TODO: see NavMenu.razor"), "MEDIUM")):
            with self.subTest(name):
                self.build()
                self.assertEqual(self.report()[name]["status"], "PASS")
                document = docx.Document(str(path))
                change(document)
                document.save(str(path))
                check = self.report()[name]
                self.assertEqual((check["status"], check["issues"][0]["severity"] if check["issues"] else None), ("FAIL", severity))

    def test_damaged_file_is_critical(self):
        path = self.build()
        path.write_bytes(path.read_bytes()[:2000])
        result = qa_docx.qa(self.workdir, render=False)
        self.assertEqual((result["verdict"], result["checks"][0]["issues"][0]["severity"]), ("NOT READY", "CRITICAL"))

    def test_never_ready_without_a_visual_review(self):
        self.build()
        result = qa_docx.qa(self.workdir, render=False)
        self.assertEqual(result["verdict"], "NEEDS MANUAL INSPECTION")
        self.assertIn("Manual inspection required", result["checks"][-1]["detail"])
        path = self.workdir / "analysis" / "visual-review.json"
        self.assertEqual(qa_docx.visual_review(path, "abc", 2)[0], "NOT TESTED")
        self.assertEqual(qa_docx.visual_review(path, "abc", 2)[0], "NOT TESTED", "the prepared file is not a review")
        review = json.loads(path.read_text())
        for page in review["pages"]:
            page["result"] = "OK"
        path.write_text(json.dumps(review))
        self.assertEqual(qa_docx.visual_review(path, "abc", 2)[0], "PASS")
        self.assertEqual(qa_docx.visual_review(path, "changed", 2)[0], "NOT TESTED", "a new document needs a new review")

    @unittest.skipUnless(qa_docx.converters() and qa_docx.pdf_library(), "needs Microsoft Word or LibreOffice, and PyMuPDF")
    def test_rendering(self):
        path = self.build()
        checks_found = {c["check"]: c for c in qa_docx.qa(self.workdir)["checks"]}
        self.assertEqual((checks_found["PDF Rendering"]["status"], checks_found["Visual Inspection"]["status"]), ("PASS", "NOT TESTED"))
        self.assertFalse([i for i in checks_found["Rendered Layout"]["issues"] if i["severity"] != "LOW"])
        document = docx.Document(str(path))
        document.tables[2].cell(1, 4).text = "Documentationdepartmentoffice"
        document.add_page_break()
        document.add_page_break()
        document.save(str(path))
        issues = str({c["check"]: c for c in qa_docx.qa(self.workdir)["checks"]}["Rendered Layout"]["issues"])
        self.assertIn("words cut in two", issues)
        self.assertIn("is empty", issues)

    def test_cleanup_keeps_the_evidence(self):
        self.build()
        kept = tools.cleanup(self.workdir)
        self.assertEqual([p.name for p in self.workdir.iterdir()], ["analysis"])
        self.assertTrue((kept / checks.EVIDENCE).is_file())


if __name__ == "__main__":
    unittest.main()
