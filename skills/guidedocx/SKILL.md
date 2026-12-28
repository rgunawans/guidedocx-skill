---
name: guidedocx
description: "Generate a structured, anti-hallucination, anti-slop End-User Guide (USER_GUIDE.docx) in Microsoft Word format from a software repository or codebase. Use when the user asks to create a user guide, user documentation, user manual, or .docx end-user handbook from a repository, codebase, or project folder."
---

# GuideDOCX - Repo End-User Guide Generator

Analyze a software repository or codebase and generate a crisp, professionally styled Microsoft Word User Guide (`USER_GUIDE.docx`) tailored for non-technical end-users, free from AI writing fluff ("anti-slop") and unverified claims.

## When to Use

- The user asks to generate a User Guide, User Manual, or End-User Documentation from a codebase or repository.
- The user wants documentation exported directly into a styled `.docx` file.

## Workflow

### Step 1: Resolve Parameters & Open a Safe Work Session (Mandatory)

Read `references/safety-policy.md` before anything else. It is mandatory for every step below. `SCRIPTS` means the `scripts` folder of this skill, `TOOLS` means `SCRIPTS/guidedocx_tools.py` (Python 3.9+; the document steps need `python-docx`).

Resolve the parameters without asking when a default applies:

| Parameter | Default behavior |
|---|---|
| Target project | Run `python TOOLS projects <root>`. One result: use it. Several results: list them and ask which one (or which combination) to document. None: inspect the folder, and ask only if the target is still unclear. No repository or workspace at all: ask for it. |
| Document language | The language of the user's request. If that is unclear, the main UI language of the application. |
| Color theme | **Corporate Cobalt**. Use another theme from `references/docx-style-spec.md` or a custom hex color only when the user names it. |
| Output filename | `USER_GUIDE.docx` in the selected project's root folder |
| Application Version | Detected in Step 2 |
| Document Revision | `1.0` for a new guide; see `references/docx-style-spec.md` section 5 for updates |

Never ask about theme, language, or filename. State the values used in the final summary.

Then run `python TOOLS start <project>` (add `--output <name>.docx` for a custom filename) and keep the work directory it prints for the rest of the run.

### Step 2: Codebase Extraction, Versioning & Anti-Hallucination Rules

Run `python SCRIPTS/inspect_project.py <workdir>` first. It writes `<workdir>/analysis/repository-inventory.json` with the projects, pages, menu, labels, validation, and access rules, each with file and line. Read `references/project-detection.md` for what it covers and what it can miss. Use the inventory to decide what to read; it does not replace reading.

Inspect UI views, forms, components, controllers/services, authorization rules, and configuration files thoroughly while enforcing strict grounding and concise technical writing:

- **Application Version**: Run `python TOOLS version <project>` and use its value unchanged. It reads the manifest of the project's own framework, then a version tag on the current commit. If it prints a `Note` about a value that is not literal, resolve it from the file it names and cite that file in `document.version_source` of the outline. Without a declared version, write `Not declared in source repository` exactly, in every document language. Never invent a version or take it from a framework, SDK, runtime, or dependency.
- **Exact UI Labels**: Use the exact menu names, button labels, tab titles, input field labels, and validation messages found in the UI source code—even when writing narrative prose in another language, keep UI labels verbatim (or show `Exact UI Label (Translated Hint)` if helpful). Never invent UI elements.
- **End-User Language**: Write in direct operational language, using the document language from Step 1 consistently. Exclude code snippets, internal class names, SQL table names, and backend architecture jargon unless they explicitly appear on the user interface.
- **Strict Anti-Slop Writing Rules**:
  - **Ban AI Filler & Marketing Fluff**: Never use empty corporate superlatives or generic AI phrases in any language (such as *"seamlessly"*, *"empower"*, *"streamline"*, *"robust"*, *"cutting-edge"*, *"intuitive"*, *"delve into"*, *"secara mulus"*, *"memberdayakan"*, *"solusi canggih"*, or *"di era digital yang serba cepat"*).
  - **Action-First Sentences**: Start every instruction with a concrete imperative verb (*Click / Klik*, *Select / Pilih*, *Enter / Masukkan*, *Verify / Periksa*, *Download / Unduh*) and state exact screen outcomes instead of abstract benefits.
  - **Zero Redundant Transitions**: Do not write filler paragraphs summarizing what a section is about to say or repeating what was just said. Jump straight to the steps, tables, or facts.
  - **Concrete Specifics Over Vagueness**: Replace vague advice (*"configure the appropriate settings"*) with exact field names and values extracted from the codebase.
