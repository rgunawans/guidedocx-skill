#!/usr/bin/env python3
"""Checks the analysis files that the agent writes against the repository. Python 3.9+; `screenshots` uses python-docx.

  evidence <workdir>      documentation-evidence.json: files, lines, symbols, labels, routes, and statuses
  roles <workdir>         role-permission-matrix.json: every confirmed cell needs evidence of its own level
  screenshots <workdir>   screenshots.json: image, page, and privacy checks; writes the status of each entry
  deployment <workdir>    deployment-evidence.json: every command, port, path, and setting against its source
  outline <workdir>       documentation-outline.json, and .admin.json or .deployment.json for the other document types:
                          chapters, steps, and labels against the evidence; several documents also against each other
  all <workdir>           all of the above that exist, in this order

All files are in <workdir>/analysis, images in <workdir>/screenshots. Exit 1 when a check fails.
"""
import argparse
import html
import os
import re
import sys
import zlib
from pathlib import Path
from urllib.parse import urlsplit

import guidedocx_config as config
import guidedocx_tools as tools
from guidedocx_tools import ToolError, read, read_json
from inspect_project import route_pattern, without_comments, write_json

EVIDENCE, ROLES, SCREENSHOTS, OUTLINE, DEPLOYMENT = ("documentation-evidence.json", "role-permission-matrix.json", "screenshots.json",
                                                     "documentation-outline.json", "deployment-evidence.json")
STATUSES = ("VERIFIED", "STATICALLY_IDENTIFIED", "NEEDS_TEAM_VERIFICATION")
PERMISSIONS = ("CONFIRMED_ALLOW", "CONFIRMED_DENY", "CONDITIONAL", "NOT_IDENTIFIED", "NEEDS_VERIFICATION")
UNCONFIRMED = "[NEEDS TEAM VERIFICATION]"
BLOCK_TYPES = {"paragraph": "text", "note": "text", "bullets": "items", "steps": "items", "table": "rows", "screenshot": "id"}
SOURCE_NAME = re.compile(r"(?i)\b[\w/\\.-]+\.(cs|razor|cshtml|csproj|tsx?|jsx?|vue|dart|py|java|kt|php|xaml|sql)\b")


def load(workdir, name, required=True):
    path = workdir / "analysis" / name
    if not path.is_file():
        if required:
            raise ToolError(f"{path} does not exist")
        return None
    data = read_json(path)
    if not data:
        raise ToolError(f"{path} is not a JSON object")
    if data.get("schema_version") != 1:
        raise ToolError(f"{path}: schema_version must be 1")
    return data


def normal(text):
    return re.sub(r"\s+", " ", html.unescape(str(text))).strip()


def repeated(values):
    return sorted({str(v) for v in values if values.count(v) > 1})


class Repository:
    """Read-only lookups for cited sources. Only files that the inventory covers can be cited."""

    def __init__(self, workdir):
        self.root = Path(tools.load_state(workdir)["root"]).resolve()
        self.inventory = load(workdir, "repository-inventory.json")
        self.texts = {}

    def text(self, name):
        """Content, or None when the path is missing or leaves the repository."""
        if name not in self.texts:
            path = (self.root / str(name)).resolve()
            self.texts[name] = read(path) if name and self.root in path.parents and path.is_file() else None
        return self.texts[name]

    def source_problems(self, source):
        name, text = source.get("file"), self.text(source.get("file"))
        if text is None:
            return [f"source file not found: {name}"]
        lines = text.splitlines()
        first = source.get("line_start", 1)
        last = source.get("line_end", first if "line_start" in source else len(lines))
        if not (isinstance(first, int) and isinstance(last, int) and 1 <= first <= last <= max(len(lines), 1)):
            return [f"lines {first}-{last} do not exist in {name} ({len(lines)} lines)"]
        symbol = str(source.get("symbol") or "").rsplit(".", 1)[-1]
        # A Razor or Vue component is named by its file, not by its text.
        if symbol and symbol != Path(name).name.split(".")[0] and not re.search(rf"\b{re.escape(symbol)}\b", "\n".join(lines[first - 1:last])):
            return [f"{symbol} does not occur in {name} lines {first}-{last}"]
        return []

    def contains(self, name, wanted):
        text = self.text(name)
        if text is None:
            return False
        shown = normal(without_comments(text, Path(name).suffix.lower()))
        # Windows Forms marks the access key with & inside the label.
        return normal(wanted) in shown or str(name).endswith(".cs") and normal(wanted) in re.sub(r"&(?=\w)", "", shown)


