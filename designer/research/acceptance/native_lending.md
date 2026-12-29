# Keep an open loan through a two-desk redesign

A volunteer wants different instructions for a lost slip. The library
also wants a short shelf list at each desk. Can a volunteer page through
checkout, switch to returns and come back without losing the current
shelf position or an unfinished loan? Can an old return close a new loan?

This local exercise uses [Maple Street](library.py) with fictional paper
slips. Anyone who reaches the application can try either action. A slip
identifies a loan. It provides no proof of identity.

## Change the notices and shelves

Use the [native installation](../../docs/native.md). In a disposable copy,
[issue the first loan](lending.md#prepare-the-first-loan) for **Fruit picker**
on `72418`. Stop the server. Make the documented
[one-time Python change](lending.md#make-the-existing-component-editable)
to give `desk_note` named inputs. This step makes the private, positional
helper a reusable public section. Leave `loans.sqlite3` in place.

Start `hug design --native library.py`. Check the access notes and Python
diff for each change. Approve only the intended edits.

1. Open **checkout**. Select the outer column. Under **Page → Insert
   shared section**, choose `desk_note`. Put **New loan** last and enter
   **Use a fresh paper slip.** for the instructions. Save.
2. Open **returns** and select the notice with **Missing slip**. Choose
   **Page → Edit section text** and find **Every use** for **Ask the desk
   lead for help.** Choose **Give each use its own text** and name the
   new input `reminder`. Preview both affected pages. Check one preserved
   reminder at checkout and two at returns. Save.
3. Edit the same notice again. Choose **This use · reminder** and enter
   **Attach a note and tell the desk lead.** This time only one argument
   should change.
4. On each page select the shelf table. Choose **Page → Form or table
   options**, then change **Rows per page** from 3 to 2. Keep automatic
   refresh at 30 seconds, `loan.success` for checkout and `handoff.success`
   for returns. Each shelf should still publish just tool and status.
5. Under **Page → Site appearance**, add **Checkout** for `/` and
   **Returns** for `/returns`. Save and reopen with
   `hug design --web library.py`. Only **Missing slip** should show
   the new reminder. Previews should contain no live loan data.

## Test an old slip in both applications

After reviewing the saved Python, start `hug ui --web library.py`.
In separate browser profiles, open checkout and returns. Enter `72418`
for the fruit picker at returns without submitting. At checkout, choose
**Older**. The last row is **Tile cutter**. Returns should still show
the fruit picker.

In a second terminal in the same directory run `hug ui --native library.py`.
At checkout, choose **Older** and enter `72419` without submitting. Switch to
**Returns**. The fruit picker should be on the first page. Return it on
`72418`. The slip clears and regains focus. Switch back to **Checkout**.
Check for the tile cutter and the unsent `72419`. Choose **Newest** and
lend the fruit picker on `72419`. Close the desktop window.

Submit the old slip in the browser. A rejection should leave the new
loan open. Refresh checkout and verify it stays on the last page until
you choose **Newest**. Stop the server. Open **returns** in the native
editor, choose **Run app** and check the file and `/returns` address
before trusting this example. Try `72418` once more. The application
raises `PermissionError` for an unmatched open loan, so **Access required.**
can mean an old slip here. Verify the current slip before trying again.
After a restart, return the tool on `72419`.

## Repeat the installed check

From the checkout root, use an active Qt environment with matching wheels
and [Playwright](../../benchmarks/browser.md). If Playwright uses another
interpreter, set `HUG_STUDIO_BROWSER_PYTHON` to its absolute path.

```sh
export QT_QPA_PLATFORM=offscreen GUIBUILDER_BROWSER=chromium
python -IB designer/research/acceptance/native_lending.py -v
```

The driver (`7d29a570:designer/research/acceptance/native_lending.py`) uses the [browser study's](test_lending.py)
expected Python for the three notice edits. It independently constructs
the two shelf changes and menu. It replays each of the six reviewed diffs,
checks the saved bytes, verifies an import marker stays absent and
compares the ledger bytes throughout design.

The [browser helper](native_lending_web.py) runs the saved application on
loopback. While the 320-pixel returns form is filled, another process
runs the same application plus a test-only Qt observer (`7d29a570:designer/research/acceptance/native_lending_worker.py`)
on the same SQLite file. A second launch goes through the installed editor's
trust dialog for the selected returns page. The observer opens only the
temporary test project. It never appears in the edited application.

| Check | Observed outcome |
| --- | --- |
| Paging | Checkout kept the tile cutter and its unsent slip across desktop navigation. Returns opened on the first page. A browser refresh kept checkout on its last page. |
| Successful actions | Each desk refreshed its own table. The tool choice stayed selected. The slip cleared and regained focus. |
| Earlier return | HTTP 403 focused the browser warning and removed the stale table. The desktop retained the old slip and focused the submit button. Both refusals left `72419` open. |
| Final restart | A fresh browser worker accepted `72419`. SQLite held two completed loans. |

The scripted check passed on 25 December 2026 on Linux x86-64 with
CPython 3.15.2, Qt and PySide6 6.11.2 and protocol 26. Playwright
1.66.1 ran on CPython 3.12.16 with Chromium 161.0.8219.4, Firefox
162.0.1 and WebKit 27.2.

| Installed wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |
| hug-studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |

An earlier editor refused shelf options beside a shared display section.
The regression check (`7d29a570:designer/tests/qt_options.py`) covers the corrected
public-page case. This exercise preserves polling settings. The separate
[handover study](lending_handover.md) waits for a real poll and tests
simultaneous submissions. Neither test measures volunteer comprehension
or establishes safety across multiple hosts.
