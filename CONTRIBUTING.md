# Contributing

Bug reports and compatibility reports help as much as code. Please use the [issue forms](https://github.com/rgunawans/guidedocx-skill/issues/new/choose), and open an issue before you start a larger change.

## Set up

You need Git and Python 3.9 or newer.

```bash
git clone https://github.com/rgunawans/guidedocx-skill
cd guidedocx-skill
python -m pip install -r requirements-dev.txt
python -m unittest discover tests
```

The complete run takes one to two minutes. Tests that need Microsoft Word or LibreOffice are skipped when neither is installed. [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) shows how to run parts of the suite and how to try your change in an agent.

## Where things are

| Folder | Content |
|---|---|
| `skills/guidedocx/SKILL.md` | the workflow the agent follows; keep it short |
| `skills/guidedocx/references/` | details the agent reads when a step needs them |
| `skills/guidedocx/scripts/` | scanner, checks, builder, and QA |
| `skills/guidedocx/templates/` | themes and document types |
| `skills/guidedocx/agents/` | metadata for Codex |
| `examples/` | sample application, analysis files, and generated documents |
| `tests/` | tests and synthetic fixture projects |
| `docs/` | documentation for developers |

Only `skills/guidedocx` is installed for users.

## Add a framework

1. Add a small synthetic project to `tests/fixtures/<framework>` with a page, a menu, a form, validation, and an access rule.
2. Write a test in `tests/test_phase2.py` that states what the scanner must find, and what it must not claim.
3. Extend `scripts/inspect_project.py`: `technology` recognizes the framework, the pattern tables find routes, labels, and rules. If the framework has a manifest of its own, extend `other_app` and `version_candidates` in `scripts/guidedocx_tools.py`.
4. Update the tables in `references/project-detection.md` and in the README. A framework is "automated test" only when step 2 exists.

## Add a theme

1. Add `skills/guidedocx/templates/themes/<id>.json` with `name`, `primary`, `accent`, `tint`, and `zebra` (six hex digits without `#`). The file name is the name in lower case, with `-` for spaces and `and` for `&`. White text must be readable on `primary`.
2. Add it to the table in `references/docx-style-spec.md`, to `references/configuration-guide.md`, and to the list of names in `tests/test_phase3.py`. The tests build every document type with it.

A theme holds colors only. Fonts, spacing, and page layout are the same for all themes and live in `scripts/build_docx.py`.

## Add or change a document type

A type is `skills/guidedocx/templates/document-types/<type>-guide.json`: file name, titles, page header, reader, tone, and its chapters with their order. The titles need English and Indonesian. A new type also needs evidence rules in `scripts/check_analysis.py`, a section in `references/document-types.md`, a row in the table of `SKILL.md`, and a sample in `examples/analysis`.

## Conventions

- Python 3.9 syntax, standard library plus `python-docx`. Please discuss a new dependency first.
- Scripts never write to the documented repository, never run its code, and never print a secret.
- An error message says what is wrong and where. Expected problems are a `ToolError`, not a traceback.
- Fix a rule in one place. A fact is in `SKILL.md` or in a reference file, not in both.
- Comments explain why, not what.
- Use invented data only: `example.test` addresses, `192.0.2.x`, no real names, customers, or logs.

## Pull requests

- One topic per pull request, with a test that fails without your change.
- Add a line under `Unreleased` in [CHANGELOG.md](CHANGELOG.md) when users notice the change.
- State what you tested and what you did not. "Not tested on macOS" is a good answer.
- Changes to the safety policy, to the evidence checks, or to code that handles paths and secrets get a closer review. Explain what could go wrong.

By contributing you agree to the [code of conduct](CODE_OF_CONDUCT.md) and to the [MIT license](LICENSE).
