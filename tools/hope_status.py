"""Report offline HOPE evidence. Only --verify runs trusted checkout tests."""

import argparse
import ast
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from collections import Counter
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "tools/hope"
SUITES = ("checkout", "installed", "browser", "rust", "flutter")
PASS = "Verified"
BAD = {"Failed", "Missing test", "Contradictory evidence", "Invalid reference"}
UNAVAILABLE = "Environment unavailable"
STALE = "Stale evidence"
CONFLICT = "Contradictory evidence"
MANUAL = "Manual verification required"
VERIFIER_SHA256 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def encode(data):
    return json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local(name):
    path = ROOT / name
    if (
        Path(name).is_absolute()
        or ".." in Path(name).parts
        or not path.resolve().is_relative_to(ROOT)
        or not path.is_file()
    ):
        raise ValueError(f"Invalid file {name}")
    return path


def references(row):
    for check in row["tests"]:
        name, selector = check.split("::", 1)
        suite = row["suite"]
        body = local(name).read_text(encoding="utf8")
        if suite == "rust":
            ok = (
                re.fullmatch(r"crates/[\w-]+/tests/\w+\.rs", name)
                and re.fullmatch(r"\w+", selector)
                and re.search(rf"^fn {selector}\(", body, re.MULTILINE)
            )
        elif suite == "flutter":
            # A loop can register several cases from one interpolated title.
            # Check the declaration and literal input offline. The runner still
            # needs an exact testStart and testDone for each expanded name.
            template = row.get("flutter_template", selector)
            ok = re.fullmatch(r"flutter/test/\w+\.dart", name) and re.search(
                r"""test(?:Widgets)?\(\s*['"]""" + re.escape(template) + """['"]""",
                body,
            )
            if "flutter_template" in row:
                parts = re.split(r"\$[a-zA-Z_]\w*", template)
                if len(parts) != 2:
                    raise ValueError("Expected one Flutter title variable")
                prefix, suffix = parts
                value = selector.removeprefix(prefix).removesuffix(suffix)
                ok = (
                    ok
                    and selector == prefix + value + suffix
                    and value
                    and (
                        re.search(r"""['"]""" + re.escape(value) + """['"]""", body)
                        or (
                            re.fullmatch(r"\d+(?:\.\d+)?", value)
                            and re.search(
                                r"(?<![\w.])" + re.escape(value) + r"(?![\w.])", body
                            )
                        )
                    )
                )
        else:
            cls, method = selector.split(".")
            directory = {
                "browser": "browser_tests",
                "installed": "(?:tests|flutter)",
            }.get(suite, "tests")
            ok = (
                re.fullmatch(directory + r"/test_\w+\.py", name)
                and method.startswith("test_")
                and any(
                    isinstance(c, ast.ClassDef)
                    and c.name == cls
                    and any(
                        isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and m.name == method
                        for m in c.body
                    )
                    for c in ast.parse(body).body
                )
            )
        if not ok:
            raise ValueError(check)


def fingerprint(row, proposal):
    sources = row["source"] + [test.split("::")[0] for test in row["tests"]]
    return {
        "requirement": digest(encode(row).encode()),
        "proposal": proposal["sha256"],
        "revision": proposal["revision"],
        "files": {name: digest(local(name).read_bytes()) for name in sources},
    }


def wheel_identity(path, files, binary):
    """Require exact package code, extension and launcher matches."""
    with ZipFile(path) as wheel:
        names = wheel.namelist()
        packages = {
            name: digest(wheel.read(name))
            for name in names
            if name.startswith("hug/")
            and (
                Path(name).suffix in (".py", ".so", ".pyd", ".pyi")
                or name == "hug/SKILL.md"
            )
        }
        scripts = [
            name for name in names if name.endswith(".data/scripts/" + binary.name)
        ]
        if (
            not packages
            or len(scripts) != 1
            or digest(wheel.read(scripts[0])) != digest(binary.read_bytes())
            or packages != {n: h for n, h in files.items() if n.startswith("hug/")}
        ):
            raise OSError("Installed Hug does not match the selected wheel")
    return digest(path.read_bytes())


def uses_core(row):
    return row["suite"] in ("installed", "browser") or any(
        t.startswith("flutter/test/saved_document_test.dart::") for t in row["tests"]
    )


def uses_renderer(row):
    return any(
        t.startswith("browser_tests/test_flutter_accessibility.py::")
        for t in row["tests"]
    )


def uses_studio(row):
    return any(
        t.startswith("tests/test_studio_compatibility.py::") for t in row["tests"]
    )


def file_sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def renderer_identity(path):
    # The browser serves files from build/web, including files outside RECORD.
    dist = importlib.metadata.distribution("hug-flutter")
    package = Path(dist.locate_file("hug_flutter"))
    files = {
        p.relative_to(package.parent).as_posix(): p
        for p in package.rglob("*")
        if p.is_file() and p.parent != package / "__pycache__"
    }
    with ZipFile(path) as wheel:
        members = [
            entry
            for entry in wheel.infolist()
            if entry.filename.startswith("hug_flutter/") and not entry.is_dir()
        ]
        if (
            not files
            or len(members) != len(files)
            or {entry.filename for entry in members} != files.keys()
            or any(
                digest(wheel.read(entry)) != file_sha256(files[entry.filename])
                for entry in members
            )
        ):
            raise OSError(
                "Installed hug-flutter does not match the selected renderer wheel"
            )
    return file_sha256(path)


