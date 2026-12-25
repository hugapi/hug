# Add a control to a saved page

Suppose your protected task page already has a heading and a note. You
want to add a form for an existing function, `save(text: str, *, _actor: str)`.
Insert the form between the heading and the note. Name it `editor`,
review the change and save.

Now reopen the page. Add a table for `mine(*, _actor: str)` below the
form and choose `editor.success` as its refresh event. With both functions
in `tasks.py`, the edited page looks like this.

```python
import hug
from auth import identify
from tasks import save
from tasks import mine


@hug.page("/", provide={"_actor": identify})
def home(*, _actor):
    editor = hug.form(save)
    return hug.column(
        hug.heading("My tasks"),
        editor,
        hug.table(
            mine,
            columns=["text"],
            page_size=10,
            refresh_on=editor.success,
        ),
        hug.text("Only your own tasks appear here"),
    )
```

Check the [identity provider](providers.md), [account-scoped reader](scoped-readers.md)
and writer. The provider verifies the account. The reader must select
only that account's tasks. The writer must check its permission to save.
The heading, columns and refresh event grant no access.

## Plan each insertion from the current files

The experimental Rust API is
`hug_author::insert_component(files, path, page, parent, index, component, actor)`.
It returns a proposal for review and leaves saving to the caller.

* Supply a fresh workspace snapshot for each call. Here the path is
  `"app.py"` and the page is `"home"`. Use `&[]` for the root and index
  `1` for the form. After saving and reloading, use index `2` for the table.
* A parent path follows zero-based child indices to a literal row or
  column. An insertion index selects a gap, so `0` means first and the
  child count means last. A lone root component can become a column.
* For a protected page pass `Some(&provider)` with the exact `Target`
  for `auth.py` and `identify`. Use a directly imported synchronous
  `def identify(request) -> str`. Pass `None` for a public page.
* The form uses the binding `"editor"`. The table takes
  `refresh_on: Some("editor".into())`. Hug writes `editor.success`
  in Python. A missing binding or changed provider stops the proposal.
* Repeating an unkeyed action requires a separate decision about keys.
  Insertion does not rename existing controls to make room.

Before writing, verify the sources still match the reviewed revision.
Stop [editor-managed runs before grouped changes](designer.md).
Run trusted code only after reviewing the result.

## Source and layout boundaries

Use UTF-8 without a byte-order mark and LF or CRLF line endings.
Insertion and [removal](remove.md) reject a bare carriage return. A named
form needs space for its assignment immediately before a `return` on its
own line with four spaces of indentation. If a nearby comment might move
to a different component, the planner can ask you to clarify its placement
in Python. An extra pair of parentheses around a child can also make the
argument boundary unclear.

The planner reparses the draft and checks the surviving layout, including
form bindings and table events. Adding a child shifts later child indices.
Select the next gap from the new layout. An insertion may add up to 512
components, counting the inserted group itself. Existing siblings do not
consume that budget. Nesting does count the enclosing groups, with the
root at level 1 and generated components allowed through level 32.

## Remove a writer while keeping the table

Suppose the task board should now allow reads only. In the example above
the table still listens for `editor.success`. Removing the form first
would leave a broken reference. Disconnect the table, review and save
that change, then reopen the page and remove the form.

1. Use `connect_with_actor(files, "app.py", "home", &[2], None, &provider)`.
   The table at child index `2` loses its refresh event. The editor
   can still save tasks at this point. Loading the page still reads them.
2. With the updated files and verified layout, use
   `remove_component(files, "app.py", "home", &[1], Some(&provider))`.
   The path selects the form itself. Confirm that the provider and
   the account-scoped reader remain in place.

Removing a form closes that action on this page. Check any other pages,
commands or HTTP routes that might still call the same function. Removing
the form does not undo earlier writes.

## Check the installed behavior

With a matching installed development wheel and Cargo's default target
directory, run these commands from the checkout in a POSIX shell.

```sh
cargo build --locked -p hug-author --example insert_fixture
export HUG_INSERT_FIXTURE="$PWD/target/debug/examples/insert_fixture"
python -IB -m unittest discover -s tests -p test_generated_insert.py -v
```

The tests exercise the task workflow and a public shipping page in the
same temporary app. They check account isolation, route permissions,
form identity and refused edits. One case keeps a preview form so it
can submit the removed writer's key with a fresh session. The worker
rejects the old key and the previously saved task stays intact.

## Copy a group with connected controls

Pass the new group to `hug_author::insert_repeated_component` with the
same arguments as `insert_component`. For example, a second copy of
the task form might use the binding `quick_entry`. Set its table's
`refresh_on` to `quick_entry` so that a successful submission refreshes
only that copy. Keep the original binding to follow the original form
instead. Review the exact subscriptions before saving.

The proposal can make the original default keys explicit in the same
diff. For example, `hug.form(save)` becomes `hug.form(save, key="save")`.
A new placement gets a different key. Existing explicit keys remain
unchanged, including when the copy precedes the original. Use
[an explicit key change](placement-key.md) to rename a placement.
