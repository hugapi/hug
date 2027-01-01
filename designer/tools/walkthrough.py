"""Pack and smoke-test a private offline walkthrough from trusted local wheels."""

import argparse
import hashlib
import shutil
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_install import DESIGNER, ROOT, SUFFIX, environment, verify_editor
from check_wheel import companions, verify_payload
from test_runtime import api, request, server

START = """# Try hug studio locally

This private development build includes native programs. Use only a
trusted archive on the platform named by both wheels. This guide uses a
POSIX shell and CPython 3.12 with venv and pip. Extract the archive,
open a terminal in this folder and create a new environment.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --only-binary=:all: --find-links wheelhouse --pre hug-studio
python -m pip check
hug --protocol
cd project
hug design --web --no-open
```

Check that the protocol ends in `+protocol.28`. Open the printed address
in a browser. Keep the link private. It allows
edits to this project. Stop the editor with Ctrl+C before changing folders.
Use fictional data and loopback only. No account or remote service is needed.

This two-wheel exercise uses the web editor. In a separate installation
with desktop support, `hug design TARGET` opens the native editor and
`hug design --web TARGET` opens the browser editor. Either can run a
trusted function or page on the desktop or the web. Desktop windows
require the matching Flutter bundles. This archive omits them.

## Try it from scratch

In the empty project, choose **New function**. Open **quote.md** for the
first task. Use your usual editor to implement the calculation. Before
changing the field label, predict which file will change. Check the diff
and reopen. **Preview** never submits. **Run locally** imports the saved
code and can have real effects. Review the source before running it.

Try **board.md** separately in another empty folder. Note what works
after five minutes, then after fifteen. Use **changes.md** on a return
visit. Keep setup, prior practice, copied examples and help separate.
A short private note about anything surprising is enough.

## Explore the supplied examples

Stop the editor. From the project folder, try either command sequence.

```sh
cd ../shipping
hug design --web calculate_shipping --no-open
```

Select **Weight** and set its label to **Package weight (kg)**. Review
and save. Check the TOML, then stop the editor. To see the label without
importing the function, try `hug web --preview calculate_shipping`. Stop
the preview with Ctrl+C. On this trusted copy run `hug web calculate_shipping`
and enter 10. The default rate gives 12.5. The international rate gives 45.
Stop the server with Ctrl+C. With hug-flutter installed, `hug ui calculate_shipping`
runs the same function in a desktop window.

```sh
cd ../board
hug design --web board.py:home --no-open
```

Select **create_post**. The dashed outline marks the table it refreshes.
Check which field clears and receives focus. Submitting in the running
app creates local SQLite data. This example has no access provider.
Inspect the source and use fictional addresses. Choose **Run locally**
with **Run on** set to **Web**. Stop the app from the editor before
closing the session. To try the saved board separately, run
`hug web --no-open board.py` and open the printed address. Stop with
Ctrl+C.

## Edit a site with two pages

From the archive root with the same environment active, use these commands.

```sh
cd studio
hug design --web app.py --no-open
```

Open **welcome**. Choose **This week at the press** in the preview,
then **Edit this use**. Change the heading, review the diff and save.
Open **studio**. The same schedule still has its original heading here.
Change the visitor note on this page. Check that the home page kept
its original directions. Run locally and filter by **Screen**. Only
**Botanical posters** should remain. Both pages are public and all
class information is fictional. To try the second page directly after
stopping the editor, run `hug web --page /studio --no-open app.py` and
visit the printed address.

After the exercises, you can keep working with hug alone by removing the
editor with `python -m pip uninstall hug-studio`.
The two wheel digests are in SHA256SUMS. Keep the pair together.
"""


