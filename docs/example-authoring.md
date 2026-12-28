# Save and replay a structured example

Put this function in `parcel.py` in an empty directory.

```python
def quote(labels: list[str]):
    return {"items": labels, "count": len(labels)}
```

Run `hug example parcel.py:quote`. Use fictional public data throughout.
The terminal echoes your answers. The fixture can go into version control.

1. Name the example `Pair`. Enter `["box","letter"]` for labels.
2. Enter `{"items":["box","letter"],"count":2}` as your independent
   expectation. The two labels should appear in order, once each.
3. Press Enter for Python, CLI and HTTP or enter space-separated adapter
   names. `ALL` selects `python cli tui flutter flutter_web http mcp`.
4. Review the inputs and expected return. Press Enter to skip execution.
   Type `RUN` only if you trust the code. This imports a disposable copy
   and submits once through the in-memory HTTP adapter. It can still
   affect real resources. Hug withholds unexpected text, mismatched
   containers and exception details.
5. Use `EDIT` to enter a different expectation and review it again.
   Hug never copies observed results into the fixture. Each new run
   requires another `RUN`. You can keep a failing regression.
6. Type `APPROVE` to confirm the expectation. Read the exact proposed
   edit to `parcel.quote.hug.json` and type `SAVE` to apply it.
   Ctrl+C cancels before saving. It cannot undo an earlier call.

To reopen the example, run the same authoring command and enter `OPEN Pair`
at the name prompt. Only that case is shown. You can review it, run it
again, edit its expectation or cancel. Hug checks the source, adjacent
stub, catalog and interface fixture for changes before running and saving.
Avoid concurrent writers during final replacement.

## Use the native editor

With the matching Linux Flutter wheel installed, run
`hug example parcel.py:quote --ui`. Choose **New example** and enter the
same name, labels and independent expected JSON as above. Choose **Review
example**. To observe one trusted call, select **Run example** and type
`RUN`. A mismatch leaves your expectation unchanged. **Edit** returns to
the draft and discards the observation.

Use **Approve expectation** and type `APPROVE` to inspect the exact file
change. Only **Save example** followed by `SAVE` authorizes writing. Closing
the window discards pending edits. It cannot cancel an action you already
confirmed. Reopen the same command and select **Interfaces / Pair** to
review that case again. Replaying the full suite is separate.

The native editor uses one local renderer process with a private pipe.
It has the same fixture formats and limits as the keyboard editor. A web
client cannot authorize edits. Older renderer wheels require an update or
the text prompts.

## Use the keyboard editor

Run `hug example parcel.py:quote --tui` in an interactive terminal with
Python curses. Omit `--tui` for the line prompts above. Both paths use the
same static signature, public data checks, disposable execution and file
change checks. The editor shows your input on screen. Use fictional data
that you could publish.

1. Select **New example** or a saved case. Tab and Shift+Tab move between
   controls. Enter opens a field and applies your edit. Ctrl+U clears it.
   Esc discards an open field edit. Outside a dialog, Esc or q cancels
   authoring. Use the arrows or Page Down to read long reviews.
2. Enter `Pair`, `["box","letter"]` and your independently calculated
   `{"items":["box","letter"],"count":2}`. Leave **Adapters** blank for
   automatic format selection. To request an interface fixture even for
   a scalar, enter `python cli http`, another supported list or `ALL`.
3. Select **Review draft**. Check the inputs, expected return and replay
   adapters. To run trusted code, open **Run trusted copy** and type
   `RUN`. This calls Python for scalar examples or in-memory HTTP for an
   interface case. Real effects are possible. **Edit draft** lets you
   change your own values and discards the comparison. To skip execution,
   go directly to **Approve expectation**.
4. Type `APPROVE` in the approval dialog. Inspect the exact file edit,
   select **Save assertion** and type `SAVE`. Replay instructions appear
   after the editor closes. A mismatch can be saved as a regression.
   No comparison fills the expected field.

Reopen with the same command. The list includes scalar companion return
assertions whose ID matches their authoring name and named version 1
interface assertions. Reopened names and file formats stay fixed. Start
a new case to switch formats. Inline declarations, input-only examples,
exception expectations, raw adapter checks and page fixtures are outside
this editor. Correct stale or invalid files before opening the editor.
An adjacent stub disables direct Python observation. Choose interfaces
to run through HTTP. Use at least 30 columns and 10 rows for dialogs.