# --- Evidence --------------------------------------------------------------

def check_evidence(workdir, evidence, repository):
    problems, features = [], evidence.get("features") or []
    inventory = repository.inventory
    routes = {r.get("route") for k in ("pages", "endpoints", "navigation") for r in inventory[k] if r.get("route")}
    if not features:
        problems.append("no features")
    problems += [f"duplicate id {i}" for i in repeated([f.get("id") for f in features])]
    problems += [f"duplicate feature name {n}" for n in repeated([normal(f.get("name")).casefold() for f in features])]
    for feature in features:
        def fail(text):
            problems.append(f"{feature.get('id', '?')}: {text}")

        for key in ("id", "name", "description"):
            if not feature.get(key):
                fail(f"{key} is missing")
        status, sources = feature.get("status"), feature.get("sources") or []
        broken = [p for s in sources for p in repository.source_problems(s)]
        for text in broken:
            fail(text)
        if status not in STATUSES:
            fail(f"status must be one of {', '.join(STATUSES)}")
        if status == "STATICALLY_IDENTIFIED" and not sources:
            fail("STATICALLY_IDENTIFIED needs a source")
        runtime = feature.get("runtime_evidence") or []
        if status == "VERIFIED" and not runtime:
            fail("VERIFIED needs runtime_evidence; code alone is STATICALLY_IDENTIFIED")
        for item in runtime:
            missing = [k for k in ("method", "date", "observation") if not item.get(k)]
            if missing:
                fail(f"runtime_evidence without {', '.join(missing)}")
        if status == "NEEDS_TEAM_VERIFICATION" and not feature.get("gaps"):
            fail("NEEDS_TEAM_VERIFICATION needs a gap that says what is missing")
        for route in feature.get("routes") or []:
            if route not in routes:
                fail(f"route {route} is not in the repository inventory")
        for kind, key in (("ui_elements", "label"), ("validations", "message"), ("messages", "message")):
            for item in feature.get(kind) or []:
                if item.get(key) and not repository.contains(item.get("file"), item[key]):
                    fail(f"{key} \"{item[key]}\" does not occur in {item.get('file')}")
                elif kind == "ui_elements" and not item.get(key):
                    fail("ui_elements entry without a label")
        for item in feature.get("validations") or []:
            if item.get("side") not in ("client", "server", "shared"):
                fail("validations need side: client, server or shared")
        for item in feature.get("permissions") or []:
            if item.get("level") not in ("menu", "page", "operation", "data"):
                fail("permissions need level: menu, page, operation or data")
            for text in repository.source_problems(item):
                fail(text)
    cited = {s.get("file") for f in features for s in f.get("sources") or []} | {u.get("file") for f in features for u in f.get("ui_elements") or []}
    warnings = [f"page without a feature: {p.get('route') or p['name']} ({p['page_file']})" for p in inventory["pages"]
                if p.get("page_file") and not p.get("layout") and p["page_file"] not in cited]
    write_matrix(workdir / "analysis" / "evidence-matrix.md", features)
    return problems, warnings


def completeness(feature):
    parts = ("sources", "routes", "navigation", "ui_elements", "validations", "permissions", "runtime_evidence")
    return f"{sum(bool(feature.get(p)) for p in parts)}/{len(parts)}"


def write_matrix(path, features):
    def cell(value):
        return normal(value).replace("|", "\\|")

    rows = ["# Evidence Matrix (internal, not part of the user guide)", "",
            "| ID | Feature | Sources | Routes | Status | Completeness | Gaps |", "|---|---|---|---|---|---|---|"]
    for f in features:
        sources = "; ".join(f"{s.get('file')}" + (f":{s['line_start']}" if "line_start" in s else "") + (f" ({s['symbol']})" if s.get("symbol") else "")
                            for s in f.get("sources") or [])
        rows.append("| " + " | ".join(cell(v) for v in (f.get("id"), f.get("name"), sources or "-", ", ".join(f.get("routes") or []) or "-",
                                                        str(f.get("status")).replace("_", " "), completeness(f), "; ".join(f.get("gaps") or []) or "-")) + " |")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


# --- Roles and permissions -------------------------------------------------

def cells(permission):
    """(name, level, cell) for the menu, page, data, and operation cells of one role."""
    for level in ("menu", "page", "data"):
        if level in permission:
            yield level, level, permission[level]
    for name, value in (permission.get("operations") or {}).items():
        yield name, "operation", value


