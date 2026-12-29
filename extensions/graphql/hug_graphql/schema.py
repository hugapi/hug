import asyncio
import dataclasses
import enum
import inspect
import types
import typing as t
import warnings
from collections import abc

import graphql as g

from hug import extensions as ext

from . import ID, Binding


def checked(kind, value):
    """Never let a scalar serializer stringify an unexpected private record."""
    if value is None:
        return None
    if g.is_non_null_type(kind):
        return checked(kind.of_type, value)
    if g.is_list_type(kind):
        if type(value) not in (list, tuple, set):
            raise TypeError("Expected a collection")
        return [checked(kind.of_type, item) for item in value]
    allowed = {
        g.GraphQLID: (str, int),
        g.GraphQLString: (str,),
        g.GraphQLBoolean: (bool,),
        g.GraphQLInt: (int,),
        g.GraphQLFloat: (float, int),
    }
    if kind in allowed and type(value) not in allowed[kind]:
        raise TypeError("Unexpected result type")
    return value


def python_input(hint, value):
    """Restore annotated collection types after graphql-core list coercion."""
    if value is None:
        return None
    origin, args = t.get_origin(hint), t.get_args(hint)
    if origin is t.Annotated:
        return python_input(args[0], value)
    if origin in (types.UnionType, t.Union) and type(None) in args:
        return python_input(next(a for a in args if a is not type(None)), value)
    if origin in (list, abc.Sequence, tuple, set):
        collection = list if origin is abc.Sequence else origin
        return collection(python_input(args[0], item) for item in value)
    return value


def registrations(module, explicit, prefix):
    entries = [
        (fn, binding)
        for fn in dict.fromkeys(
            f
            for f in vars(module).values()
            if inspect.isfunction(f) and f.__module__ == module.__name__
        )
        for binding in getattr(fn, "graphql_fields", ())
    ]
    if entries or explicit:
        yield from entries
        return
    plan = ext.interface_review(module.__file__)
    for fn in ext.implicit_functions(module):
        signature = ext.interface_signature(fn)
        if (
            plan.get(fn.__name__) == "read"
            and signature.return_annotation is not signature.empty
            and all(
                p.annotation in (int, float, str, bool)
                for p in signature.parameters.values()
            )
        ):
            yield fn, Binding("query", prefix + fn.__name__, None, {}, None)
        else:
            warnings.warn(
                f"{fn.__name__}: unknown effects, declare query or mutation",
                stacklevel=2,
            )


