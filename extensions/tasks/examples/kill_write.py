"""Kill the process inside a managed write and verify recovery refuses replay."""

import json
import subprocess
import tempfile
import time
from pathlib import Path

from hug_tasks import Queue

with tempfile.TemporaryDirectory() as directory:
    root = Path(directory)
    (root / "pyproject.toml").write_text('[tool.hug.extensions]\nenabled=["hug-tasks"]')
    (root / "app.py").write_text("""import hug
import os
import time

def append(value:int)->int:
    with open("receipts","a") as receipt:
        print(value,file=receipt,flush=True)
        os.fsync(receipt.fileno())
    with open("written","x"):
        pass
    time.sleep(60)
    return value

@hug.effect(kind="write",default=append)
def store(value:int)->int: ...

@hug.task(repeatable=True,retries=2,backoff=0)
@hug.effects(store)
def commit(value:int)->int:
    return store(value)
""")
    job = subprocess.check_output(
        ["hug", "task", "commit", "21", "--enqueue", "--key", "one"],
        cwd=root,
        text=True,
    ).strip()
    command = ["hug", "worker", ".", "--once", "--lease", "1"]
    with subprocess.Popen(command, cwd=root) as process:
        try:
            deadline = time.monotonic() + 10
            while not (root / "written").is_file():
                if process.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError("Handler did not start")
                time.sleep(0.02)
        finally:
            if process.poll() is None:
                process.kill()
    time.sleep(1.2)
    subprocess.run(command, cwd=root, check=True, timeout=8)
    queue = Queue(root / ".hug-tasks/jobs.sqlite3")
    assert queue.get(job)["state"] == "uncertain"
    assert (root / "receipts").read_text() == "21\n"
    verify = subprocess.run(
        ["hug", "tasks", "retry", job], cwd=root, capture_output=True, check=False
    )
    assert verify.returncode != 0
    queue.reconcile(job, receipt="local verified")
    assert queue.get(job)["state"] == "reconciled"
    print(json.dumps(queue.events(job), indent=2))
