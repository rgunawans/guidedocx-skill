#!/usr/bin/env python3
"""Static repository inventory for GuideDOCX. Python 3.9+, standard library only.

  python inspect_project.py <workdir> [--include FOLDER]... [--exclude PATTERN]... [--previous ANALYSIS_DIR]

<workdir> comes from `guidedocx_tools.py start`. The result is <workdir>/analysis/repository-inventory.json.
Source files are read, never run, and nothing is written inside the repository. Files are matched with
patterns, not compiled, so the inventory lists what was found and never proves that something is absent.
"""
import argparse
import bisect
import fnmatch
import hashlib
import html
import json
import os
import re
import sys
from pathlib import Path, PurePosixPath

import guidedocx_tools as tools
from guidedocx_tools import ToolError, read, read_json

SCHEMA_VERSION = 1
MARKUP = {".razor", ".cshtml", ".html", ".htm", ".vue", ".jsx", ".tsx", ".xaml", ".axaml", ".php", ".svelte", ".jsp"}
SCRIPT = {".js", ".jsx", ".ts", ".tsx", ".vue", ".mjs"}
SOURCE = MARKUP | SCRIPT | {".cs", ".vb", ".py", ".java", ".kt", ".dart"}
RESOURCES = {".resx", ".arb", ".po", ".resw"}
LANGUAGES = {".cs": "C#", ".razor": "C#", ".cshtml": "C#", ".vb": "Visual Basic", ".py": "Python", ".java": "Java",
             ".kt": "Kotlin", ".dart": "Dart", ".php": "PHP", ".ts": "TypeScript", ".tsx": "TypeScript",
             ".js": "JavaScript", ".jsx": "JavaScript", ".vue": "Vue", ".svelte": "Svelte"}
MANIFESTS = ("*.csproj", "*.fsproj", "*.vbproj", "package.json", "pubspec.yaml", "pyproject.toml", "setup.py",
             "requirements.txt", "manage.py", "composer.json", "pom.xml", "build.gradle", "build.gradle.kts")
TEST_PARTS = {"__tests__", "e2e", "cypress", "integration_test"}
MAX_BYTES = 1_000_000
MAX_DEPTH = 60  # Real markup and route tables stay far below; a hostile file must not make the scan quadratic.


def matches(name, patterns):
    return any(fnmatch.fnmatch(name.lower(), p) for p in patterns)


# --- Files and projects ----------------------------------------------------

def repository_files(root, exclude):
    """Relative paths that Git does not ignore, without build output, links, or excluded patterns. "legacy/" means that folder at any depth."""
    exclude = [q for p in exclude for q in ((f"{p}*", f"*/{p}*") if p.endswith("/") else (p,))]
    if tools.git_root(root):
        names = tools.git(root, "ls-files", "-z", "-c", "-o", "--exclude-standard").split("\0")
    else:
        names = [(folder / f).relative_to(root).as_posix() for folder, files, _ in tools.walk(root) for f in files]
    kept = []
    for name in sorted(set(names) - {""}):
        parts = PurePosixPath(name).parts
        if set(parts[:-1]) & tools.SKIP_DIRS or any(fnmatch.fnmatch(name, p) for p in exclude):
            continue
        # A link in an untrusted repository may point at files outside it.
        if (root / name).is_file() and not any((root / p).is_symlink() for p in (name, *PurePosixPath(name).parents)):
            kept.append(name)
    return kept


def is_test_project(path):
    if path.suffix.endswith("proj"):
        text = read(path)
        return "Microsoft.NET.Test.Sdk" in text or re.search(r"<IsTestProject>\s*true", text, re.I) is not None
    return re.search(r"(^|[._-])(tests?|e2e|specs?)$", path.parent.name, re.I) is not None


def dependencies(package):
    data = read_json(package)
    return {**(data.get("devDependencies") or {}), **(data.get("dependencies") or {})}


def select_projects(root, names, target, include):
    """(target, [project records], [folders in scope], [references outside the root]). The target and the local
    projects it references are in scope."""
    manifests = [root / n for n in names if matches(PurePosixPath(n).name, MANIFESTS)]
    apps = {p.resolve() for p in tools.find_projects(root)}
    folder = target if target.is_dir() else target.parent
    if target.is_dir():
        here = [p for p in manifests if p.parent == folder]
        target = next((p for p in here if p.resolve() in apps), here[0] if here else None)
    local_packages = {read_json(p).get("name"): p for p in manifests if p.name == "package.json"}
    part, outside, queue = set(), [], [target] if target else []
    while queue:
        project = queue.pop()
        if project.suffix.endswith("proj"):
            found = [p for p in tools.dotnet_app(project)[1] if p.is_file()]
        elif project.name == "package.json":
            found = [local_packages[d] for d in dependencies(project) if d in local_packages]
        else:
            found = []
        for reference in found:
            if root not in reference.parents:
                outside.append(str(reference))
            elif reference != target and reference not in part:
                part.add(reference)
                queue.append(reference)
    records = []
    for path in manifests:
        if path == target:
            role = "primary"
        elif path in part:
            role = "part of primary"
        elif is_test_project(path):
            role = "test"
        elif path.resolve() in apps:
            role = "other application"
        else:
            role = "supporting"
        records.append({"manifest": path.relative_to(root).as_posix(), "role": role})
    return target, records, sorted({folder, *(p.parent for p in part), *include}), outside


def in_scope(root, names, folders, records):
    """Files of the selected projects, without tests and without other applications nested in those folders."""
    others = {str(PurePosixPath(r["manifest"]).parent) for r in records if r["role"] in ("test", "other application")}
    scopes = [f.relative_to(root).as_posix() for f in folders]
    others -= set(scopes) | {"."}
    kept = []
    for name in names:
        scope = max((s for s in scopes if s == "." or name.startswith(s + "/")), key=len, default=None)
        if scope is None or any(name.startswith(o + "/") for o in others):
            continue
        parts = PurePosixPath(name).relative_to(scope).parts
        if set(parts) & TEST_PARTS or parts[0].lower() in ("test", "tests") or re.search(r"[._](test|spec)\.\w+$", name):
            continue
        if not name.endswith((".min.js", ".d.ts", ".g.cs")):
            kept.append(name)
    return kept


# --- Parsing ---------------------------------------------------------------

COMMENTS = {
    "markup": r"@\*.*?\*@|<!--.*?-->|\{\{--.*?--\}\}|\{/\*.*?\*/\}",
    "c": r"/\*.*?\*/|(?m:^[ \t]*//[^\n]*$)",
    "hash": r"(?m:^[ \t]*#[^\n]*$)",
}


def without_comments(text, suffix):
    kinds = ["markup"] if suffix in MARKUP else []
    kinds += ["hash"] if suffix == ".py" else ["c"] if suffix not in (".html", ".htm", ".xaml", ".axaml") else []
    for kind in kinds:
        text = re.sub(COMMENTS[kind], lambda m: re.sub(r"[^\n]", " ", m[0]), text, flags=re.S)
    return text


VOID = {"input", "br", "hr", "img", "meta", "link", "col", "area", "base", "source", "wbr"}
CLOSE_QUOTE = {q: re.compile(rf"{q}(?=[\s/>]|$)") for q in "\"'"}


def closing_brace(text, i):
    """Index after the } that closes the { at i, or -1. An attribute value longer than the limit is not one."""
    depth, limit = 0, min(len(text), i + 6000)
    while i < limit:
        c = text[i]
        if c in "\"'`":
            end = text.find(c, i + 1)
            if end != -1 and (c == "`" or "\n" not in text[i:end]):
                i = end
        elif c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def read_tag(text, i):
    """(attributes, self closing, index after >) for a tag whose name ends at i, or None when it is not a tag."""
    attrs, name = {}, ""
    limit = min(len(text), i + 6000)
    while i < limit:
        c = text[i]
        if c == ">":
            if name:
                attrs[name] = ""
            return attrs, text[i - 1] == "/", i + 1
        if c == "<":
            return None
        if c == "=" and name:
            i += 1
            while i < limit and text[i].isspace():
                i += 1
            if i >= limit:
                return None
            if text[i] in "\"'":
                match = CLOSE_QUOTE[text[i]].search(text, i + 1, limit)
                if not match:
                    return None
                value, i = text[i + 1:match.start()], match.end()
            elif text[i] == "{":
                end = closing_brace(text, i)
                if end == -1:
                    return None
                value, i = text[i:end], end
            else:
                match = re.compile(r"[^\s>]*").match(text, i)
                value, i = match[0], match.end()
            attrs[name], name = value, ""
            continue
        if c == "{":
            i = closing_brace(text, i)
            if i == -1:
                return None
            continue
        if c.isspace() or c == "/":
            if name:
                attrs[name], name = "", ""
        else:
            name += c
        i += 1
    return None


