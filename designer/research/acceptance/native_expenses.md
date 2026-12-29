# File a travel expense in Qt and review it on the web

Alex submits two charges. Max can approve the 50,000-cent train fare, while
the 50,001-cent hotel bill needs finance. Both interfaces use the same
[ledger policy](../../../examples/expenses/expenses.py) and the same
[filing and reporting functions](expenses.py). A separate run starts
the approval queue in its own native window.

## Reproduce the checks

Use a [paired installation with Qt](../../docs/native.md) that supports
`hug ui --native --page`. Run this command from the checkout root.

```sh
QT_QPA_PLATFORM=offscreen python -IB designer/research/acceptance/native_expenses.py -v
```

The driver (`7d29a570:designer/research/acceptance/native_expenses.py`) uses the exact two-page Python source
asserted by the [web authoring exercise](test_expenses.py). It creates a
disposable directory and SQLite ledger for each case. The native editor
changes one heading. The test compares the complete file before and after
saving and verifies that the policy and actions stay byte-for-byte intact.

For the live Qt runs, a separate copy adds a test-only lifespan hook.
The observer (`7d29a570:designer/research/acceptance/native_expense_runtime.py`) uses Qt keyboard events and
checks visible results, input focus, error descriptions and table cells.
The web checks use HTTP against a fresh loopback worker. No browser
automation or desktop session is required.

## Try both windows

From a disposable copy of the [saved two-page project](expenses.md),
start each window separately in the directory with `app.py`, `expenses.py`
and `ledger.py`. The working directory determines which SQLite file opens.

```sh
EXPENSES_ACTOR=alex hug ui --native --sign-in app.py
EXPENSES_ACTOR=max hug ui --native --page /review --sign-in app.py
```

Use only fictional values. For this example, enter `fixture` in the masked
prompt. The example's provider ignores that text and reads the operator's
`EXPENSES_ACTOR`. Everyone using one worker shares its demo identity.
This arrangement provides no personal authentication. The studio **Run**
command clears the caller's environment, so use the explicit CLI above to
select these fictional accounts.

The personal page uses `account`. The approval queue uses `reviewer`,
which also checks the role. The native window keeps its original provider.
In a test copy with an extra link from the personal page to the approval
queue, Qt showed the link as unavailable even for Max. Opening a separate
window at `/review` runs that page's provider. The original pages and
their access rules stay intact.

## Observed results

| Check | Result |
| --- | --- |
| Edit the personal page in native hug studio | All three submit buttons were disabled and the table was empty. Cancel kept the original file. Save changed only the heading. Neither action created a database. The running Qt page and web response both showed the new heading. |
| Record and file in Qt | A negative amount preserved both entries and focused the amount. Valid saves cleared both fields, focused purpose and refreshed the table. Reusing revision 0 failed and left Supplies at revision 1. Filing again with the current revision changed the fare to Travel at revision 2. Pending Travel showed one fare for 50,000 cents. |
| Review on the web | Alex received HTTP 403 at `/review`. Max saw the fare without personal categories. Attempts to approve the hotel and Max’s own taxi returned 403. Approving the fare returned 303 and removed it from the queue. |
| Finish in the CLI and reopen Qt | Pat from another team was denied. Lee in finance approved the hotel. Alex’s CLI totals and reopened native report agreed on 100,001 cents approved and zero pending. The taxi stayed private and pending. Approved Travel showed the fare at revision 2. |
| Start another native review | The editor’s Run review selected `/review` with sign-in required and launched nothing. Omitting sign-in or using Alex failed before a ledger opened. Max saw one eligible row. Qt refused the hotel, the taxi and a second approval of the fare. Approval cleared and refocused the ID and refreshed the queue. HTTP and CLI confirmed the change. |

All three automated cases passed in four fresh processes on protocol 26
and eight on protocol 25. Both runs used Linux x86-64, CPython 3.15.2 and
Qt with PySide6 6.11.2 on 25 December 2026. The protocol 26 observer waits
for the application window after the sign-in dialog closes. A timer can
also fire while the provider is still opening the page.

The driver selects each saved function directly in the editor. An earlier
driver used a timer to select a page in the project dialog. One repeated
invocation hit the outer 60-second timeout with no diagnostic output.
Eight retries passed. The cause remains undetermined.

| Protocol | Installed wheel | SHA-256 |
| --- | --- | --- |
| 26 | hug 3.0.0a2 | `a2cf83e9b31c50d49034edef9245b4c8263ae427b0a4ae473d5ae8e8c2c47369` |
| 26 | hug-studio 0.1.0a1 | `c3ba08150a364679aead5dbf449d2c0462abc9ef927cec535292817430ab839c` |
| 25 | hug 3.0.0a2 | `906714e5b040b23720854271581c7eb88f58be48de3ee560ab7270e78c382a42` |
| 25 | hug-studio 0.1.0a1 | `4023de69eb30ebf29df7cf8f19c79c6aaf20b61654197df344d6a4cb439e18ce` |

An earlier protocol 25 build opened only `/` on desktop. Its personal
workflow and HTTP approval worked, but a native launch could not select
`/review`. Both pairs above support explicit fixed-page selection. This exercise
does not establish human usability, multi-user authentication, concurrent
writer behavior or platform coverage beyond the recorded setup. The
[concurrent filing exercise](expense-sessions.md) covers separate accounts
and races on the web.
