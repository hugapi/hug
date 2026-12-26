# Install a Hug 3 wheel offline

These instructions cover the Hug 3 development build. Get a trusted Hug 3
wheel for your operating system, architecture and Python interpreter. The
wheel contains a native command and its matching Python package. A Hug 2
installation cannot run these examples.

Use standard CPython for Hug's `cp311-abi3` wheels. Free-threaded CPython
needs a separately compiled extension. The free-threaded Linux build is
experimental and outside the supported installation path.

## Use a fresh environment

For the default desktop experience, put the Hug wheel and compatible
PySide6 Essentials and shiboken6 wheels in a directory named `wheelhouse`.
For web, CLI and API use alone, put only the Hug wheel there and replace
`hug[native]` below with `hug`. Run
these commands from its parent directory. This example uses CPython 3.12
and the `3.0.0a2` build. Use your wheel's version if it differs.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[native]==3.0.0a2"
hug --version
python -I -c "from importlib.metadata import version; print(version('hug'))"
```

On Windows use `py -3.12 -m venv .venv` and activate with
`.venv\Scripts\activate.bat` in Command Prompt. The native version
`3.0.0-alpha.2` and Python version `3.0.0a2` identify the same build.
Start with [one ordinary function](1.-first-steps.md). Keep your Python
project outside the environment directory.

If pip reports **No matching distribution**, check the wheel version,
the location of `wheelhouse`, your Python interpreter and the wheel's
platform tag. An unpacked source archive or a `.tar.gz` alone cannot
satisfy the wheel-only command. If execution fails after installation,
check [which interpreter Hug selected](troubleshooting.md#inspection-works-but-execution-fails).

## Add just the features you use

The browser shipping form, CLI, JSON API, web board and source inspection
work with the base wheel. For an optional feature, put the matching
dependency wheels, including their dependencies, in the same directory.
Run the install command again with the corresponding package selection.

| Feature | Package selection | What else to prepare |
| --- | --- | --- |
| Desktop forms | `hug[native]==3.0.0a2` | PySide6 Essentials and shiboken6 for your platform. Qt needs a working desktop display. |
| Visual authoring | `hug[studio]==3.0.0a2` | Pair the hug-studio wheel with the same runtime protocol. For the default desktop editor use `hug[native,studio]` with Qt. Use `hug design --web` without Qt. |
| Script requirement checks | `hug[scripts]==3.0.0a2` | The extra supplies packaging. Install the script's own dependencies separately, such as Pillow for the image example. |
| Authored Jinja templates | `hug[templates]==3.0.0a2` | The extra supplies Jinja2. The journal example also needs its templates and assets. |
| [Keyboard fixtures](fixtures.md) | `hug[native,browser]==3.0.0a2` | Use just `native` for offscreen Qt or `browser` for Playwright. Prepare its matching browser and system libraries separately. |

On minimal Linux systems Qt needs system libraries even for offscreen
tests. If the import reports a missing libEGL.so.1 on Ubuntu, install
`libegl1`. Check `python -I -c "from PySide6 import QtWidgets"` in the
selected environment. The browser interface works without Qt.

For example, run the following from the parent of `wheelhouse` to add
template support.

```sh
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[templates]==3.0.0a2"
```

In the unpacked Hug 3 source archive, run
`hug check --runtime examples/blog/blog.py` on trusted code. This imports
the app and checks its registrations. If the renderer cannot import Jinja2,
check the templates extra in that environment. Run `hug dev examples/blog/blog.py`
to exercise the pages and templates in a browser.

Playwright's `python -m playwright install chromium` downloads the browser.
Prepare it before going offline or use an existing compatible browser
cache. The [hug studio](designer.md) is a separate installation.
Neither a browser fixture nor the editor is required to open an ordinary form.

## Read the manual offline

Run `hug docs --manual` anywhere with the wheel installed. Search for
`shipping` or open **First steps**. Stop the local preview with Ctrl+C.
Use `hug docs --manual --build manual` to keep a searchable copy.
Open `manual/index.html` directly. Some contributor exercises use files
from the source archive, which you need separately.

## Rebuild from source

In the unpacked source directory run `hug docs . --build manual` with a
fresh destination. Run `python -IB tools/check_docs.py manual`, then open
`manual/index.html` locally. The source archive supplies the guides,
examples and check script. Use the same command in your own
project to build its documentation.
