"""Try the example applications in clean environments, offline.

    python tools/build_hug.py wheelhouse
    python tools/check_examples.py wheelhouse

Each example that is a package gets an environment with what it declares and
nothing else. It must import, run, and use no interface that it does not list.
The other examples say in their README what to install. All of them are loaded
with hug[dev] alone, and the few that need more are named below.
Needs setuptools>=77 in the Python that runs this.
"""

import json
import os
import subprocess
import sys
import tempfile
import tomllib
import venv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"

# What hug[dev] installs.
FULL = {"hug", *(f"hug-{n}" for n in ["cli", "http", "mcp", "storage", "tui", "dev"])}

# For each packaged example: what an installation has besides the example, and a
# check in its own environment.
ALONE = {
    "packing": (
        {"hug", "hug-cli"},
        (
            "import hug, subprocess, sys, sysconfig\n"
            "from pathlib import Path\n"
            "binary = Path(sysconfig.get_path('scripts'), 'packing')\n"
            "def run(*words):\n"
            "    done = subprocess.run([binary, *words], capture_output=True, text=True)\n"
            "    return done.returncode, done.stdout.strip(), done.stderr\n"
            "assert run('boxes', '25')[:2] == (0, '3 medium boxes')\n"
            "code, out, error = run('courier', '--heaviest', '31')\n"
            "assert code == 2 and not out and 'Split this item.' in error\n"
            "try:\n"
            "    hug.get\n"
            "except ImportError as error:\n"
            "    assert 'hug[dev]' in str(error)\n"
            "else:\n"
            "    raise AssertionError('hug.get without hug-dev')\n"
        ),
    ),
    "inventory": (
        FULL,
        ROOT / "tests/check_inventory_cli.py",
    ),
    "instrument/wheel": (FULL, "import hug_meter\n"),
    "terminal_lab/wheel": (FULL, "import field_meter\n"),
    "unique/plugins": (FULL, "import ledger_stamp\n"),
}

# What these need beyond hug[dev]. Each README or file says so.
MORE = {
    "blog/blog.py": "Jinja2, from hug[templates]",
    "composition/resize.py": "Pillow",
    "field_notes/app.py": "PyYAML, from hug[sites]",
    "image_tool/app.py": "hug[scripts], for the requirements in the file",
    "image_tool/file.py": "hug[scripts], for the requirements in the file",
    "image_workshop/workshop.py": "Pillow",
    "instrument/app.py": "the package in instrument/wheel",
    "instrument/lights.py": "the package in instrument/wheel",
    "inventory/mounted.py": "the package in inventory",
    "inventory_client/shop.py": "a saved interface of the inventory service",
    "issues/issues.py": "two tokens in the environment",
    "issues/persistent.py": "two tokens in the environment",
    "issues/tracker.py": "two tokens in the environment",
    "managed/ports.py": "marshmallow",
    "terminal_lab/app.py": "the package in terminal_lab/wheel",
    "terminal_lab/shell.py": "the package in terminal_lab/wheel",
    "unique/bloom/visit_design.py": "its own folder as the current one",
    "unique/ledger/capabilities.py": "the package in unique/plugins",
    "unique/ledger/design.py": "its own folder as the current one",
    "unique/ledger/native.py": "its own folder as the current one",
    "unique/ledger/plugin_build.py": "the package in unique/plugins",
    "unique/plugins/native_trial.py": "a device and its arguments",
}


def pip(python, *options):
    subprocess.run(
        [
            *(sys.executable, "-I", "-m", "pip", "--isolated", "--quiet"),
            "--disable-pip-version-check",
            "--no-cache-dir",
            *(("--python", python) if python else ()),
            *options,
        ],
        check=True,
        timeout=180,
    )


def environment(folder, wheels, *requirements):
    """Install from the folder of wheels and from nowhere else."""
    venv.EnvBuilder(with_pip=False).create(folder)
    scripts = folder / ("Scripts" if os.name == "nt" else "bin")
    python = scripts / ("python.exe" if os.name == "nt" else "python")
    links = [option for path in wheels for option in ("--find-links", path)]
    pip(python, "install", "--no-index", "--only-binary=:all:", *links, *requirements)
    # Only what this environment has, and nothing of the one that runs this.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "HUG_"))}
    env.pop("VIRTUAL_ENV", None)
    env["PATH"] = os.pathsep.join([str(scripts), os.defpath])
    return python, scripts, env


