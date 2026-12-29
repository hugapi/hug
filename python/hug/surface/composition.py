"""Resolve explicit group changes against an inert, validated surface tree."""

import re
from copy import deepcopy


def _index(model):
    groups = {"@root": model["root"]}
    owners = {}
    parents = {}

    def visit(layout, parent):
        for child in layout["children"]:
            parents[id(child)] = layout
            key = child.get("key")
            if key and parent:
                owners[key] = parent
            if child["kind"] in ("row", "column"):
                if key:
                    groups[key] = child
                visit(child, key)

    visit(model["root"], "@root")
    return groups, owners, parents


def placement_choices(model):
    """Return movable keys and their direct named parents for Studio."""
    groups, owners, _ = _index(model)
    return {"groups": list(groups), "parents": owners}


def _valid(key):
    return isinstance(key, str) and bool(re.fullmatch("[a-zA-Z0-9_-]+", key))


def _resolve(groups, owners, parents, placements):
    nodes = {
        child.get("key"): child
        for layout in groups.values()
        for child in layout["children"]
        if child.get("key")
    }
    for key, (source, target) in placements.items():
        if owners.get(key) != source or target not in groups:
            raise ValueError(
                f"Reset placements. Check the original group and destination for {key}."
            )
        parents[id(nodes[key])] = groups[target]

    # Follow actual parent links, including anonymous ancestors. Check the
    # entire proposed graph before detaching even one node.
    depths = {}
    for child in parents:
        path = {}
        item = child
        while item in parents and item not in depths:
            if item in path:
                raise ValueError("Cannot move a group into itself or a descendant.")
            path[item] = None
            item = id(parents[item])
        depth = depths.get(item, 0)
        # Include the descendants of each moved layout.
        if depth + len(path) > 100:
            raise ValueError("Keep group changes within 100 levels")
        for item in reversed(path):
            depth += 1
            depths[item] = depth
    return nodes


def _apply_placements(model, placements, stale=None, *, additions=None):
    """Update parent links together. A stale move invalidates the batch."""
    if not isinstance(placements, dict):
        raise TypeError("Expected placements by component key")
    for key, edge in placements.items():
        if not (
            _valid(key)
            and isinstance(edge, list)
            and len(edge) == 2
            and all(parent == "@root" or _valid(parent) for parent in edge)
            and edge[0] != edge[1]
        ):
            raise ValueError(
                "Choose an original and a different destination group for each component"
            )
    if not isinstance(additions, dict) or not all(
        _valid(key) and value in ("row", "column") for key, value in additions.items()
    ):
        raise ValueError("Use a unique name and row or column for each new group")
    if not placements and not additions:
        return

    def keys(node):
        yield node.get("key")
        for child in node["children"]:
            yield from keys(child)

    root = model["root"]
    added = []
    try:
        if set(additions).intersection(keys(root)):
            raise ValueError(
                "New group names must not duplicate existing component keys"
            )
        for key in sorted(additions):
            added.append({"kind": additions[key], "key": key, "children": []})
        root["children"].extend(added)
        groups, owners, parents = _index(model)
        nodes = _resolve(groups, owners, parents, placements)
    except ValueError as error:
        if added:
            del root["children"][-len(added) :]
        if stale is None:
            raise
        stale.append(str(error))
        return
    for source in {edge[0] for edge in placements.values()}:
        children = groups[source]["children"]
        children[:] = [
            child for child in children if child.get("key") not in placements
        ]
    # Stable even when a JSON writer sorts object properties.
    for key in sorted(placements):
        target = placements[key][1]
        groups[target]["children"].append(nodes[key])


def place(model, style, key, destination, *, create=None):
    """Propose a new style with a keyed component at the end of a group.

    Both inputs stay untouched. Review the resulting style before saving it.
    """
    from . import apply_style, child_orders, validate

    if create is not None and not _valid(destination):
        raise ValueError(
            "Use letters A-Z, digits, underscores or hyphens for a new group key"
        )
    if not _valid(key) or not (destination == "@root" or _valid(destination)):
        raise ValueError("Choose a component and destination")
    validate(model)
    proposed = deepcopy(style)
    current = apply_style(deepcopy(model), proposed)
    groups, owners, _ = _index(current)
    if create is not None:
        if (
            create not in ("row", "column")
            or not _valid(destination)
            or destination in groups
        ):
            raise ValueError("Choose a new group key and row or column")
        proposed.setdefault("groups", {})[destination] = create
        groups[destination] = {"children": []}
    if key not in owners or destination not in groups or destination == owners[key]:
        raise ValueError("Choose a component and a different named group")
    origin = _index(model)[1].get(key, "@root")
    placements = proposed.setdefault("placements", {})
    if origin == destination:
        placements.pop(key)
    else:
        placements[key] = [origin, destination]
    if not placements:
        del proposed["placements"]

    # Existing sibling edits are independent. Preserve relative order at
    # both ends and encode only deviations from the new default order.
    plain = deepcopy(model)
    _apply_placements(plain, placements, additions=proposed.get("groups", {}))
    defaults = child_orders(plain)
    orders = proposed.setdefault("orders", {})
    affected = [owners[key], destination]
    if create and owners[key] != "@root":
        affected.append("@root")
    for parent in affected:
        keys = [
            child["key"]
            for child in groups[parent]["children"]
            if child.get("key") and child["key"] != key
        ]
        if parent == destination:
            keys.append(key)
        if create and parent == "@root":
            keys.append(destination)
        if len(keys) > 1 and keys != defaults[parent]:
            orders[parent] = keys
        else:
            orders.pop(parent, None)
    if not orders:
        del proposed["orders"]
    apply_style(deepcopy(model), proposed)
    return proposed
