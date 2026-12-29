# Turn part of a public page into a section

A library wants to show the same collection instructions on its home
page and its loans page. Start with the instructions inside `home` in
`app.py`.

```python
import hug


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        hug.row(hug.heading("Pickup", level=2), hug.text("Bring a card.")),
    )
```

An editor can extract the second child of the column, at zero-based
path `[1]`, from the current workspace snapshot.

```rust
let edit = hug_author::extract_section(
    &files, "app.py", "home", &[1], "pickup", None,
)?;
```

Review the proposed change in `edit.files["app.py"]`. The page calls
one new ordinary Python function in the same module.

```python
import hug


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Library"),
        pickup(),
    )


def pickup():
    return hug.row(hug.heading("Pickup", level=2), hug.text("Bring a card."))
```

The helper is discoverable by its public name. Check that the content
can be shared and that the new name is safe for other modules importing
this file. No route is added. The proposal runs no Python and writes
nothing. Check for concurrent edits before saving. Then
[insert a call on the loans page](section-insertion.md). A subsequent
[shared text edit](section-text.md) will affect both pages.

Choose a nested row or column containing literal headings, text, local
page links, mounted images and unkeyed display groups. Comments inside the group move with it.
Comments next to its placement stay on the page. Choose an unused public
Python name. The planner leaves export lists unchanged and requires the
new helper to be visible in the section catalog.

Keep guarded content inside its protected context. Extraction refuses
guarded pages even with a matching provider, since a new public helper
could make the text available separately.
