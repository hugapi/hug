"""Explicit application-owned access to one queue via ordinary Hug functions."""

from .queue import Future


class Controls:
    def __init__(self, queue, *, authorize, project_result=None):
        self.queue = queue
        self.authorize = authorize
        self.project_result = project_result

    def request(self, actor, action, job):
        """Supply actor from trusted application context, never a form parameter."""
        if (
            action not in {"inspect", "events", "result", "cancel", "retry"}
            or self.authorize(actor, action, job) is not True
        ):
            raise PermissionError("Task access denied")
        row = self.queue.get(job)
        if action == "inspect":
            return {
                key: row[key] for key in ("id", "name", "state", "attempt", "cancelled")
            }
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
