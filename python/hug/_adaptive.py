"""Bind selected local tools to a single window or one loopback page."""

import inspect

from . import _native
from ._registry import declarations as bindings
from ._signatures import signature


def _page(forms, layout, functions, groups):
    previous = None
    placements = []
    for (plan, settings), function in zip(forms, functions, strict=True):
        key = plan[1]
        if groups and groups[key] != previous:
            previous = groups[key]
            placements.append(("heading", previous, 2))
        prepared = _native.prepare_form(plan, settings)
        placements.append(
            ("adaptive_form", key, prepared, None, (), None, function, False, {})
        )

    def build(_authorization=None):
        return None, (layout, placements)

    return build, "tools", "Tools", []


def select(module, names):
    from . import _worker

    if (
        bindings(module)
        or "__hug_site__" in vars(module)
        or "__hug_assets__" in vars(module)
    ):
        raise ValueError("Choose an authored interface or a plain module.")
    functions = []
    for name in names:
        function, _ = _worker._select(module, "ui", name, adaptive=True)[0]
        if (
            not inspect.isfunction(function)
            or function.__qualname__ != name
            or function.__module__ != module.__name__
            or name.startswith("_")
            or any(k.startswith("_") for k in signature(function).parameters)
        ):
            raise ValueError("Check the public signatures before opening these tools.")
        functions.append(function)

    return functions


def launch(path, module, args, layout, desktop, marker):
    from . import _worker

    if layout not in ("stack", "grid", "sidebar"):
        raise ValueError("Choose a supported layout.")
    no_open = args[-1:] == ["--no-open"]
    names = []
    groups = {}
    group = None
    arguments = iter(args[:-1] if no_open else args)
    for name in arguments:
        if name == "--group":
            group = next(arguments, None)
            continue
        names.append(name)
        if group is not None:
            groups[name] = group
    if len(names) < 2 or len(set(names)) != len(names):
        raise ValueError("Select distinct public tools.")
    functions = select(module, names)

    def execute(await_result):
        forms = []
        with _worker.planning():
            for function in functions:
                plan = _worker._handler(
                    function,
                    signature(function),
                    "ui",
                    None,
                    await_result,
                )
                settings = _native.presentation(path, plan[1], [f[0] for f in plan[3]])
                forms.append((plan, settings))
        if desktop:
            from . import _adaptive_desktop

            return _adaptive_desktop.launch(forms, layout, groups=groups)
        page = _page(forms, layout, functions, groups)
        _native.dev(
            [("page", "/", page, None, None, None, None)],
            [],
            None,
            None,
            None,
            (not no_open, "/"),
            marker,
        )
        return 0

    return _worker._async_worker(execute)
