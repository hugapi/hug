"""Live objects for a trusted, local Python worker. Never a public dispatcher."""

import asyncio
import importlib
import inspect
import json
import keyword
import math
import os
import re
import secrets
import sys
import threading
import types
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date

from ._object_inputs import (
    SensitiveInput,
    check_literal,
    check_parameters,
    sensitive_name,
)
from ._object_suggestions import suggestions


class OneTimeRequired(PermissionError):
    def __init__(self):
        super().__init__("This operation may have effects. Approve once for each call.")


class HistoryFull(RuntimeError):
    def __init__(self):
        super().__init__("Operation limit reached. Export source and reset.")


class SourceFull(ValueError):
    def __init__(self):
        super().__init__("Session source is too large. Export and reset first.")


class CallFailed(RuntimeError):
    """Only include reviewed names and the exception class, never its message."""


_ASYNC_ITERATOR = (
    "Async iterators need an async wrapper. Collect a bounded page with "
    "async for and return a list."
)


def _async_call(target):
    # Only run the coroutine body of the approved entry point. A synchronous
    # callable may return someone else's pending work.
    if type(target) is types.MethodType:
        target = target.__func__
    if type(target) is not types.FunctionType:
        return False
    flags = target.__code__.co_flags
    if flags & inspect.CO_ASYNC_GENERATOR:
        raise CallFailed(_ASYNC_ITERATOR)
    if not flags & inspect.CO_COROUTINE:
        return False
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return True
    raise CallFailed("Run this async call in a worker without an active event loop.")


def _async_problem(value):
    # Avoid isinstance and dynamic attribute lookup on an unknown result.
    for base in type.__dict__["__mro__"].__get__(type(value)):
        namespace = type.__dict__["__dict__"].__get__(base)
        if "__anext__" in namespace:
            return _ASYNC_ITERATOR
        if "__await__" in namespace or (
            base is types.GeneratorType
            and value.gi_code.co_flags & inspect.CO_ITERABLE_COROUTINE
        ):
            return "Unresolved awaitable. Await it inside an async def wrapper and return the finished value."
    return None


class IncompleteSource(RuntimeError):
    def __init__(self, recoverable, *, guarded=False):
        self.guarded = guarded
        self.recoverable = recoverable
        if guarded:
            super().__init__(
                "This history needs an explicit replay stop. "
                + (
                    "Save earlier steps or review Export Python instead."
                    if recoverable
                    else "Review Export Python instead."
                )
            )
            return
        super().__init__(
            "A failed operation may have changed live objects. "
            + (
                "Reset to start over or export only the steps before failure."
                if recoverable
                else "Reset before exporting. No earlier completed steps."
            )
        )


def _exception_name(error):
    name = type.__dict__["__name__"].__get__(type(error))
    return name if _public(name) else "Exception"


class StaleSource(PermissionError):
    def __init__(self):
        super().__init__(
            "Source changed. Inspect or release objects, then reset the worker."
        )


# Recognizable effects require fresh consent. Every other call still needs review.
_EFFECTS = frozenset(
    [
        "save",
        "savefig",
        "saveall",
        "savetxt",
        "savez",
        "savez_compressed",
        "extract",
        "extractall",
        "unpack_archive",
        "dump",
        "write",
        "writelines",
        "write_text",
        "write_bytes",
        "open",
        "print",
        "input",
        "exec",
        "eval",
        "compile",
        "system",
        "popen",
        "run",
        "Popen",
        "check_call",
        "check_output",
        "send",
        "sendall",
        "sendmail",
        "send_message",
        "post",
        "put",
        "patch",
        "delete",
        "request",
        "connect",
        "unlink",
        "link",
        "link_to",
        "symlink",
        "symlink_to",
        "hardlink_to",
        "lchmod",
        "lchown",
        "utime",
        "mkfifo",
        "mknod",
        "removedirs",
        "renames",
        "remove",
        "rename",
        "mkdir",
        "makedirs",
        "rmdir",
        "rmtree",
        "touch",
        "chmod",
        "chown",
        "truncate",
        "copyfile",
        "copytree",
        "move",
        "commit",
        "execute",
        "executemany",
        "executescript",
        "publish",
        "upload",
        "to_csv",
        "to_clipboard",
        "to_hdf",
        "to_stata",
        "to_xml",
        "to_orc",
        "to_latex",
        "to_markdown",
        "to_string",
        "to_gbq",
        "to_excel",
        "to_pickle",
        "to_parquet",
        "to_sql",
        "to_feather",
        "to_json",
        "to_html",
        "tofile",
        "show",
        "setattr",
        "delattr",
    ]
)


