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
form identity and refused edits.
