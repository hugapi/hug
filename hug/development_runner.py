"""hug/development_runner.py

Contains logic to enable execution of hug APIS locally from the command line for development use

Copyright (C) 2016  Timothy Edmund Crosley

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and
to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or
substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR
OTHER DEALINGS IN THE SOFTWARE.
"""

from __future__ import absolute_import

import importlib
import importlib.util
import os
import sys
import time

from hug._version import current
from hug.api import API
from hug.route import cli
from hug.types import boolean, number


def _load_file(path):
    name = os.path.splitext(os.path.abspath(path))[0]
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _watch_files(interval):
    """Check imported source files between requests without interrupting the main thread."""
    files = {}
    last_check = None

    def changed():
        nonlocal last_check
        now = time.monotonic()
        if last_check is not None and now - last_check < interval:
            return False
        last_check = now
        for module in list(sys.modules.values()):
            path = getattr(module, "__file__", None)
            if path and path.endswith(".py") and path not in files:
                try:
                    files[path] = os.stat(path).st_mtime_ns
                except OSError:
                    continue
        for path, modified in files.items():
            try:
                if os.stat(path).st_mtime_ns == modified:
                    continue
            except OSError:
                pass
            print("Reloading due to file change: {}".format(path))
            return True
        return False

    return changed


@cli(version=current)
def hug(
    file: "A Python file that contains a Hug API" = None,
    module: "A Python module that contains a Hug API" = None,
    host: "Interface to bind to" = "",
    port: number = 8000,
    no_404_documentation: boolean = False,
    manual_reload: boolean = False,
    interval: number = 1,
    command: "Run a command defined in the given module" = None,
    silent: boolean = False,
):
    """Hug API Development Server"""
    initial_modules = set(sys.modules)
    api_module = None
    if file and module:
        print("Error: can not define both a file and module source for Hug API.")
        sys.exit(1)
    if file:
        sys.path.append(os.path.dirname(os.path.abspath(file)))
        sys.path.append(os.getcwd())
        api_module = _load_file(file)
    elif module:
        sys.path.append(os.getcwd())
        api_module = importlib.import_module(module)
    if not api_module or not hasattr(api_module, "__hug__"):
        print("Error: must define a file name or module that contains a Hug API.")
        sys.exit(1)

    api = API(api_module, display_intro=not silent)
    if command:
        if command not in api.cli.commands:
            print(str(api.cli))
            sys.exit(1)

        flag_index = (sys.argv.index("-c") if "-c" in sys.argv else sys.argv.index("--command")) + 1
        sys.argv = sys.argv[flag_index:]
        api.cli.commands[command]()
        return

    show_intro = not silent
    while True:
        changed = None if manual_reload else _watch_files(interval)
        try:
            api.http.serve(host, port, no_404_documentation, show_intro, should_reload=changed)
        except KeyboardInterrupt:
            return
        if manual_reload:
            return
        show_intro = False
        importlib.invalidate_caches()
        for name in set(sys.modules) - initial_modules:
            if (getattr(sys.modules.get(name), "__file__", "") or "").endswith(".py"):
                sys.modules.pop(name, None)
        api_module = _load_file(file) if file else importlib.import_module(module)
        api = API(api_module)
