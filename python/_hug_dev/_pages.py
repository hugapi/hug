"""Adapt trusted page factories to native components without resolving client names."""

import inspect
from dataclasses import fields, is_dataclass
from functools import lru_cache, partial
from types import FunctionType
from typing import Annotated, Literal, get_args, get_origin

from hug._meaning import Page
from hug._record import _read

from ._components import flatten_with_events, stable_function
from ._local_calls import function_checks, layers, stated
from ._projection import _public_hints, compile_result
from ._signatures import signature as resolved_signature


class HTML(str):
    """Markup deliberately supplied by the site author."""


def _page_shape(annotation):
    """Use a declared adapter's item type without projecting its other fields."""
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    if (
        annotation is Page
        or not isinstance(annotation, type)
        or not is_dataclass(annotation)
    ):
        return annotation
    hints = dict(_public_hints(annotation, "result", {"items"}))
    items = hints.get("items")
    args = get_args(items)
    if not args and items in (list, tuple):
        return Page
    if (get_origin(items) is list and len(args) == 1) or (
        get_origin(items) is tuple and len(args) == 2 and args[1] is Ellipsis
    ):
        return Page[args[0]]
    raise ValueError("Declare table adapter items as list[Row] or tuple[Row, ...]")


def _bounded_page(value, limit):
    if type(value) is Page:
        if len(value.items) > limit:
            raise ValueError("Expected a bounded Page")
        return value
    # Read stored data only. Never exhaust an iterator or follow a property.
    items = _read(value, "items", "result.items")
    cursor = _read(value, "next_cursor", "result.next_cursor")
    if type(items) not in (tuple, list) or len(items) > limit:
        raise ValueError("Expected a bounded Page")
    if cursor is not None and type(cursor) is not str:
        raise ValueError("Expected a text cursor or None")
    return Page(items, cursor)


def _declared_columns(annotation):
    """A declared dataclass row has a public schema even on an empty page."""
    while get_origin(annotation) is Annotated:
        annotation = get_args(annotation)[0]
    origin = get_origin(annotation)
    args = get_args(annotation)
    if not args or origin not in (list, tuple, Page):
        return None
    if origin is tuple and not (len(args) == 2 and args[1] is Ellipsis):
        return None
    row = args[0]
    while get_origin(row) is Annotated:
        row = get_args(row)[0]
    if isinstance(row, type) and is_dataclass(row):
        return tuple(f.name for f in fields(row) if not f.name.startswith("_"))
    return None


def _accepts_actor(signature, component):
    """A page can supply identity only by keyword, never by fallback."""
    actor = signature.parameters.get("_actor")
    if actor is None:
        return False
    if (
        actor.kind not in (actor.KEYWORD_ONLY, actor.POSITIONAL_OR_KEYWORD)
        or actor.default is not actor.empty
    ):
        raise ValueError(f"Use a required _actor keyword argument for a {component}")
    return True


def _table_filters(signature, names):
    """Only explicitly selected public choices can become query parameters."""
    from ._worker import _hide_default

    for name in names:
        param = signature.parameters.get(name)
        if (
            name.startswith("_")
            or _hide_default(name)
            or name in ("cursor", "limit")
            or param is None
            or param.kind != inspect.Parameter.KEYWORD_ONLY
            or get_origin(param.annotation) is not Literal
        ):
            raise ValueError(
                "hug.table: choose a public keyword-only string Literal for each filter"
            )
        choices = get_args(param.annotation)
        if (
            not all(
                type(value) is str and value.isprintable() and value.strip()
                for value in choices
            )
            or type(param.default) is not str
            or param.default not in choices
        ):
            raise ValueError(
                f"hug.table: give {name} nonblank printable string Literal choices "
                "and a default from them"
            )
        yield name, choices, param.default


def _read_bound(read, identifiers, cursor, limit, filters):
    # A lookup exception can include a private key. Keep it out of development
    # tracebacks even on a fixed route without any path parameters.
    try:
        return read(cursor, limit, filters, **identifiers)
    except PermissionError:
        raise
    except Exception:  # noqa: BLE001 - suppress resource data from application exceptions
        raise RuntimeError("Bound reader failed") from None


def _read_columns(read, declared, columns, cursor, limit, filters):
    # A reader can deny access. Check columns only after its own authorization
    # and public projection, without probing the reader a second time.
    page = read(cursor, limit, filters)
    for index, name in enumerate(columns):
        if declared is not None:
            if name in declared:
                continue
            hint = "Declared public fields: " + (", ".join(declared) or "(none)")
        elif all(type(row) is dict and name in row for row in page["items"]):
            continue
        else:
            hint = "Choose a public field present in every row."
        # Never list observed keys. Even a dictionary key may be user data.
        label = f" ({name!r})" if name.isidentifier() else ""
        raise ValueError(f"hug.table: missing columns[{index}]{label}. {hint}")
    return page