def installed(row, wheel, renderer_wheel=None):
    dist = importlib.metadata.distribution("hug")
    files = {}
    for f in dist.files or []:
        path = Path(dist.locate_file(f))
        if (
            str(f).startswith("hug/")
            and (
                path.suffix in (".py", ".so", ".pyd", ".pyi")
                or str(f) == "hug/SKILL.md"
            )
            or path.name in ("hug", "hug.exe")
            and path.is_file()
        ):
            files[str(f)] = digest(path.read_bytes())
    for name in row["source"]:
        packaged = (
            "hug/_app_session.py"
            if name == "flutter/runtime.py"
            else name.removeprefix("python/")
        )
        if packaged.startswith("hug/") and files.get(packaged) != digest(
            local(name).read_bytes()
        ):
            raise OSError(f"Installed source differs from {name}")
    if not any(
        f.startswith("hug/_native.") and f.endswith((".so", ".pyd")) for f in files
    ):
        raise OSError("Missing Hug native extension")
    binary = Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
    if not binary.is_file() or digest(binary.read_bytes()) not in files.values():
        raise OSError("Use the interpreter beside the installed Hug executable")
    if row["suite"] == "browser":
        importlib.metadata.distribution("playwright")
    artifact = {
        "hug": dist.version,
        "wheel_sha256": wheel_identity(wheel, files, binary) if wheel else None,
        "installed_sha256": digest(encode(files).encode()),
        "cli_sha256": digest(binary.read_bytes()),
    }
    if renderer_wheel and uses_renderer(row):
        artifact["renderer_sha256"] = renderer_identity(renderer_wheel)
    if uses_studio(row):
        editor = Path(sysconfig.get_path("scripts")) / ("hug-studio" + binary.suffix)
        if editor.is_file():
            artifact["studio_sha256"] = file_sha256(editor)
    return artifact


# Run one exact unittest in a separate interpreter. Child processes sometimes
# print between the test name and the result. Never parse that prose as proof.
UNITTEST_RUNNER = r"""
import json, sys, unittest

folder, name = sys.argv[1:]
sys.path.insert(0, folder)
sys.argv[:] = [name]

class Observed(unittest.TextTestResult):
    def startTest(self, test):
        self.observed = test.id()
        super().startTest(test)

suite = unittest.defaultTestLoader.loadTestsFromName(name)
result = unittest.TextTestRunner(resultclass=Observed).run(suite)
print("\nHOPE-RESULT", json.dumps({
    "id": getattr(result, "observed", None),
    "count": result.testsRun,
    "skipped": bool(result.skipped or result.expectedFailures),
    "reason": (str(result.skipped[0][1]) if result.skipped else
               "Expected failure" if result.expectedFailures else ""),
    "success": result.wasSuccessful(),
}))
sys.exit(0 if result.wasSuccessful() else 1)
"""


def widget_outcome(output, selector):
    # A zero exit (including during shutdown) does not imply a clean suite.
    try:
        events = [
            json.loads(line) for line in output.splitlines() if line.startswith("{")
        ]
        complete = [e["success"] for e in events if e.get("type") == "done"]
        starts = [
            e["test"]["id"]
            for e in events
            if e.get("type") == "testStart" and e["test"]["name"] == selector
        ]
        ends = [
            e for e in events if e.get("type") == "testDone" and e["testID"] in starts
        ]
        if False in complete or any(e["result"] != "success" for e in ends):
            return "Failed"
        if not starts:
            return "Missing test"
        if complete == [True] and len(starts) == len(ends) == 1:
            return "Skipped" if ends[0]["skipped"] else PASS
    except (ValueError, TypeError, KeyError, AttributeError):
        return CONFLICT
    return CONFLICT


def test_command(suite, test):
    name, selector = test.split("::", 1)
    path = ROOT / name
    if suite == "rust":
        return [
            "cargo",
            "test",
            "--offline",
            "--locked",
            "-p",
            name.split("/")[1],
            "--test",
            path.stem,
            "--",
            selector,
            "--exact",
        ]
    elif suite == "flutter":
        return [
            "flutter",
            "--no-version-check",
            "test",
            "--no-pub",
            "--machine",
            f"test/{path.name}",
            "--name",
            "^" + re.escape(selector) + "$",
        ]
    else:
        # -I excludes the checkout and user site. Add just the reviewed tests.
        return [
            sys.executable,
            "-IB",
            "-c",
            UNITTEST_RUNNER,
            str(path.parent),
            f"{path.stem}.{selector}",
        ]


def run_test(suite, test):
    _, selector = test.split("::", 1)
    command = test_command(suite, test)
    cwd = ROOT / "flutter" if suite == "flutter" else ROOT
    env = dict(
        os.environ,
        HUG_PYTHON=sys.executable,
        HUG_BIN=str(
            Path(sys.executable).with_name("hug.exe" if os.name == "nt" else "hug")
        ),
    )
    if suite in ("installed", "browser"):
        # Some test helpers locate Hug via PATH even when HUG_BIN is set.
        # Bind them to the same CLI whose bytes we compared with the wheel.
        env["PATH"] = os.pathsep.join(
            [str(Path(sys.executable).parent), *os.get_exec_path()]
        )
    if (
        not shutil.which(command[0])
        or suite == "flutter"
        and not (cwd / ".dart_tool/package_config.json").exists()
    ):
        return {
            "test": test,
            "state": UNAVAILABLE,
            "reason": f"Prepare {suite} toolchain and dependencies",
        }
    try:
        proc = subprocess.run(
            command,
            check=False,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=240,
        )
    except subprocess.TimeoutExpired:
        return {"test": test, "state": "Failed", "reason": "240 second timeout"}
    output = proc.stdout.decode(errors="replace")
    state = "Failed"
    reason = ""
    if not proc.returncode:
        state = "Missing test"
        if suite == "rust":
            if (
                f"test {selector} ... ok" in output
                and "test result: ok. 1 passed" in output
            ):
                state = PASS
            elif "1 ignored" in output:
                state = "Skipped"
        elif suite == "flutter":
            state = widget_outcome(output, selector)
        else:
            reports = [
                json.loads(line.removeprefix("HOPE-RESULT "))
                for line in output.splitlines()
                if line.startswith("HOPE-RESULT ")
            ]
            if len(reports) == 1:
                result = reports[0]
                if (
                    result["success"]
                    and result["count"] == 1
                    and result["id"] == command[-1]
                ):
                    state = "Skipped" if result["skipped"] else PASS
                    reason = result["reason"]
    if state != PASS:
        print(test, state, output[-1200:], file=sys.stderr)
    return {
        "test": test,
        "state": state,
        "command": command
        if suite in ("rust", "flutter")
        else [*command[:3], "<UNITTEST_RUNNER>", *command[4:]],
        "exit": proc.returncode,
        "output_sha256": digest(proc.stdout),
        **({"reason": reason} if reason else {}),
    }


def outcome(results):
    states = {r["state"] for r in results}
    for state in ("Failed", "Missing test", UNAVAILABLE, "Skipped"):
        if state in states:
            return state
    return PASS if states == {PASS} else "Contradictory evidence"


