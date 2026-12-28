"""Connect a local explorer to the optional installed Flutter transports."""

import sys
import threading


class _Session:
    stdlib_explorer = True

    def __init__(self, explorer):
        self.explorer = explorer
        self.lock = threading.Lock()

    def respond(self, message):
        if not isinstance(message, dict):
            return {"error": "Expected an explorer request."}
        opening = message == {"action": "open"}
        # Several tabs can share a link. Never queue a second invocation.
        if not self.lock.acquire(blocking=False):
            reply = {"error": "Another request is running. Wait for it to finish."}
        else:
            try:
                reply = self.explorer.request(
                    {"action": "inventory"} if opening else message
                )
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

    try:
        session = _Session(Explorer(target))
        if web:
            return runtime.web(session, no_open=bool(args))
        return runtime.desktop(session)
    except (runtime.Unsupported, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
