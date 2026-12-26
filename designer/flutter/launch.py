"""Opt-in Flutter studio. The installed Rust editor reads and edits sources."""

import argparse
import json
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

from hug_studio import PROTOCOL_TAG
from hug_studio.session import Session, StudioError

HERE = Path(__file__).resolve().parent
SCRIPTS = Path(sysconfig.get_path("scripts"))
CLI = SCRIPTS / "hug"
EDITOR = SCRIPTS / "hug-studio"
PREFIX = b"hug:1 "
ALLOWED = {"project", "open", "rescan", "preview", "review", "save", "status", "stub"}


def check_tools():
    error = "Use the same verified beta environment for hug and hug studio."
    for tool in (CLI, EDITOR):
        try:
            tag = subprocess.check_output(
                [tool, "--protocol"],
                timeout=5,
                stdin=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=HERE,
            )
        except (OSError, subprocess.SubprocessError):
            raise StudioError(error) from None
        if tag.strip() != PROTOCOL_TAG.encode("ascii"):
            raise StudioError(error)


def session_args(target):
    root = Path.cwd()
    tail = ["--hug", str(CLI), "--hug-protocol", PROTOCOL_TAG]
    if target.isidentifier() and not (root / target).is_dir():
        with Session(EDITOR, ["--project", str(root), *tail], native=True) as scan:
            project = scan.request("project")
            if project.get("recovery"):
                raise StudioError("Resolve the pending save in hug design . first.")
            matches = [
                t
                for t in project["targets"]
                if not t.get("removed") and t["name"] == target
            ]
        if len(matches) != 1:
            raise StudioError(
                "Choose one local function with FILE.py:NAME or browse with hug design --flutter ."
            )
        target = matches[0]["file"] + ":" + target
    raw, separator, name = target.partition(":")
    path = Path(os.path.abspath(raw))
    if not raw or path.resolve() != path:
        raise StudioError(
            "Use a local source file or directory without symbolic links."
        )
    if path.is_dir() and not separator:
        return ["--project", str(path), *tail]
    if (
        not path.is_file()
        or path.suffix != ".py"
        or (separator and not name.isidentifier())
    ):
        raise StudioError(
            "Choose a project directory, FILE.py, FILE.py:NAME or an unambiguous local function."
        )
    return ["--source", str(path), *(["--function", name] if separator else []), *tail]


