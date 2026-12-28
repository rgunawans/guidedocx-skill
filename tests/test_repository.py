"""Metadata, links, documentation and version numbers of this repository. Run: python -m unittest discover tests"""
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "guidedocx"
sys.dont_write_bytecode = True
sys.path.insert(0, str(SKILL / "scripts"))
import check_analysis as checks  # noqa: E402
import guidedocx_config as config  # noqa: E402
import guidedocx_tools as tools  # noqa: E402

TEXT = (SKILL / "SKILL.md").read_text("utf-8")
DOCS = [p for folder in (ROOT, ROOT / "docs", ROOT / "examples", SKILL, SKILL / "references") for p in sorted(folder.glob("*.md"))
        if not re.fullmatch(r"update\d+\.md", p.name)]


def frontmatter():
    return config.parse_yaml(TEXT.split("---\n")[1])


class Metadata(unittest.TestCase):
    def test_skill_frontmatter(self):
        """Limits of https://agentskills.io/specification"""
        data = frontmatter()
        self.assertLessEqual(set(data), {"name", "description", "license", "compatibility", "metadata", "allowed-tools"})
        self.assertEqual(data["name"], SKILL.name)
        self.assertRegex(data["name"], r"^[a-z0-9]+(-[a-z0-9]+)*$")
        self.assertTrue(0 < len(data["description"]) <= 1024)
        self.assertLessEqual(len(data["compatibility"]), 500)
        self.assertTrue(all(isinstance(v, str) for v in data["metadata"].values()))
        self.assertLess(len(TEXT.splitlines()), 500)

    def test_codex_metadata(self):
        data = config.parse_yaml((SKILL / "agents" / "openai.yaml").read_text("utf-8"))
        self.assertEqual(set(data), {"interface"})
        self.assertEqual(set(data["interface"]), {"display_name", "short_description", "default_prompt"})
        self.assertIn(f"${SKILL.name}", data["interface"]["default_prompt"])

    def test_version(self):
        version = frontmatter()["metadata"]["version"]
        self.assertRegex(version, r"^\d+\.\d+\.\d+(-(beta|rc)\.\d+)?$")
        self.assertEqual(re.findall(r"(?m)^## \[(\d[^\]]*)\]", (ROOT / "CHANGELOG.md").read_text("utf-8"))[0], version)
        self.assertIn(f"version {version}", (ROOT / "README.md").read_text("utf-8"), "the compatibility table names the tested version")
        if os.environ.get("GITHUB_REF_TYPE") == "tag":
            self.assertEqual(os.environ["GITHUB_REF_NAME"], f"v{version}")
            self.assertNotIn("not released yet", (ROOT / "CHANGELOG.md").read_text("utf-8"))


class Documentation(unittest.TestCase):
    def test_links_and_images(self):
        for path in DOCS:
            for target in re.findall(r"\]\(([^)\s]+)\)", path.read_text("utf-8")):
                if not re.match(r"https?://|#", target):
                    with self.subTest(file=path.name, target=target):
                        self.assertTrue((path.parent / target.split("#")[0]).exists())

    def test_every_reference_is_used(self):
        for path in (SKILL / "references").glob("*.md"):
            others = "\n".join(p.read_text("utf-8") for p in [SKILL / "SKILL.md", *(SKILL / "references").glob("*.md")] if p != path)
            self.assertIn(path.name, others)

    def test_settings_are_documented(self):
        text = (SKILL / "references" / "configuration-guide.md").read_text("utf-8")
        table = dict(re.findall(r"(?m)^\| `([a-z_.]+)` \| ([^|]+) \|", text))
        self.assertEqual(set(table), set(config.SETTINGS))
        for name, (default, _) in config.SETTINGS.items():
            shown = {True: "true", False: "false", "": "empty", "1.0": '"1.0"'}.get(default, str(default)) if not isinstance(default, list) else "[]"
            if default is not None:
                self.assertEqual(table[name].strip("` "), shown, name)
        for theme in config.THEMES:
            self.assertIn(f"`{theme}`", text)

    def test_examples_of_the_configuration(self):
        found = 0
        for path in (SKILL / "references" / "configuration-guide.md", ROOT / "README.md"):
            for block in re.findall(r"```yaml\n(.*?)```", path.read_text("utf-8"), re.S):
                self.assertEqual(config.check_settings(config.parse_yaml(block))[1], [])
                found += 1
        self.assertEqual(found, 3)

    def test_document_types_are_documented(self):
        guide = (SKILL / "references" / "document-types.md").read_text("utf-8")
        for kind, template in config.DOCUMENT_TYPES.items():
            self.assertIn(f"| `{kind}` | `{template['filename']}` |", guide)
            self.assertIn(tools.typed(checks.OUTLINE, kind), guide)
            self.assertIn(template["filename"], TEXT)


class Examples(unittest.TestCase):
    def test_no_secret_or_personal_data(self):
        patterns = {**checks.SECRETS, **checks.PERSONAL}
        for path in (ROOT / "examples").rglob("*"):
            if path.is_file() and not {"bin", "obj"} & set(path.parts) and path.suffix in (".json", ".txt", ".md", ".cs", ".cshtml", ".yaml"):
                for kind, pattern in patterns.items():
                    if (kind, path.suffix) == ("credential", ".cs"):
                        continue  # matches the line that reads the password from the settings
                    with self.subTest(file=path.name, kind=kind):
                        self.assertIsNone(pattern.search(path.read_text("utf-8")))


if __name__ == "__main__":
    unittest.main()
