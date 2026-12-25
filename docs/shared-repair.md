# Repair a renamed input on two pages

Start with the [shared note form](form-sections.md) in `app.py`. In
`save_note`, rename the input `note` to `message` and update its use in
the record. Keep the stored key and account check unchanged.

```python
def save_note(item: str, message: str, *, _actor: str):
    record = {"item": item, "note": message, "staff": _actor}
    with Path("notes.jsonl").open("a", encoding="utf-8") as stream:
        print(json.dumps(record), file=stream)
```

Run `hug check --strict app.py`. The two `HUG-FORM-001` findings point to
the same helper, `note_form`. Update its success settings once.

```diff
-            clear_on_success=["note"],
-            focus_on_success="note",
+            clear_on_success=["message"],
+            focus_on_success="message",
```

Keep `key="note"` so the two placements remain `desk.note` and
`returns.note`. Run the check again. On both pages, try a fictional note
with the guide's demo identity. Verify the item stays filled, the message
clears and regains focus, and revoking access still prevents a save.

## Review the same edit in tooling

Integrations such as hug studio can request a proposal from the Rust
authoring library. Supply the complete current Python workspace, including
the renamed writer. Choose both field names explicitly.

```rust
let proposal = hug_author::repair_form_section(
    &files, "app.py", "note_form", "note", "message",
)?;
```

The proposal contains the revised entry file, the affected page layouts
and review notes. Check the exact diff, routes, placement keys, provider on
each page and whether the writer receives `_actor`. Compare the workspace
again before an explicit save. The library neither imports the app nor
writes files.

The repair requires a missing old input and a known replacement on a
single keyed form. It only changes individual quoted names already used
for clear or focus. If the old name remains valid, a caller is indirect,
or another success target is unresolved, review the helper in Python.
Code outside the supplied workspace and arbitrary runtime behavior still
require independent review.
