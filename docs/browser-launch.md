# Open a local page

For `hug web` and `hug design --web`, Hug prints a loopback address such as `http://127.0.0.1:54321/` before
asking the desktop to open it. The port changes between runs. If a tab
doesn't appear, leave the command running and paste the **printed
address** into a browser on the same machine. Press Ctrl+C in the
terminal to stop the server.

For a live Flutter app, copy the **entire** link, including the secret
after `#`. The address bar clears that secret during startup. Keep the
terminal private. Browser history or clipboard tools can retain the
original link. A signed-in app still requires its member credential.

## If the application doesn't open

- **The local app is still running.** The browser helper failed. Open
  the printed link on this computer. The existing process still serves it.
- **Cannot listen on a local browser port.** No link was issued. Check
  whether the environment permits listening on `127.0.0.1`. Automatic
  opening and `--no-open` both need a loopback listener.
- **Cannot launch the desktop client.** Check the matching `hug-flutter`
  installation and whether executable files can run from that environment.
  If the client closed before connecting, check desktop session access
  and the installed Flutter desktop libraries.

The Python module can already have run import-time code by this point.
If a window closes after a save, check the stored outcome before taking
any further action.

## Choose your own browser

Pass `--no-open` to skip the automatic launch. From a project with a
`calculate_shipping` function, try one command at a time.

```sh
hug web --preview --no-open calculate_shipping
hug web --no-open calculate_shipping
hug docs . --no-open
```

The first shows sample input without loading the application. The second
imports your Python code and serves the live form. The third serves
project documentation. Skipping browser launch leaves these behaviors
unchanged.

## How the desktop is selected

Hug passes one loopback URL directly to a system helper. It never builds
a shell command from a project name. The helper starts outside the project
with a fixed search path and a limited set of desktop session
variables. Project settings such as `BROWSER`, `PYTHONPATH` and
`HUG_PYTHON` are excluded from the helper's environment.

For live Flutter apps on Linux, the opener is `/usr/bin/xdg-open`.
The opener and desktop renderer inherit selected display, accessibility
and locale settings. The Python application keeps its own environment,
including any configured member codes. The following table covers the
separate launcher for HTML previews and documentation.

| System | Helper |
| --- | --- |
| Windows | `explorer.exe` in the absolute local directory identified by `SystemRoot` |
| macOS | `/usr/bin/open` |
| Linux and other Unix desktops | `/usr/bin/xdg-open`, then `/run/current-system/sw/bin/xdg-open` on NixOS if the first path is unavailable |

A helper in the project, a virtual environment or a custom location such
as `/app/bin` is outside this search. On a minimal installation or in a
container without a supported desktop helper, use the printed address.
The operating system's browser preferences still apply.
