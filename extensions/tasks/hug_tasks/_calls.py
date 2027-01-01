"""Bind and run a task. The core does it alone, and hug-dev for more functions.

With hug-dev a task may also be asynchronous, leave out a type, take supplied
values and use managed effects.
"""

import sys
from contextvars import copy_context
from functools import wraps
from weakref import WeakKeyDictionary

import hug

try:
    from hug.extensions import (
        before_effect,
        bind_inputs,
        implicit_functions,
        invoke,
        load_application,
        project_plan,
        validate_call,
    )
except ModuleNotFoundError as error:
    if error.name != "hug.extensions":
        raise
    from contextlib import nullcontext

    _prepared: WeakKeyDictionary = WeakKeyDictionary()

    def _prepare(function):
        found = _prepared.get(function)
        if found is None:
            found = _prepared[function] = hug.prepare(function)
        return found

    def before_effect(observe):
        """Managed effects are a part of hug-dev, so there is none to observe."""
        return nullcontext()

    def _bind(function, args, kwargs):
        from inspect import signature

        return signature(function).bind(*args, **kwargs).arguments

    def validate_call(function, /, *args, **kwargs):
        """Check the names of the inputs. Their values may not be known yet."""
        _prepare(function)
        _bind(function, args, kwargs)

    def bind_inputs(function, values):
        """Words from a command line, by position."""
        return (), _bind(function, values, {})

    def invoke(function, /, *args, **kwargs):
        """Check the values that the queue kept, run the function, check its result."""
        prepared = _prepare(function)
        given = _bind(function, args, kwargs)
        # A command line gave words, and JSON has no other form for a date.
        kinds = {item["name"]: item["kind"] for item in prepared.description["inputs"]}
        words = {
            name: value
            for name, value in given.items()
            if type(value) is str and kinds[name] not in ("str", "date", "time")
        }
        others = {name: value for name, value in given.items() if name not in words}
        checked, problems = prepared.examine(words, "text")
        right, wrong = prepared.examine(others, "json")
        for name, problem in (problems | wrong).items():
            raise hug.InputError(name, problem)
        # The program that submitted the task answers for it.
        return prepared.run(checked | right, confirmed=True)

    def load_application(path):
        """Import an application that the person at the command line named."""
        from importlib.util import module_from_spec, spec_from_file_location

        path = path.resolve()
        spec = path.is_file() and spec_from_file_location(path.stem, path)
        if not spec:
            raise ValueError(f"No application at {path}")
        sys.path.insert(0, str(path.parent))
        module = sys.modules[path.stem] = module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def implicit_functions(module):
        raise ValueError("Mark a function of the application with @hug_tasks.task()")

    def project_plan(command, name):
        raise ValueError(
            'Project plans need hug-dev. Install it with: pip install "hug[dev]"'
        )


def in_context(function):
    """Give a thread the context of the caller, such as the running job."""
    context = copy_context()

    @wraps(function)
    def run(*args, **kwargs):
        return context.copy().run(function, *args, **kwargs)

    return run
