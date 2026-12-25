# Repair a form after renaming an input

Suppose you rename the message board's `create_post` argument from
`text` to `message_body` and update the function body. You still want to
clear and refocus that input after a successful post. The page's
`composer` form still refers to the old name.

First inspect the [signature changes](reconcile.md). If the new input
should take over both behaviors, select the form and the exact old and
new names in the editor. The proposed diff is limited to the existing
options.

```diff
-        clear_on_success=["text"],
-        focus_on_success="text",
+        clear_on_success=["message_body"],
+        focus_on_success="message_body",
```

The posts table still displays the stored `text` column. A parameter
rename does not determine a database migration or a change to the public
result. If the form originally set only one option, the proposal changes
only that option.

## Rust integration

Keep the last valid workspace as `before` and the revision containing
the user's signature edit as `after`. Include the importing page and the
sibling Python files it uses. The following example returns a
`Result<Proposal, Vec<String>>`.

```rust
let proposal = hug_author::repair_field(
    &before, &after, "board.py", "home", "composer", "text", "message_body",
);
```

`home` is the page function. `composer` is its local variable bound to
`hug.form(create_post, ...)`. The API requires an explicit decision about
which new field to use. It checks that the selected action lost the old
public input and gained the new one, and that the original form used
the old name for clear or focus. It will not retarget an option to an
existing field or infer a replacement from position or type.

Only the new page file is returned in `proposal.files` on success.
Compare it against **after**, so the developer's signature and body edits
are part of the baseline. The helper reparses the draft against the
updated workspace. It does not run Python or write files. Require review
of the exact diff and reject concurrent edits before saving.

Use Python directly for protected or dynamic layouts, ambiguous imports,
simultaneous edits to the page, escaped field literals, or other unresolved
options that would leave this page invalid. Inspect other pages separately.
After saving, submit a valid test message and check which field clears,
where focus moves and whether the email remains.

Run `cargo test -p hug-author --test repair` to exercise the board,
separate action modules, comments, Windows line endings and a second edit.

## Rehearse the change on a running board

With Hug installed in the active Python environment, run these commands
from the repository root. Adjust the executable path if Cargo uses a
different target directory.

```sh
cargo build -p hug-author --example repair_fixture
export HUG_REPAIR_FIXTURE="$PWD/target/debug/examples/repair_fixture"
python -m unittest discover -s tests -p test_generated_repair.py -v
```

The test generates `app.py` beside a disposable copy of the example
board's actions and saves a post through `hug dev`. Renaming the action
input alone leaves a broken page. In the current worker, loading that
page returns HTTP 500 and the previous session's submission returns 403.
Review both edits together before deploying them.

After saving the reviewed proposal, the test submits the old field name
with a **fresh session**. It checks for HTTP 400 and verifies that SQLite
still holds exactly the original record. An invalid email leaves the new
message in the form. A successful submission retains the email and gives
the cleared `message_body` input the HTML `autofocus` attribute. A separate
reader sees both messages and neither saved email address. The test checks
the returned HTML without driving a browser.

When several forms use one renamed input, [repair them together](repair-batch.md).
The single-form helper will refuse a partial repair if another known
reference to that action still needs a decision.
