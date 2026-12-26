# Choose what happens after a successful post

The board keeps the email address and clears the message so the same
person can quickly write again. On a shared kiosk you might prefer to
clear both fields and put focus back on the email address.

```python
composer = hug.form(
    create_post,
    clear_on_success=["email", "text"],
    focus_on_success="email",
)
```

A correction should keep both values available for editing. After success,
check that both fields reset and that no required-field error appears on
the empty email field. Resetting form controls does not erase a stored
post or clear the browser's autofill history.

## Edit an existing placement

For the board in `examples/board/board.py`, the form is child 1 of the
outer column, counting from zero. A Rust editor can propose the change
without importing the application.

```rust
let proposal = hug_author::set_form_success(
    &files, "board.py", "home", &[1],
    &["email".into(), "text".into()], Some("email"), None,
)?;
```

Use an empty list to stop resetting fields. Pass `None` for focus to
remove the explicit target. Choose only public fields on the selected
form. For a record input such as `parcel`, the parent groups controls.
Only a leaf such as `parcel.weight` can receive focus. Edit nested or
unresolved targets in Python and test against the live form.

For a protected page the last argument must identify the same
provider as the page. Other placements of the same function keep their
own settings, including their [table connections](table-options.md).

Review the proposed source and the fields that will be cleared. Hug
refuses to discard comments inside a replaced expression. The editor
must check for external changes before writing. Reopen a changed page
and reselect the form before trying again.

## Record and correct in one view

For two writers, keep a single recent list. Use
`refresh_on=(add.success, edit.success)` on the table, where `add` and
`edit` are separate placed forms on this page. Success from either
refreshes the same reader once. Rejection preserves the draft. Removing
the connection leaves a manually refreshable list. Use Python for
multi-form connections in this beta. Studio editing of a tuple is unverified.

Use `clear_on_success=["note", "minutes_ago"]` to clear text and reset a
numeric control to its declared number, including zero. Otherwise a blank
number would make the next submission invalid. A number without a default
still clears to empty. If the browser cannot confirm a write, refresh the
list before considering a second submission.
