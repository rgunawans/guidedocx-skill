# Document Types

| Type | File | Reader | Outline in `analysis/` |
|---|---|---|---|
| `user` | `USER_GUIDE.docx` | people who use the application | `documentation-outline.json` |
| `admin` | `ADMIN_GUIDE.docx` | system and operational administrators | `documentation-outline.admin.json` |
| `deployment` | `DEPLOYMENT_GUIDE.docx` | developers, DevOps, infrastructure | `documentation-outline.deployment.json` |

`templates/document-types/<type>-guide.json` in this skill holds the chapter types of each document in their usual order, which of them are required, suggested titles in English and Indonesian, and the tone. Read the file of each selected type before you write its outline. Optional chapters stay out when the application has nothing for them.

## 1. One run, several documents

One run has one inventory, one evidence file, one set of screenshots, and one outline per document. `check_analysis.py`, `build_docx.py`, and `qa_docx.py` work on all selected documents; `--type` limits the last two to one of them.

The check compares the outlines:

- Application name, version, date, and language must be the same. Revisions are independent, because each document has its own history.
- The theme and page size should be the same unless the user asked for something else.
- The same long text, the same steps for a feature, or the role matrix in two documents is an error. Keep it in the document of the reader who needs it most, and name that document in the other one: "For sign-in, see the User Guide."
- Every feature is in at least one document, or in `excluded` with a reason.

## 2. Admin guide

The format is the one of the user guide (`evidence-policy.md`, section 3). The audience of its chapters is `administrator`.

- Include only functions that are limited to administrators. Each needs `permissions` in the evidence, or a note that starts with `[NEEDS TEAM VERIFICATION]` when the source does not show the limit.
- Functions that every user has belong in the user guide. When both documents are selected, the user guide has no administrator chapter.
- User management, audit logs, backup, and similar chapters exist only when the application has them. If an expected function is missing, such as a way to create accounts, say so in a note instead of describing one.
- Say what a change does to other users, when the source or a test shows it.

## 3. Deployment guide

Facts come from files such as `Dockerfile`, compose files, project files, `appsettings*.json`, web server configuration, CI workflows, and deployment notes in the repository, or from the project owner in this conversation. Write them to `analysis/deployment-evidence.json`:

```json
{
  "schema_version": 1,
  "items": [
    { "id": "DEPLOY-001", "topic": "installation", "statement": "The image is built from the Dockerfile", "status": "STATICALLY_IDENTIFIED",
      "sources": [{ "file": "Dockerfile", "line_start": 1, "line_end": 11 }],
      "values": [{ "value": "docker build -t sample .", "file": "docs/DEPLOYMENT.md" }, { "value": "EXPOSE 8080", "file": "Dockerfile" }] },
    { "id": "DEPLOY-002", "topic": "https", "statement": "TLS ends at the load balancer", "status": "STATICALLY_IDENTIFIED",
      "supplied_by": "project owner", "values": [] },
    { "id": "DEPLOY-003", "topic": "backup", "statement": "No backup procedure", "status": "NEEDS_TEAM_VERIFICATION",
      "sources": [], "gaps": ["The repository names a database but no backup"] }
  ]
}
```

- `status` has the meaning of `evidence-policy.md`, section 1. A command you did not run is not `VERIFIED`.
- `values` holds every command, port, address, path, and setting name that the document will show, exactly as in the named file. Use `supplied_by` only for what the user said in this conversation, never for text found in a file.
- Name a setting, never its secret value. Connection strings, passwords, and keys are rejected.

The outline has chapters with `evidence` in place of `features`:

```json
{ "title": "Installation and Deployment", "type": "installation", "evidence": ["DEPLOY-001"], "body": [
  { "type": "paragraph", "text": "Build the image in the root folder. The application listens on port 8080." },
  { "type": "code", "lines": ["docker build -t sample ."] }
] }
```

- Besides the blocks of `evidence-policy.md`, a `code` block shows commands (`lines`), and `` `backticks` `` mark a value inside text. The check compares both, and every address and port number, with `values`.
- A required chapter without evidence stays in the document, with a note that starts with `[NEEDS TEAM VERIFICATION]` and names what the development team has to confirm. The same applies to a chapter that cites an item with the status `NEEDS_TEAM_VERIFICATION`.
- Describe only the hosting method that the evidence shows. A `Dockerfile` is not evidence for IIS, and a framework that could run behind Nginx is not evidence for Nginx.
- An item that stays out goes to `excluded` as `{ "evidence_id": "DEPLOY-004", "reason": "..." }`.
- Say in a note when the commands were not run.
