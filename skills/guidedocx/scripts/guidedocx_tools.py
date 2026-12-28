#!/usr/bin/env python3
"""Deterministic checks for the GuideDOCX skill. Python 3.9+, standard library only
(the docx-* commands also use python-docx, which the skill already needs).

  projects <root>                     list documentable apps; exit 2 when the user must choose
  version <project>                   application version declared by the project
  scan <root>                         static list of code that runs on install/build/start, secrets by name only
  config <project>                    effective settings; exit 3 when guidedocx.yaml is not valid
  start <project> [--type TYPE]... [--output NAME]
                                      record the state of the repository, create a work directory;
                                      TYPE is user, admin, deployment or all
  copy <workdir>                      copy the repository into <workdir>/app for running or editing
  verify <workdir>                    compare the repository with the recorded state; exit 1 on differences
  cleanup <workdir>                   delete a work directory created by `start`, nothing else; its analysis/ is kept
  docx-revision <docx>                current and next Document Revision
  docx-check <docx> --app-version V --revision R

No command runs repository code, and no command writes inside the repository.
"""
import argparse
import configparser
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import guidedocx_config as config
from guidedocx_config import ToolError  # noqa: F401, the other scripts import it from here

NOT_DECLARED = "Not declared in source repository"
SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "bin", "obj", ".venv", "venv", "__pycache__", "dist",
             "build", "target", "vendor", ".gradle", ".dart_tool", ".next", ".vs", ".idea"}


def read(path):
    return Path(path).read_text(encoding="utf-8-sig", errors="replace")


def read_json(path):
    try:
        data = json.loads(read(path))
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def walk(root, skip=SKIP_DIRS):
    def fail(error):
        print(f"WARNING cannot read {error.filename}: not covered by this check", file=sys.stderr)

    for folder, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = sorted(d for d in dirs if d not in skip)
        yield Path(folder), sorted(files), dirs


# --- Git -------------------------------------------------------------------

def git(root, *args, check=True):
    # fsmonitor is a command taken from .git/config, so an unpacked repository could run code through it.
    try:
        run = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(root), *args],
                             capture_output=True)
    except FileNotFoundError:
        raise ToolError("git is not installed or not on PATH")
    if check and run.returncode:
        raise ToolError(f"git {args[0]} failed: {run.stderr.decode(errors='replace').strip()}")
    return run.stdout.decode("utf-8", "surrogateescape")


def git_root(path):
    """Repository root, or None when the folder is not under Git."""
    path = Path(path)
    if not any((p / ".git").exists() for p in (path, *path.parents)):
        return None
    return Path(git(path, "rev-parse", "--show-toplevel").rstrip("\r\n")).resolve()


# --- Project detection -----------------------------------------------------

def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def msbuild(path):
    """(root element, [(property, value, conditional)]) from PropertyGroup only, so package versions never match."""
    try:
        root = ET.fromstring(read(path))
    except ET.ParseError:
        return None, []
    props = []
    for group in root:
        if local(group.tag) == "PropertyGroup":
            for el in group:
                conditional = bool(el.get("Condition") or group.get("Condition"))
                props.append((local(el.tag), (el.text or "").strip(), conditional))
    return root, props


def dotnet_app(path):
    """(is an application, [referenced project files])"""
    root, props = msbuild(path)
    if root is None:
        return False, []
    values = {(k, v.lower()) for k, v, _ in props}
    sdk = root.get("Sdk", "") + " ".join(e.get("Name", "") for e in root if local(e.tag) == "Sdk")
    includes = {(local(e.tag), e.get("Include", "")) for e in root.iter()}
    refs = [(path.parent / inc.replace("\\", "/")).resolve() for tag, inc in includes if tag == "ProjectReference"]
    if (("IsTestProject", "true") in values or ("PackageReference", "Microsoft.NET.Test.Sdk") in includes
            or ("IsAspireHost", "true") in values or "Aspire.AppHost" in sdk):
        return False, []
    web = "Sdk.Web" in sdk or "BlazorWebAssembly" in sdk or any(
        k == "ProjectTypeGuids" and "349c5851-65df-11da-9384-00065b846f21" in v for k, v in values)
    return web or bool({("OutputType", "exe"), ("OutputType", "winexe")} & values), refs


def python_declared(folder):
    path = folder / "pyproject.toml"
    return path.is_file() and re.search(r"(?m)^\[(project|tool\.poetry)\]", read(path)) is not None


