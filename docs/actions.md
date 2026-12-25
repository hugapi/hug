# Label a destructive action

Give the button a verb and an object so people can tell what will change.
This anonymous demo simulates removal. It stores and deletes nothing.

Save this as `app.py`.

```python
import hug


def preview(title: str):
    return f"Title preview: {title}"


def remove(draft: str):
    return f"Demo only. Kept {draft}."


@hug.page("/")
def home():
    return hug.column(
        hug.heading("Notebook"),
        hug.text("Try a fictional title. This demo keeps no data."),
        hug.form(preview, button="Preview title"),
        hug.heading("Drafts", level=2),
        hug.form(remove, button="Remove draft", destructive=True),
    )
```

Run `hug dev app.py` and open the local URL. Tab through the preview
controls to **Draft**. Enter `Orchard`, tab to **Remove draft** and press
Enter. A single submission shows “Demo only. Kept Orchard.” Try again
with JavaScript disabled.

- `hug.heading` defaults to level 1. Choose levels 1 through 6 to reflect
  the document structure. Here **Drafts** is a subsection of **Notebook**.
- `destructive=True` requires an explicit button label. Hug adds a visible
  “Destructive action” description to that button. The words remain useful
  when a browser replaces the colors. Function names do not set intent.
- The default theme uses `--hug-accent` for ordinary actions and
  `--hug-danger` for destructive ones. Try changing either custom property
  on the element with class `hug` in the browser's style inspector.

The flag changes presentation only. Enter can submit a native form,
including from a text field. The web interface adds no confirmation dialog. Native forms
check field values and then ask for confirmation. Escape cancels and keeps
the draft. Neither interface can grant permission to delete data. Before
offering real deletion, decide whether to ask for confirmation or provide
undo, verify the current user's access to that specific draft on the
server at submission, and handle duplicate requests explicitly.
