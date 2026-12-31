"""Replay public v1 interactions through a disposable Textual app and Flutter's pool."""

import asyncio
import runpy
import sys
from pathlib import Path

from textual.app import App
from textual.widgets import Static

from hug import ui


def trace(host, keys):
    root = host.respond({"action": "open"})["root"]
    try:
        for key in keys:
            root = host.respond(
                {
                    "action": "change",
                    "session": root["session"],
                    "revision": root["revision"],
                    "id": key,
                    "payload": {},
                }
            )["root"]
            yield root["revision"], list(labels(root["tree"]))
    finally:
        host.respond({"action": "dispose", "session": root["session"]})
        host.close()


def labels(node):
    if node["kind"] == "display":
        yield node["label"].strip()
    for child in node["children"]:
        yield from labels(child)


class Trial(App):
    def compose(self):
        yield Static(markup=False)


async def main():
    for example, name, keys, expected in [
        ("composed_calculator", "classic", "12+3=", "15"),
        ("household_dial", "home", ["Read", "end"], "Choose a ritual to start"),
    ]:
        folder = Path(__file__).resolve().parents[2] / "examples" / example
        sys.path.insert(0, str(folder))
        view = runpy.run_path(str(folder / "app.py"))[name]
        sys.path.pop(0)
        reference = list(trace(ui.windows(view), keys))
        async with Trial().run_test() as pilot:
            for outcome, other in zip(
                trace(ui.session(view), keys), reference, strict=True
            ):
                assert outcome == other
                pilot.app.query_one(Static).update(" ".join(other[1]))
                await pilot.pause()
            assert expected in reference[-1][1]
            print(example, reference)


if __name__ == "__main__":
    asyncio.run(main())