def verify(row, inputs, wheel, source_commit, renderer_wheel=None):
    if source_commit:
        # A release archive may have no .git directory. Check each mapped
        # implementation and test file against the local commit before entry.
        revision = source_commit
        changes = []
        for name, expected in inputs["files"].items():
            data = subprocess.check_output(
                ["git", "show", f"{revision}:{name}"], cwd=DATA
            )
            if digest(data) != expected:
                raise ValueError(f"{name} differs from {revision}")
    else:
        revision = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        changes = subprocess.check_output(
            [
                "git",
                "status",
                "--porcelain",
                "--untracked-files=all",
                "--",
                *inputs["files"],
            ],
            cwd=ROOT,
            text=True,
        ).splitlines()
    artifact = {}
    try:
        if uses_core(row):
            artifact = installed(row, wheel, renderer_wheel)
        results = [run_test(row["suite"], test) for test in row["tests"]]
    except (OSError, BadZipFile, importlib.metadata.PackageNotFoundError) as exc:
        results = [
            {"test": test, "state": UNAVAILABLE, "reason": str(exc)}
            for test in row["tests"]
        ]
    return {
        "inputs": inputs,
        "verifier_sha256": VERIFIER_SHA256,
        "revision": revision,
        "working_tree_changes": changes,
        "artifact": artifact,
        "platform": platform.platform(),
        "python": sys.version,
        "observed": datetime.now(UTC).isoformat(),
        "results": results,
        "state": outcome(results),
    }