def other_app(folder, files):
    """Name of the manifest that makes this folder an application, or None."""
    files = set(files)
    if "pubspec.yaml" in files and re.search(r"(?m)^flutter:", read(folder / "pubspec.yaml")):
        return "pubspec.yaml"
    if "composer.json" in files and read_json(folder / "composer.json").get("type") != "library":
        return "composer.json"
    for name in ("manage.py", "setup.py", "requirements.txt"):
        if name in files:
            return name
    if python_declared(folder):
        return "pyproject.toml"
    if "pom.xml" in files and "<packaging>pom</packaging>" not in read(folder / "pom.xml"):
        return "pom.xml"
    for name in ("build.gradle", "build.gradle.kts"):
        if name in files and any(
                re.search(r"com\.android\.application|org\.springframework\.boot|\bapplication\b", line)
                and "apply false" not in line and not line.lstrip().startswith("//")
                for line in read(folder / name).splitlines()):
            return name
    if "package.json" in files:
        data = read_json(folder / "package.json")
        workspace = "workspaces" in data or files & {"pnpm-workspace.yaml", "lerna.json", "turbo.json", "nx.json"}
        if not workspace and set(data.get("scripts") or {}) & {"dev", "start", "serve"}:
            return "package.json"
    return None


def find_projects(root):
    found, referenced = [], set()
    for folder, files, _ in walk(root):
        dotnet = [folder / f for f in files if f.endswith((".csproj", ".fsproj", ".vbproj"))]
        for path in dotnet:
            is_app, refs = dotnet_app(path)
            if is_app:
                found.append(path)
                referenced.update(refs)
        if not dotnet:
            name = other_app(folder, files)
            if name:
                found.append(folder / name)
    # A referenced project (Blazor client) or a nested one (ClientApp/) is part of the outer application.
    found = [p for p in found if p.resolve() not in referenced]
    folders = {p.parent for p in found}
    return [p for p in found if not folders & set(p.parent.parents)]


# --- Application version ---------------------------------------------------

DOTNET_KEYS = ("ApplicationDisplayVersion", "Version", "VersionPrefix", "InformationalVersion", "AssemblyVersion",
               "FileVersion")


def toml_value(path, section, key="version"):
    match = re.search(rf"(?ms)^\[{re.escape(section)}\]\s*$(.*?)(?=^\[|\Z)", read(path)) if path.is_file() else None
    match = match and re.search(rf"""(?m)^{key}\s*=\s*["']([^"']+)["']""", match[1])
    return match and match[1]


def regex_value(path, pattern):
    match = re.search(pattern, read(path)) if path.is_file() else None
    return match and match[1].strip()


def dotnet_versions(project):
    sources = [project]
    for parent in project.parents:
        if (parent / "Directory.Build.props").is_file():
            sources.append(parent / "Directory.Build.props")
            break
        if (parent / ".git").exists():
            break
    loaded = [(path, {k: v for k, v, conditional in msbuild(path)[1] if v and not conditional}) for path in sources]
    for key in DOTNET_KEYS:
        for path, props in loaded:
            if key in props:
                suffix = props.get("VersionSuffix") if key == "VersionPrefix" else None
                yield props[key] + (f"-{suffix}" if suffix else ""), path, key
    for path in (project.parent / "Properties" / "AssemblyInfo.cs", project.parent / "AssemblyInfo.cs"):
        for key in ("AssemblyInformationalVersion", "AssemblyVersion", "AssemblyFileVersion"):
            yield regex_value(path, rf'(?m)^\s*\[assembly:\s*{key}(?:Attribute)?\("([^"]+)"'), path, key


def python_versions(folder):
    pyproject = folder / "pyproject.toml"
    yield toml_value(pyproject, "project"), pyproject, "project.version"
    yield toml_value(pyproject, "tool.poetry"), pyproject, "tool.poetry.version"
    cfg = configparser.RawConfigParser(strict=False)
    try:
        cfg.read(folder / "setup.cfg", encoding="utf-8-sig")
    except (configparser.Error, UnicodeDecodeError):
        pass
    yield cfg.get("metadata", "version", fallback=None), folder / "setup.cfg", "metadata.version"
    yield regex_value(folder / "setup.py", r"""\bversion\s*=\s*["']([^"']+)["']"""), folder / "setup.py", "version"


