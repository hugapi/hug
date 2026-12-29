"""Flutter studio. The installed Rust editor reads and edits sources."""

import argparse
import json
import os
import re
import subprocess
import sys
import sysconfig
from contextlib import suppress
from pathlib import Path

from hug_studio import PROTOCOL_TAG
from hug_studio.panels import snapshot
from hug_studio.session import Session, StudioError

HERE = Path(__file__).resolve().parent
SCRIPTS = Path(sysconfig.get_path("scripts"))
SUFFIX = ".exe" if os.name == "nt" else ""
CLI = SCRIPTS / ("hug" + SUFFIX)
EDITOR = SCRIPTS / ("hug-studio" + SUFFIX)
PREFIX = b"hug:1 "
# Rust strictly decodes each request, validates revision/approval and owns writes.
# Only operations with a Flutter workflow are reachable through these transports.
LIBRARY = frozenset(
    [
        "library",
        "libraryinspectreview",
        "libraryinspect",
        "librarypages",
        "libraryform",
        "libraryundo",
        "libraryreview",
        "libraryrun",
        "runstatus",
        "stop",
    ]
)
PROJECT = frozenset(
    [
        "project",
        "rescan",
        "actors",
        "open",
        "status",
        "repair",
        "review",
        "preview",
        "save",
        "sketch_signature",
        "sketch_functions",
        "sketch_functions_undo",
        "stub",
        "sketch",
        "location",
        "jump",
        "runreview",
        "run",
        "runstatus",
        "stop",
        "project_tree",
        "project_search",
        "project_browser_review",
        "project_browser_start",
        "adaptive_scope",
        "adaptive_layout",
        "adaptive_refresh",
        "reference_label",
        "reference_link",
        "adaptive_undo",
        "adaptive_run_review",
        "adaptive_run",
        "create",
        "suggest",
        "manage",
        "image_preview",
        "website",
        "websiteundo",
        "page_style",
        "page_style_undo",
        "layout",
        "reverse",
        "history",
        "examplepreview",
        "examplechange",
        "exampleundo",
        "exampletest",
        "interfacetest",
    ]
)
RESTRICTED = {
    "run",
    "libraryrun",
    "adaptive_run",
    "libraryinspect",
    "project_browser_start",
}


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


def _preview_default(field):
    # Always strip raw defaults. Core has already redacted sensitive names
    # and computed values. Only carry public checkbox states and numeric
    # display text to Flutter, preserving integers beyond JS precision.
    value = field.pop("default", None)
    if (
        field.get("required") is not False
        or field.get("reference")
        or not isinstance(value, str)
    ):
        return
    control = field["control"].removeprefix("nullable_")
    if control == "checkbox" and value in ("True", "False"):
        field["preview_default"] = value == "True"
    elif control in ("number", "integer") and re.fullmatch(
        r"-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value
    ):
        field["preview_default"] = value


