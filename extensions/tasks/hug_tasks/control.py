"""Explicit application-owned access to one queue via ordinary Hug functions."""

from .queue import Future


class Controls:
    def __init__(self, queue, *, authorize, project_result=None):
        self.queue = queue
        self.authorize = authorize
        self.project_result = project_result

    def list(self, actor):
        """Only advertise jobs the caller may both discover and inspect."""
        return [
            job
            for job in self.queue.list()
            if self.authorize(actor, "list", job["id"]) is True
            and self.authorize(actor, "inspect", job["id"]) is True
        ]

    def run(self, actor, job: str) -> bool:
        """Claim only this job on the trusted worker. Never accept code or inputs."""
        if self.authorize(actor, "run", job) is not True:
            raise PermissionError("Task access denied")
        self.queue.get(job)
        return self.queue.run_one({job})

    def request(self, actor, action, job):
        """Supply actor from trusted application context, never a form parameter."""
        if (
            action
            not in {
                "inspect",
                "events",
                "result",
                "cancel",
                "retry",
                "dependencies",
                "schedule",
                "resume",
            }
            or self.authorize(actor, action, job) is not True
        ):
            raise PermissionError("Task access denied")
        row = self.queue.get(job)
        if action == "inspect":
            return {
                key: row[key] for key in ("id", "name", "state", "attempt", "cancelled")
            }
        if action == "dependencies":
            return [
                self.request(actor, "inspect", parent)
                for parent in self.queue.dependencies(job)
                if self.authorize(actor, "inspect", parent) is True
            ]
        if action == "schedule":
            return self.queue.schedule(job)
        if action == "resume":
            self.queue.resume(job)
            return True
        if action == "events":
            return self.queue.events(job)
        if action == "result":
            if self.project_result is None:
                raise PermissionError("No public result projection")
            return self.project_result(actor, Future(self.queue, job).result(0))
        if action == "cancel":
            return self.queue.cancel(job)
        self.queue.retry(job)
        return True

    def follow(self, actor, job, *, offset=0, interval=0.2):
        """Replay and follow redacted history. Recheck access before each event."""
        import time

        if type(offset) is not int or offset < 0 or not interval > 0:
            raise ValueError("Choose a valid event offset and positive interval")
        while True:
            events = self.request(actor, "events", job)
            for event in events[offset:]:
                if self.authorize(actor, "events", job) is not True:
                    raise PermissionError("Task access denied")
                offset += 1
                yield dict(event, offset=offset)
            if events and events[-1]["kind"] in {
                "done",
                "failed",
                "incompatible",
                "reconciled",
                "uncertain",
                "blocked",
                "cancelled",
            }:
                return
            time.sleep(interval)