def _consequential(module, name, receiver):
    if name in _EFFECTS or name.startswith(("write_", "save_", "send_", "delete_")):
        return True
    if module == "builtins" and name in ("getattr", "hasattr"):
        return True
    # Check both the import path and a receiver's defining class. Creating
    # a pool and starting work through a retained pool need separate consent.
    guarded_modules = (
        "multiprocessing",
        "concurrent.futures.process",
        "pty",
        "profile",
        "cProfile",
        "socket",
        "_socket",
        "http.client",
        "ssl",
        "requests",
        "urllib.request",
        "urllib3",
        "httpx",
        "ftplib",
        "smtplib",
    )
    if receiver is not None:
        for base in type.__dict__["__mro__"].__get__(type(receiver)):
            owner = type.__dict__["__module__"].__get__(base)
            if type(owner) is str and any(
                owner == root or owner.startswith(root + ".")
                for root in guarded_modules
            ):
                return True
    if module and any(
        module == root or module.startswith(root + ".") for root in guarded_modules
    ):
        return True
    if module == "tempfile" and name in (
        "mkdtemp",
        "mkstemp",
        "TemporaryDirectory",
        "TemporaryFile",
        "NamedTemporaryFile",
        "SpooledTemporaryFile",
    ):
        return True
    if module in ("subprocess", "shutil", "webbrowser", "runpy"):
        return True
    # Include the platform backends and the whole exec/spawn families.
    if module in ("os", "posix", "nt") and name.startswith(
        ("exec", "spawn", "posix_spawn", "fork", "startfile")
    ):
        return True
    if module in ("os", "posix", "nt") and name in (
        "replace",
        "kill",
        "killpg",
        "chdir",
        "putenv",
        "unsetenv",
    ):
        return True
    if module == "concurrent.futures" and name == "ProcessPoolExecutor":
        return True
    if name in (
        "create_subprocess_exec",
        "create_subprocess_shell",
        "subprocess_exec",
        "subprocess_shell",
        "run_in_executor",
    ):
        return True
    if name == "replace" and receiver is not None:
        from pathlib import Path

        return any(
            base is Path for base in type.__dict__["__mro__"].__get__(type(receiver))
        )
    return False


def _exact_scalar(value):
    # A live reference may have a metaclass that overrides equality.
    return any(type(value) is cls for cls in (str, bytes, int, float, bool, type(None)))


def _immutable_failure(receiver, name, error_type):
    # Review alone doesn't rule out callbacks (str.encode), hidden state
    # (datetime.tzinfo) or context changes (Decimal). Only these native
    # operations on exact receivers with scalar inputs can fail without
    # making later steps uncertain. Never retry the call.
    if error_type is not ValueError and error_type is not OverflowError:
        return False
    return any(
        type(method) is types.MethodDescriptorType
        and type(receiver) is method.__objclass__
        and name == method.__name__
        for method in (
            date.replace,
            str.index,
            str.rindex,
            bytes.index,
            bytes.rindex,
            range.index,
            int.to_bytes,
        )
    )


@dataclass(frozen=True)
class _Step:
    label: str
    callable: str
    replay: str
    expression: str | None
    exception: str | None = None
    asynchronous: bool = False

    def summary(self):
        return {
            "label": self.label,
            "callable": self.callable,
            "replay": self.replay,
            **({"exception": self.exception} if self.exception else {}),
            "status": "completed" if self.expression is not None else "failed",
        }


class Ref:
    """An opaque local dependency, deliberately outside public record types."""

    __slots__ = ("_token",)

    def __init__(self, token):
        self._token = token

    @property
    def token(self):
        return self._token


def _public(name):
    return (
        type(name) is str
        and len(name) <= 256
        and name.isascii()
        and name.isidentifier()
        and not keyword.iskeyword(name)
        and not name.startswith("_")
        and not sensitive_name(name)
    )


def _public_module(module):
    return (
        type(module) is str
        and len(module) <= 512
        and all(map(_public, module.split(".")))
    )


