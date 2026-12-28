# GuideDOCX

GuideDOCX is an AI-powered software documentation skill that analyzes application repositories and generates evidence-based documentation in Microsoft Word format.

You ask your AI agent for a guide. The agent reads the source code, collects a source for every statement, and writes a Word document that your users, administrators, or operations team can read.

> **Status: beta** (`1.0.0-beta.1`). See what was tested under [Compatibility](#compatibility) and what it cannot do under [Limitations](#limitations).

| Cover and contents | Feature with screenshot | Deployment guide |
|---|---|---|
| ![Cover page with document control, revision history and contents](examples/screenshots/cover-page.png) | ![Feature instruction with steps, expected result and screenshot](examples/screenshots/feature-documentation.png) | ![Deployment guide with settings, commands and marked gaps](examples/screenshots/deployment-guide.png) |

More pages and complete PDFs are in the [sample gallery](examples/README.md).

## What You Get

| Document | For | Content |
|---|---|---|
| `USER_GUIDE.docx` | people who use the application | sign-in, features step by step, messages and what to do about them |
| `ADMIN_GUIDE.docx` | administrators | accounts, roles, settings: only functions that are limited to administrators |
| `DEPLOYMENT_GUIDE.docx` | developers and operations | prerequisites, settings, commands, backup, rollback: only what the repository or you can confirm |

- **A source for every statement.** Labels, messages, routes, and roles are compared with the source code. No document is built while one of them has no source. What cannot be confirmed is marked `[NEEDS TEAM VERIFICATION]`.
- **Chapters that match the application.** There is no import, approval, or report chapter unless the application has one.
- **Real screenshots when it is safe, clear placeholders when it is not.** Damaged, blank, or wrong screens, and screens with visible secrets, are rejected.
- **Checked documents.** Structure, tables, images, versions, and page numbers are checked, then every rendered page is looked at.
- **Any language.** Fixed labels exist in English and Indonesian; the agent translates them for other languages. Labels of your application stay as they are.
- **Five Word themes**: Corporate Cobalt (default), Slate & Steel, Emerald Operations, Deep Teal & Cyan, Amber & Charcoal, or a color of your own.

## How It Works

1. **Scan.** Lists pages, menus, labels, messages, and access rules of the application, without running it.
2. **Evidence.** Records the source file and line of every feature, message, and role.
3. **Screenshots.** Asks before it runs anything. If you decline, the guide gets `[SCREENSHOT: ...]` boxes that say what to capture.
4. **Write and check.** Builds the Word document only when every statement passes the checks, then looks at the rendered pages.
5. **Deliver.** Copies the document to your project and confirms that no other file changed.

The evidence, the role matrix, and the QA report stay in the `analysis` folder of a temporary work directory outside your repository. The final summary names it; copy it if you want to keep it.

## Requirements

- An AI agent that supports skills; see [Compatibility](#compatibility).
- Python 3.9 or newer, and `python-docx` 1.1.0 or newer: `python -m pip install python-docx`
- Git, for repositories under Git.
- Node.js, only for the installation command below.

Optional, used when present: Microsoft Word (Windows) or LibreOffice to make a PDF for the page check, PyMuPDF or `pdftoppm` to turn its pages into images, and Pillow to detect blank screenshots. Without them GuideDOCX still works; the report then says `NOT TESTED` and asks you to look through the document.

## Installation

Run this in the folder of the project you want to document:

```bash
npx skills add rgunawans/guidedocx-skill
```

Add `-g` to install it for all your projects, or `-a claude-code` to choose the agent. Without Node.js, copy the folder [`skills/guidedocx`](skills/guidedocx) into the skills folder of your agent, for example `.claude/skills/guidedocx` for Claude Code or `.agents/skills/guidedocx` for Codex.

**Verify.** `npx skills list` shows `guidedocx`. To test the scripts as well, run this with the path of your installation; it reads the project and changes nothing. It prints the applications it found; `ONE: use this project` means that GuideDOCX will not have to ask.

```bash
python .claude/skills/guidedocx/scripts/guidedocx_tools.py projects .
```

**Update.** `npx skills update guidedocx`, or copy the folder again.

**Uninstall.** `npx skills remove guidedocx`, or delete the folder. Your documents are not touched.

## Usage

Ask your agent in plain language:

```text
Generate a user guide for this application.
Create an administrator guide for this system.
Generate user guide, admin guide, and deployment guide.
Buatkan panduan pengguna untuk aplikasi ini.
Generate a user guide and use the Emerald Operations theme.
```

To name the skill yourself, start with `/guidedocx` in Claude Code or `$guidedocx` in Codex.

GuideDOCX writes in the language of your request and asks only when it has to: several applications in one repository, or permission to run your application for screenshots. The document is written to the folder of the project. An existing one is kept as `USER_GUIDE.rev-1.0.docx`.

## Configuration

Optional. Put a `guidedocx.yaml` in the project to keep your preferences:

```yaml
project:
  documentation_language: Bahasa Indonesia

documentation:
  include_admin_guide: true
  theme: emerald-operations
  output:
    directory: documentation
```

What you ask for in the request wins over the file. All settings, defaults, and error messages are in the [configuration guide](skills/guidedocx/references/configuration-guide.md).

## Supported Technologies

The scanner finds pages, menus, labels, validation, and access rules in these stacks. "Automated test" means that a small synthetic project of that kind is part of the test suite; the others are matched by patterns that have no test of their own.

| Technology | Status |
|---|---|
| ASP.NET Core Blazor, MVC, Razor Pages | automated test |
| React, Vue | automated test |
| Flutter | automated test |
| Windows Forms | automated test |
| WPF, .NET MAUI, Avalonia, Angular, Next.js, Nuxt, Svelte | patterns only |
| Python, Java, PHP web applications | patterns only: mainly routes, messages, and access rules |

For anything else, the agent reads the source without the help of the scanner.

## Compatibility

| Environment | Status | What was tested |
|---|---|---|
| Claude Code | Expected to work | installation into a clean project; the scripts were run from Claude Code. Loading this version through the skill menu: not tested |
| Codex | Expected to work | installation into `.agents/skills`; metadata follows the documented `agents/openai.yaml` format. Running it in Codex: not tested |
| Other agents that `npx skills` supports | Not tested | |
| Windows 11 | Tested | complete test suite, Microsoft Word rendering |
| Linux (Ubuntu, Python 3.14) | Tested | complete test suite; rendering with LibreOffice: not tested |
| macOS | Not tested | |
| Python 3.12, 3.14 | Tested | complete test suite |
| Python 3.11 with only `python-docx` 1.1.0 | Tested | complete test suite |
| Python 3.9 | Expected to work | syntax check only; part of the CI matrix |

Tested on 28 December 2026 with version 1.0.0-beta.1.

## Security Model

- **Reading is always allowed, running is not.** Installing, building, or starting your application needs your approval of the exact commands, and happens in a copy outside your repository. The copy protects your files; the application still runs with your user permissions unless a container is used.
- **Your work stays yours.** GuideDOCX writes only the selected documents and a copy of each one it replaces. It compares your files and Git state before and after, reports differences, and never reverts, commits, or pushes.
- **Emulators.** An Android emulator or iOS simulator starts only after you confirm it.
- **Databases.** Screenshots use disposable data first. An existing development database needs your approval and a backup. Production is never touched.
- **Sign-in.** Test users exist only in the copy. No password is reset, and no bypass is added to your code.
- **Configuration cannot grant permission.** `guidedocx.yaml` is treated as untrusted content of the repository.

The full rules are in the [safety policy](skills/guidedocx/references/safety-policy.md). To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Limitations

- The quality of a guide depends on the AI model. The checks prove that a label or command exists in the source, not that a description is a fair reading of it. Review the document before you publish it.
- The scanner matches patterns and does not compile. It can miss pages that are built in an unusual way.
- Permissions that are stored in a database cannot be read from the source and are shown as not confirmed.
- Screenshots need an application that can run without production services. Otherwise you get placeholders to fill in.
- The table of contents has links but no page numbers.

## Troubleshooting

| Problem | What to do |
|---|---|
| The agent does not use the skill | Run `npx skills list`, start a new session of the agent, and name the skill as shown under [Usage](#usage) |
| `python-docx is not installed` | `python -m pip install python-docx`, with the same Python that the agent uses |
| `guidedocx.yaml is not valid; nothing was started` | The message names each wrong setting. Correct it, or remove the file to use the defaults |
| Verdict `NEEDS MANUAL INSPECTION` | No page review was recorded, often because Word or LibreOffice is missing. Look through the document yourself |
| Many `[NEEDS TEAM VERIFICATION]` marks | The repository does not contain the answer. Tell the agent the facts and ask for an update |
| A page or menu is missing from the guide | Name it in your request, and send a [compatibility report](https://github.com/rgunawans/guidedocx-skill/issues/new/choose) |

## Contributing

Bug reports, compatibility reports, and pull requests are welcome: [CONTRIBUTING.md](CONTRIBUTING.md). How the parts work together is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md); changes are listed in the [changelog](CHANGELOG.md).

## License

[MIT](LICENSE)