def check_roles(matrix, evidence, repository):
    problems = []
    names = {r.get("name") for r in matrix.get("roles") or []}
    known = {f.get("id") for f in evidence.get("features") or []}
    rule_levels = {}
    for rule in repository.inventory["authorization"]["rules"]:
        rule_levels.setdefault((rule["file"], rule["line"]), set()).add(rule["level"])
    for role in matrix.get("roles") or []:
        sources = role.get("sources") or []
        if not any(repository.contains(s.get("file"), role.get("name")) for s in sources):
            problems.append(f"role {role.get('name')}: the name does not occur in a cited source")
    for feature in matrix.get("features") or []:
        if feature.get("feature_id") not in known:
            problems.append(f"{feature.get('feature_id')}: not in {EVIDENCE}")
        for permission in feature.get("permissions") or []:
            role = permission.get("role")
            if role not in names:
                problems.append(f"{feature.get('feature_id')}: role {role} is not in roles")
            for name, level, cell in cells(permission):
                where, status = f"{feature.get('feature_id')} / {role} / {name}", cell.get("status")
                if status not in PERMISSIONS:
                    problems.append(f"{where}: status must be one of {', '.join(PERMISSIONS)}")
                if status == "CONDITIONAL" and not cell.get("condition"):
                    problems.append(f"{where}: CONDITIONAL needs a condition")
                if status not in ("CONFIRMED_ALLOW", "CONFIRMED_DENY", "CONDITIONAL"):
                    continue
                if cell.get("basis") == "RUNTIME":
                    if not cell.get("observation"):
                        problems.append(f"{where}: RUNTIME needs an observation")
                    continue
                if cell.get("basis") != "STATIC":
                    problems.append(f"{where}: basis must be STATIC or RUNTIME")
                    continue
                # Opening a page shows its data, so a page rule also supports viewing. No other level carries over.
                accepted = {level, "page"} if name == "view" else {level}
                sources = cell.get("sources") or []
                if not any(s.get("level") in accepted for s in sources):
                    problems.append(f"{where}: needs a source of level {level}; a {'menu' if level != 'menu' else 'page'} rule does not prove it")
                for source in sources:
                    problems += [f"{where}: {p}" for p in repository.source_problems(source)]
                    found = rule_levels.get((source.get("file"), source.get("line_start")))
                    if found and source.get("level") not in found:
                        problems.append(f"{where}: {source['file']}:{source['line_start']} is a {'/'.join(sorted(found))} rule, not {source.get('level')}")
    return problems


def decided_share(matrix):
    found = [c.get("status") for f in matrix.get("features") or [] for p in f.get("permissions") or [] for _, _, c in cells(p)]
    return sum(s in ("CONFIRMED_ALLOW", "CONFIRMED_DENY", "CONDITIONAL") for s in found) / len(found) if found else 0


# --- Screenshots -----------------------------------------------------------

ERROR_TEXT = re.compile(r"(?i)unhandled (?:error|exception)|stack ?trace|\b(?:404|500|502|503)\b[^\n]{0,30}(?:error|not found|unavailable)|page not found|"
                        r"this site can.t be reached|connection refused|ERR_[A-Z_]+|attempting to reconnect|cannot (?:GET|POST) /|"
                        r"internal server error|whitelabel error page|application error")
SECRETS = {
    "token or key": re.compile(r"\beyJ[\w-]{10,}\.[\w-]{10,}|\b(?:sk|pk|ghp|xox[bp])[-_][\w-]{16,}|\bAKIA[0-9A-Z]{16}\b"),
    "credential": re.compile(r"(?i)\b(?:password|passwd|kata sandi|secret|api[ _-]?key)\s*[:=]\s*\S{4,}"),
    "connection string": re.compile(r"(?i)\b(?:server|data source)=[^;\n]+;|\b(?:postgres|mysql|mongodb|redis)\w*://"),
}
PERSONAL = {
    "email address": re.compile(r"(?i)[\w.+-]+@(?!(?:[\w-]+\.)*(?:example\.\w+|[\w-]+\.(?:test|example|invalid)|localhost)\b)[\w-]+\.[\w.]+"),
    "phone number": re.compile(r"(?<!\d)(?:\+62|62|0)8\d{1,3}[ -]?\d{3,4}[ -]?\d{3,5}(?!\d)"),
    "identity or card number": re.compile(r"(?<!\d)(?:\d{16}|\d{4}(?: \d{4}){3})(?!\d)"),
}


