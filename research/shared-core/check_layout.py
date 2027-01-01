"""Install, remove, upgrade and mix the prototype wheels from layout.py.

python check_layout.py LAYOUT_WHEELS HUG_27_WHEELS

LAYOUT_WHEELS holds versions 3.0.0a9 and 3.0.0a10. HUG_27_WHEELS holds Hug
2.7.0 with its dependencies. Nothing is fetched. Every environment is new.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations, permutations
from pathlib import Path

VERSION, NEXT = "3.0.0a9", "3.0.0a10"
NAMES = {"cli": "Command", "http": "application", "mcp": "serve", "tui": "View"}
ALL = ("hug", *(f"hug-{kind}" for kind in NAMES))

# Which distribution owns each file, and what is left that nobody owns.
AUDIT = """
import json, sys, sysconfig
from importlib.metadata import distributions
from pathlib import Path
site = Path(sysconfig.get_path("purelib"))
owners = {}
for dist in distributions(path=[str(site)]):
    for file in dist.files or ():
        owners.setdefault(str(Path(dist.locate_file(file)).resolve()), []).append(
            dist.metadata["Name"])
shared = {k: v for k, v in owners.items() if len(v) > 1}
stray = [str(p.relative_to(site)) for p in site.rglob("*")
         if "hug" in p.relative_to(site).parts[0] and p.is_file()
         and "__pycache__" not in p.parts and str(p.resolve()) not in owners]
found = sorted(d.metadata["Name"] for d in distributions(path=[str(site)]))
folders = sorted(p.name for p in site.iterdir() if "hug" in p.name)
print(json.dumps({"shared": shared, "stray": stray, "found": found, "folders": folders}))
"""
# Each installed interface works. Each missing one says what to install.
USE = (
    f"NAMES = {NAMES!r}"
    + """
import sys
import hug
expected = set(sys.argv[1].split(",")) - {""}
for kind, name in NAMES.items():
    try:
        found = getattr(hug, name)
    except ImportError as error:
        assert kind not in expected, (kind, error)
        assert f'pip install "hug[{kind}]"' in str(error), error
    else:
        assert kind in expected, kind
        assert found.__module__.startswith(f"_hug_{kind}"), found
    assert (name in hug.__all__) is (kind in expected)
assert not any(m.startswith("_hug_") for m in sys.modules) or expected
from hug import *
def greet(*, name: str = "you"): return name
if "cli" in expected:
    assert hug.Command(greet).invoke(["--name", "Ada"]) == "Ada"
    error = hug.InputError("name", "x")
    import _hug_cli
    assert _hug_cli.InputError is hug.InputError
