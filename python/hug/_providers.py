"""Private arguments for registered HTTP operations. No implicit provider lookup."""

import inspect
from contextlib import ExitStack
from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class Request:
    _authorization: str | None = field(repr=False)

    @property
    def authorization(self):
        return self._authorization


def bind(handler, providers, *, page=False):
    if page:
        if providers and set(providers) != {"_actor"}:
            raise ValueError("Component pages accept one _actor provider")

        def build(authorization=None, /):
            if not providers:
                return None, handler()
            try:
                actor = providers["_actor"](Request(authorization))
            except PermissionError:
                raise
            except Exception:  # noqa: BLE001 - keep untrusted exception text out of logs
                raise RuntimeError("Page identity provider failed") from None
            if inspect.iscoroutine(actor):
                actor.close()
            if type(actor) is not str or not actor or actor == authorization:
                raise PermissionError("Expected a stable account name")
            return actor, handler(_actor=actor)

        return build

    if not providers:

        def plain(_authorization=None, /, **kwargs):
            return handler(**kwargs)

        return plain

    def invoke(authorization=None, /, **kwargs):
        request = Request(authorization)
        try:
            return execute(request, kwargs)
        except PermissionError:
            raise
        except Exception:  # noqa: BLE001 - keep untrusted exception text out of logs
            raise RuntimeError("Protected operation failed") from None

    def execute(request, kwargs):
        with ExitStack() as resources:
            for name, provider in providers.items():
                value = provider(request)
                if inspect.isawaitable(value):
                    if inspect.iscoroutine(value):
                        value.close()
                    raise TypeError("Use a synchronous request provider")
                if hasattr(type(value), "__enter__") and hasattr(
                    type(value), "__exit__"
                ):
                    value = resources.enter_context(value)
                kwargs[name] = value
            return handler(**kwargs)
        # A resource must never turn a suppressed denial into success.
        raise PermissionError("Provider suppressed an application exception")

    return invoke
