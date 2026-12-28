# DOCX Quality Assurance

A document that was generated is not yet a document that can be delivered.

1. `python SCRIPTS/build_docx.py <workdir>` writes the document into the work directory.
2. `python SCRIPTS/qa_docx.py <workdir>` checks the file, converts it to PDF, renders the pages to `<workdir>/render`, and writes `analysis/qa-report.json`.
3. Open **every** page image and look for clipped or overlapping text, tables that run off the page, bad page breaks, headings without their text, unreadable or distorted screenshots, wrong headers or footers, uneven spacing, and large empty areas.
4. Record the result for each page in `analysis/visual-review.json`, which step 2 prepared: `"result": "OK"`, or `"ISSUES"` with `"issues": [{ "severity": "HIGH", "text": "..." }]`.
5. Correct the outline or the screenshots, then repeat from step 1. A changed document needs a new review.

With several documents, each has its own files: `render-admin`, `visual-review.admin.json`, `qa-report.admin.json`, and the same with `deployment`. Use `--type admin` in steps 1 and 2 to work on one of them.

| Severity | Meaning |
|---|---|
| CRITICAL | the document cannot be opened or is corrupt |
| HIGH | clipped text, missing chapter, table or image outside the page, broken screenshot, wrong version or revision |
| MEDIUM | inconsistent formatting, words cut in two, a heading at the end of a page |
| LOW | minor visual differences |

| Verdict | Exit code | Meaning |
|---|---|---|
| `READY` | 0 | no critical or high issue, and every page was reviewed |
| `NOT READY` | 1 | a critical or high issue remains |
| `NEEDS MANUAL INSPECTION` | 2 | nothing serious was found, but the pages were not reviewed |

With `quality.require_pdf_rendering: true` in the project configuration, a missing PDF makes the verdict `NOT READY`.

Conversion uses Microsoft Word on Windows, or LibreOffice. Page images use PyMuPDF or `pdftoppm`. The script uses what is installed and reports the rest as `NOT TESTED`; ask before you install anything (`safety-policy.md`, section 2). Without a renderer the verdict stays `NEEDS MANUAL INSPECTION`: deliver the document only with that statement, and ask the user to look through it. Never write that the visual inspection passed because a PDF was created.

Links are checked for form only; no address is requested. The DOCX is the deliverable. The PDF and page images are working files and are deleted by `cleanup`.
