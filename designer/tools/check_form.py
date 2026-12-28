"""Compare a local public form with the installed Flutter Studio, without Run."""

import argparse
import json
import subprocess
from pathlib import Path

from hug_studio.launch import (
    CLI,
    EDITOR,
    Forms,
    Session,
    StudioError,
    check_tools,
    session_args,
)


def compare(core, project, opened):
    if core["version"] != 1 or project["version"] != 1:
        raise ValueError("Unknown inspection format. Check the installed pair.")
    if project["recovery"] or len(project["targets"]) != 1:
        raise ValueError("Resolve pending saves and select one local function.")
    target = project["targets"][0]
    if not core["public"] or target["removed"]:
        raise ValueError("Select a public function present in both readers.")
    if core["warnings"] or opened["warnings"]:
        raise ValueError("Resolve inspection or editor warnings before comparing.")
    for key in ("name", "line"):
        if core[key] != target[key] or core[key] != opened[key]:
            raise ValueError(f"Readers disagree on function {key}.")
    fields = core["fields"]
    if target["fields"] != [field["name"] for field in fields]:
        raise ValueError("Readers disagree on public inputs or their order.")
    # Studio deliberately omits Python default expressions from the editor.
    projected = [{k: v for k, v in field.items() if k != "default"} for field in fields]
    if projected != opened["fields"]:
        raise ValueError("Input descriptions differ. Review hug inspect --json.")
    presentation = core["presentation"]
    defaults, edits = opened["defaults"], opened["overrides"]
    if edits.keys() - {"button", "order", "fields"}:
        raise ValueError("Unsupported presentation edits. Review the companion file.")
    for key in ("button", "order"):
        if presentation[key]["value"] != edits.get(key, defaults[key]["value"]):
            raise ValueError(f"Readers disagree on {key}.")
    if presentation["fields"].keys() != defaults["fields"].keys():
        raise ValueError("Presentation fields differ.")
    if edits.get("fields", {}).keys() - defaults["fields"].keys():
        raise ValueError("Check settings for removed or renamed fields.")
    for name, field in defaults["fields"].items():
        override = edits.get("fields", {}).get(name, {})
        if override.keys() - {"label", "hint"}:
            raise ValueError(f"Unsupported presentation edits for {name}.")
        for key in ("label", "hint"):
            if presentation["fields"][name][key]["value"] != override.get(
                key, field[key]["value"]
            ):
                raise ValueError(f"Readers disagree on {name} {key}.")


def check(target):
    file, _, name = target.partition(":")
    if not name.isidentifier() or file.startswith("-") or not Path(file).is_file():
        raise ValueError("Choose a local FILE.py:NAME.")
    check_tools()
    args = session_args(target)
    core = json.loads(
        subprocess.check_output(
            [CLI, "inspect", target, "--presentation", "--json"], timeout=15
        )
    )
    with Session(EDITOR, args, native=True) as session:
        call = Forms(session).request
        project = call("project")
        opened = call("open", target=0)
        compare(core, project, opened)
    return core


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", metavar="FILE.py:NAME")
    try:
        print(json.dumps(check(parser.parse_args().target), indent=2))
    except (
        OSError,
        ValueError,
        KeyError,
        StudioError,
        subprocess.SubprocessError,
    ) as exc:
        parser.exit(1, f"Cannot confirm Studio compatibility. {exc}\n")
