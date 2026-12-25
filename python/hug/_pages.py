"""Adapt trusted page factories to native components without resolving client names."""

import inspect

from ._components import Page, flatten
from ._projection import compile_result


class HTML(str):
    """Markup deliberately supplied by the site author."""


def describe(factory, await_result, handler):
    def call(function, **kwargs):
        value = function(**kwargs)
        return await_result(value) if inspect.isawaitable(value) else value

    def action(function, context):
        if not inspect.isfunction(function) or "<locals>" in function.__qualname__:
            raise ValueError("Use a module-level Python function for a form action")
        signature = inspect.signature(function, eval_str=True)
        if "_actor" in context and "_actor" in signature.parameters:
            from functools import partial

            # Resolve identity again on POST. Never cache this bound callable.
            function = partial(function, _actor=context["_actor"])
            function.__name__ = function.func.__name__
            function.__doc__ = function.func.__doc__
            signature = signature.replace(
                parameters=[
                    p for p in signature.parameters.values() if p.name != "_actor"
                ]
            )
        return handler(
            function,
            signature,
            "ui",
            None,
            await_result,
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
                plan = action(component.function, kwargs)
                names = {field[0] for field in plan[3]}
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
                reader(component.reader),
                component.columns,
                component.page_size,
                component.refresh_every,
                events.get(component.refresh_on),
                events.get(component.invalidate_on),
            )

        return adapt(root)

    return build
