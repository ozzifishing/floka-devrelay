# FLOKA DevRelay

FLOKA DevRelay is a local command-line queue for coordinating developer tasks. A worker claims a task, performs the work separately, and reports the outcome. DevRelay makes zero network calls and executes zero tasks. It is useful when several trusted workers on one machine need to avoid claiming the same task simultaneously and retain a durable history of what happened.

[![Tests](https://github.com/ozzifishing/floka-devrelay/actions/workflows/ci.yml/badge.svg)](https://github.com/ozzifishing/floka-devrelay/actions/workflows/ci.yml)

**Current candidate:** 0.2.1rc1. See [CHANGELOG.md](CHANGELOG.md). This is an early-stage project, not a hosted service or a production scheduler.

## Run

Use Python 3.11 or newer with SQLite support. Clone or unpack this repository into a folder you control. No package installation is required.

```text
python -B devrelay.py --help
python -B devrelay.py demo
python -B -m unittest -v
```

For an installed console command, use an isolated Python virtual environment and install from the checked-out repository:

```text
python -m pip install .
floka-devrelay --version
floka-devrelay demo
```

The package has no runtime dependencies. Building it uses setuptools and wheel; pip may need to fetch these build tools. It is not currently published on PyPI. The source CLI above requires no installation.

The demo creates and removes its own temporary database. It simulates a heartbeat, expired lease, failed attempt, retries, and successful completion using synthetic tasks.

## Coordinate tasks

Use the same database path for each worker. Put the global `--db` option before the command. The default is `devrelay.sqlite3` relative to the current directory. Use an existing parent directory with local permissions that restrict access to the intended users.

```text
python -B devrelay.py --db example.sqlite3 add sample-1 "Review a sample checklist" --max-attempts 3
python -B devrelay.py --db example.sqlite3 list
python -B devrelay.py --db example.sqlite3 status
python -B devrelay.py --db example.sqlite3 claim worker-one --lease-seconds 300
python -B devrelay.py --db example.sqlite3 heartbeat sample-1 --token-stdin --lease-seconds 300
python -B devrelay.py --db example.sqlite3 complete sample-1 --token-stdin
python -B devrelay.py --db example.sqlite3 history
```

For each lease action, supply the token returned by `claim` as a single line on standard input. In an interactive terminal the typed token may be visible. Use `fail sample-1 --token-stdin` to report a failed attempt instead of completing it. Treat claim output as private. An empty queue returns JSON `null` with exit code zero. Repeating `add` with the same ID, title and limit returns `created: false`. Reusing an ID with different inputs produces an error.

### Inspect and recover work

```text
python -B devrelay.py --db example.sqlite3 show sample-1
python -B devrelay.py --db example.sqlite3 list --state queued
python -B devrelay.py --db example.sqlite3 history --task sample-1
python -B devrelay.py --db example.sqlite3 status
python -B devrelay.py --db example.sqlite3 recover
```

`status` is observational: its `counts` reflect stored states, `expired_leases` is the number of expired tasks still recorded as leased, and `claimable` estimates queued tasks plus expired tasks that have attempts remaining. `recover` updates expired leases without claiming new tasks, returning counts for `requeued` and `failed`. It does not consume an attempt. Both recovery and claiming perform writes atomically. Read commands and diagnostic output never include lease tokens; only a successful claim returns one.

### Aggregate reporting and agent integration

Run `python -B devrelay.py --db example.sqlite3 report` to get lifetime task-state and event counts from the local database. The report intentionally omits IDs, titles, worker labels, tokens, timestamps, file paths and individual records. It does not transmit data. Counts may still reveal workload volume; review them before sharing. Reports are not evidence of unique users or independent adoption. See [docs/AGENT_WORKFLOW.md](docs/AGENT_WORKFLOW.md) for a practical CLI integration pattern and [docs/USE_CASE.md](docs/USE_CASE.md) for the maintainer-reported use case.

### Try two workers

From the repository root run `python -B -m examples.two_workers`. The two workers share a temporary SQLite database and complete four synthetic tasks. It prints which worker completed which task and final queue counts. It does not execute shell commands or need any private files. See [examples/two_workers.py](examples/two_workers.py) for a minimal integration using the Python `Queue` interface.

## Architecture

SQLite stores task state and sequence-ordered events in the same transaction. Claims use a write transaction that recovers expired leases and prefers tasks with fewer prior attempts, breaking ties by insertion order. Each claim consumes one attempt and issues a fresh token. Heartbeats extend active leases. Expiration and failure requeue a task until the configured attempt budget is exhausted. Event sequences capture committed transitions and attempts without including lease tokens or timestamps.

## Limits

Use one database on a local filesystem with reliable SQLite locking. Workers need access to that database and must trust one another. File access grants access to stored titles, worker labels, and active tokens. Keep private or secret values out of task fields. Leases use host wall-clock time. Clock changes can affect expiry. An expired task remains listed as leased until `recover` or the next claim releases it; `status` reports expired leases without updating them. Retries are immediate and workers may perform the same task again after expiry. Make external actions idempotent. The CLI has no background daemon, scheduling, log rotation, authentication, encryption, or deletion command. Use a backup procedure suitable for SQLite if the queue data matters.

## Verification

The initial candidate passed seven tests and the demo on Windows (Python 3.14.8) and Linux (Python 3.12.16); its GitHub Actions run also succeeded. The current candidate adds tests for diagnostic commands, explicit recovery, command-line use and independent-process contention. See the linked GitHub Actions status for the latest matrix results on Python 3.11–3.14 across Linux, Windows and macOS.

## Contributing

Feedback and reproducible issues are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md) before sharing code or reporting vulnerabilities.

## License

MIT. See [LICENSE](LICENSE) and [PROVENANCE.md](PROVENANCE.md) for the terms and dependency inventory.
