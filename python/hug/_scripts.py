"""Static selection and bounded execution for explicitly named, trusted files."""

import ast
import json
import keyword
import os
import re
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from types import ModuleType

from . import _native

LIMIT = 1024 * 1024
TIMEOUT = 30


@contextmanager
def _process(argument):
    # Isolate the supervisor from both the terminal and the script's group.
    # A script stopped by job control cannot stop its own cleanup.
    supervised = os.name == "posix"
    command = (
        [
            sys.executable,
            "-I",
            "-S",
            str(Path(__file__).with_name("_script_host.py")),
            argument,
        ]
        if supervised
        else [sys.executable, "--", argument]
    )
    child = subprocess.Popen(
        command,
        stdin=subprocess.PIPE if supervised else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=supervised,
    )
    try:
        yield child
    finally:
        if child.stdin:
            child.stdin.close()
        else:
            child.kill()
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def _executable(node, forced):
    """Look for an action in a module statement, never inside a definition."""
    if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    if isinstance(node, (ast.Raise, ast.Assert)):
        return node.lineno
    if isinstance(node, ast.Expr) and isinstance(
        node.value, (ast.Call, ast.ListComp, ast.SetComp, ast.DictComp)
    ):
        return node.lineno
    if (
        forced
        and isinstance(node, (ast.Assign, ast.AnnAssign))
        and isinstance(node.value, ast.Call)
    ):
        return node.lineno
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.stmt, ast.ExceptHandler, ast.match_case)) and (
            line := _executable(child, forced)
        ):
            return line
    return None


def _conflict(tree, source, forced):
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.Lambda)):
            return f"{'Class' if isinstance(node, ast.ClassDef) else 'Lambda'} at line {node.lineno}."
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.decorator_list:
                return f"Decorated function at line {node.lineno}."
            if not forced:
                return (
                    f"Function at line {node.lineno}. Use --script for plain helpers."
                )
        if isinstance(node, ast.Name) and node.id in (
            "__all__",
            "__import__",
            "exec",
            "eval",
            "globals",
            "locals",
            "setattr",
        ):
            return f"Export or dynamic definition at line {node.lineno}."
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[0] == "hug"
            or isinstance(node, ast.alias)
            and (node.name == "*" or node.name.split(".")[0] == "hug")
        ):
            return f"Hug or wildcard import at line {node.lineno}."
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Call):
            return f"Dynamic call at line {node.lineno}."
    if source.entries or source.composed or source.groups or source.blocked:
        return "Review the existing API declarations."
    return None


def _check_path(path):
    root = Path.cwd() if path.is_relative_to(Path.cwd()) else path.parent
    for parent in path.parents:
        if (parent / "pyproject.toml").exists() or (parent / ".hugignore").exists():
            root = parent
        if parent == Path.cwd() or (parent / ".git").exists():
            break
    _native.check_project_file(root, path)


def file_plan(path, surface, explicit=False, *, forced=False, read_only=False):
    """Only direct file callers opt in. Never infer from an empty selection."""
    from ._surfaces import Entry, Plan, scan, select

    argument = os.fspath(path)
    path = Path(os.path.abspath(path))
    if path.suffix != ".py" or not path.is_file():
        raise ValueError("Choose a regular .py file.")
    data = path.read_bytes()
    tree = ast.parse(data, filename=str(path))
    source = scan(path, tree=tree)
    reason = _conflict(tree, source, forced)
    line = None if reason else _executable(tree, forced)
    if explicit or path.name == "__init__.py":
        reason = "Choose a non-package file without --explicit."
    if reason or not line:
        reason = reason or "Add an executable statement such as print(...)."
        if forced or read_only:
            raise ValueError(f"Cannot select a script. {reason}")
        plan = select(source, surface, explicit)
        if not plan.entries and not explicit:
            plan.script_hint = reason
        return plan
    _check_path(path)
    name = re.sub("[^a-zA-Z0-9_]+", "_", path.stem).strip("_") or "script"
    if name[0].isdigit() or keyword.iskeyword(name):
        name = "script_" + name
    name = name[:64]
    script = Script(path, name, ast.get_docstring(tree), data, forced, argument)
    kind = ("get" if read_only else "post") if surface == "serve" else "script"
    entry = Entry(kind, "/" + name if surface == "serve" else name, name, line)
    return Plan(
        path, surface, "script", [entry], {}, False, None, False, {}, script=script
    )


