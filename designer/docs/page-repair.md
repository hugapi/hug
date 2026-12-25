# Repair form references after a Python rename

A form can name the inputs that clear or receive focus after a successful
submission. When you rename one of those inputs in Python, the previous
name can remain in the page. GuiBuilder can update those two options on
one named form after you confirm which new input serves the same purpose.
For labels or hints in a companion file, use [saved settings repair](repair.md).

## Try it in a disposable project

Save the following as `app.py`.

```python
import hug


def send(subject: str, text: str):
    return f"{subject} — {text}"


@hug.page("/")
def home():
    editor = hug.form(
        send,
        clear_on_success=["text"],
        focus_on_success="text",
    )
    return editor
```

1. Run `hug design .` and open `home`. Keep that page selected. Leave the
   application stopped while editing Python.
2. In your text editor, change the parameter `text` to `body` and change
   `{text}` to `{body}` inside `send`. Leave `home` untouched and save.
3. Let GuiBuilder reload the file. In the inspector under **Input changed**
   or in **Manage page**, choose **Repair form references**.
4. Check that **Previous input** shows `editor · text`. Choose `body`
   under **Replacement input**, then choose **Review repair**.
5. Read the proposed Python diff. For this example, only these lines
   should change.

```diff
-        clear_on_success=["text"],
-        focus_on_success="text",
+        clear_on_success=["body"],
+        focus_on_success="body",
```

Acknowledge the review and choose **Save page change**. Inspect `app.py`
in your text editor. The two hand edits in `send` should remain. When
the same action appears twice, check the binding name of the selected
form. Other form placements, labels, comments and stored data keep their
existing meaning. Review other pages and uses separately.

[Undo page change](manage.md) offers the reverse diff. **Undo restores
the stale references.** Your Python rename remains in place. Redo the
repair or resolve the names in Python before running the application.

## When a repair is available

GuiBuilder keeps one previously opened, editable page and the direct
Python imports used to inspect it in memory, up to 16 MiB combined.
Opening another target replaces that evidence. Restarting the editor
loses it. Opening a page for the first time after the rename gives the
editor no reliable previous input name.

Hug compares both versions without importing the application. A previous
public input must have disappeared from the same action and a new one
must have appeared. The form declaration must still match. GuiBuilder
lists candidate names and leaves the choice to you. It cannot determine
whether the new input has the same business meaning.

If the panel is unavailable or Hug cannot verify the proposed change,
check the options in Python. Guarded pages, computed options, ambiguous
imports and simultaneous page edits require manual review. Keep each
field name in an ordinary quoted literal. Changing several forms at
once can leave the page unverifiable until all stale references are
fixed together in Python.

Opening a different target, reloading a stale page or starting another
review can invalidate a confirmation in another window. After a conflict,
check your Python and companion files again. Save and undo both check the
reviewed files and their local dependencies before writing.

## Repeat the installed checks

With the [paired installation](runtime.md), run this command from the
checkout root.

```sh
"$CHECK/both/bin/python" -IB designer/tests/test_field_repair_runtime.py -v
```

The eight installed checks use temporary projects and the loopback editor.
They exercise a local action, a sibling action, two keyed forms, a second
rename, conflicts between requests, guarded and ambiguous sources, and
byte-for-byte undo and redo. Marker files detect an accidental application
import or action call. These checks cover the editor service. They do not
run the application or exercise the browser controls.
