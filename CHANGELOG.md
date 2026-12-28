# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), the versions follow [Semantic Versioning](https://semver.org/). What counts as an incompatible change is in [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md).

## [Unreleased]

## [1.1.0] - 2026-12-28

The first version with a number. The user guide generator that was on `main` before counts as 1.0; its requests and installation work as before.

### Added

- Administrator guide and deployment guide, each with its own evidence rules, alone or together with the user guide.
- `guidedocx.yaml`, an optional and validated project configuration, and the command `guidedocx_tools.py config`.
- Table of contents with links.
- Repository scanner, evidence matrix, role and permission matrix, screenshot verification, and document QA with page rendering.
- Safe work sessions: an isolated copy for running the application, and a comparison of files and Git state at the end.
- Application Version detection, separate from the Document Revision.
- `agents/openai.yaml` with metadata for Codex.
- Sample gallery with a runnable application, developer documentation, and CI.

### Changed

- The skill picks the project, language, and theme by itself when they are clear, and asks only when they are not.
- Themes and document types are JSON files in `skills/guidedocx/templates`. The five themes have the same names and colors as before.
- The capture instructions moved from `SKILL.md` to `references/screenshot-capture.md`.
- `LICENSES` is now `LICENSE`, so that GitHub recognizes the license.

### Security

- Code of the documented repository runs only after approval of the exact commands, and never in the user's working tree.
- Values from `guidedocx.yaml` cannot approve anything, leave the project folder, or turn off a check. Secrets in it are refused and not repeated in messages.
- Deployment guides reject passwords, keys, and connection strings.
