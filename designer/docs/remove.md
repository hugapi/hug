# Keep the board and remove its submission form

Suppose a community noticeboard should remain readable after submissions
close. The [board](../../examples/board/board.py) has a heading, a form
called `composer` and a table. The table refreshes after a successful
submission and also checks for updates every 30 seconds.

**Removing the form leaves the writer in Python.** Imports, routes,
stored messages and other callers survive. To revoke permission to post,
change the writer's authorization rules and check every interface that can
call it. Hiding an input cannot enforce that decision.

## Try it in a copy

With [both wheels installed](../tools/README.md), run the following in a
POSIX shell from the checkout root.

```sh
DEMO=$(mktemp -d)
cp examples/board/board.py "$DEMO/app.py"
cd "$DEMO"
hug design --web .
```

Open `home`. Read the entire example and [run the trusted copy](run.md).
Post **Doors at six** using `reader@example.org`. Stop the application.
This example stores the address in SQLite and omits it from the public
table. Keep the exercise local and use fictional data.

## Disconnect the event

The table refers to `composer.success`. Removing either endpoint while
that reference exists would leave an unresolved connection. hug studio
refuses the operation.

1. Choose **Manage page** → **Change table refresh**.
2. Select `recent_posts`. Set **Refresh after** to **Disconnect**.
3. Choose **Review change**. Check that the diff removes only
   `refresh_on=composer.success`. Confirm the access review and save.

## Remove the placement

In the outline, select **create_post**. Check that the form's local
binding is `composer`. Choose **Remove component** in the inspector.
**Remove page** in the page menu would remove the registration for `/`.

Review both deleted pieces. The first is the assignment
`composer = hug.form(...)`. The second is its position in the column.
The handler `create_post`, reader `recent_posts` and collection should
remain. Acknowledge the review and choose **Save page change**. The
page declaration should now read as follows.

```python
@hug.page("/")
def home():
    return hug.column(
        hug.heading("Post board"),
        hug.table(
            recent_posts,
            columns=["created", "text"],
            page_size=20,
            refresh_every=30,
        ),
    )
```

Use **Undo page change**. The review restores the disconnected form.
Confirm, then review and confirm **Redo page change**. Start the trusted
copy again. Check that the message remains visible, the address stays
private and there is no form. Stop the worker before another edit.

## Handle a refusal

- If the selected form or table still has an event, remove or change the
  connection first. For a stale notice, choose **Table events** and
  **Disconnect**. Check any peer notifications in Python.
- Select one heading, text element, form or table. Keep at least one
  child in the group. Check the remaining reading and keyboard order.
- If a comment belongs to the proposed deletion, decide in Python which
  text should remain and where the comment belongs. Reopen before
  proposing the change again.
- For a [guarded page](creation.md#protect-a-different-page), check the
  provider and surviving controls. An unresolved provider or a
  concurrent edit requires a new review. Removing one of two keyed
  forms leaves its sibling's key and event in place.

## Installed checks

Use the [paired environments](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_remove_runtime.py" -v
```

On 25 December 2026 all five tests passed on Linux x86-64 with CPython
3.12.16. The SQLite file stayed byte-identical after disconnecting the
form and removing both controls. A protected page with two forms kept
its first placement and refused the removed key with HTTP 409 on a
fresh session. The tests also checked stale reviews, comment ownership,
line endings and undo/redo. An automated Chromium keyboard rehearsal
confirmed the disconnect, form removal, undo, redo and table removal.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `3c538cea` | `7b59cc850657c18ecd0135413102ae9b9b1edf4e27d797143741ab39929ae13b` |
| hug-studio 0.1.0a1 | `f3bd47487d02b1fad7e4fbb0fc04e930a247ae0826662ff8d4f000e7cc740e9c` |
