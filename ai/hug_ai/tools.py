"""Narrow trusted Python adapter. Model input never selects executable code."""

import inspect
from threading import Lock
from typing import get_type_hints

from pydantic import ConfigDict, TypeAdapter, create_model

from .session import Failure, Session, check_json


class Tool:
    def __init__(self, function, *, allow):
        if (
            not inspect.isfunction(function)
            or inspect.iscoroutinefunction(function)
            or inspect.isgeneratorfunction(function)
            or inspect.isasyncgenfunction(function)
        ):
            raise TypeError("Select an ordinary synchronous Python function")
        hints = get_type_hints(function, include_extras=True)
        fields = {}
        for name, p in inspect.signature(function).parameters.items():
            if (
                name.startswith("_")
                or name not in hints
                or p.kind not in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
            ):
                raise TypeError(
                    "Use public, typed keyword inputs. Bind authority outside the tool"
                )
            fields[name] = (hints[name], ... if p.default is p.empty else p.default)
        if "return" not in hints:
            raise TypeError("Declare a result type")
        self.inputs = create_model(
            function.__name__ + "Inputs",
            __config__=ConfigDict(
                extra="forbid", strict=True, validate_default=True, allow_inf_nan=False
            ),
            **fields,
        )
        for name, field in self.inputs.model_fields.items():
            if field.exclude or field.exclude_if is not None:
                raise TypeError(f"Tool input {name!r} cannot be hidden from review")
        self.result = TypeAdapter(hints["return"])
        self.function, self.allow = function, allow

    def describe(self):
        return {
            "name": self.function.__name__,
            "description": inspect.getdoc(self.function) or "",
            "inputSchema": self.inputs.model_json_schema(),
            "outputSchema": self.result.json_schema(),
        }

    def propose(self, session: Session, arguments: str):
        """Validate without calling the handler. Only the application holds the returned closure."""
        if len(arguments.encode()) > session.max_bytes:
            raise Failure("Tool arguments too large")
        try:
            check_json(arguments)
            values = self.inputs.model_validate_json(
                arguments, strict=True, extra="forbid"
            )
        except (ValueError, RecursionError):
            session.history.append("invalid arguments")
            raise Failure("Check tool inputs against inputSchema") from None
        name = self.function.__name__
        session.history.append(f"proposed {name}")
        lock = Lock()

        def perform(review):
            if not lock.acquire(blocking=False):
                raise Failure("Proposal already consumed")
            session.step(f"review {name}")
            try:
                approved = review(name, values.model_dump_json()) is True
                allowed = (
                    approved
                    and self.allow(**dict(values.model_copy(deep=True))) is True
                )
            except Exception:  # noqa: BLE001 - keep policy details private
                session.history.append(f"review failed {name}")
                raise Failure(
                    "Review or authorization failed before execution"
                ) from None
            if not allowed:
                session.history.append(f"denied {name}")
                raise PermissionError("Tool execution denied")
            try:
                result = self.function(**dict(values))
                checked = self.result.validate_python(
                    result, strict=True, extra="forbid"
                )
                # Existing model/dataclass instances can bypass validation of their fields.
                encoded = self.result.dump_json(checked, warnings="error")
                if len(encoded) > session.max_bytes:
                    raise ValueError
                checked = self.result.validate_json(
                    encoded, strict=True, extra="forbid"
                )
            except Exception:  # noqa: BLE001 - redact untrusted exception details
                session.history.append(f"failed {name}")
                raise Failure(
                    "Tool or result failed. Check for effects before retrying"
                ) from None
            session.history.append(f"completed {name}")
            return checked

        return perform
