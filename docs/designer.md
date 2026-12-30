# Open a form in hug studio

`hug design` launches hug studio, an optional visual editor for Hug 3.
It opens a native window by default. Install `hug[app,studio]` with
matching local wheels for the desktop editor. Use `hug design --web`
with `hug[studio]` to edit in a browser.
You can always [edit and preview a form by hand](presentation.md).

From `examples/shipping`, open the function picker for one file, choose a
public function directly or browse the current project.

```sh
hug design file.py
hug design calculate_shipping
hug design --web --no-open file.py:calculate_shipping
hug design .
```

An explicit `.py` path opens the picker for that file alone. Hug leaves
the function choice to the editor, even when the source has a single
public function. For both `file.py` and `file.py:function`, choose a regular
file under the current directory. Avoid symlinks and `..` components.

Omitting the target also opens the current project. Add `--no-open` for the web editor
with a printed URL instead of an automatic browser launch. For a function, Hug reads source
without importing the app. If several files define the name, select one of
the printed `file.py:function` targets. The same export rules as `hug list`
apply, including private names and `__all__`.

## Keep a field label after renaming an argument

With the [paired Studio build](studio-compatibility.md), open the form
**before** editing its Python signature. For example, open
`hug design rates.py:calculate_shipping` while the function still has a
`weight` argument. Save a label for that input. Keep the editor open.

1. Rename `weight` to `mass` in the signature and body of `rates.py`.
   Leave the saved form settings alone.
2. Choose **Refresh from disk**. Under **Repair renamed inputs**, select
   `mass` as the replacement for `weight`. Confirm every mapping, even
   when the editor offers a single choice.
3. If the form has a saved order, keep the remapped order or use Python
   order. Adding extra parameters requires Python order.
4. Choose **Review changes** and check the field name, label and order.
   Undo or cancel a mistaken choice before saving. Choose **Save changes**
   and reopen the form to check the result.

The editor changes the form settings. Update callers, example inputs and
[page bindings](repair.md) separately. If the files change after review,
inspect the new files before reviewing again. Use a backup or version
control to undo a saved repair.

**Already closed the editor?** A fresh session cannot verify which old
names belonged to public inputs. Keep a copy of your current files.
In a separate working copy, open the last known good Python file with
the matching original settings. Replace just the Python file with the
renamed version and follow the steps above. Compare the settings diff
before applying it to your project. If the earlier source is unavailable,
check the field and its order entry against the current signature by hand.

## If hug studio is missing

Choose a trusted environment with the Hug 3 editor installed. Hug checks
`HUG_PYTHON` first, then an active virtual environment, then Python beside
the Hug executable. The editor must provide a runnable `hug_studio`
module in that environment. A file in your project or a `PYTHONPATH` entry
does not install the module. Hug installs nothing automatically.

