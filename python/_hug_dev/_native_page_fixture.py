"""Check a linked Flutter form/table contract in one isolated session."""

from . import _page_case, _pages, _worker
from ._native_fixture import draft, send


def _leaves(node):
    if node["kind"] in ("row", "column"):
        for child in node["children"]:
            yield from _leaves(child)
    else:
        yield node


def after_success(form, values):
    """Project the requested resets. Actual focus and text require a widget test."""
    updated = values.copy()
    for field in form["fields"]:
        name = field["name"]
        if name in form["clear_on_success"]:
            if field["kind"] in ("int", "float") and field["default"] is not None:
                updated[name] = str(field["default"])
            else:
                updated[name] = False if field["kind"] == "bool" else ""
    return updated


def run(runtime, factory, await_result, case) -> bool:
    root = _pages.describe(factory, await_result, _worker._handler, desktop=True)()
    action, reader = _page_case.validate_tree(root, case)
    session = runtime.Session()
    session.root = session.component(root)
    nodes = list(_leaves(send(session, action="open")["root"]))
    (form,) = (node for node in nodes if node["kind"] == "form")
    (table,) = (node for node in nodes if node["kind"] == "table")
    columns = list(reader[3])
    fields = form["fields"]
    if (
        form["id"] != action[1]
        or table["id"] != reader[1]
        or form["id"] not in (table["refresh"] or "").split()
        or table["columns"] != [name.replace("_", " ").title() for name in columns]
        or case["draft"].keys() != {f["name"] for f in fields}
        or any(
            f["nullable"]
            or f["kind"] not in ("str", "nonempty", "email", "int", "float", "bool")
            for f in fields
        )
    ):
        return False
    values = draft(
        form, case["draft"], {f["name"] for f in fields if f["kind"] == "bool"}
    )
    if "rows" not in send(session, action="read", id=table["id"]):
        return False
    if "result" not in send(session, action="submit", id=form["id"], values=values):
        return False
    # Follow only the verified success edge. No polling or retries.
    rows = send(session, action="read", id=table["id"])["rows"]
    return _page_case.check(
        {
            "fields": after_success(form, values),
            "focus": form["focus_on_success"],
            "table": table["id"],
            "columns": columns,
            "rows": [dict(zip(columns, row, strict=True)) for row in rows],
        },
        case["expect"],
    )
