# Start a tool desk from selected functions

The [tool library](../research/acceptance/library.py) has two actions,
`lend` and `receive`, and an inventory reader called `shelf`. Put both
actions on one page, then decide what data to show and when to refresh it.

## Set up the example

Use a [paired installation](../tools/README.md). From the checkout root
in a POSIX shell, copy the example up to the first page declaration into
an empty directory. Keep the original file intact.

```sh
DEMO=$(mktemp -d)
sed '/^@hug\.page(/,$d' designer/research/acceptance/library.py > "$DEMO/library.py"
cd "$DEMO"
hug design --web .
```

This is a disposable local exercise with fictional loan slips. The draft
has **no access provider**. Anyone who reaches the running app can try
both actions. Use [New page](creation.md#protect-a-different-page) for a
page that needs a provider.

## Compare the proposals

1. In the project picker choose **Start from functions**. Set **Page
   function** to `desk`. Keep `app.py` and route `/`.
2. Select only `shelf` and choose **Suggest layout**. Expect **Needs a
   decision**. A function without inputs could read or change data.
   There is no form to accept.
3. Choose **Back to selection**. Clear `shelf`. In order, select `lend`,
   `receive` and `shelf`. The order in which you check the boxes sets the
   form order. Choose **Suggest layout** again.
4. Check the explanations. Both actions take a tool from a fixed list
   and a numeric slip. Both inputs are required. Each form keeps its own
   values. The reader still needs a decision. **Use draft** opens the
   forms for editing.

For a second example, selecting `create_post` and `recent_posts` from
[the board](../../examples/board/board.py) suggests grouping them.
The names alone cannot prove that one reads what the other wrote.
The proposal leaves the reader and any success event out of the draft.

## Add inventory deliberately

Read `shelf` in `library.py`. It opens the local SQLite ledger and can
initialize its schema on first use. It returns the tool and loan status.
The slip number stays in the ledger.

1. Select the outer column in **Layers**. Set **Position** to **At end**.
2. Search components for `shelf`. Choose its **Table** entry, enter
   `tool, status` under **Public columns** and choose **Add table**.
3. Set **Rows per page** to `3`. Set **Refresh after** to `lend_form.success`.
   Leave the interval empty. This connects just the lending form.
4. Choose **Review changes**. Confirm that the only change is a new
   `app.py` with the following contents. Review the imports, access and
   effects before acknowledging and choosing **Save changes**.

```python
import hug
from library import lend, receive, shelf


@hug.page("/")
def desk():
    lend_form = hug.form(lend)
    receive_form = hug.form(receive)
    return hug.column(
        hug.heading("Desk"),
        hug.heading("Lend", level=2),
        lend_form,
        hug.heading("Receive", level=2),
        receive_form,
        hug.table(
            shelf,
            columns=["tool", "status"],
            page_size=3,
            refresh_on=lend_form.success,
        ),
    )
```

## Verify both actions

[Run the trusted copy](run.md) and open a second session. Lend the
**Bike pump** with slip `101`. The lending form's success refreshes the
table. In the second session, try to receive the pump using `102`.
The return should be denied. Reload to see **On loan**. Return it with
`101`. The receiving form has no success connection. Reload to see all
three tools marked **Available**. A full page load reads the table even
when that form has no refresh event.

Stop the worker. Change a function in a text editor and review a new
proposal if you want to use its latest signature. Check an existing
`app.py` before starting another draft. The editor refuses to replace it.

## Installed checks

Run the [four checks](../tests/test_suggest_runtime.py) with the
[paired environments](runtime.md).

```sh
"$CHECK/both/bin/python" -IB "$ROOT/designer/tests/test_suggest_runtime.py" -v
```

All four passed on Linux x86-64 with CPython 3.12.16 on 25 December 2026.
They exercised the installed proposal protocol, deterministic ordering,
a hidden import marker, denied and stale selections, the board grouping
hint and the actual Python above in a hug-only worker. Invalid slip text
returned HTTP 400. A wrong return slip gave HTTP 403 and left the loan in
place. The tests checked table fragments and the single SQLite record.
They do not measure time to learn or complete the task.

| Wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 at `3e292eb2` | `bf97b26ed3b7075e9118d12db96b9022455026ac6e2154fc41820f38401b2fe5` |
| hug-studio 0.1.0a1 | `a95e1e4c98d09a764de29e4079aec016f68f74abe0a945c652a16c3ef8af1594` |