def elements(text):
    """(elements, complete) for HTML, Razor, Vue, JSX and XAML. `parent` is an index into the list or None."""
    found, stack, failed = [], [], 0
    pattern = re.compile(r"<(/?)([A-Za-z][\w.:-]*)")
    i = 0
    while True:
        match = pattern.search(text, i)
        if not match:
            break
        i = match.end()
        name = match[2]
        if match[1]:
            open_at = next((k for k in range(len(stack) - 1, -1, -1) if found[stack[k]]["name"] == name), None)
            if open_at is not None:
                for index in stack[open_at:]:
                    found[index]["end"] = match.start()
                del stack[open_at:]
            continue
        tag = read_tag(text, i)
        if tag is None:
            failed += 1
            if failed > 1000:
                return found, False
            continue
        attrs, closed, i = tag
        found.append({"name": name, "attrs": attrs, "start": match.start(), "open_end": i, "end": i,
                      "parent": stack[-1] if stack else None})
        if not closed and name.lower() not in VOID:
            stack.append(len(found) - 1)
        if name.lower() in ("script", "style") and not closed:
            end = text.find(f"</{name}", i)
            i = end if end != -1 else i
    return found, True


def ancestors(found, element):
    for _ in range(MAX_DEPTH):
        if element["parent"] is None:
            return
        element = found[element["parent"]]
        yield element


LOCALIZED = re.compile(r"""(?:\b(?:\w*Localizer|L|t|gettext|trans)|\$t|\b_|__)\s*[\[(]\s*["']([^"']+)["']""")
BLOCKS = re.compile(r"@(?:if|foreach|for|while|switch)\s*\([^{]*\)\s*\{|\}\s*else(?:\s+if[^{]*)?\s*\{")


def labels(raw):
    """[(text, kind)] where kind is literal, localization key, or conditional. Unresolved expressions give nothing."""
    if not raw:
        return []
    keys = LOCALIZED.findall(raw)
    if keys:
        return [(k, "localization key") for k in dict.fromkeys(keys)]
    text = BLOCKS.sub(" ", re.sub(r"<[^>]*>", " ", raw))
    dynamic = re.search(r"\{|@\w|@\(|\$\{", text)
    if dynamic:
        texts = [t for t in re.findall(r"""["']([^"'{}<>]*[A-Za-z][^"'{}<>]*)["']""", text) if t[:1].isupper()]
        rest = re.sub(r"\{\{.*?\}\}|\{[^{}]*\}|@\([^)]*\)|@[\w.]+(?:\([^)]*\))?|[{}]", " ", text)
        rest = clean(rest)
        return [(t, "conditional") for t in dict.fromkeys(texts)] or ([(rest, "literal")] if re.search(r"\w", rest) else [])
    text = clean(text.replace("}", " "))
    return [(text, "literal")] if re.search(r"\w", text) else []


def clean(value):
    value = re.sub(r"\s+", " ", html.unescape(value)).strip()
    # A long unbroken run is a key or a token, never a label.
    return "(value hidden)" if re.search(r"[A-Za-z0-9+/_=-]{40,}", value) else value[:200]


def objects(text):
    """[(start, end, parent index)] of every {...} in a script, strings skipped."""
    found, stack, i, deep = [], [], 0, 0
    while i < len(text):
        c = text[i]
        if c in "\"'`":
            end = text.find(c, i + 1)
            if end != -1 and (c == "`" or "\n" not in text[i:end]):
                i = end
        elif c == "{" and len(stack) >= MAX_DEPTH:
            deep += 1
        elif c == "{":
            found.append([i, len(text), stack[-1] if stack else None])
            stack.append(len(found) - 1)
        elif c == "}" and deep:
            deep -= 1
        elif c == "}" and stack:
            found[stack.pop()][1] = i + 1
        i += 1
    return found


def role_values(text):
    """(role names, expression). Names only from string literals; a constant such as Roles.Admin stays an expression."""
    names = [n.strip() for value in re.findall(r"""["']([^"']+)["']""", text) for n in value.split(",")]
    return [re.sub(r"^ROLE_", "", n) for n in names if re.fullmatch(r"[\w .&/-]+", n)], None if names else text.strip(" {}[]()")


# --- Facts per file --------------------------------------------------------

