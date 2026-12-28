# Change the shipping form without editing Python

A temporary `hug ui` or `hug web` form can read display settings from a sibling TOML
file. This is a hand-edited experiment for [HOPE 313](https://github.com/hugapi/HOPE/blob/cc083ea9261392509ebd44629d0233ca5b509c37/all/HOPE-313--Visual-Interface-Authoring.md).
The format may change.

From `examples/shipping`, run `hug inspect calculate_shipping` to see the
inferred input names and types. Create `file.hug.toml` beside `file.py`.

```toml
[calculate_shipping]
button = "Get quote"
order = ["international", "weight"]

[calculate_shipping.fields.weight]
label = "Weight (kg)"
hint = "Include packaging."
```

## Preview without running Python

```sh
hug inspect calculate_shipping --presentation
hug web --preview calculate_shipping
```

Inspection shows whether each setting comes from the source filename's
TOML companion or Hug's defaults. Add `--json` for structured output.
Preview fills the controls with editable examples. For a public string
`Literal` menu it can select a matching default written as a single string
literal. For example, `target: Literal["comma", "tab"] = "tab"` opens with
`tab` selected. Hug compares the decoded value with the public choices
without calling Python or looking up a variable. A sample selection alone
does not establish a computed default. Check real defaults on trusted code
with a live form. Other controls still use examples, such as an unchecked
checkbox even when the Python default is `True`.
The button is disabled and pressing Enter never submits. The result is
illustrative. Hug reads the source and TOML without importing the module
or evaluating Python defaults. If a control needs runtime information,
preview reports the unresolved field.

Refresh to see saved changes to the selected file or its settings.
For example, renaming `weight` to `mass` leaves the saved label pointing
at the old field. The preview shows recovery instructions and the terminal
identifies `file.hug.toml [calculate_shipping.fields.weight]`. Review the
change, update both the field table and the `order` list, then follow
**refresh the preview**. To discard all overrides for this function, remove
its table and subtables instead. Hug leaves the files untouched.

Stop with Ctrl+C. Add `--no-open` to print the URL only.

## Try a real quote

Run `hug web calculate_shipping`. Tab through the form. International comes
first, then Weight (kg) with its hint, then Get quote. Opening the form
imports the trusted module. It does not call the shipping function.
Submitting the form **does** call it. A weight of 10 with International
unchecked still returns 12.5. Labelling the unit never converts a number.

## Keep changes easy to review

- Use the source filename with `.py` replaced by `.hug.toml`. Save a regular
  UTF-8 file up to 64 KiB. Put each function's settings under its own name.
- Save only the differences. Omit `order` to use signature order. If present,
  it must list every public input exactly once. A private input cannot be
  added. A renamed field needs a matching edit to its table and any order list.
- Use nonempty, printable single-line text for button, label and hint.
  Hug escapes the text as HTML. All copy is visible to users. Keep secrets
  out of it. Settings for handlers, credentials, permissions, field types,
  defaults and validation are rejected.
- Restart a live form to read changes. Delete the file and restart to restore
  inferred settings. Hug never writes the TOML or Python file.

This experiment applies only to temporary forms. Authored pages and routes,
Python calls, command options and the HTTP schema keep their own definitions.
For working examples, see `research/authoring` in the checkout. The
fixtures cover delivery options, spreadsheet text and the board's
standalone composer. They change labels, hints and order. The spreadsheet
editor height stays in its Python annotation. The optional
[hug studio launcher](designer.md) can open a separately installed editor.
An authored [page layout](page-preview.md) has a different preview that
shows labels without editable inputs.

## Give a registered form its own title and button

For a permanent route, keep `file.py` unchanged. In the same directory,
save this as `app.py`.

```python
import hug
from file import calculate_shipping

hug.ui("/shipping", title="Shipping estimate", button="Get quote")(calculate_shipping)
```

Run `hug dev app.py` and visit `/shipping`. The title supplies the page
heading and browser title. The button names the action. Omit either to
keep the corresponding label inferred from the function name. Use
`hug inspect --runtime app.py` to check the registered copy. Both settings
are plain text, independent of the temporary form's TOML file.

## Paste multiple rows and keep columns aligned

From the CSV example, run `hug web convert_csv`. The converter accepts
an ordinary Python string. These settings in `file.hug.toml` give it
room for a block of spreadsheet cells.

```toml
[convert_csv]
title = "CSV converter"
result_label = "Converted rows"
button = "Convert CSV"
wrap_result = false

[convert_csv.fields.text]
rows = 8
hint = "Paste rows here and choose the delimiter they use."
```

The title appears on the page and in the browser tab. Use `result_label`
for the answer heading and an optional `result_hint` for a line of
guidance above the answer. These strings are plain text and appear only
in the interface. The guidance and answer heading appear together on
success or in a preview.

Use an integer from 2 through 40 for the visible height of a plain text
field. This leaves the amount of input the server accepts unchanged.
Omit `rows` to restore the original control. A field changed to a number
or a choice will require you to remove the setting.

Results normally wrap. Setting `wrap_result = false` keeps each line
together. Tab to the result and use the arrow keys to scroll sideways on
a narrow screen. Text stays selectable and HTML characters are displayed
literally. Browsers normalize line endings, so use Python when you need
the original line endings. Run `hug inspect convert_csv --presentation`
to check which settings came from the file.

## Show a page table as cards on narrow screens

In the development Flutter renderer, a page can present the same loaded
rows in two ways. For example, suppose the public page function `home`
in `file.py` returns `hug.table(activities, columns=["entry_name", "author"])`.
Add this section to the project's `hug.layout.toml`.

```toml
[appearance."file.py:home/activities"]
version = 1
rules = {}
columns = ["entry_name", "author"]
result = { wide = { kind = "table" }, narrow = { kind = "cards", title = "entry_name" } }
```

The last part of the scope is the table key. It defaults to the reader
name. An explicit key lets two tables using the same reader have different
views. Keep the raw column names in Python order, even when the display
labels look identical. A changed projection or an attached row editor
requires removing or revising the mapping. Switching widths reuses the
loaded rows and never changes who can read them.

Use `rules` for local style choices such as `{ shared = { radius = 3 } }`.
An explicit `hug.site` accent or font takes precedence over the corresponding
page and control settings, including an explicit `font="system"`. Omit that
property from Python to let the presentation settings choose it.
