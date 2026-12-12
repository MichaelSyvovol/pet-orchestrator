---
status: accepted
date: 2026-12-12
decision-makers: Michael Syvovol
---

# Versioning scheme

## Context and Problem Statement

pet-orchestrator is a Windows desktop app (PySide6) installed from source with `pip install -e .`. Nobody imports it as a library; people use the pet window, the `petctl` CLI, the hook relay and `%APPDATA%\pet-orchestrator\config.json`. `pyproject.toml` has `version = "0.1.0"`, there are no release tags, and there is no CI yet. The release-steward recommender matches the root `pyproject.toml` and reports matrix row 8, Python library. Which scheme identifies and controls its releases?

## Decision Drivers

* Users break on changes to `config.json` keys, `petctl` commands and the hook relay contract, not on Python imports.
* Python packaging accepts SemVer `X.Y.Z` (PEP 440; see release-steward `references/ecosystems.md`).
* Releases only through an owner-merged release PR
* One version source; the audit fails on any drift

## Considered Options

* SemVer with `v{version}` tags (decision matrix row 8, as recommended)
* CalVer (`YYYY.MM.PATCH`): no release-please strategy, loses the commit-derived bump
* Status quo: version 0.1.0 in `pyproject.toml`, never tagged

## Decision Outcome

Chosen option: "SemVer with `v{version}` tags", because releases stay traceable and revertible and release-please derives the bump from commits ([semver.org](https://semver.org/), [SSDF](https://csrc.nist.gov/Pubs/sp/800/218/Final)). Owner's decision: the breaking-change detector is `none`, not `griffe`, because the product is a desktop app and griffe compares a library's Python API, which nobody consumes here. The audit therefore reports `UNVERIFIED` for the bump, and the PR title is the floor.

| Field | Value |
|---|---|
| Product type | Python library (matrix row 8, from `pyproject.toml`); in practice a desktop app |
| Scheme | semver |
| Tag format | v{version} |
| release-please release-type | python |
| Version source | `pyproject.toml`, `[project] version` |
| Breaking-change detector | none (audit reports UNVERIFIED); owner's decision |
| Start version | 0.1.0 |
| Other versioned surfaces | none |

### Consequences

* Good, because versions, tags and changelog are written by release-please from Conventional Commits, and the audit catches drift.
* Bad, because no detector checks the bump: a breaking change to `config.json`, `petctl` or the hook relay must be titled `feat!:` by hand.
* Neutral, because `0.y.z` means initial development, so a breaking change bumps the minor.

### Confirmation

The release-steward audit runs on every PR and in the release workflow; the guard hook blocks hand-made version edits and tags.

Accepted 2026-12-12: the owner chose SemVer for this app.

## Pros and Cons of the Options

### SemVer with `v{version}` tags

* Good, because users can see from the version when a config or CLI change will need their attention.
* Bad, because without a detector a wrong bump is caught only in review.

### CalVer

* Good, because the date is self-explanatory for an app.
* Bad, because release-please has no CalVer strategy (unverified) and users lose the change-size signal.

### Status quo

* Good, because there is no setup cost.
* Bad, because releases are not traceable or revertible.

## Standards

| Source | Rule | How this project meets it |
|---|---|---|
| ISO/IEC/IEEE 12207, Configuration Management | Versions are configuration items under a defined process | setup (release-please is the only writer); guard hook blocks hand edits |
| IEEE 828; ISO 10007: identification | Every release has one identifier and all places agree | audit `manifest-mismatch`, `tag-mismatch` |
| IEEE 828; ISO 10007: change control | Each change is described and approved before release | audit `title-format`; squash-only merge; owner merges the release PR |
| IEEE 828; ISO 10007: status accounting | The record shows what changed in each version | audit `changelog-missing`; release-please writes `CHANGELOG.md` |
| SemVer 2.0.0 items 1, 8 | Declare a public API; incompatible change means major | public surface named in this ADR; no detector, audit `no-detector` reports UNVERIFIED |

## Not adopted yet (v2)

* CRA security-only backport lines: security updates separate from functionality updates (EU Cyber Resilience Act Annex I, obligations from 2027-12-11).
* SBOM generation per release.
* SLSA build provenance.