If you have matching local development wheels, install both into the
same virtual environment. Put only the matching wheels and their
dependencies in `wheelhouse`. The `studio` extra requests the separate
`hug-studio` distribution. The base install does not pull in the editor.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse "hug[studio]==3.0.0a3"
hug design --web --no-open .
```

You can continue without the editor. Read the inferred settings and see
an inert form filled with example values.

```sh
hug inspect calculate_shipping --presentation
hug web --preview calculate_shipping
```

## If the installed versions disagree

Two builds can have the same development version and use different
protocols. Run `hug --protocol` to see the exact tag required by your
command. Check `HUG_PYTHON` and reinstall matching wheels together in
the selected environment. Use the filenames from your own wheelhouse.

```sh
python -m pip install --no-index --only-binary=:all: --find-links=wheelhouse --force-reinstall "hug[studio]==3.0.0a3"
```

A matching tag checks interface compatibility. It cannot authenticate a
wheel or prove two builds used identical source. Install trusted wheels.

## Save several files together

Stop the running app before saving or recovering a group of files.
Wait for shutdown, review the completed changes, then start the trusted
app again. Editors that manage a worker must also follow this sequence
for grouped undo and redo. If shutdown fails, resolve it before writing.

As an extra precaution, `hug dev app.py` checks beside `app.py` for a
directory named `.guibuilder-<32 hexadecimal digits>.recovery` or a regular
file named `.guibuilder-<32 hexadecimal digits>.tmp` before starting a
worker, including on reload. On Unix it checks again before
the worker accepts requests. While a save is pending, wait for it to
finish. If the save was interrupted, stop Hug and review the affected
files with hug studio's recovery instructions. Keep the recovery data
until you have verified your changes. Hug never reads its contents or
replays a save.

The check takes no lock. A save can begin during Python import, and an
already running handler can still read files directly. Stopping the app
first closes those gaps. Other tools and commands can still import code.

## Launcher contract for editor developers

Hug starts the selected interpreter in isolated mode. It checks the
installed Python adapter and native extension against the CLI tag before
importing the editor. The editor package must advertise
`PROTOCOL_HANDOFF = 1` to accept the tag. Its native executable must
match the supplied tag against `hug_core::PROTOCOL_TAG` before opening
a project. A missing editor still leaves the base wheel usable.

Hug hands off the
absolute path to this Hug executable so the editor can use the same
inspection and preview commands. The current working directory stays
unchanged. The three launch modes use these argument lists.

```text
--source /project/file.py --hug /env/bin/hug --hug-protocol TAG --native
--source /project/file.py --function calculate_shipping --hug /env/bin/hug --hug-protocol TAG --native
--project /project --hug /env/bin/hug --hug-protocol TAG --native
```

With `--source` alone, discover public functions only in that file. Recheck
the selected path and its contents in the editor before reading or saving.
Protocol 26 always identifies the renderer. Browser launches replace
`--native` with `--web` and append `--no-open` when requested. Hug passes each argument
directly, including paths with spaces, and returns the editor's exit code.
The launcher never writes project files. The editor runs with your local
permissions. Review its changes before saving.

## Label existing interfaces in a function picker

Read `hug_source::Symbol::authored_surfaces` before offering a form
preview. For example, `submit` in `examples/expenses/expenses.py` has
`["cli"]`. Label it as a command and describe a generated form as a
possible new interface. Its arguments alone cannot tell you that the
application already has a form.

`hug inspect TARGET --json` includes `authored_surfaces` when Hug
recognizes direct declarations after `import hug`. These include
`@hug.cli()` and a standalone `hug.cli()(submit)` referring to an earlier
definition. Values are unique in source order and limited to `cli`,
`ui`, `get`, `post`, `stream` and `page`. Aliased imports, indirect
calls and conditional registration can go undetected. An absent field
means unknown. These hints establish neither runtime access nor permission
to call the function.

## Preview a draft in Rust

Enable the `preview` feature of `hug-render` in the editor build. Resolve
a public `hug_source::Symbol` from the same revision. Pass the full UTF-8
companion text to `hug_render::preview::candidate(&symbol, text)`.
The result validates the selected target. Unrelated targets retain
their settings. Use empty text for the inferred presentation. Pass the
result to `hug_render::preview::render(&symbol, &presentation)` to obtain
synthetic HTML. Neither call loads the project or writes files. Serve
the output in an inert preview with form submission and scripts disabled.
Validate again after any source change. Keep the editable draft separate
from the last saved file until the developer reviews and saves it.

## Inspect an authored page without running Python

Use `hug_source::pages(path)` for a saved file or
`hug_source::pages_from_text(path, text)` for an unsaved draft. Pass a
selected layout to `hug_render::preview::page(&layout)`. The preview
shows public labels and table columns without fetching records or
running actions. A separate footer identifies the preview. The live
application has no framework banner.

For the [board](2.-message-board.md), follow `composer.success` from the
table to the form named `composer`. Its read-only `clear_on_success` and
`focus_on_success` properties both say `text`. The user keeps their email
after posting. Multiple clear targets display in source order, separated
by a comma and space. The inspector leaves a control opaque if a target
is unknown or private.

The spans describe UTF-8 byte ranges in that exact source revision.
A named control has separate spans for its definition and reference.
Treat opaque code as a boundary. For presentation changes keep behavior, bindings and access
rules read-only. For an explicitly selected layout, show the exact
Python diff, require an explicit save and reject concurrent changes.
Reparse after every change. Ordinary function settings belong in TOML.

[Application authoring](application-authoring.md) uses separate, explicit
operations to create pages and change behavior. Keep a preview inert even
when the editor can propose changes to the underlying Python.
