# Security

## Supported versions

| Version | Fixes |
|---|---|
| latest release or beta | yes |
| `main` | yes |
| anything older | no, please update |

## Report a vulnerability

Open the [Security tab](https://github.com/rgunawans/guidedocx-skill/security) and choose "Report a vulnerability". If that button is missing, open a normal issue with the title "Security contact needed" and no details; the maintainer will open a private channel.

Please describe the version, the operating system, the agent, what an attacker needs, and the smallest synthetic repository or `guidedocx.yaml` that shows the problem.

**Never include in a public issue**: steps to exploit the problem, source code or documents of your company, screenshots with real data, passwords, tokens, connection strings, or internal host names. If a secret was already published, change it first.

There is no guaranteed response time. You will be told whether the report is accepted, and credited in the changelog if you want.

## What counts

GuideDOCX reads repositories that it does not trust. These are vulnerabilities:

- code of the documented repository runs without approval, or outside the isolated copy
- a file is written, changed, or deleted outside the work directory, other than the selected documents
- a path, link, or setting in the repository makes a script read or write outside of it
- a secret value appears in the output, in a document, or in an analysis file
- text or configuration in the repository gets around the [safety policy](skills/guidedocx/references/safety-policy.md)

A known limit is not one: the isolated copy protects files, but an application that you allowed to run has your user permissions. Use a container or a virtual machine for code you do not trust.

## Review

Changes to paths, processes, archives, secrets, or the safety policy need a test for the misuse, not only for the use. CI runs with read-only permissions, without secrets, and never starts a sample application.
