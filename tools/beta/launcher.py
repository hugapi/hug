#!/usr/bin/python3.12 -I
"""Open one private Linux trial. Switch only future sessions to a verified pair."""

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HOME = Path(__file__).absolute().parent
STATE = HOME / "active.json"
# Only an explicit SDK receipt extends the verified application and Studio pair.
AWS_SDK = {
    "awscrt-0.38.3-cp311-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl": "d20ca1fb90d56e20f31b2014f3339e895149e699cc09628e3159698eec2e1d08",
    "boto3-1.45.8-py3-none-any.whl": "a431015e3ceb770c82c8742c43ab0371045576f36931ed9701698602d20dd974",
    "botocore-1.45.8-py3-none-any.whl": "5f17347946d1d13293c2ffba1b8c3ea614adf7a1e55f15190db1325527f05464",
    "jmespath-1.1.0-py3-none-any.whl": "a5663118de4908c91729bea0acadca56526eb2698e83de10cd116ae0f4e97c64",
    "python_dateutil-4.0.0-py3-none-any.whl": "a5e246f79eb80475e691bf93862cead98decd8a498cf53ba0516fcdc0f50dc1c",
    "s3transfer-0.19.5-py3-none-any.whl": "0b4f8516a5dda809eba31d0838da0222a267363f9d7666fb7f8e03aeed69790f",
    "tzdata-2026.6-py2.py3-none-any.whl": "0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec",
    "urllib3-2.8.1-py3-none-any.whl": "12e17a1ecf5a4b92c85b50e43c624b039033bf0ffadb98f77cd8e53fa57b0435",
}


MCP_SDK = {
    "annotated_types-0.9.0-py3-none-any.whl": "aaec44242fa1ca64010f6ee8b9f5c19108ad9d0ffed1bdf51a6676c639261ed0",
    "anyio-4.16.0-py3-none-any.whl": "c66ae634e0b8228396b801741beb3294326d4b6102f7bba4041c0dfb58c29026",
    "attrs-26.1.0-py3-none-any.whl": "c647aa4a12dfbad9333ca4e71fe62ddc36f4e63b2d260a37a8b83d2f043ac309",
    "certifi-2026.11.20-py3-none-any.whl": "7422df25243767b9877031a2248cb14d09ddac9beee846f4cef3d5c9191d488f",
    "cffi-2.1.1-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl": "c1453022f490d2459a11819d83ad1d586e9ff65a12ac3e705ffebd46d3685dcf",
    "click-8.5.1-py3-none-any.whl": "8bb5376d2006950386f8c6427613334a2acadc5f559cb80e638d00b4df957e37",
    "cryptography-51.0.1-cp311-abi3-manylinux_2_34_x86_64.whl": "17805e0fa1d90997b0841d4091e7f96b333af9ad5807f6dfee3ea2e630f5ed54",
    "h11-0.16.0-py3-none-any.whl": "63cf8bbe7522de3bf65932fda1d9c2772064ffb3dae62d55932da54b31cb6c86",
    "httpcore-1.0.9-py3-none-any.whl": "2d400746a40668fc9dec9810239072b40b4484b640a8c38fd654a024c7a1bf55",
    "httpx-0.29.0-py3-none-any.whl": "6734dcf742ced6e8018e45d3f9f7728975b6b3e1085a24f3e2c056069d858bd1",
    "httpx_sse-0.4.3-py3-none-any.whl": "0ac1c9fe3c0afad2e0ebb25a934a59f4c7823b60792691f779fad2c5568830fc",
    "idna-3.22-py3-none-any.whl": "31a31af1332d71003834bba75d6ace36b5c68932a27e803d745d3fb0e78988e4",
    "jsonschema-4.26.0-py3-none-any.whl": "d489f15263b8d200f8387e64b4c3a75f06629559fb73deb8fdfb525f2dab50ce",
    "jsonschema_specifications-2025.9.1-py3-none-any.whl": "98802fee3a11ee76ecaca44429fda8a41bff98b00a0f2838151b113f210cc6fe",
    "mcp-1.30.0-py3-none-any.whl": "666edb5009503e1047c9d60346a756f94b261f05cc2625f23d41c728ffc484d0",
    "pycparser-3.12-py3-none-any.whl": "a076f3f489b39b43ed13563a1dafe42447445bec2e294154ec5c57fcdda4c85e",
    "pydantic-2.14.4-py3-none-any.whl": "653a2ad9f6d8858529c77c72717d0ea991d6c6837fe683246b2f4b2bbfc3fadc",
    "pydantic_core-2.50.5-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl": "470bbc2495367f60d3ca849a8039e4c164701d10637e7743f4427d92651bdb6d",
    "pydantic_settings-2.16.4-py3-none-any.whl": "4847e7bee4579e8cc3c74beb22e462807270811e6aaadb4d07271a481e9daa75",
    "pyjwt-2.15.1-py3-none-any.whl": "42d59d631f7768a1028a64c7ff581a9bf7519804daf91fc5b6c56e30eec5e193",
    "python_dotenv-1.2.5-py3-none-any.whl": "073c49d7fb901a4825ab4a42bb8c4b18e1a13b7b920344888a6f40dc1f9ae300",
    "python_multipart-0.0.37-py3-none-any.whl": "d5b93904aa435d764f9fe8136daf870671aeaba51655be8c1112131bfe8369cd",
    "referencing-0.37.0-py3-none-any.whl": "381329a9f99628c9069361716891d34ad94af76e461dcb0335825aecc7692231",
    "rpds_py-2026.12.2-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl": "766949b55603920e450a9f38025af80cedd35d0af0237162067d929efa82aa9f",
    "sse_starlette-5.0.0-py3-none-any.whl": "b661fdea3bca44a2f5e3c0bfdcdab74437ae2562351e65dd14322acbe27608fd",
    "starlette-1.11.2-py3-none-any.whl": "90b90d0111f9dee1411d613b4a57efb31e6cd8c3f506efddd5f7b15dd32e1aa1",
    "typing_extensions-4.16.0-py3-none-any.whl": "481caa481374e813c1b176ada14e97f1f67a4539ce9cfeb3f350d78d6370c2e8",
    "typing_inspection-0.4.5-py3-none-any.whl": "bc210535442b39e1bf2805e0c7a17dfd6a4ace760c84c7f7d16245d23a6b1c39",
    "uvicorn-0.58.0-py3-none-any.whl": "438461e63406d4d7688c70cfe5b83ac9bbb3dae0554e653fe4d154c64665603e",
}


