"""Internal, inert page fixtures. One explicit submit and one independent state."""

import re
from copy import deepcopy

from ._fixtures import _equal
from ._signatures import _hide_default

# Guards against accidental disclosure, not a way to classify arbitrary data.
# Values are literal control text, never commands, selectors or markup.
_UNSAFE = re.compile(
    r"<[a-z/!?]|\\|://|(?:^|\s)(?:[~/]|\.\.?/|[a-z]:/)"
    r"|\b(?:bearer|basic)\s|(?:password|token|api[-_]?key|authorization|cookie|secret)\s*[:=]"
    r"|-----begin |ghp_|github_pat_|sk[-_]live[-_]",
    re.IGNORECASE,
)
_ADDRESS = re.compile(
    r"[a-z0-9._+-]+@(?:example\.org|(?:[a-z0-9-]+\.)+(?:example|test))",
    re.IGNORECASE | re.ASCII,
)


def _public(name):
    return (
        type(name) is str
        and name.isidentifier()
        and not name.startswith("_")
        and not _hide_default(name)
        and not {"actor", "auth", "authorization", "cookie", "session"}.intersection(
            name.lower().split("_")
        )
    )


def _text(value):
    return (
        type(value) is str
        and value.isprintable()
        and not _UNSAFE.search(value)
        and all("@" not in word or _ADDRESS.fullmatch(word) for word in value.split())
    )


def _fields(values):
    return (
        type(values) is dict
        and bool(values)
        and all(_public(k) and (type(v) is bool or _text(v)) for k, v in values.items())
    )


def _case(case):
    if type(case) is not dict or set(case) != {"adapters", "submit", "draft", "expect"}:
        raise ValueError("Specify adapters, submit, draft and expect.")
    adapters = case["adapters"]
    if not (
        type(adapters) is list
        and adapters
        and all(a in ("native", "browser") for a in adapters)
        and len(set(adapters)) == len(adapters)
    ):
        raise ValueError("Select native or browser or both, once each.")
    if not _public(case["submit"]) or not _fields(case["draft"]):
        raise ValueError("Use a public form and synthetic text or boolean inputs.")
    state = case["expect"]
    if type(state) is not dict or set(state) != {
        "fields",
        "focus",
        "table",
        "columns",
        "rows",
    }:
        raise ValueError("Expect fields, focus, table, columns and rows.")
    if not (
        _fields(state["fields"])
        and state["fields"].keys() == case["draft"].keys()
        and all(type(state["fields"][k]) is type(v) for k, v in case["draft"].items())
        and _public(state["focus"])
        and state["focus"] in state["fields"]
    ):
        raise ValueError(
            "Expect each draft field after submission and name the focused field."
        )
    columns = state["columns"]
    if not (
        _public(state["table"])
        and state["table"] != case["submit"]
        and type(columns) is list
        and columns
        and all(map(_public, columns))
        and len(set(columns)) == len(columns)
    ):
        raise ValueError("Name a separate public table and its ordered public columns.")
    rows = state["rows"]
    if not (
        type(rows) is list
        and 1 <= len(rows) <= 100
        and all(
            type(row) is dict
            and row
            and row.keys() <= set(columns)
            and all(map(_text, row.values()))
            for row in rows
        )
    ):
        raise ValueError(
            "Expect one page of rows with at least one public text cell per row."
        )


def validate(fixture):
    """Validate decoded fixture JSON without inspecting a project or loading adapters."""
    if not (
        type(fixture) is dict
        and set(fixture) == {"version", "cases"}
        and type(fixture["version"]) is int
        and fixture["version"] == 2
        and type(fixture["cases"]) is list
        and fixture["cases"]
    ):
        raise ValueError("Use version 2 and a nonempty cases list.")
    for number, case in enumerate(fixture["cases"], 1):
        try:
            _case(case)
        except ValueError as error:
            raise ValueError(f"case {number}: {error}") from None
    return deepcopy(fixture)


def check(actual, expected):
    """Compare observed state with a validated expectation. Only cells can be omitted."""
    if type(actual) is not dict or actual.keys() != expected.keys():
        return False
    if any(not _equal(actual[k], v) for k, v in expected.items() if k != "rows"):
        return False
    columns = set(expected["columns"])
    rows = actual["rows"]
    return (
        type(rows) is list
        and len(rows) == len(expected["rows"])
        and all(
            type(row) is dict
            and row.keys() == columns
            and all(type(v) is str for v in row.values())
            and all(row[k] == v for k, v in wanted.items())
            for row, wanted in zip(rows, expected["rows"])
        )
    )


def validate_tree(root, case):
    """Check the authorized placements before dispatch, including on a rebuilt page."""
    forms, tables = [], []

    def visit(node):
        kind = node[0]
        if kind in ("row", "column"):
            for child in node[1]:
                visit(child)
        elif kind == "form":
            forms.append(node)
        elif kind == "table":
            tables.append(node)
        elif kind not in ("text", "heading"):
            raise ValueError("Use only display text around the linked form and table.")

    visit(root)
    if len(forms) != 1 or len(tables) != 1:
        raise ValueError("Select one form and one table.")
    form, table = forms[0], tables[0]
    expected = case["expect"]
    if (
        form[1] != case["submit"]
        or form[7]
        or form[8]
        or table[1] != expected["table"]
        or list(table[3]) != expected["columns"]
        or form[1] not in (table[6] or "").split()
        or table[7]
        or table[8]
    ):
        raise ValueError("Check form, public columns and the table success connection.")
    return form, table


def run(module, name, adapter, case, runtime):
    from . import _native, _worker
    from ._registry import bindings

    function, _ = _worker._select(module, "test", name)[0]
    (entry,) = (item for item in bindings(module) if item.function is function)
    signature = _worker.resolved_signature(function)
    if (
        entry.kind != "page"
        or entry.name != "/"
        or entry.template
        or entry.provide
        or signature.parameters
    ):
        return False

    def execute(await_result):
        with _worker.resources(_worker.registered(module), await_result):
            if adapter == "native":
                from . import _native_page_fixture

                return _native_page_fixture.run(runtime, function, await_result, case)
            if adapter != "browser":
                return False
            from . import _browser_page_fixture

            build, *metadata = _worker._handler(
                function, signature, "serve", entry, await_result, destinations=(entry,)
            )

            def checked(*args, **kwargs):
                actor, tree = build(*args, **kwargs)
                validate_tree(tree, case)
                return actor, tree

            return _browser_page_fixture.run(
                _native.fixture_page((checked, *metadata)), case
            )

    return _worker._async_worker(execute)
