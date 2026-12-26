# Build a personal expense tracker and a review queue

A studio employee wants to record costs, file them privately and see
what remains pending. A second page lets a manager approve eligible
expenses. Start with ordinary Python actions, create both pages in
hug studio, then run the saved application with Hug alone.

This exercise uses fictional data and **one demo account per local
process**. Anyone who can reach its local address shares that account.
Use a trusted machine and keep the process local. Changing the operator's
environment selects another identity. This setup provides no sign-in.
The [concurrent filing exercise](expense-sessions.md) uses separate
authenticated test accounts on one worker and checks failure recovery.

## Prepare a disposable project

From the checkout root with [both wheels installed](../../docs/runtime.md),
run these commands in a POSIX shell.

```sh
DEMO=$(mktemp -d)
cp examples/expenses/expenses.py "$DEMO/ledger.py"
cp designer/research/acceptance/expenses.py "$DEMO/"
cd "$DEMO"
hug design --web .
```

The first copy is the [Hug expense ledger](../../../examples/expenses/expenses.py).
It retains its CLI, SQLite write locks, account limits and approval policy.
The [studio actions](expenses.py) add categories, filtered reports, two
page access providers and public table columns. Inspect both files first.
No database is needed for design.

## Create the personal page

1. Choose **New page**. Set **Page heading** to **My expenses**,
   **Page function** to `personal` and **Page access** to `account`
   from `expenses.py`. Keep `app.py` and `/`. Choose **Create draft**.
2. Add the following components in order from `expenses.py`. Use the
   component search to narrow the choices. In **Clear on success**, use
   Space to check the fields shown. Use the arrow keys for **Focus on
   success** and **Refresh after**.

| Add | Caption or columns | After success |
| --- | --- | --- |
| Form · `record` | Record expense | Clear `purpose` and `amount_cents`. Focus `purpose`. |
| Table · `mine` | `id, purpose, amount_cents, status` | Refresh after `record_form.success`. |
| Text | Use filing revision 0 for new entries. To refile, choose Show report and enter the latest revision. | |
| Form · `categorize` | Set category | Clear and focus `expense_id`. |
| Form · `report` | Show report | Leave the filters selected. |

3. Press **Ctrl+S**. Check the new `app.py`. The decorator should use
   `provide={"_actor": account}`. The table reads only the current
   person's expenses. The form never requests an account name. Inspect
   the inputs, imports and refresh event before acknowledging the
   review and choosing **Save changes**.

## Add the review page

With `personal` selected, choose **Manage page** then **Add page to this
file**. Set the heading to **Ready for approval**, page function to
`review` and route to `/review`. Select the `reviewer` provider explicitly.
Create the draft, then add both components from `expenses.py`.

| Add | Caption or columns | After success |
| --- | --- | --- |
| Form · `authorize` | Approve expense | Clear and focus `expense_id`. |
| Table · `eligible` | `id, purpose, amount_cents, submitted_by` | Refresh after `authorize_form.success`. |

Review the Python again. Expect `provide={"_actor": reviewer}` on
`/review` and the original provider on `/`. A manager sees eligible
team expenses. The reader omits the personal filing category. The
approval action rechecks permission against the current row under a
write lock. A visible row gives no lasting permission to approve it.

Save and close the editor. Compare your work with `ENTRY` in the
[installed test](test_expenses.py). The test builds these pages through
the actual browser controls and checks the exact resulting Python.
Run only code that you have reviewed.

## Try three accounts

In the same directory, use a matching Hug-only installation. Stop the
worker with Ctrl+C between roles. Open the specified path on each
reported loopback address. All workers share `expenses.sqlite3`.

1. Run `EXPENSES_ACTOR=alex hug dev app.py` and open `/`. Enter **Train**
   and `-1` cents. The form should retain both values, mark the amount
   and leave the table empty. Correct it to `50000`. Add **Lunch** for
   `850` and **Hotel** for `50001`. Each save clears both inputs,
   focuses purpose and refreshes the personal table.
2. On a fresh ledger, file expense 1 under **Supplies** with **Filing
   Revision** set to 0. Choose **Show report** and find revision 1
   beside the train. To change it to **Travel**, enter expense 1 and
   filing revision 1. That saves revision 2. File expense 2 under
   **Meals** with revision 0 and leave expense 3 unfiled.
   Choose **Show report** again. All expenses total
   100,851 cents. Filter on **Pending** and **Travel** to see only the
   50,000-cent train. Alex should receive HTTP 403 at `/review`.
3. Run `EXPENSES_ACTOR=max hug dev app.py` and open `/review`. Max can
   approve the train at exactly USD 500. The hotel exceeds the limit
   by one cent. Trying its number directly should also be denied.
4. Run `EXPENSES_ACTOR=lee hug dev app.py`. Use `/review` to approve
   the hotel. Lee has finance authority for the studio team.
5. Restart as Alex. Filter the report on **Approved** and **All**.
   Expect 100,001 cents. **Pending** and **Meals** should show the
   850-cent lunch. The original records and personal categories survive
   each restart.

## What to check when changing the app

- The shared [ledger rules](../../../examples/expenses/README.md) control
  team boundaries, self-approval, completed reviews and the manager limit.
  Only the owner can replace a category. The write transaction checks
  the team, submitter and filing revision. An unfiled expense starts at
  revision 0. Every successful filing increments its revision, including
  a return to a previous category. If a form is stale, choose **Show
  report** and read the revision on that expense before trying again.
  Use status and category filters to find older expenses.
- **Show report** recalculates totals across every matching expense
  before displaying the twenty newest matches. The personal table shows
  the twenty newest entries. Refresh it after an external decision.
  Changing a category or receiving approval in another session does
  not rerun a previously displayed report.
- The first filing or report initializes a local `filing` table. On
  older scratch ledgers it adds a revision column under a write lock,
  starting existing filings at 1. Close older workers before upgrading.
  Their code would change a category without incrementing the revision.
  The actions depend on the ledger's `_actor`, `_ledger` and schema.
  Protect the unencrypted local database and review changes to either
  module together. The demo sends no payments.

## Repeat the automated checks

From the checkout root with the [two environments](../../docs/runtime.md)
and [Chromium](../../benchmarks/browser.md) ready, run the following.

```sh
export GUIBUILDER_HUG_ONLY_PYTHON="$CHECK/only/bin/python"
"$CHECK/both/bin/python" -IB designer/research/acceptance/test_expenses.py -v
```

The first case builds both pages from scratch, checks an import marker,
tests the invalid amount, records and files expenses, then opens both
reviewer sessions. The second reviewer cannot overwrite the manager's
decision from a stale form. Two further cases use the checked entry
source. They verify self-approval, forged identity, cross-team and
cross-account denials and a 21-row report whose oldest item still counts.

The [newer run](expense-sessions.md#evidence) includes the filing
revision check and the account-limit field error. In the original run
all three cases passed on 25 December 2026 on Linux x86-64, CPython
3.12.16, Playwright 1.66.1 and Chromium 161.0.8219.4. This is scripted
evidence for a disposable project and local roles.

| Wheel | SHA-256 |
| --- | --- |
| Hug 3.0.0a2 at `7e9ca7d8` | `bfc8e90cfcabdaedfade5b50f4103127acfb9288e2a2ec190633c2d6da900462` |
| hug-studio 0.1.0a1 | `ae7d127eba97ae5cabdb1d9ee05952dc5a483d7770c2608c23fef78a6e9bd8da` |
