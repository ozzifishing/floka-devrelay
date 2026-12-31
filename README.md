# FLOKA DevRelay

FLOKA DevRelay 0.1.0rc1 is a local command-line queue for coordinating developer tasks. A worker claims a task, performs the work separately, and reports the outcome. DevRelay makes zero network calls and executes zero tasks.

## Run

Use Python 3.11 or newer with SQLite support. Clone or unpack this repository into a folder you control. No package installation is required.

```text
python -B devrelay.py --help
python -B devrelay.py demo
python -B -m unittest -v
```

The demo creates and removes its own temporary database. It simulates a heartbeat, expired lease, failed attempt, retries, and successful completion using synthetic tasks.

## Coordinate tasks

Use the same database path for each worker. Put the global `--db` option before the command. The default is `devrelay.sqlite3` relative to the current directory. Use an existing parent directory with local permissions that restrict access to the intended users.

```text
python -B devrelay.py --db example.sqlite3 add sample-1 "Review a sample checklist" --max-attempts 3
python -B devrelay.py --db example.sqlite3 list
python -B devrelay.py --db example.sqlite3 claim worker-one --lease-seconds 300
python -B devrelay.py --db example.sqlite3 heartbeat sample-1 --token-stdin --lease-seconds 300
python -B devrelay.py --db example.sqlite3 complete sample-1 --token-stdin
python -B devrelay.py --db example.sqlite3 history
```

For each lease action, supply the token returned by `claim` as a single line on standard input. In an interactive terminal the typed token may be visible. Use `fail sample-1 --token-stdin` to report a failed attempt instead of completing it. Treat claim output as private. An empty queue returns JSON `null` with exit code zero. Repeating `add` with the same ID, title and limit returns `created: false`. Reusing an ID with different inputs produces an error.

## Architecture

SQLite stores task state and sequence-ordered events in the same transaction. Claims use a write transaction that recovers expired leases and prefers tasks with fewer prior attempts, breaking ties by insertion order. Each claim consumes one attempt and issues a fresh token. Heartbeats extend active leases. Expiration and failure requeue a task until the configured attempt budget is exhausted. Event sequences capture committed transitions and attempts without including lease tokens or timestamps.

## Limits

Use one database on a local filesystem with reliable SQLite locking. Workers need access to that database and must trust one another. File access grants access to stored titles, worker labels, and active tokens. Keep private or secret values out of task fields. Leases use host wall-clock time. Clock changes can affect expiry. An expired task remains listed as leased until the next claim triggers recovery. Retries are immediate and workers may perform the same task again after expiry. Make external actions idempotent. The CLI has no background daemon, scheduling, log rotation, authentication, encryption, or deletion command. Use a backup procedure suitable for SQLite if the queue data matters.

## Verification

The release candidate passed all seven unit tests and the demo on Windows (Python 3.14.8) and Linux (Python 3.12.16). GitHub Actions is configured to test Python 3.11–3.14 across Windows, Linux and macOS. The full matrix has not yet been run.

## License

MIT. See [LICENSE](LICENSE) and [PROVENANCE.md](PROVENANCE.md) for the terms and dependency inventory.
