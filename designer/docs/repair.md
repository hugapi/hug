# Repair a renamed field

Suppose you gave `weight` the label **Mass (kg)** on the
[shipping form](../../examples/shipping/file.py). You now want to call the
parameter `mass` in Python.

1. Open the working form in `hug design --web calculate_shipping`. Save any form
   edits first. Keep the editor running.
2. Rename the Python parameter and update the code that uses it. Keep the
   companion TOML unchanged. Reopen the form in the same editor session.
3. Review the stale names and their locations. A label or hint for
   `weight` belongs to `[calculate_shipping.fields.weight]`. The saved
   order belongs to `[calculate_shipping]`.
4. For each stale name, choose a replacement field or explicitly discard
   its overrides. Choosing `mass` transfers the label and hint. Discarding
   restores inferred captions. Existing overrides on other fields stay
   intact. One field cannot accept two replacements.
5. If you customized the order, remap it along with the names or reset it
   to Python parameter order. When you add another field, a remapped list
   may be incomplete. Reset the order and arrange the fields again.
6. Check the proposed diff and preview, then save. Reopen the form and
   verify the labels, hints and order. Run `hug inspect calculate_shipping
   --presentation` or `hug web --preview calculate_shipping` independently.

hug studio changes only the [sibling TOML](storage.md). The Python rename
itself may affect callers, CLI arguments, public data or other application
code. Check those contracts separately.

## When automatic repair is unavailable

The editor remembers which properties hug accepted for a public form
during this session. A stale-key notice shows names and property types.
It does not show the saved text, comments, unrelated tables or a guessed
preview. Opening a stale form never rewrites it.

A fresh session cannot establish that an unknown name used to be public.
If the TOML changed, a name is private, the function disappeared or the
document cannot be edited faithfully, check the original files in a text
editor. For the example above, rename the section to
`[calculate_shipping.fields.mass]` and replace `"weight"` with `"mass"`
in the saved order. To discard the customization, remove the obsolete
field section and restore the default order by removing the order key.
Preserve other sections and review the diff before reopening.

A second window can invalidate a pending repair. Reopen the form and
review it again. An obsolete review cannot be reused after another
window opens a new valid version, even when the files later return to
the same bytes.

## Evidence

Run `cargo test --locked repair::tests` from `designer/`. Those tests
exercise source-only renames, removal of the last override, added and
removed fields, collisions, malformed input and reuse on another target.
The [installed checks](../tests/test_repair_runtime.py) exercise the
local server and compare the resulting preview with hug. Use the
[installed test environments](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_repair_runtime.py" -v
```

The tests edit temporary projects containing import and invocation
markers. They simulate two windows through independent requests to one
editor session. They do not establish how a person navigates the repair
controls in a browser.
