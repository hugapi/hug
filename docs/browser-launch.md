# Open a local page

For `hug ui --web` and `hug design --web`, Hug prints a loopback address such as `http://127.0.0.1:54321/` before
asking the desktop to open it. The port changes between runs. If a tab
doesn't appear, leave the command running and paste the **printed
address** into a browser on the same machine. Press Ctrl+C in the
terminal to stop the server.

## Choose your own browser

Pass `--no-open` to skip the automatic launch. From a project with a
`calculate_shipping` function, try one command at a time.

```sh
hug ui --preview --no-open calculate_shipping
hug ui --no-open calculate_shipping
hug docs . --no-open
```

The first shows sample input without loading the application. The second
imports your Python code and serves the live form. The third serves
project documentation. Skipping browser launch leaves these behaviors
unchanged.

## How the desktop is selected

Hug passes one loopback URL directly to a system helper. It never builds
a shell command from a project name. The helper starts in its own
directory with a fixed search path and a limited set of desktop session
variables. Project settings such as `BROWSER`, `PYTHONPATH` and
`HUG_PYTHON` are excluded from the helper's environment.

| System | Helper |
| --- | --- |
| Windows | `explorer.exe` in the absolute local directory identified by `SystemRoot` |
| macOS | `/usr/bin/open` |
| Linux and other Unix desktops | `/usr/bin/xdg-open`, then `/run/current-system/sw/bin/xdg-open` on NixOS if the first path is unavailable |

A helper in the project, a virtual environment or a custom location such
as `/app/bin` is outside this search. On a minimal installation or in a
container without a supported desktop helper, use the printed address.
The operating system's browser preferences still apply.
