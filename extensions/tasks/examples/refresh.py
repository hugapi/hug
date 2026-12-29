"""Installed, local, synthetic two GiB partition recovery exercise."""

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from hug_tasks import Queue, checkpoint

import hug

BLOCK = 8 * 1024 * 1024
COUNT = 64
LEASE = 12


def data(part, index):
    return bytes([part, index]) * (BLOCK // 2)


@hug.task(repeatable=True, retries=2, backoff=0)
def refresh(part: int) -> str:
    path = Path(f"part-{part}")
    start = checkpoint() or 0
    if start:
        Path(f"resumed-{part}").write_text(str(start))
    with open(path, "r+b" if start else "w+b") as stream:
        stream.seek(start * BLOCK)
        for index in range(start, COUNT):
            stream.write(data(part, index))
            stream.flush()
            os.fsync(stream.fileno())
            checkpoint(index + 1)
            hug.progress((index + 1) / COUNT)
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@hug.workflow()
def publish(a: str, b: str, c: str, d: str) -> int:
    hashes = [a, b, c, d]
    for part, digest in enumerate(hashes):
        expected = hashlib.sha256()
        with open(f"part-{part}", "rb") as stream:
            for index in range(COUNT):
                block = data(part, index)
                if stream.read(BLOCK) != block:
                    raise ValueError("Partition mismatch")
                expected.update(block)
            if stream.read(1) or digest != expected.hexdigest():
                raise ValueError("Digest mismatch")
    with open("staged", "x") as stream:
        json.dump(hashes, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.link("staged", "published")
    return 4 * COUNT * BLOCK


@contextmanager
def workers():
    processes = []
    try:
        for _ in range(2):
            processes.append(
                subprocess.Popen(
                    ["hug", "worker", ".", "--once", "--lease", str(LEASE)]
                )
            )
        yield processes
    finally:
        for process in processes:
            if process.poll() is None:
                process.kill()
        for process in processes:
            process.wait(timeout=10)


def exercise():
    if os.name != "posix":
        raise RuntimeError("This interruption test requires POSIX process replacement.")
    Path("app.py").write_text(Path(__file__).read_text())
    Path("pyproject.toml").write_text('[tool.hug.extensions]\nenabled=["hug-tasks"]')
    queue = Queue()
    parts = [queue.submit(refresh, n, idempotency_key=str(n)) for n in range(4)]
    result = queue.submit(publish, *parts, idempotency_key="publish")
    with workers() as interrupted:
        deadline = time.monotonic() + 30
        while not all(
            p.status() == "running" and len(p.progress()) >= 3 for p in parts[:2]
        ):
            if (
                any(p.poll() is not None for p in interrupted)
                or time.monotonic() > deadline
            ):
                raise RuntimeError("Did not observe two active partitions")
            time.sleep(0.01)
    assert all(p.returncode == -signal.SIGKILL for p in interrupted)
    assert not Path("published").exists()
    time.sleep(LEASE + 0.2)
    with workers() as replacements:
        for process in replacements:
            if process.wait(timeout=240):
                raise RuntimeError("Replacement worker failed")
    for part in range(2):
        assert 0 < int(Path(f"resumed-{part}").read_text()) <= COUNT
    attempts = [queue.get(p.id)["attempt"] for p in parts]
    assert attempts == [2, 2, 1, 1], (queue.list(), [p.progress()[-4:] for p in parts])
    if result.status() != "done":
        print(queue.list(), [p.progress()[-4:] for p in parts])
    assert result.result(2) == 2147483648
    assert queue.submit(publish, *parts, idempotency_key="publish").id == result.id
    assert queue.get(result.id)["attempt"] == 1
    assert json.loads(Path("published").read_text()) == [p.result() for p in parts]
    print(
        json.dumps(
            {
                "bytes": result.result(),
                "killed_workers": [p.pid for p in interrupted],
                "replacement_workers": [p.pid for p in replacements],
                "resumed_blocks": [
                    int(Path(f"resumed-{p}").read_text()) for p in (0, 1)
                ],
                "jobs": queue.list(),
                "sha256": json.loads(Path("published").read_text()),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        os.chdir(directory)
        exercise()