CS, JS, PY, JAVA, DART, PHP = ((".cs", ".razor", ".cshtml"), tuple(SCRIPT), (".py",), (".java", ".kt"), (".dart",), (".php",))
STR = r"""["'](?P<{}>[^"'\n]+)["']"""
AUTH = "authorization"
# (category, file types, pattern, fixed values). Named groups become values; `level` is menu, page, operation or data.
RULES = [
    (AUTH, CS, r'\bIsInRole\(\s*(?P<roles>[^)]+)\)', {"level": "operation"}),
    (AUTH, CS, r'\bHasClaim\(\s*(?P<claim>[^)]+)\)', {"level": "operation"}),
    (AUTH, CS, r'\bAuthorizeAsync\([^;"]*"(?P<policy>[^"]+)"\s*\)', {"level": "operation"}),
    (AUTH, CS, r'\b(?P<rule>Authorize(?:Folder|Page))\(\s*"(?P<route>[^"]+)"(?:\s*,\s*"(?P<policy>[^"]+)")?', {"level": "page"}),
    (AUTH, CS, r'\bHasQueryFilter\(', {"level": "data", "rule": "global query filter"}),
    (AUTH, CS + JAVA + PHP, r'(?i)\bwhere\([^;\n]*?\b(?P<rule>(?:tenant|organi[sz]ation|company|owner|branch|department)_?id)\b', {"level": "data"}),
    (AUTH, PY, r'\.filter\([^)\n]*?\b(?P<rule>(?:tenant|organi[sz]ation|company|owner|branch|department|user)(?:_id)?)\s*=', {"level": "data"}),
    (AUTH, PY, r'@(?P<rule>login_required|permission_required|roles?_required|admin_required|user_passes_test)\b(?:\(\s*(?P<permission>[^)\n]*)\))?', {"level": "page"}),
    (AUTH, PY, r'\b(?P<rule>LoginRequiredMixin|PermissionRequiredMixin)\b', {"level": "page"}),
    (AUTH, PY, r'\bhas_perms?\(\s*' + STR.format("permission"), {"level": "operation"}),
    (AUTH, JAVA, r'@(?P<rule>PreAuthorize|Secured|RolesAllowed)\((?P<roles>[^\n]*)\)', {"level": "operation"}),
    (AUTH, JAVA, r'\.has(?:Any)?(?:Role|Authority)\((?P<roles>"[^)]*)\)', {"level": "page"}),
    (AUTH, PHP, r"->middleware\(\s*\[?(?P<rule>[^)\n]+?)\]?\)", {"level": "page"}),
    (AUTH, PHP, r"""(?:\$this->authorize|Gate::(?:allows|authorize|define)|->can)\(\s*""" + STR.format("permission"), {"level": "operation"}),
    (AUTH, PHP, r"""@(?P<rule>can|role|hasrole|hasanyrole)\(\s*""" + STR.format("permission"), {"level": "menu"}),
    (AUTH, JS + DART + CS + JAVA, r"""(?i)\b(?P<rule>has_?permission|has_?access|can_?access|check_?permission)(?:Async)?\(\s*(?P<permission>[^)\n]*)\)""", {"level": "operation"}),
    (AUTH, JS, r"""(?<![\w.]\.)\b(?P<rule>hasRole|hasAnyRole)\(\s*(?P<roles>["'\[][^)\n]*)\)""", {"level": "operation"}),
    (AUTH, JS + DART, r"""\brole\w*\s*={2,3}\s*(?P<roles>["'][^"'\n]+["'])""", {"level": "operation"}),
    (AUTH, JS + DART, r"""(?i)\broles?\??\.(?:includes|contains)\(\s*(?P<roles>["'][^"'\n]+["'])""", {"level": "operation"}),
    ("policies", CS, r'\bAddPolicy\(\s*"(?P<policy>[^"]+)"(?P<definition>[^;]{0,300})', {}),
    ("role definitions", CS, r'new\s+IdentityRole(?:<\w+>)?\(\s*(?P<roles>"[^"]+")', {}),
    ("role definitions", CS, r'\bRequireRole\((?P<roles>[^)]+)\)', {}),
    ("mechanisms", CS, r'\b(?P<name>AddCookie|AddJwtBearer|AddIdentity\w*|AddDefaultIdentity|AddOpenIdConnect|AddMicrosoftIdentityWebApp\w*|AddNegotiate|AuthorizeRouteView|FallbackPolicy)\b', {}),
    ("mechanisms", CS, r'class\s+\w+[^{;\n]*?[:,]\s*(?P<name>AuthenticationStateProvider|\w*AuthenticationStateProvider|AuthorizationHandler<\w+>|IAuthorizationHandler)', {}),
    ("mechanisms", CS, r'DbSet<(?P<name>\w*(?:Permission|Privilege|AccessRight|UserRole|RoleMenu)\w*)>', {"detail": "permissions stored in the database"}),
    ("mechanisms", JS, r'\b(?P<name>next-auth|passport|jsonwebtoken|firebase/auth|@auth0/[\w-]+|@azure/msal-[\w-]+|keycloak-js)\b', {}),
    ("mechanisms", JAVA, r'\b(?P<name>SecurityFilterChain|EnableMethodSecurity|oauth2Login|formLogin)\b', {}),
    ("mechanisms", PY, r'\b(?P<name>AUTH_USER_MODEL|LoginManager|OAuth2PasswordBearer|AUTHENTICATION_BACKENDS)\b', {}),
    ("endpoints", CS, r'\.Map(?P<method>Get|Post|Put|Delete|Patch)\(\s*"(?P<route>[^"]*)"', {}),
    ("endpoints", PY, r'\bpath\(\s*r?' + r"""["'](?P<route>[^"'\n]*)["']""" + r'\s*,\s*(?P<handler>[\w.]+)', {}),
    ("endpoints", PY, r'@\w+\.route\(\s*' + STR.format("route") + r'(?:[^)\n]*methods\s*=\s*\[(?P<method>[^\]]*)\])?', {}),
    ("endpoints", PY, r'@\w+\.(?P<method>get|post|put|delete|patch)\(\s*' + STR.format("route"), {}),
    ("endpoints", PHP, r'Route::(?P<method>get|post|put|patch|delete|resource|view)\(\s*' + STR.format("route"), {}),
    ("endpoints", JS, r'\b(?:app|router)\.(?P<method>get|post|put|patch|delete)\(\s*["\'](?P<route>/[^"\'\n]*)["\']', {}),
    ("validation", CS, r'\bWithMessage\(\s*\$?"(?P<message>[^"]+)"', {"side": "shared"}),
    ("validation", CS, r'\bAddModelError\([^,;]*,\s*\$?"(?P<message>[^"]+)"', {"side": "server"}),
    ("validation", CS, r'throw\s+new\s+\w*(?:Validation|InvalidOperation|Business|Domain|Conflict)\w*Exception\(\s*\$?"(?P<message>[^"]+)"', {"side": "server"}),
    ("validation", JS, r"""\.(?P<rule>required|min|max|length|email|nonempty|matches|regex|refine)\((?:[^()"'\n]|\([^()\n]*\))*["'](?P<message>[^"'\n]{3,})["']\s*\)""", {"side": "client"}),
    ("validation", JS, r"""\b(?P<rule>required)\s*:\s*["'](?P<message>[^"'\n]{3,})["']""", {"side": "client"}),
    ("validation", PY, r"""ValidationError\(\s*(?:_\(\s*)?""" + STR.format("message"), {"side": "server"}),
    ("validation", JAVA, r'@(?P<rule>NotBlank|NotNull|NotEmpty|Size|Email|Min|Max|Pattern)\b(?:\((?P<args>[^)\n]*)\))?', {"side": "server"}),
    ("validation", PHP, r"""["'](?P<field>[\w.*]+)["']\s*=>\s*["'](?P<rule>(?:required|nullable|sometimes)[^"'\n]*)["']""", {"side": "server"}),
    ("validation", DART, r"""validator\s*:[^;]{0,300}?(?:return|\?)\s*""" + STR.format("message"), {"side": "client"}),
    ("messages", CS + JS, r"""(?:\bSnackbar\.Add|\btoast(?:\.\w+)?|\b\w*Toast\w*\.\w+|\bmessage\.(?:success|error|warning|info)|\bMessageBox\.Show|\balert)\(\s*(?:this,\s*)?\$?""" + STR.format("message"), {}),
    ("messages", CS, r'TempData\["\w+"\]\s*=\s*\$?"(?P<message>[^"]+)"', {}),
    ("messages", PY, r"""(?:\bflash\(\s*|\bmessages\.\w+\(\s*\w+\s*,\s*)""" + STR.format("message"), {}),
    ("messages", DART, r"""SnackBar\(\s*content:\s*(?:const\s+)?Text\(\s*""" + STR.format("message"), {}),
    ("messages", PHP, r"""->with\(\s*["'](?:success|error|status|message)["']\s*,\s*""" + STR.format("message"), {}),
    ("services", CS + JAVA + JS + DART, r'\bclass\s+(?P<name>\w+(?:Service|Repository|Manager))\b', {}),
    ("services", PY, r'(?m)^class\s+(?P<name>\w+(?:Service|Repository))\b', {}),
    ("pages", (".cs",), r'class\s+(?P<name>\w+)\s*(?:\([^)]*\)\s*)?:\s*(?:[\w.]+\.)?(?:Form|UserControl|XtraForm|XtraUserControl|RibbonForm|MaterialForm)\b', {}),
    ("buttons", (".cs",), r'\bnew\s+(?:\w+\.)*\w*Button\s*(?:\(\))?\s*\{[^{};]{0,300}?\bText\s*=\s*"(?P<label>[^"]+)"', {}),
    ("fields", (".cs",), r'\bnew\s+(?:\w+\.)*(?:Label|CheckBox|RadioButton|GroupBox)\s*(?:\(\))?\s*\{[^{};]{0,300}?\bText\s*=\s*"(?P<label>[^"]+)"', {}),
    ("pages", DART, r'class\s+(?P<name>\w+(?:Page|Screen|View))\s+extends\s+\w*Widget', {}),
    ("routes", DART, r"""["'](?P<route>/[\w/:-]*)["']\s*:\s*\(\w*\)\s*=>\s*(?:const\s+)?(?P<component>\w+)""", {}),
    ("routes", DART, r"""GoRoute\([^;]{0,200}?path:\s*["'](?P<route>[^"'\n]+)["'][^;]{0,300}?(?P<component>\w+(?:Page|Screen|View))\(""", {}),
    ("navigation", DART, r"""ListTile\([^;]{0,300}?title:\s*(?:const\s+)?Text\(\s*["'](?P<label>[^"'\n]+)["'][^;]{0,300}?["'](?P<route>/[^"'\n]*)["']""", {}),
    ("navigation", DART, r"""(?:BottomNavigationBarItem|NavigationDestination)\([^;]{0,200}?label:\s*["'](?P<label>[^"'\n]+)["']""", {}),
    ("buttons", DART, r"""\b(?:Elevated|Text|Outlined|Filled|FloatingAction|Icon)Button(?:\.\w+)?\([^;]{0,400}?(?:Text\(\s*|tooltip:\s*)["'](?P<label>[^"'\n]+)["']""", {}),
    ("fields", DART, r"""labelText:\s*["'](?P<label>[^"'\n]+)["']""", {}),
    ("forms", DART, r'\bForm\(\s*key:\s*(?P<name>\w+)', {}),
    ("titles", DART, r"""AppBar\([^;]{0,200}?title:\s*(?:const\s+)?Text\(\s*["'](?P<label>[^"'\n]+)["']""", {}),
    ("fields", PY, r"""\b(?P<name>\w+)\s*=\s*forms\.\w+Field\([^)\n]*label\s*=\s*""" + STR.format("label"), {}),
]
RULES = [(category, types, re.compile(pattern), fixed) for category, types, pattern, fixed in RULES]

BUTTONS = {"button", "mudbutton", "mudiconbutton", "mudfab", "radzenbutton", "v-btn", "el-button", "a-button", "p-button",
           "fluentbutton", "telerikbutton", "dxbutton", "toolbaritem"}
FIELDS = re.compile(r"(?i)^(input|select|textarea|input(text|number|date|select|textarea|checkbox|file)|mud(textfield|numericfield|"
                    r"select|datepicker|checkbox|switch|autocomplete)|radzen(textbox|numeric|dropdown|datepicker|password)|v-text-field|"
                    r"v-select|el-input|textfield|entry|textbox|combobox|passwordbox|datepicker|picker|editor)$")
FORMS = {"form", "editform", "mudform", "radzentemplateform", "v-form", "el-form", "telerikform"}
DIALOGS = {"dialog", "muddialog", "modal", "v-dialog", "el-dialog", "radzendialog", "contentdialog", "a-modal"}
LINK_ATTRS = ("href", "Href", "to", ":to", "Path", "routerLink", "[routerLink]", "th:href", "Route")
NAV_TAGS = {"navlink", "mudnavlink", "router-link", "radzenpanelmenuitem", "radzenmenuitem", "fluentnavlink", "menuitem",
            "toolstripmenuitem", "shellcontent", "flyoutitem", "tab", "v-list-item", "navigationviewitem"}
GROUP_TAGS = {"mudnavgroup", "radzenpanelmenuitem", "radzenmenuitem", "submenu", "el-sub-menu", "v-list-group", "menuitem", "fluentnavgroup",
              "flyoutitem", "details", "li", "navigationviewitem"}
