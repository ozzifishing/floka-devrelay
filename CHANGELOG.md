# Changelog

## 0.3.0rc1

- Added a local read-only dashboard with aggregate queue and event counts, manual refresh, and an aggregate JSON endpoint.
- Optional `--details` enables a paginated, state-filterable task list; task details are hidden by default and lease tokens are never selected.
- Dashboard binds only to IPv4 loopback, rejects nonlocal Host headers and cross-site requests, escapes HTML, disables caching and framing, and does not accept task mutations.
- Added dashboard regression tests and feedback/bug report templates. Existing queue database table layouts are unchanged.

## 0.2.1rc1

- Added `report`, a local aggregate snapshot of task states and recorded events, without private task fields or lease tokens.
- Added a tested report command and documented a generic trusted-agent workflow and maintainer-reported use case.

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
