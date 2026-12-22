# Contributing

Thank you for helping improve Mineverse Open Core.

This repository accepts public contributions only within the approved
open-core boundary:

- framework interfaces and extension contracts
- public schemas and documentation
- sanitized examples
- approved generic validation components

Do not submit production gameplay, Oracle infrastructure, UNIT economy
implementations, operational security systems, premium Fab modules, content
assets, private configuration, credentials, endpoints, or unpublished commercial
Mineverse technology.

By submitting a contribution to this repository, you agree that the
contribution is licensed under Apache-2.0 unless you clearly mark it as "Not a
Contribution." You must have the right to submit the material.

Before opening a pull request:

- keep changes inside the approved public scope
- do not copy private repository history
- do not include generated Unreal folders or asset payloads
- add SPDX and copyright headers to source files
- explain any Unreal Engine public API dependency
- run the automated policy checks described below

## Automated checks

Every push and pull request to `main` runs the `Open Core Policy` workflow,
which enforces the boundary and API-freeze rules this repository declares. The
same checks run locally and require only Python 3:

```
python3 Tools/check_open_core_policy.py
```

The checks cover SPDX header coverage, public header to consumer
self-containment test parity, the frozen `MineverseOpenCore` module dependency
set in `Docs/API_STABILITY.md`, plugin descriptor validity and version
agreement with `CHANGELOG.md`, the absence of content assets and private
configuration, and relative documentation links.

These checks require no Unreal Engine installation and are not a substitute for
an Unreal Engine 5.6 build. Independent engine validation is collected through
`Docs/ExternalValidation.md`.

Apache-2.0 does not grant branding or trademark rights beyond identifying the
origin of the project.
