# GuideDOCX (`guidedocx-skill`)

An AI Agent Skill that analyzes a software repository or codebase and generates a crisp, anti-hallucination, anti-slop **End-User Guide (`USER_GUIDE.docx`)** in Microsoft Word format using `python-docx`.

## Features

- **Sensible Defaults**: Selects the project automatically when there is only one, writes in the language of your request, and uses the Corporate Cobalt theme. It asks only when several projects are found or the target is unclear.
- **Anti-Hallucination & Anti-Slop Grounding**: Extracts exact UI labels, button names, and validation messages from the source code while banning generic AI filler prose.
- **Repository Scanner**: Lists the projects, pages, routes, menus, forms, labels, validation, and access rules of the selected application, without running it. In a monorepo it separates the application from its libraries, tests, and other applications.
- **Evidence for Every Claim**: Each feature is marked as verified at runtime, identified in the source, or in need of confirmation by your team. No document is built while a label, message, route, or role has no source.
- **Chapters That Match the Application**: The structure follows the features that were found. There is no import, approval, or report chapter unless the application has one.
- **Role Analysis**: Keeps menu visibility, page access, operations, and data access apart, and shows what could not be confirmed.
- **Smart Visual Capture**:
  - **Checked Images**: Rejects damaged, blank, duplicate, or wrong screens, error pages, and visible secrets.
  - **Web UI**: Captures desktop viewport screenshots (`1280x800`, `full_page=False`) constrained to `6.3 inches` wide with subtle borders.
  - **Mobile / Android**: Checks `adb devices` first and **always asks confirmation** before launching an Android Emulator.
  - **Safe Fallback**: Inserts styled `[SCREENSHOT: ...]` callout boxes when live capture is unavailable, unsafe, or declined.
- **Separate Versions**: Shows the **Application Version** declared by the repository (or `Not declared in source repository`) apart from the **Document Revision**, which starts at `1.0`.
- **Document QA**: Checks the finished file, renders it to pages, and calls it ready only after every page was looked at.
- **5 Curated Word Themes**: Includes **Corporate Cobalt** (default), **Slate & Steel**, **Emerald Operations**, **Deep Teal & Cyan**, and **Amber & Charcoal**.

## Safety

- **Your Git changes**: GuideDOCX writes only the guide to your repository, plus a `.rev-<revision>` copy when it replaces an existing guide. Everything temporary lives in a separate work directory. It records your files and Git state at the start, compares them at the end, and reports differences without reverting anything.
- **Running your code**: Reading source is always allowed. Installing, building, or starting the app happens only after a static scan and your explicit approval of the exact commands, in an isolated copy. The copy protects your files, but the app still runs with your user permissions unless a container or VM is used.
- **Databases**: Screenshots use a disposable database first, then fixtures. An existing development database is used only with your approval, a confirmed non-production target, and a backup. Production is never touched.
- **Apps with login**: GuideDOCX uses a seeded test user or test authentication inside the isolated copy, or a non-production test account you supply. It never resets a password or adds a login bypass to your code.
- **No safe way to run the app**: The guide gets `[SCREENSHOT: ...]` boxes that describe the screen to capture, and the final summary gives the reason for each.

The full rules are in [`safety-policy.md`](skills/guidedocx/references/safety-policy.md).

## Requirements

Python 3.9+ and `python-docx`. Git is needed for repositories under Git.

Optional, used when present and never installed without asking: Microsoft Word (Windows) or LibreOffice to convert the guide to PDF, PyMuPDF or `pdftoppm` to render its pages, and Pillow to detect blank screenshots. Without them the QA report says `NOT TESTED` and asks for a manual look.

After a run, the evidence matrix, role matrix, and QA report stay in the `analysis` folder of the work directory, outside your repository. That is a temporary folder: copy it if you want to keep it.

## Installation

### Option 1: Using `npx skills`
```bash
npx skills add rgunawans/guidedocx-skill
```

## Tests

```bash
python -m unittest discover tests
```
