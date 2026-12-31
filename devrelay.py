"""A local SQLite task relay."""
import argparse
from contextlib import closing, contextmanager
import json
from pathlib import Path
import secrets
import sqlite3
import tempfile
import time

VERSION = "0.3.0rc1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    seq INTEGER PRIMARY KEY,
    id TEXT UNIQUE NOT NULL,
    title TEXT NOT NULL,
    max_attempts INTEGER NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',
    worker TEXT,
    lease_until REAL,
    token TEXT
);
CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id),
    kind TEXT NOT NULL,
    attempt INTEGER NOT NULL,
    worker TEXT
);
CREATE INDEX IF NOT EXISTS tasks_queue_idx ON tasks(state, attempts, seq);
CREATE INDEX IF NOT EXISTS tasks_lease_idx ON tasks(state, lease_until);
CREATE INDEX IF NOT EXISTS events_task_idx ON events(task_id, seq);
"""
PUBLIC = "id, title, state, attempts, max_attempts, worker, lease_until"
STATES = ("queued", "leased", "completed", "failed")


class Queue:
    def __init__(self, path, clock=time.time):
        self.path = path
        self.clock = clock
        with closing(self.connect()) as db:
            db.executescript(SCHEMA)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def write(self):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def event(db, task_id, kind, attempt, worker=None):
        db.execute(
            "INSERT INTO events(task_id, kind, attempt, worker) VALUES (?, ?, ?, ?)",
            (task_id, kind, attempt, worker),
        )

    def add(self, task_id, title, max_attempts=3):
        if not task_id.strip() or not title.strip() or not 1 <= max_attempts <= 100:
            raise ValueError("Provide a nonempty ID and title, and 1–100 attempts")
        with self.write() as db:
            result = db.execute(
                "INSERT INTO tasks(id, title, max_attempts) VALUES (?, ?, ?) "
                "ON CONFLICT(id) DO NOTHING",
                (task_id, title, max_attempts),
            )
            if result.rowcount:
                self.event(db, task_id, "added", 0)
                return True
            existing = db.execute(
                "SELECT title, max_attempts FROM tasks WHERE id = ?", (task_id,)
            ).fetchone()
            if tuple(existing) != (title, max_attempts):
                raise ValueError("Task ID already exists with different inputs")
            return False

    def list(self, state=None):
        if state is not None and state not in STATES:
            raise ValueError("Unknown task state")
        with closing(self.connect()) as db:
            if state is None:
                rows = db.execute(f"SELECT {PUBLIC} FROM tasks ORDER BY seq")
            else:
                rows = db.execute(f"SELECT {PUBLIC} FROM tasks WHERE state = ? ORDER BY seq", (state,))
            return [dict(row) for row in rows]

    def show(self, task_id):
        with closing(self.connect()) as db:
            row = db.execute(f"SELECT {PUBLIC} FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                raise ValueError("Task not found")
            return dict(row)

    def history(self, task_id=None):
        with closing(self.connect()) as db:
            if task_id is None:
                rows = db.execute("SELECT * FROM events ORDER BY seq")
            else:
                rows = db.execute("SELECT * FROM events WHERE task_id = ? ORDER BY seq", (task_id,))
            return [dict(row) for row in rows]

    def status(self):
        """Observe the queue without changing task states or disclosing lease tokens."""
        with closing(self.connect()) as db:
            now = self.clock()
            rows = db.execute(
                "SELECT state, COUNT(*) AS total, "
                "SUM(CASE WHEN state = 'leased' AND lease_until <= ? THEN 1 ELSE 0 END) AS expired, "
                "SUM(CASE WHEN state = 'leased' AND lease_until <= ? AND attempts < max_attempts "
                "THEN 1 ELSE 0 END) AS recoverable FROM tasks GROUP BY state", (now, now)
            ).fetchall()
        counts = dict.fromkeys(STATES, 0)
        for row in rows:
            counts[row["state"]] = row["total"]
        expired = sum(row["expired"] for row in rows)
        recoverable = sum(row["recoverable"] for row in rows)
        return {"counts": counts, "total": sum(counts.values()), "expired_leases": expired,
                "claimable": counts["queued"] + recoverable}

    def report(self):
        """Return aggregate queue statistics without task IDs, titles, workers or tokens."""
        kinds = ("added", "claimed", "heartbeat", "completed", "attempt_failed", "expired",
                 "queued", "failed")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            states = db.execute("SELECT state, COUNT(*) AS n FROM tasks GROUP BY state").fetchall()
            events = db.execute("SELECT kind, COUNT(*) AS n FROM events GROUP BY kind").fetchall()
        counts = dict.fromkeys(STATES, 0)
        event_counts = dict.fromkeys(kinds, 0)
        for row in states:
            if row["state"] in counts:
                counts[row["state"]] = row["n"]
        for row in events:
            if row["kind"] in event_counts:
                event_counts[row["kind"]] = row["n"]
        return {"report_version": 1, "task_counts": counts, "event_counts": event_counts}

    @staticmethod
    def duration(seconds):
        if not isinstance(seconds, int) or not 1 <= seconds <= 86400:
            raise ValueError("Lease must be 1–86400 seconds")

    def claim(self, worker, seconds=60):
        self.duration(seconds)
        if not worker.strip():
            raise ValueError("Worker must be nonempty")
        with self.write() as db:
            now = self.clock()
            self._recover(db, now)
            task = db.execute(
                "SELECT * FROM tasks WHERE state = 'queued' ORDER BY attempts, seq LIMIT 1"
            ).fetchone()
            if task is None:
                return None
            token = secrets.token_urlsafe(24)
            db.execute(
                "UPDATE tasks SET state = 'leased', attempts = attempts + 1, "
                "worker = ?, lease_until = ?, token = ? WHERE id = ?",
                (worker, now + seconds, token, task["id"]),
            )
            self.event(db, task["id"], "claimed", task["attempts"] + 1, worker)
            row = db.execute(f"SELECT {PUBLIC} FROM tasks WHERE id = ?", (task["id"],)).fetchone()
            return dict(row, token=token)

    def _recover(self, db, now):
        expired = db.execute(
            "SELECT * FROM tasks WHERE state = 'leased' AND lease_until <= ? ORDER BY seq",
            (now,),
        ).fetchall()
        result = {"requeued": 0, "failed": 0}
        for task in expired:
            state = self.release(db, task, "expired")
            result["requeued" if state == "queued" else "failed"] += 1
        return result

    def recover(self):
        """Release expired leases without claiming a new task."""
        with self.write() as db:
            return self._recover(db, self.clock())

    def release(self, db, task, kind):
        state = "completed"
        if kind != "completed":
            state = "failed" if task["attempts"] >= task["max_attempts"] else "queued"
        db.execute(
            "UPDATE tasks SET state = ?, worker = NULL, lease_until = NULL, token = NULL "
            "WHERE id = ?",
            (state, task["id"]),
        )
        self.event(db, task["id"], kind, task["attempts"], task["worker"])
        if kind != "completed":
            self.event(db, task["id"], state, task["attempts"])
        return state

    def update(self, task_id, token, action, seconds=60):
        if action not in ("heartbeat", "complete", "fail"):
            raise ValueError("Unknown lease action")
        if action == "heartbeat":
            self.duration(seconds)
        with self.write() as db:
            now = self.clock()
            task = db.execute(
                "SELECT * FROM tasks WHERE id = ? AND state = 'leased' "
                "AND token = ? AND lease_until > ?",
                (task_id, token, now),
            ).fetchone()
            if task is None:
                raise ValueError("No matching active lease")
            if action == "heartbeat":
                deadline = max(task["lease_until"], now + seconds)
                db.execute("UPDATE tasks SET lease_until = ? WHERE id = ?", (deadline, task_id))
                self.event(db, task_id, "heartbeat", task["attempts"], task["worker"])
                return deadline
            return self.release(db, task, "completed" if action == "complete" else "attempt_failed")


def demo():
    with tempfile.TemporaryDirectory(prefix="devrelay-demo-") as folder:
        now = [1000]
        queue = Queue(Path(folder) / "demo.sqlite3", lambda: now[0])
        queue.add("sample-a", "Check synthetic inventory")
        queue.add("sample-b", "Review synthetic checklist")
        first = queue.claim("demo-worker", 5)
        queue.update(first["id"], first["token"], "heartbeat", 10)
        now[0] += 10
        second = queue.claim("demo-worker")
        queue.update(second["id"], second["token"], "fail")
        while (task := queue.claim("demo-worker")) is not None:
            queue.update(task["id"], task["token"], "complete")
        return {"tasks": queue.list(), "events": queue.history()}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--db", type=Path, default=Path("devrelay.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("status", "recover", "report", "demo"):
        commands.add_parser(name)
    dashboard = commands.add_parser("dashboard", help="Observe an existing queue in a local browser")
    dashboard.add_argument("--port", type=int, default=8765, help="Local port (0 chooses a free port)")
    dashboard.add_argument("--details", action="store_true", help="Show task IDs and titles locally")
    listing = commands.add_parser("list")
    listing.add_argument("--state", choices=STATES)
    history = commands.add_parser("history")
    history.add_argument("--task", help="Only return events for this task ID")
    show = commands.add_parser("show")
    show.add_argument("id")
    add = commands.add_parser("add")
    add.add_argument("id")
    add.add_argument("title")
    add.add_argument("--max-attempts", type=int, default=3)
    claim = commands.add_parser("claim")
    claim.add_argument("worker")
    claim.add_argument("--lease-seconds", type=int, default=60)
    for name in ("heartbeat", "complete", "fail"):
        command = commands.add_parser(name)
        command.add_argument("id")
        command.add_argument("--token-stdin", action="store_true", required=True,
                             help="Read the claim token from one line of standard input")
        if name == "heartbeat":
            command.add_argument("--lease-seconds", type=int, default=60)
    args = parser.parse_args(argv)
    try:
        if args.command == "dashboard":
            from devrelay_dashboard import serve
            serve(args.db, args.port, args.details)
            return 0
        elif args.command == "demo":
            result = demo()
        else:
            queue = Queue(args.db)
            if args.command == "add":
                result = {"created": queue.add(args.id, args.title, args.max_attempts)}
            elif args.command == "list":
                result = queue.list(args.state)
            elif args.command == "history":
                result = queue.history(args.task)
            elif args.command == "show":
                result = queue.show(args.id)
            elif args.command == "status":
                result = queue.status()
            elif args.command == "report":
                result = queue.report()
            elif args.command == "recover":
                result = queue.recover()
            elif args.command == "claim":
                result = queue.claim(args.worker, args.lease_seconds)
            else:
                token = input().strip()
                result = queue.update(args.id, token, args.command,
                                      getattr(args, "lease_seconds", 60))
    except (ValueError, EOFError, OSError, sqlite3.Error) as error:
        parser.exit(1, f"devrelay: {error}\n")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
