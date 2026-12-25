# Make the board quieter

The [board](../../examples/board/board.py) shows twenty messages per
page, with the date first. It refreshes immediately after you post and
checks for other people's posts every thirty seconds. We'll keep the
first behavior and turn off the periodic checks.

From the checkout root, try it in a disposable copy with
[both wheels installed](../tools/README.md).

```sh
DEMO=$(mktemp -d)
cp examples/board/board.py "$DEMO/"
cd "$DEMO"
hug design --web board.py:home
```

## Change a saved table

1. Select **recent_posts** in the outline. Check the reader and the
   `composer.success` event. Choose **Table options** in the inspector.
   If you're editing the layout, save or discard that draft first.
2. Set **Rows per page** to `10`. Move `text` above `created` using
   **Move text up**. With the keyboard, press Enter on the arrow.
   Focus follows the moved column.
3. Clear **Automatic refresh**. The interval becomes unavailable.
   Choose **Review table**. Check that the diff removes `refresh_every`
   and leaves `refresh_on` alone. **Back to table options** keeps your
   choices. Escape from the options dialog cancels them.
4. Acknowledge the review and choose **Save page change**. In
   `board.py`, check that the table now reads as follows.

```python
hug.table(
    recent_posts,
    columns=["text", "created"],
    page_size=10,
    refresh_on=composer.success,
)
```

Read the entire example before [running it locally](run.md). In one
tab post **Doors at six** as `reader@example.org`. The message should
appear immediately, before its date. The example stores the address in
SQLite and keeps it out of the public table. Use fictional data. A
second visitor can reload to see the new post. Save drafts before
reloading the page.

Stop the app. Choose **Undo page change** to review restoring the
original table, or reopen **Table options**, enable **Automatic
refresh** and enter `15` seconds. Check the cost and access rules for
each reader invocation before turning polling on. On a protected page,
verify the identity provider in the review. A reader must enforce the
viewer's access on every request.

## What stays in Python

- Reorder existing explicit columns only. To add or remove a field,
  review the reader and the public projection together in Python. A
  table with implicit columns has no **Table options** button.
- Choose 1 through 100 rows and a positive whole number of seconds if
  polling is on. To change the form event, use
  [Change table refresh](manage.md). Keys, invalidation events and
  neighboring tables survive the options edit.
- Column literals keep their quotes. Comments stay in their original
  positions. Check that any column-specific notes still make sense.
  If the reader, page or provider changed during review, reopen the
  page, select the table again and inspect the new diff. See
  [hug's table rules](../../docs/table-options.md).

## Installed checks

Use the [paired environments and browser setup](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_table_runtime.py" -v
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_table_browser.py" -v
```

The runtime checks exercise two accounts, a rejected submission,
source conflicts, undo and redo. The browser checks include keyboard
movement, cancellation, save and reopen at the default viewport, and
dialog layout at viewport widths of 320 and 1280 pixels. Set `HUG_AXE_JS` to include the
automated accessibility scan. Use `GUIBUILDER_BROWSER` to select
`chromium`, `firefox` or `webkit`.
