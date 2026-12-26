# A tool desk hands over an open loan

The checkout volunteer wants a list of tools still out. A second volunteer
is recording a return. Can they tell which list refreshes automatically,
change one notice at the returns desk and avoid closing a later loan with
an old paper slip?

The [scripted exercise](test_lending_handover.py) starts from
[library.py](library.py) and uses fictional slips on loopback. Anyone who
can open the demo can try either action. A slip identifies a loan. It does
not authenticate a volunteer.

## Adapt the notices without rewriting their content

The [earlier rehearsal](lending.md) added a third paragraph to a public
helper, then made that paragraph a separate input at each call. For a
change to the **existing instructions**, the helper body can stay intact.
Replace just its declaration and supply named arguments at both calls.

```python
def desk_note(*, title: str, instructions: str):
    return hug.column(hug.heading(title, level=2), hug.text(instructions))
```

For example, the second call becomes

```python
desk_note(
    title="Missing slip",
    instructions="Set the tool aside for the desk lead. Leave the loan open.",
)
```

The private positional version produced two read-only placeholders and a
409 on insertion. Renaming it to a public function is a deliberate change
to the Python interface. Check all callers first. Keep it private and edit
the strings in Python if the helper should stay out of the catalog.

## Keep the shelf live

The fixture wraps each existing form reference in two groups, using
`hug.column(hug.row(loan))` and `hug.column(hug.row(handoff))`. The original
tables still use `loan.success` and `handoff.success` with a 30-second
interval. The [table section grammar](../../../research/table-sections.md)
does not support those connections. Moving the live shelf into a section
would lose them. Instead the fixture adds one separate handover list
before the first page declaration.

```python
def outstanding():
    return [{"tool": item.tool} for item in shelf() if item.status == "On loan"]


def handover(*, title: str):
    return hug.column(
        hug.heading(title, level=2),
        hug.table(outstanding, key="pending", columns=["tool"]),
    )
```

The new reader calls the existing shelf and reads the ledger separately.
It publishes only tool names. The two reads can see different moments.
Use the shelf for current status and refresh the snapshot before counting.
The SQL update still checks the open loan, slip and tool together.

## Rehearse the change

1. Follow the [first loan](lending.md#prepare-the-first-loan) on a disposable
   copy. Leave **Fruit picker** on slip `72418`. Stop the worker before
   making the Python changes above. Keep the ledger.
2. Open `hug design --web library.py`. On both pages add **handover** at the end
   of the outer column. Enter **Shift snapshot. Refresh before counting.**
   Check the reader `outstanding`, key `pending`, column `tool` and lack of
   an account before each save.
3. On **returns**, select **Missing slip**, choose **Edit this use** and
   change `instructions` to **Keep the loan open. Ask the desk lead to find
   the original slip.** Select the handover section and change just its
   title to **Return snapshot. Refresh before counting.** Check the diff
   for each change. Checkout should retain its original title.
4. Stop the editor. Start `hug dev library.py` with hug alone. Open checkout
   and two separate returns sessions. Have both returns sessions prepare
   slip `72418`. Submit only one. The connected shelf now shows **Available**.
   The handover list still contains the tool until its own **Refresh**.
5. Refresh the checkout shelf and lend the same tool on `72419`. In the
   first returns session type an unsubmitted slip. Leave the page visible.
   After the next poll the shelf shows **On loan** and the draft retains
   its value and focus. Refresh the snapshot to include the new loan.
6. Submit the stale `72418` return in the second session. Expect a focused
   warning and no remaining tables or refresh links. Reopen the page to
   verify that the newer loan is still open.

## Evidence and limits

The test drives the installed editor API and opens the running app through
a separate hug-only worker. It independently applies all four reviewed
diffs, checks the exact Python bytes and the unchanged checkout preview
after each returns edit, and compares the SQLite bytes throughout design.
An import marker remains absent. Changing the reader between review and
save invalidates the title edit. The hand-written change survives until
the test explicitly restores the reviewed version and requests a fresh
review. The final module passes `hug check --strict`.

| Exercise | Observed result |
| --- | --- |
| An old return after the second checkout | HTTP 403. The draft slip stayed visible. Both tables disappeared. Only the later loan remained open. |
| A SQLite trigger aborts a return after restart | HTTP 500. Focus moved to the submission warning. The slip and existing shelf stayed visible. The loan was still open. |
| Two fresh sessions submit the same remaining slip together | One HTTP 303 and one HTTP 403. Each ledger row ended with one completed return. |

The last check starts two HTTP clients at a barrier. It does not assume
which request reaches SQLite first. These are local scripted results.
They do not measure volunteer comprehension, multi-host behavior or
recovery after loss of power.

The earlier protocol 22 pair allowed editing the notice **before** inserting
the table. Editing that same notice afterward returned 409 because the
display editor treated the neighboring table as opaque. The shared authoring
fix in `0823798a` resolved the mixed case on the following protocol 23 pair.

| Linux x86-64 wheel | SHA-256 |
| --- | --- |
| hug 3.0.0a2 | `7d4c588718022bc100152fbc260e23b1d0d551ace907e82c02f74198ddb78a49` |
| hug-studio 0.1.0a1 | `2fcc2978f4849b773b2fc26133496a889eaec33a958b68a4254058d9b2c36bfb` |

## Run the test

Prepare [both environments](../../docs/runtime.md) and
[Playwright](../../benchmarks/browser.md). From the checkout root run

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for browser in chromium firefox webkit; do
    GUIBUILDER_BROWSER=$browser "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_lending_handover.py -v || break
done
```

Each run waits for a real 30-second poll. The 25 December 2026 run used
CPython 3.12.16 and Playwright 1.66.1. All three browser runs passed,
including a 320 CSS pixel returns view.

| Engine | Total time including the poll |
| --- | --- |
| Chromium 161.0.8219.4 | 31.26 s |
| Firefox 162.0.1 | 33.28 s |
| WebKit 27.2 | 32.31 s |

The [four original checks](test_library.py) also passed. The
[first notice rehearsal](test_lending.py) passed in Chromium.
