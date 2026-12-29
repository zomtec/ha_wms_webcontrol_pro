# AGENTS.md

Binding rules for AI agents working on this repository. They take precedence over
default agent behavior. When a rule conflicts with a user request, say so and ask.

## Project

Custom Home Assistant integration (HACS) for the Warema WMS WebControl pro gateway,
domain `wms_webcontrol_pro`. Device logic lives in the library
[`pywmswebcontrolpro`](https://github.com/zomtec/pywmswebcontrolpro). The domain must
never be `wmspro`, that would replace the core integration.

## Architecture rules

1. Entities never depend on each other. A cover does not read a number entity, both use
   the same methods of the library.
2. No virtual configuration entities without a counterpart in the API. Number entities
   that only write a value into the library are fine.
3. Workarounds for device bugs belong into the library. The integration shows the result
   without extra logic.
4. Persistent data is stored by the library. Attributes and `RestoreEntity` are no
   storage for learned or configured values.
5. Polling is done by the coordinator and is dynamic: rarely when idle, once shortly
   after a command. The library locks parallel requests. Intervals and retries are
   backed by measurements.
6. No private members of the library, the library offers public methods for everything
   the integration needs. The manifest pins the exact library version.
7. Small, separately reviewable changes. Extensions come in follow-up changes.
8. Document vendor bugs where a workaround is needed: what the bug is, where it was
   reported and when the workaround can go.

## Working rules

- Read the affected code and its tests before changing anything.
- Make the smallest change that solves the task. No unrequested refactoring.
- Ask before architectural changes, dependency changes, breaking changes (domain,
  `unique_id`, entity keys, stored data), raising the minimum Home Assistant version,
  or changing `.github/workflows/`, `hacs.json` or `ruff.toml`.

## Threads and reviews

- One thread per pull request. A thread takes care of a single pull request, including
  its review findings and CI fixes. Once it is merged, the thread reports the result and
  any open items and is closed. The next pull request starts in a new thread, even if it
  belongs to the same plan.
- A plan for larger changes may have its own thread that manages the plan. That thread
  does not implement any pull requests itself.
- Have larger or complex changes reviewed by a second, independent Claude in a separate
  review thread before merging.

## Code rules

- Python 3.14: `except A, B:` without parentheses where no `as` is used, annotations
  without quotes. Full type annotations everywhere.
- Ruff and mypy are the source of formatting and lint rules (`ruff.toml`, `mypy.ini`).
  Never add `# noqa` or `# type: ignore` without a one-line reason.
- Comments are short and explain why, never what. No section dividers, no hints at
  earlier states of the code.
- `try` blocks as small as possible. A guaranteed key is read directly with `data["key"]`.
- Admin services use `async_register_admin_service`.
- Texts only in `strings.json` in English, mirrored in `translations/en.json` and
  `translations/de.json`.
- Language of code, comments, commits, issues and pull requests is English.

## Tests

- `pytest` with `pytest-homeassistant-custom-component`, no real hardware or network.
  The gateway is mocked at the HTTP level (`tests/conftest.py`), the library runs for real.
- Type annotations on all test parameters, `usefixtures` for unused fixtures, no
  branches in tests, `parametrize` instead of duplicates, snapshots with Syrupy.
- Every behavior change comes with a test.

Run before declaring work done:

```bash
ruff check .
ruff format --check .
mypy
python -m pytest
```

## Dependabot pull requests

The owner allows agents to merge trivial Dependabot pull requests without asking.
Trivial means no direct effect on how the integration works:

- GitHub Actions version bumps.
- Bumps of lint and test tools in `requirements_lint.txt` or `requirements_test.txt`,
  such as `ruff` or `mypy`.

Merge only when all checks are green and the pull request is mergeable, then tell the
owner what was merged. Everything else is only reported, never merged: library or other
runtime dependencies, the pin in `manifest.json`, bumps of
`pytest-homeassistant-custom-component` (they change the tested Home Assistant
version) and any pull request or issue opened by someone other than Dependabot.

## Release

Merging a new version into the default branch releases it, see "Release" in
`README.md`. That publishes the library to PyPI and the integration to HACS, so merge
such a pull request only when the owner asked for the release. Do not create tags or
releases by hand. Fix pull requests add their entry under `## Unreleased` and leave
`version` in `manifest.json` alone.
