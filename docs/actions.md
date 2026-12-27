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

Try `hug ui app.py` and `hug web app.py` for the Flutter app. Both
show a warning and ask for confirmation **before** sending the form for
validation. Cancel has initial focus. Escape keeps the draft. Validation
still runs on the server after confirmation. A semantic HTML form in
`hug dev` has a warning but no dialog. Enter can submit it directly.

Confirmation is a presentation choice. It cannot grant permission or
enforce a server rule. Before
offering real deletion, decide whether to ask for confirmation or provide
undo, verify the current user's access to that specific draft on the
server at submission, and handle duplicate requests explicitly.
