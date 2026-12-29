"""Explicit, identity-preserving GraphQL registrations."""

import asyncio
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from types import SimpleNamespace
from typing import NewType, TypeVar

ID = NewType("ID", str)
_Function = TypeVar("_Function", bound=Callable)
_cache: ContextVar[dict] = ContextVar("batch cache")


@dataclass(frozen=True)
class Binding:
    kind: str
    name: str
    parent: object
    provide: dict
    deprecated: str | None


class Group:
    def __init__(self, prefix=""):
        self.prefix = prefix

    def _mark(self, kind, *, name=None, provide=None, deprecated=None, parent=None):
        def decorate(fn):
            entry = Binding(
                kind,
                self.prefix + (name or fn.__name__),
                parent,
                dict(provide or {}),
                deprecated,
            )
            fn.graphql_fields = (*getattr(fn, "graphql_fields", ()), entry)
            return fn

        return decorate

    def query(self, **options) -> Callable[[_Function], _Function]:
        return self._mark("query", **options)

    def mutation(self, **options) -> Callable[[_Function], _Function]:
        return self._mark("mutation", **options)

    def subscription(self, **options) -> Callable[[_Function], _Function]:
        return self._mark("subscription", **options)

    def field(self, parent, **options) -> Callable[[_Function], _Function]:
        return self._mark("field", parent=parent, **options)


group = Group
_operations = Group()
query = _operations.query
mutation = _operations.mutation
subscription = _operations.subscription
field = _operations.field
graphql = SimpleNamespace(
    query=query, mutation=mutation, subscription=subscription, field=field, group=group
)


class Batch:
    """Coalesce sibling loads. The loader returns a mapping keyed by input."""

    def __init__(self, load):
        self.load = load

    async def __call__(self, key):
        request = _cache.get(None)
        if request is None:
            # Direct Python calls and subscription producers have no sibling
            # execution window. Do not retain their results globally.
            return (await self.load([key]))[key]
        cache, pending, tasks = request.setdefault(self, ({}, {}, set()))
        if key not in cache:
            loop = asyncio.get_running_loop()
            cache[key] = loop.create_future()
            # A cancelled waiter may never collect a shared loader failure.
            cache[key].add_done_callback(
                lambda f: None if f.cancelled() else f.exception()
            )
            if not pending:
                task = loop.create_task(self._flush(pending))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
            pending[key] = cache[key]
        return await asyncio.shield(cache[key])

    async def _flush(self, pending):
        batch = pending.copy()
        pending.clear()
        try:
            results = await self.load(list(batch))
            values = [results[key] for key in batch]
        except Exception as error:  # noqa: BLE001 - mask resolver and loader failures
            for future in batch.values():
                if not future.done():
                    future.set_exception(error)
        else:
            for future, value in zip(batch.values(), values):
                if not future.done():
                    future.set_result(value)


def page(rows, *, after=0, first=25):
    if not 1 <= first <= 100 or after < 0:
        raise ValueError("Use a nonnegative offset and 1–100 rows")
    return rows[after : after + first]


from .schema import schema as schema
