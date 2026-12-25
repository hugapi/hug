# Maple Street tool library

Two volunteers run a neighborhood tool exchange. A bike pump, fruit
picker and tile cutter each have one copy. At checkout the volunteer
writes a fresh number on a paper slip. At the returns desk the volunteer
matches that number to the tool. Both desks need an accurate shelf count
even when the other person has the last copy.

[The app](library.py) is for trusted volunteers using a local demo. Use
fictional numbers only. A slip identifies a loan. Anyone with access to
the local app can submit either form. There are no accounts or borrower
records. Keep the disposable SQLite ledger on the demo machine.

## Run both desks

Activate the [installed wheel environment](../../docs/runtime.md).
Work on a copy. From the checkout root in a POSIX shell, run the following.

```sh
DEMO=$(mktemp -d)
cp designer/research/acceptance/library.py "$DEMO/"
cd "$DEMO"
hug check --strict library.py
hug dev library.py
```

Open the printed local address. In another browser profile open the same
address with `/returns` appended. The server creates `loans.sqlite3` in
the working directory when the shelf is first read.

1. Choose **Fruit picker**, type `72418` in **Slip** and press **Lend tool**.
   The slip clears and regains focus. The shelf changes to **On loan**.
2. At the returns desk choose **Refresh** or wait for the 30-second check.
   Only tool and status belong in the table. Try slip `72419` first. The
   server denies the mismatched return. With scripts enabled Hug hides the
   stale shelf. Reload to check the outcome before trying the correct slip.
3. Return the fruit picker with `72418`. Refresh the checkout desk and
   lend it again on `72419`. A second return on `72418` must leave the new
   loan open. Stop and restart the server to check the ledger.

The status table can be stale. A unique index admits one open loan per
tool. A slip can be used only once, even after return. A return updates
only a matching open loan. The application applies these rules inside the
database write. The browser never decides who gets the last tool.

## Authoring challenge

Stop the trusted runtime before editing. Use `hug design library.py` on
the same copy with a page-capable editor. The [installed tests](test_library.py)
exercise the page inspector directly through its local API.

1. Select **checkout**. Find the heading, instructions and row containing
   the loan form and shelf table. Inspect the link from `loan.success` to
   the table. The sketch has field and column names, no live loans.
2. Change the title to **Saturday tool library** and the button to
   **Check out tool**. Review the Python diff. Only two string literals
   should change, including the button caption at the earlier local form
   assignment. Save and reopen. Repeat a checkout with a fresh slip in
   `hug dev library.py`.
3. Select **returns**. The reusable Python helper `_desk_note` creates
   two sections. Expect two read-only placeholders. On the tested editor
   this makes the entire page read-only, including its literal heading.
   Edit the missing-slip guidance in Python and check both notes in the
   running page. Preserve the helper and its two call sites.
4. In a fresh copy, change the `loan,` child of `hug.row` to
   `hug.column(loan),`. Compare `hug check --strict library.py`, the page
   inspector and a live checkout. Then compare `hug inspect lend --json`
   with the live tool chooser. Record discrepancies before deciding which
   parts should be editable.

## Reproduce the checks

From the repository root, run the first command with both wheels installed.
The second also needs [Playwright and Chromium](../../benchmarks/browser.md).
Both create temporary copies and bind only to loopback.

```sh
python -IB designer/research/acceptance/test_library.py -v
python -IB designer/research/acceptance/browser_walk.py -v
```

### First run

On 25 December 2026 all four [installed tests](test_library.py) passed on
Linux x86-64 with CPython 3.12.16. They exercised independent sessions,
a restart, denied stale writes, invalid inputs, an injected SQLite abort
followed by a deliberate retry, a changed draft after review and an exact
save. Opening the guarded returns page left no import marker or database.
The [Chromium walk](browser_walk.py) passed with Playwright 1.66.1 and
Chromium 161.0.8219.4. It checked keyboard submission, reset and focus,
both tables, denial feedback and page width at 1,260 and 320 CSS pixels.
These checks exercise the running application and the editor service.
They do not measure unaided user time.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `d885d5ab53a2d3b59fe22fa4231fe17ed67ea7848a56e2315bf33ca1a433975c` |
| hug-designer 0.1.0a1 | `6ceb49b15351519b8811e4b49866aaa415fe2394210a14d6b11eb023a05f081a` |

Two limits surfaced in step 4 on this pair. Wrapping the form made the
[strict checker](../../../docs/table-checks.md) report `HUG-TABLE-005`.
The page inspector still recognized the layout and a live loan updated
the shelf. The shared `Tool = Literal[...]` alias gave the runtime a
three-choice menu. Static inspection left the control unresolved and
both standalone action previews returned HTTP 409. The checkout **page**
remained editable. Keep one tool list for both desks and the shelf.

### Retest after the source checker update

On 25 December 2026 the new Hug wheel resolved both issues from step 4.
The nested page passed `hug check --strict`. Both `hug inspect` reports
and both standalone hug designer previews displayed the same three tools
in order. The page inspector followed the form's success event through
the extra column to the shelf table.

In Chromium, selecting the nested loan form and choosing **On success,
refresh shelf** revealed `loan.success`. Changing the title and button,
reviewing, saving and reopening changed only the two expected Python
literals. The working page refreshed the shelf after checkout. The
returns page still showed two placeholders with no **Edit layout**
button. The new editor and the preceding build
`70046f8ba1d2878db238bfa5455af672b8d5a3e510e63e3ce082c1b0052b7824`
both passed this rehearsal.

The first replay of the live browser walk caught changed denial behavior.
A rejected return now hides stale rows and the refresh link. Focus moves
to advice to check the outcome, and the draft slip remains visible.
The revised walk checks all three effects before reloading. All four
installed tests, the revised browser walk and the nested authoring
rehearsal passed together on the following pair.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `c109d0e7da2389ec00240c11dcd485baa08046808db655a55360f2d4ddf6c78d` |
| hug-designer 0.1.0a1 | `24e133024cf7d65f4e7ad1e82bd063dc0c65c53163e4e4aaa929ebc2d2a35fc8` |