"""
)


def run(*command, fail=False):
    result = subprocess.run(
        [str(part) for part in command],
        check=False,
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    # fail=None accepts either, when the message is what matters.
    if fail is not None and bool(result.returncode) != fail:
        raise AssertionError((command, result.stdout[-1500:], result.stderr[-3000:]))
    return result.stdout + result.stderr


class Environment:
    """A new virtual environment driven by pip or by uv."""

    def __init__(self, folder, links, tool="uv"):
        self.folder, self.tool = folder, tool
        self.links = [f"--find-links={link}" for link in links]
        run("uv", "venv", "-q", "-p", sys.executable, folder)
        self.python = folder / "bin/python"

    def install(self, *packages, fail=False):
        offline = ("--no-index", *self.links)
        if self.tool == "uv":
            return run(
                "uv", "pip", "install", "--python", self.python, "--prerelease=allow",
                *offline, *packages, fail=fail,
            )  # fmt: skip
        return self.pip("install", "--pre", *offline, *packages, fail=fail)

    def pip(self, command, *rest, fail=False):
        python = f"--python={self.python}"
        quiet = "--disable-pip-version-check"
        return run(
            sys.executable, "-m", "pip", python, command, quiet, *rest, fail=fail
        )

    def remove(self, *packages):
        if self.tool == "uv":
            return run("uv", "pip", "uninstall", "--python", self.python, *packages)
        return self.pip("uninstall", "-y", *packages)

    def audit(self):
        found = json.loads(run(self.python, "-I", "-c", AUDIT))
        assert not found["shared"], found
        assert not found["stray"], found
        return found

    def use(self, *kinds, fail=False):
        return run(self.python, "-I", "-c", USE, ",".join(kinds), fail=fail)


def fresh(root, links):
    count = 0
    for size in range(len(NAMES) + 1):
        for kinds in combinations(NAMES, size):
            env = Environment(root / f"fresh{count}", links)
            extras = f"[{','.join(kinds)}]" if kinds else ""
            env.install(f"hug{extras}=={VERSION}")
            want = sorted(["hug", *(f"hug-{kind}" for kind in kinds)])
            assert env.audit()["found"] == want
            env.use(*kinds)
            count += 1
    return f"{count} combinations of interfaces"


def removal(job):
    """Remove in this order, importing between steps to leave bytecode behind."""
    folder, links, order, tool = job
    env = Environment(folder, links, tool)
    env.install(f"hug[dev]=={VERSION}")
    left = list(ALL)
    for name in order:
        env.remove(name)
        left.remove(name)
        found = env.audit()
        assert found["found"] == sorted(left), (order, name, found)
        kinds = [dist.removeprefix("hug-") for dist in left if dist != "hug"]
        if "hug" in left:
            env.use(*kinds)
        else:
            # An interface without its core must say so, not half work.
            message = run(env.python, "-I", "-c", "import hug; hug.Command", fail=True)
            assert "hug" in message
    return env.audit()["folders"]


def removals(root, links):
    orders = list(permutations(ALL))
    jobs = [(root / f"uv{i}", links, order, "uv") for i, order in enumerate(orders)]
    # pip is slower, so give it each position of each package at least once.
    some = [order for order in orders if order.index("hug") == 0][:4]
    some += [order[::-1] for order in some] + orders[1::24]
    jobs += [(root / f"pip{i}", links, order, "pip") for i, order in enumerate(some)]
    with ThreadPoolExecutor(8) as pool:
        left = [tuple(folders) for folders in pool.map(removal, jobs)]
    remains = {folders: left.count(folders) for folders in set(left)}
    return (
        f"{len(orders)} orders with uv, {len(some)} with pip. Folders left: {remains}"
    )


def upgrade(root, links, old):
    notes = []
    for tool in ("pip", "uv"):
        for target, kinds in (("hug", ()), ("hug[cli]", ("cli",)), ("hug[dev]", NAMES)):
            env = Environment(root / f"up-{tool}-{len(notes)}", (old,), tool)
            env.install("hug==2.7.0")
            before = env.audit()
            assert (env.folder / "bin/hug").exists()
            run(env.python, "-m", "compileall", "-q", env.folder / "lib")
            env.links = [f"--find-links={link}" for link in links]
            env.install("--upgrade", f"{target}=={VERSION}")
            after = env.audit()
            env.use(*kinds)
            gone = set(before["found"]) - set(after["found"])
            assert not gone, gone
            script = (env.folder / "bin/hug").exists()
            old_names = run(
                env.python, "-I", "-c", "import hug; hug.get", fail=True
            ).splitlines()[-1]
            notes.append(f"{tool} {target}: hug script left {script}, {old_names}")
            # And back again, because people do.
            env.links = [f"--find-links={old}"]
            if kinds:
                env.remove(*(f"hug-{kind}" for kind in kinds))
            env.install("hug==2.7.0")
            env.audit()
    return "\n    ".join(["clean in both directions", *notes])


def mixed(root, links):
    notes = []
    for tool in ("pip", "uv"):
        env = Environment(root / f"mix-{tool}", links, tool)
        env.install(f"hug[cli]=={VERSION}")
        said = env.install(f"hug=={NEXT}", fail=None)
        message = run(env.python, "-I", "-c", "import hug; hug.Command", fail=True)
        assert "Install matching versions" in message, message
        warned = "conflict" in said or "requires hug==" in said
        notes.append(f"{tool} replaces only the core, warned {warned}, import refused")
        env.install("--upgrade", f"hug[cli]=={NEXT}")
        env.use("cli")
        env = Environment(root / f"clash-{tool}", links, tool)
        env.install(f"hug=={VERSION}", f"hug-cli=={NEXT}", fail=True)
        notes.append(f"{tool} refuses a mismatched request")
    return "; ".join(notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("layout", type=Path)
    parser.add_argument("old", type=Path)
    args = parser.parse_args()
    links = (args.layout.resolve(),)
    old = args.old.resolve()
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        root = Path(folder)
        checks = {
            "fresh": pool.submit(fresh, root, links),
            "removal": pool.submit(removals, root, links),
            "upgrade": pool.submit(upgrade, root, links, old),
            "mixed": pool.submit(mixed, root, links),
        }
        for name, job in checks.items():
            print(f"{name}: {job.result()}", flush=True)


if __name__ == "__main__":
    main()
