"""Load one explicitly selected, trusted callable in its own interpreter."""

import importlib
import importlib.util
import inspect
import os
import sys
from pathlib import Path
from typing import Literal, get_args, get_origin

from . import _native
from ._projection import ProjectionError, compile_result


def _load(path: Path):
    # -B suppresses writes but Python may still read stale timestamp-based
    # bytecode. Use a non-directory prefix so imports read live source.
    sys.pycache_prefix = str(path)
    parent = path.parent
    parts = [] if path.name == "__init__.py" else [path.stem]
    while (parent / "__init__.py").is_file():
        parts.insert(0, parent.name)
        parent = parent.parent
    sys.path.insert(0, str(parent))
    if parent != path.parent:
        module = importlib.import_module(".".join(parts))
    else:
        spec = importlib.util.spec_from_file_location("_hug_target", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    if Path(module.__file__).resolve() != path:
        raise ValueError(f"Expected {path}, imported {module.__file__}")
    return module


def _fields(signature):
    empty = inspect.Parameter.empty
    for name, param in signature.parameters.items():
        if param.kind not in (
            param.POSITIONAL_ONLY,
            param.POSITIONAL_OR_KEYWORD,
            param.KEYWORD_ONLY,
        ):
            raise ValueError(f"{name}: unsupported parameter kind {param.kind}")
        if name.startswith("_"):
            if param.default is empty:
                raise ValueError(f"{name}: private inputs need a default or provider")
            continue
        annotation = param.annotation
        if annotation is empty and param.default is not empty:
            annotation = type(param.default)
        choices = []
        if get_origin(annotation) is Literal:
            choices = list(get_args(annotation))
            if not choices or not all(type(option) is str for option in choices):
                raise ValueError(f"{name}: use string Literal choices")
            annotation = str
        if annotation not in (str, int, float, bool):
            raise ValueError(
                f"{name}: choose a supported Python type such as {name}: str"
            )
        if param.default is not empty and (
            type(param.default) is not annotation
            or (choices and param.default not in choices)
        ):
            raise ValueError(f"{name}: default does not match the declared type")
        yield (
            name,
            annotation.__name__,
            choices,
            None if param.default is empty else param.default,
            param.kind == param.KEYWORD_ONLY,
        )


def _examples(target, function, name):
    # Only explicit examples are permission to execute tests. A finder that
    # walks the module would also execute unrelated docstrings.
    import doctest

    runner = doctest.DocTestRunner()
    try:
        test = doctest.DocTestParser().get_doctest(
            inspect.getdoc(function) or "",
            vars(target),
            name,
            target.__file__,
            None,
        )
    except ValueError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 2
    results = runner.run(test, out=sys.stderr.write)
    if not results.attempted:
        print(
            f"{name}: no runnable examples. Add a >>> call and its expected "
            "output to the function docstring.",
            file=sys.stderr,
        )
        return 2
    print(f"{name}: {results.attempted} examples, {results.failed} failed")
    return int(bool(results.failed))


def main():
    version, action, filename, name, *args = sys.argv[1:]
    if _native.version() != version:
        sys.exit(
            f"Expected Hug {version}, found {_native.version()} in {sys.executable}. "
            "Set HUG_PYTHON to the interpreter containing the matching Hug wheel."
        )
    script = os.environ.pop("HUG_INTERNAL_SCRIPT", None)
    if script:
        import json

        from ._requirements import verify

        metadata = json.loads(script)
        try:
            verify(metadata["requires_python"], metadata["dependencies"])
        except ValueError as exc:
            print(f"{filename}:{metadata['line']}: {exc}", file=sys.stderr)
            return 2
        print(f"Script requirements verified with {sys.executable}", file=sys.stderr)
    target = _load(Path(filename))
    function = getattr(target, name)
    if getattr(inspect.unwrap(function), "__module__", None) != target.__name__:
        sys.exit(f"{name} no longer matches its declaration in {filename}")
    if action in ("ui", "serve", "test") and name not in getattr(
        target, "__all__", [name]
    ):
        sys.exit(f"{name} is not exported by {filename}")
    if action == "test":
        return _examples(target, function, name)
    try:
        signature = inspect.signature(function, eval_str=True)
        fields = list(_fields(signature))
        project = compile_result(signature.return_annotation)
        for field, _, choices, *_ in fields:
            lower = field.lower()
            parts = lower.split("_")
            sensitive = any(
                word in lower
                for word in (
                    "password",
                    "token",
                    "secret",
                    "credential",
                    "api_key",
                    "apikey",
                    "passphrase",
                    "passcode",
                    "passwd",
                )
            ) or any(word in parts for word in ("pin", "otp", "pwd"))
            if (sensitive and (action != "run" or choices)) or (
                choices and "key" in parts
            ):
                raise ValueError(f"{field}: secret values require a custom interface")
    except (TypeError, ValueError, NameError) as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        if action == "ui":
            print("Try hug ui --help for a typed wrapper example.", file=sys.stderr)
        return 2
    doc = inspect.getdoc(function) or ""
    positional = tuple(
        (p.name, p.default)
        for p in signature.parameters.values()
        if p.kind == p.POSITIONAL_ONLY
    )

    def invoke(**kwargs):
        values = [kwargs.pop(key, default) for key, default in positional]
        return function(*values, **kwargs)

    call = invoke if positional else function

    def execute(handler):
        def invoke_public(**kwargs):
            return project(handler(**kwargs))

        return _native.execute(action, invoke_public, name, doc, fields, args)

    try:
        if inspect.iscoroutinefunction(function):
            return _async_worker(call, execute)
        return execute(call)
    except KeyboardInterrupt:
        return 0 if action in ("ui", "serve") else 130
    except ProjectionError as exc:
        print(f"{name}: {exc}", file=sys.stderr)
        return 1


def _async_worker(function, execute):
    """Share one event loop per generation. Never block the network executor."""
    import asyncio
    from threading import Thread

    loop = asyncio.new_event_loop()

    def invoke(**kwargs):
        return asyncio.run_coroutine_threadsafe(function(**kwargs), loop).result()

    thread = Thread(target=loop.run_forever, name="hug-async")
    thread.start()
    try:
        return execute(invoke)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        loop.run_until_complete(loop.shutdown_asyncgens())
        loop.run_until_complete(loop.shutdown_default_executor())
        loop.close()


if __name__ == "__main__":
    sys.exit(main())