class Forms:
    """One session for both hosts. Never evaluate project Python on open."""

    def __init__(self, session, *, directory=False, library=False):
        self.directory = directory
        self.library = library
        self.session = session
        self.opened = set()
        self.repairs = {}
        self.preview = None
        self.pending = False
        self.initial_tree = directory
        self.operations = (
            LIBRARY | {"project"} if library else PROJECT | {"extensionpanels"}
        )

    def request(self, op, **payload):
        if not isinstance(op, str) or op not in self.operations:
            raise StudioError("This operation is unavailable in this workspace.")
        if op == "extensionpanels":
            if payload:
                raise StudioError("Panel requests take no arguments.")
            return json.loads(snapshot())
        if self.library and op == "project":
            return {"library": True, "targets": []}
        if self.preview and op in (
            "website",
            "websiteundo",
            "page_style",
            "page_style_undo",
            "open",
            "rescan",
            "actors",
        ):
            self.preview.closed.set()
            self.preview = None
        if op in ("project", "rescan", "actors"):
            if op == "project" and self.initial_tree and not payload:
                self.initial_tree = False
                tree = self.session.request("project_tree", module="")
                if tree.get("deferred"):
                    return {**tree, "targets": [], "can_create": False}
            result = self.session.request(op, **payload)
            self.pending = bool(result.get("recovery"))
            if self.pending or op != "project":
                self.opened.clear()
                self.repairs.clear()
            return {
                **result,
                "can_create": self.directory and not self.pending,
                "targets": [
                    {**item, "target": i}
                    for i, item in enumerate(result["targets"])
                    if not item.get("removed")
                ],
            }
        if self.pending and op not in ("stop", "runstatus"):
            raise StudioError("Review the interrupted save and refresh the project.")
        if (
            op in ("project_browser_start", "project_browser_review")
            and not self.directory
        ):
            raise StudioError("Open a project directory to browse packages.")
        if op in RESTRICTED and (
            payload.get("trust") is not True or not payload.get("approval")
        ):
            raise StudioError("Review this action and confirm trust first.")
        if op in (
            "libraryreview",
            "adaptive_run_review",
            "project_browser_review",
            "runreview",
        ):
            surface = payload.get("surface")
            if surface == "terminal" and op == "runreview":
                # Rust checks the fixed route, provider and module revision.
                if (
                    payload.get("focus_node") is not None
                    or payload.get("page_param") is not None
                ):
                    raise StudioError("Choose a fixed public page for Terminal.")
            elif surface not in ("flutter_web", "flutter_native"):
                raise StudioError("Select a supported application surface.")
        if op == "sketch":
            if not self.directory:
                raise StudioError("Open a project folder to create an application.")
            if payload.get("mode") == "save":
                if payload.get("acknowledged") is not True or not payload.get("digest"):
                    raise StudioError("Review the Python and layout before saving.")
            elif (
                payload.get("mode") not in ("preview", "review")
                or "digest" in payload
                or "acknowledged" in payload
            ):
                raise StudioError("Preview or review the draft before saving.")
            # Rust accepts a typed design only and rechecks every destination
            # and dependency. A generated ID does not open a form for access.
            return self.session.request(op, **payload)
        if op in ("sketch_functions", "sketch_functions_undo"):
            if not self.directory:
                raise StudioError("Create functions from a project directory.")
            saving = "digest" in payload
            if op == "sketch_functions" and payload.get("mode") != (
                "save" if saving else "review"
            ):
                raise StudioError("Review all functions before saving.")
            if saving and (
                payload.get("acknowledged") is not True or not payload["digest"]
            ):
                raise StudioError("Review and confirm the exact Python change.")
            return self.session.request(op, **payload)
        if op == "sketch_signature":
            if not self.directory or payload.keys() != {"signature"}:
                raise StudioError("Sketch inputs from a project directory.")
            return self.session.request(op, **payload)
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
        if op not in (
            "open",
            "repair",
            "image_preview",
            "website",
            "websiteundo",
            "page_style",
            "page_style_undo",
            "preview",
            "review",
            "save",
            "status",
            "location",
            "jump",
            "runreview",
            "run",
        ):
            return self.session.request(op, **payload)
        target = payload.get("target")
        if type(target) is not int:
            raise StudioError("Open the form again before editing it.")
        if op == "repair":
            # Flutter only offers explicit remaps. Rust owns candidate membership,
            # collisions, revision checks and the reviewed write.
            plan = payload.get("plan")
            fields = plan.get("fields") if isinstance(plan, dict) else None
            if (
                target not in self.repairs
                or self.repairs[target] != payload.get("revision")
                or not isinstance(fields, dict)
                or not fields
                or not all(isinstance(name, str) for name in fields.values())
                or plan.get("order") not in (None, "reset", "remap")
            ):
                raise StudioError(
                    "Open the repair and choose a replacement for each input."
                )
        elif op == "status" and target in self.repairs:
            return self.session.request(op, **payload)
        elif op != "open" and target not in self.opened:
            raise StudioError("Open the form again before editing it.")
        if op == "open":
            self.opened.discard(target)
            self.repairs.pop(target, None)
        if op in ("website", "websiteundo"):
            saving = payload.get("mode") == "save" or "digest" in payload
            if saving and (
                not payload.get("digest") or payload.get("acknowledged") is not True
            ):
                raise StudioError("Review the HTML settings before saving.")
        result = self.session.request(op, **payload)
        if op == "website" and payload.get("mode") == "preview":
            if __package__:
                from .website import Preview
            else:
                # The native launch also runs with -I from a release bundle.
                if str(HERE) not in sys.path:
                    sys.path.insert(0, str(HERE))
                from website import Preview
            self.preview = Preview(result.get("website_document"))
            return {"url": self.preview.url, "website": result["website"]}
        if op == "repair" and payload.get("mode") == "review":
            return {"diff": result["diff"], "digest": result["digest"]}
        if op in ("open", "save", "repair"):
            self.repairs.pop(target, None)
            if result.get("source_only"):
                raise StudioError(result["source_only"])
            if result.get("page") is not None:
                if result.get("asset_prefixes"):
                    result["local_png_preview"] = os.name == "posix"
                self.opened.add(target)
                return result
            if repair := result.get("repair"):
                stale = repair["stale"]
                if (
                    not stale
                    or any(name in repair["fields"] for name in stale)
                    or len(repair["candidates"]) < len(stale)
                ):
                    raise StudioError(
                        "Compare the saved settings with the Python signature. "
                        "This repair needs a text editor."
                    )
                self.repairs[target] = result["revision"]
                return result
            if result.get("surfaces") or "defaults" not in result:
                raise StudioError("This registration has no editable standalone form.")
            if result.get("warnings") or any(
                (field.get("control") or "").removeprefix("nullable_")
                not in (
                    "text",
                    "email",
                    "date",
                    "time",
                    "datetime-local",
                    "number",
                    "integer",
                    "checkbox",
                    "select",
                    "repeatable_text",
                    "repeatable_record",
                    "textarea",
                )
                or any(
                    not part or part.startswith("_")
                    for part in field["name"].split(".")
                )
                for field in result["fields"]
            ):
                raise StudioError(
                    "This editor supports scalar inputs, text choices, string lists and supported records. "
                    "Check the source for uploads or unresolved controls."
                )
            for field in result["fields"]:
                _preview_default(field)
                if field["control"].removeprefix("nullable_") == "repeatable_text":
                    from hug import rendering

                    field["max_items"] = rendering.MAX_ITEMS
                if "." in field["name"]:
                    field["record_label"] = " · ".join(
                        part.replace("_", " ").title()
                        for part in field["name"].split(".")
                    )
            self.opened.add(target)
        return result


