# hug studio on Flutter

[HOPE 330](https://github.com/hugapi/HOPE/blob/aaab17c7d6289e2754d118e1a3bd4f5a15c10d3a/all/HOPE-330--Flutter-Application-Rendering.md)
sets the direction for apps and studio. This private preview covers Linux
desktop and web. The beta launcher supplies the renderer and a matched
installed pair. The Python project needs no Dart files or Flutter SDK.

## Try an existing untyped function

For `def greeting(name): return f"Hello {name}!"`, open
`hug design --flutter greeting` or `hug design --web --flutter greeting`.
The preview explains why the field accepts text. Review a label change
and save it to the sibling TOML file. To try the actual function in a
trusted project, run `hug ui --flutter greeting` or
`hug web --flutter greeting` and enter `007`. Expect `Hello 007!`.

## Try a blank project locally

The preview is installed in the private launcher. Use
`~/Projects/hug-beta/start status` to check for **Flutter preview**.
Run `~/Projects/hug-beta/start` for a fresh terminal in shipping. Type
`hug-offline` for the short guide. Use a new directory if blank contains files
you want to keep.

```sh
cd ../blank
hug design --flutter .
```

1. Choose **New function**, give it a name and add inputs. Use **Choices**
   for one public text option per line. For optional notes, select **str**,
   check **Optional input** and leave the default empty.
2. **Review Python** shows the entire proposed new file. Check its path
   and contents. Acknowledge the placeholder, then **Save function**.
   Replace `raise NotImplementedError` in your editor and save the Python.
3. Choose **Open form** and **Refresh from disk** if needed. Change a label,
   hint, order, title or button. **Review changes** shows the exact difference
   to the sibling `.hug.toml`. Save explicitly. Undo after a presentation
   save prepares a reversal for review. It cannot delete a new Python file.
4. Close studio. For trusted code, run `hug ui --flutter actions.py`
   or `hug web --flutter actions.py` using your file name. To try the same
   editor in a browser run `hug design --web --flutter .`. Open the private
   local link printed in the terminal. Stop servers with Ctrl+C.

For a page with saved history, use `hug design .` and **New page** (Ctrl+N).
Implement persistence and correction rules in Python. The
[fictional inspection exercise](../research/acceptance/offline-log.md)
shows the order of steps. Use fictional data and check access before
running anything. Local storage does not make an unguarded page private.

## What works here

| Command | Renderer and scope |
| --- | --- |
| `hug design --flutter .` | Independent Linux Flutter window. Local typed functions and presentation edits. |
| `hug design --web --flutter .` | Same Flutter studio with an origin-checked loopback session. |
| `hug ui --flutter app.py` | Linux Flutter app. Supported scalar forms or a supported public root page. |
| `hug web --flutter app.py` | Flutter web app using local Python. The server must stay running. |
| `hug design .` and `hug design --web .` | Established Qt and HTML editors, including page composition, tables, reactive connections, library workflows and recovery. |
| `hug ui app.py` and `hug web app.py` | Established Qt and semantic HTML applications. |

Choose the app host independently of the editor. Flutter studio has no Run
button in this build. Launch a reviewed app separately. File, project and
unambiguous local function targets are supported. Use the directory target
to create a function. Refresh after external changes. If a draft conflicts,
review the external file before discarding or reapplying edits. Use the
established editor for authored pages, providers, unsupported controls,
shared layouts or pending recovery.

The desktop client talks to the private Python adapter over child pipes.
Web uses a separate, random local address with a fragment secret, strict
origin and host checks, and bundled fonts and CanvasKit. Keep the link
private. Both connect to the same installed Rust editor. Neither bridge
offers execution. The app runtime is a separate trust decision. A preview
uses disabled shared `HugForm` widgets and synthetic inputs, so displayed
values need not match application defaults. Website and documentation
rendering remains semantic HTML.

## Rehearse with a matched build

From this directory, use the installed pair's Python for transport tests.
The build needs the cached Linux and web tools, SDK fonts and offline Pub
dependencies. It uses a temporary generated Flutter project and a fresh
output directory, with analysis and widget tests before packaging.

```sh
"$PAIR_PYTHON" -IB test_web_host.py
python3 -IB build.py --controls ../../flutter/lib/controls.dart --out "$NEW_BUNDLE"
```

After staging the pair and preview in a disposable copy of the beta
launcher, use a Python environment containing Playwright and Chromium.

```sh
python3 -IB rehearse.py "$TEST_LAUNCHER"
```

These are development checks. Phone packaging, on-device Python and
storage, platform permissions, desktop distribution, dependency licensing
and full editing and accessibility parity remain open. A narrow browser
window only exercises responsive layout.