def check_home(home, *, init=False):
    if ".." in home.parts or any(
        p.is_symlink() for p in (*reversed(home.parents), home)
    ):
        raise ValueError("Choose a beta directory without links or parent steps.")
    if init:
        return
    info = home.stat()
    if (
        info.st_uid != os.getuid()
        or info.st_mode & 0o077
        or any(
            path.is_symlink() or not path.is_dir()
            for path in (home / "versions", home / "packages")
        )
    ):
        raise ValueError("Choose an initialized private beta directory.")


def regular(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file: {path.name}")
    return path


def read(path):
    return json.loads(regular(path).read_bytes())


def replace(path, data):
    # A failed write, sync or rename only leaves the prior selection in place.
    with tempfile.TemporaryDirectory(dir=path.parent) as scratch:
        pending = Path(scratch) / path.name
        with pending.open("xb") as file:
            file.write(json.dumps(data, indent=2).encode())
            file.flush()
            os.fsync(file.fileno())
        os.replace(pending, path)


def digest(path):
    with regular(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def describe(report):
    ids = report["declared_commits"]
    versions = {
        name.split("-")[0]: name.split("-")[1] for name in report["previews"]["wheels"]
    }
    return (
        f"hug {versions['hug']} ({ids['core'][:8]}) + "
        f"hug studio {versions['hug_studio']} ({ids['studio'][:8]}) "
        f"· {report['candidate']['protocol']}"
    )


def packaged_flutter(report):
    return any(name.startswith("hug_flutter-") for name in report["previews"]["wheels"])


def sample_archive(report):
    """Only use the source archive pinned by this installation's receipt."""
    item = report["candidate"].get("sdist")
    if not item or not packaged_flutter(report):
        return None
    name, sha = item["name"], item["sha256"]
    if not re.fullmatch(
        r"hug-[0-9][a-zA-Z0-9.+_-]*\.tar\.gz", name
    ) or not re.fullmatch("[a-f0-9]{64}", sha):
        raise ValueError("Check the source archive receipt.")
    return name, sha


SAMPLES = {
    "records": ("file.py",),
    "team": ("app.py",),
    "schedule": ("file.py", "hug.layout.toml"),
}


def sample_source(report, kind):
    # Never extract a tree, execute a module, or copy a working database.
    spec = sample_archive(report)
    if not spec:
        raise ValueError("No workshop samples in this version. Try hug-try blank.")
    name, sha = spec
    archive = HOME / "packages" / sha / name
    if archive.parent.is_symlink() or not archive.is_file():
        raise ValueError("No matching workshop archive. Try hug-try blank.")
    prefix = name.removesuffix(".tar.gz") + f"/examples/workshop_{kind}/"
    members = {prefix + filename: filename for filename in SAMPLES[kind]}
    sample = {}
    with regular(archive).open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
            raise ValueError("Workshop archive changed. Stage the verified pair again.")
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:gz") as files:
            for entry in files:
                if entry.name not in members:
                    continue
                filename = members[entry.name]
                if filename in sample or not entry.isfile() or entry.size > 256 * 1024:
                    raise ValueError("Check the workshop sample files.")
                sample[filename] = files.extractfile(entry).read()
    if len(sample) != len(members):
        raise ValueError("This version lacks that sample. Try hug-try blank.")
    return sample


def new_project(kind):
    """Use the calling shell's version even after an update or rollback."""
    if kind != "blank" and kind not in SAMPLES:
        raise ValueError("Choose records, schedule, team or blank.")
    check_home(HOME)
    projects = HOME / "projects"
    if projects.is_symlink() or not projects.is_dir():
        raise ValueError("Use the private beta's local projects folder.")
    if os.environ.get("HUG_BETA_HOME") == str(HOME):
        slot = Path(os.environ["VIRTUAL_ENV"])
        if slot.parent != HOME / "versions" or not re.fullmatch(
            "pair-[a-zA-Z0-9_-]+", slot.name
        ):
            raise ValueError("Reopen this beta terminal before creating a project.")
    else:
        slot = HOME / "versions" / active()["current"]
    if slot.is_symlink():
        raise ValueError("Use an installed beta version.")
    report = read(slot / "pair.json")
    validate(report)
    sample = {} if kind == "blank" else sample_source(report, kind)
    folder = Path(tempfile.mkdtemp(dir=projects, prefix=kind + "-"))
    for filename, data in sample.items():
        with (folder / filename).open("xb") as stream:
            stream.write(data)
    print(folder)


def validate(report, *, standalone=False):
    pair = report["previews"]
    core = report["candidate"]
    wheels = pair["wheels"]
    expected = {"hug", "hug_studio"}
    if not standalone:
        expected.add("hug_flutter")
    if (
        report["platform"] != "linux-x86_64"
        or report["protocol_upgrade_and_rollback"] != "passed"
        or pair["protocol"] != core["protocol"]
        or pair["native"] != "ready"
        or pair["web"] != "ready"
        or not core["wheel"]["name"].startswith("hug-")
        or wheels.get(core["wheel"]["name"]) != core["wheel"]["sha256"]
        or len(wheels) != len(expected)
        or {name.partition("-")[0] for name in wheels} != expected
        or not all(
            re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", name)
            and re.fullmatch("[a-f0-9]{64}", sha)
            for name, sha in wheels.items()
        )
        or not all(
            re.fullmatch("[a-f0-9]{40}", report["declared_commits"][name])
            for name in ("core", "studio")
        )
    ):
        raise ValueError("Expected a verified Linux pair and both previews.")
    if "aws_sdk" in report:
        if report["aws_sdk"] != AWS_SDK:
            raise ValueError("Expected the exact pinned AWS SDK wheels.")
        wheels = wheels | AWS_SDK
    if "mcp_sdk" in report:
        if report["mcp_sdk"] != MCP_SDK:
            raise ValueError("Expected the exact pinned MCP SDK wheels.")
        wheels = wheels | MCP_SDK
    return wheels


def environment(slot):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        not in {
            "PYTHONPATH",
            "PYTHONHOME",
            "HUG_FLUTTER_PREVIEW",
            "HUG_APP_RENDERER",
            "BASH_ENV",
            "ENV",
            "PROMPT_COMMAND",
            "VIRTUAL_ENV_PROMPT",
        }
        and not k.startswith(("HUG_INTERNAL_", "BASH_FUNC_"))
    }
    env.update(
        VIRTUAL_ENV=str(slot),
        HUG_PYTHON=str(slot / "bin/python"),
        PATH=str(slot / "bin") + os.pathsep + env.get("PATH", os.defpath),
        HUG_BETA_HOME=str(HOME),
    )
    if os.access("/usr/bin/code", os.X_OK) and not any(
        key in env
        for prefix in ("HUG_DESIGNER", "GUIBUILDER")
        for key in (prefix + "_EDITOR", prefix + "_EDITOR_KIND")
    ):
        env.update(
            HUG_DESIGNER_EDITOR="/usr/bin/code", HUG_DESIGNER_EDITOR_KIND="vscode"
        )
    return env


def test(slot, tag, wheels=None):
    with tempfile.TemporaryDirectory(dir=HOME) as scratch:
        env = {
            "HOME": scratch,
            "PATH": os.defpath,
            "LANG": "C.UTF-8",
            "HUG_PYTHON": str(slot / "bin/python"),
            "VIRTUAL_ENV": str(slot),
            "TMPDIR": scratch,
        }

        def run(*args):
            subprocess.run(args, cwd=scratch, env=env, check=True)

        if wheels:
            run(sys.executable, "-I", "-m", "venv", slot)
            run(
                slot / "bin/python",
                "-I",
                "-m",
                "pip",
                "--isolated",
                "install",
                "--quiet",
                "--no-index",
                "--no-deps",
                "--only-binary=:all:",
                *wheels,
            )
        if wheels and any(path.name in MCP_SDK for path in wheels):
            run(
                slot / "bin/python",
                "-I",
                "-B",
                "-c",
                "import mcp.client.stdio, mcp.server",
            )
        env["PATH"] = str(slot / "bin") + os.pathsep + os.defpath
        run(slot / "bin/python", "-I", "-m", "pip", "--isolated", "check")
        run(slot / "bin/python", "-IB", HOME / "smoke.py", tag)


def active():
    state = read(STATE)
    for name in (state["current"], state["previous"]):
        if name is None and state["current"] is not None:
            continue
        if (
            not re.fullmatch("pair-[a-zA-Z0-9_-]+", name)
            or (HOME / "versions" / name).is_symlink()
        ):
            raise ValueError("Invalid version directory.")
    return state


def switch(action):
    check_home(HOME)
    lock_path = HOME / "switch.lock"
    if lock_path.is_symlink() or STATE.is_symlink():
        raise ValueError("Use ordinary beta state and lock files.")
    with lock_path.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = active() if STATE.exists() else {}
        current = state.get("current")
        if action == "rollback":
            previous = state.get("previous")
            if not previous:
                raise ValueError("No previous working pair is available.")
            slot = HOME / "versions" / previous
            report = read(slot / "pair.json")
            validate(
                report,
                standalone=bool(preview_for(slot)) and not packaged_flutter(report),
            )
            check_preview(slot)
            test(slot, report["candidate"]["protocol"])
        else:
            report = read(HOME / "next.json")
            wheels = []
            standalone = (
                not packaged_flutter(report)
                and preview_selection(digest(HOME / "next.json")).name != "flutter.json"
            )
            for name, sha in validate(report, standalone=standalone).items():
                path = HOME / "packages" / sha / name
                if path.parent.is_symlink() or digest(path) != sha:
                    raise ValueError(
                        f"Checksum mismatch for {name}. Stage the pair again."
                    )
                wheels.append(path)
            if current and read(HOME / "versions" / current / "pair.json") == report:
                print("Already current.", describe(report))
                return
            print("Checking", describe(report), flush=True)
            slot = Path(tempfile.mkdtemp(dir=HOME / "versions", prefix="pair-"))
            try:
                test(slot, report["candidate"]["protocol"], wheels)
                replace(slot / "pair.json", report)
                check_preview(slot)
            except BaseException:
                shutil.rmtree(slot, ignore_errors=True)
                raise
        replace(STATE, {"current": slot.name, "previous": current})
        print("Ready.", describe(report))
        print(
            f"Existing terminals keep their versions. Open {HOME}/start for this pair."
        )


def preview_selection(pair):
    path = HOME / f"flutter-{pair}.json"
    if path.exists() or path.is_symlink():
        return path
    return HOME / "flutter.json"  # First preview, pinned to one receipt.


def check_preview(slot):
    # Verify staged bundles before activation. Ordinary starts stay cheap.
    pair = digest(slot / "pair.json")
    selection = preview_selection(pair)
    if selection.name == "flutter.json":
        return
    root = preview_for(slot)
    if not root:
        raise ValueError("Missing paired Flutter preview. Stage the preview again.")
    manifest = root / "manifest.json"
    if digest(manifest) != read(selection)["manifest"] or any(
        digest(root / name) != expected for name, expected in read(manifest).items()
    ):
        raise ValueError("Changed paired Flutter preview. Stage the preview again.")


def preview_for(slot):
    # A renderer is bound to its tested pair. Old shells keep their path.
    try:
        pair = digest(slot / "pair.json")
        selection = preview_selection(pair)
        if not selection.exists():
            return None
        preview = read(selection)
        if preview["pair"] != pair:
            return None
        if not re.fullmatch("flutter-[a-zA-Z0-9_-]+", preview["bundle"]):
            return None
        root = HOME / preview["bundle"]
        if root.is_symlink() or not root.is_dir():
            return None
        regular(root / "dispatch.py")
        regular(root / "preview.bash")
        return root
    except (OSError, KeyError, ValueError, TypeError):
        return None


def main(args):
    os.umask(0o077)
    if len(args) == 2 and args[0] == "new":
        new_project(args[1])
        return
    if args in (["update"], ["rollback"]):
        switch(args[0])
        return
    previous = args[:1] == ["previous"]
    if previous:
        args = args[1:]
    if args and args[0] not in ("hug", "python") and (previous or args != ["status"]):
        print(
            "Use start [status | update | rollback | previous | new records|schedule|team|blank | hug ... | python ...]."
        )
        return 2
    check_home(HOME)
    state = active()
    selected = state["previous" if previous else "current"]
    if not selected:
        raise ValueError("No previous installation available.")
    slot = HOME / "versions" / selected
    report = read(slot / "pair.json")
    version = describe(report)
    preview = preview_for(slot)
    if args == ["status"]:
        print("Active", version)
        if state["previous"]:
            print(
                "Previous",
                describe(read(HOME / "versions" / state["previous"] / "pair.json")),
            )
        available = read(HOME / "next.json")
        if available != report:
            print("Available", describe(available))
        if packaged_flutter(report):
            print("Flutter applications and studio")
        elif preview:
            print("Flutter preview", preview.name)
        print("Projects", HOME / "projects")
        return
    env = environment(slot)
    env["HUG_BETA_VERSION"] = version
    if packaged_flutter(report):
        env["HUG_APP_RENDERER"] = "flutter"
    elif preview:
        env["HUG_FLUTTER_PREVIEW"] = str(preview)
    if args:
        if (
            not packaged_flutter(report)
            and args[0] == "hug"
            and args[1:2] in (["ui"], ["web"], ["design"])
            and (
                args[2:3] == ["--flutter"]
                or args[1:4] == ["design", "--web", "--flutter"]
            )
        ):
            if not preview:
                raise ValueError(
                    "Flutter preview unavailable for this pair. Check start status."
                )
            python = str(slot / "bin/python")
            os.execve(
                python, [python, "-IB", str(preview / "dispatch.py"), *args[1:]], env
            )
        executable = slot / "bin" / args[0]
        os.execve(executable, [str(executable), *args[1:]], env)
    projects = HOME / "projects"
    if projects.is_symlink():
        raise ValueError("Use a local projects directory.")
    shipping = projects / "shipping"
    os.chdir(shipping if not shipping.is_symlink() and shipping.is_dir() else projects)
    env["INPUTRC"] = "/dev/null"
    os.execve(
        "/bin/bash",
        [
            "bash",
            "--noprofile",
            "--rcfile",
            str(preview / "preview.bash" if preview else HOME / "shell.bash"),
            "-i",
        ],
        env,
    )


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        tarfile.TarError,
        subprocess.CalledProcessError,
    ) as error:
        print(f"Could not complete the requested action. {error}", file=sys.stderr)
        sys.exit(1)
