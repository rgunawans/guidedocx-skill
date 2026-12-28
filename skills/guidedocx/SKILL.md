---
name: guidedocx
description: "Generate evidence-based software documentation in Microsoft Word format from a repository or codebase: an end-user guide (USER_GUIDE.docx), an administrator guide (ADMIN_GUIDE.docx), or a deployment guide (DEPLOYMENT_GUIDE.docx). Use when the user asks to create a user guide, user manual, end-user handbook, admin guide, deployment or installation guide, or .docx documentation from a repository, codebase, or project folder."
license: MIT
compatibility: "Python 3.9+ and python-docx. Git for repositories under Git. Optional: Microsoft Word or LibreOffice, PyMuPDF or pdftoppm, Pillow."
metadata:
  version: "1.0.0-beta.1"
---

# GuideDOCX

Analyze a software repository and generate styled Microsoft Word documentation in which every statement has a source: free from AI writing fluff ("anti-slop") and unverified claims.

## When to Use

- The user asks for a user guide, administrator guide, or deployment guide of an application, from its codebase or repository.
- The user wants that documentation as a styled `.docx` file.

Do not use it for API references, code comments, README files, or documents that are not about an application in a repository.

| Request | `--type` in Step 1 |
|---|---|
| "Generate a user guide", "user manual" | `user` |
| "Create an administrator guide" | `admin` |
| "How do we deploy this", "installation guide for the server" | `deployment` |
| "User guide, admin guide, and deployment guide", "all documents" | `all` |
| No document named: "document this application" | leave it out: the project configuration decides, otherwise `user` |

Generate only what was asked for. Offer another type in the final summary at most, never create it on your own.

## Workflow

### Step 1: Resolve Parameters & Open a Safe Work Session (Mandatory)

Read `references/safety-policy.md` before anything else. It is mandatory for every step below. `SCRIPTS` means the `scripts` folder of this skill, `TOOLS` means `SCRIPTS/guidedocx_tools.py` (Python 3.9+; the document steps need `python-docx`).

Resolve the parameters without asking when a default applies:

| Parameter | Default behavior |
|---|---|
| Target project | Run `python TOOLS projects <root>`. One result: use it. Several results: list them and ask which one (or which combination) to document. None: inspect the folder, and ask only if the target is still unclear. No repository or workspace at all: ask for it. |
| Document language | The language of the user's request. If that is unclear, the main UI language of the application. |
| Document type | See the table above |
| Color theme | **Corporate Cobalt**. Use another theme from `references/docx-style-spec.md` or a custom hex color only when the user names it. |
| Output filename | `USER_GUIDE.docx`, `ADMIN_GUIDE.docx`, `DEPLOYMENT_GUIDE.docx` in the selected project's root folder |
| Application Version | Detected in Step 2 |
| Document Revision | `1.0` for a new guide; see `references/docx-style-spec.md` section 5 for updates |

Never ask about theme, language, or filename. State the values used in the final summary.

A project can have a `guidedocx.yaml` with its own defaults (`references/configuration-guide.md`). An explicit request of the user wins over that file, the file wins over the table above, and the safety policy wins over everything. The file never approves a command, a database, or a login.

Then run `python TOOLS start <project>`, with the `--type` from the table above (repeat it for several) and `--output <name>.docx` for a custom filename. Keep the work directory it prints for the rest of the run, and follow the settings it lists. If it reports an invalid `guidedocx.yaml`, show the user the problems and stop; do not correct their file and do not go on with the defaults unless they say so.

For anything other than a single user guide, read `references/document-types.md` now.

### Step 2: Codebase Extraction, Versioning & Anti-Hallucination Rules

Run `python SCRIPTS/inspect_project.py <workdir>` first. It writes `<workdir>/analysis/repository-inventory.json` with the projects, pages, menu, labels, validation, and access rules, each with file and line. Read `references/project-detection.md` for what it covers and what it can miss. Use the inventory to decide what to read; it does not replace reading.

Inspect UI views, forms, components, controllers/services, authorization rules, and configuration files thoroughly while enforcing strict grounding and concise technical writing:

