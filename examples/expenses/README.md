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
[The policy](expenses.py) lives in `may_approve`. Both the visible
actions and the write use this decision. Approval starts a SQLite write
transaction before reading the current expense. If two people race, the
second reviewer sees the committed decision and cannot overwrite it.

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