def maven_versions(path):
    try:
        root = ET.fromstring(read(path))
    except (ET.ParseError, OSError):
        return
    child = {local(e.tag): e for e in root}
    if "version" in child:
        yield child["version"].text, path, "project.version"
    elif "parent" in child:
        # A parent such as spring-boot-starter-parent carries a framework version: only a parent in this repo counts.
        wanted = [e.text for e in child["parent"] if local(e.tag) == "artifactId"]
        above = path.parent.parent / "pom.xml"
        if above.is_file() and wanted == [e.text for e in ET.fromstring(read(above)) if local(e.tag) == "artifactId"]:
            yield from maven_versions(above)


def gradle_versions(folder):
    for name in ("build.gradle", "build.gradle.kts"):
        yield regex_value(folder / name, r"""(?m)^\s*versionName\s*=?\s*["']([^"']+)["']"""), folder / name, "versionName"
        yield regex_value(folder / name, r"""(?m)^version\s*=?\s*["']([^"']+)["']"""), folder / name, "version"
    yield regex_value(folder / "gradle.properties", r"(?m)^version\s*=\s*(\S+)"), folder / "gradle.properties", "version"


def version_candidates(project):
    """Sources of the project's own framework only: package.json beside a .csproj is build tooling, not the app."""
    folder = project if project.is_dir() else project.parent
    dotnet = [project] if project.is_file() and project.suffix.endswith("proj") else sorted(folder.glob("*.*proj"))
    dotnet = [p for p in dotnet if p.suffix in (".csproj", ".fsproj", ".vbproj")]
    if len(dotnet) > 1:
        raise ToolError("several project files here, pass one of: " + ", ".join(p.name for p in dotnet))
    if dotnet:
        return dotnet_versions(dotnet[0])
    if (folder / "pubspec.yaml").is_file():
        path = folder / "pubspec.yaml"
        return [(regex_value(path, r"""(?m)^version:[ \t]*["']?([^\s"'#]+)"""), path, "version")]
    if (folder / "composer.json").is_file():
        return [(read_json(folder / "composer.json").get("version"), folder / "composer.json", "version")]
    if python_declared(folder) or any((folder / n).is_file() for n in ("setup.py", "manage.py", "requirements.txt")):
        return python_versions(folder)
    if (folder / "pom.xml").is_file():
        return maven_versions(folder / "pom.xml")
    if any((folder / n).is_file() for n in ("build.gradle", "build.gradle.kts")):
        return gradle_versions(folder)
    paths = (folder / "src-tauri" / "tauri.conf.json", folder / "package.json")
    return [(read_json(p).get("version"), p, "version") for p in paths if p.is_file()]


def detect_version(project):
    """(version or NOT_DECLARED, source, notes)"""
    notes = []
    for value, path, key in version_candidates(project):
        if not value:
            continue
        value = str(value).strip()
        if re.fullmatch(r"[vV]?\d[\w.+-]*", value):
            return value, f"{path} ({key})", notes
        notes.append(f"{path} ({key}) is not a literal version: {value}")
    root = git_root(project if project.is_dir() else project.parent)
    if root:
        tags = [t for t in git(root, "tag", "--points-at", "HEAD", check=False).split() if re.fullmatch(r"[vV]?\d+(\.\d+)+[\w.+-]*", t)]
        if len(tags) == 1:
            return tags[0], "Git tag on the current commit", notes
    return NOT_DECLARED, None, notes


# --- Static execution scan -------------------------------------------------

SCRIPT_FILES = ("*.sh", "*.ps1", "*.bat", "*.cmd", "*.vbs", "makefile", "justfile", "jenkinsfile", "build.rs",
                "binding.gyp", "gradlew", "mvnw", "build.cake", "taskfile.y*ml")