- **Application Version**: Run `python TOOLS version <project>` and use its value unchanged. It reads the manifest of the project's own framework, then a version tag on the current commit. If it prints a `Note` about a value that is not literal, resolve it from the file it names and cite that file in `document.version_source` of the outline. Without a declared version, write `Not declared in source repository` exactly, in every document language. Never invent a version or take it from a framework, SDK, runtime, or dependency.
- **Exact UI Labels**: Use the exact menu names, button labels, tab titles, input field labels, and validation messages found in the UI source code—even when writing narrative prose in another language, keep UI labels verbatim (or show `Exact UI Label (Translated Hint)` if helpful). Never invent UI elements.
- **End-User Language** (user and admin guides): Write in direct operational language, using the document language from Step 1 consistently. Exclude code snippets, internal class names, SQL table names, and backend architecture jargon unless they explicitly appear on the user interface.
- **Strict Anti-Slop Writing Rules**:
  - **Ban AI Filler & Marketing Fluff**: Never use empty corporate superlatives or generic AI phrases in any language (such as *"seamlessly"*, *"empower"*, *"streamline"*, *"robust"*, *"cutting-edge"*, *"intuitive"*, *"delve into"*, *"secara mulus"*, *"memberdayakan"*, *"solusi canggih"*, or *"di era digital yang serba cepat"*).
  - **Action-First Sentences**: Start every instruction with a concrete imperative verb (*Click / Klik*, *Select / Pilih*, *Enter / Masukkan*, *Verify / Periksa*, *Download / Unduh*) and state exact screen outcomes instead of abstract benefits.
  - **Zero Redundant Transitions**: Do not write filler paragraphs summarizing what a section is about to say or repeating what was just said. Jump straight to the steps, tables, or facts.
  - **Concrete Specifics Over Vagueness**: Replace vague advice (*"configure the appropriate settings"*) with exact field names and values extracted from the codebase.
- **Flag Missing Context**: If a workflow depends on external configuration or incomplete code, mark it explicitly as `[NEEDS TEAM VERIFICATION]`.
- **Detect App Type & Login Requirement** (feeds Step 4): note the application type and the entry point that launches it; `references/screenshot-capture.md` lists the signals.

  Detect login: search for login pages/forms, `[Authorize]`, Identity/JWT/cookie auth, `AuthenticationStateProvider`, SSO/OIDC config (`AddOpenIdConnect`, `AzureAd`), seeded users (`HasData`, seeders, fixtures), and the data source (`python TOOLS scan <root>` lists hosts and setting names without printing secrets).

### Step 3: Evidence & Roles

Read `references/evidence-policy.md`, and `references/role-permission-analysis.md` when the application has sign-in or roles. Write these files in `<workdir>/analysis`:

1. `documentation-evidence.json`: every feature with its sources, labels, messages, and status (`VERIFIED`, `STATICALLY_IDENTIFIED`, `NEEDS_TEAM_VERIFICATION`). It decides which screens Step 4 captures; add what you observe there afterwards.
2. `role-permission-matrix.json`, when roles exist: menu visibility, page access, operations, and data access as four separate questions.

For a deployment guide, write `deployment-evidence.json` as well (`references/document-types.md`, section 3).

Run `python SCRIPTS/check_analysis.py evidence <workdir>` (and `roles`, `deployment`) and correct every `FAIL` in the content. A `WARN` about a page without a feature means: document it, or know why not.

### Step 4: Screenshot Capture & Visual Evidence Policy (Mandatory Visuals in Every Guide)

Every generated user guide and admin guide **MUST include visual evidence** (either real captured screenshots OR styled `[SCREENSHOT: ...]` callout boxes—never omit visual blocks from the document). A deployment guide needs none. Prefer live capture when it can be done safely and the user approves it; otherwise use placeholders and give the reason for each in the final summary.

#### 4.1 Safety Gate Before Launching Anything

With `screenshots.enabled: false` in the settings, skip this step and use placeholders. Otherwise follow `references/safety-policy.md` sections 2 to 4: scan the repository, choose the data source and login method in the listed priority order, then ask for approval in **one concise message**:

"To capture live screenshots I need to run code from this repository in an isolated copy.
- Commands: [exact install, build, and start commands]
- What they execute: [hooks, build targets, and scripts found, or 'nothing beyond the framework defaults']
- Data: [isolated capture database / fixtures], login: [seeded test user / test authentication in the copy / none]
- Limits: the copy protects your files, but the app still runs with your user permissions[, or: runs in a container].
May I run these, or should I use `[SCREENSHOT: ...]` placeholders instead?"

- If the user already approved these exact commands, do not ask again.
- After approval, run `python TOOLS copy <workdir>` and work only in `<workdir>/app`.
- If tables are empty, add clearly fake records (e.g., "Contoh Pelanggan", "Test Item 001") to the isolated data. Do not capture real customer data, emails, tokens, or secrets.

#### 4.2 Capture

Read `references/screenshot-capture.md` for the method per application type. Take one screenshot per documented screen (sign-in, dashboard, every core feature step) at a fixed viewport, name the files in order (`01-login.png`, `02-dashboard.png`, ...), and save them in `<workdir>/screenshots`, never inside the repository.

