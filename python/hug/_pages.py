"""Adapt trusted page factories to native components without resolving client names."""

import inspect
from functools import lru_cache
from types import FunctionType

from ._components import Page, flatten
from ._projection import compile_result


class HTML(str):
    """Markup deliberately supplied by the site author."""


def describe(factory, await_result, handler):
    def call(function, **kwargs):
        value = function(**kwargs)
        return await_result(value) if inspect.isawaitable(value) else value

    from . import _native

    def stable(function):
        # Function equality is identity. Never retain a bound reader, a
        # request-created closure or a callable with user-defined equality.
        return (
            type(function) is FunctionType
            and function.__globals__.get(function.__name__) is function
            and "<locals>" not in function.__qualname__
        )

    def action(function, protected):
        if type(function) is not FunctionType or "<locals>" in function.__qualname__:
            raise ValueError("Use a module-level Python function for a form action")
        signature = inspect.signature(function, eval_str=True)
        inject = protected and "_actor" in signature.parameters
        if inject:
            if signature.parameters["_actor"].kind not in (
                inspect.Parameter.KEYWORD_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            ):
                raise ValueError("Use a private _actor keyword argument")
            signature = signature.replace(
                parameters=[
                    p for p in signature.parameters.values() if p.name != "_actor"
                ]
            )
        invoke, name, doc, fields = handler(
            function, signature, "ui", None, await_result
        )

        def dispatch(actor, /, **inputs):
            if inject:
                if actor is None:
                    raise PermissionError
                inputs["_actor"] = actor
            return invoke(None, **inputs)

        return _native.prepare_form((dispatch, name, doc, fields)), frozenset(
            field[0] for field in fields
        )

    def reader(function):
        signature = inspect.signature(function, eval_str=True)
        paged = {"cursor", "limit"}.issubset(signature.parameters)
        if paged:
            signature.bind(cursor=None, limit=1)
        else:
            signature.bind()
        project = compile_result(signature.return_annotation)

        def read(cursor, limit):
            if paged:
                value = call(function, cursor=cursor, limit=limit)
                if not isinstance(value, Page) or len(value.items) > limit:
                    raise ValueError("Expected a bounded Page")
                return project(value)
            if cursor is not None and (
                not cursor.isascii()
                or not cursor.isdecimal()
                or len(cursor) > 16
                or cursor.startswith("0")
            ):
                raise ValueError("Expected a valid offset")
            offset = 0 if cursor is None else int(cursor)
            values = call(function)
            if type(values) not in (tuple, list) or offset < 0 or offset > len(values):
                raise ValueError("Expected a bounded sequence and valid offset")
            end = offset + limit
            return {
                "items": project(values[offset:end]),
                "next_cursor": str(end) if end < len(values) else None,
            }

        return read

    cached_action = lru_cache(maxsize=256)(action)
    cached_reader = lru_cache(maxsize=256)(reader)

    def build(**kwargs):
        tree = call(factory, **kwargs)
        if isinstance(tree, HTML):
            return ("html", str(tree))
        if isinstance(tree, str):
            return ("text", tree)
        root = flatten(tree)
        events = {}

        def collect(node):
            if node[0] in ("row", "column"):
                for child in node[1]:
                    collect(child)
            elif node[0] == "form":
                events[node[2].success] = node[1]

        collect(root)

        def adapt(node):
            kind = node[0]
            if kind in ("text", "heading"):
                return node
            if kind in ("row", "column"):
                return (kind, [adapt(child) for child in node[1]])
            _, key, component = node
            if kind == "form":
                prepare = cached_action if stable(component.function) else action
                plan, names = prepare(component.function, "_actor" in kwargs)
                for name in (*component.clear_on_success, component.focus_on_success):
                    if name is not None and name not in names:
                        raise ValueError(f"Unknown form field {name}")
                return (
                    kind,
                    key,
                    plan,
                    component.button,
                    component.clear_on_success,
                    component.focus_on_success,
                    component.function,
                )
            return (
                kind,
                key,
                (cached_reader if stable(component.reader) else reader)(
                    component.reader
                ),
                component.columns,
                component.page_size,
                component.refresh_every,
                events.get(component.refresh_on),
                events.get(component.invalidate_on),
            )

        return adapt(root)

    return build