LINE_RULES = [
    ("msbuild", ("*.csproj", "*.fsproj", "*.vbproj", "*.props", "*.targets"),
     r"<(Exec|UsingTask|Target|Import|PreBuildEvent|PostBuildEvent)\b"),
    ("credentials", ("*.csproj", "*.fsproj", "*.vbproj"), r"<UserSecretsId>"),
    ("docker", ("dockerfile*", "*.dockerfile", "containerfile"), r"^\s*(RUN|ADD|CMD|ENTRYPOINT)\b"),
    ("docker", ("*compose*.y*ml",), r"privileged|docker\.sock|network_mode|env_file|volumes:|command:|entrypoint:"),
    ("python", ("setup.py", "manage.py", "conftest.py", "noxfile.py", "wsgi.py", "asgi.py"),
     r"subprocess|os\.system|\bexec\(|\beval\(|urlopen|requests\.|cmdclass"),
    ("python", ("pyproject.toml",), r"build-backend|backend-path"),
    ("java", ("*.gradle", "*.gradle.kts", "pom.xml"),
     r"commandLine|\bexec\b|doFirst|doLast|apply from|exec-maven-plugin|antrun"),
    ("package source", (".npmrc", "nuget.config", "pip.conf"), r"registry|<add\b|index-url"),
    ("database", ("*.cs", "*.py", "*.js", "*.ts", "*.java", "*.php", "*.yml", "*.yaml", "*.properties"),
     r"\.Migrate(Async)?\(|EnsureDeleted|EnsureCreated|ddl-auto|synchronize\s*:\s*true|\.sync\(\s*\{"),
]
CONFIG_FILES = (".env*", "*.env", "appsettings*.json", "*.config", "application*.y*ml", "application*.properties",
                "*compose*.y*ml", "settings.py", "database.yml", ".npmrc", "launchsettings.json", "local.settings.json")
SECRET_KEY = re.compile(r"""(?i)([\w.-]*(?:password|passwd|pwd|secret|token|api_?-?key|private_?key)[\w.-]*)["']?\s*[:=]\s*["']?[^\s"',;]""")
DB_HOST = re.compile(r"""(?i)(?:\b|_)(?:server|data source|host|address)["']?\s*[:=]\s*["']?(?:tcp:)?([^;"',\s{\[]+)""")
DB_URL = re.compile(r"""(?i)\b(?:postgres(?:ql)?|mysql|mariadb|mongodb(?:\+srv)?|redis|sqlserver|mssql|amqps?)(?:\+\w+)?://(?:[^\s"']*@)?([^/\s:"'?,;]+)""")


def scan(root):
    """[(category, file, line, detail)]. Details are names and hosts, never file content, so no secret can leak."""
    found = []

    def matches(name, patterns):
        return any(fnmatch.fnmatch(name.lower(), p) for p in patterns)

    for folder, files, _ in walk(root):
        for name in files:
            path = folder / name
            rel = path.relative_to(root).as_posix()
            if matches(name, SCRIPT_FILES) or ".github/workflows/" in rel:
                found.append(("script", rel, 0, "review before running anything that calls it"))
            if name in ("package.json", "composer.json"):
                for key in read_json(path).get("scripts") or {}:
                    hook = re.match(r"(pre|post)|(install|prepare)$", key)
                    found.append(("lifecycle hook" if hook else "package script", rel, 0, key))
            if name == "package-lock.json":
                deps = [k for k, v in (read_json(path).get("packages") or {}).items() if k and v.get("hasInstallScript")]
                if deps:
                    found.append(("dependency hook", rel, 0, "runs code on install: " + ", ".join(deps)))
            rules = [(c, re.compile(rx)) for c, patterns, rx in LINE_RULES if matches(name, patterns)]
            config = matches(name, CONFIG_FILES)
            if not rules and not config:
                continue
            if path.stat().st_size > 2_000_000:
                found.append(("not scanned", rel, 0, "larger than 2 MB, read it manually"))
                continue
            for number, line in enumerate(read(path).splitlines(), 1):
                for category, rx in rules:
                    match = rx.search(line)
                    if match:
                        found.append((category, rel, number, match[0].strip()))
                if config:
                    found += [("credentials", rel, number, f"{m[1]} is set (value hidden)") for m in SECRET_KEY.finditer(line)]
                    found += [("connection", rel, number, f"host {m[1]}") for rx in (DB_URL, DB_HOST) for m in rx.finditer(line)]
    return found


# --- Work session ----------------------------------------------------------

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot(root):
    # shortcut: compares size and mtime, not content; hash files if a tool that preserves mtime must be caught.
    files = {}
    for folder, names, dirs in walk(root, skip={".git"}):
        for name in names + [d for d in dirs if (folder / d).is_symlink()]:
            if name != ".git":
                info = os.stat(folder / name, follow_symlinks=False)
                files[(folder / name).relative_to(root).as_posix()] = [info.st_size, info.st_mtime_ns]
    return files


