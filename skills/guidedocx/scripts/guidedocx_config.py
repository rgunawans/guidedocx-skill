#!/usr/bin/env python3
"""Templates and the optional guidedocx.yaml. Python 3.9+, standard library only; used by the other scripts.

The configuration comes from the documented repository, so it is untrusted: only the settings listed in SETTINGS exist,
none of them can approve a command, a database, or a login, and references/safety-policy.md always wins.
"""
import difflib
import json
import re
from pathlib import Path, PurePosixPath, PureWindowsPath

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
CONFIG_NAME = "guidedocx.yaml"
MAX_CONFIG_BYTES = 64_000


class ToolError(Exception):
    pass


# --- Templates -------------------------------------------------------------

def load_templates(folder, keys):
    found = {}
    for path in sorted((TEMPLATES / folder).glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise ToolError(f"template {path.name} is not valid JSON: {error}")
        missing = [k for k in keys if not data.get(k)]
        if missing:
            raise ToolError(f"template {path.name} has no {', '.join(missing)}")
        found[path.stem] = data
    if not found:
        raise ToolError(f"no templates in {TEMPLATES / folder}; install the complete skill folder")
    return found


COLORS = ("primary", "accent", "tint", "zebra")
THEMES = load_templates("themes", ("name", *COLORS))
# user, admin, deployment: the file name without "-guide"
DOCUMENT_TYPES = {k.replace("-guide", ""): v for k, v in
                  load_templates("document-types", ("filename", "title", "header", "audience", "writing", "chapters")).items()}
KINDS = tuple(k for k in ("user", "admin", "deployment") if k in DOCUMENT_TYPES) + tuple(
    k for k in DOCUMENT_TYPES if k not in ("user", "admin", "deployment"))


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower().replace("&", " and ")).strip("-")


def find_theme(name):
    """The four colors of a theme name, id, alias, or custom hex color."""
    custom = re.fullmatch(r"#?([0-9A-Fa-f]{6})", str(name))
    if custom:
        return custom[1].upper(), custom[1].upper(), "E2E8F0", "F8FAFC"
    for key, theme in THEMES.items():
        if slug(name) in (key, *map(slug, theme.get("aliases", []))):
            return tuple(theme[c] for c in COLORS)
    raise ToolError(f"unknown theme {name!r}; use a hex color or one of: {', '.join(t['name'] for t in THEMES.values())}")


# --- YAML subset -----------------------------------------------------------

def without_comment(line):
    quote = closed = None
    for index, char in enumerate(line):
        if quote:
            if char == quote and (quote == "'" or line[index - 1] != "\\"):
                quote, closed = None, index
        # '' inside single quotes is a quote character, so the text goes on.
        elif char in "\"'" and (index == 0 or line[index - 1] in " [,:" or char == "'" == line[index - 1] and closed == index - 1):
            quote = char
        elif char == "#" and (index == 0 or line[index - 1] == " "):
            return line[:index].rstrip()
    return line.rstrip()


ITEM = re.compile(r"""\s*("(?:[^"\\]|\\.)*"|'(?:[^']|'')*'|[^\s,'"\[\]{}][^,\[\]{}]*?)\s*(,|$)""")


def scalar(text, number):
    text = text.strip()
    if text.startswith("["):
        inner, items, at = text[1:-1].strip(), [], 0
        if not text.endswith("]"):
            raise ToolError(f"line {number}: write the list on one line, or one '- item' per line")
        while at < len(inner):
            match = ITEM.match(inner, at)
            if not match:
                raise ToolError(f"line {number}: this list cannot be read")
            items.append(scalar(match[1], number))
            at = match.end()
        return items
    if text.startswith('"'):
        try:
            return json.loads(text)
        except ValueError:
            raise ToolError(f"line {number}: this quoted text cannot be read; use single quotes for text with a backslash")
    if text.startswith("'"):
        if not re.fullmatch(r"'(?:[^']|'')*'", text):
            raise ToolError(f"line {number}: the closing quote is missing or in the wrong place")
        return text[1:-1].replace("''", "'")
    if text[:1] in tuple("{|>&*!%@`") or re.search(r":(\s|$)", text):
        raise ToolError(f"line {number}: this YAML syntax is not supported; put plain text in quotes")
    if text in ("", "~", "null"):
        return None
    if text in ("true", "false"):
        return text == "true"
    # 1.10 stays text: as a number it would become 1.1.
    return int(text) if re.fullmatch(r"-?\d{1,9}", text) else text


def parse_yaml(text):
    """Nested maps, lists of plain values, and comments. Anything else is an error, never a guess."""
    lines = []
    for number, raw in enumerate(text.splitlines(), 1):
        line = without_comment(raw)
        if not line.strip() or line == "---" and not lines:
            continue
        if "\t" in line[:len(line) - len(line.lstrip())]:
            raise ToolError(f"line {number}: indent with spaces, not with tabs")
        lines.append((number, len(line) - len(line.lstrip()), line.strip()))

    def block(at, indent):
        if lines[at][2].startswith(("- ", "-")) and not re.match(r"-\S", lines[at][2]):
            items = []
            while at < len(lines) and lines[at][1] == indent and re.match(r"-(\s|$)", lines[at][2]):
                items.append(scalar(lines[at][2][1:], lines[at][0]))
                at += 1
            return items, at
        found = {}
        while at < len(lines) and lines[at][1] == indent:
            number, _, line = lines[at]
            match = re.match(r"([A-Za-z_][\w-]*)\s*:(?:\s+(.*))?$", line)
            if not match:
                raise ToolError(f"line {number}: expected 'name: value'")
            if match[1] in found:
                raise ToolError(f"line {number}: {match[1]} is written twice")
            at += 1
            nested = at < len(lines) and (lines[at][1] > indent or lines[at][1] == indent and re.match(r"-(\s|$)", lines[at][2]))
            if match[2] is None and nested:
                found[match[1]], at = block(at, lines[at][1])
            else:
                found[match[1]] = scalar(match[2] or "", number)
        return found, at

    if not lines:
        return {}
    result, end = block(0, lines[0][1])
    if end < len(lines):
        raise ToolError(f"line {lines[end][0]}: the indentation does not match the lines above")
    return result