def _methods(value):
    # Avoid dir(), getattr(), isinstance(value, ...) and metaclass overrides.
    methods = {}
    for base in reversed(type.__dict__["__mro__"].__get__(type(value))):
        for name, member in type.__dict__["__dict__"].__get__(base).items():
            if not _public(name):
                continue
            if any(
                type(member) is kind
                for kind in (
                    types.FunctionType,
                    types.MethodDescriptorType,
                    types.ClassMethodDescriptorType,
                    types.BuiltinFunctionType,
                    staticmethod,
                    classmethod,
                )
            ):
                methods[name] = member
            else:
                methods.pop(name, None)
    return methods


def _origin(module):
    """Record the loaded module's origin without importing it again."""
    if not issubclass(type(module), types.ModuleType):
        return None
    namespace = types.ModuleType.__dict__["__dict__"].__get__(module)
    path = namespace.get("__file__")
    if type(path) is not str:
        return None
    try:
        info = os.stat(path)
    except OSError:
        return path, None
    return (
        path,
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


@dataclass(eq=False)
class _Grant:
    owner: object
    declaration: object
    implementation: object
    code: object
    origin: tuple | None
    revision: str

    def matches(self, other):
        return (
            self.owner is other.owner
            and self.declaration is other.declaration
            and self.implementation is other.implementation
            and self.code is other.code
            and self.origin == other.origin
        )


def _module_binding(module, labels):
    # A later import must not overwrite an earlier result, even after release.
    # Labels cannot start with "_". Escape underscores to distinguish a_b from a.b.
    if module.partition(".")[0] in labels:
        return "_module_" + module.replace("_", "__").replace(".", "_")
    return module


def _environment(imports):
    """Describe observed dependencies without evaluating library version hooks."""
    yield f"# Recorded with Python {sys.version.split()[0]}. Check files, random state and external services."
    roots = {name.partition(".")[0] for name in imports} - sys.stdlib_module_names
    if not roots:
        return
    from importlib import metadata

    try:
        index = metadata.packages_distributions()
    except (OSError, ValueError, UnicodeError):
        index = {}
    for root in sorted(roots):
        packages = []
        for name in index.get(root, ()):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", name):
                continue
            try:
                version = metadata.version(name)
            except (metadata.PackageNotFoundError, OSError, ValueError):
                continue
            if version and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+!-]{0,127}", version):
                packages.append(f"{name}=={version}")
        if packages:
            yield f"# {root} provided by " + ", ".join(sorted(set(packages)))
        else:
            yield f"# Provide {root} on the import path. Distribution version unknown."