- **Flag Missing Context**: If a workflow depends on external configuration or incomplete code, mark it explicitly as `[NEEDS TEAM VERIFICATION]`.
- **Detect App Type & Login Requirement** (feeds Step 4): Classify the project and note the entry point to launch it.

  Launch hints are reference only. Section 2 of the safety policy decides whether any of them may run.

  | Signal in repo | App type | Launch hint |
  |---|---|---|
  | `*.razor`, `Program.cs` with `AddRazorComponents`/`MapBlazorHub`, `wwwroot/` | Blazor Server / WebAssembly / Web App | `dotnet run` → URL from `Properties/launchSettings.json` |
  | `*.cshtml`, MVC/Razor Pages, `package.json` with a `dev`/`start` script, Django/Flask/Laravel/Rails | Web | project dev command → local URL |
  | `net*-windows*`, `.xaml` + `WPF`/`WinUI`/`UseWindowsForms` | Windows desktop (WPF, WinForms, WinUI) | `dotnet run` or built `.exe` |
  | MAUI (`UseMaui`, `Platforms/`) | MAUI | Prefer the `-windows` target; `-android`/`-ios`/`-maccatalyst` per mobile rules |
  | MAUI + `BlazorWebView` / `MauiProgram` with `AddMauiBlazorWebView` | Blazor Hybrid | Same as MAUI (Windows target first) |
  | `electron` / `tauri.conf.json` | Electron / Tauri | `npm run start` / `npm run tauri dev` |
  | `Avalonia`, Qt, JavaFX, Tkinter, PyQt | Other desktop | project run command |
  | `pubspec.yaml` | Flutter | `flutter run -d chrome` / `-d windows` (cheaper) before `-d <emulator>` |
  | `AndroidManifest.xml`, `android/` | Android | emulator rules in Step 4 |

  Detect login: search for login pages/forms, `[Authorize]`, Identity/JWT/cookie auth, `AuthenticationStateProvider`, SSO/OIDC config (`AddOpenIdConnect`, `AzureAd`), seeded users (`HasData`, seeders, fixtures), and the data source (`python TOOLS scan <root>` lists hosts and setting names without printing secrets).

### Step 3: Evidence & Roles

Read `references/evidence-policy.md`, and `references/role-permission-analysis.md` when the application has sign-in or roles. Write these files in `<workdir>/analysis`:

1. `documentation-evidence.json`: every feature with its sources, labels, messages, and status (`VERIFIED`, `STATICALLY_IDENTIFIED`, `NEEDS_TEAM_VERIFICATION`). It decides which screens Step 4 captures; add what you observe there afterwards.
2. `role-permission-matrix.json`, when roles exist: menu visibility, page access, operations, and data access as four separate questions.

Run `python SCRIPTS/check_analysis.py evidence <workdir>` (and `roles`) and correct every `FAIL` in the content. A `WARN` about a page without a feature means: document it, or know why not.

### Step 4: Screenshot Capture & Visual Evidence Policy (Mandatory Visuals in Every Guide)

Every generated `USER_GUIDE.docx` **MUST include visual evidence** (either real captured screenshots OR styled `[SCREENSHOT: ...]` callout boxes—never omit visual blocks from the document). Prefer live capture when it can be done safely and the user approves it; otherwise use placeholders and give the reason for each in the final summary.

#### 4.1 Safety Gate Before Launching Anything

Follow `references/safety-policy.md` sections 2 to 4: scan the repository, choose the data source and login method in the listed priority order, then ask for approval in **one concise message**:

"To capture live screenshots I need to run code from this repository in an isolated copy.
- Commands: [exact install, build, and start commands]
- What they execute: [hooks, build targets, and scripts found, or 'nothing beyond the framework defaults']
- Data: [isolated capture database / fixtures], login: [seeded test user / test authentication in the copy / none]
- Limits: the copy protects your files, but the app still runs with your user permissions[, or: runs in a container].
May I run these, or should I use `[SCREENSHOT: ...]` placeholders instead?"

