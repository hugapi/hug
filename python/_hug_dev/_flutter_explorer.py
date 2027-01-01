"""Connect a local explorer to the optional installed Flutter transports."""

import sys
import threading

from ._doc_label import parts
from ._launcher import Launcher


class _Session:
    stdlib_explorer = True

    def __init__(self, explorer, *, workspace=None):
        self.adaptation = None
        self.workspace = workspace
        from copy import copy

        from ._explorer import Explorer

        # The local adapter owns display policy. Leave any shared caller's
        # projection settings untouched, including service-side defaults.
        if type(explorer) is Explorer and not explorer.local_results:
            explorer = copy(explorer)
            explorer.local_results = True
        self.explorer = explorer
        self.lock = threading.Lock()
        self.launcher = Launcher()

    def _catalog(self, message):
        from . import _distributions
        from ._explorer import Explorer

        if message == {"action": "packages"}:
            return {"packages": _distributions.discover("")}
        target = message.get("target")
        if (
            set(message) != {"action", "target"}
            or type(target) is not str
            or not target.isidentifier()
            or (target != "stdlib" and target in sys.stdlib_module_names)
        ):
            return {"error": "Choose the standard library or an installed package."}
        try:
            explorer = Explorer(target, local_results=True)
        except ValueError as exc:
            return {"error": str(exc)[:500]}
        inventory = explorer.request({"action": "inventory"})
        if "error" not in inventory:
            self.explorer = explorer
            self.adaptation = None
        return dict(inventory, workspace=True)

    def respond(self, message):
        if not isinstance(message, dict):
            return {"error": "Expected an explorer request."}
        opening = message == {"action": "open"}
        # A private browser may stop a blocked worker from a second request.
        if self.workspace is not None and message == {
            "action": "workspace",
            "request": {"op": "stop"},
        }:
            return self.workspace.request(message["request"])
        # Several tabs can share a link. Never queue a second invocation.
        if not self.lock.acquire(blocking=False):
            reply = {"error": "Another request is running. Wait for it to finish."}
        else:
            try:
                if self.workspace is not None and message.get("action") in (
                    "launcher",
                    "create_project",
                ):
                    return self.launcher.respond(message)
                if self.workspace is not None and message.get("action") in (
                    "packages",
                    "catalog",
                ):
                    return self._catalog(message)
                if self.workspace is not None and message.get("action") in (
                    "adapt",
                    "save_adapt",
                ):
                    from ._flutter_adapt import Adaptation

                    if self.adaptation is None:
                        self.adaptation = Adaptation()
                    reply = self.adaptation.respond(self.explorer.current, message)
                    if "saved" in reply:
                        self.launcher.remember(reply["saved"], reply["function"])
                    return reply
                if message.get("action") == "workspace":
                    request = message.get("request")
                    if (
                        self.workspace is None
                        or set(message) != {"action", "request"}
                        or not isinstance(request, dict)
                    ):
                        return {"error": "Open a local object workspace first."}
                    # Graphical calls always start from a described selection.
                    # The owning worker rechecks the exact callable or overload.
                    if request.get("op") in ("call", "invoke") and (
                        not isinstance(request.get("revision"), str)
                        or not request["revision"]
                    ):
                        return {
                            "ok": False,
                            "error": "Load the current inputs and review the call again.",
                        }
                    reply = self.workspace.request(request)
                    if request.get("op") == "save_function" and "saved" in reply:
                        self.launcher.remember(reply["saved"], request.get("name"))
                    return reply
                if opening or message.get("action") == "describe":
                    self.adaptation = None
                reply = self.explorer.request(
                    {"action": "inventory"} if opening else message
                )
                if opening and self.workspace is not None:
                    reply = dict(reply, workspace=True)
                if message.get("action") == "describe" and "symbols" in reply:
                    # Keep raw catalog documentation intact for inspection.
                    symbols = []
                    for symbol in reply["symbols"]:
                        doc, examples = parts(symbol["doc"])
                        symbols.append(dict(symbol, doc=doc, doc_examples=examples))
                    reply = dict(reply, symbols=symbols)
            except Exception:  # noqa: BLE001 - never replay or expose an internal failure
                reply = {"error": "Request failed. Check the outcome before retrying."}
            finally:
                self.lock.release()
        return {"explorer": reply} if opening else reply


def launch(web: bool, target: str, args: list[str]) -> int:
    if args and not (web and args == ["--no-open"]):
        print(
            "Usage: hug web [--no-open] TARGET" if web else "Usage: hug ui TARGET",
            file=sys.stderr,
        )
        return 2
    try:
        from hug_flutter import runtime
    except ImportError:
        print(
            "Install the matching hug-flutter wheel to open this explorer.",
            file=sys.stderr,
        )
        return 2
    from hug._explorer import Explorer
    from hug._workspace import Workspace

    try:
        explorer = Explorer(target, local_results=True)
        workspace = Workspace()
        try:
            session = _Session(explorer, workspace=workspace)
            if web:
                return runtime.web(session, no_open=bool(args))
            return runtime.desktop(session)
        finally:
            workspace.close()
    except (runtime.Unsupported, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
