"""One fixed public page at a time. Protected sessions never enter this router."""

import secrets
from collections import deque

from . import _native, _pages, _worker


class Navigation:
    def __init__(self, session_type, entries, site, aw, *, style=None):
        self.style = style
        self.session_type = session_type
        self.entries = entries
        self.aw = aw
        self.routes = {
            entry.name: entry
            for entry in entries
            if entry.kind == "page"
            and not entry.template
            and not entry.provide
            and "{" not in entry.name
        }
        self.menu, accent, font, spacing = site or ((), None, None, None)
        self.theme = {"accent": accent, "font": font, "spacing": spacing}
        self.history = deque(maxlen=100)
        self.pages = {}

    def build(self, route):
        _native.check_route(route, "page", None)
        if _worker.shape(self.routes[route].function).parameters:
            raise ValueError("Choose a parameterless public page.")
        page = self.session_type()
        page.links = set()
        page.success_paths = {}

        def link(text, path):
            item = {"kind": "link", "text": text}
            if path in self.routes:
                try:
                    _native.check_route(path, "page", None)
                except _native.PlanError:
                    return item
                item["path"] = path
                page.links.add(path)
            return item

        page.link = link
        page.menu = [link(text, path) for text, path in self.menu]
        build = _pages.describe(
            self.routes[route].function,
            self.aw,
            _worker._handler,
            desktop=True,
            destinations=self.entries,
            row_edits=True,
            success_paths=page.success_paths,
            widget_host=getattr(page, "widget_host", None),
        )
        page.root = page.component(build())
        for destination in page.success_paths.values():
            target = self.routes.get(destination)
            if (
                target is None
                or destination == route
                or _worker.shape(target.function).parameters
            ):
                raise ValueError(
                    "Choose another public fixed page for navigate_on_success."
                )
        if self.style:
            self.style(page.root, self.routes[route].function.__name__)
        return page

    def open(self, route):
        if route not in self.pages:
            self.pages[route] = self.build(route)
        self.route = route
        # Revisit the same cached draft, but retire its previous dispatch token.
        self.view = secrets.token_hex(16)
        return self.pages[route]

    def describe(self):
        page = self.pages[self.route]
        return {
            "root": page.root,
            "navigation": {
                "route": self.route,
                "view": self.view,
                "back": bool(self.history),
                "menu": page.menu,
                "theme": self.theme,
            },
        }

    def respond(self, message):
        if message == {"action": "open"}:
            return self.describe()
        if type(message) is not dict or message.get("view") != self.view:
            return {"error": "The active page changed. Reopen the app."}
        data = message.copy()
        del data["view"]
        page = self.pages[self.route]
        if data.get("action") in ("read", "submit", "lookup"):
            result = page.respond(data)
            if data.get("action") == "submit" and "result" in result:
                destination = page.success_paths.get(data["id"])
                if destination:
                    page.links.add(destination)
                    result["next_page"] = destination
            return result
        if data == {"action": "back"} and self.history:
            self.open(self.history.pop())
            return self.describe()
        if (
            data.get("action") == "navigate"
            and set(data) == {"action", "path"}
            and type(data["path"]) is str
            and data["path"] in page.links
        ):
            previous = self.route
            if data["path"] != previous:
                try:
                    self.open(data["path"])
                except Exception:  # noqa: BLE001 - never return a page exception
                    return {"error": "Could not open that page. Check the application."}
                self.history.append(previous)
            return self.describe()
        return {"error": "Choose a link on the current page."}