LABEL_ATTRS = ("Label", "label", "Text", "Content", "Header", "Title", "title", "text", "placeholder", "Placeholder", "aria-label")
VISIBILITY_ATTRS = ("v-if", "v-show", "*ngIf", "sec:authorize", "th:if")
GUARD = re.compile(r"<(\w*(?:Auth|Protected|Guard|Private|Require)\w*)\b([^<>]*)")
ROLE_KEY = re.compile(r"""\b(?:roles?|allowedRoles|requiredRoles?|expectedRoles?|authorities|authority)\s*[:=]\s*\{?\s*(\[[^\]]*\]|["'][^"']+["'])""")
PERMISSION_KEY = re.compile(r"""\b(?:permissions?|requiredPermissions?|ability)\s*[:=]\s*\{?\s*(\[[^\]]*\]|["'][^"']+["'])""")
NAV_FILE = re.compile(r"(?i)nav|menu|sidebar|sidenav|layout|drawer|header|shell")
CS_MEMBER = re.compile(
    r"(?P<attrs>(?:\[(?:[^\[\]\"]|\"[^\"\n]*\"|\[[^\]]*\])*\]\s*){0,12})"
    r"(?:public|internal)\s+(?:(?:class|record)\s+(?P<cls>\w+)(?P<bases>[^{;]*)|(?:async\s+|virtual\s+|override\s+|static\s+)*"
    r"(?P<ret>[\w<>\[\]?,. ]+?)\s+(?P<method>\w+)\s*(?P<open>\(|\{|=>))")
ANNOTATION = re.compile(r"\[(Required|StringLength|MaxLength|MinLength|Range|EmailAddress|RegularExpression|Compare|Phone|Url)\b(?:\(((?:[^()\"]|\"[^\"]*\")*)\))?")


def authorize(attrs):
    """Values of [Authorize(...)] attributes in a piece of C#."""
    found = []
    for args in re.findall(r"[\[,]\s*Authorize\b(?:\(((?:[^()\"]|\"[^\"]*\")*)\))?", attrs):
        roles = re.search(r"\bRoles\s*=\s*(\"[^\"]*\"|[^,)\"]+)", args)
        policy = re.search(r"\bPolicy\s*=\s*\"?([\w.]+)", args) or re.match(r"\s*\"([^\"]+)\"", args)
        names, expression = role_values(roles[1]) if roles else ([], None)
        found.append(drop_empty({"rule": "Authorize", "roles": names, "expression": expression, "policy": policy and policy[1]}))
    if re.search(r"[\[,]\s*AllowAnonymous\b", attrs):
        found.append({"rule": "AllowAnonymous"})
    return found


def drop_empty(values):
    return {k: v for k, v in values.items() if v not in (None, "", [])}


