from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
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


if __name__ == "__main__":
    unittest.main()
