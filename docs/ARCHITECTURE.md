# Architecture

GuideDOCX is a skill: instructions for an AI agent, plus Python scripts for everything that must be exact. The agent reads code, decides, and writes text. The scripts list, compare, build, and measure. A script never judges whether a sentence is good, and the agent never decides whether a check passed.

```text
request
  |
  v
SKILL.md ---------- the agent follows it and reads references/*.md per step
  |
  v
guidedocx_tools.py start      guidedocx.yaml + request -> work directory, state.json
inspect_project.py            source files -> repository-inventory.json
  |
  v
agent writes                  documentation-evidence.json, role-permission-matrix.json,
                              deployment-evidence.json, screenshots.json, documentation-outline*.json
check_analysis.py             compares them with the source files and with each other
  |
  v
build_docx.py                 outline + templates -> .docx, only when every check passes
qa_docx.py                    .docx -> checks, PDF, page images, verdict
agent looks at every page     visual-review*.json
  |
  v
guidedocx_tools.py verify     repository unchanged except for the documents
guidedocx_tools.py cleanup    deletes the work directory, keeps analysis/
```

## From request to work directory

The agent maps the request to document types with the table in `SKILL.md`. `start` reads `guidedocx.yaml` through `guidedocx_config.py`, which knows every setting, its default, and its check. `output_files` applies the precedence: request, file, default. The result is `state.json` with the settings, the target of each document, a size and time of every file, and the Git state. The work directory is a new temporary folder outside the repository.

## Scanning

`inspect_project.py` selects the folders that belong to the chosen project (references between projects, not the whole monorepo) and runs regular expressions and a small markup reader over each file. It never compiles or imports. The result says where to read; it does not prove that something is absent. `scan-cache.json` keeps the result per file hash, so that `--previous` can list changed files.

## Evidence

The agent writes features with sources, labels, messages, and permissions. `check_evidence` opens each cited file and compares lines, symbols, labels, and messages. `VERIFIED` needs something observed at runtime. `check_roles` keeps menu, page, operation, and data access apart and refuses a menu rule as proof of an operation.

A deployment guide has no user interface to cite. `deployment-evidence.json` lists the commands, ports, and setting names with the file that holds them, or `supplied_by` for facts from the project owner.

## Outline

There is one outline per document. The agent chooses the chapters from the features; the chapter types, their usual order, and the required ones come from `templates/document-types`. `check_outline` handles the user and admin guide, `check_deployment_outline` the deployment guide, `check_document` what they share, and `check_consistency` compares the documents of one run.

What the checks can guarantee: a bold label, a quoted message, a command, or a port exists in the evidence. What they cannot: that a purpose or step describes the code fairly. This part rests on the instructions and on review.

## Screenshots

`screenshots.json` connects an image to a feature by `feature_id`, and the outline names it by `id`. `check_screenshot` checks the file, the size, the final address, the saved page text, secrets, and duplicates, and stores a hash. `build_docx.py` refuses an image that changed since then. A screen without an image is an entry with a `placeholder`.

## Document

`build_docx.py` turns the outline into Word with `python-docx`. The layout (fonts, spacing, tables, header, footer) is code and the same for all documents. A theme is four colors in `templates/themes`. The titles in the page header come from the document type.

`qa_docx.py` opens the file again and checks it independently of the builder, then converts it with Word or LibreOffice and measures the pages with PyMuPDF. `READY` needs a review of every page for exactly this file. Without a renderer the best verdict is `NEEDS MANUAL INSPECTION`.

## Files between the steps

All of them are JSON with `schema_version: 1` in `<workdir>/analysis`. The formats are described where the agent needs them: `evidence-policy.md`, `role-permission-analysis.md`, `screenshot-verification.md`, and `document-types.md`. `check_analysis.py` is the only code that validates them. There are no separate JSON Schema files, because they could not express the checks against the source.

| Module | Used by others | Imports |
|---|---|---|
| `guidedocx_config.py` | `ToolError`, `THEMES`, `DOCUMENT_TYPES`, `find_theme`, `load_config` | standard library |
| `guidedocx_tools.py` | sessions, Git, versions: `load_state`, `select`, `typed`, `sha256` | config |
| `inspect_project.py` | `inventory`, `write_json`, `route_pattern` | tools |
| `check_analysis.py` | `run`, `load`, file names | config, tools, inspect |
| `build_docx.py` | `build`, page measures | checks, config, tools, `python-docx` |
| `qa_docx.py` | `qa` | all of the above |

Exit codes: 0 good, 1 a check failed, 2 a person has to decide or look, 3 the command could not run.

## New frameworks

The steps are in [CONTRIBUTING.md](../CONTRIBUTING.md#add-a-framework). Only the scanner and the version detection know frameworks. Checks, builder, and QA work on the JSON files and need no change.