def image_problems(path):
    """(problems, (width, height)). python-docx reads the header; a PNG is also decompressed in full."""
    try:
        from docx.image.exceptions import InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError
        from docx.image.image import Image
    except ImportError:
        raise ToolError("python-docx is not installed; ask the user before installing it")
    data = path.read_bytes()
    if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        return ["not a PNG or JPEG image"], None
    try:
        image = Image.from_blob(data)
        size = image.px_width, image.px_height
    except (InvalidImageStreamError, UnexpectedEndOfFileError, UnrecognizedImageError, KeyError, ValueError):
        return ["damaged or incomplete image file"], None
    if data.startswith(b"\xff\xd8"):
        return ([] if b"\xff\xd9" in data[-64:] else ["incomplete JPEG file"]), size
    at, pixels, ended = 8, zlib.decompressobj(), False
    try:
        while at < len(data):
            length, kind = int.from_bytes(data[at:at + 4], "big"), data[at + 4:at + 8]
            body = data[at + 8:at + 8 + length]
            if zlib.crc32(kind + body) != int.from_bytes(data[at + 8 + length:at + 12 + length], "big"):
                return ["damaged PNG data"], size
            if kind == b"IDAT":
                pixels.decompress(body)
            ended = ended or kind == b"IEND"
            at += 12 + length
    except zlib.error:
        return ["damaged PNG data"], size
    return ([] if ended and pixels.eof else ["incomplete PNG file"]), size


def is_blank(path):
    """True or False, or None when Pillow is not installed."""
    try:
        from PIL import Image
    except ImportError:
        return None
    with Image.open(path) as image:
        histogram = image.convert("L").histogram()
    return max(histogram) / sum(histogram) > 0.995


def check_screenshot(workdir, shot, features):
    """(status, problems, checks that were not possible)."""
    problems, untested = [], []
    if shot.get("feature_id") not in features:
        problems.append(f"feature {shot.get('feature_id')} is not in {EVIDENCE}")
    if shot.get("placeholder"):
        if not all((shot["placeholder"].get(k) for k in ("reason", "description"))):
            problems.append("placeholder needs a reason and a description of the screen to capture")
        if shot.get("filename"):
            problems.append("a placeholder has no image file; remove filename")
        return "REJECTED" if problems else "PLACEHOLDER", problems, untested
    folder = (workdir / "screenshots").resolve()
    path = (folder / str(shot.get("filename") or "")).resolve()
    if not path.is_file() or folder not in path.parents:
        return "REJECTED", problems + [f"image not found: {shot.get('filename')}"], untested
    problems += [f"{k} is missing" for k in ("route", "captured_at", "capture_method", "environment") if not shot.get(k)]
    found, size = image_problems(path)
    problems += found
    shot["sha256"] = tools.sha256(path)
    if size:
        shot["image_size"] = {"width": size[0], "height": size[1]}
        if size[0] < 300 or size[1] < 150:
            problems.append(f"too small to read: {size[0]}x{size[1]}")
    if not found:
        blank = is_blank(path)
        if blank:
            problems.append("the image is blank")
        elif blank is None:
            untested.append("blank image (Pillow is not installed)")
    if shot.get("final_url") and shot.get("route", "").startswith("/"):
        actual = urlsplit(shot["final_url"]).path.strip("/").lower()
        if not route_pattern(shot["route"]).fullmatch(re.sub(r"(^|/)index$", "", actual)):
            problems.append(f"the browser ended on /{actual}, not on {shot['route']}")
    text_file = folder / f"{shot.get('id')}.txt"
    if text_file.is_file():
        text, expected = normal(read(text_file)), shot.get("expected_text") or []
        if not expected:
            problems.append("expected_text is missing: name labels that only the intended page shows")
        problems += [f"expected text not on the page: {t}" for t in expected if normal(t).casefold() not in text.casefold()]
        error = ERROR_TEXT.search(text)
        if error and not any(error[0].casefold() in normal(t).casefold() for t in expected):
            problems.append(f"looks like an error page: {error[0][:60]}")
        # Kinds only: the matched value must not reach the output.
        problems += [f"shows a {kind}; hide it or capture again" for kind, rx in SECRETS.items() if rx.search(text)]
        if shot.get("data") != "synthetic":
            problems += [f"may show a real {kind}; capture again with synthetic data" for kind, rx in PERSONAL.items() if rx.search(text)]
    else:
        untested.append(f"page text ({text_file.name} was not saved)")
    review = shot.get("visual_review") or {}
    if review.get("result") not in (None, "", "OK"):
        problems.append(f"visual review: {review['result']}")
    return "REJECTED" if problems else "VERIFIED" if review.get("result") == "OK" else "NEEDS_REVIEW", problems, untested


