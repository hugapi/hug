"""Rehearse an upgrade and rollback with two trusted, private wheel pairs."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode

from packaging.utils import parse_wheel_filename

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_install import ROOT, companions, environment, verify_record
from test_layout_runtime import BOARD
from test_runtime import (
    EDIT,
    NAME,
    SUFFIX,
    TRIPWIRE,
    _stop_server,
    api,
    request,
    server,
)
from test_table_runtime import FILTER, SHELVES

SHIPPING = (ROOT / "examples/shipping/file.py").read_bytes()
FIRST = EDIT
SECOND = EDIT | {"button": "Estimate fee"}
STUDIO = (25, 26, 27)
PROTOCOLS = {
    "14-16": (14, 16),
    "19-20": (19, 20),
    "22-23": (22, 23),
    "25-26": (25, 26),
    "26-27": (26, 27),
}
SHELF = SHELVES.replace(b', filters=["category"]', b"")
FILTERED = SHELF.replace(
    b'columns=["title"]', b'columns=["title"], filters=["category"]', 1
)


def pair(directory, *, studio=False):
    try:
        # Releases before the shared core had everything in hug.
        (core,) = [*directory.glob("hug_dev-*.whl")] or directory.glob("hug-*.whl")
        (editor,) = directory.glob(
            "hug_studio-*.whl" if studio else "hug_designer-*.whl"
        )
    except ValueError:
        raise ValueError(
            "Choose one hug wheel and the matching editor wheel per directory."
        ) from None
    for wheel in (core, editor):
        name, version, _, _ = parse_wheel_filename(wheel.name)
        info = f"{name.replace('-', '_')}-{version}.dist-info"
        with zipfile.ZipFile(wheel) as archive:
            verify_record(archive, f"{info}/RECORD", {})
        print(wheel.name, hashlib.sha256(wheel.read_bytes()).hexdigest(), flush=True)
    return core, editor


def install(venv, wheels, protocol):
    _, _, pip = venv
    pip(
        "install",
        "--no-index",
        "--only-binary=:all:",
        "--upgrade",
        "--force-reinstall",
        *companions(wheels[0]),
        *wheels,
    )
    pip("check")
    verify_install(
        venv, wheels, protocol, "hug-studio" if protocol in STUDIO else "hug-designer"
    )


def verify_install(venv, wheels, protocol, editor):
    python, env, _ = venv
    for wheel, name in zip(wheels, ("hug", editor), strict=True):
        command = python.with_name(name + SUFFIX)
        with zipfile.ZipFile(wheel) as archive:
            (script,) = [
                s
                for s in archive.namelist()
                if s.endswith(f".data/scripts/{command.name}")
            ]
            if archive.read(script) != command.read_bytes():
                raise ValueError("Installed command differs from its wheel.")
    version = subprocess.check_output(
        [python, "-I", "-c", "import hug._native; print(hug._native.PROTOCOL)"],
        env=env,
        timeout=10,
    )
    if int(version) != protocol:
        raise ValueError(f"Expected worker protocol {protocol}.")


def command(venv, root, *args, worker=None, status=0, program="hug"):
    python, env, _ = venv
    with subprocess.Popen(
        [python.with_name(program + SUFFIX), *args],
        cwd=root,
        env=dict(env, HUG_PYTHON=str(worker or python)),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        encoding="utf-8",
    ) as child:
        try:
            out, err = child.communicate(timeout=10)
        finally:
            if child.poll() is None:
                _stop_server(child)
        if child.returncode != status or (status and out):
            raise ValueError(
                f"Unexpected {program} {args[0]} result, exit {child.returncode}."
            )
        return err if status else out


def designer(venv, root, name):
    python = venv[0]
    return server(
        root,
        python.with_name("hug" + SUFFIX),
        "design",
        name,
        "--no-open",
        python=python,
    )


def files(root):
    return {p.name: p.read_bytes() for p in root.iterdir()}


def edit(venv, root, current, change, heading):
    with designer(venv, root, NAME) as url:
        opened = api(url, "open", target=0)
        if opened["overrides"] != current:
            raise ValueError("Unexpected starting design.")
        draft = {"target": 0, "revision": opened["revision"], "overrides": change}
        review = api(url, "review", **draft)
        api(url, "save", digest=review["digest"], **draft)
        api(url, "save", status=409, digest=review["digest"], **draft)
    with designer(venv, root, "board.py:home") as url:
        opened = api(url, "open", target=0)
        edits = [{"op": "text", "path": [0], "value": heading}]
        draft = {"target": 0, "revision": opened["revision"], "edits": edits}
        review = api(url, "layout", mode="review", **draft)
        api(url, "layout", mode="save", digest=review["digest"], **draft)
        api(url, "layout", mode="save", status=409, digest=review["digest"], **draft)
    saved = files(root)
    expected = {
        "file.py": SHIPPING,
        "file.hug.toml": saved["file.hug.toml"],
        "board.py": BOARD.replace(b'"Post board"', json.dumps(heading).encode()),
    }
    if saved != expected or tomllib.loads(saved["file.hug.toml"].decode()) != {
        NAME: change
    }:
        raise ValueError("Unexpected changes to the project.")
    return saved


def runtime(venv, root, design, expected):
    if files(root) != expected:
        raise ValueError("The project changed between runs.")
    report = json.loads(
        command(venv, root, "inspect", NAME, "--presentation", "--json")
    )
    if report["presentation"]["button"]["value"] != design["button"]:
        raise ValueError("The saved button did not survive.")
    if command(venv, root, "run", NAME, "10", "--international").strip() != "45.0":
        raise ValueError("Unexpected result from the shipping fixture.")
    if files(root) != expected:
        raise ValueError("Running the shipping fixture changed the project.")


def reopen(venv, root, protocol, design, heading, expected, *, studio=False):
    studio = studio or protocol in STUDIO
    title = (
        "hug studio" if studio else ("GuiBuilder" if protocol == 14 else "hug designer")
    )
    with designer(venv, root, NAME) as url:
        if (
            f"<title>{title}</title>" not in request(url)[0]
            or api(url, "project")["version"] != 1
        ):
            raise ValueError("Unexpected editor name or project format.")
        if api(url, "open", target=0)["overrides"] != design:
            raise ValueError("The editor lost the saved presentation.")
    with designer(venv, root, "board.py:home") as url:
        opened = api(url, "open", target=0)
        if opened["readonly"] or heading not in opened["html"]:
            raise ValueError("The board did not reopen for editing.")
    runtime(venv, root, design, expected)
    if protocol in STUDIO:
        studio_interfaces(venv, root, protocol, design, expected)


def protocol_tag(venv, root, protocol):
    # verify_install has already compared the installed commands with the wheels.
    release = command(venv, root, "--version").strip().removeprefix("hug ")
    if not re.fullmatch(r"3[.]0[.]0-alpha[.][0-9]+", release):
        raise ValueError("Expected a Hug 3 alpha release.")
    return f"{release}+protocol.{protocol}"


def studio_interfaces(venv, root, protocol, design, expected):
    python, _, _ = venv
    tag = protocol_tag(venv, root, protocol)
    for program in ("hug", "hug-studio"):
        if command(venv, root, "--protocol", program=program).strip() != tag:
            raise ValueError(f"Unexpected {program} protocol.")

    for mode in native_modes(protocol):
        for op, status, package in (("design", 1, "hug-studio"), ("ui", 2, "hug")):
            message = command(venv, root, op, NAME, *mode, status=status)
            browser = "hug web" if protocol >= 27 and op == "ui" else f"hug {op} --web"
            if (
                f"{package}[native]" not in message and "Flutter" not in message
            ) or browser not in message:
                raise ValueError(f"Missing desktop install help for hug {op}.")

    cli = python.with_name("hug" + SUFFIX)
    with server(root, cli, "design", "--web", "--no-open", NAME, python=python) as url:
        if api(url, "open", target=0)["overrides"] != design:
            raise ValueError("The explicit web editor lost the shipping design.")
    web = ("web",) if protocol >= 27 else ("ui", "--web")
    with server(root, cli, *web, "--no-open", NAME, python=python) as url:
        html, cookie = request(url)
        token = re.search(r'name="_hug_csrf" value="([^"]+)"', html)
        if not cookie or not token or f">{design['button']}</button>" not in html:
            raise ValueError("The explicit web form did not reopen.")
        body = urlencode(
            {"_hug_csrf": token[1], "weight": "10", "international": "true"}
        )
        headers = {
            "Cookie": cookie.split(";")[0],
            "Content-Type": "application/x-www-form-urlencoded",
        }
        answer, _ = request(url, "/", body, headers)
        if '<pre id="hug-result">45.0</pre>' not in answer:
            raise ValueError("The explicit web form did not calculate the quote.")
    if files(root) != expected:
        raise ValueError("The desktop or web check changed the project.")


def native_modes(protocol):
    # Bare protocol 25 opens a browser. From protocol 26 desktop is the default.
    yield ("--native",)
    if protocol >= 26:
        yield ()


def crossed_studio(root, older, newer, before, after, protocols):
    """Reject crossed workers and editors before UI startup or project imports."""
    root.mkdir()
    (root / "file.py").write_bytes(TRIPWIRE)

    refusals = 0

    def refuse(venv, args, status, *details, **options):
        nonlocal refusals
        message = command(venv, root, *args, status=status, **options)
        if (
            "reinstall" not in message.lower()
            or "http://" in message
            or not all(text in message for text in details)
        ):
            raise ValueError(f"Missing protocol refusal for {args[0]}.")
        if files(root) != {"file.py": TRIPWIRE}:
            raise ValueError("The launch touched the project.")

        refusals += 1

    # The intact installations must refuse the other environment's worker.
    prior, following = protocols
    mismatch = (f"protocol {prior}", f"protocol {following}", "HUG_PYTHON")
    for venv, other, protocol in ((older, newer, prior), (newer, older, following)):
        refuse(venv, ("run", NAME, "10"), 1, *mismatch, worker=other[0])
        for mode in (*native_modes(protocol), ("--web", "--no-open")):
            for op, status in (("design", 2), ("ui", 1)):
                refuse(venv, (op, NAME, *mode), status, *mismatch, worker=other[0])

        if protocol >= 27:
            refuse(venv, ("web", NAME, "--no-open"), 1, *mismatch, worker=other[0])
            refuse(
                venv,
                ("web", "--page", "/review", "file.py", "--no-open"),
                1,
                *mismatch,
                worker=other[0],
            )

        # An untagged web handoff and a wrongly tagged native pipe must
        # also fail at the installed binary, independent of the adapter.
        args = ("--project", root, "--hug", venv[0].with_name("hug" + SUFFIX))
        wrong = command(other, root, "--protocol").strip()
        for launch in (
            (*args, "--no-open"),
            ("--studio-native-pipe", *args, "--hug-protocol", wrong),
        ):
            refuse(venv, launch, 1, "missing hug protocol", program="hug-studio")

    # Both mixed installations satisfy pip because the versions are identical.
    for wheels, protocol in (
        ((after[0], before[1]), following),
        ((before[0], after[1]), prior),
    ):
        install(older, wheels, protocol)
        for mode in (*native_modes(protocol), ("--web", "--no-open")):
            refuse(
                older,
                ("design", NAME, *mode),
                2,
                f"Expected hug studio for {protocol_tag(older, root, protocol)}",
            )
    print(f"Checked {refusals} crossed or untagged refusals.", flush=True)


def crossed(root, older, newer, before, after, protocols, guarded):
    root.mkdir()
    (root / "file.py").write_bytes(TRIPWIRE)
    prior, next_protocol = protocols
    missing = "missing hug protocol"

    def launch(venv, worker, status, *details):
        if guarded:
            message = command(
                venv, root, "design", NAME, "--no-open", worker=worker, status=status
            )
            if "reinstall" not in message.lower() or not all(
                text in message for text in details
            ):
                raise ValueError("Missing launch mismatch guidance.")
        else:
            # Reproduce the historical failure using only an inert shell.
            with server(
                root,
                venv[0].with_name("hug" + SUFFIX),
                "design",
                NAME,
                "--no-open",
                python=worker,
            ) as url:
                if not api(url, "project")["targets"]:
                    raise ValueError("Inconclusive historical comparison.")
        if files(root) != {"file.py": TRIPWIRE}:
            raise ValueError("The launch touched the project.")

    # Cross the Python interpreters first, keeping both installations intact.
    mismatch = (f"protocol {prior}", f"protocol {next_protocol}", "HUG_PYTHON")
    for venv, other, protocol in ((older, newer, prior), (newer, older, next_protocol)):
        if guarded and protocol != 14:
            tag = command(venv, root, "--protocol").strip()
            if tag != protocol_tag(venv, root, protocol):
                raise ValueError("Missing the launcher protocol tag.")
        message = command(venv, root, "run", NAME, "10", worker=other[0], status=1)
        if not all(s in message for s in mismatch):
            raise ValueError("Missing protocol mismatch guidance.")
        if files(root) != {"file.py": TRIPWIRE}:
            raise ValueError("The mismatched worker touched the project.")
        if prior != 14:
            launch(venv, other[0], 2, *mismatch)
            # Simulate an old launcher passing a valid project and CLI path
            # directly to the installed editor without a compatibility tag.
            message = command(
                venv,
                root,
                "--project",
                root,
                "--hug",
                venv[0].with_name("hug" + SUFFIX),
                "--no-open",
                program="hug-designer",
                status=1,
            )
            if missing not in message or "Reinstall" not in message:
                raise ValueError("The editor did not reject the missing handoff.")
            if files(root) != {"file.py": TRIPWIRE}:
                raise ValueError("The untagged launch touched the project.")

    if prior == 14:
        launch(older, newer[0], 1, missing)
        launch(newer, older[0], 2, "protocol 14")

    # The package versions match, so both partial replacements pass pip check.
    install(older, (after[0], before[1]), next_protocol)
    if prior == 14:
        launch(older, older[0], 2, "lacks the protocol check")
    else:
        launch(older, older[0], 1, missing)
    install(older, (before[0], after[1]), prior)
    launch(older, older[0], 1, missing)


def filter_page(venv, root, protocol, *, add=False):
    with designer(venv, root, "shelf.py:home") as url:
        opened = api(url, "open", target=0)
        if add:
            draft = {"target": 0, "revision": opened["revision"], "operation": FILTER}
            review = api(url, "manage", mode="review", **draft)
            api(
                url,
                "manage",
                mode="save",
                acknowledged=True,
                digest=review["digest"],
                **draft,
            )
            opened = api(url, "open", target=0)
        if protocol == 14:
            if not opened["readonly"] or "unsupported" not in opened["readonly"]:
                raise ValueError("The earlier editor must flag unsupported filters.")
            api(
                url,
                "layout",
                mode="review",
                target=0,
                revision=opened["revision"],
                edits=[{"op": "text", "path": [], "value": "Changed"}],
                status=409,
            )
        elif (
            opened["readonly"]
            or opened["available_filters"]["0.0"][0]["name"] != "category"
        ):
            raise ValueError("The restored editor did not recover the table filter.")
    if files(root) != {"shelf.py": FILTERED}:
        raise ValueError("Unexpected changes to the filtered page.")


def rehearse(before, after, interpreter, *, protocols=(14, 16), guarded=True):
    prior, next_protocol = protocols
    studio = protocols[0] in STUDIO
    editor = "hug-studio" if studio else "hug-designer"
    with tempfile.TemporaryDirectory(prefix="paired upgrade ") as folder:
        root = Path(folder).resolve(strict=True)
        older = environment(root / "older", interpreter)
        current = environment(root / "rolling", interpreter)
        project = root / "shipping project"
        project.mkdir()
        (project / "file.py").write_bytes(SHIPPING)
        (project / "board.py").write_bytes(BOARD)
        library = root / "library"
        library.mkdir()
        (library / "shelf.py").write_bytes(SHELF)
        python, env, pip = current
        with patch.dict(os.environ, env, clear=True):
            install(older, before, prior)
            install(current, before, prior)
            first = edit(current, project, {}, FIRST, "Dispatches")
            reopen(current, project, prior, FIRST, "Dispatches", first)
            install(current, after, next_protocol)
            if studio:
                crossed_studio(
                    root / "worker guard", older, current, before, after, protocols
                )
            else:
                crossed(
                    root / "worker guard",
                    older,
                    current,
                    before,
                    after,
                    protocols,
                    guarded,
                )
            reopen(current, project, next_protocol, FIRST, "Dispatches", first)
            second = edit(current, project, FIRST, SECOND, "Notices")
            reopen(current, project, next_protocol, SECOND, "Notices", second)
            filter_page(current, library, next_protocol, add=True)
            if studio:
                # Force the same version and protocol back onto the working install.
                install(current, after, next_protocol)
                reopen(current, project, next_protocol, SECOND, "Notices", second)
                filter_page(current, library, next_protocol)
            install(current, before, prior)
            reopen(current, project, prior, SECOND, "Notices", second)
            filter_page(current, library, prior)
            install(current, after, next_protocol)
            reopen(current, project, next_protocol, SECOND, "Notices", second)
            filter_page(current, library, next_protocol)
            pip("uninstall", "-y", editor)
            pip("check")
            message = command(current, project, "design", NAME, "--no-open", status=2)
            if (
                f"{editor.replace('-', ' ')} is optional" not in message
                or python.with_name(editor + SUFFIX).exists()
            ):
                raise ValueError("The editor was not removed cleanly.")
            runtime(current, project, SECOND, second)
            if studio:
                print(
                    "Desktop defaults, explicit web, upgrade, reinstall, rollback, recovery and removal passed.",
                    flush=True,
                )
            elif prior != 14:
                print(
                    "Paired upgrade, six launch refusals, fallback, recovery and removal passed.",
                    flush=True,
                )
            elif guarded:
                print(
                    "Paired upgrade, four launch refusals, fallback, recovery and removal passed.",
                    flush=True,
                )
            else:
                print(
                    "Historical comparison reproduced four incompatible launches.",
                    flush=True,
                )


def rename(before, after, interpreter):
    """Replace the old distribution at the same framework version and protocol."""
    with tempfile.TemporaryDirectory(prefix="studio migration ") as folder:
        root = Path(folder).resolve(strict=True)
        current = environment(root / "combined", interpreter)
        python, env, pip = current
        project = root / "shared files"
        project.mkdir()
        (project / "file.py").write_bytes(SHIPPING)
        (project / "board.py").write_bytes(BOARD)
        with patch.dict(os.environ, env, clear=True):
            install(current, before, 23)
            first = edit(current, project, {}, FIRST, "Dispatches")
            pip("uninstall", "-y", "hug-designer")
            pip(
                "install",
                "--no-index",
                "--only-binary=:all:",
                "--find-links",
                after[0].parent,
                "--pre",
                "--force-reinstall",
                "hug[studio]",
            )
            pip("check")
            verify_install(current, after, 23, "hug-studio")
            if python.with_name("hug-designer" + SUFFIX).exists():
                raise ValueError("The old command remained installed.")
            subprocess.run(
                [
                    python,
                    "-IB",
                    "-c",
                    "import hug_studio, importlib.util; assert importlib.util.find_spec('hug_designer') is None",
                ],
                env=env,
                check=True,
                timeout=10,
            )
            reopen(current, project, 23, FIRST, "Dispatches", first, studio=True)
            second = edit(current, project, FIRST, SECOND, "Notices")
            pip("uninstall", "-y", "hug-studio")
            pip("check")
            if "hug[studio]" not in command(
                current, project, "design", NAME, "--no-open", status=2
            ):
                raise ValueError("Expected the missing extra diagnostic.")
            runtime(current, project, SECOND, second)
            install(current, before, 23)
            reopen(current, project, 23, SECOND, "Notices", second)
            print("Rename, reopen, removal and rollback passed.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Trusted earlier wheel directory.")
    parser.add_argument("after", type=Path, help="Trusted replacement wheel directory.")
    parser.add_argument(
        "--protocols",
        choices=PROTOCOLS,
        help="Choose the earlier and replacement protocols (default 14-16).",
    )
    parser.add_argument(
        "--python", action="append", help="Repeat for each trusted interpreter."
    )
    parser.add_argument(
        "--compare",
        type=Path,
        help="Also reproduce incompatible launches with an earlier, unguarded protocol 16 pair.",
    )
    parser.add_argument(
        "--rename",
        action="store_true",
        help="Migrate a protocol 23 hug-designer pair to hug[studio].",
    )
    args = parser.parse_args()
    if args.rename and (args.compare or args.protocols):
        parser.error("Use --rename without --compare or --protocols.")
    protocols = PROTOCOLS[args.protocols or "14-16"]
    if args.compare and args.protocols not in (None, "14-16"):
        parser.error("--compare only applies to the 14-16 rehearsal.")
    before = pair(args.before.resolve(strict=True), studio=protocols[0] in STUDIO)
    after = pair(
        args.after.resolve(strict=True), studio=args.rename or protocols[0] in STUDIO
    )
    if args.rename:
        for interpreter in args.python or [sys.executable]:
            subprocess.run([interpreter, "-I", "--version"], check=True, timeout=10)
            rename(before, after, interpreter)
        sys.exit(0)
    if any(
        parse_wheel_filename(a.name)[:2] != parse_wheel_filename(b.name)[:2]
        for a, b in zip(before, after, strict=True)
    ):
        parser.error("Choose matching package names and versions for this rehearsal.")
    historical = pair(args.compare.resolve(strict=True)) if args.compare else None
    for interpreter in args.python or [sys.executable]:
        subprocess.run([interpreter, "-I", "--version"], check=True, timeout=10)
        if historical:
            rehearse(before, historical, interpreter, guarded=False)
        rehearse(before, after, interpreter, protocols=protocols)