def native(forms, *, publication=False):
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
        [application, "publication"] if publication else [application],
        cwd=HERE,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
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
                try:
                    child.stdin.write(
                        json.dumps(reply, ensure_ascii=False).encode() + b"\n"
                    )
                    child.stdin.flush()
                except BrokenPipeError:
                    # A window can close while Stop or Save is in flight.
                    # Preserve the client exit status and never replay a request.
                    with suppress(BrokenPipeError):
                        child.stdin.close()
                    return child.wait()
            return child.wait()
        finally:
            if child.poll() is None:
                child.terminate()


def run(arguments, *, web, no_open=False):
    """Use the CLI-selected target without re-resolving a module or file."""
    if no_open and not web:
        raise StudioError("--no-open requires --web.")
    check_tools()
    if arguments[-4:] != ["--hug", str(CLI), "--hug-protocol", PROTOCOL_TAG]:
        raise StudioError("Reinstall matching hug and hug studio packages.")
    with Session(EDITOR, arguments, native=True) as session:
        forms = Forms(
            session,
            directory=arguments[:1] == ["--project"],
            library=arguments[2:3] == ["--library"],
        )
        if web:
            if __package__:
                from .web_host import serve
            else:
                sys.path.insert(0, str(HERE))
                from web_host import serve
            serve(HERE / "web", forms, no_open)
            return 0
        return native(forms)


def main():
    if not sys.flags.isolated:
        sys.exit("Use hug design.")
    parser = argparse.ArgumentParser(prog="hug design", allow_abbrev=False)
    parser.add_argument("--web", action="store_true")
    parser.add_argument("--no-open", action="store_true")
    parser.add_argument("target", nargs="?", default=".")
    args = parser.parse_args()
    try:
        check_tools()
        return run(session_args(args.target), web=args.web, no_open=args.no_open)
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