def build(wheels, destination):
    with tempfile.TemporaryDirectory(prefix="designer walkthrough ") as temp:
        root = Path(temp)
        folder = root / "wheelhouse"
        folder.mkdir()
        (core,) = wheels.glob("hug_dev-*.whl")
        (editor,) = wheels.glob("hug_studio-*.whl")
        for wheel in companions(core):
            shutil.copy(wheel, folder)
        core, editor = (Path(shutil.copy(p, folder)) for p in (core, editor))
        verify_payload(core)
        verify_editor(editor)
        python, _, pip = environment(root / "venv", sys.executable)
        pip(
            "install",
            "--no-index",
            "--only-binary=:all:",
            "--find-links",
            folder,
            "--pre",
            "hug-studio",
        )
        pip("check")
        hug = python.with_name("hug" + SUFFIX)
        payload = {"README.md": START.encode(), "project/": b""}
        for example, file, name in [
            ("shipping", "file.py", "calculate_shipping"),
            ("board", "board.py", "home"),
        ]:
            source = ROOT / "examples" / example / file
            project = root / example
            project.mkdir()
            data = source.read_bytes()
            (project / file).write_bytes(data)
            with server(
                project,
                hug,
                "design",
                "--web",
                f"{file}:{name}",
                "--no-open",
                python=python,
            ) as url:
                doc = api(url, "open", target=0)
                if doc["name"] != name or not doc.get("html"):
                    raise ValueError(f"Could not preview {example}.")
            if example == "shipping":
                with server(project, hug, "web", "--preview", "--no-open", name) as url:
                    html, _ = request(url)
                    request(url, body=b"", status=405)
                if "Example result" not in html or "<form" in html:
                    raise ValueError("Expected an inert shipping preview.")
            if (
                list(project.iterdir()) != [project / file]
                or (project / file).read_bytes() != data
            ):
                raise ValueError(f"Inspection changed {example}.")
            payload[f"{example}/{file}"] = data
        studio = root / "studio"
        studio.mkdir()
        sample = (DESIGNER / "examples/studio/app.py").read_bytes()
        (studio / "app.py").write_bytes(sample)
        with server(
            studio, hug, "design", "--web", "app.py", "--no-open", python=python
        ) as url:
            targets = api(url, "project")["targets"]
            for name in ("welcome", "studio"):
                (index,) = (i for i, t in enumerate(targets) if t["name"] == name)
                opened = api(url, "open", target=index)
                if (
                    opened.get("site_error")
                    or {r["route"] for r in opened.get("site_routes", [])}
                    != {"/", "/studio"}
                    or {s["name"] for s in opened.get("sections", [])}
                    != {"schedule", "visitor_note"}
                    or "Botanical posters" in opened["html"]
                ):
                    raise ValueError(
                        "Review the studio navigation, sections and inert preview."
                    )
        if (
            list(studio.iterdir()) != [studio / "app.py"]
            or (studio / "app.py").read_bytes() != sample
        ):
            raise ValueError("Inspection changed studio.")
        payload["studio/app.py"] = sample
        quote = (
            (ROOT / "research/usability/cards.md")
            .read_text("utf-8")
            .split("\n---\n")[1]
        )
        if "calculate_shipping" not in quote:
            raise ValueError("Review the shipping task.")
        payload["quote.md"] = quote.strip().encode()
        board, changes = (
            (DESIGNER / "research/trials/cards.md")
            .read_bytes()
            .split(b"## Later edits")
        )
        payload["board.md"] = board
        payload["changes.md"] = b"# Later edits" + changes
        sums = []
        for wheel in (*companions(core), core, editor):
            key = "wheelhouse/" + wheel.name
            payload[key] = wheel.read_bytes()
            sums.append(hashlib.sha256(payload[key]).hexdigest() + "  " + key + "\n")
        payload["SHA256SUMS"] = "".join(sums).encode()
        with ZipFile(destination, "x") as out:
            for name, data in payload.items():
                item = ZipInfo(name)
                item.create_system = 3
                item.external_attr = (
                    ((0o40700 << 16) | 0x10) if item.is_dir() else (0o100600 << 16)
                )
                out.writestr(item, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheels", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    build(args.wheels, args.destination)