class Forms:
    """Allow only presentation changes and explicit placeholder creation. No runtime actions."""

    def __init__(self, session, *, directory=False):
        self.directory = directory
        self.session = session
        self.opened = set()

    def request(self, op, **payload):
        if not isinstance(op, str) or op not in ALLOWED:
            raise StudioError("This operation is unavailable in the Flutter preview.")
        if op in ("project", "rescan"):
            result = self.session.request(op, **payload)
            if result.get("recovery"):
                self.opened.clear()
                raise StudioError(
                    "Resolve the pending save with hug design . before editing."
                )
            if op == "rescan":
                self.opened.clear()
            return {
                "can_create": self.directory,
                "targets": [
                    {
                        "target": i,
                        "name": item["name"],
                        "file": item["file"],
                        "surfaces": item["surfaces"],
                    }
                    for i, item in enumerate(result["targets"])
                    if not item.get("removed")
                ],
            }
        if op == "stub":
            keys = {"mode", "signature"}
            if payload.get("mode") == "save":
                keys.update(("digest", "acknowledged"))
                if payload.get("acknowledged") is not True or not payload.get("digest"):
                    raise StudioError(
                        "Review the exact Python before creating a function."
                    )
            elif payload.get("mode") != "review":
                raise StudioError("Review the new function before saving.")
            if not self.directory or payload.keys() != keys:
                raise StudioError("Create a single function from a project directory.")
            result = self.session.request(op, **payload)
            return {
                key: result[key]
                for key in ("target", "body_line", "review", "source", "diff", "digest")
                if key in result
            }
        target = payload.get("target")
        if type(target) is not int or (op != "open" and target not in self.opened):
            raise StudioError("Open the form again before editing it.")
        if op == "open":
            self.opened.discard(target)
        result = self.session.request(op, **payload)
        if op in ("open", "save"):
            if result.get("source_only"):
                raise StudioError(result["source_only"])
            if (
                result.get("repair")
                or result.get("surfaces")
                or "defaults" not in result
            ):
                raise StudioError(
                    "Open this target with hug design for authored pages, registrations or repairs."
                )
            if (
                result.get("warnings")
                or result.get("preview_rows")
                or any(
                    (field.get("control") or "").removeprefix("nullable_")
                    not in ("text", "email", "number", "integer", "checkbox", "select")
                    or "." in field["name"]
                    or field["name"].startswith("_")
                    or result["overrides"]
                    .get("fields", {})
                    .get(field["name"], {})
                    .get("rows")
                    is not None
                    for field in result["fields"]
                )
            ):
                raise StudioError(
                    "This Flutter preview supports ordinary scalar inputs and text choices. "
                    "Use hug design . for other controls or source diagnostics."
                )
            self.opened.add(target)
            result["fields"] = [
                {
                    key: field[key]
                    for key in (
                        "control",
                        "name",
                        "required",
                        "type",
                        "choices",
                        "reason",
                    )
                }
                for field in result["fields"]
            ]
            return {
                key: result[key]
                for key in (
                    "revision",
                    "settings",
                    "name",
                    "fields",
                    "defaults",
                    "overrides",
                    "preview_choices",
                    "description",
                    "warnings",
                )
                if key in result
            }
        if op == "status":
            return {"revision": result["revision"]}
        return result


def native(forms):
    application = HERE / "linux" / "hug_studio_flutter"
    if not application.is_file():
        raise StudioError("This preview bundle has no native Flutter build.")
    if not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        raise StudioError(
            "Start Flutter studio in a desktop session or explicitly use --web."
        )
    # The client owns no listener. Only this private child can send framed
    # messages, and the installed editor rechecks every write.
    with subprocess.Popen(
        [application], cwd=HERE, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as child:
        try:
            for line in child.stdout:
                if not line.startswith(PREFIX):
                    continue
                try:
                    request = json.loads(line[len(PREFIX) :])
                    if not isinstance(request, dict) or "op" not in request:
                        raise StudioError("Invalid editor request.")
                    reply = {"ok": True, "result": forms.request(**request)}
                except StudioError as exc:
                    reply = {"ok": False, "error": str(exc)}
                except (TypeError, ValueError):
                    reply = {"ok": False, "error": "Invalid editor request."}
                child.stdin.write(
                    json.dumps(reply, ensure_ascii=False).encode() + b"\n"
                )
                child.stdin.flush()
            return child.wait()
        finally:
            if child.poll() is None:
                child.terminate()


def main():
    if not sys.flags.isolated:
        sys.exit("Use the private beta launcher with hug design --flutter.")
    parser = argparse.ArgumentParser(prog="hug design --flutter", allow_abbrev=False)
    parser.add_argument("--web", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("target", nargs="?", default=".")
    args = parser.parse_args()
    if args.no_open and not args.web:
        parser.error("--no-open requires --web.")
    try:
        check_tools()
        arguments = session_args(args.target)
        with Session(EDITOR, arguments, native=True) as session:
            forms = Forms(session, directory=arguments[0] == "--project")
            forms.request("project")
            if args.web:
                # Only the trusted bundle may supply the loopback host.
                sys.path.insert(0, str(HERE))
                from web_host import serve

                serve(HERE / "web", forms, args.no_open)
                return 0
            return native(forms)
    except KeyboardInterrupt:
        return 130
    except StudioError as exc:
        parser.error(str(exc))
    except (OSError, RuntimeError):
        parser.error(
            "Could not open the local Flutter editor. Check the bundle and project permissions."
        )


if __name__ == "__main__":
    sys.exit(main())
