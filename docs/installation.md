# Install a Hug 3 wheel offline

See the [Linux alpha scope and shipping walkthrough](alpha.md) for the staged build and platform limits.

Hug 3 comes as three wheels of the same version. `hug` is the shared core and
works alone. `hug-cli` offers a function as a command. `hug-dev` is the full
toolkit with the native `hug` command, and it needs the other two. The
instructions below are for the full toolkit, `hug[dev]`, in the Hug 3
development build. Only the `hug-dev` wheel depends on your operating system,
architecture and Python interpreter. To ship a small app see
[One meaning for every interface](shared-core.md). A Hug 2 installation cannot
run these examples.

Use standard CPython for Hug's `cp311-abi3` wheels. Free-threaded CPython
needs a separately compiled extension. The free-threaded Linux build is
experimental and outside the supported installation path.

For a first run with only these three wheels, follow the
[short walkthrough](first-minutes.md). Keep a single build of each
package in the wheelhouse. Record its SHA-256 as well as `hug --build-id`.

## Choose optional packages

`pip install "hug[everything]"` and `pip install "hug[all]"` request the same
packages. Both require compatible application, Studio, tasks and GraphQL
wheels alongside the external dependencies. For the private build, use a
complete trusted wheelhouse with `--no-index --find-links=wheelhouse` and
pin `hug[everything]==3.0.0a3` or `hug[all]==3.0.0a3`. Installing a provider
does not authorize it to run. Use `hug[dev]` for the toolkit without providers.

## Use a fresh environment

For the Linux x86-64 private build, put the matched `hug`,
`hug-cli`, `hug-dev`, `hug-flutter` and optionally `hug-studio` wheels in `wheelhouse`.
The app and studio wheels include their desktop and browser clients.
You need a graphical session with GTK 3 for desktop windows. You do
not need Qt or the Flutter or Dart development tools. Run these commands
from the parent directory of the wheelhouse. Omit `studio` for apps alone.
For commands, APIs and semantic HTML only, install `hug[dev]`.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[app,studio]==3.0.0a3"
hug --version
hug --build-id
python -I -c "from importlib.metadata import version; print(version('hug'))"
```

On Windows use `py -3.12 -m venv .venv` and activate with
`.venv\Scripts\activate.bat` in Command Prompt. The native version
`3.0.0-alpha.3` and Python version `3.0.0a3` identify the same release series. The previous development line was 3.0.0a2. For a same-version replacement, use a fresh environment or force reinstall from the exact wheel and verify its bytes.
Compare `hug --build-id` to identify the installed core files and launcher.
Record each separate wheel digest for Studio, Flutter and extensions.
Start with [one ordinary function](1.-first-steps.md). Keep your Python
project outside the environment directory.

If pip reports **No matching distribution**, check the wheel version,
the location of `wheelhouse`, your Python interpreter and the wheel's
platform tag. An unpacked source archive or a `.tar.gz` alone cannot
satisfy the wheel-only command. If execution fails after installation,
check [which interpreter Hug selected](troubleshooting.md#inspection-works-but-execution-fails).

## Add just the features you use

Semantic HTML forms (`hug web --html`), CLI, JSON API and source inspection
work with `hug[dev]`. For an optional feature, put the matching
dependency wheels, including their dependencies, in the same directory.
Run the install command again with the corresponding package selection.

| Feature | Package selection | What else to prepare |
| --- | --- | --- |
| Terminal apps | `hug[dev]==3.0.0a3` | Standard Linux Python with curses and an interactive terminal. |
| Local MCP tools | `hug[mcp-sdk]==3.0.0a3` | Prepare the MCP SDK and its dependencies. See [client setup](mcp.md). |
| Flutter apps | `hug[app]==3.0.0a3` | Use the matching hug-flutter wheel for `hug ui` and `hug web`. |
| Visual authoring | `hug[studio]==3.0.0a3` | Use the matching hug-studio wheel. Include `app` to run apps from either editor. |
| Script requirement checks | `hug[scripts]==3.0.0a3` | The extra supplies packaging. Install the script's own dependencies separately, such as Pillow for the image example. |
| Authored Jinja templates | `hug[templates]==3.0.0a3` | The extra supplies Jinja2. The journal example also needs its templates and assets. |
| [Interface fixtures](fixtures.md) | `hug[app,browser]==3.0.0a3` | Use `app` for Flutter bridge checks or `browser` for Playwright. Prepare its matching browser and system libraries separately. |

The native fixture checks the desktop protocol without opening a window.
Use a running app to check keyboard navigation, visual feedback and focus.

For example, run the following from the parent of `wheelhouse` to add
template support.

```sh
python -m pip install --no-index --find-links=wheelhouse --only-binary=:all: "hug[templates]==3.0.0a3"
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
