# Development

## Tests

```bash
python -m unittest discover tests
```

| File | Covers |
|---|---|
| `tests/test_guidedocx_tools.py` | Git safety, work sessions, version and project detection, instructions |
| `tests/test_phase2.py` | scanner, evidence, roles, screenshots, layout, QA, rendering |
| `tests/test_phase3.py` | configuration, document types, themes, samples |
| `tests/test_repository.py` | metadata, links, documentation, version numbers |

A part of the suite, from the folder `tests`:

```bash
python -m unittest test_phase3.Configuration
```

`test_rendering` needs Word or LibreOffice, and PyMuPDF. Without Pillow, blank images are not detected and the checks say so. `test_same_result_as_a_full_yaml_parser` runs only when PyYAML happens to be installed; it is not a dependency.

## Try a change in an agent

Install your working copy into another project, never over the copy you use every day:

```bash
npx skills add /path/to/guidedocx-skill -a claude-code -y --copy
```

Then ask for a guide of that project. `examples/sample-projects/infrastructure-monitoring` is a good target: copy it to a new folder first, because a run belongs to one Git repository.

## Look at the documents

```bash
python examples/build_samples.py --render
```

builds the four samples into `output/` with their page images. Look at them after every change to `build_docx.py` or a template: the checks do not see everything. When the result changed on purpose, copy the PDFs and the page images to `examples/generated-documents` and `examples/screenshots`.

## Debug a run

Everything the agent did is in the work directory that `start` printed: `state.json`, `analysis/`, `screenshots/`, and `render/`. Each script can be run again on it. `check_analysis.py all <workdir>` prints every problem with its place.
