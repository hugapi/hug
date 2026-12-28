# Run a trusted application

The canvas uses an inert preview. **Run app** starts a separate hug
process that imports Python from disk. An import can already read files,
access the network, write data or start other programs with your user
permissions. Only do this with a project, environment and dependencies you
trust. The editor never grants permission to publish or deploy.

Open a project with `hug design .` on desktop or `hug design --web .`
in a browser. Both Flutter editors offer **Desktop** and **Browser** in
the Run dialog. Desktop opens on the machine running studio and requires
a local display.

## Try the shipping calculator

1. Use [the paired installation](../tools/README.md). Copy
   [the example](../../examples/shipping/file.py) to a disposable directory
   and read the entire file. From there, run `hug design --web calculate_shipping`.
2. Review and save any edits. Choose **Run app** → **Browser**.
   Check the file and function. Press Escape to return to editing without importing anything.
3. Choose **Run app** → **Browser** again. Select **Trust and run**.
   The editor shows an address on a different loopback port. Choose
   **Open app in browser** to navigate to it in another tab. That tab runs
   the application. It can read live data.
4. Enter `10` and submit the real form. Expect `12.5` for domestic shipping
   and `45.0` with **International** checked. Submitting calls the function.
   A different function can have persistent effects.
5. Return to hug studio and choose **Stop app**. If you left the dialog,
   choose **Running app** first. Stopping cannot undo a completed action.
   Restart the temporary form to pick up source or settings changes.

## Know what will run

| Selection | Desktop | Web |
| --- | --- | --- |
| Ordinary function | `hug ui file.py:calculate_shipping` | `hug web --no-open file.py:calculate_shipping` |
| Composed page at `/` | `hug ui app.py` | `hug web --no-open app.py` |
| Composed page at `/review` | `hug ui --page /review app.py` | `hug web --page /review --no-open app.py` |

These are independent launch commands. Studio also sends a review of
the saved target and, when available, the exact component to focus.
**Run from** on a field or action opens the containing app. Focusing a
button does not submit it. An automatic table can read on open.

### Run one placement

On a saved module canvas, select a group in either preview and open
**Run details**. Check the file, placement ID and any readers that can
run automatically. Choose **Run from block** with that ID, then review
the app launch. A linked copy has its own ID, even if it repeats the
same headings as the original. The app outlines the focused placement.
For a named column, row, grid, stack or tabs, the focused group also
exposes its label to assistive technology. Use a public label.

On an authored page, choose **Run from component** beside a section to
focus that entire placement. For example, `0.1` is the second child
of the root. If that section contains a form at `0.1.1`, choose **Run
focus** on the form to target a particular field, button or result.
A sign-in prompt takes precedence over focus.

Use **Run app** to start normally, even if a layer is still selected.
If a source or settings change invalidates the review, reload and check
the current placement before starting a new run.

### Test a protected link

Open the whole file. Choose **Review protected link** beside a fixed
link or its [shared section](sections.md). Check the destination and
provider. If the saved source changed, reload it and review again.

When both pages declare the same provider, **Design** opens the destination
without running the project. For a live test, choose **Start at** the
original page to follow the link after signing in, or choose the destination
to test it directly. With a different provider, only a separate destination
launch is available.

1. Choose **Run app** and **Desktop** or **Browser**. Check the starting
   page and provider. **Cancel** returns without importing Python.
2. Stop an existing run before choosing **Trust and run**. Sign in inside
   the new app. Studio transfers no credentials or drafts.
3. In the app, **Cancel** keeps the current form. **Leave page** discards
   entries and opens a fresh view. **Back** also checks access again and
   builds a fresh view. Keep authorization in each reader and writer.
4. Choose **Stop app**, **Close**, then **Back to link** in studio.

For a page with live peer notices, start a separate session. For example,
run `hug ui --page /review --sign-in app.py` or
`hug web --page /review --sign-in app.py`.

### Other routes

For a supported public page with a final integer path parameter, review
each ID separately. Use only public test IDs because the value appears
on the command line. Other dynamic routes remain in Python.

For a semantic website use `hug web --html app.py`. For a registered
standalone `@hug.ui` form, inspect its route, then use `hug dev app.py`
from a trusted terminal. This development server can expose other
registered routes and reload watched code. Check all registrations and
access rules first. A known CLI-only, HTTP-only or stream-only function
cannot start a temporary form through studio. A runtime binding can also
prevent launch after module code has run.

The process runs in the selected file's directory with a cleared environment,
the adjacent Python interpreter and, on Windows, the system root. Desktop
launches also receive the settings needed for a local display. Application
credentials and configuration in the parent environment are not forwarded.
This is no sandbox. Python still has your ordinary permissions and can read
configuration from disk. Use a trusted terminal if a project needs additional
environment variables or if you need its diagnostic output.

## Lifecycle and verification

The [runner](../src/run.rs) checks that the launcher's hug executable
is the installed sibling of the editor. It never searches the project or
`PATH` for an executable. The authenticated review uses a server-selected
target and a one-time approval that expires after 60 seconds. A new review
replaces the previous one, including across tabs. If [Refresh list](rescan.md)
removes that target, its approval expires even when the same file and
name later return. Changes to unrelated entries leave that approval in
place. Use **Stop app** to end an existing run. An explicit start requires
the matching target, revision, approval and trust decision. It rechecks the
source and companion, including the inspected direct sibling dependencies of
pages. For a module canvas opened with a file name, review checks direct
top-level Python imports under that file's directory. It looks up candidate
paths without listing unrelated files. Adding a previously missing candidate
also invalidates the review. The single-file check allows up to 2 MiB per
import and 8 MiB total. Open the project directory for a larger inventory.

Nested, conditional, dynamic, transitive and external imports remain outside
this check. The check does not freeze the filesystem.
A concurrent file replacement after the check can still change what runs.

Only one process can run per editor session. For a web app, the first
stdout line must be a loopback address reported within eight seconds.
Import-time prints,
failed imports and slow startup can prevent this. hug studio discards
application output and never follows the link automatically. A desktop
app opens its own window without a server address. The Stop
request identifies one run, so a stale tab cannot stop its replacement.
Closing an app tab or the editor tab does not stop the server. Use **Stop
app** or end the editor process with Ctrl+C. Normal shutdown reaps the
child. On Unix the supervisor gets an interrupt and up to three seconds
to drain before forced termination. Windows uses process-tree termination.
Abrupt shutdown and deliberately detached child processes can leave work
behind. Verify pending writes in the application before retrying.

Run the [integration checks](../tests/test_run_runtime.py) using the paired
environment from [the runtime guide](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_run_runtime.py" -v
```

The suite uses disposable trusted fixtures. It checks explicit approval,
stale input and sibling changes, command-only denial, environment isolation,
real form submission, separate page loading and reload, wrong run IDs,
invalid startup output, timeout and shutdown. The [browser suite](runtime.md#check-the-editor-in-a-browser)
checks cancellation, trust, opening a separate tab, a submitted quote and
stopping the app. These checks cannot establish that arbitrary Python is
safe to run.