def _destination(function, entries, arguments):
    """Resolve by identity in this application's registration snapshot only."""
    from . import _native
    from ._worker import _fields

    matches = [
        entry
        for entry in entries
        if entry.kind == "page" and entry.function is function
    ]
    if len(matches) != 1 or matches[0].template:
        raise ValueError("hug.link: choose one unambiguous registered component page.")
    entry = matches[0]
    signature = resolved_signature(function)
    params = [p for p in signature.parameters.values() if p.name not in entry.provide]
    if any(p.kind == p.POSITIONAL_ONLY or p.name.startswith("_") for p in params):
        raise ValueError("hug.link: choose a page with named public path arguments.")
    fields = list(_fields(signature.replace(parameters=params), entry.defaults))
    plan = (function, function.__name__, "", fields)
    return entry, _native.page_address(entry.name, plan, arguments)


def _table_reader(function, signature, names, call, *, local_datetime=False):
    if any(hasattr(fn, "__hug_ensure__") for fn in layers(function)):
        raise ValueError("Use hug.ensure on a form action, not a table reader.")
    if any(hasattr(fn, "__hug_require__") for fn in layers(function)):
        raise ValueError("Use hug.require on a form action, not a table reader.")
    if function_checks(getattr(function, "_function", function)):
        raise ValueError(
            f"{function.__name__}: a table cannot ask the check of its reader. "
            "Use a reader without one and guard the page."
        )
    if stated(getattr(function, "_function", function))[0] in ("change", "delete"):
        raise ValueError(
            f"{function.__name__}: a table reads again at any time. Use a reader "
            "that changes nothing."
        )
    filters = tuple(_table_filters(signature, names)) if names else ()
    allowed = {name: choices for name, choices, _ in filters}
    actor = _accepts_actor(signature, "table reader")
    paged = {"cursor", "limit"}.issubset(signature.parameters)
    inputs = {"cursor": None, "limit": 1} if paged else {}
    if actor:
        inputs["_actor"] = None
    signature.bind(**inputs)
    result = signature.return_annotation
    if paged:
        result = _page_shape(result)
    project = compile_result(result, local_datetime=local_datetime)

    from ._effects import reading

    @reading()
    def read(cursor, limit, selections, **scope):
        for name, value in selections.items():
            if type(value) is not str or value not in allowed.get(name, ()):
                raise ValueError("hug.table: choose a declared filter and value")
            scope[name] = value
        if paged:
            value = call(function, cursor=cursor, limit=limit, **scope)
            return project(_bounded_page(value, limit))
        if cursor is not None and (
            not cursor.isascii()
            or not cursor.isdecimal()
            or len(cursor) > 16
            or cursor.startswith("0")
        ):
            raise ValueError("Expected a valid offset")
        offset = 0 if cursor is None else int(cursor)
        values = call(function, **scope)
        if type(values) not in (tuple, list) or offset < 0 or offset > len(values):
            raise ValueError("Expected a bounded sequence and valid offset")
        end = offset + limit
        return {
            "items": project(values[offset:end]),
            "next_cursor": str(end) if end < len(values) else None,
        }

    declared = _declared_columns(result)
    return read, declared, actor, filters


