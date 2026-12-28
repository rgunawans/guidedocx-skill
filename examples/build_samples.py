#!/usr/bin/env python3
"""Builds the sample documents from the analysis files in this folder. The sample applications are not started.

  python examples/build_samples.py [--output FOLDER] [--render]

--render also converts to PDF, as in a real run; it needs Microsoft Word or LibreOffice. Exit 1 when a check fails.
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(HERE.parent / "skills" / "guidedocx" / "scripts"))
import build_docx  # noqa: E402
import guidedocx_tools as tools  # noqa: E402
import inspect_project  # noqa: E402
import qa_docx  # noqa: E402

# {name of the analysis folder: (source of the application, project inside it)}
SAMPLES = {
    "infrastructure-monitoring": (HERE / "sample-projects" / "infrastructure-monitoring", "InfrastructureMonitoring.csproj"),
    "event-management": (HERE.parent / "tests" / "fixtures" / "blazor", "src/Event.Web/Event.Web.csproj"),
}


def build(name, output, render=False):
    """[(file, QA result)]. The application is copied first, because a run belongs to one repository."""
    source, project = SAMPLES[name]
    results = []
    with tempfile.TemporaryDirectory() as temp:
        repository = Path(temp).resolve() / "repo"
        shutil.copytree(source, repository, ignore=shutil.ignore_patterns("bin", "obj"))
        # Without Git the folder of the project would be the root, and its sibling projects would be out of reach.
        tools.git(repository, "init", "-q")
        workdir, state = tools.start(repository / project)
        try:
            inspect_project.inventory(workdir)
            shutil.copytree(HERE / "analysis" / name, workdir / "analysis", dirs_exist_ok=True, ignore=shutil.ignore_patterns("screenshots"))
            if (HERE / "analysis" / name / "screenshots").is_dir():
                shutil.copytree(HERE / "analysis" / name / "screenshots", workdir / "screenshots")
            for kind in state["outputs"]:
                document = build_docx.build(workdir, kind)
                result = qa_docx.qa(workdir, render, kind)
                target = output / name
                target.mkdir(parents=True, exist_ok=True)
                shutil.copy2(document, target)
                pages = workdir / tools.typed("render", kind).replace(".", "-")
                if pages.is_dir():
                    shutil.copytree(pages, target / document.stem, dirs_exist_ok=True)
                results.append((target / document.name, result))
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=HERE.parent / "output")
    parser.add_argument("--render", action="store_true")
    args = parser.parse_args()
    failed = False
    for name in SAMPLES:
        for path, result in build(name, args.output.resolve(), args.render):
            print(f"{path}: {result['verdict']}")
            for check in result["checks"]:
                for issue in check["issues"]:
                    print(f"  {issue['severity']}  {check['check']}: {issue['text']}")
            failed = failed or result["verdict"] == "NOT READY"
    return 1 if failed else 0


if __name__ == "__main__":
    tools.run_main(main)