def check_package(name, work, wheels):
    expected, check = ALONE[name]
    source = EXAMPLES / name
    folder = work / name.replace("/", "-")
    project = tomllib.loads((source / "pyproject.toml").read_text("utf-8"))["project"]
    built = folder / "wheel"
    # setuptools writes beside its source, so build a copy of the tracked files.
    copy = folder / "source"
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "."],
        cwd=source,
        check=True,
        capture_output=True,
    ).stdout.decode()
    for path in filter(None, listed.split("\0")):
        target = copy / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((source / path).read_bytes())
    pip(None, "wheel", "--no-deps", "--no-build-isolation", "-w", built, copy)
    (wheel,) = built.glob("*.whl")
    python, _, env = environment(folder / "environment", [wheels], wheel)

    def run(*args):
        return subprocess.run(
            [python, "-I", *args],
            cwd=folder,
            env=env,
            check=True,
            capture_output=True,
            text=True,
            timeout=120,
        ).stdout

    present = json.loads(
        run(
            "-c",
            "import json\nfrom importlib.metadata import distributions\n"
            "print(json.dumps([d.metadata['Name'] for d in distributions()]))",
        )
    )
    found = {name.lower().replace("_", "-") for name in present} - {project["name"]}
    if found != expected:
        raise AssertionError(f"{name}: installed {sorted(found)}")
    run(*(["-c", check] if isinstance(check, str) else [check]))
    return f"{name}: {', '.join(sorted(expected))}"


def check_files(work, wheels):
    _, scripts, env = environment(work / "everyone", [wheels], "hug[dev]")
    hug = scripts / ("hug.exe" if os.name == "nt" else "hug")
    # A script may keep a file beside the folder it runs in.
    home = work / "home"
    home.mkdir()
    env["HOME"] = env["USERPROFILE"] = str(home)
    listed = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z", "*.py"],
        cwd=EXAMPLES,
        check=True,
        capture_output=True,
    ).stdout.decode()
    files = sorted(filter(None, listed.split("\0")))

    def check(name):
        problems = []
        for options in ([], ["--runtime"]):
            done = subprocess.run(
                [hug, "check", "--json", *options, EXAMPLES / name],
                cwd=home,
                env=env,
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
            )
            if done.returncode == 2:
                problems.append(done.stderr.strip())
                continue
            for item in json.loads(done.stdout)["diagnostics"]:
                if item["code"] == "HUG-NEED-001" or (
                    options and item["severity"] == "error"
                ):
                    problems.append(f"{item['code']} {item['reason']}")
        return problems

    with ThreadPoolExecutor(min(8, os.cpu_count() or 1)) as pool:
        found = {name: p for name, p in zip(files, pool.map(check, files)) if p}
    for name in sorted(found.keys() - MORE):
        print(f"{name}: {'; '.join(found[name])}", file=sys.stderr)
    for name in sorted(MORE.keys() - found):
        print(f"{name} needs nothing more. Remove it from MORE.", file=sys.stderr)
    if found.keys() != MORE.keys():
        raise AssertionError("Examples and their stated needs differ.")
    return f"{len(files)} files with hug[dev] alone, {len(found)} with a stated need"


def main(folder):
    wheels = Path(folder).resolve()
    packaged = {
        path.parent.relative_to(EXAMPLES).as_posix()
        for path in EXAMPLES.rglob("pyproject.toml")
    }
    if packaged != ALONE.keys():
        raise AssertionError(f"Describe each packaged example: {packaged ^ set(ALONE)}")
    with (
        tempfile.TemporaryDirectory(prefix="hug examples ") as name,
        ThreadPoolExecutor(3) as pool,
    ):
        work = Path(name).resolve()
        jobs = [pool.submit(check_package, name, work, wheels) for name in ALONE]
        jobs.append(pool.submit(check_files, work, wheels))
        for job in jobs:
            try:
                print(job.result())
            except subprocess.CalledProcessError as error:
                print(error.stdout, error.stderr, sep="\n", file=sys.stderr)
                raise


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    main(sys.argv[1])
