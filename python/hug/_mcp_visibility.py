"""Per-connection narrowing of a fixed set of published components."""

from weakref import WeakKeyDictionary


class Visibility:
    def __init__(self, app, tools):
        self.app = app
        self.tools = tools
        self.entries = {}
        self.initial = set()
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
        self.entries[kind, name] = owner, info
        if (*registration, info.get("version")) in self.app._hidden:
            self.initial.add((kind, name))

    def visible(self, session, item):
        from mcp import types

        if isinstance(item, types.ResourceTemplate):
            return self.allows(session, item.uriTemplate, "template")
        if isinstance(item, types.Resource):
            return self.allows(session, str(item.uri), "resource")
        return self.allows(session, item.name, "prompt")

    def allows(self, session, name, kind="tool"):
        return (kind, name) not in self.hidden.get(session, self.initial)

    def listed(self, session):
        return [t for t in self.tools if self.allows(session, t.name)]

    async def change(self, session, owner, action, names, tags, keys, components):
        if action == "list":
            return [
                t.model_copy(update={"title": self.titles[t.name]}, deep=True)
                for t in self.listed(session)
                if owner is self.app._current
                or self.entries["tool", t.name][0] is owner
            ]
        if components is not None and components - {
            "tool",
            "template",
            "resource",
            "prompt",
        }:
            raise ValueError("Unknown MCP component type")
        selected = set()
        for (kind, name), (source, info) in self.entries.items():
            if owner is not self.app._current and source is not owner:
                continue
            if (
                (components is None or kind in components)
                and (names is None or name in names)
                and (tags is None or not tags.isdisjoint(info.get("tags", ())))
                and (keys is None or f"{kind}:{name}@{info.get('version', '')}" in keys)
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
