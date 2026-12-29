"""Build an explicitly selected terminal application with a local Linux runtime."""

import json
import re
import shutil
import sys
from pathlib import Path

from .._bundle import _LIMIT, _read
from .._portable import _copy_runtime, _install, _review_imports
from .._standalone import _check
from .distribution import _linux_package


def build(project, identifier, output, number, runtime, wheels, include):
    if sys.platform != "linux" or not re.fullmatch(
        r"[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*){2,}", identifier
    ):
        raise ValueError(
            "Choose a reverse-domain terminal application identifier on Linux"
        )
    if type(number) is not int or not 1 <= number < 10**18:
        raise ValueError("Choose a positive Linux build number of at most 18 digits")
    name = identifier.split(".")[-1]
    if name in {"runtime", "seeds"}:
        raise ValueError("Use an application name other than runtime or seeds")
    _check(p.name for p in wheels)
    entry = project / "app.py"
    source = _read(entry)
    compile(source, "app.py", "exec")
    seeds = {}
    size = len(source.encode())
    for filename in include:
        if (
            not re.fullmatch(r"[A-Za-z0-9_-]+\.(json|toml)", filename)
            or filename in seeds
        ):
            raise ValueError("Include each public JSON or TOML seed once by filename")
        data = _read(project / filename).encode()
        size += len(data)
        if size > _LIMIT:
            raise ValueError("Keep app.py and all seed files within two MiB")
        seeds[filename] = data

    output.mkdir(mode=0o700, parents=True)
    try:
        root = output / "bundle"
        root.mkdir()
        interpreter = root.resolve() / "runtime"
        _copy_runtime(runtime.resolve(), interpreter)
        hashes, libraries = _install(interpreter, wheels)
        missing = _review_imports(
            interpreter, {"target": "app.py", "files": {"app.py": source}}
        )
        if missing:
            raise ValueError(
                "Check direct imports and trusted wheels before packaging app.py: "
                + missing[:500]
            )
        (root / "app.py").write_bytes(source.encode())
        (root / "seeds").mkdir()
        for filename, data in seeds.items():
            (root / "seeds" / filename).write_bytes(data)
        shutil.copyfile(
            Path(__file__).with_name("terminal_entry.py"), root / "entry.py"
        )
        launcher = root / name
        launcher.write_text("""#!/bin/sh
set -eu
umask 077
unset CDPATH
cd -P -- "$(dirname -- "$0")"
unset PYTHONHOME PYTHONPATH
exec ./runtime/bin/python -IB ./entry.py "$@"
""")
        launcher.chmod(0o755)
        model = {"name": name, "appId": identifier, "tokens": {}}
        package, verification = _linux_package(root, output, model, number)
        receipt = {
            "platform": "linux",
            "name": name,
            "appId": identifier,
            "build": number,
            "dataVersion": 1,
            "runtime": "python",
            "artifact": "bundle",
            "entry": "app.py",
            "wheels": hashes,
            "libraries": libraries,
            "seeds": sorted(seeds),
            "signing": "unverified",
            "installer": package.name,
            **verification,
        }
        (output / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    except BaseException:
        shutil.rmtree(output)
        raise
    print(package)
