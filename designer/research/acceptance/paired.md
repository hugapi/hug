# Quote a print run from an empty folder

A print studio quotes up to 50 copies on smooth or cotton paper. Framing
costs USD 12 per print. The customer should see a total or a quantity
message. Only the studio needs its stock lot codes.

Use the [paired installation](../../tools/README.md). This is a local
exercise with fictional stock and no orders, accounts or payment handling.

## Make both modules

1. Run `hug design --web` in an empty, disposable directory. Choose **New
   function**. Set **Python file** to `pricing.py`, **Function name** to
   `quote_prints` and **Return type** to `str`.
2. Check **Create a page for this function** with Space. Set **Page file**
   to `app.py`, **Page function** to `estimate`, **Route** to `/prints`
   and **Page heading** to `Estimate a print run`.
3. Replace both sample inputs and use **Add input** for the third.
   Leave **Allow None** off. For `paper` enter `smooth` and `cotton`
   on separate lines under **Choices** before choosing the default.

| Input | Python type | Default | Default value |
| --- | --- | --- | --- |
| `copies` | `int` | Required | |
| `paper` | `str` | Use a value | `smooth` |
| `framed` | `bool` | Use a value | False |

4. Inspect the sample preview and choose **Review function and page**.
   Expect two new files. The function uses `Literal` to restrict paper.
   The page imports `quote_prints` and registers GET and POST at `/prints`.
   Anyone who can reach the running page can submit the form. This
   exercise deliberately makes the quote public.
5. Acknowledge the review and choose **Save function and page**. Inspect
   `app.py` and `pricing.py`. Before coding, try **Undo function creation**
   and **Redo function creation** in the same session. Check the two
   diffs each time. Undo withdraws the page first. Redo restores the
   function first. See [grouped saves](../../docs/transaction.md) for
   what happens if a write stops midway.

## Finish the calculation

After redo, choose **Go to function**. The source location should read
`pricing.py:10` for the placeholder body. Close the dialog with Escape.
In `pricing.py` replace the single `raise NotImplementedError` line with
this body, retaining its indentation.

```python
    if not 1 <= copies <= 50:
        return "Choose 1 to 50 prints."
    stock = {"smooth": ("lot-canary-S", 9), "cotton": ("lot-canary-C", 15)}
    _lot, price = stock[paper]
    return f"USD {copies * (price + (12 if framed else 0))}"
```

The example codes are visible in local source. They stay out of the
signature, defaults, result and rendered form. The function returns a
message outside the supported range. Hug checks the integer and paper
types before calling it.

Save the Python file. The original creation undo should now refuse
to remove your implementation. Use your editor and version control
to revise it. Use **Choose a function or page** to return to `estimate`.
Choose **Edit layout**, select
`quote_prints` and press Enter. Set **Button caption** to `Estimate`.
Use **Ctrl+S** to inspect the change and choose **Save changes**. Only
the form line in `app.py` should change.

```diff
-    form = hug.form(quote_prints)
+    form = hug.form(quote_prints, button="Estimate")
```

Review both complete files before running them. Close the editor, switch
to the matching Hug-only environment in that directory and run
`hug dev app.py`. Open `/prints` on the reported local address. Stop the
worker with Ctrl+C after testing.

| Copies | Paper | Framed | Expected output |
| --- | --- | --- | --- |
| 2 | smooth | No | USD 18 |
| 2 | cotton | Yes | USD 54 |
| 51 | smooth | No | Choose 1 to 50 prints. |

## Reproduce the checks

From the checkout root with the paired Python environment active, point
`GUIBUILDER_HUG_ONLY_PYTHON` to the second environment's interpreter.
The [installed cases](test_paired.py) use only temporary projects and
loopback servers.

```sh
python -IB designer/research/acceptance/test_paired.py -v
```

The checks compare every added line and the saved bytes, leave an
unfinished edit on disk during a pending undo and detect any import of
the pricing module during a caption edit. A new caller prevents undo.
A sibling, a companion or a new file at either destination invalidates
the previous review. A real Hug-only worker rejects a POST missing the
session cookie with HTTP 403. A non-integer count, an unknown stock
type and a forged `_lot` field each return HTTP 400.

The installed interruption check places a synthetic, malformed recovery
record in the test project. It verifies that both a save and a previously
reviewed launch are blocked. The separate [Rust interruption
test](../../docs/transaction.md#rehearse-an-interrupted-pair) stops an
actual child during creation and undo. Follow the [recovery
instructions](../../docs/transaction.md#if-a-save-stops-partway-through)
for a real interruption.

All five installed cases passed on 25 December 2026 on Linux x86-64
with CPython 3.12.16. A separate scripted Chromium 161.0.8219.4 check
created the pair, undid and redid the save, followed the function link,
reloaded the implementation and saved the caption.
Two framed cotton prints returned USD 54 at 320 CSS pixels with
JavaScript disabled and at 1280 with JavaScript enabled. These checks
measure behavior with known inputs. They provide no human timing data.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `ebbfefe2` | `165aa9c19796c5dc0573aa0113091e0a8d2e21ac946b7efa6eb82146fef524b9` |
| hug-studio 0.1.0a1, py3-none | `f6630cb0aaa6714b8896d43981ca54f18f7a0c43e758d414a0e73786e468d367` |
