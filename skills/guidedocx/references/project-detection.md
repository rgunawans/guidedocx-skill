# Repository Inventory

`python SCRIPTS/inspect_project.py <workdir>` reads the source without running it and writes `<workdir>/analysis/repository-inventory.json`. `SCRIPTS` is this skill's `scripts` folder.

## What it covers

| Stack | Pages and routes | Menu | Forms, labels, validation | Access rules |
|---|---|---|---|---|
| Blazor, Razor Pages, MVC | `@page`, controllers with views, Razor Pages folders | `NavLink`, MudBlazor, Radzen, tag helpers, nested groups | HTML and component markup, data annotations, FluentValidation, `ModelState` | `[Authorize]` (also from `_Imports.razor`), `AuthorizeView`, policies, `IsInRole`, permission calls, query filters |
| React, Vue, Angular, Next.js, Nuxt | JSX routes, route tables, file routes | menu arrays, links | markup, zod and yup messages | guards, `roles`, `v-if` and `*ngIf` conditions |
| Flutter | route maps, `GoRoute`, `*Page` and `*Screen` widgets | `ListTile`, navigation bars | `labelText`, validators | role comparisons |
| WPF, MAUI, Avalonia, Windows Forms | windows and pages, designer files | `MenuItem`, Shell items | control text and headers | C# rules above |
| Python, Java, PHP | endpoints | links in templates | validation messages | decorators, annotations, middleware |

It matches patterns; it does not compile. Treat the inventory as a map of where to read:

- Something missing from the inventory is not proof that it does not exist. When a page, menu, or rule looks absent, read the file.
- `gap` marks a link that could not be resolved. `kind: localization key` is a key: read the wording from the listed `resource_files`. `kind: conditional` means that only one of several labels shows at a time. `expression` is a constant such as `Roles.Admin`: resolve it in the source.
- `not_scanned` lists files that were left out or read only in part. Read the relevant ones yourself.
- A label that reaches a control through a variable or a helper method, such as `button.Text = text`, is not listed.
- `pages_without_rule` does not mean open access. Look for a fallback policy, middleware, or checks in services.

## Projects

Each manifest has a role: `primary` (the selected target), `part of primary` (referenced by it), `other application`, `supporting`, or `test`. Only the first two are scanned. If the application needs another folder, such as an API in a sibling project, add it with `--include <folder relative to the repository>`. Use `--exclude <pattern>` for generated or legacy code. Both also exist as settings of the project configuration, which are always applied. Never document `other application` or `test` projects as part of the guide.

Architecture patterns are listed only with the files that show them. Do not add others, and do not describe architecture in the user guide.

## Updating a guide

`cleanup` keeps the `analysis` folder of a run. Pass it with `--previous <that folder>` to list the source files that changed since then, and check the affected features first.
