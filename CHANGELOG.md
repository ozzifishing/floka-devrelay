# Changelog

## 0.2.0rc1

- Added read-only `status`, `show`, state-filtered `list`, and task-filtered `history` commands.
- Added explicit `recover` to release expired leases without claiming work; repeated recovery is safe.
- Added SQLite indexes without changing the existing table layout.
- Added a Python package definition and console entry point (`floka-devrelay`); no runtime dependencies beyond Python.
- Added CLI integration and independent-process concurrency tests, a two-worker synthetic example, and contribution/security guidance.

This is a release candidate in the repository, not a published PyPI package. Existing databases from 0.1.0rc1 can be opened without a table migration; normal SQLite backup precautions apply.

## 0.1.0rc1 — 2026-12-31

- Initial public candidate: persistent SQLite queue, atomic claims, lease heartbeats, retries, recovery and event history.
- Seven unit tests and a deterministic synthetic demonstration.
