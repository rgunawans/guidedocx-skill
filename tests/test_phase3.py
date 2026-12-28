"""Document types, configuration, templates and samples. Run: python -m unittest discover tests"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills" / "guidedocx" / "scripts"
sys.dont_write_bytecode = True
sys.path[:0] = [str(SCRIPTS), str(ROOT / "examples")]
import build_docx  # noqa: E402
import build_samples  # noqa: E402
import check_analysis as checks  # noqa: E402
import guidedocx_config as config  # noqa: E402
import guidedocx_tools as tools  # noqa: E402
import inspect_project as scanner  # noqa: E402
import qa_docx  # noqa: E402

try:
    import docx
except ImportError:
    docx = None
try:
    import yaml
except ImportError:
    yaml = None

EXAMPLE = """\
project:
  name: "Sample: Application"   # quoted because of the colon
  documentation_language: en
documentation:
  default_type: admin
  include_deployment_guide: true
  theme: technical-slate
  output:
    directory: ./documentation
    filename_prefix: ""
  revision:
    initial_version: 1.10
analysis:
  exclude_patterns:
    - bin/
    - 'it''s # here/'
  include_folders: [api, "shared, old"]
screenshots:
  viewport:
    width: 1366
    height: 768
"""


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "repo"
        self.root.mkdir()

    def config(self, text):
        (self.root / config.CONFIG_NAME).write_text(text, encoding="utf-8")

    def start(self, *args, **options):
        workdir, state = tools.start(self.root, *args, **options)
        self.addCleanup(shutil.rmtree, workdir, True)
        return workdir, state

    def assertProblem(self, problems, text):
        self.assertTrue(any(text in p for p in problems), f"{text!r} not in {problems}")


class Configuration(Case):
    def test_optional(self):
        _, state = self.start()
        self.assertEqual({k: o["path"] for k, o in state["outputs"].items()}, {"user": "USER_GUIDE.docx"})
        self.assertEqual(state["settings"], config.effective({}))

    def test_values_are_read(self):
        self.config(EXAMPLE)
        _, state = self.start()
        settings = state["settings"]
        self.assertEqual({k: o["path"] for k, o in state["outputs"].items()},
                         {"admin": "documentation/ADMIN_GUIDE.docx", "deployment": "documentation/DEPLOYMENT_GUIDE.docx"})
        self.assertEqual((settings["project.name"], settings["documentation.revision.initial_version"], settings["screenshots.viewport.width"]),
                         ("Sample: Application", "1.10", 1366))
        self.assertEqual(settings["analysis.exclude_patterns"], ["bin/", "it's # here/"])
        self.assertEqual(settings["analysis.include_folders"], ["api", "shared, old"])
        self.assertTrue(settings["screenshots.enabled"], "a setting that is not named keeps its default")

    def test_request_wins_over_file(self):
        self.config(EXAMPLE)
        self.assertEqual(list(self.start(kinds=["user"])[1]["outputs"]), ["user"])
        self.assertEqual(list(self.start(kinds=["all"])[1]["outputs"]), ["user", "admin", "deployment"])
        self.assertEqual({k: o["path"] for k, o in self.start("X.docx")[1]["outputs"].items()}, {"admin": "documentation/X.docx"})
        self.assertRaisesRegex(tools.ToolError, "exactly one", tools.start, self.root, "X.docx", ["user", "admin"])

    def test_invalid_values_are_reported_together(self):
        self.config("documentation:\n  theme: ocean\n  default_type: manual\n  thme: x\n  output:\n    directory: ../other\n"
                    "analysis:\n  include_patterns: []\n  exclude_patterns: ['*']\nscreenshots:\n  enabled: yes\n  viewport:\n    width: 5000\n"
                    "quality:\n  require_docx_validation: false\n")
        with self.assertRaises(tools.ToolError) as caught:
            tools.start(self.root)
        for text in ("unknown theme 'ocean'", "default_type: must be one of", "documentation.thme: not supported; did you mean documentation.theme",
                     "output.directory: must be a relative folder", "include_patterns: not supported", "leave out the whole repository",
                     "enabled: must be true or false", "from 800 to 1920", "cannot be turned off"):
            self.assertIn(text, str(caught.exception))

    def test_folders_stay_inside_the_project(self):
        for value in ("../x", "a/../../x", "/etc", "C:\\x", "\\\\server\\x", ".git/hooks", "a\\..\\..\\x", ".GIT"):
            with self.subTest(value):
                self.assertTrue(config.check_settings({"documentation": {"output": {"directory": value}}})[1])
                self.assertTrue(config.check_settings({"analysis": {"include_folders": [value]}})[1])
        self.assertTrue(config.check_settings({"documentation": {"output": {"filename_prefix": "../"}}})[1])

    def test_no_permission_and_no_secret_through_the_file(self):
        self.config("database:\n  allow_migrations: true\nproject:\n  api_key: hunter2hunter2\nsafety: off\n")
        with self.assertRaises(tools.ToolError) as caught:
            tools.start(self.root)
        text = str(caught.exception)
        self.assertIn("database.allow_migrations: not supported. Permission", text)
        self.assertIn("Never store credentials", text)
        self.assertNotIn("hunter2", text)

    def test_unreadable_syntax_is_an_error(self):
        for text in ("a: &x 1", "a: {b: 1}", "a: |\n  b", "a: 1\na: 2", "a:\n\tb: 1", "a:\n    b: 1\n  c: 2", "just text", "a: [1, 2", "a: b: c",
                     "a: \"x", "a: 'x", "a: [[1]]", "- a\nb: 1", "a: !!python/object:os.system x"):
            with self.subTest(text):
                self.assertRaises(tools.ToolError, config.parse_yaml, text)
        self.assertEqual(config.parse_yaml("# only a comment\n"), {})

    @unittest.skipUnless(yaml, "PyYAML is not installed")
    def test_same_result_as_a_full_yaml_parser(self):
        expected = yaml.safe_load(EXAMPLE)
        expected["documentation"]["revision"]["initial_version"] = "1.10"  # YAML reads the number 1.1
        self.assertEqual(config.parse_yaml(EXAMPLE), expected)

    def test_command_line(self):
        self.config("documentation:\n  theme: ocean\n")
        for command in ("config", "start"):
            run = subprocess.run([sys.executable, "-B", str(SCRIPTS / "guidedocx_tools.py"), command, str(self.root)], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual((run.returncode, "documentation.theme" in run.stderr, "Traceback" in run.stderr), (3, True, False), run.stderr)

    def test_excluded_folder(self):
        for name in ("app/a.cs", "app/legacy/b.cs", "legacy/c.cs", "legacyx/d.cs"):
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_text("x")
        self.assertEqual(scanner.repository_files(self.root, ["legacy/"]), ["app/a.cs", "legacyx/d.cs"])


class SeveralDocuments(Case):
    def test_each_file_is_expected_and_protected(self):
        (self.root / "ADMIN_GUIDE.docx").write_text("old")
        workdir, _ = self.start(kinds=["user", "admin"])
        (self.root / "USER_GUIDE.docx").write_text("new")
        self.assertEqual(tools.verify(workdir), ([], ["new: USER_GUIDE.docx"]))
        (self.root / "ADMIN_GUIDE.docx").write_text("replaced")
        self.assertProblem(tools.verify(workdir)[0], "the previous ADMIN_GUIDE.docx was replaced without keeping")
        (self.root / "ADMIN_GUIDE.rev-1.0.docx").write_text("old")
        (self.root / "DEPLOYMENT_GUIDE.docx").write_text("not selected")
        self.assertEqual(tools.verify(workdir)[0], ["new: DEPLOYMENT_GUIDE.docx"])


class Templates(unittest.TestCase):
    def test_themes(self):
        self.assertEqual(set(build_docx.THEMES), {"Corporate Cobalt", "Slate & Steel", "Emerald Operations", "Deep Teal & Cyan", "Amber & Charcoal"})
        for key, theme in config.THEMES.items():
            self.assertEqual(key, config.slug(theme["name"]))
            for color in config.COLORS:
                self.assertRegex(theme[color], "^[0-9A-F]{6}$")
            for name in (key, theme["name"], theme["name"].upper(), *theme.get("aliases", [])):
                self.assertEqual(config.find_theme(name), build_docx.THEMES[theme["name"]])
        self.assertEqual(config.find_theme("Technical Slate"), build_docx.THEMES["Slate & Steel"])
        self.assertRaises(tools.ToolError, config.find_theme, "ocean")

    def test_document_types(self):
        self.assertEqual({k: t["filename"] for k, t in config.DOCUMENT_TYPES.items()},
                         {"user": "USER_GUIDE.docx", "admin": "ADMIN_GUIDE.docx", "deployment": "DEPLOYMENT_GUIDE.docx"})
        for kind, template in config.DOCUMENT_TYPES.items():
            types = [c["type"] for c in template["chapters"]]
            self.assertEqual(len(types), len(set(types)))
            for item in (template["title"], template["header"], *(c["title"] for c in template["chapters"])):
                self.assertEqual(set(item), {"en", "id"}, kind)
            for chapter in template["chapters"]:
                self.assertIsInstance(chapter["required"], bool)


@unittest.skipUnless(docx, "python-docx is not installed")
class Samples(Case):
    """The analysis files in examples/ are valid; every test breaks one thing."""

    def setUp(self):
        super().setUp()
        shutil.copytree(build_samples.SAMPLES["infrastructure-monitoring"][0], self.root, dirs_exist_ok=True, ignore=shutil.ignore_patterns("bin", "obj"))
        self.workdir, _ = self.start()
        scanner.inventory(self.workdir)
        source = ROOT / "examples" / "analysis" / "infrastructure-monitoring"
        shutil.copytree(source / "screenshots", self.workdir / "screenshots")
        self.files = {p.name: json.loads(p.read_text("utf-8")) for p in source.glob("*.json")}
        self.user, self.admin, self.deployment = (self.files[tools.typed(checks.OUTLINE, k)] for k in config.KINDS)
        self.facts = self.files[checks.DEPLOYMENT]["items"]

    def run_checks(self):
        for name, data in self.files.items():
            scanner.write_json(self.workdir / "analysis" / name, data)
        return checks.run(self.workdir, "all")

    def broken(self, name):
        return self.run_checks()[name][0]

    def test_valid(self):
        results = self.run_checks()
        self.assertEqual({k: problems for k, (problems, _) in results.items() if problems}, {})
        # Without Pillow the checker warns that it could not look for blank images.
        self.assertEqual([w for _, warnings in results.values() for w in warnings if "NOT TESTED" not in w], [])
        self.assertEqual(set(results), {"evidence", "roles", "screenshots", "deployment", "outline", "outline (admin)", "outline (deployment)", "consistency"})

    def test_every_theme_with_every_document_type(self):
        for theme, colors in build_docx.THEMES.items():
            for outline in (self.user, self.admin, self.deployment):
                outline["document"]["theme"] = theme
            self.run_checks()
            for kind in config.KINDS:
                with self.subTest(theme=theme, kind=kind):
                    path = build_docx.build(self.workdir, kind)
                    result = qa_docx.qa(self.workdir, False, kind)
                    self.assertEqual([i for c in result["checks"] for i in c["issues"]], [])
                    self.assertEqual((path.name, result["type"]), (config.DOCUMENT_TYPES[kind]["filename"], kind))
                    self.assertIn(colors[0], zipfile.ZipFile(path).read("word/document.xml").decode())
                    header = docx.Document(str(path)).sections[0].header.paragraphs[0].text
                    self.assertTrue(header.endswith(config.DOCUMENT_TYPES[kind]["header"]["en"]), header)

    def test_theme_of_the_configuration(self):
        del self.user["document"]["theme"]
        self.run_checks()
        path = build_docx.build(self.workdir, "user")
        self.assertIn(build_docx.THEMES["Slate & Steel"][0], zipfile.ZipFile(path).read("word/document.xml").decode())

    def test_table_of_contents(self):
        self.run_checks()
        document = docx.Document(str(build_docx.build(self.workdir, "user")))
        self.assertIn("3.1\tAdd a Server", [p.text for p in document.paragraphs])
        self.assertEqual(qa_docx.hyperlinks(document), [], "every entry leads to a heading")

    def test_deployment_facts_are_not_invented(self):
        body = self.deployment["chapters"][3]["body"]
        for text, message in (("Open port 9443.", "9443"), ("The port 80 is open.", '"80"'), ("Use `systemctl start app`.", "systemctl"), ("See https://monitor.example.test/x.", "monitor.example.test")):
            with self.subTest(text):
                body.append({"type": "paragraph", "text": text})
                self.assertProblem(self.broken("outline (deployment)"), message)
                body.pop()
        body.append({"type": "code", "lines": ["docker compose up -d"]})
        self.assertProblem(self.broken("outline (deployment)"), "docker compose up -d")
        self.facts.append({"id": "DEPLOY-100", "statement": "Compose", "status": "STATICALLY_IDENTIFIED", "supplied_by": "project owner", "values": [{"value": "docker compose up -d"}]})
        self.deployment["chapters"][3]["evidence"].append("DEPLOY-100")
        self.assertEqual(self.broken("outline (deployment)"), [], "the project owner may supply what the repository does not show")

    def test_missing_deployment_information_is_marked(self):
        self.deployment["chapters"][-1]["body"][0]["text"] = "Start the earlier image."
        self.assertProblem(self.broken("outline (deployment)"), "Rollback: no evidence; add a note")
        self.deployment["chapters"].pop()
        self.assertProblem(self.broken("outline (deployment)"), "chapter of type rollback is missing")

    def test_deployment_evidence(self):
        self.facts[1]["values"][0]["value"] = "mcr.microsoft.com/dotnet/sdk:8.0"
        self.assertProblem(self.broken("deployment"), "sdk:8.0")
        self.facts[1] = {"id": "DEPLOY-002", "statement": "Runtime", "status": "STATICALLY_IDENTIFIED"}
        self.assertProblem(self.broken("deployment"), "needs a source")
        self.facts[1] = {"id": "DEPLOY-002", "statement": "Database", "status": "STATICALLY_IDENTIFIED", "sources": [{"file": "Program.cs"}],
                         "values": [{"value": "Server=db;Password=hunter2x", "file": "Program.cs"}]}
        found = self.broken("deployment")
        self.assertProblem(found, "contains a credential")
        self.assertNotIn("hunter2x", str(found))

    def test_audiences_stay_apart(self):
        self.admin["chapters"][1]["audience"] = "user"
        self.user["chapters"][2]["audience"] = "administrator"
        results = self.run_checks()
        self.assertProblem(results["outline (admin)"][0], "belong in the user guide")
        self.assertProblem(results["outline"][0], "belong in the admin guide")

    def test_admin_function_needs_a_restriction(self):
        del self.files[checks.EVIDENCE]["features"][5]["permissions"]
        self.assertProblem(self.broken("outline (admin)"), "nothing in the evidence limits this to administrators")

    def test_documents_agree(self):
        self.admin["document"].update(application_name="Other", theme="Corporate Cobalt")
        self.admin["chapters"][0]["body"][0]["text"] = self.user["chapters"][0]["body"][0]["text"]
        self.admin["chapters"][1]["features"].append(self.user["chapters"][3]["features"][0])
        self.user["chapters"].append({"title": "Roles", "type": "roles"})
        problems, warnings = self.run_checks()["consistency"]
        for text in ("application_name differs", "are in both", "the steps of FEATURE-004", "role matrix is in two documents"):
            self.assertProblem(problems, text)
        self.assertProblem(warnings, "theme differs")

    def test_configured_name(self):
        state = json.loads((self.workdir / "state.json").read_text("utf-8"))
        state["settings"]["project.name"] = "Monitor"
        (self.workdir / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertProblem(self.broken("outline"), 'must be "Monitor"')

    def test_required_rendering(self):
        self.run_checks()
        build_docx.build(self.workdir, "user")
        self.assertEqual(qa_docx.qa(self.workdir, False)["verdict"], "NEEDS MANUAL INSPECTION")
        state = json.loads((self.workdir / "state.json").read_text("utf-8"))
        state["settings"]["quality.require_pdf_rendering"] = True
        (self.workdir / "state.json").write_text(json.dumps(state), encoding="utf-8")
        self.assertEqual(qa_docx.qa(self.workdir, False)["verdict"], "NOT READY")

    def test_type_must_be_selected(self):
        workdir, _ = self.start(kinds=["user"])
        self.assertRaisesRegex(tools.ToolError, "not selected", build_docx.build, workdir, "admin")

    def test_second_sample(self):
        results = build_samples.build("event-management", self.root.parent / "out")
        self.assertEqual([(p.name, [i for c in r["checks"] for i in c["issues"]]) for p, r in results], [("USER_GUIDE.docx", [])])


if __name__ == "__main__":
    unittest.main()