def git_state(root):
    return {
        "branch": git(root, "symbolic-ref", "-q", "--short", "HEAD", check=False).strip() or "(detached)",
        "HEAD": git(root, "rev-parse", "-q", "--verify", "HEAD", check=False).strip() or "(no commit)",
        "staged content": hashlib.sha256(git(root, "ls-files", "-s", "-z").encode("utf-8", "surrogateescape")).hexdigest(),
        "branches, tags or stash": git(root, "for-each-ref", "refs/heads", "refs/tags", "refs/stash"),
    }


def output_files(folder, settings, output=None, kinds=()):
    """{document type: target file}. A request on the command line wins over guidedocx.yaml, which wins over the defaults."""
    if output and (Path(output).name != output or Path(output).suffix.lower() != ".docx"):
        raise ToolError("--output must be a .docx file name without a folder")
    if not kinds:
        wanted = {settings["documentation.default_type"]}
        if not output:
            wanted |= {k for k in ("admin", "deployment") if settings[f"documentation.include_{k}_guide"]}
        kinds = [k for k in config.KINDS if k in wanted]
    elif "all" in kinds:
        kinds = config.KINDS
    kinds = list(dict.fromkeys(kinds))
    if output and len(kinds) > 1:
        raise ToolError("--output needs exactly one --type")
    place, prefix = folder / settings["documentation.output.directory"], settings["documentation.output.filename_prefix"]
    if folder.resolve() not in (place.resolve(), *place.resolve().parents):
        raise ToolError(f"documentation.output.directory leaves the project folder: {place}")
    return {k: place / (output or prefix + config.DOCUMENT_TYPES[k]["filename"]) for k in kinds}


def project_settings(project):
    """(guidedocx.yaml or None, effective settings, names set in the file)."""
    folder = project if project.is_dir() else project.parent
    path, values = config.load_config(folder, git_root(folder) or folder)
    return path, config.effective(values), sorted(values)


def start(project, output=None, kinds=()):
    folder = project if project.is_dir() else project.parent
    root = git_root(folder)
    under_git, root = root is not None, root or folder
    path, settings, _ = project_settings(project)
    targets = output_files(folder, settings, output, kinds)
    state = {
        "root": str(root),
        "project": str(project),
        "outputs": {k: {"path": t.relative_to(root).as_posix(), "sha256": sha256(t) if t.is_file() else None} for k, t in targets.items()},
        "config": str(path) if path else None,
        "settings": settings,
        "git": git_state(root) if under_git else None,
        "status": git(root, "status", "--porcelain=v1", "-uall").splitlines() if under_git else [],
        "files": snapshot(root),
    }
    workdir = Path(tempfile.mkdtemp(prefix="guidedocx-")).resolve()
    state["workdir"] = str(workdir)
    (workdir / "state.json").write_text(json.dumps(state), encoding="utf-8")
    return workdir, state


def load_state(workdir):
    path = workdir / "state.json"
    state = read_json(path) if path.is_file() else {}
    if state.get("workdir") != str(workdir):
        raise ToolError(f"{workdir} was not created by `start`; nothing was changed")
    return state


def select(state, kind=None):
    """(document type, file name in the work directory). Without a type: the first one that was selected at the start."""
    kind = kind or next(iter(state["outputs"]))
    if kind not in state["outputs"]:
        raise ToolError(f"{kind} was not selected at the start; run `start` again with --type {kind}")
    return kind, Path(state["outputs"][kind]["path"]).name


def typed(name, kind):
    """The user guide keeps the plain name of an analysis file; the other types add theirs before the extension."""
    return name if kind == "user" else f"{Path(name).stem}.{kind}{Path(name).suffix}"


def verify(workdir):
    """(problems, files GuideDOCX may have written). Reports only, never restores."""
    state = load_state(workdir)
    root = Path(state["root"])
    before, after = state["files"], snapshot(root)
    outputs = {o["path"]: Path(o["path"]) for o in state["outputs"].values()}
    kept_copies = {name: p.with_name(f"{p.stem}.rev-*{p.suffix}").as_posix() for name, p in outputs.items()}
    problems, written = [], []
    for name in sorted(before.keys() | after.keys()):
        if before.get(name) == after.get(name):
            continue
        change = "missing" if name not in after else "changed" if name in before else "new"
        if name in outputs or (change == "new" and any(fnmatch.fnmatchcase(name, k) for k in kept_copies.values())):
            written.append(f"{change}: {name}")
        else:
            problems.append(f"{change}: {name}")
    for name, digest in ((o["path"], o["sha256"]) for o in state["outputs"].values() if o["sha256"]):
        copies = [root / name, *(root / outputs[name].parent).glob(Path(kept_copies[name]).name)]
        if digest not in {sha256(p) for p in copies if p.is_file()}:
            problems.append(f"the previous {name} was replaced without keeping a {kept_copies[name]} copy")
    if state["git"]:
        now = git_state(root)
        problems += [f"Git {key} changed" for key, value in state["git"].items() if now[key] != value]
    return problems, written