class File:
    """Collects the facts of one file; positions become line numbers."""

    def __init__(self, name, text, frontend):
        self.name, self.frontend, self.path = name, frontend, PurePosixPath(name)
        self.suffix = self.path.suffix.lower()
        self.text = without_comments(text, self.suffix)
        self.facts, self.seen = {}, set()
        self.line_ends = [m.start() for m in re.finditer("\n", self.text)]

    def add(self, category, position, **values):
        fact = drop_empty(values)
        fact.update(file=self.name, line=bisect.bisect_left(self.line_ends, position) + 1)
        key = category, json.dumps(fact, sort_keys=True)
        if key not in self.seen:
            self.seen.add(key)
            self.facts.setdefault(category, []).append(fact)

    def run(self):
        self.rules()
        if self.suffix in MARKUP:
            self.markup()
        if self.suffix in SCRIPT:
            self.script_objects()
        if self.suffix in (".cs", ".vb"):
            self.csharp()
        if self.suffix == ".java":
            self.java()
        return self.facts

    def rules(self):
        for category, types, pattern, fixed in RULES:
            if self.suffix not in types:
                continue
            for match in pattern.finditer(self.text):
                values = {**fixed, **{k: clean(v) for k, v in match.groupdict().items() if v}}
                if "roles" in values:
                    values["roles"], values["expression"] = role_values(match["roles"])
                if category == AUTH and values["level"] == "operation" and (
                        self.suffix in (".razor", ".cshtml") or self.frontend or self.suffix == ".dart"):
                    values["level"] = "menu"  # A check in the user interface hides a control; it does not protect the operation.
                if category == "validation" and self.suffix in SCRIPT and not self.frontend:
                    values["side"] = "server"
                if "args" in values:
                    message = re.search(r'message\s*=\s*"([^"]+)"', values.pop("args"))
                    values["message"] = message and message[1]
                self.add(category, match.start(), **values)

    def markup(self):
        text, suffix = self.text, self.suffix
        found, complete = elements(text)
        if not complete:
            self.add("partly scanned", 0)
        lowered = [e["name"].lower() for e in found]
        if suffix in (".razor", ".cshtml"):
            for match in re.finditer(r'(?m)^\s*@page\b[ \t]*(?:"([^"]*)")?', text):
                route = match[1]
                if suffix == ".cshtml":
                    parts = str(self.path.with_suffix("")).split("Pages/", 1)[-1]
                    base = "/" + re.sub(r"(^|/)Index$", "", parts)
                    route = route if (route or "").startswith("/") else (base + "/" + (route or "")).replace("//", "/").rstrip("/") or "/"
                self.add("routes", match.start(), route=route, component=self.path.stem)
            for match in re.finditer(r"(?m)^\s*@attribute\s+(\[.*\])", text):
                for rule in authorize(match[1]):
                    self.add(AUTH, match.start(), level="page", **rule)
            for match in re.finditer(r'ViewData\["Title"\]\s*=\s*"([^"]+)"', text):
                self.add("titles", match.start(), label=match[1])
        if suffix in (".xaml", ".axaml") and found and "x:Class" in found[0]["attrs"] and found[0]["name"] != "Application":
            self.add("pages", 0, name=found[0]["attrs"]["x:Class"].rsplit(".", 1)[-1])
        nav_file = NAV_FILE.search(self.path.stem) is not None
        for element, name in zip(found, lowered):
            attrs, inner = element["attrs"], text[element["open_end"]:element["end"]]
            above = list(ancestors(found, element))
            own = next((found_labels for a in LABEL_ATTRS if (found_labels := labels(self.attribute(attrs.get(a))))), [])
            at = element["start"]
            submit = name == "input" and attrs.get("type") in ("submit", "button")
            if name in BUTTONS or submit:
                for label, kind in labels(inner) or (labels(attrs.get("value")) if submit else own):
                    self.add("buttons", at, label=label, kind=kind, visible_to=self.visibility(element, above))
            elif FIELDS.match(name) and attrs.get("type") != "hidden":
                rules = [r for r in ("required", "minlength", "maxlength", "min", "max", "pattern") if r in attrs or "asp-" + r in attrs]
                field = next((attrs[a] for a in ("name", "id", "asp-for", "@bind-Value", "v-model", "formControlName") if attrs.get(a)), None)
                self.add("fields", at, name=field and clean(field), label=own[0][0] if own else None, type=attrs.get("type"))
                if rules:
                    self.add("validation", at, field=field and clean(field), rule=", ".join(rules), side="client")
            elif name == "label":
                for label, kind in labels(inner) or own:
                    self.add("fields", at, name=attrs.get("for") or attrs.get("htmlFor"), label=label, kind=kind)
            elif name in FORMS:
                self.add("forms", at, name=clean(attrs.get("Model") or attrs.get("asp-action") or attrs.get("id") or attrs.get("name") or self.path.stem))
            elif name in ("pagetitle", "title", "h1") or (name in ("window", "page", "contentpage") and suffix in (".xaml", ".axaml")):
                for label, kind in labels(inner if name in ("pagetitle", "title", "h1") else attrs.get("Title")):
                    self.add("titles", at, label=label, kind=kind)
            if name in DIALOGS or re.search(r"\bmodal\b", attrs.get("class", "") + attrs.get("className", "")):
                heading = next((labels(text[e["open_end"]:e["end"]]) for e in found if e["start"] > at and e["end"] <= element["end"]
                                and re.fullmatch(r"h\d|titlecontent|dialogtitle|legend", e["name"].lower())), [])
                self.add("dialogs", at, label=(heading or own or [(self.path.stem, "")])[0][0])
            if name == "authorizeview" or any("asp-" not in a and a in attrs and re.search(r"(?i)role|permission|can\w*\(|auth", attrs[a]) for a in VISIBILITY_ATTRS):
                self.add(AUTH, at, level="menu", **self.guard(element))
            if name == "route" and suffix in (".jsx", ".tsx") and ("path" in attrs or "index" in attrs):
                self.jsx_route(element, above)
            self.navigation(element, name, attrs, inner, above, own, nav_file, at, text)

    @staticmethod
    def attribute(value):
        """An XAML binding is not a label."""
        return None if value and re.match(r"\{(Binding|StaticResource|DynamicResource|x:)", value) else value

    def guard(self, element):
        attrs = element["attrs"]
        if element["name"].lower() == "authorizeview":
            names, expression = role_values('"%s"' % attrs["Roles"]) if attrs.get("Roles") else ([], None)
            return drop_empty({"rule": "AuthorizeView", "roles": names, "expression": expression, "policy": attrs.get("Policy")})
        return self.condition(next(attrs[a] for a in VISIBILITY_ATTRS if attrs.get(a)))

    @staticmethod
    def condition(expression):
        """Quoted names are roles only when the expression is about roles; can('x') names a permission."""
        names = role_values(expression)[0]
        kind = "roles" if re.search(r"(?i)role", expression) else "permissions"
        return drop_empty({"rule": "condition", "expression": clean(expression), kind: names})

    def visibility(self, element, above):
        """Conditions from the element and everything around it that decide whether it is shown."""
        found = []
        for index, e in enumerate([element, *above]):
            if e["name"] == "NotAuthorized":
                return [{"rule": "NotAuthorized", "expression": "shown only when access is refused or nobody is signed in"}]
            if e["name"].lower() == "authorizeview" or any(re.search(r"(?i)role|permission|can\w*\(|auth", e["attrs"].get(a, "")) for a in VISIBILITY_ATTRS):
                found.append(self.guard(e))
        before = self.text[max(0, element["start"] - 200):element["start"]]
        condition = re.search(r"(?:@if\s*\(((?:[^(){}]|\([^()]*\))*)\)\s*\{|\{([^{}\n]*?)&&\s*\(?)\s*$", before)
        condition = condition and (condition[1] or condition[2])
        if condition and re.search(r"(?i)role|permission|can\w*\(|auth|admin", condition):
            found.append(self.condition(condition))
        return found

    def navigation(self, element, name, attrs, inner, above, own, nav_file, at, text):
        link = next((attrs[a] for a in LINK_ATTRS if attrs.get(a)), None)
        if attrs.get("asp-page"):
            link = attrs["asp-page"]
        elif attrs.get("asp-controller") or attrs.get("asp-action"):
            link = "/".join(["", *filter(None, (attrs.get("asp-area"), attrs.get("asp-controller"), attrs.get("asp-action")))])
        wpf_menu = name == "menuitem" and self.suffix in (".xaml", ".axaml")
        in_nav = nav_file or any(e["name"].lower() in ("nav", "aside", "mudnavmenu", "radzenpanelmenu") for e in above)
        if not (wpf_menu or link is not None and (name in NAV_TAGS or in_nav and name in ("a", "link"))):
            return
        if link and re.match(r"(?i)(https?:|mailto:|tel:|#|javascript:)", link):
            return
        if name == "link" and "rel" in attrs:
            return
        string = re.search(r"""["'`]([^"'`]+)["'`]""", link or "")
        link = string[1] if link and re.match(r"[{@~\[]", link) and string else link
        # A group item keeps its submenu in the element body, so its own text ends where the nested list starts.
        body = re.split(r"<(?:ul|ol|div|RadzenPanelMenuItem|MenuItem)\b", inner)[0]
        parents = []
        for e in above:
            if e["name"].lower() in GROUP_TAGS:
                lead = next((v for a in ("Title", "Text", "Header", "title") if (v := labels(self.attribute(e["attrs"].get(a))))), None)
                if not lead:
                    lead = labels(re.split(r"<(?:ul|ol|div)\b", text[e["open_end"]:e["end"]])[0]) if text[e["open_end"]:at].count("<ul") or e["name"] == "details" else []
                if lead:
                    parents.insert(0, lead[0][0])
        for label, kind in (own if name not in ("a", "link", "navlink", "router-link") else []) or labels(body) or own:
            self.add("navigation", at, label=label, kind=kind, parents=parents, route=link and clean(link),
                     visible_to=self.visibility(element, above))

    def jsx_route(self, element, above):
        chain = [e for e in reversed(above) if e["name"] == "Route"] + [element]
        path = ""
        for e in chain:
            part = e["attrs"].get("path", "").strip("{}\"'`")
            path = part if part.startswith("/") else f"{path.rstrip('/')}/{part}" if part else path
        target = element["attrs"].get("element") or element["attrs"].get("component") or element["attrs"].get("Component") or ""
        names = re.findall(r"<(\w+)", target) or re.findall(r"\w+", target)
        rules = []
        for e in [*above, element]:
            content = e["attrs"].get("element", "") if e["name"] == "Route" else f"<{e['name']} " + " ".join(f"{k}={v}" for k, v in e["attrs"].items())
            for guard, args in GUARD.findall(content):
                rules.append(self.entry_rule(guard, args))
        if names or not text_has_children(element):
            self.add("routes", element["start"], route=path or "/", component=names[-1] if names else None, authorization=rules,
                     layout=text_has_children(element) or None)

    @staticmethod
    def entry_rule(guard, args):
        roles, permission = ROLE_KEY.search(args), PERMISSION_KEY.search(args)
        return drop_empty({"rule": guard, "roles": role_values(roles[1])[0] if roles else [],
                           "permission": permission and ", ".join(role_values(permission[1])[0])})

    def script_objects(self):
        """Route tables and menu arrays written as object literals."""
        text, found = self.text, objects(self.text)
        children = {}
        for index, (_, _, parent) in enumerate(found):
            children.setdefault(parent, []).append(index)

        def without(index, nested):
            start, end, _ = found[index]
            piece = list(text[start:end])
            for child in nested:
                a, b, _ = found[child]
                piece[a - start:b - start] = " " * (b - a)
            return "".join(piece)

        def string(key, piece):
            match = re.search(rf"""\b(?:{key})\s*:\s*(?:\w+\(\s*)?["'`]([^"'`\n]*)["'`]""", piece)
            return match and match[1]

        entries, entry_rules = {}, {}
        for index in range(len(found)):
            if found[index][1] - found[index][0] > 60_000:
                continue
            direct = without(index, children.get(index, []))
            link = string("path|to|href|url|route|link|routerLink", direct)
            component = re.search(r"\b(component|element|Component|loadComponent|loadChildren|lazy|view|page)\s*:\s*(.*)", direct)
            label = string("label|title|text|caption|name", direct)
            nests = re.search(r"\b(children|items|routes|submenu|subItems)\s*:\s*\[", direct)
            if link is not None and (component or nests or label) or label and nests:
                entries[index] = (link, component, label, nests)
        for index, (link, component, label, nests) in entries.items():
            nested = [c for c in children.get(index, []) if c in entries]
            # Objects such as meta: { roles: [...] } belong to the entry; nested entries do not.
            own = without(index, nested + [d for c in children.get(index, []) for d in children.get(c, []) if d in entries])
            chain, parent, inherited = [], found[index][2], []
            while parent is not None:
                if parent in entries:
                    chain.insert(0, entries[parent])
                    inherited = inherited or entry_rules.get(parent, [])
                parent = found[parent][2]
            rules = [{**r, "inherited": True} for r in inherited]
            guards = re.search(r"\b(?:canActivate|beforeEnter|middleware)\s*:\s*(\[[^\]]*\]|\w+)", own)
            if guards:
                rules.append({"rule": clean(guards[1].strip("[]"))})
            if re.search(r"\brequiresAuth\s*:\s*true", own):
                rules.append({"rule": "requiresAuth"})
            if ROLE_KEY.search(own) or PERMISSION_KEY.search(own):
                rules.append(self.entry_rule("roles", own))
            rules += [self.entry_rule(g, a) for g, a in GUARD.findall(own)]
            entry_rules[index] = rules
            at = found[index][0]
            if component or link is not None and nests and not label:
                path = ""
                for part in [c[0] for c in chain] + [link]:
                    if part:
                        path = part if part.startswith("/") else f"{path.rstrip('/')}/{part}"
                line = text[at + component.start(2):].split("\n")[0] if component else ""
                target = re.search(r"""import\(\s*["']([^"']+)["']""", line) or re.search(r"\.then\(\s*\w+\s*=>\s*\w+\.(\w+)", line) or re.search(r"<?(\w+)", line)
                if component:
                    self.add("routes", at, route=path or "/", component=PurePosixPath(target[1]).stem if target else None, authorization=rules,
                             layout=bool(nests) or None)
            elif label and (link is None or link.startswith("/") or self.frontend):
                self.add("navigation", at, label=clean(label), parents=[c[2] for c in chain if c[2]], route=link,
                         visible_to=[r for r in rules if r])

    def csharp(self):
        text, controller = self.text, None
        for match in CS_MEMBER.finditer(text):
            attrs, at = match["attrs"], match.start() + len(match["attrs"])
            if match["cls"]:
                bases = match["bases"]
                is_api = "ApiController" in attrs or "ControllerBase" in bases
                controller = None
                if re.search(r"\bController(Base)?\b", bases) or match["cls"].endswith("Controller"):
                    template = re.search(r'\[Route\("([^"]*)"', attrs)
                    area = re.search(r'\[Area\("([^"]*)"', attrs)
                    controller = (re.sub(r"Controller$", "", match["cls"]), template and template[1], is_api, area and area[1], authorize(attrs))
                    self.add("controllers", at, name=match["cls"], api=is_api or None)
                for rule in authorize(attrs):
                    self.add(AUTH, at, level="operation" if is_api else "page", symbol=match["cls"], **rule)
                continue
            for rule, args in ANNOTATION.findall(attrs):
                if match["open"] == "{":
                    message = re.search(r'ErrorMessage\s*=\s*"([^"]+)"', args)
                    self.add("validation", at, field=match["method"], rule=rule, message=message and message[1], side="shared")
            display = re.search(r'\[Display\([^)]*Name\s*=\s*"([^"]+)"', attrs)
            if display and match["open"] == "{":
                self.add("fields", at, name=match["method"], label=display[1])
            if match["open"] != "(" or not controller:
                continue
            verbs = re.findall(r'[\[,]\s*Http(\w+)(?:\(\s*"([^"]*)")?', attrs)
            if not verbs and not re.search(r"\b(IActionResult|ActionResult|ViewResult|JsonResult)\b", match["ret"]):
                continue
            name, template, is_api, area, _ = controller
            route = re.search(r'\[Route\("([^"]*)"', attrs)
            local = next((v[1] for v in verbs if v[1]), "") or (route[1] if route else "")
            if template is None and not local:
                local = "/".join(filter(None, (area, name, match["method"])))
            full = local if local.startswith(("/", "~/")) else "/".join(filter(None, (template, local)))
            full = "/" + full.replace("[controller]", name).replace("[action]", match["method"]).lstrip("~/")
            symbol = f"{name}Controller.{match['method']}"
            method = ", ".join(v[0].upper() for v in verbs) or None
            for rule in authorize(attrs):
                self.add(AUTH, at, level="operation", symbol=symbol, route=full, **rule)
            self.add("endpoints", at, route=full, method=method, handler=symbol, api=is_api or None)
        types = dict(re.findall(r"(?:this\.)?(\w+)\s*=\s*new\s+(?:System\.Windows\.Forms\.)?(\w+)\(", text)) if self.name.endswith(".Designer.cs") else {}
        if types:
            title = re.search(r'(?m)^\s*(?:this\.)?Text\s*=\s*"([^"]+)"', text)
            if title:
                self.add("titles", title.start(1), label=title[1])
        for match in re.finditer(r'(\w+)\.Text\s*=\s*"([^"]+)"', text) if types else ():
            if match[1] == "this":
                continue
            kind = types.get(match[1], "")
            category = "buttons" if kind.endswith("Button") else "navigation" if kind == "ToolStripMenuItem" else "fields" if kind else "titles"
            self.add(category, match.start(), name=match[1], label=re.sub(r"&(?=\w)", "", match[2]))

    def java(self):
        prefix = re.search(r'@RequestMapping\(\s*(?:value\s*=\s*|path\s*=\s*)?"([^"]*)"[^;{]*?\bclass\b', self.text)
        for match in re.finditer(r'@(Get|Post|Put|Delete|Patch|Request)Mapping\b(?:\(\s*(?:value\s*=\s*|path\s*=\s*)?\{?\s*"([^"]*)")?', self.text):
            if prefix and match.start() == prefix.start():
                continue
            route = "/" + "/".join(p.strip("/") for p in ((prefix or ["", ""])[1], match[2] or "") if p.strip("/"))
            self.add("endpoints", match.start(), route=route, method=None if match[1] == "Request" else match[1].upper())


