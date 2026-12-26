# Two people filing expenses at once

An employee records a fare and the browser loses the confirmation.
Another employee sees an error when recording stationery. Retrying both
requests in the original application could duplicate the fare.
The [signed-in exercise](test_expense_sessions.py) checks which writes
reached the ledger and how each person can recover.
A separate variant lets an employee [confirm the original expense by
receipt reference](#retry-with-a-receipt-reference).

## Run locally

Use the [paired installations](../../docs/runtime.md). Install Playwright
and its browsers in the test environment. Use fictional data on loopback.
From the checkout root in a POSIX shell, run the following.

```sh
unset GUIBUILDER_BIN
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
for engine in chromium firefox webkit; do
    GUIBUILDER_BROWSER="$engine" "$CHECK/both/bin/python" -IB \
        designer/research/acceptance/test_expense_sessions.py -v
done
```

The test starts from [the two saved pages](test_expenses.py) in the
[studio exercise](expenses.md). In a disposable project it replaces the
process-wide account selector with a provider that checks a fresh bearer
credential per account. The credentials reach only the test worker and
requests to its loopback address. The copied submit and approval functions
take the verified account directly. Their transactions, the account list
and the [approval policy](../../../examples/expenses/expenses.py) remain
in place. The test never accepts an identity from a form field.

The browser changes the personal heading in hug studio. The check
compares every file before starting the application with Hug alone.
An unexpected import, database or second source edit would fail the check.
For each race, two independent sessions send requests with their own
cookies and form tokens. A barrier inside the worker requires both
operations to arrive before either proceeds with the write.

## What happened

| Simultaneous actions | Observed result |
| --- | --- |
| Alex recorded a 3,100-cent fare and Jo recorded 890 cents of supplies. Both filed categories. | Both writes persisted in each round. Each person saw only their own row. Jo could not refile Alex’s expense. |
| Max and Lee approved the same fare. | One request succeeded and one returned 403. The stored reviewer was the winner. A warehouse reviewer and a forged actor field were also refused. |
| Two Alex sessions assigned different categories to one unfiled expense. | One request succeeded and one returned 400. A stale form marked **Filing Revision**. After **Show report**, entering the current revision allowed a deliberate change. |
| Two one-cent charges competed for the account’s final cent. | One was accepted. The other returned 400. A further attempt marked **Amount Cents**. A deliberately inconsistent older ledger still caused a server error without another write. |

Earlier runs exposed two defects in the [studio actions](expenses.py).
Both competing category requests had succeeded, leaving the last value.
Checking the previous category alone still missed edits that returned
to the original value. The action now checks ownership and the expected
filing revision, then increments the revision under the same SQLite
write lock. The account race originally returned 500 to the losing request. The adapter now recognizes
the ledger’s exact over-limit refusal as a field error. Recheck the adapter
if the CLI changes that message.

## Refile after another session changed the same expense

The old scratch ledger stored **Travel** without a revision. Opening
**Show report** kept the category and initialized revision 1. Another
session changed it to **Meals** at revision 2 and back to **Travel** at
revision 3. The earlier report still showed the right category and the
wrong revision. The attempt to file under **Supplies** was refused. The browser
kept revision 1 visible and marked the field for correction.

Negative, outdated, future and nonnumeric revisions were refused.
Another employee could not refile the expense even with revision 3.
After restart, a fresh report still showed **Travel** at revision 3.
Submitting that revision allowed **Supplies** and produced revision 4.
Old workers must be stopped before using the upgraded ledger. They
would not increment the new column.

## Recover a submission

- **Rolled back.** A test trigger aborted the insert for Jo. A focused
  error asked Jo to check the outcome. The draft retained the purpose
  and amount. A separate query confirmed zero rows. After refreshing
  the list and removing the fault, Jo retried once and saw one entry.
- **Committed without confirmation.** The test discarded the successful
  redirect for Alex before it reached the browser. A focused warning
  asked Alex to refresh. The fare appeared on refresh and the draft
  remained populated. Alex did not submit it again. The ledger contained
  exactly two records after restart. The old credential was refused.
  Alex’s new session reported one fare for 3,100 cents.

Use a trusted ledger check for ambiguous outcomes. The personal view
shows only the newest twenty entries. This example has no idempotency
key and a repeated submission can create a second record. The test uses
distinct fictional purposes and a known starting state.

## Retry with a receipt reference

The separate `receipt_project()` variant in the [same exercise](test_expense_sessions.py)
asks the employee for a reference such as **RAIL-042**. Use one reference per
receipt. If confirmation is lost, check the list. To confirm the expense,
submit **the same reference, purpose and amount** from the same account.
A different reference can create another charge, even for an identical
purpose and amount. Seek a trusted ledger check if the reference is unknown.

The variant uses a fresh SQLite ledger. A unique constraint on the expense
row covers the verified team, account and receipt reference. The application
trims surrounding spaces, stores the reference in uppercase and compares
the trimmed purpose and integer cents. A reference has 1–48 ASCII letters,
digits or hyphens and starts with a letter or digit. Under one
`BEGIN IMMEDIATE` transaction, the application checks the reference first.
A matching retry returns the original expense number. A conflict marks
**Receipt Reference** for correction. Only a new receipt goes through
the balance check and insert. The submitter’s list shows references.
The approval list omits them.

| Scripted exercise | Observed result |
| --- | --- |
| The browser lost the successful redirect after Alex submitted **rail-042**. | The warning received focus. All three fields retained their values. A second POST happened only after pressing **Record expense** again. The page confirmed expense 1, showed one row, cleared the fields and focused the reference. |
| Alex filed the fare under **Travel**, Max approved it and twenty newer expenses displaced it from the list. | After restart and a fresh sign-in, **RAIL-042** confirmed expense 1. A changed amount and a changed purpose were both refused. The ledger still held 21 expenses totaling 8,100 cents, the approval and filing revision 1. |
| Two sessions sent identical bus receipts. Two more disputed a print bill of 600 or 660 cents. | Both bus requests succeeded with one row. One print request succeeded. The other returned 400. A retry of the winner left its amount unchanged. |
| Jo reused Alex’s bus reference for stationery. | Each account retained its own expense. Jo saw only the stationery. Invalid references and an attempt to supply the account in the form were refused. |
| One trigger aborted Jo’s insert after SQLite added the row. Another silently skipped the insert. | Each attempt returned 500 and left only the opening balance. After removing the faults and restarting, a retry filled the final 890 cents of the account limit. A repeat succeeded without increasing the balance. A new receipt for the same amount failed. |

This is application policy in the disposable Python copy. It leaves the
original ledger example and pages unchanged. It does not migrate existing
ledgers, reconcile different references for the same receipt or coordinate
writes to an external payment service.

## Evidence

On 25 December 2026 all eight scripted cases passed in Chromium
161.0.8219.4, Firefox 162.0.1 and WebKit 27.2 on Linux x86-64 with
CPython 3.12.16 and Playwright 1.66.1. The three [original checks](test_expenses.py)
also passed in Chromium on this protocol 23 pair with the ledger from
hug revision `4aed4f11`.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `dab3b2340252ab6314d5edea8bc4e7ed1491c2caeedee21087a6eef339c33544` |
| hug-studio 0.1.0a1 | `ec3a9c5d6666fb8550eb796d4e40208657a4ed333479bc89405b726faf3cec4b` |

No external sign-in service, payment system or real accounts were used.
The exercise supplies no evidence of human interpretation, production
identity management or durability during host failure.
