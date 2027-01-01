"""Upgrade a real Hug 2.7 installation to these packages, and go back, offline.

    python tools/check_hug2_upgrade.py OLD NEW

OLD holds one hug 2.7 wheel and the wheels it depends on. NEW holds hug, hug-cli
and hug-dev. Each target is tried with pip, and with uv when it is installed.

Both versions own the folder hug/, and both hug 2.7 and hug-dev own the command
named hug. So this looks for files that were lost or left behind, and for the
command of the right version.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import venv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TARGETS = {
    "hug": {"hug"},
    "hug[cli]": {"hug", "hug-cli"},
    "hug[dev]": {"hug", "hug-cli", "hug-dev"},
    "hug-dev": {"hug", "hug-cli", "hug-dev"},
}
# Names of 2.7 that Hug 3 does not have. Any other works or says what to install.
RETIRED = {
    *("API", "api", "decorators", "defaults", "development_runner", "format", "http"),
    *("interface", "introspect", "json_module", "object", "routing", "transform"),
    *("validate", "wraps"),
}
# What belongs to nobody, and what somebody owns and is gone.
LOOK = """
import json, sys
from importlib.metadata import distributions
from pathlib import Path
import hug
owned, lost, names = set(), [], {}
for d in distributions():
    names[d.metadata["Name"].lower().replace("_", "-")] = d.version
    for f in d.files or ():
        path = Path(f.locate()).resolve()
        owned.add(path)
        if "hug" in d.metadata["Name"] and "__pycache__" not in path.parts:
            if not path.exists():
                lost.append(str(f))
root = Path(hug.__file__).resolve().parent
orphans = [
    str(p.relative_to(root.parent))
    for folder in (root, *root.parent.glob("_hug_*"))
    for p in folder.rglob("*")
    if p.is_file() and "__pycache__" not in p.parts and p.resolve() not in owned
]
print(json.dumps({"names": names, "lost": lost, "orphans": orphans}))
"""
# 2.7 also passes on every name of falcon, which Hug 3 does not use.
OLD_NAMES = """
import json
import hug
def own(value):
    return (getattr(value, "__module__", None) or value.__class__.__module__
            if not hasattr(value, "__path__") and not hasattr(value, "__file__")
            else value.__name__).startswith("hug")
found = [n for n in dir(hug) if not n.startswith("_") and own(getattr(hug, n))]
print(json.dumps(found))
"""
# The names of 2.7 either work or say what to install.
NAMES = """
import json, sys
import hug
unknown = []
for name in json.loads(sys.argv[1]):
    try:
        getattr(hug, name)
    except ImportError as error:
        assert "pip install" in str(error), error
    except AttributeError:
        unknown.append(name)
print(json.dumps(unknown))
"""


def command(tool, python, action, *options):
    if tool == "uv":
        start = ["uv", "pip", action, "--quiet", "--python", python]
        special = {"install": ["--prerelease=allow"], "uninstall": []}
    else:
        start = [sys.executable, "-I", "-m", "pip", "--isolated", "--quiet"]
        start += ["--disable-pip-version-check", "--python", python, action]
        special = {"install": ["--pre"], "uninstall": ["--yes"]}
    return [*start, *special[action], *options]


def attempt(work, tool, target, old, new, version):
    folder = work / f"{tool} {target.strip(']').replace('[', ' ')}"
    venv.EnvBuilder(with_pip=False).create(folder)
    scripts = folder / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python, hug = scripts / f"python{suffix}", scripts / f"hug{suffix}"

    def run(*args):
        done = subprocess.run(
            args, capture_output=True, text=True, cwd=work, check=False, timeout=180
        )
        if done.returncode:
            raise AssertionError(f"{tool} {target}: {done.stdout}{done.stderr}")
        return done.stdout

    def look(expected, label):
        found = json.loads(run(python, "-I", "-c", LOOK))
        names = {name for name in found["names"] if name.startswith("hug")}
        if names != expected or found["lost"] or found["orphans"]:
            raise AssertionError(f"{tool} {target}, {label}: {found}")

    links = ("--no-index", "--find-links")
    run(*command(tool, python, "install", *links, old, f"hug=={version}"))
    look({"hug"}, "2.7 alone")
    names = json.loads(run(python, "-I", "-c", OLD_NAMES))
    run(*command(tool, python, "install", *links, new, "--upgrade", target))
    look(TARGETS[target], "after the upgrade")
    full = "hug-dev" in TARGETS[target]
    if hug.exists() != full:
        raise AssertionError(f"{tool} {target}: the hug command is wrong")
    if full and not run(hug, "--version").startswith("hug 3."):
        raise AssertionError(f"{tool} {target}: an old hug command")
    unknown = json.loads(run(python, "-I", "-c", NAMES, json.dumps(names)))

    # Going back: the interfaces first, since 2.7 does not know them.
    extra = sorted(TARGETS[target] - {"hug"})
    if extra:
        run(*command(tool, python, "uninstall", *extra))
    run(*command(tool, python, "install", *links, old, f"hug=={version}"))
    look({"hug"}, "back at 2.7")
    if not hug.exists():
        raise AssertionError(f"{tool} {target}: 2.7 has no hug command")
    return f"{tool} {target}: no file lost or left", unknown


def main(old, new):
    old, new = Path(old).resolve(), Path(new).resolve()
    (wheel,) = old.glob("hug-2.7*.whl")
    version = wheel.name.split("-")[1]
    tools = ["pip", *(["uv"] if shutil.which("uv") else [])]
    with (
        tempfile.TemporaryDirectory(prefix="hug 2 upgrade ") as name,
        ThreadPoolExecutor(4) as pool,
    ):
        jobs = [
            pool.submit(attempt, Path(name), tool, target, old, new, version)
            for tool in tools
            for target in TARGETS
        ]
        gone = set()
        for job in jobs:
            line, unknown = job.result()
            print(line)
            gone.update(unknown)
    if gone - RETIRED:
        raise AssertionError(f"2.7 names without advice: {sorted(gone - RETIRED)}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
