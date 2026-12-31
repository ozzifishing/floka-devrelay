from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from devrelay import Queue, demo


class QueueTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "test.sqlite3"
        self.now = 100
        self.queue = Queue(self.path, lambda: self.now)

    def test_duplicate_id(self):
        self.assertTrue(self.queue.add("a", "sample"))
        self.assertFalse(self.queue.add("a", "sample"))
        with self.assertRaises(ValueError):
            self.queue.add("a", "changed")
        self.assertEqual(len(self.queue.history()), 1)

    def test_atomic_claim(self):
        self.queue.add("a", "sample")
        barrier = Barrier(8, timeout=5)

        def claim(index):
            barrier.wait()
            return self.queue.claim(f"worker-{index}")

        with ThreadPoolExecutor(max_workers=8) as pool:
            claims = [item for item in pool.map(claim, range(8)) if item is not None]
        self.assertEqual(len(claims), 1)
        self.assertEqual(self.queue.list()[0]["attempts"], 1)

    def test_lifecycle(self):
        self.queue.add("a", "sample")
        task = self.queue.claim("worker", 5)
        self.now += 3
        self.assertEqual(self.queue.update("a", task["token"], "heartbeat", 5), 108)
        self.now = 106
        self.assertEqual(self.queue.update("a", task["token"], "complete"), "completed")
        with self.assertRaises(ValueError):
            self.queue.update("a", task["token"], "complete")
        self.assertNotIn("token", self.queue.list()[0])
        self.assertEqual([event["kind"] for event in self.queue.history()],
                         ["added", "claimed", "heartbeat", "completed"])

    def test_lease_expiration_and_recovery(self):
        self.queue.add("a", "sample")
        old = self.queue.claim("worker", 5)
        self.now += 5
        with self.assertRaises(ValueError):
            self.queue.update("a", old["token"], "heartbeat")
        new = self.queue.claim("worker", 5)
        self.assertEqual(new["attempts"], 2)
        self.assertNotEqual(new["token"], old["token"])
        with self.assertRaises(ValueError):
            self.queue.update("a", old["token"], "complete")
        self.assertEqual(self.queue.update("a", new["token"], "complete"), "completed")

    def test_retry_limit(self):
        self.queue.add("a", "sample", 2)
        first = self.queue.claim("worker")
        self.assertEqual(self.queue.update("a", first["token"], "fail"), "queued")
        second = self.queue.claim("worker", 1)
        self.assertEqual(second["attempts"], 2)
        self.now += 1
        self.assertIsNone(self.queue.claim("other"))
        self.assertEqual(self.queue.list()[0]["state"], "failed")

    def test_restart_persistence(self):
        self.queue.add("a", "sample")
        task = self.queue.claim("worker")
        reopened = Queue(self.path, lambda: self.now)
        self.assertEqual(reopened.history(), self.queue.history())
        self.assertEqual(reopened.update("a", task["token"], "complete"), "completed")
        self.assertEqual(self.queue.list()[0]["state"], "completed")

    def test_demo_is_deterministic(self):
        result = demo()
        self.assertEqual(result, demo())
        self.assertEqual([task["state"] for task in result["tasks"]],
                         ["completed", "completed"])

    def test_status_is_read_only_and_distinguishes_expired_leases(self):
        self.queue.add("retry", "sample", 2)
        self.queue.add("last", "sample", 1)
        self.queue.add("waiting", "sample")
        self.queue.claim("worker", 5)
        self.queue.claim("worker", 5)
        self.now += 5
        before = self.queue.history()
        self.assertEqual(self.queue.status(), {
            "counts": {"queued": 1, "leased": 2, "completed": 0, "failed": 0},
            "total": 3, "expired_leases": 2, "claimable": 2,
        })
        self.assertEqual(self.queue.history(), before)
        self.assertEqual(len(self.queue.list("leased")), 2)

    def test_explicit_recovery_is_idempotent(self):
        self.queue.add("retry", "sample", 2)
        self.queue.add("last", "sample", 1)
        self.queue.claim("worker", 5)
        self.queue.claim("worker", 5)
        self.now += 5
        self.assertEqual(self.queue.recover(), {"requeued": 1, "failed": 1})
        self.assertEqual(self.queue.recover(), {"requeued": 0, "failed": 0})
        self.assertEqual(self.queue.show("retry")["state"], "queued")
        self.assertEqual(self.queue.show("last")["state"], "failed")
        self.assertEqual(self.queue.status()["expired_leases"], 0)
        self.assertEqual([e["kind"] for e in self.queue.history("last")],
                         ["added", "claimed", "expired", "failed"])
        with self.assertRaises(ValueError):
            self.queue.show("unknown")
        with self.assertRaises(ValueError):
            self.queue.list("unknown")

    def test_show_and_history_do_not_reveal_token(self):
        self.queue.add("a", "sample")
        claim = self.queue.claim("worker")
        self.assertNotIn("token", self.queue.show("a"))
        self.assertNotIn(claim["token"], json.dumps(self.queue.history("a")))

    def test_report_aggregates_without_private_fields(self):
        self.assertEqual(self.queue.report()["task_counts"]["completed"], 0)
        self.queue.add("private-id", "private-title")
        task = self.queue.claim("private-worker")
        self.queue.update(task["id"], task["token"], "fail")
        task = self.queue.claim("private-worker")
        self.queue.update(task["id"], task["token"], "complete")
        before = self.queue.history()
        report = self.queue.report()
        self.assertEqual(report["task_counts"], {"queued": 0, "leased": 0, "completed": 1, "failed": 0})
        self.assertEqual(report["event_counts"]["claimed"], 2)
        self.assertEqual(report["event_counts"]["attempt_failed"], 1)
        self.assertEqual(self.queue.history(), before)
        encoded = json.dumps(report)
        for private in ("private-id", "private-title", "private-worker", task["token"]):
            self.assertNotIn(private, encoded)


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.db = Path(folder) / "cli.sqlite3"
        self.script = Path(__file__).resolve().with_name("devrelay.py")

    def args(self, *args):
        return [sys.executable, "-B", str(self.script), "--db", str(self.db), *args]

    def run_cli(self, *args, token=None):
        result = subprocess.run(self.args(*args), input=None if token is None else token + "\n",
                                text=True, capture_output=True, timeout=15, check=True)
        return json.loads(result.stdout)

    def test_cli_end_to_end(self):
        self.assertEqual(self.run_cli("add", "one", "Example"), {"created": True})
        self.assertEqual(self.run_cli("status")["claimable"], 1)
        claimed = self.run_cli("claim", "worker")
        self.assertNotIn("token", self.run_cli("show", "one"))
        self.assertEqual(self.run_cli("complete", "one", "--token-stdin", token=claimed["token"]),
                         "completed")
        self.assertEqual(self.run_cli("list", "--state", "completed")[0]["id"], "one")
        self.assertEqual(self.run_cli("history", "--task", "one")[-1]["kind"], "completed")
        self.assertEqual(self.run_cli("report")["event_counts"]["completed"], 1)
        self.assertEqual(self.run_cli("recover"), {"requeued": 0, "failed": 0})
        self.assertIsNone(self.run_cli("claim", "worker"))

    def test_independent_processes_claim_exactly_once(self):
        for i in range(6):
            self.run_cli("add", str(i), "Example")
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(lambda i: self.run_cli("claim", f"worker-{i}"), range(10)))
        claims = [r for r in results if r is not None]
        self.assertEqual(len(claims), 6)
        self.assertEqual(len({r["id"] for r in claims}), 6)
        self.assertEqual(self.run_cli("status")["counts"]["leased"], 6)

    def test_cli_invalid_id_returns_nonzero(self):
        result = subprocess.run(self.args("show", "missing"), text=True, capture_output=True,
                                timeout=15)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Task not found", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
