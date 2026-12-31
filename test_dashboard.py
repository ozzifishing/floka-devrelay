from contextlib import contextmanager
import hashlib
import http.client
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from devrelay import Queue
from devrelay_dashboard import make_server, snapshot, PAGE_SIZE


@contextmanager
def running_server(path, details=False):
    with make_server(path, port=0, details=details) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join(timeout=5)


def request(port, path="/", method="GET", headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read().decode("utf-8")
    finally:
        connection.close()


class DashboardTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.path = Path(folder) / "queue.sqlite3"
        self.queue = Queue(self.path, lambda: 100)
        self.queue.add("private-task", '<script>alert("x")</script>')
        self.task = self.queue.claim("private-worker", 1)

    def test_readonly_snapshot_reports_expiration_and_digest_unchanged(self):
        before = hashlib.sha256(self.path.read_bytes()).digest()
        result = snapshot(self.path, details=True, clock=lambda: 101)
        self.assertEqual(result["counts"]["leased"], 1)
        self.assertEqual(result["expired_leases"], 1)
        self.assertEqual(result["claimable"], 1)
        self.assertEqual(result["tasks"][0]["expired"], 1)
        self.assertEqual(hashlib.sha256(self.path.read_bytes()).digest(), before)
        self.assertNotIn(self.task["token"], json.dumps(result))
        self.assertNotIn("private-worker", json.dumps(result))

    def test_default_dashboard_and_json_are_aggregate_only(self):
        with running_server(self.path) as port:
            status, headers, html = request(port)
            self.assertEqual(status, 200)
            self.assertEqual(headers["Cache-Control"], "no-store")
            self.assertEqual(headers["X-Frame-Options"], "DENY")
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            self.assertIn("Task details hidden", html)
            self.assertNotIn("private-task", html)
            status, _, body = request(port, "/api/status")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["event_counts"]["claimed"], 1)
            for value in ("private-task", "private-worker", self.task["token"], "alert"):
                self.assertNotIn(value, body)

    def test_details_escaped_and_aggregate_api_stays_private(self):
        with running_server(self.path, details=True) as port:
            status, _, body = request(port, "/?state=leased")
            self.assertEqual(status, 200)
            self.assertIn("private-task", body)
            self.assertIn("&lt;script&gt;", body)
            self.assertNotIn('<script>alert("x")</script>', body)
            self.assertNotIn(self.task["token"], body)
            self.assertNotIn("private-worker", body)
            self.assertNotIn("private-task", request(port, "/api/status")[2])
            self.assertIn("No matching tasks", request(port, "/?state=completed")[2])

    def test_rejects_nonlocal_hosts_cross_site_and_writes(self):
        with running_server(self.path) as port:
            self.assertEqual(request(port, headers={"Host": "not-local.example"})[0], 403)
            self.assertEqual(request(port, headers={"Sec-Fetch-Site": "cross-site"})[0], 403)
            self.assertEqual(request(port, headers={"Origin": "https://not-local.example"})[0], 403)
            self.assertEqual(request(port, method="POST")[0], 405)
            self.assertEqual(request(port, "/../path")[0], 404)
            self.assertEqual(request(port, "/?state=unknown")[0], 400)
            self.assertEqual(request(port, "/?page=0")[0], 400)
            self.assertEqual(request(port, "/?state=queued&state=failed")[0], 400)
            self.assertEqual(self.queue.show("private-task")["state"], "leased")

    def test_pagination(self):
        for i in range(PAGE_SIZE + 1):
            self.queue.add(str(i), "sample")
        first = snapshot(self.path, state="queued", details=True)
        second = snapshot(self.path, state="queued", page=2, details=True)
        self.assertEqual(first["pages"], 2)
        self.assertEqual(len(first["tasks"]), PAGE_SIZE)
        self.assertEqual(len(second["tasks"]), 1)
        self.assertEqual(second["tasks"][0]["id"], "0")
        self.assertEqual(snapshot(self.path, page=100, state="queued", details=True)["page"], 2)

    def test_missing_database_is_not_created(self):
        missing = self.path.with_name("missing.sqlite3")
        with self.assertRaises(FileNotFoundError):
            make_server(missing, port=0)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
