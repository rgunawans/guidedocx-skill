# Sample Gallery

All applications, people, and records here are made up.

| Cover, revision history, contents | Feature with screenshot | Roles and placeholders (Indonesian) |
|---|---|---|
| ![Cover page](screenshots/cover-page.png) | ![Feature documentation](screenshots/feature-documentation.png) | ![Role matrix](screenshots/role-matrix.png) |

| Troubleshooting | Deployment guide |
|---|---|
| ![Troubleshooting page](screenshots/troubleshooting-page.png) | ![Deployment guide](screenshots/deployment-guide.png) |

## Documents

| Document | Application | Theme |
|---|---|---|
| [User guide](generated-documents/USER_GUIDE_SAMPLE.pdf) | Infrastructure monitor, ASP.NET Core Razor Pages | Slate & Steel |
| [Administrator guide](generated-documents/ADMIN_GUIDE_SAMPLE.pdf) | the same | Slate & Steel |
| [Deployment guide](generated-documents/DEPLOYMENT_GUIDE_SAMPLE.pdf) | the same | Slate & Steel |
| [User guide in Indonesian](generated-documents/USER_GUIDE_SAMPLE_ID.pdf) | Event management, Blazor | Emerald Operations |

GuideDOCX writes `.docx` files. The samples are PDFs of them, so that they open in the browser.

- **Infrastructure monitor**: [`sample-projects/infrastructure-monitoring`](sample-projects/infrastructure-monitoring) is a small application that runs. Its screenshots come from a real run in an isolated copy, and its access table was tested by signing in with both roles. Its [`guidedocx.yaml`](sample-projects/infrastructure-monitoring/guidedocx.yaml) selects the three documents. The repository has no backup, rollback, or HTTPS information, so the deployment guide marks these chapters `[NEEDS TEAM VERIFICATION]`.
- **Event management**: source files of the [test suite](../tests/fixtures/blazor) that cannot run. It shows a guide without screenshots: placeholders say what to capture, and the access table says that it was not tested.

## Build them again

The folder [`analysis`](analysis) holds what the agent wrote: evidence, roles, screenshots, and outlines. This builds the documents from it without starting an application:

```bash
python examples/build_samples.py
```

The result is in `output/`, which Git ignores. Add `--render` for PDFs and page images. To run the infrastructure monitor yourself, install the .NET 10 SDK, set the environment variable `MONITOR_DEMO_PASSWORD` to a password of your choice, start it with `dotnet run`, and sign in as `admin` or `operator`.
