# Preview different results

From the matching example folder, open the [shipping calculator](../README.md#browser)
with `hug design --web calculate_shipping` or the [post board](../README.md#inspect-the-post-board)
with `hug design --web board.py:home`. Select the field, form or table you want
to inspect, then choose **Preview**. On a page with several controls,
**Example for** selects one placement.
Use **Preview state** to see what happens to the available space.

- Choose **Long content** and switch to **Phone**. Look for important
  text pushed out of view and wide references that fail to wrap.
- On the shipping form, type a weight and try **Invalid input**. The
  selected field is marked as an illustration. Changing states keeps
  the weight. No validation or submission runs.
- On the board, pick the recent posts table and **Sample rows**.
  **Next** and **Previous** page through 1,000 fictional entries in
  groups of five. The editor creates just the visible rows from the
  table's displayed column labels. Your reader and page size stay
  unchanged. Try **Empty** to see the space without results.
- On a form, compare **Temporarily unavailable** with **Request failed**.
  The first illustrates a handler explicitly raising [`hug.Busy()`](../../research/busy.md)
  before any change. An ordinary request failure can leave the outcome
  unknown. Verify what happened before resubmitting. Neither example
  sends or repeats a request.
- Check **Loading**, **Access denied** and **Request failed**. Each
  example is labeled. Switch to **Default** or return to **Design**
  to clear the example. Escape also leaves the preview when focus is
  inside the canvas.

These examples help with spacing, wrapping and readability. They make
no prediction about who has access, when your handlers run or how they
report an error. The app cannot see the samples. The preview adds no
links, forms, scripts, storage calls or application requests. The editor
continues watching your source for changes.

To test behavior, review the application and its imports in a disposable
copy. Choose **Run locally** only when you trust the project. That starts
Python and can use its configured files, services and credentials. Test
real permissions, input errors and recovery there.

The [browser exercises](../tests/test_editor.py) check sample navigation,
keyboard operation, hidden columns, narrow layouts, unchanged files and
a Python import that would leave a marker if the editor ran it.

## Load a source example

On a standalone function, choose **Source examples** below Layers in the
desktop editor. In the browser editor, open **Preview** and use **Source
example**. Choose a case and press **Load example**. Read the origin and
the expected result before you try the code. Loading never runs Python.
Use **Clear example** to leave the example.

Try this function in a disposable file named `shipping.py`. The doctest
shows the domestic rate. The two named examples show an international
quote and a rule for rejecting negative weights.

```python
import hug


@hug.example(weight=10, international=True).named("International").returns(45)
@hug.example(weight=-1).named("Negative weight").raises(ValueError)
def calculate_shipping(weight: float, international: bool = False):
    """Calculate the cost of shipping a package.

    >>> calculate_shipping(10)
    12.5
    """
    if weight < 0:
        raise ValueError("Weight cannot be negative.")
    return weight * (4.50 if international else 1.25)
```

For another case, put this in `shipping.calculate_shipping.examples.json`
beside the Python file. Keep the id stable when changing its name.

```json
{
  "version": 1,
  "cases": [
    {
      "id": "empty",
      "name": "Empty parcel",
      "inputs": {"weight": 0},
      "expectation": {"kind": "returns", "value": 0}
    }
  ]
}
```

Open `hug design shipping.py:calculate_shipping` or
`hug design --web shipping.py:calculate_shipping`. The expected zero
comes from the example. Changing the implementation alone cannot change
that expectation. An input-only case has no expected answer. An exception
case displays its type without a traceback.

Keep examples suitable for sharing. Never include secrets, credentials,
local paths or live records. Checks for common sensitive values cannot
recognize every secret. Stale inputs, duplicate examples and unsafe files
can disable loading. Check the source or companion and reopen the function.

Source examples take scalar inputs. Nested records and uploads still
support field labels and hints. To check a nested record, use an explicit
interface fixture with dotted field names. To try an upload, run a
trusted copy of the app and select a disposable test file.

## Save a regression example

Use the shipping function above in a disposable project. Start without
the companion file, or edit **Empty parcel** instead of adding it twice.

1. Choose **New example** (or **New** beside an existing companion case).
   Use `empty` as the stable ID and **Empty parcel** as the name.
2. Set weight to `0`. Omit international to exercise the Python default.
   In the browser, **Use preview inputs** starts from temporary values.
   Check each input, especially an omitted value versus an explicit false.
3. Choose a numeric return and enter `0` based on the shipping rule.
   Choose an exception type for a failure or **Inputs only** for an
   illustration. Never copy a faulty answer into the expectation.
4. Select **Review example** and inspect the entire file change. Confirm
   that every value can be shared before saving. A changed Python file
   or companion invalidates the review.
5. Select the case to edit or delete it. Removing the last case proposes
   deleting the companion. Review **Undo example change** to reverse the
   last save. Redo requires its own review. Presentation drafts stay separate.

### Check the proposed values

When a loaded case omits an optional input, editing a different preview
field leaves that input omitted. Selecting the empty string supplies a
value. Choosing null supplies Python `None`. Review the inputs before
saving, including the difference between `0`, `0.0` and `-0.0`.
If your browser cannot preserve a number when editing, use the desktop
editor. Both editors refuse integers outside their shared exact range.

### Capture a desktop sample

Clear any named example first. In Layers, open **Sample inputs…**,
choose the fields to include and select **Preview inputs**. Choose
**Capture inputs…**, check only the values you are comfortable sharing
and select **Propose example**. Supply an independent expectation before
reviewing the file. This copies temporary inputs only. It never reads a
running application's fields, result or exception text.

### Repair an input name

If you renamed a Python parameter and studio can isolate one affected
companion case, open **Repair example inputs**. Map the obsolete names
to the corresponding new inputs. Review the diff and check that the
expected result is still correct. Undo also checks the current Python
and companion files. Resolve ambiguous cases in the original files.

## Check one saved expectation

Select **International**. Choose **Review test…** on desktop or **Test
example** in the browser. Check the saved inputs, independent expectation,
file and function. Only approve trusted Python with disposable data.
Importing a module can have effects before the function runs. A fresh
worker does not reset databases, files or external services.

By default the editor reports only a verdict. To compare values, choose
**Show the observed result** for this run. A result may reveal private
data. The option resets after one test. Closing the dialog clears the
comparison without changing the saved example or preview.

Try this with [the four shipping examples](../../examples/quotes/file.py).
Change the international rate from `4.50` to `4.75` in a disposable
copy, reopen and test **International** again. The saved expectation
stays `45`. The test should fail and, with disclosure enabled, show
`47.5` as the observed return. Restore `4.50` afterward.

A reviewed matching string can appear when the test passes. Other strings,
collections, exception messages and tracebacks stay hidden. A recognized
built-in exception can show its type. Browsers withhold integers outside
their exact range. Choose **Negative** to compare the expected and
observed `ValueError`.
An input-only case has no assertion to run. For multiple adapters,
review the [interface fixture](../../docs/fixtures.md) and its reset requirements.

## Check one interface

In a disposable copy of [quotes](../../examples/quotes), open
`hug design quote_shipping` or `hug design --web quote_shipping`.
Read [the fixture](../../examples/quotes/file.quote_shipping.hug.json)
and the Python it exercises. A fixture can contain private data. Keep it
out of version control unless it is safe to share.

1. Choose **Review interface test** on desktop or **Check interfaces**
   in the browser. The plan lists cases and their declared adapters.
   It omits inputs and expected values. Planning does not import the
   application or start a test.
2. Select case 2 and HTTP. Check that case 2 names International in
   the fixture and that the example expects 45. Only authorize this
   check if you trust the code and have disposable test resources.
3. Read the verdict. The HTTP adapter runs in a test worker. Other
   cases, adapters, documentation and doctests stay idle. To try the
   malformed weight, review again and choose case 4 and HTTP.
4. To exercise the same International example in both form renderers,
   add `"native"` and `"browser"` to the second case's `adapters` array.
   Review and run each separately. The native check uses offscreen Qt.
   The browser check needs Playwright and an installed engine.
   Set `HUG_BROWSER` to `chromium`, `firefox` or `webkit` before opening
   studio to choose the engine. Use an absolute path for a custom
   `PLAYWRIGHT_BROWSERS_PATH` cache.

The fixture must be a regular UTF-8 file up to 64 KiB. Each approval
is single use and expires after a minute. If a file changes, review a
fresh plan. The [installed runner](../../docs/fixtures.md#run-one-reviewed-check)
uses a temporary directory and a new process for each check. Review
dependencies and reset external resources yourself. A timeout or failure
can leave changes on disk or in a service. Studio never retries a check.