def sha256(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[a-f0-9]{64}", value))


def nonempty(record, *keys):
    return isinstance(record, dict) and all(
        isinstance(record.get(k), str) and record[k].strip() for k in keys
    )


def valid_metadata(receipt):
    try:
        stamp = datetime.fromisoformat(receipt["observed"])
        return (
            stamp.tzinfo is not None
            and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", receipt["revision"])
            and receipt["platform"].strip()
        )
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def check_capture(path):
    """Decode only on explicit request. Presence of pixels cannot validate a UI."""
    try:
        from PIL import Image
    except ImportError:
        return UNAVAILABLE, "Install Pillow to check PNG captures"
    try:
        with Image.open(path, formats=["PNG"]) as capture:
            if capture.width * capture.height > 32_000_000:
                return CONFLICT, "Capture exceeds the 32 megapixel inspection limit"
            pixels = capture.convert("RGBA")
            background = Image.new("RGB", capture.size, "white")
            background.paste(pixels, mask=pixels.getchannel("A"))
            if all(lo == hi for lo, hi in background.getextrema()):
                return CONFLICT, "Single-color capture. Check that rendering finished"
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return CONFLICT, "Cannot decode a PNG capture"
    return None


def manual_state(row, receipt, args):
    # Validate the retained evidence, never infer a verdict from an asset.
    info = receipt.get("manual")
    artifacts = receipt.get("artifact")
    state = receipt.get("state")
    if (
        state not in (PASS, "Failed", "Skipped", MANUAL)
        or not isinstance(artifacts, dict)
        or not artifacts
        or not all(k.strip() and sha256(v) for k, v in artifacts.items())
        or "results" in receipt
        or not nonempty(info, "steps", "actual")
        or (state != MANUAL and not nonempty(info, "observer"))
    ):
        return CONFLICT, receipt, "Incomplete manual record or artifact hashes"
    if args.wheel and artifacts.get("wheel_sha256") != digest(args.wheel.read_bytes()):
        return STALE, receipt, "Observation needs the selected core wheel"
    renders = info.get("renders", {})
    hosts = row.get("renders", [])
    if {"native", "web"}.intersection(hosts):
        if not {"wheel_sha256", "renderer_sha256"} <= artifacts.keys():
            return CONFLICT, receipt, "Identify both the core and renderer wheels"
        if args.renderer_wheel and artifacts["renderer_sha256"] != digest(
            args.renderer_wheel.read_bytes()
        ):
            return STALE, receipt, "Observation needs the selected renderer wheel"
    if not isinstance(renders, dict) or set(renders) != set(hosts):
        return CONFLICT, receipt, "Expected rendered hosts: " + ", ".join(hosts)
    attachments = [("Observation", info)]
    for host, render in renders.items():
        if not nonempty(render, "actual", "steps") or render.get("state") not in (
            PASS,
            "Failed",
            "Skipped",
        ):
            return CONFLICT, receipt, f"Incomplete {host} interaction"
        attachments.append((host, render))
    # A reviewer can reject a visually broken result even when every driver
    # found the expected accessibility text. A failed driver still vetoes a pass.
    if (
        renders
        and state not in (MANUAL, "Failed")
        and state != outcome(renders.values())
    ):
        return CONFLICT, receipt, "Rendered host outcomes disagree with verdict"
    seen = set()
    for label, attachment in attachments:
        if (
            not nonempty(attachment, "file")
            or Path(attachment["file"]).name != attachment["file"]
            or not sha256(attachment.get("sha256"))
            or attachment["sha256"] in seen
        ):
            return CONFLICT, receipt, f"{label} needs a distinct local attachment"
        seen.add(attachment["sha256"])
        file = args.evidence / attachment["file"]
        if file.is_symlink() or not file.is_file() or not file.stat().st_size:
            return "Missing evidence", receipt, f"Missing {label} attachment"
        if digest(file.read_bytes()) != attachment["sha256"]:
            return STALE, receipt, f"{label} attachment changed"
        if (
            args.check_renders
            and label in ("native", "web")
            and attachment["state"] == PASS
        ):
            problem = check_capture(file)
            if problem:
                return problem[0], receipt, f"{label} · {problem[1]}"
    if state == MANUAL:
        if renders and outcome(renders.values()) != PASS:
            return (
                outcome(renders.values()),
                receipt,
                "Nonpassing render without a manual verdict",
            )
        return MANUAL, receipt, "Attachments checked. Awaiting an observer's verdict."
    return state, receipt, "Manual judgment by " + info["observer"]


def same_inputs(before, after):
    # A corpus commit can change while this proposal remains byte-identical.
    return before | {"revision": after.get("revision")} == after


def stale_reason(recorded, current):
    changed = []
    if recorded.get("proposal") != current["proposal"]:
        changed.append("proposal")
    if recorded.get("requirement") != current["requirement"]:
        changed.append("mapping")
    files = recorded.get("files")
    if isinstance(files, dict):
        changed.extend(
            name
            for name in sorted(files.keys() | current["files"].keys())
            if files.get(name) != current["files"].get(name)
        )
    return "Changed since observation · " + (", ".join(changed) or "input record")


def changed_inputs(before, receipt, inputs):
    if before.get("inputs") and (
        not inputs or not same_inputs(before["inputs"], inputs)
    ):
        return True
    prior = before.get("receipt")
    if (prior is None) != (receipt is None):
        return True
    return bool(
        prior
        and receipt
        and (
            not same_inputs(prior.get("inputs", {}), receipt.get("inputs", {}))
            or prior.get("verifier_sha256") != receipt.get("verifier_sha256")
            or prior.get("artifact") != receipt.get("artifact")
            or prior.get("manual") != receipt.get("manual")
        )
    )


def ran_selected_test(suite, test, command):
    """The recorded invocation must agree with the named check, even offline."""
    if not isinstance(command, list) or not all(
        isinstance(arg, str) for arg in command
    ):
        return False
    expected = test_command(suite, test)
    if suite in ("rust", "flutter"):
        return command == expected
    # An archived Python receipt can refer to a different checkout and interpreter.
    return (
        len(command) == len(expected)
        and command[1:4] == ["-IB", "-c", "<UNITTEST_RUNNER>"]
        and command[-1] == expected[-1]
    )


def valid_results(row, receipt):
    results = receipt.get("results")
    return (
        isinstance(results, list)
        and len(results) == len(row["tests"])
        and "manual" not in receipt
        and nonempty(receipt, "python")
        and sha256(receipt.get("verifier_sha256"))
        and all(
            isinstance(r, dict)
            and r.get("test") == test
            and isinstance(r.get("reason", ""), str)
            and r.get("state")
            in (PASS, "Failed", "Missing test", "Skipped", UNAVAILABLE)
            and (
                r["state"] != PASS
                or (
                    type(r.get("exit")) is int
                    and r["exit"] == 0
                    and sha256(r.get("output_sha256"))
                    and ran_selected_test(row["suite"], test, r.get("command"))
                )
            )
            for r, test in zip(results, row["tests"])
        )
        and outcome(results) == receipt.get("state")
    )


def evaluate(row, proposal, args, inputs, *, execute):
    path = args.evidence / (row["id"] + ".json")
    receipt = None
    if path.exists():
        try:
            receipt = read(path)
            if not isinstance(receipt, dict) or not isinstance(
                receipt.get("inputs"), dict
            ):
                raise TypeError("Missing receipt inputs")
        except (ValueError, TypeError) as exc:
            if not (execute and row["tests"]):
                return CONFLICT, None, f"Invalid receipt {path.name}: {exc}"
            receipt = None
    if row["section"] not in proposal["sections"]:
        return "Invalid reference", receipt, "Unknown proposal section"
    try:
        references(row)
    except (ValueError, SyntaxError) as exc:
        return "Missing test", receipt, str(exc)
    if not inputs:
        return (
            "Invalid reference",
            receipt,
            "Check implementation paths: " + ", ".join(row["source"]),
        )
    if args.proposals:
        file = args.proposals / proposal["path"]
        if not file.is_file():
            return (
                STALE,
                receipt,
                f"Missing proposal {proposal['path']}. Check against {proposal['revision']}",
            )
        if digest(file.read_bytes()) != proposal["sha256"]:
            return (
                STALE,
                receipt,
                f"Changed proposal {proposal['path']}. Review before repinning",
            )
    if row["suite"] == "review" and receipt is not None:
        return CONFLICT, receipt, "A review-only mapping cannot claim a test outcome"
    if (
        args.check_renders
        and receipt is None
        and {"native", "web"}.intersection(row.get("renders", ()))
    ):
        return "Missing evidence", None, "Supply the render receipt and host captures"
    if not row["tests"] and (row["suite"] != "manual" or receipt is None):
        return row["state"], None, ""
    if execute and row["tests"]:
        previous = receipt
        receipt = verify(
            row, inputs, args.wheel, args.source_commit, args.renderer_wheel
        )
        if receipt["state"] != PASS and previous:
            if (
                previous.get("state") == PASS
                and valid_metadata(previous)
                and "artifact" in previous
                and valid_results(row, previous)
            ):
                receipt["last_pass"] = {
                    k: previous[k]
                    for k in ("revision", "observed", "artifact", "inputs")
                }
            elif previous.get("last_pass"):
                receipt["last_pass"] = previous["last_pass"]
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w", dir=path.parent, delete=False, encoding="utf8"
        ) as tmp:
            tmp.write(encode(receipt) + "\n")
        os.replace(tmp.name, path)
        inputs = fingerprint(row, proposal)
    if receipt is None:
        return "Missing evidence", None, "Run the mapped checks"
    if not same_inputs(receipt["inputs"], inputs):
        return STALE, receipt, stale_reason(receipt["inputs"], inputs)
    if not valid_metadata(receipt):
        return (
            "Contradictory evidence",
            receipt,
            "Missing observation time, platform or revision",
        )
    if row["suite"] == "manual":
        return manual_state(row, receipt, args)
    if (
        uses_core(row)
        and receipt.get("state") == PASS
        and (
            not isinstance(receipt.get("artifact"), dict)
            or not all(
                sha256(receipt["artifact"].get(k))
                for k in ("installed_sha256", "cli_sha256")
            )
        )
    ):
        return "Contradictory evidence", receipt, "Missing installed artifact identity"
    if (
        args.wheel
        and uses_core(row)
        and receipt.get("state") == PASS
        and receipt["artifact"].get("wheel_sha256") != digest(args.wheel.read_bytes())
    ):
        return STALE, receipt, "Verify this exact wheel before qualifying the candidate"
    if (
        args.renderer_wheel
        and uses_renderer(row)
        and receipt.get("state") == PASS
        and receipt["artifact"].get("renderer_sha256")
        != file_sha256(args.renderer_wheel)
    ):
        return STALE, receipt, "Verify this exact renderer wheel"
    if (
        row["suite"] == "installed"
        and uses_studio(row)
        and receipt.get("state") == PASS
    ):
        recorded = receipt["artifact"].get("studio_sha256")
        if not sha256(recorded) or (
            args.studio_launcher and recorded != file_sha256(args.studio_launcher)
        ):
            return STALE, receipt, "Verify the paired Studio executable"
    if not valid_results(row, receipt):
        return CONFLICT, receipt, "Inconsistent test outcomes"
    if receipt["verifier_sha256"] != VERIFIER_SHA256:
        return STALE, receipt, "Verifier changed · rerun with this tools/hope_status.py"
    results = receipt["results"]
    reasons = sorted(
        {
            r.get("reason") or f"{r['state']} · {r['test']}"
            for r in results
            if r["state"] != PASS
        }
    )
    return receipt["state"], receipt, " · ".join(reasons)


