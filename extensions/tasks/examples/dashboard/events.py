"""Private loopback demo. Replace the synthetic HTTP identity before real use."""

from collections.abc import Iterator
from dataclasses import dataclass

from board import _controls

import hug


def _observer(request):
    if request.authorization != "synthetic-observer":
        raise PermissionError("Observer required")
    return "observer"


@dataclass
class Update:
    offset: int
    kind: str
    fraction: float | None


@hug.stream("/events", format="sse", provide={"_actor": _observer})
def events(job: str, offset: int = 0, *, _actor) -> Iterator[Update]:
    """Follow one authorized job after the last complete event."""
    for event in _controls().follow(_actor, job, offset=offset):
        yield Update(event["offset"], event["kind"], event["fraction"])


@hug.mcp()
def watch(job: str) -> str:
    """Report progress to the local observer without releasing the task result."""
    view = _controls()
    for event in view.follow("observer", job):
        if event["fraction"] is not None:
            hug.progress(event["fraction"])
    return view.request("observer", "inspect", job)["state"]