# --- Settings --------------------------------------------------------------

def yes_no(value):
    return None if isinstance(value, bool) else "must be true or false"


def between(low, high):
    return lambda v: None if isinstance(v, int) and not isinstance(v, bool) and low <= v <= high else f"must be a whole number from {low} to {high}"


def short_text(value):
    return None if isinstance(value, str) and re.fullmatch(r"[^\x00-\x1f]{1,80}", value) else "must be text of 1 to 80 characters on one line"


def inside(value):
    """A relative folder that stays inside; checked for both path styles, because the file travels between computers."""
    if not isinstance(value, str) or not value.strip() or re.search(r"[\x00-\x1f*?\"<>|]", value):
        return "must be a folder name"
    parts = PureWindowsPath(value).parts
    if PureWindowsPath(value).drive or PureWindowsPath(value).root or PurePosixPath(value).is_absolute() or ".." in parts or ".git" in map(str.lower, parts):
        return "must be a relative folder inside the project, without '..' and outside .git"
    return None


def listed(check):
    def every(value):
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return "must be a list of texts"
        return next((f"{v!r}: {check(v)}" for v in value if check(v)), None)
    return every


def theme_name(value):
    try:
        return find_theme(value) and None
    except ToolError as error:
        return str(error)


# name: (default, check that returns a problem or None). references/configuration-guide.md documents every entry.
SETTINGS = {
    "project.name": (None, short_text),
    "project.documentation_language": (None, short_text),
    "documentation.default_type": ("user", lambda v: None if v in KINDS else f"must be one of: {', '.join(KINDS)}"),
    "documentation.include_admin_guide": (False, yes_no),
    "documentation.include_deployment_guide": (False, yes_no),
    "documentation.theme": ("corporate-cobalt", theme_name),
    "documentation.output.directory": (".", inside),
    "documentation.output.filename_prefix": ("", lambda v: None if isinstance(v, str) and re.fullmatch(r"[\w -]{0,40}", v)
                                             else "may hold up to 40 letters, digits, spaces, '-' and '_'"),
    "documentation.revision.initial_version": ("1.0", lambda v: None if re.fullmatch(r"\d+\.\d+", str(v)) else "must look like \"1.0\""),
    "analysis.include_folders": ([], listed(inside)),
    "analysis.exclude_patterns": ([], listed(lambda v: None if v.strip("*/. ") else "would leave out the whole repository")),
    "screenshots.enabled": (True, yes_no),
    "screenshots.viewport.width": (1280, between(800, 1920)),
    "screenshots.viewport.height": (800, between(600, 1200)),
    "quality.require_docx_validation": (True, lambda v: None if v is True else "must be true; the document checks cannot be turned off"),
    "quality.require_pdf_rendering": (False, yes_no),
}
SENSITIVE = re.compile(r"(?i)passw|pwd|secret|token|api_?key|credential|connection|private")


def flatten(data, prefix=""):
    for key, value in data.items():
        if isinstance(value, dict) and value and prefix + key not in SETTINGS:
            yield from flatten(value, f"{prefix}{key}.")
        else:
            yield prefix + key, value


def check_settings(data):
    """({setting: value}, [problems]). Problems name settings; the value of an unknown one is never repeated."""
    values, problems = {}, []
    groups = {k.rsplit(".", n)[0] for k in SETTINGS for n in range(1, k.count(".") + 1)}
    for key, value in flatten(data):
        if key in groups and value in (None, {}):
            continue
        if key not in SETTINGS:
            if SENSITIVE.search(key):
                problems.append(f"{key}: not supported. Never store credentials or connections in {CONFIG_NAME}; remove it and change the value if it was real")
                continue
            near = difflib.get_close_matches(key, SETTINGS, 1, 0.75)
            problems.append(f"{key}: not supported" + (f"; did you mean {near[0]}?" if near else ". Permission to run code or to use a database is only given in the conversation"
                                                      if re.search(r"(?i)allow|approv|database|migrat|command|script|login|auth|safety|security", key) else ""))
        elif value is not None:
            problem = SETTINGS[key][1](value)
            if problem:
                problems.append(f"{key}: {problem}")
            else:
                values[key] = value
    return values, problems


def load_config(*folders):
    """(path or None, {setting: value} from the first folder that has a configuration file). Raises for an invalid file."""
    path = next((f / CONFIG_NAME for f in folders if (f / CONFIG_NAME).is_file()), None)
    if path is None:
        return None, {}
    if path.is_symlink() or path.stat().st_size > MAX_CONFIG_BYTES:
        raise ToolError(f"{path}: must be a normal file of at most {MAX_CONFIG_BYTES} bytes")
    try:
        data = parse_yaml(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        raise ToolError(f"{path}: must be saved as UTF-8")
    except ToolError as error:
        raise ToolError(f"{path}: {error}")
    if not isinstance(data, dict):
        raise ToolError(f"{path}: expected 'name: value' entries")
    values, problems = check_settings(data)
    if problems:
        raise ToolError(f"{path} is not valid; nothing was started:\n  " + "\n  ".join(problems))
    return path, values


def effective(values):
    return {key: values.get(key, default) for key, (default, _) in SETTINGS.items()}