def observations(mappings, inventory, args, selected, *, execute):
    # The same assertion can support two promises. Include its other receipts
    # for comparison even if the report selects only one of the promises.
    tests = {t for r in mappings if r["id"] in selected for t in r["tests"]}
    groups = {}
    rows = []
    for row in mappings:
        wanted = row["id"] in selected
        if not wanted and tests.isdisjoint(row["tests"]):
            continue
        proposal = inventory[row["hope"]]
        try:
            inputs = fingerprint(row, proposal)
        except ValueError:
            inputs = None
        state, receipt, reason = evaluate(
            row, proposal, args, inputs, execute=execute and wanted
        )
        result = row | {
            "inputs": inputs,
            "state": state,
            "receipt": receipt,
            "reason": reason,
        }
        if wanted:
            rows.append(result)
        if not row["tests"] or state not in (PASS, "Failed"):
            continue
        for check in receipt["results"]:
            if check["state"] in (PASS, "Failed") and check["test"] in tests:
                identity = (
                    row["suite"],
                    check["test"],
                    receipt["revision"],
                    receipt["platform"],
                    encode(receipt.get("python")),
                    encode(receipt.get("artifact")),
                    encode(inputs["files"]),
                )
                groups.setdefault(identity, []).append((check["state"], result))
    for identity, group in groups.items():
        if len({state for state, _ in group}) > 1:
            ids = ", ".join(sorted(row["id"] for _, row in group))
            for _, row in group:
                row.update(
                    state=CONFLICT,
                    reason=f"Conflicting outcomes for {identity[1]} in {ids}",
                )
    return rows


def needs_review(row, previous, baseline):
    if row["state"] in {STALE, "Missing test", "Invalid reference", CONFLICT}:
        return True
    before = previous.get(row["id"], {})
    return baseline and (
        row["state"] != before.get("state")
        or changed_inputs(before, row["receipt"], row["inputs"])
    )