NOT_COPIED = (".env", ".env.*", "*.pfx", "*.p12", "*.pem", "*.key", "secrets.json", "appsettings.production.json",
              "*.db", "*.db-wal", "*.db-shm", "*.sqlite", "*.sqlite3", "*.mdf", "*.ldf")


def copy_repo(workdir):
    """Copy tracked and untracked files, including uncommitted edits, without credentials or database files."""
    state = load_state(workdir)
    root, app = Path(state["root"]), workdir / "app"
    if app.exists():
        raise ToolError(f"{app} already exists")
    if state["git"]:
        names = sorted(set(git(root, "ls-files", "-z", "-c", "-o", "--exclude-standard").split("\0")) - {""})
    else:
        names = [(folder / f).relative_to(root).as_posix() for folder, files, _ in walk(root) for f in files]
    skipped = []
    app.mkdir()
    for name in names:
        source, low = root / name, Path(name).name.lower()
        example = re.search(r"example|sample|template", low)
        linked = any((root / p).is_symlink() for p in (Path(name), *Path(name).parents))
        if linked or source.is_dir() or (not example and any(fnmatch.fnmatch(low, p) for p in NOT_COPIED)):
            skipped.append(name)
        elif source.is_file():
            (app / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, app / name)
    return app, skipped


def cleanup(workdir):
    load_state(workdir)

    def writable(function, path, _):
        os.chmod(path, stat.S_IWRITE)
        function(path)

    handler = "onexc" if sys.version_info >= (3, 12) else "onerror"
    analysis = workdir / "analysis"
    try:
        if not analysis.is_dir():
            shutil.rmtree(workdir, **{handler: writable})
            return None
        # state.json goes last: without it a partly deleted directory could not be cleaned up again.
        for path in sorted(workdir.iterdir(), key=lambda p: p.name == "state.json"):
            if path.is_dir() and path != analysis:
                shutil.rmtree(path, **{handler: writable})
            elif path != analysis:
                path.unlink()
        return analysis
    except OSError as error:
        raise ToolError(f"{workdir} is only partly deleted, stop the process that uses it: {error}")


# --- DOCX metadata ---------------------------------------------------------

def open_docx(path):
    try:
        import docx
    except ImportError:
        raise ToolError("python-docx is not installed; ask the user before installing it")
    return docx.Document(str(path))


def docx_revision(path):
    """(current, next). A guide without a recorded revision starts at 1.0."""
    current = open_docx(path).core_properties.version
    match = re.fullmatch(r"(\d+)\.(\d+)", current or "")
    return (current, f"{match[1]}.{int(match[2]) + 1}") if match else (None, "1.0")


def docx_check(path, app_version, revision):
    """Positions, not labels, are checked because the labels follow the document language."""
    document = open_docx(path)
    tables = [[[c.text.strip() for c in row.cells] for row in t.rows] for t in document.tables]
    problems = []
    control = any(len(rows[i]) == 2 and len(rows[i + 2]) == 2 and rows[i][1] == app_version and rows[i + 2][1] == revision
                  for rows in tables for i in range(len(rows) - 2))
    if not control:
        problems.append("Document Control: Application Version and, two rows below, Document Revision not found")
    history = [r for rows in tables for r in rows if len(r) == 5 and r[0] == revision and r[2] == app_version]
    if len(history) != 1:
        problems.append(f"Revision History: expected one row for revision {revision} and this Application Version, found {len(history)}")
    footer = "\n".join(p.text for s in document.sections for p in s.footer.paragraphs)
    expected = [revision] if app_version == NOT_DECLARED else [app_version, revision]
    if not re.search(r"(?<![\w.])" + r"(?![\w.]).*(?<![\w.])".join(map(re.escape, expected)) + r"(?![\w.])", footer):
        problems.append("Footer: expected " + " then ".join(expected))
    core = document.core_properties
    if core.version != revision:
        problems.append(f"DOCX metadata: version is {core.version!r}, expected the Document Revision {revision}")
    if f"Application Version: {app_version}" not in (core.comments or "").splitlines():
        problems.append(f"DOCX metadata: comments must hold the line 'Application Version: {app_version}'")
    return problems