def text_has_children(element):
    return element["end"] > element["open_end"]


# --- Linking ---------------------------------------------------------------

def file_routes(names):
    """Pages whose route comes from the file name (Next.js, Nuxt)."""
    for name in names:
        match = re.search(r"(?:^|/)app/(?:(.*)/)?page\.[jt]sx?$", name) or re.search(r"(?:^|/)pages/(.*)\.(?:[jt]sx?|vue)$", name)
        if match and not re.search(r"(^|/)(_\w+|api/)", match[1] or ""):
            parts = [p for p in (match[1] or "").split("/") if p and not re.fullmatch(r"\(.*\)", p)]
            yield "/" + re.sub(r"/?index$", "", "/".join(parts)), name


def route_pattern(route):
    parts = [p for p in re.split(r"[/?#]", route.lower().lstrip("~")) if p]
    if parts[-1:] == ["index"]:
        parts.pop()
    return re.compile("/".join(r"[^/]+" if re.match(r"[:{\[<*]", p) else re.escape(p) for p in parts))


def link(facts, scope):
    """Join routes, components, titles, authorization and navigation into pages and menu items."""
    by_stem = {}
    for name in scope:
        by_stem.setdefault(PurePosixPath(name).name.split(".")[0], []).append(name)

    def component_file(component):
        found = [n for n in by_stem.get(component or "", []) if PurePosixPath(n).suffix in MARKUP | {".dart", ".ts", ".js"}]
        if not found and component:
            found = [n for n in by_stem.get(re.sub(r"(?<!^)(?=[A-Z])", "_", component).lower(), []) if n.endswith(".dart")]
        if not found and component and component.endswith("Component"):
            stem = re.sub(r"(?<!^)(?=[A-Z])", "-", component[:-9]).lower()
            found = [n for n in scope if n.endswith(f"/{stem}.component.html")] or [n for n in scope if n.endswith(f"/{stem}.component.ts")]
        return found[0] if len(found) == 1 else None

    titles, page_rules = {}, {}
    for title in facts.get("titles", []):
        titles.setdefault(title["file"].replace(".Designer.cs", ".cs"), title["label"])
    for rule in facts.get(AUTH, []):
        if rule["level"] == "page":
            page_rules.setdefault(re.sub(r"\.(razor|cshtml)\.cs$", r".\1", rule["file"]), []).append(rule)

    def inherited(name):
        """[Authorize] in _Imports.razor covers every page in its folder and below."""
        return [r for parent in PurePosixPath(name).parents for r in page_rules.get(str(parent / "_Imports.razor").removeprefix("./"), [])]

    def rules_for(name):
        return [{k: v for k, v in r.items() if k != "level"} for r in page_rules.get(name, []) + inherited(name)] if name else []

    pages, seen = [], set()
    for route in facts.get("routes", []):
        target = route["file"] if route["file"].endswith((".razor", ".cshtml")) else component_file(route.get("component"))
        pages.append(drop_empty({"route": route.get("route"), "name": route.get("component"), "title": titles.get(target), "page_file": target, "layout": route.get("layout"),
                                 "gap": None if target else "source file of the component not found",
                                 "authorization": route.get("authorization", []) + rules_for(target), "file": route["file"], "line": route["line"]}))
        seen.add(target)
    for route, name in facts.pop("file routes", []):
        pages.append(drop_empty({"route": route, "name": PurePosixPath(name).stem, "title": titles.get(name), "page_file": name,
                                 "authorization": rules_for(name), "file": name, "line": 1}))
        seen.add(name)
    views = {n for n in scope if n.endswith(".cshtml")}
    for endpoint in facts.get("endpoints", []):
        name, _, action = endpoint.get("handler", "").partition("Controller.")
        view = next((v for v in views if v.endswith(f"Views/{name}/{action}.cshtml")), None) if action else None
        if view and "POST" not in endpoint.get("method", ""):
            rules = [{k: v for k, v in r.items() if k != "level"} for r in facts.get(AUTH, [])
                     if r["file"] == endpoint["file"] and (r.get("symbol") == f"{name}Controller" or r["line"] == endpoint["line"])]
            pages.append(drop_empty({"route": endpoint["route"], "name": endpoint["handler"], "title": titles.get(view), "page_file": view,
                                     "authorization": rules, "file": endpoint["file"], "line": endpoint["line"]}))
            seen.add(view)
    for page in facts.get("pages", []):
        if page["file"] not in seen:
            pages.append(drop_empty({"name": page["name"], "title": titles.get(page["file"]), "page_file": page["file"],
                                     "file": page["file"], "line": page["line"]}))
    for rule in facts.get(AUTH, []):
        if rule.get("rule") in ("AuthorizeFolder", "AuthorizePage"):  # Razor Pages conventions name a page path, not a file.
            path = "Pages" + rule["route"].rstrip("/")
            for page in pages:
                if f"/{page.get('page_file', '')}".find(f"/{path}" + ("/" if rule["rule"] == "AuthorizeFolder" else ".cshtml")) != -1:
                    page.setdefault("authorization", []).append({k: v for k, v in rule.items() if k != "level"})
    patterns = [(route_pattern(p["route"]), p) for p in pages if p.get("route") is not None]
    for item in facts.get("navigation", []):
        wanted = "/".join(p for p in re.split(r"[?#]", (item.get("route") or "").lower().lstrip("~"))[0].split("/") if p)
        options = [p for rx, p in patterns if rx.fullmatch(re.sub(r"(^|/)index$", "", wanted))]
        if item.get("route") and options:
            # A layout shares the route of its index page.
            page = min(options, key=lambda p: (p.get("layout", False), "page_file" not in p))
            item.update(drop_empty({"page_file": page.get("page_file"), "gap": page.get("gap")}))
            item["page_authorization"] = page.get("authorization", [])
        elif item.get("route"):
            item["gap"] = "no page found for this route"
    modules = {}
    for page in pages:
        folder = re.search(r"(?i)(?:^|/)(?:pages|views|features|modules|screens|areas|app)/([^/]+)/", page.get("page_file", page["file"]))
        if folder and folder[1].lower() not in ("shared", "layout", "components"):
            page["module"] = folder[1].strip("()")
            modules.setdefault(page["module"], []).append(page.get("route") or page.get("name"))
    return pages, [{"name": k, "basis": "folder", "pages": v} for k, v in sorted(modules.items())]


