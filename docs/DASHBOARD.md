# Local dashboard

The dashboard is an optional read-only viewer for a queue that has already been initialized. It uses Python's standard library, an HTTP listener on IPv4 loopback, a read-only SQLite connection, and local HTML/CSS. There is no JavaScript, external asset, analytics service, upload, or cloud component.

## Quick start

```text
python -B devrelay.py --db example.sqlite3 add review-1 "Review a synthetic checklist"
python -B devrelay.py --db example.sqlite3 dashboard
```

Navigate directly to `http://127.0.0.1:8765/` in a browser on the machine running the CLI. The live database is not replaced or modified. Use the Refresh data link; updating is manual. Ctrl-C stops the server. If the port is already busy, use `--port 0` or choose another free port.

Pass `--details` to show task IDs, descriptions, states and attempt counts. The list shows at most 40 rows per page; select a state to filter the list. It deliberately omits worker labels, tokens and individual event records. Use `python -B devrelay.py --db example.sqlite3 history --task ID` from an authorized local terminal when you need individual history. `/api/status` returns aggregate JSON regardless of the details flag. The aggregate report reflects lifetime records, not unique users, independent adoption, or time savings.

## Constraints and safety

- Server binds only to `127.0.0.1`; it has no accounts, login or TLS. It is not designed for remote access, port forwarding, reverse proxying, or untrusted local users.
- Existing database required. SQLite opens the database in `mode=ro` and applies `query_only`. The server never invokes claim, recovery, or any other mutation. Expired counts reflect the observed state, not a recovery action.
- Responses deny framing, do not allow cross-origin reads via CORS, reject nonlocal Host headers and cross-site requests, set `Cache-Control: no-store`, and escape task strings before HTML rendering. These protections do not defend against a malicious local process or compromised browser extension.
- The web JSON API exposes only aggregate counts even when the HTML details view is enabled. Counts may reveal activity; review before sharing. Do not include secret values in task IDs/descriptions.
- SQLite locking may temporarily prevent a consistent snapshot; retry the page if it reports the queue is unavailable. Use a trusted local filesystem with reliable SQLite locking.

The dashboard intentionally does not execute work, allow writes, or claim to provide distributed orchestration. Use the existing CLI for authorized changes.
