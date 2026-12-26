# Inspect a Python library

Start in a scratch directory with matching protocol 28 builds of hug and
hug studio. Use a local module, an installed package in the selected Python
environment or a module from the standard library.

| Explore | Desktop | Browser |
| --- | --- | --- |
| A function | `hug design calendar.isleap` | `hug design --web calendar.isleap` |
| A module | `hug design colorsys` | `hug design --web colorsys` |
| A local library | `hug design --library legacy` | `hug design --web --library legacy` |

The ordinary project editor takes precedence when a local target also
resolves as an editable function. Use `hug design --library legacy.total`
to inspect the callable instead. To select a particular directory, pass
`--library-root DIRECTORY` at launch. Review the selected root in the
terminal before opening the editor.

Search this module by name, signature or documentation. Choose a function
to see its public inputs and defining module. For a re-export, check both
the name you selected and the implementation origin. Open a submodule to
read its contents. Use the parent action on desktop or a breadcrumb in
the browser to move back up. Refresh after another editor changes source.

Try `calendar.isleap` and inspect the evidence for an integer year.
A declared annotation, a type stub, a literal default and a suggestion
can disagree. A suggestion explains why a type might fit. It grants no
access and changes no application rules. Compiled functions such as
`math.sqrt` may have no readable signature. Without a matching stub,
studio labels the member unverified.

Browsing reads source and stubs without importing the selected package.
Studio cannot discover every dynamically generated or registered callable
this way. A library session cannot edit a dependency or select a different
search root from the browser. Review code and imports before any trusted
run. A module import alone can start work or change data.

## Try one function

Open `hug design calendar.isleap`. Choose **Run desktop form…** or
**Run web form…**. In a browser session choose **Run locally**.
Set `year` to an integer and review the origin and input types.
Starting the form imports Python. Submitting a year calls the function.
Try 2024 and 2025. Stop the app before editing. These type choices
last one run.

## Use the function in a page

Start in a disposable directory where you want to keep the application.

1. Open `hug design --web calendar.isleap`. Drag the function to
   **Add to page** or activate the button with the keyboard. The
   desktop shortcut is Ctrl+I.
2. Choose **New page**. Use `app.py`, `home`, `/` and the heading
   **Leap year**. Set the action name to `leap`, the form name to
   `check_year` and the type of `year` to `int`.
3. Choose **Review page**. Check the preview and exact Python changes.
   The import should be `from calendar import isleap`. The assignment
   `leap = hug.library.bind(isleap, year=int)` keeps the input decision
   in your application. This page has no access guard. Anyone who can
   reach the page can submit a year and see the result.
4. Acknowledge the review and save. Saving does not start the application.
   You can review and reverse the last save in this session. Undoing a
   new page removes the created file. Edits can invalidate undo.
5. Open `hug design app.py:home` to inspect the saved form. Review the
   library import before running. From a terminal, use `hug ui app.py`
   for desktop or `hug web app.py` for the browser.

To use an existing page, choose its file, name, route and insertion
position. A protected destination retains its provider. The library
function itself receives no account.

For Python source, page creation supports public, undecorated
functions with 1–32 explicit scalar input types. Keep local packages
beside the application. The import preserves a public re-export spelling
without pinning an installation path or version. Review dependencies
again when moving to another environment.

## Inspect a compiled function

On CPython with a file-backed math extension, try `hug design math.sqrt`
or `hug design --web math.sqrt`. If there is no matching stub, the
static explorer can show a name without knowing its signature.

Choose **Inspect signature** and read the origin. **Trust and inspect**
imports the selected library in a separate interpreter. Module startup
and signature discovery can execute code with your permissions. Only
approve trusted libraries. Inspection does not submit the form.

For `math.sqrt`, expect a required positional-only input named `x`.
Select `float` yourself. Review a run, submit `81` and expect `9.0`.
Alternatively, add the form to a page and review the generated binding.
Consent to inspect never authorizes a run or a save. A new review,
refresh or selection change can require fresh inspection.

Studio keeps the signature receipt in memory. Generated Python records
the import and type choices. Reopening the page does not repeat the
trusted inspection. A compiled signature is checked when running the
saved app. This flow requires an unverified file-backed extension in
the standard library or installed packages. For a built-in math module
see [the command-line workflow](../../docs/library-inspection.md).