class ObjectSession:
    """Own result bindings until release or reset. Calls execute trusted code.

    Each result gets its own handle, even when two handles point to the
    same Python object. Release drops one binding, never closes shared data.
    Source keeps the operations needed to create released dependencies.
    """

    def __init__(self, *, limit=256):
        self._pid = os.getpid()
        self._lock = threading.Lock()
        self._limit = limit
        self._values = {}
        self._grants = {}
        self._imports = {}
        self._environment_notes = {}
        self._steps = []
        self._origins = {}
        self._names = set()
        self._source_size = 0
        self._uncertain = None

    @contextmanager
    def _operation(self):
        self._check()
        if not self._lock.acquire(blocking=False):
            raise RuntimeError(
                "Session busy. Wait for the current operation to finish."
            )
        try:
            yield
        finally:
            self._lock.release()

    def _check(self):
        if os.getpid() != self._pid:
            raise RuntimeError(
                "Session belongs to another process. Start a new session."
            )

    def _binding(self, token):
        self._check()
        if type(token) is not str or token not in self._values:
            raise ValueError("Unknown or expired reference. Select a live result.")
        return self._values[token]

    def value(self, token):
        with self._operation():
            return self._binding(token)[0]

    def members(self, token):
        return sorted(_methods(self.value(token)))

    def suggestions(self, token, name):
        with self._operation():
            self._check_sources()
            if not _public(name):
                raise ValueError("Select a public method.")
            method = _methods(self._binding(token)[0]).get(name)
            return suggestions(method, self._values, _public)

    def release(self, token):
        with self._operation():
            self._binding(token)
            del self._values[token]
            for key in list(self._grants):
                if key[0] == token:
                    del self._grants[key]

    def revoke(self):
        with self._operation():
            self._grants.clear()

    def reset(self):
        with self._operation():
            self._values.clear()
            self._grants.clear()
            self._imports.clear()
            self._environment_notes = {}
            self._steps.clear()
            self._origins.clear()
            self._names.clear()
            self._source_size = 0
            self._uncertain = None

    def history(self):
        with self._operation():
            return [step.summary() for step in self._steps]

    def _check_sources(self):
        for name, (module, origin) in self._origins.items():
            if sys.modules.get(name) is not module or _origin(module) != origin:
                self._grants.clear()
                raise StaleSource()

    def _remember(self, name):
        if type(name) is not str:
            return
        module = sys.modules.get(name)
        if module is not None and name not in self._origins:
            self._origins[name] = (module, _origin(module))

    def source(self, *, prefix=False, for_function=False):
        """Return a whole script, or explicitly stop before the first uncertain call."""
        with self._operation():
            self._check_sources()
            stop = self._uncertain
            # Ordinary scripts preserve explicit stops. A reusable function
            # can only contain the calls before the first such barrier.
            if for_function:
                stop = next(
                    (
                        i
                        for i, step in enumerate(self._steps[:stop])
                        if step.expression and step.replay == "consequential"
                    ),
                    stop,
                )
            if prefix is not False and (prefix is not True or stop is None):
                raise ValueError("No failed operation to recover.")
            if stop is not None:
                recoverable = any(s.expression for s in self._steps[:stop])
                if not prefix or not recoverable:
                    raise IncompleteSource(recoverable, guarded=stop != self._uncertain)
            return self._script(stop)

    def _checkpoint(self):
        # The private worker calls this between operations. Format only recorded
        # expressions, without inspecting live objects or scanning distributions.
        return self._script(self._uncertain, checkpoint=True)

    def _script(self, stop, *, checkpoint=False):
        modules = [
            module
            for module, first in self._imports.items()
            if stop is None or first < stop
        ]
        steps = self._steps[:stop]
        runner = _module_binding("asyncio", self._names)
        if any(step.asynchronous for step in steps) and "asyncio" not in modules:
            modules.append("asyncio")
        imports = []
        for module in modules:
            binding = _module_binding(module, self._names)
            alias = f" as {binding}" if binding != module else ""
            imports.append(f"import {module}{alias}")
        lines = []
        for step in steps:
            if step.expression is None:
                continue
            if step.replay == "consequential":
                lines.extend(
                    [
                        "# Review the destination and effects. Remove this stop to repeat the next call.",
                        "import builtins as _builtins",
                        f"raise _builtins.SystemExit('Stopped before {step.callable}')",
                    ]
                )
            warning = "  # Effects unknown" if step.replay == "unknown" else ""
            expr = step.expression
            if step.asynchronous:
                expr = f"{runner}.run({expr})"
            lines.append(f"{step.label} = {expr}{warning}")
        if stop is not None:
            omitted = self._steps[stop]
            reason = (
                f"{omitted.callable} raised {omitted.exception}"
                if stop == self._uncertain
                else f"replay stop before {omitted.callable}"
            )
            lines.append(
                f"# Omitted step {stop + 1} ({reason}) "
                f"and all later steps ({len(self._steps) - stop - 1})."
            )
        if not lines:
            return ""
        # Capture metadata once per set of imports. Saving a reviewed
        # program rechecks live source origins, without scanning every
        # distribution again or replacing the observed environment.
        # Full scripts and pre-stop functions can have different imports.
        key = tuple(modules)
        if not checkpoint and key not in self._environment_notes:
            self._environment_notes[key] = tuple(_environment(modules))
        return "\n".join(
            [
                "# Review inputs and effects before running. Calls may change external state.",
                *self._environment_notes.get(key, ()),
                *imports,
                "",
                *lines,
                "",
            ]
        )

    def _argument(self, item, depth=0):
        if depth > 32:
            raise ValueError(
                "Inputs are cyclic or too deeply nested. Use Ref for live values."
            )
        if type(item) is Ref:
            return self._binding(item.token)
        if type(item) is dict:
            values, fields = {}, []
            for key, child in item.items():
                if type(key) is str:
                    check_literal(key)
                    if sensitive_name(key):
                        raise SensitiveInput()
                if type(key) is not str or key.startswith("_"):
                    raise ValueError("Use public, non-sensitive string keys.")
                values[key], expr = self._argument(child, depth + 1)
                fields.append(f"{key!r}: {expr}")
            return values, "{" + ", ".join(fields) + "}"
        if type(item) in (list, tuple):
            pairs = [self._argument(child, depth + 1) for child in item]
            values = [value for value, _ in pairs]
            text = ", ".join(expr for _, expr in pairs)
            if type(item) is tuple:
                return tuple(values), "(" + text + (",)" if len(values) == 1 else ")")
            return values, "[" + text + "]"
        if (
            item is None
            or type(item) in (str, bytes, int, bool)
            or (type(item) is float and math.isfinite(item))
        ):
            check_literal(item)
            return item, repr(item)
        raise TypeError("Pass finite Python literals or a Ref to a session result.")

    def call(
        self, module, name, args, kwargs, *, approval=None, label=None, revision=None
    ):
        if not _public_module(module):
            raise ValueError("Select a public module.")
        return self._run(None, module, name, args, kwargs, approval, label, revision)

    def invoke(
        self, token, name, args, kwargs, *, approval=None, label=None, revision=None
    ):
        if type(token) is not str:
            raise ValueError("Select a live result.")
        return self._run(token, None, name, args, kwargs, approval, label, revision)

    def _run(self, token, module, name, args, kwargs, approval, label, revision):
        with self._operation():
            if len(self._steps) >= self._limit:
                raise HistoryFull()
            if not _public(name):
                raise ValueError("Select a public, non-sensitive callable.")
            if type(kwargs) is dict and any(
                type(k) is str and sensitive_name(k) for k in kwargs
            ):
                raise SensitiveInput()
            if (
                type(args) is not list
                or type(kwargs) is not dict
                or not all(map(_public, kwargs))
            ):
                raise ValueError(
                    "Use a list of arguments and public, non-sensitive keywords."
                )
            self._check_sources()
            key = (token, module, name)
            if not (type(approval) is str and approval in ("once", "session")) and not (
                approval is None and key in self._grants
            ):
                receiver = self._binding(token)[0] if token is not None else None
                if _consequential(module, name, receiver):
                    raise OneTimeRequired()
                raise PermissionError("Approve this callable once or for this session.")
            from ._object_description import check_shape, selection, validate_revision

            selected = selection(self, key, running=True)
            validate_revision(selected, revision, args, kwargs)
            if selected["requires_once"] and approval != "once":
                raise OneTimeRequired()
            if approval is None and not selected["has_grant"]:
                raise PermissionError("Callable changed. Review and approve again.")
            replay = selected["replay"]
            roots = {m.split(".")[0] for m in [*self._imports, module or ""]}
            if label is None:
                label = f"result_{len(self._steps) + 1}"
                while label in self._names or label in roots:
                    label += "_"
            if not _public(label) or label in self._names or label in roots:
                raise ValueError(
                    "Choose a unique public Python identifier as the result label."
                )
            if (
                module == "builtins"
                and name
                in (
                    "getattr",
                    "hasattr",
                    "setattr",
                    "delattr",
                )
                and (len(args) < 2 or not _public(args[1]))
            ):
                raise ValueError("Choose a public, non-sensitive attribute.")
            positional = [self._argument(arg) for arg in args]
            named = {k: self._argument(v) for k, v in kwargs.items()}
            fields = [expr for _, expr in positional]
            fields.extend(f"{k}={expr}" for k, (_, expr) in named.items())
            prefix = module or self._binding(token)[1]
            operation = f"{prefix}.{name}"
            binding = _module_binding(module, self._names) if module else prefix
            expression = f"{binding}.{name}({', '.join(fields)})"
            # Budget for the encoded reply, including non-ASCII escapes.
            size = len(json.dumps(f"{label} = {expression}")) + len(module or "") + 10
            if module and binding != module and module not in self._imports:
                size += len(f" as {binding}")
            # Reserve room for the runner before resolving or executing the entry point.
            if self._source_size + size + len("_asyncio.run()") > 2 * 1024**2:
                raise SourceFull()
            target, grant = self._resolve(key, approval, len(args), selected)
            check_shape(target, args, kwargs, reviewed=replay == "review")
            asynchronous = _async_call(target)
            if asynchronous:
                size += len("_asyncio.run()")
            error_type = None
            try:
                result = target(
                    *(value for value, _ in positional),
                    **{k: value for k, (value, _) in named.items()},
                )
                if asynchronous:
                    result = asyncio.run(result)
            except (Exception, asyncio.CancelledError) as error:  # noqa: BLE001 - library messages may expose inputs
                error_type = type(error)
                exception = _exception_name(error)
                message = (
                    f"{operation} raised {exception}. Check argument types and values."
                )
            else:
                message = _async_problem(result)
                exception = "CallFailed"
            if message:
                if self._uncertain is None and (
                    replay != "review"
                    or (
                        token is not None
                        and not _immutable_failure(
                            self._binding(token)[0], name, error_type
                        )
                    )
                    or not all(
                        _exact_scalar(v) for v, _ in [*positional, *named.values()]
                    )
                ):
                    self._uncertain = len(self._steps)
                self._steps.append(_Step(label, operation, replay, None, exception))
                if self._uncertain is not None:
                    message += (
                        " Live objects may have changed. Inspect before continuing."
                    )
                raise CallFailed(message) from None
            if approval == "session":
                self._grants[key] = grant
            if module and module not in self._imports:
                if self._uncertain is None:
                    self._environment_notes = {}
                self._imports[module] = len(self._steps)
            self._steps.append(
                _Step(label, operation, replay, expression, asynchronous=asynchronous)
            )
            # Pin inherited declarations before the first method selection.
            for base in type.__dict__["__mro__"].__get__(type(result)):
                self._remember(
                    type.__dict__["__dict__"].__get__(base).get("__module__")
                )
            self._source_size += size
            self._names.add(label)
            handle = secrets.token_urlsafe(24)
            self._values[handle] = (result, label)
            return handle

    def _resolve(self, key, approval, arity, selected):
        token, module, name = key
        if module:
            from ._object_description import check_import

            check_import(module, selected["origin"])
            if (
                approval is None
                and sys.modules.get(module) is not self._grants[key].owner
            ):
                del self._grants[key]
                raise PermissionError("Module changed. Review and approve again.")
            try:
                receiver = importlib.import_module(module)
            except ModuleNotFoundError:
                raise ModuleNotFoundError(
                    f"Cannot import {module}. Check the package and its dependencies."
                ) from None
            if selected["origin"] not in ("built-in", "frozen"):
                info = _origin(receiver)
                if not info or os.path.realpath(info[0]) != os.path.realpath(
                    selected["origin"]
                ):
                    raise StaleSource()
            # Package initialization can change a dependency or stub that
            # contributed to the form between static review and execution.
            try:
                if not selected["snapshot"].unchanged():
                    raise StaleSource()
            except (OSError, ValueError):
                raise StaleSource() from None
            prefix = module
            revision = types.ModuleType.__dict__["__dict__"].__get__(receiver).get(name)
            if revision is None and approval != "once":
                raise OneTimeRequired()
            origin = receiver
            self._remember(module)
        else:
            receiver, prefix = self._binding(token)
            revision = _methods(receiver).get(name)
            if revision is None:
                raise ValueError("Select a listed public method.")
            owner = type.__dict__["__dict__"].__get__(type(receiver)).get("__module__")
            origin = sys.modules.get(owner) if type(owner) is str else None
        if approval is None and revision is not self._grants[key].declaration:
            del self._grants[key]
            raise PermissionError("Callable changed. Review and approve again.")
        try:
            target = getattr(receiver, name)
        except AttributeError:
            raise ValueError(
                f"Cannot find {prefix}.{name}. Check the selected name."
            ) from None
        if not callable(target):
            raise TypeError("Select a callable function, class or method.")
        implementation = target
        if type(target) is types.MethodType:
            implementation = target.__func__
        elif type(target) is type:
            implementation = target.__init__
        elif (
            token
            and type(target) is types.BuiltinFunctionType
            and target.__self__ is receiver
        ):
            implementation = revision
        code = (
            implementation.__code__
            if type(implementation) is types.FunctionType
            else None
        )
        check_parameters(target, arity)
        if code is not None:
            self._remember(implementation.__module__)
        grant = None
        if approval != "once":
            grant = _Grant(
                receiver,
                revision,
                implementation,
                code,
                _origin(origin),
                selected["revision"],
            )
            if approval is None and not self._grants[key].matches(grant):
                del self._grants[key]
                raise PermissionError("Callable changed. Review and approve again.")
        return target, grant