# --- Technology ------------------------------------------------------------

FRONTENDS = (("next", "Next.js"), ("nuxt", "Nuxt"), ("@angular/core", "Angular"), ("react-native", "React Native"), ("react", "React"),
             ("vue", "Vue"), ("svelte", "Svelte"), ("electron", "Electron"))
BACKENDS = (("@nestjs/core", "NestJS"), ("express", "Express"), ("fastify", "Fastify"))


def technology(target, root, scope, text_of):
    """(framework, framework version, project type), each with the file that shows it. None when it is not identifiable."""
    if target is None:
        return None, None, None
    if target.suffix.endswith("proj"):
        text = read(target)
        frameworks = re.search(r"<TargetFrameworks?>([^<]+)<", text) or re.search(r"<TargetFrameworkVersion>([^<]+)<", text)
        razor = any(n.endswith(".razor") for n in scope)
        startup = "\n".join(text_of(n) for n in scope if PurePosixPath(n).name in ("Program.cs", "Startup.cs", "MauiProgram.cs"))
        for found, name, kind in (
                ("<UseMaui>true" in text, "Blazor Hybrid (.NET MAUI)" if "AddMauiBlazorWebView" in startup else ".NET MAUI", "Mobile and desktop application"),
                ("<UseWPF>true" in text, "WPF", "Desktop application"),
                ("<UseWindowsForms>true" in text, "Windows Forms", "Desktop application"),
                ("BlazorWebAssembly" in text, "Blazor WebAssembly", "Web application"),
                ("AddRazorComponents" in startup, "Blazor Web App", "Web application"),
                (re.search("AddServerSideBlazor|MapBlazorHub", startup), "Blazor Server", "Web application"),
                (razor and "Sdk.Web" in text, "ASP.NET Core Blazor", "Web application"),
                (re.search("AddControllersWithViews|AddMvc", startup), "ASP.NET Core MVC", "Web application"),
                ("AddRazorPages" in startup, "ASP.NET Core Razor Pages", "Web application"),
                ("Sdk.Web" in text, "ASP.NET Core", "Web application or API"),
                ("Avalonia" in text, "Avalonia", "Desktop application")):
            if found:
                return name, frameworks and frameworks[1], kind
        return ".NET", frameworks and frameworks[1], None
    folder = target.parent
    if target.name == "package.json":
        packages = dependencies(target)
        for key, name in FRONTENDS + BACKENDS:
            if key in packages:
                kind = "Mobile application" if key == "react-native" else "Desktop application" if key == "electron" else "API" if (key, name) in BACKENDS else "Web application"
                return name, str(packages[key]), kind
        return "Node.js", None, None
    if target.name == "pubspec.yaml":
        return "Flutter", tools.regex_value(target, r"(?m)^\s+flutter:\s*[\"']?([^\"'\n]*\d[^\"'\n]*)"), "Mobile, web or desktop application"
    if target.name == "composer.json":
        packages = read_json(target).get("require") or {}
        for key, name in (("laravel/framework", "Laravel"), ("symfony/framework-bundle", "Symfony"), ("codeigniter4/framework", "CodeIgniter")):
            if key in packages:
                return name, packages[key], "Web application"
        return "PHP", packages.get("php"), None
    if target.name in ("pom.xml", "build.gradle", "build.gradle.kts"):
        text = read(target)
        if "com.android.application" in text:
            return "Android", None, "Mobile application"
        spring = re.search(r"spring-boot-starter-parent</artifactId>\s*<version>([^<]+)|org\.springframework\.boot['\")]+\s*version\s*['\"]([^'\"]+)", text)
        return ("Spring Boot", spring and (spring[1] or spring[2]), "Web application") if "springframework.boot" in text else ("Java", None, None)
    declared = "\n".join(read(folder / n) for n in ("requirements.txt", "pyproject.toml", "setup.py") if (folder / n).is_file())
    for key in ("Django", "Flask", "FastAPI", "Streamlit", "PyQt6", "PyQt5"):
        version = re.search(rf"(?i)\b{key}\b[\"']?\s*(?:[=~<>]=?\s*[\"']?([\d.]+))?", declared)
        if version:
            return key, version[1], "Desktop application" if key.startswith("PyQt") else "Web application"
    return "Python", None, None


def architecture(target, root, scope, records, facts, framework, names, text_of):
    """Patterns that the files show. Each has its evidence; nothing is listed without it."""
    found = []

    def add(pattern, evidence):
        evidence = list(dict.fromkeys(evidence))[:5]
        if evidence:
            found.append({"pattern": pattern, "evidence": evidence})

    controllers = [c["file"] for c in facts.get("controllers", []) if not c.get("api")]
    views = [n for n in scope if "/Views/" in f"/{n}" and n.endswith(".cshtml")]
    if controllers and views:
        add("MVC", controllers + views[:1])
    if framework in ("Laravel", "Symfony", "Django"):
        add("MVC" if framework != "Django" else "Model-View-Template", [n for n in scope if re.search(r"(?i)/controllers?/|/views?(\.py|/)", f"/{n}")])
    add("Razor Components", [n for n in scope if n.endswith(".razor")])
    if framework and "Blazor" in framework:
        add(framework, [n for n in scope if PurePosixPath(n).name in ("Program.cs", "Startup.cs", "MauiProgram.cs")] or [target.relative_to(root).as_posix()])
    if framework in ("React", "Vue", "Angular", "Next.js", "Nuxt", "Svelte"):
        add("Component-based UI", [n for n in scope if n.endswith((".jsx", ".tsx", ".vue", ".component.ts", ".svelte"))])
        if framework in ("React", "Vue", "Angular", "Svelte"):
            add("SPA", [r["file"] for r in facts.get("routes", [])])
    if framework == "Flutter":
        add("Component-based UI", [p["file"] for p in facts.get("pages", [])])
    add("REST API", [e["file"] for e in facts.get("endpoints", []) if e.get("api")]
        + [n for n in scope if n.endswith((".cs", ".py", ".java")) and re.search(r"\.Map(Get|Post)\(|FastAPI\(|@RestController", text_of(n))])
    if any(n.endswith((".xaml", ".axaml")) for n in scope):
        add("MVVM", [n for n in scope if n.endswith("ViewModel.cs")])
    projects = [r["manifest"] for r in records if r["role"] in ("primary", "part of primary") and r["manifest"].endswith("proj")]
    layer = {k: [p for p in projects if re.search(rf"(?i)[._]{k}\.\w+proj$|(^|/){k}\.\w+proj$", p)] for k in
             ("Domain", "Application", "Infrastructure", "Business", "BLL", "Data", "DAL", "Core", "Services")}
    if layer["Domain"] and layer["Application"] and layer["Infrastructure"] and not tools.dotnet_app(root / layer["Domain"][0])[1]:
        add("Clean Architecture", layer["Domain"] + layer["Application"] + layer["Infrastructure"])
    elif sum(map(bool, layer.values())) >= 2:
        add("Layered architecture", [p for ps in layer.values() for p in ps])
    compose = [n for n in names if fnmatch.fnmatch(PurePosixPath(n).name.lower(), "*compose*.y*ml")]
    add("Microservices", [n for n in compose if len(re.findall(r"(?m)^\s+build:", read(root / n))) >= 3])
    modular = [p for p in projects if re.search(r"(?i)(^|/)modules/", p)]
    if len(modular) >= 2:
        add("Modular monolith", modular)
    return found


