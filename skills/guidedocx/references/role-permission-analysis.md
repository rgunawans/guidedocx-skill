# Role and Permission Analysis

Four levels are separate questions, and evidence for one never answers another:

| Level | Question | Typical evidence |
|---|---|---|
| `menu` | Is the menu item or button shown? | `AuthorizeView`, `v-if`, `@if (User.IsInRole(...))` in markup |
| `page` | Can the page be opened? | `@attribute [Authorize]`, route guards, `AuthorizeFolder`, middleware |
| `operation` | Does the backend accept the action? | attributes on actions and endpoints, permission checks in services |
| `data` | Which records are visible? | tenant or owner filters, global query filters |

Start from `authorization` in the inventory, then read the code it points to. Also check what patterns cannot decide: a custom `AuthenticationStateProvider` or authorization handler, claims added at sign-in, a fallback policy, and permissions that are stored in the database. When the database decides, the source shows that a permission exists but not who holds it: use `NEEDS_VERIFICATION`.

## `analysis/role-permission-matrix.json`

```json
{
  "schema_version": 1,
  "roles": [{ "name": "Operator", "sources": [{ "file": "Components/Layout/NavMenu.razor", "line_start": 4 }] }],
  "features": [{ "feature_id": "FEATURE-001", "permissions": [{
    "role": "Operator",
    "menu": { "status": "CONFIRMED_ALLOW", "basis": "STATIC", "sources": [{ "file": "Components/Layout/NavMenu.razor", "line_start": 4, "level": "menu" }] },
    "page": { "status": "CONFIRMED_ALLOW", "basis": "RUNTIME", "observation": "Opened as the seeded Operator" },
    "operations": { "view": { "status": "NOT_IDENTIFIED" }, "delete": { "status": "NEEDS_VERIFICATION" } },
    "data": { "status": "CONDITIONAL", "condition": "only the user's own organization", "basis": "STATIC", "sources": [{ "file": "Services/ParticipantService.cs", "line_start": 16, "level": "data" }] }
  }] }]
}
```

| Status | Meaning |
|---|---|
| `CONFIRMED_ALLOW`, `CONFIRMED_DENY` | a rule of the same level, or a test with that role, shows it |
| `CONDITIONAL` | allowed under the stated `condition` |
| `NOT_IDENTIFIED` | no rule was found; this is not permission and not a refusal |
| `NEEDS_VERIFICATION` | a rule exists, but its result cannot be read from the source |

- `basis` is `STATIC` with `sources`, or `RUNTIME` with an `observation` from signing in with that role in the isolated copy.
- A page rule also supports `view`. Nothing else carries over between levels.
- Take role names from the source as written. Do not create roles from general terms such as "admin" or "user".

## In the guide

Add a chapter of type `roles` when the matrix helps the reader. The outline check rejects it when less than half of the cells are decided; then describe access per feature, or leave it out. The document shows unknown cells as not confirmed and states whether the table was tested with each role.