def dashboard(report, args):
    evidence_dir = args.evidence

    # Reproduce the selected observation, never the action which generated it.
    inspect = [sys.executable, str(Path(__file__).resolve())]
    for option in (
        "checkout",
        "evidence",
        "proposals",
        "wheel",
        "renderer_wheel",
        "studio_launcher",
        "baseline",
    ):
        path = getattr(args, option)
        if path:
            inspect.extend(["--" + option.replace("_", "-"), str(path.absolute())])
    if args.check_renders:
        inspect.append("--check-renders")
    quote = subprocess.list2cmdline if os.name == "nt" else shlex.join

    def links(row):
        receipt = row["receipt"] or {}
        results = {}
        if row["tests"] and row["inputs"] and valid_results(row, receipt):
            results = {r["test"]: r["state"] for r in receipt["results"]}
        items = []
        for name in row["source"] + row["tests"]:
            try:
                path = local(name.split("::")[0])
            except ValueError:
                link = f"{escape(name)} (unavailable)"
            else:
                link = f'<a href="{escape(path.as_uri())}">{escape(name)}</a>'
            if name in results:
                link += f" · Recorded {escape(results[name])}"
            items.append(f"<li>{link}</li>")
        return "".join(items)

    def proposal_source(proposal):
        name = escape(proposal["path"])
        if args.proposals:
            path = (args.proposals / proposal["path"]).resolve()
            if (
                path.is_relative_to(args.proposals.resolve())
                and path.is_file()
                and file_sha256(path) == proposal["sha256"]
            ):
                return f'<a href="{escape(path.as_uri())}">{name}</a>'
        return name

    def detail(row):
        receipt = row["receipt"] or {}
        evidence = (
            " · ".join(
                escape(str(receipt.get(k, "")))
                for k in ("observed", "revision", "platform")
            )
            if receipt
            else "No receipt"
        )
        if (
            isinstance(receipt.get("working_tree_changes"), list)
            and receipt["working_tree_changes"]
        ):
            evidence += "<br>Local changes · " + escape(
                ", ".join(map(str, receipt["working_tree_changes"]))
            )
        if receipt.get("artifact"):
            evidence += "<br>" + escape(encode(receipt["artifact"]))
        if nonempty(receipt.get("last_pass"), "observed", "revision"):
            last = receipt["last_pass"]
            evidence += (
                "<br>Previous pass · "
                + escape(last["observed"])
                + " · "
                + escape(last["revision"])
            )
        if receipt.get("manual"):
            manual = receipt["manual"]
            if (
                report["render_check_requested"]
                and row["suite"] == "manual"
                and row["state"] in (PASS, MANUAL, "Failed", "Skipped")
            ):
                for host, render in manual.get("renders", {}).items():
                    if host in ("native", "web") and render["state"] == PASS:
                        path = evidence_dir / render["file"]
                        if path.suffix.lower() == ".png":
                            evidence += (
                                f'<br><a href="{escape(path.absolute().as_uri())}">'
                                f"Inspect {escape(host)} capture</a> · {escape(render['actual'])}"
                            )
            evidence += "<br>" + escape(encode(manual))
        key = row["id"]
        if receipt:
            path = evidence_dir / (key + ".json")
            evidence = (
                f'<a href="{escape(path.absolute().as_uri())}">Local receipt</a> · '
                + evidence
            )
        command = escape(quote([*inspect, "--requirement", key]))
        state = escape(row["state"])
        area = escape(row["area"])
        return f"""<div class="check" id="check-{key}" data-state="{state}" data-area="{area}" data-change="{escape(row["change"])}">
<div><a href="#check-{key}"><b>{key}</b></a><br>{area} · {escape(row["suite"])}<br>{escape(row.get("category", ""))}</div>
<div><strong>{escape(row["description"])}</strong><br>{escape(row["gap"])}
<details><summary>Evidence and references</summary>
{escape(row["section"])}<ul>{links(row)}</ul><small>{evidence}</small>
<label>Inspection command<input readonly value="{command}"></label></details></div>
<div><b>{state}</b><br>{escape(row["change"])}<br>{escape(row["reason"])}</div></div>"""

    sections = []
    proposals = report["proposals"]
    for key, proposal in proposals.items():
        rows = [r for r in report["requirements"] if r["hope"] == key]
        coverage = report["coverage"][key]
        if not rows and coverage["mapped"]:
            continue
        decision = report["decisions"].get(key)
        note = (
            ""
            if not decision
            else f'<p class="risk"><b>{escape(decision["priority"])} · Design conflict</b> {escape(decision["conflict"])} {escape(decision["decision"])}</p>'
        )
        title = escape(proposal["title"])
        guide = report["guide"].get(key)
        context = (
            f"<p>{escape(guide['purpose'])}<br><b>Suggested next step</b> · {escape(guide['next'])}</p>"
            if guide
            else ""
        )
        label = f"HOPE {key}" if key.isdigit() else "Draft · 9999"
        gaps = len(coverage["unmapped_sections"])
        sections.append(f"""<section data-number="{key if key.isdigit() else "9999"}"><header><h2>{label} · {title}</h2>
{context}
{escape(proposal["type"])} · {escape(proposal["status"])} · {coverage["mapping"]} mapping · {coverage["mapped"]} mapped · {gaps} heading{"s" if gaps != 1 else ""} without mappings
<br>{sum(v for k, v in coverage["verified_by_suite"].items() if k != "manual")} automated passes · {coverage["verified_by_suite"].get("manual", 0)} manual passes before dashboard filters
<details><summary>Proposal source and sections without mappings</summary>
<code>{proposal_source(proposal)} @ {escape(proposal["revision"])}</code>
<ul>{"".join("<li>" + escape(s) + "</li>" for s in coverage["unmapped_sections"])}</ul></details>{note}</header>
{"".join(detail(r) for r in rows) or "<p>Unmapped proposal</p>"}</section>""")
    counts = " · ".join(
        f"{v} {escape(k)}" for k, v in sorted(report["summary"].items())
    )
    totals = report["inventory"]
    removed = ", ".join(map(escape, report["removed"]))
    comparison = (
        '<option value="changed">Changed checks</option><option value="regression">Regressions</option>'
        if args.baseline
        else ""
    )
    return (
        """<!doctype html><html lang=en><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>Hug · HOPE evidence</title>
<style>
body{font:16px/1.5 system-ui;margin:0 auto;max-width:72rem;padding:1rem;color:#182a35;background:#fbfcfa;overflow-wrap:anywhere}
h1,h2{letter-spacing:-.03em;line-height:1.2}h1{font-size:2.4rem}h2{font-size:1.3rem;margin-bottom:.45rem}
nav{display:flex;flex-wrap:wrap;align-items:end;gap:1rem;padding:1rem;background:#143c40;color:white;position:sticky;top:0}
label{flex:1 1 10rem;min-width:0}label:first-child{flex-grow:2}
input,select,button{box-sizing:border-box;padding:.5rem;font:inherit}
input,select{display:block;width:100%;min-width:0}button{cursor:pointer}
output{align-self:center}summary,a,.check{scroll-margin-top:8rem}
.check:target{background:#edf5f4}small{display:block;white-space:pre-wrap}
section{margin:2rem 0;border-top:2px solid #176569}header{padding-bottom:.7rem}summary,a{color:#006265;cursor:pointer}
.check{display:grid;grid-template-columns:1fr 2.7fr 1fr;gap:1rem;border-top:1px solid #ccd5d5;padding:.9rem 0}
.check[hidden]{display:none}.check>div:last-child{color:#8a440f}[data-state=Verified]>div:last-child{color:#006457}
[data-state=Failed]>div:last-child{color:#a31522}.risk{padding:.65rem 1rem;background:#fcf2de}
@media(max-width:64rem),(max-height:30rem){nav{position:static}summary,a,.check{scroll-margin-top:1rem}}
@media(max-width:680px){.check{grid-template-columns:minmax(0,1fr);gap:.5rem}.check>div:last-child{grid-row:2}}
</style><h1>Hug · HOPE evidence</h1>"""
        + f"""
<p>{totals["accepted"]} accepted proposals · {totals["drafts"]} working drafts · {totals["mapped"]} proposals with at least one mapping</p>
<p>Coverage is partial. Suggested next steps and section gaps are reading prompts. No total number of obligations is assumed.
Verification applies to each selected behavior and its recorded environment.</p>
<p>{counts}</p><p>{("Removed since baseline · " + (removed or "none")) if args.baseline else "Use --baseline to compare changes."}</p>
<nav aria-label="Filter evidence"><label>Search proposals and checks<input type=search id=q placeholder="328, title or test"></label>
<label>View<select id=view><option value="">Checks</option>{comparison}<option value="gaps">Unmapped headings</option><option value="conflict">Design conflicts</option></select></label>
<label>State<select id=s><option value="">All states</option></select></label>
<label>Area<select id=a><option value="">All areas</option></select></label>
<button type=button id=clear>Clear</button><output aria-live=polite></output></nav>
<p id=empty hidden>No matches. Try a proposal number or clear the filters.</p>"""
        + "".join(sections)
        + """
<script>
const rows=[...document.querySelectorAll('.check')],q=document.querySelector('#q'),s=document.querySelector('#s'),a=document.querySelector('#a');
for(const [select,key] of [[s,'state'],[a,'area']])for(const value of [...new Set(rows.map(r=>r.dataset[key]))].sort())select.add(new Option(value,value));
const view=document.querySelector('#view'),output=document.querySelector('output');
function filter(){
  const query=q.value.trim().toLowerCase(),mode=view.value;
  const number=query.match(/^(?:hope *)?([0-9]+)$/);
  const gaps=mode==='gaps';
  s.disabled=a.disabled=gaps;
  let shown=0,proposals=0;
  for(const section of document.querySelectorAll('section')){
    const header=section.querySelector('header'),details=header.querySelector('details');
    const matches=number?section.dataset.number===number[1]:header.textContent.toLowerCase().includes(query);
    const checks=section.querySelectorAll('.check');
    let visible=!checks.length&&matches&&!s.value&&!a.value&&!mode;
    if(gaps){
      const all=number?matches:header.querySelector('h2').textContent.toLowerCase().includes(query);
      for(const item of details.querySelectorAll('li')){
        item.hidden=!all&&(!!number||!item.textContent.toLowerCase().includes(query));
        if(!item.hidden){visible=true;shown++}
      }
      details.open=visible;
    }else if(details.dataset.filtered){
      details.open=false;
      for(const item of details.querySelectorAll('li'))item.hidden=false;
    }
    details.dataset.filtered=gaps?'yes':'';
    for(const r of checks){
      const change=r.dataset.change;
      r.hidden=gaps||(!matches&&(!!number||!r.textContent.toLowerCase().includes(query)))||
        (s.value&&s.value!==r.dataset.state)||(a.value&&a.value!==r.dataset.area)||
        (mode==='changed'&&change==='Unchanged')||(mode==='regression'&&change!=='Regression')||
        (mode==='conflict'&&!header.querySelector('.risk'));
      if(!r.hidden){visible=true;shown++}
    }
    section.hidden=!visible;
    if(visible)proposals++;
  }
  const unit=gaps?'heading':'check';
  output.textContent=shown+' '+unit+(shown===1?'':'s')+' · '+proposals+' proposal'+(proposals===1?'':'s');
  document.querySelector('#empty').hidden=!!proposals;
}
document.querySelector('#clear').onclick=()=>{q.value=s.value=a.value=view.value='';filter();q.focus()};
document.oninput=filter;filter();
</script></html>"""
    )


