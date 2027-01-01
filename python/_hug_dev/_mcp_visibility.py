"""Per-connection narrowing of a fixed set of published components."""

from weakref import WeakKeyDictionary

from pydantic import AnyUrl

from hug._check import permit


class Visibility:
    def __init__(self, app, tools):
        self.app = app
        self.tools = tools
        self.entries = {}
        self.initial = set()
        self.guards = {}
        self.hidden = WeakKeyDictionary()
        self.titles = {
            t.name: app._metadata["tool", t.name].get("title") for t in tools
        }
        for tool in tools:
            self.add("tool", tool.name, tool)

    def add(self, kind, name, item):
        registration = ("resource" if kind == "template" else kind, name)
        owner = self.app._owners.get(registration, self.app)._current
        info = (item.meta or {}).get("hug", {})
        # Use the same normalized URI as the SDK lookup table. Registration
        # flags refer to the literal spelling in the application.
        if kind == "resource":
            name = str(item.uri)
        # A child also knows its component by the name used before mounting.
        aliases = {name, registration[1]}
        local = aliases | {self.app._names.get(registration, name)}
        if kind == "resource":
            local |= {str(AnyUrl(uri)) for uri in local}
        self.entries[kind, name] = owner, info, aliases, local
        self.guards[kind, name] = self.app._guards.get(registration, ())
        if (*registration, info.get("version")) in self.app._hidden:
            self.initial.add((kind, name))

    def visible(self, session, item):
        from mcp import types

        if isinstance(item, types.ResourceTemplate):
            return self.allows(session, item.uriTemplate, "template")
        if isinstance(item, types.Resource):
            return self.allows(session, str(item.uri), "resource")
        return self.allows(session, item.name, "prompt")

    def permitted(self, name, kind="tool"):
        """Ask the checks each time, as for a route. Only True permits."""
        try:
            permit((*self.app.requires, *self.guards.get((kind, name), ())))
        except PermissionError:
            return False
        return True

    def allows(self, session, name, kind="tool"):
        if (kind, name) in self.hidden.get(session, self.initial):
            return False
        return self.permitted(name, kind)

    def listed(self, session):
        return [t for t in self.tools if self.allows(session, t.name)]

    async def tools_for(self, session, owner):
        return [
            t.model_copy(update={"title": self.titles[t.name]}, deep=True)
            for t in self.listed(session)
            if owner is self.app._current or self.entries["tool", t.name][0] is owner
        ]

    async def change(self, session, owner, action, names, tags, keys, components):
        if components is not None and components - {
            "tool",
            "template",
            "resource",
            "prompt",
        }:
            raise ValueError("Unknown MCP component type")
        selected = set()
        for (kind, name), (source, info, aliases, local) in self.entries.items():
            if owner is not self.app._current:
                if source is not owner:
                    continue
                aliases = local
            if (
                (components is None or kind in components)
                and (names is None or not aliases.isdisjoint(names))
                and (tags is None or not tags.isdisjoint(info.get("tags", ())))
                and (
                    keys is None
                    or any(
                        f"{kind}:{alias}@{info.get('version', '')}" in keys
                        for alias in aliases
                    )
                )
            ):
                selected.add((kind, name))
        before = self.hidden.get(session, self.initial)
        if action == "reset":
            after = (before - selected) | (self.initial & selected)
        elif action == "show":
            after = before - selected
        elif action == "hide":
            after = before | selected
        else:
            raise ValueError("Unknown visibility operation")
        if after != before:
            self.hidden[session] = after
            changed = {kind for kind, _ in before ^ after}
            if "tool" in changed:
                await session.send_tool_list_changed()
            if "prompt" in changed:
                await session.send_prompt_list_changed()
            if changed & {"resource", "template"}:
                await session.send_resource_list_changed()
