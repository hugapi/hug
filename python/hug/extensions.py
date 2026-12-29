"""Public extension contract. Discovery only reads installed distribution data."""

import json
import keyword
import re
import sys
import tomllib
from collections.abc import Callable, Iterator
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module, metadata
from pathlib import Path

API = 1
_COMMANDS = {
    "extensions",
    "build",
    "install",
    "completion",
    "design",
    "example",
    "review",
    "diff",
    "dev",
    "inspect",
    "start",
    "profile",
    "serve",
    "deploy",
    "status",
    "rollback",
    "undeploy",
    "execution",
    "list",
    "adapt",
    "library",
    "check",
    "docs",
    "test",
    "run",
    "mcp",
    "tui",
    "ui",
    "web",
    "help",
    "lsp",
}


class Kind(StrEnum):
    DECORATOR = "decorator"
    COMMAND = "command"
    GROUP = "group"
    TYPE = "type"
    INTERFACE = "interface"
    CONFIG = "config"
    BACKEND = "backend"
    PANEL = "studio"
    FLUTTER = "flutter"
    TUI = "tui"
    MCP = "mcp"
    DOCS = "docs"
    INSPECT = "inspect"
    FUNCTION = "function"


@dataclass(frozen=True)
class Hook:
    distribution: str
    kind: Kind
    name: str
    target: str
    description: str = ""

    def load(self):
        module, name = self.target.split(":")
        return getattr(import_module(module), name)


def _settings():
    path = Path("pyproject.toml")
    config = (
        tomllib.loads(path.read_text("utf8"))
        .get("tool", {})
        .get("hug", {})
        .get("extensions", {})
        if path.is_file()
        else {}
    )

    def names(key):
        items = config.get(key, [])
        if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
            raise ValueError(f"Expected a list of distributions for {key}")
        return set(items)

    return names("enabled"), names("disabled")


def _read(ep):
    dist = ep.dist
    package = ep.value
    if not package.isidentifier() or ep.name != dist.name:
        raise ValueError(f"Invalid extension identity for {dist.name}")
    path = f"{package}/hug-extension.json"
    if path not in map(str, dist.files or ()):
        raise ValueError(f"{dist.name} missing {path}")
    data = json.loads(dist.locate_file(path).read_bytes())
    if (
        not isinstance(data, dict)
        or set(data) != {"api", "hooks"}
        or not isinstance(data["hooks"], list)
    ):
        raise ValueError(f"Malformed extension {dist.name}")
    interval = data["api"]
    if (
        not isinstance(interval, list)
        or len(interval) != 2
        or not all(type(x) is int for x in interval)
        or not interval[0] <= API <= interval[1]
    ):
        raise ValueError(f"{dist.name} incompatible with hug.extensions {API}")
    for item in data["hooks"]:
        if (
            not isinstance(item, dict)
            or not {"name", "target", "kind"}
            <= item.keys()
            <= {"name", "target", "kind", "description"}
            or not all(isinstance(v, str) for v in item.values())
        ):
            raise ValueError(f"Malformed hook in {dist.name}")
        hook = Hook(
            dist.name,
            Kind(item["kind"]),
            item["name"],
            item["target"],
            item.get("description", ""),
        )
        if (
            not re.fullmatch(r"[a-z][a-z0-9_]*", hook.name)
            or keyword.iskeyword(hook.name)
            or not re.fullmatch(
                package + r"(?:\.[a-zA-Z_]\w*)*:[a-zA-Z_]\w*", hook.target
            )
        ):
            raise ValueError(f"Invalid hook in {dist.name}")
        yield hook


def namespace(kind):
    if kind in (Kind.COMMAND, Kind.GROUP):
        return "command"
    if kind in (Kind.FUNCTION, Kind.DECORATOR, Kind.TYPE):
        return "alias"
    return kind.value


def discover(*, include_disabled=False) -> tuple[Hook, ...]:
    enabled, disabled = _settings()
    found = set()
    hooks = {}
    hug = sys.modules["hug"]
    reserved = (
        set(vars(hug))
        | set(hug.__all__)
        | {p.stem for p in Path(__file__).parent.iterdir()}
    )
    for ep in metadata.entry_points(group="hug.extensions"):
        if ep.name in disabled and not include_disabled:
            continue
        found.add(ep.name)
        for hook in _read(ep):
            space = namespace(hook.kind)
            key = (space, hook.name)
            if (
                key in hooks
                or (space == "alias" and hook.name in reserved)
                or (space == "command" and hook.name in _COMMANDS)
            ):
                raise ValueError(
                    f"Reserved or duplicate {space} {hook.name} in {ep.name}"
                )
            hooks[key] = hook
    if missing := enabled - disabled - found:
        raise ValueError(
            "Missing extension. Run pip install " + " ".join(sorted(missing))
        )
    return tuple(hooks.values())


def resolve(kind: Kind, name: str):
    """Deliberate selection of a public hook."""
    for hook in discover():
        if hook.kind == kind and hook.name == name:
            return hook.load()
    raise LookupError(f"No enabled {kind} named {name}. Check hug extensions list.")


def alias(name):
    if not name.startswith("_"):
        for hook in discover():
            if namespace(hook.kind) == "alias" and hook.name == name:
                return hook.load()
    raise AttributeError(
        f"No hug.{name}. Install its extension and check hug extensions list."
    )


@dataclass(frozen=True)
class Progress:
    fraction: float
    message: str


_sink: ContextVar[Callable[[Progress], None] | None] = ContextVar(
    "progress", default=None
)
_cancel: ContextVar[Callable[[], bool]] = ContextVar("cancel", default=lambda: False)


@contextmanager
def execution(
    report: Callable[[Progress], None], cancelled: Callable[[], bool] = lambda: False
):
    sink = _sink.set(report)
    cancel = _cancel.set(cancelled)
    try:
        yield
    finally:
        _cancel.reset(cancel)
        _sink.reset(sink)


def check_cancelled():
    if _cancel.get()():
        raise CancelledError()


def progress(value, message=""):
    """Emit a fraction or wrap a sized iterable, counting completed items."""
    check_cancelled()
    if isinstance(value, (float, int)):
        if not 0 <= value <= 1 or not isinstance(message, str):
            raise ValueError("Expected a fraction in [0, 1] and text")
        if sink := _sink.get():
            sink(Progress(float(value), message))
        return

    def iterate() -> Iterator:
        total = len(value) if hasattr(value, "__len__") else None
        for index, item in enumerate(value, 1):
            check_cancelled()
            yield item
            if total:
                progress(index / total, message)
        if not total:
            progress(1, message)

    return iterate()


@contextmanager
def observe_effects(report):
    """Observe receipts without changing approval, handlers or declared bounds."""
    from ._effects import _audits, _bind

    with _bind(_audits, (*_audits.get(), report)):
        yield


def load_application(path: Path):
    """Import an explicitly trusted application using Hug's normal loader."""
    from ._worker import _load

    return _load(path.resolve())


def invoke(function, /, *args, **kwargs):
    """Run a trusted local binding, refusing unsatisfied adapter policy."""
    from ._local import call, raw
    from ._surfaces import check_policy

    fn = raw(function)
    check_policy(sys.modules[fn.__module__], fn, None)
    return call(function, *args, **kwargs)


def aliases():
    """Editor names without importing contribution modules."""
    return {h.name: h.target for h in discover() if namespace(h.kind) == "alias"}
