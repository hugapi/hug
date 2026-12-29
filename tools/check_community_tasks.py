"""Run inside the disposable project created by check_community.py --tasks."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest import TestCase

from hug_tasks import Controls, Queue

import hug


def main():
    # Observe both live jobs before allowing either to finish.
    ready = Barrier(3, timeout=10)
    resume = Event()
    completed = []
    second_reads = []

    def partitions(n):
        yield n
        second_reads.append(n)
        yield n

    @hug.task()
    @hug.meter_demo()
    def sample(n: int):
        total = 0
        for index, part in enumerate(hug.progress(partitions(n))):
            total += part
            if index == 0:
                sample.measure(part, 4)
                ready.wait()
                if not resume.wait(10):
                    raise TimeoutError
        completed.append(n)
        return {"public": total, "private": "withheld"}

    def submit(owner, n):
        queue = Queue.provision(f"{owner}.db", principal=owner)
        job = queue.submit(sample, n, idempotency_key="sample")

        def authorize(actor, action, key):
            return (
                actor == owner
                and key == job.id
                and action in {"events", "result", "cancel", "inspect", "list"}
            )

        return job, Controls(
            queue,
            authorize=authorize,
            project_result=lambda actor, result: result["public"],
        )

    first, north = submit("north", 1)
    second, south = submit("south", 2)
    with ThreadPoolExecutor(max_workers=2) as pool:
        workers = [pool.submit(job.queue.drain) for job in (first, second)]
        try:
            ready.wait()
            for job, view, owner, other, fraction in (
                (first, north, "north", "south", 0.25),
                (second, south, "south", "north", 0.5),
            ):
                assert job.status() == "running"
                (row,) = view.activity(owner)
                assert row["id"] == job.id and row["fraction"] == fraction
                assert not view.activity(other)
                for action in ("events", "cancel", "result"):
                    with TestCase().assertRaises(PermissionError):
                        view.request(other, action, job.id)
            north.request("north", "cancel", first.id)
        finally:
            resume.set()
        for worker in workers:
            worker.result(timeout=10)

    assert first.status() == "cancelled" and completed == [2]
    assert second_reads == [2], "Cancelled worker consumed another partition"
    assert south.request("south", "result", second.id) == 4
    for job, view, actor, expected in (
        (first, north, "north", [0.25]),
        (second, south, "south", [0.5, 1]),
    ):
        events = list(view.follow(actor, job.id))
        assert [e["fraction"] for e in events if e["kind"] == "progress"] == expected
        assert list(view.follow(actor, job.id, offset=1)) == events[1:]
        assert "Processing a partition" not in repr(events) and "withheld" not in repr(
            events
        )
    print("Community task progress, cancellation and replay passed")


if __name__ == "__main__":
    main()