def schema(*modules, explicit=False, scalars=None, prefixes=None):
    roots = {"query": {}, "mutation": {}, "subscription": {}}
    nested = {}
    cache = {
        str: g.GraphQLString,
        int: g.GraphQLInt,
        bool: g.GraphQLBoolean,
        float: g.GraphQLFloat,
        ID: g.GraphQLID,
        **(scalars or {}),
    }

    def input_field(annotation, default, constructor):
        projected = project(annotation, True)
        if default is inspect.Parameter.empty or default is dataclasses.MISSING:
            default = g.Undefined if g.is_non_null_type(projected) else None
        return constructor(projected, default_value=default)

    def project(hint, input=False, required=True):
        origin, args = t.get_origin(hint), t.get_args(hint)
        if origin is t.Annotated:
            return project(args[0], input, required)
        if (
            origin in (types.UnionType, t.Union)
            and len(args) == 2
            and type(None) in args
        ):
            return project(next(a for a in args if a is not type(None)), input, False)
        if required:
            return g.GraphQLNonNull(project(hint, input, False))
        if hint in cache:
            return cache[hint]
        if origin in (list, abc.Sequence, set, tuple) and (
            len(args) == 1 or args[1:] == (Ellipsis,)
        ):
            return g.GraphQLList(project(args[0], input))
        if inspect.isclass(hint) and issubclass(hint, enum.Enum):
            cache[hint] = g.GraphQLEnumType(hint.__name__, {v.name: v for v in hint})
            return cache[hint]
        if not dataclasses.is_dataclass(hint):
            raise TypeError(f"Unsupported GraphQL annotation {hint!r}")
        key = (hint, input)
        if key not in cache:
            public = ext.record_fields(hint)

            def fields():
                if input:
                    defaults = {f.name: f for f in dataclasses.fields(hint)}
                    try:
                        inspect.signature(hint).bind(**dict.fromkeys(public))
                    except TypeError as error:
                        raise TypeError(
                            f"{hint.__name__}: construct input from public fields only: {error}"
                        ) from None
                    result = {}
                    for name, annotation in public.items():
                        field = defaults[name]
                        default = field.default
                        if any(
                            field.default_factory is factory
                            for factory in (list, set, tuple)
                        ):
                            # A wire default is copied into a fresh Python collection per call.
                            default = []
                        result[name] = input_field(
                            annotation, default, g.GraphQLInputField
                        )
                    return result

                read_public = ext.field_reader(hint)

                def read(obj, info):
                    return checked(info.return_type, read_public(obj, info.field_name))

                extra = nested.get(hint, {})
                if public.keys() & extra.keys():
                    raise ValueError(f"Duplicate field on {hint.__name__}")
                return {
                    k: g.GraphQLField(project(v), resolve=read)
                    for k, v in public.items()
                } | extra

            def construct(values):
                return hint(
                    **{k: python_input(public[k], v) for k, v in values.items()}
                )

            cache[key] = (
                g.GraphQLInputObjectType(
                    hint.__name__ + "Input",
                    fields,
                    out_type=construct,
                )
                if input
                else g.GraphQLObjectType(
                    hint.__name__,
                    fields,
                    is_type_of=lambda obj, info: type(obj) is hint,
                )
            )
        return cache[key]

    def operation(fn, entry):
        sig = ext.interface_signature(fn)
        params = dict(sig.parameters)
        parent = next(iter(params), None) if entry.parent else None
        if entry.parent and (not parent or parent.startswith("_")):
            raise ValueError(f"{entry.name}: declare a named parent argument first")
        if parent:
            parameter = params.pop(parent)
            if parameter.kind not in (
                parameter.POSITIONAL_OR_KEYWORD,
                parameter.KEYWORD_ONLY,
            ) or parameter.annotation not in (entry.parent, parameter.empty):
                raise TypeError(
                    f"{entry.name}: expected {entry.parent.__name__} as first argument"
                )
        if any(
            p.kind in (p.POSITIONAL_ONLY, p.VAR_POSITIONAL, p.VAR_KEYWORD)
            for p in params.values()
        ):
            raise TypeError(f"{entry.name}: supply named parameters")
        if {name for name in params if name.startswith("_")} != entry.provide.keys():
            raise ValueError(f"{fn.__name__}: bind private parameters with provide=")
        if entry.kind != "mutation" and any(
            e["kind"] != "read" for e in ext.declared_effects(fn)
        ):
            raise ValueError(f"{entry.name}: declare managed writes as mutations")
        args = {
            k: input_field(p.annotation, p.default, g.GraphQLArgument)
            for k, p in params.items()
            if k not in entry.provide
        }

        def call(obj, info, values):
            values = {
                k: python_input(params[k].annotation, value)
                for k, value in values.items()
            }
            if parent:
                values[parent] = obj
            return ext.invocation(
                fn,
                values,
                provide=entry.provide,
                authorization=(info.context or {}).get("authorization"),
                read_only=entry.kind != "mutation",
            )

        async def resolve(obj, info, /, **values):
            context = info.context or {}
            if context.get("closed"):
                raise RuntimeError("Operation ended")
            active = context.get("active")
            task = asyncio.current_task()
            if active is not None:
                active.add(task)
            try:
                async with call(obj, info, values) as result:
                    return checked(info.return_type, result)
            finally:
                if active is not None:
                    active.discard(task)

        async def subscribe(obj, info, /, **values):
            async with call(obj, info, values) as events:
                async for event in events:
                    yield event

        result = sig.return_annotation
        options = {"resolve": resolve}
        if entry.kind == "subscription":
            if t.get_origin(result) not in (abc.AsyncIterator, abc.AsyncGenerator):
                raise TypeError("Annotate subscriptions with AsyncIterator[T]")
            result = t.get_args(result)[0]
            options = {
                "subscribe": subscribe,
                "resolve": lambda event, info, /, **kw: checked(
                    info.return_type, event
                ),
            }
        return g.GraphQLField(
            project(result),
            args,
            description=inspect.getdoc(fn),
            deprecation_reason=entry.deprecated,
            **options,
        )

    for module, prefix in zip(modules, prefixes or [""] * len(modules), strict=True):
        for fn, entry in registrations(module, explicit, prefix):
            target = (
                nested.setdefault(entry.parent, {})
                if entry.parent
                else roots[entry.kind]
            )
            if entry.name in target or entry.name.startswith("_"):
                raise ValueError(f"Duplicate or private GraphQL field {entry.name}")
            target[entry.name] = operation(fn, entry)
    if not roots["query"]:
        raise ValueError(
            "No GraphQL queries. Declare @hug.graphql.query() or check exports and effect classification."
        )
    result = g.GraphQLSchema(
        **{
            kind: g.GraphQLObjectType(kind.title(), fields)
            for kind, fields in roots.items()
            if fields
        }
    )
    for parent in nested:
        if (parent, False) not in cache:
            raise ValueError(f"Unreachable parent {parent.__name__}")
    g.assert_valid_schema(result)
    return result