- If the user already approved these exact commands, do not ask again.
- After approval, run `python TOOLS copy <workdir>` and work only in `<workdir>/app`.
- If tables are empty, add clearly fake records (e.g., "Contoh Pelanggan", "Test Item 001") to the isolated data. Do not capture real customer data, emails, tokens, or secrets.

#### 4.2 Capture by App Type

Use a fixed, repeatable window/viewport, take one screenshot per documented screen (Login, Dashboard, every Core Feature step), and name files in order (`01-login.png`, `02-dashboard.png`, ...). Save them in `<workdir>/screenshots`, never inside the repository.

- **Web, Blazor Server/WebAssembly/Web App, MVC/Razor Pages, SPA**:
  - Launch the approved command in the isolated copy, wait until the URL responds, then capture with the available browser tools or Playwright (if it is missing, installing it needs approval).
  - Fixed desktop viewport **`1280x800`** (or `1366x768`), **viewport-only** (`full_page=False`) by default. Use `full_page=True` only if total page height is under `1200px` (Login, compact forms).
  - For Blazor, wait for interactivity (`wait_for_selector` on a post-render element or `networkidle`) so the "Reconnecting"/loading overlay is not captured.
  - For modals, dialogs, or specific cards, crop to the container so labels stay legible.
  - Embed at a maximum width of **`6.3` inches**, preserving aspect ratio, with a `1 pt` `#CBD5E1` border.

- **Windows Desktop (WPF, WinForms, WinUI, MAUI Windows, Blazor Hybrid on Windows, Avalonia, Qt, JavaFX)**:
  - Prefer the **Windows target** for MAUI/Flutter apps because it needs no emulator.
  - Build and launch the approved command in the isolated copy (`dotnet run -f net*-windows10.0.19041.0`, built `.exe`, etc.), then capture **only the app window**, not the whole desktop:
    1. **Preferred (scripted, repeatable)**: Python with `pywinauto` (find window by title/process, `set_focus`, `capture_as_image()`), or `pygetwindow` + `PIL.ImageGrab.grab(bbox=...)`. If they are missing, installing them needs approval. Use UI Automation (`pywinauto` `backend="uia"`) to click menus/buttons and fill fields by their exact labels.
    2. **Alternative**: the computer-use tools (`request_access` for the app, then `screenshot`, `left_click`, `type`) when scripting cannot reach the controls.
  - Set a consistent window size (e.g., `1280x800`), 100% display scaling if possible, and wait for the first render before capturing.
  - Embed at a maximum width of **`6.3` inches** with a `1 pt` `#CBD5E1` border.
  - If the app talks to physical hardware (printers, scanners, serial ports), name it in the approval message. If it depends on an external production service that cannot be replaced, use placeholders.

- **Electron / Tauri**: Launch the approved dev command in the isolated copy. For Electron, Playwright's `_electron.launch()` can screenshot the window directly; otherwise use the Windows Desktop method above.

- **macOS / Linux Desktop**: Use `screencapture -l <windowid>` (macOS) or `import -window <id>` / `gnome-screenshot -w` (Linux) when the host OS matches; otherwise use placeholders.

- **Mobile / Android Applications (Mandatory Emulator Confirmation)**:
  - When the codebase is a mobile project (`.NET MAUI` / `net*-android`, `AndroidManifest.xml`, `pubspec.yaml`, `android/`), first check for an active device or emulator (`adb devices`).
  - If none is running, **DO NOT launch an Android Emulator automatically** (heavy RAM/CPU, may need an active backend API or physical peripherals). **STOP and ask the user**:
    "This project is detected as a mobile/Android application. Would you like me to start an Android Emulator to capture live screenshots (requires additional RAM/CPU and an active backend API), capture the Windows/desktop/Web target instead if the project has one, or proceed using `[SCREENSHOT: ...]` placeholders?"
  - If approved, capture portrait screenshots (`adb exec-out screencap -p`) and drive the UI with `adb shell input tap/text` or `uiautomator dump` to find elements by their labels. Embed at **`2.5` to `2.8` inches** wide (optionally side-by-side in a borderless 2-column table) with a `1 pt` `#CBD5E1` border.
  - **iOS Simulator** (macOS only): `xcrun simctl io booted screenshot <file>`; same confirmation rule as the Android emulator.

