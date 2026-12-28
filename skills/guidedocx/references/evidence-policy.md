# Evidence and Outline

Every claim in the guide needs a source in the repository or something observed while the application ran. The agent interprets and writes the two JSON files below; `check_analysis.py` checks them and `build_docx.py` refuses to write a document while a check fails. Fix the content, never the check.

## 1. Status

| Status | Use when | Needs |
|---|---|---|
| `VERIFIED` | the behavior was observed in the running application, in this run | `runtime_evidence` with method, date, and observation |
| `STATICALLY_IDENTIFIED` | the source shows it, nobody ran it | at least one source |
| `NEEDS_TEAM_VERIFICATION` | the source is ambiguous or incomplete | at least one entry in `gaps` |

Without approval to run the application, nothing is `VERIFIED`. Do not conclude more than the source shows:

- A method name is not a successful operation, an email service is not a delivered email, and a submit handler is not a saved record.
- `client` validation runs in the user interface, `server` validation in the backend. `shared` is a rule on a model that either side may use.
- A visible menu is not permission to execute an operation. See `role-permission-analysis.md`.
- When something is missing, write it in `gaps`. Do not fill it from experience with similar applications.

## 2. `analysis/documentation-evidence.json`

```json
{
  "schema_version": 1,
  "features": [
    {
      "id": "FEATURE-001",
      "name": "Participant Management",
      "description": "List, add, and delete participant records",
      "status": "STATICALLY_IDENTIFIED",
      "sources": [{ "file": "Components/Pages/Participants.razor", "symbol": "Participants", "line_start": 1, "line_end": 80 }],
      "routes": ["/participants"],
      "navigation": ["Event Data > Participants"],
      "ui_elements": [{ "label": "Add Participant", "type": "button", "file": "Components/Pages/Participants.razor" }],
      "validations": [{ "message": "Full name is required.", "side": "shared", "file": "Models/Participant.cs" }],
      "messages": [{ "message": "Participant deleted", "file": "Components/Pages/Participants.razor" }],
      "permissions": [{ "level": "page", "file": "Components/Pages/Participants.razor", "line_start": 2 }],
      "runtime_evidence": [{ "method": "Browser Automation", "date": "2026-12-28", "observation": "The list opened with test records" }],
      "gaps": []
    }
  ]
}
```

Paths are relative to the repository root. Labels and messages are quoted exactly; for a localized label cite the resource file that holds the text. The check compares files, lines, symbols, routes, labels, and messages with the repository. It cannot judge whether a description is a fair reading of the code: that stays your responsibility.

`check_analysis.py evidence` also writes `evidence-matrix.md`, the internal report. Source references belong there, not in the guide.

## 3. `analysis/documentation-outline.json`

This section describes the user guide. The admin guide uses the same format in its own file, the deployment guide a different one: see `document-types.md`.

The outline is the only input for the document. Choose chapters from the features, not from a template:

- Keep an introduction and a getting-started chapter (`introduction`, `getting_started`) where the application has something to say there, such as sign-in or the main menu.
- Group related features into one chapter per module, in the order in which people do the work. Put administrator tasks in chapters with `"audience": "administrator"`.
- Write no chapter for something the application does not have: no import, export, approval, or report chapter without a feature behind it.
- Add `troubleshooting` when the source has validation or error messages, `support` for contact details the user supplied, and `roles` when the role matrix is reliable.
- List every feature that stays out in `excluded`, with the reason.

```json
{
  "schema_version": 1,
  "document": {
    "application_name": "Sample Event Management", "application_version": "2.4.1", "title": "User Guide", "tagline": "Optional line under the name",
    "revision": "1.0", "date": "28 December 2026", "language": "English", "theme": "Corporate Cobalt", "page_size": "Letter",
    "roles": ["Superadmin", "Operator"], "author": "",
    "history": [{ "revision": "1.0", "date": "28 December 2026", "application_version": "2.4.1", "summary": "First edition", "author": "Documentation team" }]
  },
  "chapters": [
    { "title": "Introduction", "type": "introduction", "body": [{ "type": "paragraph", "text": "What the application is used for." }] },
    { "title": "Participants", "type": "features", "audience": "user", "features": [
      { "feature_id": "FEATURE-001", "purpose": "One sentence.", "access": "Superadmin or Operator", "how_to_open": "Select **Participants** in the menu.",
        "steps": ["Click **Add Participant**.", "Enter the **Full Name**."],
        "messages": [{ "text": "Full name is required.", "meaning": "Enter a name, then save again." }],
        "expected_result": "Only for a VERIFIED feature", "screenshots": ["SCREEN-001"], "notes": [] }
    ] }
  ],
  "excluded": [{ "feature_id": "FEATURE-009", "reason": "The menu item has no page" }]
}
```

- `body` blocks: `paragraph` and `note` (`text`), `bullets` and `steps` (`items`), `table` (`header`, `rows`), `screenshot` (`id`).
- `**bold**` is for exact UI labels only, and each one must be in the evidence of the feature or in the menu. A translation goes in parentheses outside the bold text.
- `access` needs `permissions` in the evidence. `expected_result` needs a `VERIFIED` feature; otherwise quote the application's own message under `messages`.
- A `NEEDS_TEAM_VERIFICATION` feature is left out, or included with a note that starts with `[NEEDS TEAM VERIFICATION]`.
- A theme that is left out comes from the project configuration, or is Corporate Cobalt.
- Fixed labels exist in English and Indonesian. For another language translate all of them in `document.labels`; the keys are in `LABELS` in `build_docx.py`.
- `page_size` is `Letter` or `A4`.
- `application_version` is the detected value. Only when the tool printed a `Note` about a value that is not literal may it differ; then `document.version_source` names the file that holds the literal value.
