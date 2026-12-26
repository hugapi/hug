# Repair form references after a Python rename

A form can name the inputs that clear or receive focus after a successful
submission. When you rename one of those inputs in Python, the previous
name can remain in the page. hug studio can update those two options on
one or more named forms after you choose the replacement for each use.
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

1. Run `hug design --web .` and open `home`. Keep that page selected. Leave the
   application stopped while editing Python.
2. In your text editor, change the parameter `text` to `body` and change
   `{text}` to `{body}` inside `send`. Leave `home` untouched and save.
3. Let hug studio reload the file. In the inspector under **Input changed**
   or in **Manage page**, choose **Repair form references**.
4. Check **app.py · home**. The form `editor` calls `send`. Both
   `clear_on_success` and `focus_on_success` still refer to `text`.
   Under **Replacement input for editor.text**, choose `body`.
5. Choose **Review repair**. Use **Back to inputs** if you want to
   change a selection. For this example, only these lines should change.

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
existing meaning. Check callers and pages outside the selected project
separately.

[Undo page change](manage.md) offers the reverse diff. **Undo restores
the stale references.** Your Python rename remains in place. Redo the
repair or resolve the names in Python before running the application.

## Check every use of a renamed input

Suppose `posts.py` contains the original `send` function. Both `app.py`
and `reply.py` import it with `from posts import send`. In each module
a page uses the form above, with its own clear and focus settings.

1. Open the containing directory with `hug design --web .` and select a page
   that uses the form. In your Python editor, rename the parameter in
   `posts.py` and update the function body. Leave both pages unchanged.
2. Return to the selected page. Choose a replacement separately for each
   listed file, page and form binding. Two forms on the same page can
   use the same action. Follow each binding to its own placement.
   Check the number of choices made. **Review repair** becomes
   available when every listed use has a replacement.
3. Read the diffs for **both** page modules. The implementation in
   `posts.py` should be absent from the proposed edits. Review each
   affected page, including the other preview. If a required binding
   cannot be resolved, inspect the Python files before continuing.
4. Save once. Reopen both pages to check the references. Undo and redo
   offer the [group](transaction.md) together. Undo leaves `posts.py`
   untouched and restores the old references in both pages.

A fresh review in another tab can retire the earlier confirmation.
Edits to any participating module or companion invalidate a reviewed
save. If a grouped save stops partway through, follow the
[recovery instructions](transaction.md#if-a-save-stops-partway-through).
The editor cannot establish every user of a Python function. Check
imports outside this folder, private or dynamic calls and guarded pages
in Python.

## When a repair is available

hug studio keeps one previously opened, editable page in memory with its
direct Python sources. If it has clear or focus settings, the editor
also checks visible sibling page modules for related references. The
check is bounded to 16 MiB of Python and 256 visible page modules in
one directory. It can list up to 256 replacements, with up to 256
candidate names per replacement. A single-file launch cannot edit
another file's page through this workflow.
Opening another target replaces the earlier evidence. Restarting the editor
loses it. Opening a page for the first time after the rename gives the
editor no reliable previous input name.

hug compares both versions without importing the application. A previous
public input must have disappeared from the same action and a new one
must have appeared. The form declaration must still match. hug studio
lists candidate names and leaves the choice to you. It cannot determine
whether the new input has the same business meaning.

If the panel is unavailable or hug cannot verify the proposed change,
check the options in Python. Guarded pages, computed options, ambiguous
imports and simultaneous page edits require manual review. Keep each
field name in an ordinary quoted literal. If only some uses can be verified, check
each unresolved call in Python. A partial repair can leave clear or
focus pointing to an input that no longer exists.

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

The twelve installed checks use temporary projects and the loopback editor.
They exercise a local action, a sibling action, two keyed forms, a second
rename, conflicts between requests, guarded and ambiguous sources, and
byte-for-byte undo and redo. The grouped cases also cover separate
replacement choices on repeated forms, a changed sibling companion and
two page modules beside an untouched protected page. Marker files detect an accidental application
import or action call. These checks cover the editor service. They do not
run the application or exercise the browser controls.
