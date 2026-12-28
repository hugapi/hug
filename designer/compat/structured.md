# Keep structured assertions in interface cases

The pinned Studio Examples dialog edits scalar companions. If a generated
function returns a JSON array or object, keep the Python return unchanged.
The structured patch leaves the draft in the dialog and shows the Core
editor command. It never transfers the draft or runs the function.

For a generated Pillow function with width and height, run this from the
project folder with the matching Core and Flutter wheels installed.

```sh
hug example app.py:resize_sample --ui
```

1. Choose **New example**. Enter a public case name such as `Portrait`,
   width `37`, height `53`, and the independent expected JSON
   `["RGB",[37,53],[65,105,225]]`. Use `ALL` to select all seven adapters.
   Omit `--ui` for text prompts.
2. Review the values without running the function. Approve the expectation,
   inspect the exact change to `app.resize_sample.hug.json`, then save.
3. Reopen with the same command and select **Interfaces / Portrait**.
   Check the values and cancel. Use `hug test app.py:resize_sample --interfaces --plan`
   to inspect the checks without calling the function. If an adjacent stub
   changed, review the new signature and inputs before starting a fresh edit.

For unusual paths Studio shows `FILE.py:FUNCTION`. Substitute your quoted
project-relative target. The Core editor checks which standalone functions
and public JSON values are eligible. A valid JSON value alone is insufficient.

## Why two editors remain

Core's Rust `ExampleExpectation::Returns(ExampleValue)` and the companion
planner accept null, boolean, signed integer, finite float and short text.
Studio uses that contract for load, repair, review, undo and test results.
Accepting an array in Flutter alone would fail at the next boundary.
Encoding the array as a string would change the test.

Core's interface editor already validates named structured cases, adapter
selection, adjacent stubs and stale saves. These cases live in `.hug.json`,
separate from `.examples.json`. They do not appear in Studio's scalar list.
A future Studio integration can reuse Core's authoring session with a
project-bound target and separate review and save steps. Keep raw JSON text
until Core checks duplicate keys and numeric limits. Expose only case names
until selection and keep execution outside the authoring path.

Run the paired Flutter widget tests and, using the installed environment
from the [pair rehearsal](README.md), run the following from the checkout.

```sh
"$studio" python -IB designer/compat/test_structured.py -v
```

The test saves and reopens a nested assertion through Core's native editor
session, changes a stub after approval, verifies save and planning refusal,
then restores the stub and checks the plan and unchanged files. It tests
the session directly without a desktop or any adapter execution.