- Capture only the application window or viewport, never the full desktop.
- An Android emulator or iOS simulator needs its own confirmation from the user before you start it.
- When a capture is not possible, or the user chose placeholders, insert a `[SCREENSHOT: ...]` box that describes the exact screen. Real images and placeholders can be mixed.

#### 4.3 Capture Hygiene & Cleanup

- Follow `references/screenshot-verification.md` for every image: save the page text, look at the image, and record both. Only `VERIFIED` images can be embedded. Retry a rejected one once, then fall back to a placeholder for that screen.
- Never run destructive actions (delete, submit real payments, send emails) in the app just to get a screenshot; capture the confirmation dialog, then cancel.
- After capture, or after a failure: stop every process, container, and emulator listed in `<workdir>/resources.md`, and nothing else.

### Step 5: Document Outline

Write `<workdir>/analysis/documentation-outline.json` as described in `references/evidence-policy.md` section 3: the chapters and their text. An admin or deployment guide has an outline of its own, `documentation-outline.admin.json` or `documentation-outline.deployment.json`. Chapters follow the features that were found; there is no fixed list. Each feature has a purpose, the access it needs (if shown by the source), how to open it, numbered steps with **bold** labels, the application's own messages, and at least one screenshot or placeholder. An expected result is written only for a `VERIFIED` feature.

Run `python SCRIPTS/check_analysis.py all <workdir>` and correct every `FAIL` in the content.

Application Version and Document Revision are two separate values. Follow `references/docx-style-spec.md` section 5, also when you update an existing guide. Write headings, table headers, and callout titles in the document language. Never write test credentials into the document; describe sign-in with the field labels only (or `[credentials provided by your administrator]`).

### Step 6: Build, Check & Deliver

Read `references/docx-qa.md`.

1. Run `python SCRIPTS/build_docx.py <workdir>`. It applies `references/docx-style-spec.md` and writes every selected document into the work directory.
2. Run `python SCRIPTS/qa_docx.py <workdir>`, look at every page image, record the review, and correct and rebuild until the verdict of each document is `READY`. If no renderer is installed, the verdict is `NEEDS MANUAL INSPECTION`; say so in the summary.
3. `start` printed the target of each document. If a file with that name exists, copy it to `<name>.rev-<old revision>.docx` beside it (use the file date when no revision is recorded). Then copy the new document there. Never deliver a document with the verdict `NOT READY`.
4. Run `python TOOLS verify <workdir>`. On `OK`, run `python TOOLS cleanup <workdir>`; it keeps the `analysis` folder. On `FAIL`, report the listed files and keep the work directory.
5. Output a concise summary: parameters used, chapters, features by status and features left out, embedded screenshots, placeholders with the reason for each, commands that were run, data source and login method (if any), the QA verdict with every check that was not tested, files written, the `verify` result, and the path of the kept `analysis` folder.

## When Something Fails

| Situation | What to do |
|---|---|
| Several projects, or the target is unclear | Ask which one to document |
| `python-docx` is missing | Ask before installing it (safety policy, section 2); the analysis steps up to 3 work without it |
| No page was recognized by the scanner | Read the UI source files directly |
| The application cannot be run safely | Placeholders, with the reason in the summary |
| No renderer for the PDF check | Verdict `NEEDS MANUAL INSPECTION`; deliver with that statement |
| A check prints `FAIL` | Correct the content, never the check |
| `verify` prints `FAIL` | Report the files, change nothing, keep the work directory |
| Deployment information is missing | A section marked `[NEEDS TEAM VERIFICATION]`, never a guess |

## Gotchas

- Never proceed to Step 2 until one target project is resolved; ask only when `projects` finds several or the target is unclear.
- Never run, build, or install anything from the repository before the approval in Step 4.1, and never launch an app from the user's own working tree.
- Never write temporary files or code edits into the user's repository, and never use Git to undo something there.
- Never start an Android Emulator or iOS Simulator without explicit user confirmation.
- Never put passwords or tokens in chat output, logs, or the document.
- Never silently omit a screenshot or `[SCREENSHOT: ...]` callout box from a feature.
- Never call a feature `VERIFIED` because the code looks right, and never add a chapter, step, role, or result that has no evidence.
- Never read missing authorization rules as open access, or a visible menu as permission.
- Never report the visual inspection as passed without having looked at every page.
- Never use `full_page=True` on long scrolling web pages, as the resulting vertical image shrinks illegibly when fitted into a `.docx` page.
- Never pad chapters with generic AI prose; every paragraph must convey concrete UI behavior from the repository.
- Never write the Document Revision where the Application Version belongs, or the reverse.
- Never write a command, port, address, or setting into a deployment guide that is not in the evidence.