## Review the suite, then run trusted code

```sh
hug test parcel.py:quote --interfaces --plan
hug test parcel.py:quote --interfaces
```

The plan imports no project code. The second command runs the **whole**
fixture, once per declared check in fresh processes and directories.
The TUI and Flutter checks submit programmatically. Flutter web uses a
loopback session. These checks do not drive rendered screens. For all
seven, install the matching app and MCP extras and use Python with curses.
Missing optional dependencies can block the entire suite. See
[interface fixtures](fixtures.md) for reviewing a single check.

The named version 1 interface case stores one set of inputs and an
independent JSON result for all chosen adapters. To try a regression,
change the count to `len(labels) + 1` in the function, repeat the tests,
then restore the original and run them again.

## Test a generated wrapper

With Humanize installed alongside Hug, start in an empty directory.
Generate a wrapper and read the Python file before authorizing a run.

```sh
hug adapt humanize.intcomma --output invoices.py
hug example invoices.py:intcomma
```

Use `SUITE Demo` as the name, enter `"1234"` for value, leave ndigits
blank and supply `"1,234"` as your expected result. Choose `ALL`.
Review the proposed example, then use `RUN`, `APPROVE` and `SAVE`
as separate decisions. Reopen with the same command and `OPEN Demo`.

```sh
hug test invoices.py:intcomma --interfaces --plan
hug test invoices.py:intcomma --interfaces
```

These commands read the interface fixture. Adding `--examples all`
selects a different source of expectations, the public decorator and
companion catalog. A suite can test an exact Unicode result such as
`"1.234,50\u00a0€"` for a German currency label. The nonbreaking space
is significant.

### When Python disagrees with a JSON result

For example, Pillow's `PIL.ImageColor.getrgb("#234567")` returns a tuple.
An HTTP preview shows `[35, 69, 103]`. The Python check compares the
original return against a list and fails, even when the channels agree.
If your application promises a list, return `list(result)` or review
`hug adapt PIL.ImageColor.getrgb --result items --preview` before saving.
The generated conversion takes at most 100 items. If you need a tuple,
keep the original Python and test its exact type in Python.

## Choosing a format

- A [scalar example](save-example.md) normally goes in the separate
  `.examples.json` catalog for `hug inspect --examples` and
  `hug test --example`. Enter `SUITE Pair` to save a scalar case directly
  in the interface fixture instead.
- A list input, object or array expectation, or input annotation supplied
  by an adjacent stub selects the interface fixture automatically. These
  cases are available through `OPEN` and `--interfaces`. They do not
  populate static documentation, forms or MCP schemas.
- Use named `str`, `int`, `float`, `bool`, string `Literal` or `list[str]`
  inputs. For scalar or choice fields that allow `None`, enter JSON
  `null` to supply it. Press Enter to omit an optional argument and use
  its Python default. Repeated CLI flags require a nonempty list.
  Use JSON results with public identifier keys and up to twelve levels
  of nesting. Booleans are distinct from numbers. File inputs, private
  fields, providers and registered endpoints are outside this workflow.
- For `def quote(labels): ...` in the source, a matching
  `def quote(labels: list[str]): ...` in `parcel.pyi` supplies the missing
  annotation. Keep names, parameter kinds and default presence identical.
  Use one simple declaration without overloads or external overrides.
  Only the static review copy gains annotations. Replay runs the original
  code with the adjacent stub. A direct Python call skips adapter checks.
- Authoring accepts a standalone script and adjacent stub up to 1 MiB
  each and example files up to 64 KiB each. Imports must be available
  in the selected interpreter. Sibling files are absent from the copy.

For scalar catalog cases, the only accepted web origins are bare HTTP or
HTTPS addresses for `example.com`, `example.org` and `example.net`, with an
optional final slash. Credentials, ports, paths, queries and fragments
remain excluded. A return can escape leading markup punctuation with one
backslash when the rest exactly matches a public input without slashes.
This lets a markup formatter demonstrate its escaping without allowing
arbitrary paths in examples.