def describe(
    factory,
    await_result,
    handler,
    *,
    desktop=False,
    session=None,
    destinations=(),
    row_edits=False,
    success_paths=None,
    widget_host=None,
):
    def call(function, /, **kwargs):
        value = function(**kwargs)
        return await_result(value) if inspect.isawaitable(value) else value

    from . import _native

    def unbound(signature, names):
        if not names:
            return signature
        for name in names:
            p = signature.parameters.get(name)
            if (
                not name.startswith("_")
                or name == "_actor"
                or p is None
                or p.kind != p.KEYWORD_ONLY
                or p.default is not p.empty
            ):
                raise ValueError(
                    "Bound identifiers must be required private keyword-only parameters."
                )
        return signature.replace(
            parameters=[p for p in signature.parameters.values() if p.name not in names]
        )

    def action(function, protected, resources, placement):
        if type(function) is not FunctionType or "<locals>" in function.__qualname__:
            from ._library import _Bound

            if type(function) is not _Bound:
                raise ValueError("Use a module-level Python function for a form action")
        signature = unbound(resolved_signature(function), resources)
        inject = _accepts_actor(signature, "form action")
        if inject:
            if not protected:
                raise PermissionError
            signature = signature.replace(
                parameters=[
                    p for p in signature.parameters.values() if p.name != "_actor"
                ]
            )
        invoke, name, doc, fields = handler(
            function,
            signature,
            "form",
            None,
            await_result,
            interface="tui"
            if widget_host == "tui"
            else "desktop"
            if desktop
            else "web",
        )

        def dispatch(actor, /, **inputs):
            if session is not None:
                actor = session.check()
                inputs.update(placement)
            if inject:
                if actor is None:
                    raise PermissionError
                inputs["_actor"] = actor
            try:
                return invoke(None, **inputs)
            finally:
                if session is not None:
                    session.check(layout=False)

        prepare = _native.desktop_form if desktop else _native.prepare_form
        plan = prepare((dispatch, name, doc, fields))
        if desktop:
            # Keep the native plan authoritative. The desktop renderer also needs the input
            # descriptions that were used to compile it.
            plan = (plan, name, doc, fields)
        return plan, frozenset(field[0] for field in fields)

    def reader(function, names, resources):
        inspect_reader = (
            cached_signature if stable_function(function) else resolved_signature
        )
        signature = unbound(inspect_reader(function), resources)
        return _table_reader(function, signature, names, call, local_datetime=desktop)

    cached_action = lru_cache(maxsize=256)(action)
    # One reader can back several placements with different filter lists.
    # Resolve its annotations once, independently of each placement's plan.
    cached_signature = lru_cache(maxsize=256)(resolved_signature)
    cached_reader = lru_cache(maxsize=256)(reader)

    def build(**kwargs):
        if session is not None:
            root, events = session.layout
        else:
            from ._effects import reading

            with reading():
                tree = call(factory, **kwargs)
            if isinstance(tree, HTML):
                return ("html", str(tree))
            if isinstance(tree, str):
                return ("text", tree)
            root, events = flatten_with_events(tree)

        editors = {}
        forms = {}

        def adapt(node):
            kind = node[0]
            if kind == "widget":
                return node[1]._render(widget_host)
            if kind == "page_link":
                arguments = dict(node[3])
                entry, address = _destination(node[2], destinations, arguments)
                if desktop:
                    return (kind, node[1], address, entry, arguments)
                return (kind, node[1], address, entry.name)
            if kind in ("text", "heading", "link", "image"):
                return node
            if kind in ("row", "column"):
                return (kind, [adapt(child) for child in node[1]])
            _, key, component = node
            # Cache signatures by parameter names only. Resource values belong
            # to the current placement and must never enter the plan cache.
            resources = tuple(name for name, _ in component._bound)
            if desktop and resources and session is None:
                raise ValueError(
                    "Desktop partial resource bindings require a guarded page."
                )
            if kind == "form":
                # The web dispatcher supplies identifiers on each request.
                # A desktop placement owns its frozen values until the page
                # closes. Recheck the session's layout before injecting them.
                placement = component._bound if desktop else ()
                prepare = (
                    cached_action
                    if not placement and stable_function(component.function)
                    else action
                )
                plan, names = prepare(
                    component.function, "_actor" in kwargs, resources, placement
                )
                if desktop and component.navigate_on_success is not None:
                    if success_paths is None:
                        raise ValueError(
                            "Use navigate_on_success on public Flutter pages only."
                        )
                    success_paths[key] = component.navigate_on_success
                if row_edits:
                    forms[key] = plan[3]
                for name in (*component.clear_on_success, component.focus_on_success):
                    if name is not None and name not in names:
                        raise ValueError(
                            f"Unknown form field {name!r}. Choose a public control from "
                            + (", ".join(sorted(names)) or "(none)")
                        )
                return (
                    kind,
                    key,
                    plan,
                    component.button,
                    component.clear_on_success,
                    component.focus_on_success,
                    component.function,
                    component.destructive,
                    {} if desktop else dict(component._bound),
                )
            prepare = cached_reader if stable_function(component.reader) else reader
            read, declared, scoped, filters = prepare(
                component.reader, component.filters, resources
            )
            if scoped:
                if "_actor" not in kwargs:
                    raise PermissionError
                # Only the request's component tree may retain the account.
                read = partial(read, _actor=kwargs["_actor"])
            if resources:
                read = partial(_read_bound, read, dict(component._bound))
            if session is not None:
                # functools.partial includes its arguments in repr(). Keep
                # account and record values out of widget plan diagnostics.
                scoped_read = read

                def read(cursor, limit, selections):
                    return session.read(scoped_read, cursor, limit, selections)

            if component.columns:
                read = partial(_read_columns, read, declared, component.columns)
            table = (
                kind,
                key,
                read,
                component.columns,
                component.page_size,
                component.refresh_every,
                events.get(component.refresh_on),
                events.get(component.invalidate_on),
                [(name, list(choices), default) for name, choices, default in filters],
            )
            if not row_edits or component.edit is None:
                return table
            edit = component.edit
            target = events[edit.target]
            editors[target] = edit
            columns = component.columns
            return (
                *table,
                {
                    "id": target,
                    "identity": edit.identity,
                    "revision": edit.revision,
                    "fields": {
                        edit.identity: columns.index(edit.identity),
                        edit.revision: columns.index(edit.revision),
                        **{name: columns.index(column) for name, column in edit.fields},
                    },
                },
            )

        result = adapt(root)
        for target, edit in editors.items():
            from ._invariants import control

            inputs = {edit.identity, edit.revision, *dict(edit.fields)}
            fields = forms[target]
            if inputs != {field[0] for field in fields}:
                raise ValueError("Use simple inputs for row corrections.")
            for name, kind, choices, _, _, nullable, _ in fields:
                kind, choices, _ = control(kind, choices)
                if (
                    nullable
                    or (
                        choices
                        and (kind != "str" or name in (edit.identity, edit.revision))
                    )
                    or kind not in ("str", "nonempty", "int", "float")
                ):
                    raise ValueError(
                        "Use non-null text, numbers or string choices for row corrections. "
                        "Keep the identity and revision free of choices."
                    )
        return result

    return build