- **Mandatory Placeholder Callout Boxes (When Live Capture Is Not Possible)**:
  - Whenever capture fails or is not possible (no approval, no safe data source, build errors, missing runtime secrets or backend, external SSO, physical hardware, no capture tool, or the user chose placeholders), **you MUST still insert a styled left-bordered `[SCREENSHOT: ...]` callout box** at every major screen step (Login, Dashboard, and each Core Feature workflow) describing the exact screen to capture manually. Never silently skip screenshot blocks.
  - Mixing is allowed: embed real captures where they succeeded and use placeholders for the rest.

#### 4.3 Capture Hygiene & Cleanup

- Follow `references/screenshot-verification.md` for every image: save the page text, look at the image, and record both. Only `VERIFIED` images can be embedded. Retry a rejected one once, then fall back to a placeholder for that screen.
- Never run destructive actions (delete, submit real payments, send emails) in the app just to get a screenshot; capture the confirmation dialog, then cancel.
- After capture, or after a failure: stop every process, container, and emulator listed in `<workdir>/resources.md`, and nothing else.

### Step 5: Document Outline

Write `<workdir>/analysis/documentation-outline.json` as described in `references/evidence-policy.md` section 3: the chapters and their text. Chapters follow the features that were found; there is no fixed list. Each feature has a purpose, the access it needs (if shown by the source), how to open it, numbered steps with **bold** labels, the application's own messages, and at least one screenshot or placeholder. An expected result is written only for a `VERIFIED` feature.

Run `python SCRIPTS/check_analysis.py all <workdir>` and correct every `FAIL` in the content.

Application Version and Document Revision are two separate values. Follow `references/docx-style-spec.md` section 5, also when you update an existing guide. Write headings, table headers, and callout titles in the document language. Never write test credentials into the document; describe sign-in with the field labels only (or `[credentials provided by your administrator]`).

### Step 6: Build, Check & Deliver

Read `references/docx-qa.md`.

1. Run `python SCRIPTS/build_docx.py <workdir>`. It applies `references/docx-style-spec.md` and writes the document into the work directory.
2. Run `python SCRIPTS/qa_docx.py <workdir>`, look at every page image, record the review, and correct and rebuild until the verdict is `READY`. If no renderer is installed, the verdict is `NEEDS MANUAL INSPECTION`; say so in the summary.
3. If the project already has a file with the output name, copy it to `<name>.rev-<old revision>.docx` beside it (use the file date when no revision is recorded). Then copy the new document into the selected project root. Never deliver a document with the verdict `NOT READY`.
4. Run `python TOOLS verify <workdir>`. On `OK`, run `python TOOLS cleanup <workdir>`; it keeps the `analysis` folder. On `FAIL`, report the listed files and keep the work directory.
5. Output a concise summary: parameters used, chapters, features by status and features left out, embedded screenshots, placeholders with the reason for each, commands that were run, data source and login method (if any), the QA verdict with every check that was not tested, files written, the `verify` result, and the path of the kept `analysis` folder.

## Gotchas

- Never proceed to Step 2 until one target project is resolved; ask only when `projects` finds several or the target is unclear.
- Never run, build, or install anything from the repository before the approval in Step 4.1, and never launch an app from the user's own working tree.
- Never write temporary files or code edits into the user's repository, and never use Git to undo something there.
- Never start an Android Emulator or iOS Simulator without explicit user confirmation.
- Never put passwords or tokens in chat output, logs, or the document.
- Never capture the full desktop when a single app window is the target; crop to the app window.
- Never silently omit a screenshot or `[SCREENSHOT: ...]` callout box from a feature.
- Never call a feature `VERIFIED` because the code looks right, and never add a chapter, step, role, or result that has no evidence.
- Never read missing authorization rules as open access, or a visible menu as permission.
- Never report the visual inspection as passed without having looked at every page.
- Never use `full_page=True` on long scrolling web pages, as the resulting vertical image shrinks illegibly when fitted into a `.docx` page.
- Never pad chapters with generic AI prose; every paragraph must convey concrete UI behavior from the repository.
- Never write the Document Revision where the Application Version belongs, or the reverse.
- If `python-docx` is not installed, ask before installing it (safety policy, section 2).