def check_screenshots(workdir, data, evidence):
    features = {f.get("id") for f in evidence.get("features") or []}
    problems, warnings, shots = [], [], data.get("screenshots") or []
    problems += [f"duplicate id {i}" for i in repeated([s.get("id") for s in shots])]
    for shot in shots:
        if not re.fullmatch(r"[\w-]+", str(shot.get("id") or "")):
            problems.append(f"invalid id: {shot.get('id')}")
            shot["status"] = "REJECTED"
            continue
        shot["status"], found, untested = check_screenshot(workdir, shot, features)
        problems += [f"{shot['id']}: {p}" for p in found]
        warnings += [f"{shot['id']}: NOT TESTED {u}" for u in untested]
        if shot["status"] == "NEEDS_REVIEW":
            problems.append(f"{shot['id']}: look at the image, then record visual_review")
    first = {}
    for shot in shots:
        if shot.get("placeholder") or not shot.get("sha256"):
            continue
        if shot["sha256"] in first:
            problems.append(f"{shot['id']}: same image as {first[shot['sha256']]}")
            shot["status"] = "REJECTED"
        first.setdefault(shot["sha256"], shot["id"])
    write_json(workdir / "analysis" / SCREENSHOTS, data)
    return problems, warnings


# --- Outline ---------------------------------------------------------------