def main():
    global ROOT
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--manual-template",
        metavar="ID",
        help="Print a blank observation record with current input hashes",
    )
    p.add_argument("--hope", action="append")
    p.add_argument(
        "--source-commit",
        help="For --verify on a source archive, compare each mapped file to this full local commit ID",
    )
    p.add_argument(
        "--requirement",
        action="append",
        help="Select one or more stable requirement IDs",
    )
    p.add_argument(
        "--checkout",
        type=Path,
        help="Read source and tests from another trusted Hug checkout",
    )
    p.add_argument(
        "--wheel",
        type=Path,
        help="Require this exact installed Hug wheel for checks using installed Python code",
    )
    p.add_argument(
        "--studio-launcher",
        type=Path,
        help="Compare Studio compatibility checks with this installed hug-studio executable",
    )
    p.add_argument(
        "--renderer-wheel",
        type=Path,
        help="Require this renderer wheel for Flutter browser checks and desktop and browser observations",
    )
    p.add_argument(
        "--check-renders",
        action="store_true",
        help="Use Pillow to reject unreadable or single-color PNGs for successful rendered interactions",
    )
    p.add_argument("--suite", choices=(*SUITES, "manual", "review"), action="append")
    p.add_argument(
        "--verify",
        action="store_true",
        help="Run selected tests in this trusted checkout",
    )
    p.add_argument(
        "--all",
        action="store_true",
        help="Include proposal guidance with the selected checks",
    )
    p.add_argument(
        "--changed",
        action="store_true",
        help="Select stale checks or changes since --baseline before verification",
    )
    p.add_argument(
        "--regressions",
        action="store_true",
        help="Gate only on lost verification and removed baseline rows",
    )
    p.add_argument("--unverified", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument(
        "--html", type=Path, nargs="?", const=ROOT / "target/hope/index.html"
    )
    p.add_argument(
        "--proposals",
        type=Path,
        help="Compare selected canonical files with a local HOPE checkout",
    )
    p.add_argument("--baseline", type=Path, help="Previous JSON report")
    p.add_argument("--evidence", type=Path)
    args = p.parse_args()
    if args.source_commit and (
        not args.verify or not re.fullmatch(r"[0-9a-f]{40}", args.source_commit)
    ):
        p.error("--source-commit requires --verify and a full commit ID")
    if args.regressions and not args.baseline:
        p.error("--regressions requires --baseline")
    if args.checkout:
        ROOT = args.checkout.resolve(strict=True)
    if args.evidence is None:
        args.evidence = ROOT / "target/hope/receipts"
    inventory = read(DATA / "inventory.json")
    mappings = read(DATA / "requirements.json")
    previous = (
        {r["id"]: r for r in read(args.baseline)["requirements"]}
        if args.baseline
        else {}
    )
    # A report can inspect a retired mapping. Only current mappings can run.
    known_ids = {r["id"] for r in mappings}
    known_proposals = set(inventory)
    if not args.verify and not args.manual_template:
        known_ids.update(previous)
        known_proposals.update(r["hope"] for r in previous.values())
    if args.requirement and set(args.requirement) - known_ids:
        p.error("Unknown requirement")
    if args.manual_template:
        row = next(
            (
                r
                for r in mappings
                if r["id"] == args.manual_template and r["suite"] == "manual"
            ),
            None,
        )
        if row is None or args.verify:
            p.error("Choose one manual requirement without --verify")
        print(
            encode(
                {
                    "inputs": fingerprint(row, inventory[row["hope"]]),
                    "state": "Manual verification required",
                    "revision": "",
                    "observed": "",
                    "platform": "",
                    "artifact": (
                        {"wheel_sha256": "", "renderer_sha256": ""}
                        if {"native", "web"}.intersection(row.get("renders", []))
                        else {"wheel_sha256": ""}
                    ),
                    "manual": {
                        "observer": "",
                        "renders": {
                            host: {
                                "steps": "",
                                "actual": "",
                                "state": "",
                                "file": "",
                                "sha256": "",
                            }
                            for host in row.get("renders", [])
                        },
                        "steps": "",
                        "actual": "",
                        "file": "",
                        "sha256": "",
                    },
                }
            )
        )
        return 0
    if args.hope and set(args.hope) - known_proposals:
        p.error("Unknown proposal")
    decisions = (
        read(DATA / "decisions.json") if (DATA / "decisions.json").exists() else {}
    )
    if decisions.keys() - inventory.keys():
        p.error("Design decision references an unknown proposal")
    # Editorial guidance stays outside requirement fingerprints and observations.
    guide_path = DATA / "guide.json"
    guide = read(guide_path) if guide_path.exists() else {}
    if not isinstance(guide, dict):
        p.error("Expected a proposal guide keyed by proposal identity")
    for key, entry in guide.items():
        if key not in inventory or not nonempty(entry, "purpose", "next"):
            p.error(f"Invalid proposal guide entry for {key}")
    rows = []
    failed = False
    seen = set()
    selected = set()
    for row in mappings:
        key = row["id"]
        if (
            key in seen
            or not re.fullmatch(r"[a-z0-9-]+", key)
            or row["hope"] not in inventory
            or (
                not row["tests"]
                and (
                    row["suite"] not in ("manual", "review")
                    or (row["suite"] == "manual") != (row["state"] == MANUAL)
                    or (row["suite"] == "manual" and not row["source"])
                )
            )
            or (
                "renders" in row
                and (
                    row["suite"] != "manual"
                    or not isinstance(row["renders"], list)
                    or not row["renders"]
                    or len(set(row["renders"])) != len(row["renders"])
                    or set(row["renders"]) - {"native", "web", "terminal"}
                )
            )
            or (
                row["tests"]
                and (
                    row["suite"] not in SUITES
                    or not row["source"]
                    or len(set(row["tests"])) != len(row["tests"])
                )
            )
            or (
                not row["tests"]
                and row["state"]
                not in {
                    "Partial",
                    "Implemented but unverified",
                    "Missing implementation",
                    "Manual verification required",
                    "Informational",
                    "Deferred",
                    "Draft",
                }
            )
        ):
            p.error(f"Invalid mapping {key}")
        seen.add(key)
        if (
            args.requirement
            and key not in args.requirement
            or args.hope
            and row["hope"] not in args.hope
            or args.suite
            and row["suite"] not in args.suite
        ):
            continue
        selected.add(key)
    if args.verify and args.requirement and not selected:
        p.error("No selected requirement matches the proposal and suite filters")
    if args.changed:
        current = [
            row
            for row in observations(mappings, inventory, args, selected, execute=False)
            if needs_review(row, previous, args.baseline)
        ]
        selected = {r["id"] for r in current}
    if not args.changed or args.verify:
        current = observations(mappings, inventory, args, selected, execute=args.verify)
    for row in current:
        before = previous.get(row["id"], {})
        old = before.get("state")
        state = row["state"]
        if not args.baseline:
            change = ""
        elif not old:
            change = "New"
        elif old == PASS and state != PASS:
            change = "Regression"
        elif old != state:
            change = f"Was {old}"
        elif changed_inputs(before, row["receipt"], row["inputs"]):
            change = "Inputs changed"
        else:
            change = "Unchanged"
        if args.regressions and change != "Regression":
            continue
        failed |= (
            state in BAD
            or (
                args.check_renders
                and row.get("renders")
                and state in (UNAVAILABLE, STALE, "Missing evidence")
            )
            or change == "Regression"
            or bool(args.verify and row["tests"] and state != PASS)
        )
        if args.unverified and state == PASS:
            continue
        rows.append(row | {"change": change})
    removed = sorted(
        key
        for key, r in previous.items()
        if key not in seen
        and (not args.requirement or key in args.requirement)
        and (not args.hope or r["hope"] in args.hope)
        and (not args.suite or r["suite"] in args.suite)
    )
    coverage = {}
    for key, proposal in inventory.items():
        selected = [r for r in mappings if r["hope"] == key]
        sections = {r["section"] for r in selected}
        displayed = [r for r in rows if r["hope"] == key]
        coverage[key] = {
            "mapped": len(selected),
            "automated": sum(bool(r["tests"]) for r in selected),
            "selection": dict(Counter(r["state"] for r in displayed)),
            "mapping": "Partial" if selected else "Unmapped",
            "verified_by_suite": dict(
                Counter(r["suite"] for r in displayed if r["state"] == PASS)
            ),
            "unmapped_sections": [s for s in proposal["sections"] if s not in sections],
        }
    report = {
        "render_check_requested": args.check_renders,
        "removed": removed,
        "inventory": {
            "accepted": sum(v["status"] == "Accepted" for v in inventory.values()),
            "drafts": sum(v["status"] == "Draft" for v in inventory.values()),
            "mapped": len({r["hope"] for r in mappings}),
        },
        "decisions": decisions,
        "guide": guide,
        "coverage": coverage,
        "proposals": dict(
            sorted(
                inventory.items(),
                key=lambda item: int(item[0]) if item[0].isdigit() else 9999,
            )
        ),
        "requirements": rows,
        "unmapped": sorted(inventory.keys() - {row["hope"] for row in mappings}),
        "summary": dict(Counter(r["state"] for r in rows)),
        "verified_by_suite": dict(
            Counter(r["suite"] for r in rows if r["state"] == PASS)
        ),
        "environments": {
            "checkout": "Python 3.11+ and a trusted Git checkout",
            "installed": "Matching installed Hug wheel with its CLI beside the interpreter. See selected test and receipt for optional dependencies.",
            "browser": "Matching installed Hug, Python Playwright and Chromium",
            "rust": "Cargo with locked dependencies available offline",
            "flutter": "Flutter SDK and prepared fonts and packages in flutter/",
            "manual": "Named observer, exact artifact and retained attachment",
            "review": "Architectural review without automated execution",
        },
    }
    if args.html:
        args.html.parent.mkdir(parents=True, exist_ok=True)
        args.html.write_text(dashboard(report, args), encoding="utf8")
    if args.json:
        print(encode(report))
    else:
        if args.hope or args.all:
            for key, proposal in report["proposals"].items():
                if key not in guide or (args.hope and key not in args.hope):
                    continue
                if coverage[key]["mapped"] and not coverage[key]["selection"]:
                    continue
                print(key, proposal["title"], "·", proposal["status"])
                print("   ", guide[key]["purpose"])
                print("    Suggested next step ·", guide[key]["next"])
        for r in rows:
            print(r["id"], r["state"], r["change"], r["description"], r["reason"])
            if r["state"] != PASS and r["gap"]:
                print("   ", r["gap"])
        print(
            len(inventory),
            "proposals including drafts. Unmapped:",
            ", ".join(report["unmapped"]),
        )
        if removed:
            print("Removed since baseline", ", ".join(removed))
        print(report["summary"])
        print("Verified by suite", report["verified_by_suite"])
        print(
            "All mapped proposals have partial coverage. Use --html for unmapped headings."
        )
    return int(bool(removed) or failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        KeyError,
        OSError,
        TypeError,
        subprocess.CalledProcessError,
    ) as exc:
        sys.exit(f"HOPE data error: {exc}")
