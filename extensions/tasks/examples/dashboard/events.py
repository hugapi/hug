"""Private loopback demo. Replace the synthetic HTTP identity before real use."""

import json
from collections.abc import Iterator
from contextlib import closing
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
    with closing(_controls().follow(_actor, job, offset=offset)) as stream:
        try:
            first = next(stream, None)
        except ValueError:
            raise hug.InputError(
                "offset", "Use zero or an offset from this job."
            ) from None
        if first is None:
            return
        yield _update(first)
        for event in stream:
            yield _update(event)


def _update(event):
    return Update(event["offset"], event["kind"], event["fraction"])


@hug.mcp()
def history(job: str, offset: int = 0) -> list[Update]:
    """Read one page without waiting. Resume after the last complete event."""
    view = _controls()
    try:
        lines = view.event_lines("observer", job, offset=offset)
    except ValueError:
        raise hug.InputError("offset", "Use zero or an offset from this job.") from None
    return [_update(json.loads(line)) for line in lines]


@hug.mcp()
def watch(job: str) -> str:
    """Report progress to the local observer without releasing the task result."""
    view = _controls()
    with closing(view.follow("observer", job)) as stream:
        for event in stream:
            if event["fraction"] is not None:
                hug.progress(event["fraction"])
    return view.request("observer", "inspect", job)["state"]