def texts_of(value):
    """Every string in a JSON value."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, (list, dict)):
        for item in value.values() if isinstance(value, dict) else value:
            yield from texts_of(item)


def check_document(outline, repository, kind, settings):
    """Problems of the document block and of everything that every document type has in common."""
    problems, inventory = [], repository.inventory
    document, chapters = outline.get("document") or {}, outline.get("chapters") or []
    problems += [f"document.{k} is missing" for k in ("application_name", "application_version", "title", "revision", "date", "language") if not document.get(k)]
    if settings["project.name"] and document.get("application_name") != settings["project.name"]:
        problems.append(f"document.application_name must be \"{settings['project.name']}\", the project.name of {config.CONFIG_NAME}")
    # A computed version ($(BuildVersion)) may be resolved by hand, but only from a file that holds the literal value.
    resolved = inventory["application"]["version_notes"] and repository.contains(document.get("version_source"), document.get("application_version"))
    if document.get("application_version") != inventory["application"]["version"] and not resolved:
        problems.append(f"document.application_version must be \"{inventory['application']['version']}\", the detected value")
    if not re.fullmatch(r"\d+\.\d+", str(document.get("revision"))):
        problems.append("document.revision must look like 1.0")
    history = document.get("history") or []
    if [h.get("revision") for h in history].count(document.get("revision")) != 1:
        problems.append("document.history needs one row for the current revision")
    problems += [f"duplicate chapter {t}" for t in repeated([normal(c.get("title")).casefold() for c in chapters])]
    template = config.DOCUMENT_TYPES[kind]["chapters"]
    allowed, blocks = [c["type"] for c in template], {**BLOCK_TYPES, **({"code": "lines"} if kind == "deployment" else {})}
    for chapter in chapters:
        title = chapter.get("title") or "?"
        if chapter.get("type") not in allowed:
            problems.append(f"{title}: type must be one of {', '.join(allowed)}")
        for block in chapter.get("body") or []:
            key = blocks.get(block.get("type"))
            if not key or not block.get(key):
                problems.append(f"{title}: body block {block.get('type')} needs {key or 'a type from ' + ', '.join(blocks)}")
            elif block["type"] == "table" and (not block.get("header") or any(len(r) != len(block["header"]) for r in block["rows"])):
                problems.append(f"{title}: every table row needs as many cells as the header")
    present = {c.get("type") for c in chapters}
    problems += [f"chapter of type {c['type']} is missing" for c in template if c["required"] and c["type"] not in present]
    return problems


def chapter_order(outline, kind):
    """A recommendation, because an application can have a good reason for another order."""
    order = [c["type"] for c in config.DOCUMENT_TYPES[kind]["chapters"]]
    found = [c["type"] for c in outline.get("chapters") or [] if c.get("type") in order]
    return [] if found == sorted(found, key=order.index) else [f"chapters are not in the usual order: {', '.join(order)}"]


def feature_ids(outline):
    return {i.get("feature_id") for c in outline.get("chapters") or [] for i in c.get("features") or []}


def check_outline(outline, evidence, repository, screenshots, matrix, kind="user", others=None):
    """Problems of a user or admin guide. `others` holds the outlines of the other selected documents."""
    others = others or {}
    problems, inventory = [], repository.inventory
    chapters = outline.get("chapters") or []
    default_audience = "administrator" if kind == "admin" else "user"
    features = {f.get("id"): f for f in evidence.get("features") or []}
    shots = {s.get("id"): s for s in (screenshots or {}).get("screenshots") or []}
    menu_labels = {normal(t) for n in inventory["navigation"] for t in (n["label"], *n.get("parents", []))}
    all_labels = menu_labels | {normal(u.get("label")) for f in features.values() for u in f.get("ui_elements") or []}
    used, used_shots = [], []

    def bold_labels(where, value, allowed):
        for text in texts_of(value):
            for label in re.findall(r"\*\*(.+?)\*\*", text):
                if normal(label) not in allowed:
                    problems.append(f"{where}: \"{label}\" is not a label in the evidence")

    def screenshot(where, name, feature_id=None):
        used_shots.append(name)
        shot = shots.get(name)
        if not shot:
            problems.append(f"{where}: screenshot {name} is not in {SCREENSHOTS}")
        elif shot.get("status") not in ("VERIFIED", "PLACEHOLDER"):
            problems.append(f"{where}: screenshot {name} is {shot.get('status', 'not checked')}")
        elif feature_id and shot.get("feature_id") != feature_id:
            problems.append(f"{where}: screenshot {name} belongs to {shot.get('feature_id')}")

    for chapter in chapters:
        title, chapter_type, audience = chapter.get("title") or "?", chapter.get("type"), chapter.get("audience", default_audience)
        if audience not in ("user", "administrator"):
            problems.append(f"{title}: audience must be user or administrator")
        elif kind == "admin" and audience == "user":
            problems.append(f"{title}: tasks of ordinary users belong in the user guide")
        elif kind == "user" and "admin" in others and audience == "administrator":
            problems.append(f"{title}: administrator tasks belong in the admin guide, which was also selected")
        if chapter_type == "features" and not chapter.get("features"):
            problems.append(f"{title}: chapter without a feature")
        if chapter_type != "features" and not chapter.get("features") and not chapter.get("body") and chapter_type != "roles":
            problems.append(f"{title}: empty chapter")
        if chapter_type == "roles" and (matrix is None or decided_share(matrix) < 0.5):
            problems.append(f"{title}: less than half of the permissions are known; leave the role matrix out")
        for block in chapter.get("body") or []:
            if block.get("type") == "screenshot" and block.get("id"):
                screenshot(title, block["id"])
        bold_labels(title, chapter.get("body"), all_labels)
        for item in chapter.get("features") or []:
            name = item.get("feature_id")
            feature, where = features.get(name), f"{title} / {name}"
            used.append((name, audience))
            if feature is None:
                problems.append(f"{where}: no evidence for this feature")
                continue
            for key in ("purpose", "steps", "screenshots"):
                if not item.get(key):
                    problems.append(f"{where}: {key} is missing")
            if feature.get("status") == "NEEDS_TEAM_VERIFICATION" and not item.get("notes"):
                problems.append(f"{where}: needs a note, because the feature is not confirmed")
            if kind == "admin" and not feature.get("permissions") and not any(str(n).startswith(UNCONFIRMED) for n in item.get("notes") or []):
                problems.append(f"{where}: nothing in the evidence limits this to administrators; add the permission, or a note that starts with {UNCONFIRMED}")
            if item.get("access") and not feature.get("permissions"):
                problems.append(f"{where}: access needs permissions in the evidence")
            if item.get("expected_result") and feature.get("status") != "VERIFIED":
                problems.append(f"{where}: expected_result needs a VERIFIED feature; quote a message from the evidence instead")
            own = {normal(u.get("label")) for u in feature.get("ui_elements") or []}
            bold_labels(where, item, own | menu_labels)
            known = {normal(m.get("message")) for k in ("validations", "messages") for m in feature.get(k) or [] if m.get("message")}
            for message in item.get("messages") or []:
                if normal(message.get("text")) not in known:
                    problems.append(f"{where}: message \"{message.get('text')}\" is not in the evidence")
            for shot in item.get("screenshots") or []:
                screenshot(where, shot, name)
    for text in texts_of([[c.get("title"), c.get("body"), c.get("features")] for c in chapters]):
        found = SOURCE_NAME.search(text)
        if found:
            problems.append(f"source file name in the guide text: {found[0]}")
    problems += [f"{i} appears twice for the same audience" for i in sorted({n for n, a in used if used.count((n, a)) > 1 and n})]
    problems += [f"screenshot {s} is used twice" for s in repeated(used_shots)]
    excluded = {e.get("feature_id"): e.get("reason") for e in outline.get("excluded") or []}
    for name in features.keys() - {n for n, _ in used} - {n for o in others.values() for n in feature_ids(o)}:
        if not excluded.get(name):
            problems.append(f"{name}: neither in a chapter nor in excluded with a reason")
    return sorted(set(problems), key=problems.index)


# --- Deployment ------------------------------------------------------------

def check_deployment(data, repository):
    """Every item comes from the repository or, with supplied_by, from the project owner."""
    problems, items = [], data.get("items") or []
    problems += [] if items else ["no items"]
    problems += [f"duplicate id {i}" for i in repeated([i.get("id") for i in items])]
    for item in items:
        name, status, sources = item.get("id", "?"), item.get("status"), item.get("sources") or []
        problems += [f"{name}: {k} is missing" for k in ("id", "statement") if not item.get(k)]
        if status not in STATUSES:
            problems.append(f"{name}: status must be one of {', '.join(STATUSES)}")
        if status == "VERIFIED" and not item.get("runtime_evidence"):
            problems.append(f"{name}: VERIFIED needs runtime_evidence; a file alone is STATICALLY_IDENTIFIED")
        if status == "STATICALLY_IDENTIFIED" and not sources and not item.get("supplied_by"):
            problems.append(f"{name}: needs a source in the repository, or supplied_by when the project owner gave this information")
        if status == "NEEDS_TEAM_VERIFICATION" and not item.get("gaps"):
            problems.append(f"{name}: NEEDS_TEAM_VERIFICATION needs a gap that says what is missing")
        problems += [f"{name}: {p}" for s in sources for p in repository.source_problems(s)]
        leaks = secrets_in(item)
        problems += [f"{name}: contains a {k}; name the setting, never its value" for k in leaks]
        # The messages below repeat the value, so they must not run for a secret.
        for value in item.get("values") or [] if not leaks else ():
            text = value.get("value") if isinstance(value, dict) else None
            if not text:
                problems.append(f"{name}: a value needs \"value\" and the \"file\" that holds it")
            elif not item.get("supplied_by") and not repository.contains(value.get("file"), text):
                problems.append(f"{name}: value \"{text}\" does not occur in {value.get('file')}")
    return problems


def secrets_in(value):
    text = "\n".join(texts_of(value))
    return [kind for kind, rx in SECRETS.items() if rx.search(text)]


NUMBERED = re.compile(r"(?i)\bports?\s+(\d{2,5})\b|(?<=[\w\])]):(\d{3,5})\b")


def check_deployment_outline(outline, deployment):
    """Commands, addresses, and ports must be values of the evidence; a chapter without evidence must say so."""
    items = {i.get("id"): i for i in deployment.get("items") or []}
    problems, used = [], set()
    known = {normal(v["value"]) for i in items.values() for v in i.get("values") or [] if isinstance(v, dict) and v.get("value")}

    def supported(text):
        """The text is a value or a complete part of one: 80 is not a part of 8080."""
        whole = re.compile(rf"(?<![\w.-]){re.escape(normal(text))}(?![\w-])")
        return any(whole.search(value) for value in known)

    for chapter in outline.get("chapters") or []:
        title, cited, body = chapter.get("title") or "?", chapter.get("evidence") or [], chapter.get("body") or []
        used.update(cited)
        problems += [f"{title}: {i} is not in {DEPLOYMENT}" for i in cited if i not in items]
        if chapter.get("features"):
            problems.append(f"{title}: a deployment guide has no features")
        if not body:
            problems.append(f"{title}: empty chapter")
        notes = [str(b.get("text")) for b in body if b.get("type") == "note"]
        open_items = not cited or any(items[i].get("status") == "NEEDS_TEAM_VERIFICATION" for i in cited if i in items)
        if open_items and not any(n.startswith(UNCONFIRMED) for n in notes):
            problems.append(f"{title}: {'not confirmed' if cited else 'no evidence'}; add a note that starts with {UNCONFIRMED}")
        for block in body:
            if block.get("type") == "code":
                problems += [f"{title}: command \"{line}\" is not in the evidence" for line in block.get("lines") or [] if normal(line) and not supported(line)]
        for text in texts_of([b for b in body if b.get("type") != "code"]):
            for value in re.findall(r"`([^`]+)`", text) + re.findall(r"https?://[^\s`)]+", text) + [a or b for a, b in NUMBERED.findall(text)]:
                if not supported(value.rstrip(".,;")):
                    problems.append(f"{title}: \"{value}\" is not a value in the evidence")
        problems += [f"{title}: contains a {k}" for k in secrets_in(body)]
    excluded = {e.get("evidence_id"): e.get("reason") for e in outline.get("excluded") or []}
    problems += [f"{i}: neither in a chapter nor in excluded with a reason" for i in items if i not in used and not excluded.get(i)]
    return sorted(set(problems), key=problems.index)


# --- Several documents -----------------------------------------------------

def check_consistency(outlines):
    """(problems, warnings) between the documents of one run."""
    problems, warnings, (first, *rest) = [], [], outlines
    for kind in rest:
        for key in ("application_name", "application_version", "date", "language"):
            values = [outlines[k].get("document", {}).get(key) for k in (first, kind)]
            if values[0] != values[1]:
                problems.append(f"document.{key} differs: {first} \"{values[0]}\", {kind} \"{values[1]}\"")
        for key in ("theme", "page_size"):
            if len({outlines[k].get("document", {}).get(key) for k in (first, kind)}) > 1:
                warnings.append(f"document.{key} differs between {first} and {kind}; keep that only when the user asked for it")
    seen = {}
    if sum(any(c.get("type") == "roles" for c in o.get("chapters") or []) for o in outlines.values()) > 1:
        problems.append("the role matrix is in two documents; keep it in the admin guide")
    for kind, outline in outlines.items():
        chapters = outline.get("chapters") or []
        long_texts = {normal(t) for t in texts_of([[c.get("body"), c.get("features")] for c in chapters]) if len(normal(t)) >= 80}
        steps = {(i.get("feature_id"), *map(normal, i.get("steps") or [])) for c in chapters for i in c.get("features") or []}
        for part in long_texts | steps:
            if part in seen:
                shown = f"\"{part[:60]}...\"" if isinstance(part, str) else f"the steps of {part[0]}"
                problems.append(f"{shown} are in both the {seen[part]} and the {kind} guide; keep them in one and refer to it from the other")
            seen.setdefault(part, kind)
    return problems, warnings




# --- Command line ----------------------------------------------------------

def run(workdir, wanted):
    """{check: (problems, warnings)} for the requested checks."""
    repository, state = Repository(workdir), tools.load_state(workdir)
    kinds = list(state["outputs"])
    evidence = load(workdir, EVIDENCE, required=kinds != ["deployment"] and wanted != "deployment")
    every, results = wanted == "all", {}
    if evidence and (every or wanted == "evidence"):
        results["evidence"] = check_evidence(workdir, evidence, repository)
    evidence = evidence or {}
    deployment = load(workdir, DEPLOYMENT, required=wanted == "deployment")
    if deployment and wanted in ("all", "deployment"):
        results["deployment"] = check_deployment(deployment, repository), []
    matrix = load(workdir, ROLES, required=wanted == "roles")
    if matrix and wanted in ("all", "roles"):
        results["roles"] = check_roles(matrix, evidence, repository), []
    screenshots = load(workdir, SCREENSHOTS, required=wanted == "screenshots")
    if screenshots and wanted in ("all", "screenshots"):
        results["screenshots"] = check_screenshots(workdir, screenshots, evidence)
    if wanted in ("all", "outline"):
        found = {k: load(workdir, tools.typed(OUTLINE, k), required=wanted == "outline") for k in kinds}
        outlines = {k: o for k, o in found.items() if o}
        if "deployment" in outlines:
            load(workdir, DEPLOYMENT)
        for kind, outline in outlines.items():
            problems = check_document(outline, repository, kind, state["settings"])
            if kind == "deployment":
                problems += check_deployment_outline(outline, deployment or {})
            else:
                problems += check_outline(outline, evidence, repository, screenshots, matrix, kind, {k: o for k, o in outlines.items() if k != kind})
            results["outline" if kind == "user" else f"outline ({kind})"] = problems, chapter_order(outline, kind)
        if len(outlines) > 1:
            results["consistency"] = check_consistency(outlines)
    return results


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("check", choices=("evidence", "roles", "screenshots", "deployment", "outline", "all"))
    parser.add_argument("workdir", type=Path)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    workdir = args.workdir.resolve()
    os.chdir(Path(__file__).resolve().parent)
    failed = False
    for name, (problems, warnings) in run(workdir, args.check).items():
        for text in problems:
            print(f"FAIL  {name}: {text}")
        for text in warnings:
            print(f"WARN  {name}: {text}")
        print(f"{'FAIL' if problems else 'OK'}: {name}")
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    tools.run_main(main)
