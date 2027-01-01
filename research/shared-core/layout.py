"""Build the proposed package layout as local wheels, for experiments only.

python layout.py CORE.so OUTPUT [--version 3.0.0a9]

`hug` alone owns hug/. Each interface owns one private package and depends on
that exact hug. The Python comes from today's sources with its imports moved.
"""

import argparse
import base64
import hashlib
import re
import sysconfig
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "python/hug"
RUNTIMES = ROOT / "runtimes"
INTERFACES = {
    "cli": ("Command", "Group"),
    "http": ("application",),
    "mcp": ("serve",),
    "tui": ("View", "ui"),
}
CORE = ("_errors", "_sensitive", "_argument", "_unset", "console")
OWN = {
    "cli": ("_command",),
    "http": (),
    "mcp": (),
    "tui": (
        "_ui",
        "_ui_session",
        "_terminal_view",
        "tui",
        "terminal_interop",
        "surface/extensions",
    ),
}
INIT = '''"""The Hug core. Interfaces load on first use."""

# Type checkers read this name as true. Importing typing would cost 8 ms.
TYPE_CHECKING = False

__version__ = "{version}"

# Every public name and the package that owns it. Nothing else is looked up.
_OWNERS = {owners}
_CORE = {core}

if TYPE_CHECKING:
    from ._argument import Argument as Argument
    from ._argument import Option as Option
    from ._errors import Busy as Busy
    from ._errors import InputError as InputError
{typing}


def require(version):
    """An interface calls this, so a mixed installation stops at once."""
    if version != __version__:
        raise ImportError(
            f"This interface needs hug {{version}}, and hug {{__version__}} is "
            "installed. Install matching versions."
        )


def normalize(error):
    """One class for each error, so there is nothing to translate."""
    return error


def _load(name):
    from importlib import import_module

    if name == "__all__":
        from importlib.util import find_spec

        found = [name for name, owner in _OWNERS.items() if find_spec(owner)]
        return sorted([*_CORE, *found])
    if name in _CORE:
        value = getattr(import_module(_CORE[name], __name__), name)
    elif name in _OWNERS:
        owner = _OWNERS[name]
        try:
            value = getattr(import_module(owner), name)
        except ModuleNotFoundError as error:
            if error.name != owner:
                raise
            extra = owner.removeprefix("_hug_")
            raise ImportError(
                f"hug.{{name}} needs hug-{{extra}}. "
                f'Install it with: pip install "hug[{{extra}}]"',
                name=owner,
            ) from None
    else:
        raise AttributeError(f"module 'hug' has no attribute {{name!r}}")
    globals()[name] = value
    return value


def __dir__():
    return sorted({{*globals(), *_load("__all__")}})


# A type checker that sees this would accept any misspelled name.
if not TYPE_CHECKING:
    __getattr__ = _load
'''


def write_wheel(
    folder,
    name,
    version,
    files,
    *,
    tag="py3-none-any",
    requires=(),
    extras=(),
    scripts=(),
):
    """A wheel is a zip file with a list of its contents. No build backend needed."""
    stem = f"{name.replace('-', '_')}-{version}"
    info = f"{stem}.dist-info"
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    lines += ["Requires-Python: >=3.11", *(f"Requires-Dist: {r}" for r in requires)]
    for extra, needs in dict(extras).items():
        lines.append(f"Provides-Extra: {extra}")
        lines += [f'Requires-Dist: {need}; extra == "{extra}"' for need in needs]
    pure = str(tag.endswith("any")).lower()
    files = {
        **files,
        f"{info}/METADATA": "\n".join(lines) + "\n",
        f"{info}/WHEEL": f"Wheel-Version: 1.0\nRoot-Is-Purelib: {pure}\nTag: {tag}\n",
    }
    if scripts:
        entries = "".join(f"{k} = {v}\n" for k, v in dict(scripts).items())
        files[f"{info}/entry_points.txt"] = "[console_scripts]\n" + entries
    record = []
    path = Path(folder) / f"{stem}-{tag}.whl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for target, data in files.items():
            if isinstance(data, str):
                data = data.encode()
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest())
            record.append(f"{target},sha256={digest.rstrip(b'=').decode()},{len(data)}")
            archive.writestr(target, data)
        record.append(f"{info}/RECORD,,")
        archive.writestr(f"{info}/RECORD", "\n".join(record) + "\n")
    return path


def moved(path, version):
    """Today's module, importing shared code from the one core."""
    text = path.read_text().replace("@VERSION@", version)
    text = re.sub(r"\bhug_core\b", "hug", text)
    text = re.sub(
        r"from \.(_argument|console|_unset|_sensitive) ", r"from hug.\1 ", text
    )
    return text


def core_files(library, version):
    owners = {name: f"_hug_{k}" for k, names in INTERFACES.items() for name in names}
    typing = "\n".join(f"    from {o} import {n} as {n}" for n, o in owners.items())
    core = dict.fromkeys(("Argument", "Option"), "._argument")
    core |= dict.fromkeys(("Busy", "InputError"), "._errors")
    init = INIT.format(version=version, owners=owners, core=core, typing=typing)
    files = {"hug/__init__.py": init, "hug/py.typed": ""}
    files |= {f"hug/{n}.py": (SOURCE / f"{n}.py").read_text() for n in CORE}
    for path in (RUNTIMES / "core").glob("*.py"):
        if path.name != "__init__.py":
            files[f"hug/{path.name}"] = path.read_text()
    # The same launcher without Rust, to measure what Rust adds.
    files["hug/_launch.py"] = (Path(__file__).with_name("pure_launch.py")).read_text()
    files["hug/_core.abi3.so"] = Path(library).read_bytes()
    return files


def interface_files(kind, version):
    package = f"_hug_{kind}"
    files = {f"{package}/py.typed": ""}
    for path in (RUNTIMES / kind).rglob("*.py"):
        relative = path.relative_to(RUNTIMES / kind)
        files[f"{package}/{relative}"] = moved(path, version)
    for name in OWN[kind]:
        files[f"{package}/{name}.py"] = moved(SOURCE / f"{name}.py", version)
    return files


def build(library, folder, version):
    platform = re.sub(r"[-.]", "_", sysconfig.get_platform())
    pin = {kind: [f"hug-{kind}=={version}"] for kind in INTERFACES}
    built = [
        write_wheel(
            folder,
            "hug",
            version,
            core_files(library, version),
            tag=f"cp311-abi3-{platform}",
            extras={**pin, "dev": [need for needs in pin.values() for need in needs]},
        )
    ]
    for kind in INTERFACES:
        files = interface_files(kind, version)
        needs = [f"hug=={version}"]
        built.append(write_wheel(folder, f"hug-{kind}", version, files, requires=needs))
    return built


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("library", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", default="3.0.0a9")
    args = parser.parse_args()
    for path in build(args.library, args.output, args.version):
        print(f"{path.stat().st_size:>9,} {path.name}")