# --- Command line ----------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("projects", "version", "scan", "config", "start", "copy", "verify", "cleanup", "docx-revision", "docx-check"):
        command = commands.add_parser(name)
        command.add_argument("path", type=Path)
        if name == "start":
            command.add_argument("--output", help="file name for a single document")
            command.add_argument("--type", action="append", default=[], choices=(*config.KINDS, "all"), help="repeat it for several documents")
        if name == "docx-check":
            command.add_argument("--app-version", required=True)
            command.add_argument("--revision", required=True)
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    path = args.path.resolve()
    if not path.exists():
        raise ToolError(f"path not found: {path}")
    if args.command in ("projects", "scan") and not path.is_dir():
        raise ToolError(f"not a folder: {path}")
    # Windows looks for git.exe in the current folder first, which may be the untrusted repository.
    os.chdir(Path(__file__).resolve().parent)

    if args.command == "projects":
        found = find_projects(path)
        for project in found:
            print(project)
        print({0: "NONE: inspect the folder, ask the user if the target is still unclear",
               1: "ONE: use this project"}.get(len(found), "MULTIPLE: ask the user which project to document"))
        return 0 if len(found) == 1 else 2
    if args.command == "version":
        value, source, notes = detect_version(path)
        print(f"Application Version: {value}")
        if source:
            print(f"Source: {source}")
        for note in notes:
            print(f"Note: {note}")
    elif args.command == "scan":
        found = scan(path)
        for category, name, line, detail in found:
            print(f"[{category}] {name}{f':{line}' if line else ''}  {detail}")
        print(f"{len(found)} finding(s). This list is not proof that running the repository is safe; approval is still required.")
    elif args.command == "config":
        source, settings, given = project_settings(path)
        print(f"Configuration: {source or f'no {config.CONFIG_NAME}, defaults apply'}")
        for key, value in settings.items():
            print(f"{key}: {json.dumps(value, ensure_ascii=False)}  ({'file' if key in given else 'default'})")
    elif args.command == "start":
        workdir, state = start(path, args.output, args.type)
        print(f"Work directory: {workdir}")
        for kind, output in state["outputs"].items():
            print(f"Document ({kind}): {output['path']}" + (" exists (keep a copy before replacing it)" if output["sha256"] else ""))
        if state["config"]:
            print(f"Settings from {state['config']}; an explicit request of the user wins, the safety policy always wins:")
            for key in project_settings(path)[2]:
                print(f"  {key}: {json.dumps(state['settings'][key], ensure_ascii=False)}")
        if state["git"]:
            print(f"Branch: {state['git']['branch']}")
            print("User changes to protect:" if state["status"] else "Working tree: clean")
            for line in state["status"]:
                print(f"  {line}")
        else:
            print("Not a Git repository: files are still recorded and compared")
    elif args.command == "copy":
        app, skipped = copy_repo(path)
        print(f"Isolated copy: {app}")
        for name in skipped:
            print(f"Not copied: {name}")
    elif args.command == "verify":
        problems, written = verify(path)
        for item in written:
            print(f"GuideDOCX output  {item}")
        for item in problems:
            print(f"UNEXPECTED  {item}")
        print("FAIL: report these to the user, do not revert them" if problems else "OK: user files and Git state are unchanged")
        return 1 if problems else 0
    elif args.command == "cleanup":
        kept = cleanup(path)
        print(f"Kept the evidence and QA files in {kept}, deleted the rest" if kept else f"Deleted {path}")
    elif args.command == "docx-revision":
        current, following = docx_revision(path)
        print(f"Current Document Revision: {current or 'none recorded'}")
        print(f"Next Document Revision: {following}")
    elif args.command == "docx-check":
        problems = docx_check(path, args.app_version, args.revision)
        for item in problems:
            print(f"FAIL  {item}")
        if not problems:
            print("OK: Application Version and Document Revision are consistent")
        return 1 if problems else 0
    return 0


def run_main(main):
    try:
        sys.exit(main())
    except (ToolError, OSError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(3)


if __name__ == "__main__":
    run_main(main)