@dataclass(frozen=True)
class Script:
    path: Path
    name: str
    doc: str | None
    data: bytes
    forced: bool
    argument: str

    def describe(self):
        import shlex

        target = ("--script " if self.forced else "") + shlex.quote(self.argument)
        print(f"# {self.name}() → text\n")
        print(self.doc or "Runs the trusted file as a Python script.")
        if metadata := json.loads(_native.project_script(self.path)):
            if requires := metadata["requires_python"]:
                print(f"\nRequires Python {requires}")
            if dependencies := metadata["dependencies"]:
                print("\nDependencies: " + ", ".join(dependencies))
        print(f"\n`hug run {target}` · no inputs · stdout as text · stdin closed")
        print(
            f"\nPOST /{self.name} with {{}}. Choose Run in web, ui or tui. MCP exposes one tool."
        )
        print(
            "Adding a function switches to function discovery. Guard top-level effects with __main__."
        )

    def module(self):
        from ._requirements import verify

        if metadata := json.loads(_native.project_script(self.path)):
            verify(metadata["requires_python"], metadata["dependencies"])
        module = ModuleType("_hug_script")
        module.__file__ = str(self.path)
        module.__doc__ = self.doc
        module.__hug_docs__ = {
            "title": self.path.name,
            "description": self.doc,
            "openapi_url": "/openapi.json",
        }
        # Keep the script route even for docs.py and redoc.py.
        for page in ("docs", "redoc"):
            if self.name != page:
                module.__hug_docs__[page + "_url"] = "/" + page
        return module

    def bind(self, entry):
        from ._registry import Registration

        def run() -> str:
            status, stdout, _ = self.execute()
            if status:
                raise RuntimeError("Script failed. Check the outcome before retrying.")
            return stdout.decode("utf-8")

        run.__name__ = run.__qualname__ = self.name
        run.__doc__ = self.doc or "Run the script and return its standard output."
        if entry.kind == "script":
            return run, None
        return run, Registration(
            entry.kind,
            entry.name,
            run,
            None,
            {},
            None,
            entry.line,
            media_type="text/plain; charset=utf-8",
            auto_head=False,
        )

    def cli(self, selector, args):
        if selector in ("-h", "--help") and not args:
            self.describe()
            return 0
        if selector or args:
            raise ValueError("Scripts accept no arguments. Use hug run FILE.py.")

        # Command workers own their signal handlers. Unwind through child cleanup.
        def terminate(signum, frame):
            raise SystemExit(128 + signum)

        previous = signal.signal(signal.SIGTERM, terminate)
        try:
            status, stdout, stderr = self.execute()
        except KeyboardInterrupt:
            return 130
        finally:
            signal.signal(signal.SIGTERM, previous)
        sys.stderr.buffer.write(stderr)
        sys.stdout.buffer.write(stdout)
        return status if status >= 0 else 128 - status

    def execute(self):
        from .extensions import check_cancelled

        def check_active():
            from concurrent.futures import CancelledError

            check_cancelled()
            if _native.cancelled():
                raise CancelledError

        _check_path(self.path)
        if (
            Path(os.path.abspath(self.argument)) != self.path
            or self.path.read_bytes() != self.data
        ):
            raise ValueError("Script changed. Review the new source and restart.")
        check_active()
        with _process(self.argument) as child:
            return _capture(child, check_active)


def _capture(child, check_active):
    done = Event()
    output = [b"", b""]

    def drain(index, pipe):
        with pipe:
            output[index] = pipe.read(LIMIT + 1)
        done.set()

    readers = [
        Thread(target=drain, args=(i, pipe), daemon=True)
        for i, pipe in enumerate((child.stdout, child.stderr))
    ]
    deadline = time.monotonic() + TIMEOUT
    try:
        for thread in readers:
            thread.start()
        while True:
            check_active()
            finished = not any(t.is_alive() for t in readers)
            if any(len(stream) > LIMIT for stream in output):
                raise ValueError("Script output exceeded 1 MiB per stream.")
            if finished and child.poll() is not None:
                return child.returncode, *output
            if time.monotonic() >= deadline:
                raise ValueError("Script timed out. Check the outcome before retrying.")
            done.wait(0.025)
            done.clear()
    finally:
        if child.stdin:
            child.stdin.close()
        else:
            child.kill()
        for thread in readers:
            if thread.is_alive():
                thread.join(timeout=1)
