# Two people filing expenses at once

An employee records a fare and the browser loses the confirmation.
Another employee sees an error when recording stationery. Retrying both
requests would duplicate the fare. The [signed-in exercise](test_expense_sessions.py)
checks which writes reached the ledger and how each person can recover.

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

## Evidence

On 25 December 2026 the five scripted cases passed in Chromium
161.0.8219.4, Firefox 162.0.1 and WebKit 27.2 on Linux x86-64 with
CPython 3.12.16 and Playwright 1.66.1. The three [original checks](test_expenses.py)
also passed in Chromium on this protocol 23 pair.

| Installed wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 | `651fe43de5c456830c2f7528424257b08854ef5062d68b6939e6a48f696f4193` |
| hug-studio 0.1.0a1 | `7b16ce9e464860134abf641df95c874db1de6fec662b754b9d38a0721b64a6d3` |

No external sign-in service, payment system or real accounts were used.
The exercise supplies no evidence of human interpretation, production
identity management or durability during host failure.
