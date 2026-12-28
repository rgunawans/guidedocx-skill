# Release Process

The version is in `metadata.version` of `skills/guidedocx/SKILL.md`. The newest numbered section of `CHANGELOG.md` and the Git tag (`v` plus the version) must match; the tests compare them.

## Version numbers

| Part | When |
|---|---|
| MAJOR | an existing `guidedocx.yaml`, a request, or an installation stops working as before, or a default changes |
| MINOR | a new document type, theme, framework, setting, or check |
| PATCH | a correction |

The JSON files in the work directory are internal. A change to them is not incompatible, except when `--previous` can no longer read an older `analysis` folder.

| Channel | Version | Condition |
|---|---|---|
| Development | none, `main` | CI passes |
| Beta | `1.1.0-beta.1` | features complete, open points listed in the release notes |
| Release candidate | `1.1.0-rc.1` | complete run in at least one agent, no known serious bug |
| Stable | `1.1.0` | a release candidate that real projects used without a serious bug |

`npx skills add rgunawans/guidedocx-skill` installs the state of `main`, not the newest tag. Merge to `main` only what users may get.

## Checklist

1. `python -m unittest discover tests` passes, with Word or LibreOffice installed so that nothing is skipped.
2. Install the working copy into an empty project (see [DEVELOPMENT.md](DEVELOPMENT.md)) and run the verification commands of the README.
3. Ask an agent for a user guide, and for all three documents, of a copy of the sample application.
4. `python examples/build_samples.py --render`, then look at every page.
5. Update the compatibility table in the README. Only what was run for this version is "Tested".
6. Set `metadata.version`, move the entries of `Unreleased` to a section with the version and the date, and update the README.
7. Commit, open a pull request, and wait for CI.
8. After the merge, tag the merge commit: `git tag -a v1.1.0 -m "v1.1.0"`, then push the tag. CI runs again and compares the tag with the version.
9. Create the GitHub release by hand from the section of the changelog. Mark a beta or release candidate as a pre-release.

Nothing is published automatically. CI has no permission to write.

## When a release is broken

Revert the change on `main`, because that is what new installations get, and release a PATCH version. Do not move or delete a published tag.
