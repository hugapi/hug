# Review an expense in the terminal

Use fictional data on a trusted local machine. Copy `expenses.py` to an
empty working directory and use an environment with the Hug 3 development
wheel. Start with `hug inspect --runtime expenses.py`. It lists the four
registered commands without opening the ledger.

## Walk through the decision

Set the local demo identity before running each command. These examples
use a POSIX shell. In PowerShell, set `$env:EXPENSES_ACTOR = "alex"`
before the command and change it for each account.

```sh
EXPENSES_ACTOR=alex hug run expenses.py submit "Train" 50000
EXPENSES_ACTOR=alex hug run expenses.py submit "Hotel" 50001
EXPENSES_ACTOR=max hug run expenses.py recent
```

Amounts are whole USD cents. On a fresh ledger, the train is expense 1
and the hotel is expense 2. Max sees both rows, newest first. Only the
train lists `"actions": ["Approve"]`. To see older rows, pass
`--before ID` using the oldest ID on the current page.

```sh
EXPENSES_ACTOR=max hug run expenses.py approve 1
EXPENSES_ACTOR=alex hug run expenses.py totals
```

Alex now has 50,000 approved cents and 50,001 pending. Trying
`EXPENSES_ACTOR=max hug run expenses.py approve 2` exits with
`PermissionError: Approval denied.` Finance can finish the review.

```sh
EXPENSES_ACTOR=lee hug run expenses.py approve 2
EXPENSES_ACTOR=alex hug run expenses.py recent
```

## Who can do what?

| Demo account | Visible expenses | Approval authority |
| --- | --- | --- |
| alex, jo | Their own | None |
| max | Studio team | Up to and including $500 |
| lee | Studio team | Any amount |
| pat | Warehouse team | Any amount in that team |

Nobody can approve their own expense or change a completed approval.
`totals` always counts only the current actor's expenses.
The policy lives in `may_approve` in `expenses.py`. Both the visible
actions and the write use this decision. Approval starts a SQLite write
transaction before reading the current expense. If two people race, the
second reviewer sees the committed decision and cannot overwrite it.

## How much can one account submit?

An account's pending and approved expenses together can total at most
**9,223,372,036,854,775,807 cents** in this ledger. This keeps both totals
within the signed 64-bit integer range even if every pending expense is
approved. Approval moves money between the two totals and frees no space.
Each submitter has a separate limit, including teammates.

`submit` takes a SQLite write lock before checking the combined amount
and holds it through the insert. If two commands try to use the last cent,
only one succeeds. The example reads the account's expenses each time and
adds them as Python integers. This keeps the arithmetic exact even when
reading older ledgers, at the cost of a scan for each submission.

If an older ledger already exceeds the limit, `totals` and `submit` for
that account report the problem and leave the file unchanged. Review the
records with `recent` and `recent --before ID`. Preserve a copy of the
original ledger before starting a fresh demo in a separate directory.

## Demo boundaries

- The operator controls the process environment. Anyone who can set it
  can impersonate any listed account. A deployed service needs authenticated
  identities and server-controlled account membership. This example registers
  only CLI commands. It accepts no actor or role from command arguments.
- The first ledger command creates `expenses.sqlite3` in the working
  directory. The file stores unencrypted records. Protect it with local
  file permissions. Anyone who can edit the database can bypass the example.
- Every submission creates a new entry. An approval records the reviewer.
  The demo sends no payments, email or other external notifications.

A submission or approval must affect one row before the command can
report success. If SQLite ignores the change, the command exits with an
error. After an interrupted command, check `recent` before trying again.
