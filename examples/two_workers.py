"""A runnable, temporary-DB example of two cooperating worker threads."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from devrelay import Queue


def main():
    with TemporaryDirectory(prefix="devrelay-workers-") as folder:
        path = Path(folder) / "queue.sqlite3"
        queue = Queue(path)
        for i in range(4):
            queue.add(f"sample-{i}", "Review synthetic checklist")
        ready = Barrier(2, timeout=10)

        def worker(name):
            local = Queue(path)
            first = local.claim(name, 60)
            ready.wait()
            handled = []
            # Real workers substitute their own idempotent work; this is a simulation.
            task = first
            while task is not None:
                local.update(task["id"], task["token"], "complete")
                handled.append(task["id"])
                task = local.claim(name, 60)
            return {"worker": name, "completed": handled}

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(worker, ("worker-one", "worker-two")))
        status = queue.status()
        assert status["counts"]["completed"] == 4
        assert len({task for result in results for task in result["completed"]}) == 4
        print(json.dumps({"workers": results, "status": status}, indent=2))


if __name__ == "__main__":
    main()
