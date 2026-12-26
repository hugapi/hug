# Run a trusted application

The canvas uses an inert preview. **Run locally** starts a separate hug
process that imports Python from disk. An import can already read files,
access the network, write data or start other programs with your user
permissions. Only do this with a project, environment and dependencies you
trust. The editor never grants permission to publish or deploy.

Choose the editor separately from the app. `hug design TARGET` starts
the [desktop editor](native.md#run-a-saved-application). Use **File → Run
app** for a desktop app or **File → Run web app** for a browser app.
`hug design --web TARGET` starts the browser editor. Choose **Run locally**
and check **Run on**. The default is **Web**. Choose **Desktop** for
a native window on the computer running hug studio. Desktop windows
require Qt and a local display.

## Try the shipping calculator

1. Use [the paired installation](../tools/README.md). Copy
   [the example](../../examples/shipping/file.py) to a disposable directory
   and read the entire file. From there, run `hug design --web calculate_shipping`.
2. Review and save any edits. Choose **Run locally**, leave **Run on**
   set to **Web** and check the file and function. Press Escape
   to return to editing without importing anything.
3. Open **Run locally** again. Choose **Trust and run** to import the file.
   The editor shows an address on a different loopback port. Choose
   **Open running app** to navigate to it in another tab. That tab runs
   the application. It can read live data.
4. Enter `10` and submit the real form. Expect `12.5` for domestic shipping
   and `45.0` with **International** checked. Submitting calls the function.
   A different function can have persistent effects.
5. Return to hug studio and choose **Stop app**. If you left the dialog,
   choose **Running · Stop** first. Stopping cannot undo a completed action.
   Restart the temporary form to pick up source or settings changes.

## Know what will run

| Selection | Desktop | Web |
| --- | --- | --- |
| Ordinary function | `hug ui file.py:calculate_shipping` | `hug web --no-open file.py:calculate_shipping` |
| Composed page at `/` | `hug ui app.py` | `hug web --no-open app.py` |
| Composed page at `/review` | `hug ui --page /review app.py` | `hug web --page /review --no-open app.py` |
| Registered standalone `@hug.ui` form | Browser only | `hug dev file.py`, then visit its registered route |

With a trusted function, `hug web calculate_shipping` opens the browser.
The editor uses `--no-open` to get an address you can open yourself.
For an inert sample form, use `hug web --preview calculate_shipping`.

Use `--page` to choose a starting page. It is required when the module
has no page at `/`. Use protocol 27 or later for the web command with `--page`.
For a composed page, **Web** serves all registered pages in the module
and mounted assets. It omits standalone forms and HTTP APIs. Stop and
restart to pick up changes. In the browser editor, a page also offers
**Web with reload**. This runs `hug dev app.py`, which serves **all**
registered web routes and reloads watched code changes. Review the other
routes before starting. A standalone `@hug.ui` registration always uses
that development server to preserve its route and access checks.

hug supplies the registered surfaces it recognizes. A known CLI-only,
HTTP-only or stream-only registration cannot start a temporary form
through this workflow. An empty list of recognized registrations does
not prove that there are none. hug checks actual bindings at runtime.
An unrecognized binding can prevent startup after module code has run.

For a registered standalone form, the review shows its single verified
route. **Open running app** uses that path. If there is no unambiguous
literal route, inspect the registration and start `hug dev` from a trusted
terminal. A [read-only form](functions.md#when-the-form-declares-providers)
can still have a trusted local run. The application decides who can use
it and rechecks identity on submission. The editor does not acquire an
identity for preview or supply one to the running application.

For a page, the editor needs a concrete local address. A
[parameterized route](../../docs/routes.md) such as `/shelf/{section}`
stays read-only. Choose **View Python location** to inspect the definition.
To test it in a trusted project, start `hug dev file.py` and visit a
specific path such as `/shelf/Poetry`. The editor never substitutes the
root for a missing address. A pattern also reserves matching paths when
you add, duplicate or move a page.
When using `hug dev`, refresh the application tab after editing source
externally. A failed reload can leave the worker unavailable until the
file is corrected.
A running process alone does not establish a healthy route. Stop it before
saving grouped Python changes in hug studio.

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
pages. The check does not freeze the filesystem or inspect every dependency.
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