def application_name(target, folder):
    if target is not None and target.suffix.endswith("proj"):
        props = {k: v for k, v, _ in tools.msbuild(target)[1] if v and "$(" not in v}
        for key in ("ApplicationTitle", "Product", "AssemblyTitle", "Title"):
            if key in props:
                return props[key], key
        return target.stem, "project file name"
    for name, keys in (("package.json", ("productName", "displayName", "name")), ("composer.json", ("name",))):
        for key in keys if (folder / name).is_file() else ():
            if read_json(folder / name).get(key):
                return read_json(folder / name)[key], f"{name} {key}"
    for name, pattern in (("pubspec.yaml", r"(?m)^name:\s*(\S+)"), ("pyproject.toml", r"(?m)^name\s*=\s*[\"']([^\"']+)")):
        value = tools.regex_value(folder / name, pattern)
        if value:
            return value, f"{name} name"
    return folder.name, "folder name"


ENTRY_POINTS = ("program.cs", "startup.cs", "mauiprogram.cs", "app.xaml.cs", "main.py", "app.py", "manage.py", "main.dart", "main.ts", "main.tsx",
                "main.js", "main.jsx", "index.tsx", "index.jsx", "server.js", "server.ts", "artisan", "app.razor", "app.tsx", "app.vue")
BUILD_FILES = ("*.sln", "*.slnx", "directory.build.*", "dockerfile*", "*compose*.y*ml", "vite.config.*", "angular.json", "next.config.*",
               "webpack.config.*", "tsconfig*.json", "gradle.properties", "global.json", "makefile")


def inventory(workdir, include=(), exclude=(), previous=None):
    state = tools.load_state(workdir)
    root, target = Path(state["root"]), Path(state["project"])
    include = [(root / p).resolve() for p in (*state["settings"]["analysis.include_folders"], *include)]
    exclude = [*state["settings"]["analysis.exclude_patterns"], *exclude]
    for folder in include:
        if not folder.is_dir() or root not in (folder, *folder.parents):
            raise ToolError(f"--include and analysis.include_folders must name a folder inside {root}: {folder}")
    folder = target if target.is_dir() else target.parent
    names = repository_files(root, exclude)
    target, records, folders, outside = select_projects(root, names, target, include)
    scope = in_scope(root, names, folders, records)
    texts = {}

    def text_of(name):
        if name not in texts:
            texts[name] = read(root / name)
        return texts[name]

    framework, framework_version, kind = technology(target, root, scope, text_of)
    packages = {}
    for name in scope:
        if PurePosixPath(name).name == "package.json":
            packages.update(dependencies(root / name))
    frontend_app = any(k in packages for k, _ in FRONTENDS)
    analysis = workdir / "analysis"
    cache_file = Path(previous or analysis) / "scan-cache.json"
    tool = tools.sha256(__file__)
    old = read_json(cache_file) if cache_file.is_file() else {}
    old_files = old.get("files", {})
    cache, facts = {}, {}
    not_scanned = [{"file": p, "reason": "referenced project outside the repository root"} for p in outside]
    for name in scope:
        suffix = PurePosixPath(name).suffix.lower()
        if suffix not in SOURCE:
            continue
        if (root / name).stat().st_size > MAX_BYTES:
            not_scanned.append({"file": name, "reason": "larger than 1 MB"})
            continue
        frontend = suffix in (".jsx", ".tsx", ".vue", ".svelte") or suffix in SCRIPT and frontend_app and not re.search(r"(^|/)(server|api|backend)/", name)
        digest = hashlib.sha256(text_of(name).encode("utf-8", "surrogateescape")).hexdigest()
        reuse = old_files.get(name) if old.get("tool") == tool else None
        if reuse and reuse["sha256"] == digest and reuse["frontend"] == frontend:
            cache[name] = reuse
        else:
            cache[name] = {"sha256": digest, "frontend": frontend, "facts": File(name, text_of(name), frontend).run()}
        for category, items in cache[name]["facts"].items():
            facts.setdefault(category, []).extend(dict(i) for i in items)
    if framework in ("Next.js", "Nuxt"):
        facts["file routes"] = list(file_routes(scope))
    not_scanned += [{"file": f["file"], "reason": "only partly scanned: the markup could not be read"} for f in facts.get("partly scanned", [])]
    pages, modules = link(facts, scope)
    sources = facts.get(AUTH, []) + facts.get("role definitions", []) + [
        {"file": p["file"], "line": p["line"], **r} for p in pages for r in p.get("authorization", [])] + [
        {**r, "file": n["file"], "line": n["line"]} for n in facts.get("navigation", []) for r in n.get("visible_to", [])]
    roles = {}
    for item in sources:
        for role in item.get("roles", []):
            source = {"file": item["file"], "line": item["line"]}
            if source not in roles.setdefault(role, []):
                roles[role].append(source)
    counts = {}
    for name in scope:
        language = LANGUAGES.get(PurePosixPath(name).suffix.lower())
        if language:
            counts[language] = counts.get(language, 0) + 1
    app_name, name_source = application_name(target, folder)
    version, version_source, notes = tools.detect_version(target or folder)
    base = [PurePosixPath(n) for n in scope]
    result = {
        "schema_version": SCHEMA_VERSION,
        "application": {
            "name": app_name, "name_source": name_source, "version": version,
            "version_source": version_source and version_source.replace(str(root) + os.sep, "").replace("\\", "/"), "version_notes": notes,
            "framework": framework, "framework_version": framework_version, "language": max(counts, key=counts.get) if counts else None,
            "languages": counts, "project_type": kind, "main_directory": folder.relative_to(root).as_posix(),
            "manifest": target.relative_to(root).as_posix() if target else None,
            "entry_points": [str(n) for n in base if n.name.lower() in ENTRY_POINTS],
            "build_files": [n for n in names if matches(PurePosixPath(n).name, BUILD_FILES)],
            "configuration_files": [str(n) for n in base if matches(n.name, tools.CONFIG_FILES)],
        },
        "architecture": architecture(target, root, scope, records, facts, framework, names, text_of),
        "projects": records,
        "modules": modules,
        "navigation": facts.get("navigation", []),
        "pages": pages,
        **{key: facts.get(key, []) for key in ("titles", "forms", "fields", "buttons", "dialogs", "messages", "validation", "services", "endpoints")},
        "authorization": {
            "rules": facts.get(AUTH, []), "policies": facts.get("policies", []), "mechanisms": facts.get("mechanisms", []),
            "roles": [{"name": k, "sources": v} for k, v in sorted(roles.items())],
            "pages_without_rule": [p.get("route") or p["name"] for p in pages if not p.get("authorization")],
        },
        "resource_files": [n for n in scope if PurePosixPath(n).suffix.lower() in RESOURCES or re.search(r"(?i)/(locales?|i18n|lang)/.*\.json$", f"/{n}")],
        "scope": [f.relative_to(root).as_posix() for f in folders],
        "not_scanned": not_scanned,
    }
    analysis.mkdir(exist_ok=True)
    write_json(analysis / "repository-inventory.json", result)
    write_json(analysis / "scan-cache.json", {"tool": tool, "files": cache})
    changed = sorted(n for n in cache.keys() | old_files.keys() if (old_files.get(n) or {}).get("sha256") != (cache.get(n) or {}).get("sha256")) if old else None
    return result, changed


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("workdir", type=Path)
    parser.add_argument("--include", action="append", default=[], help="another folder of the same application")
    parser.add_argument("--exclude", action="append", default=[], help="pattern of repository paths to leave out")
    parser.add_argument("--previous", type=Path, help="analysis folder of an earlier run, to list the files that changed since")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    workdir, previous = args.workdir.resolve(), args.previous and args.previous.resolve()
    os.chdir(Path(__file__).resolve().parent)  # Windows looks for git.exe in the current folder first.
    result, changed = inventory(workdir, args.include, args.exclude, previous)
    app = result["application"]
    print(f"Inventory: {workdir / 'analysis' / 'repository-inventory.json'}")
    print(f"Application: {app['name']}  |  {app['version']}  |  {app['framework'] or 'framework not identified'} {app['framework_version'] or ''}".rstrip())
    for project in result["projects"]:
        print(f"Project ({project['role']}): {project['manifest']}")
    print("Found: " + ", ".join(f"{len(result[k])} {k}" for k in ("modules", "navigation", "pages", "forms", "fields", "buttons", "dialogs", "validation", "messages")))
    print("Roles: " + (", ".join(r["name"] for r in result["authorization"]["roles"]) or "none found as text"))
    for item in result["not_scanned"]:
        print(f"Not scanned: {item['file']} ({item['reason']})")
    if changed is not None:
        print(f"Changed since the earlier scan: {', '.join(changed) or 'nothing'}")
    if not result["pages"]:
        print("WARNING: no page was recognized. Read the UI source files directly; do not conclude that there are none.")
    return 0


if __name__ == "__main__":
    tools.run_main(main)
