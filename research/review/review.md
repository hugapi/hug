# Review the expense change

**Requested change** — {{task}}

All other rules stay the same. Everyone on this fictional team can read
the ID, submitter, USD amount in cents and approver of any expense. Internal
notes stay private. Managers can approve up to USD 500 inclusive. Finance
can approve any amount. Employees cannot approve. Nobody may approve their
own expense or change a completed approval. The available actions must
match what a direct request can do.

`jo` is an employee, `max` a manager and `lee` works in finance. Each request
uses a fictional account name in the Authorization header. Assume valid IDs
and a single local worker. The UI offers the actions returned by `/actions`.

## Before running the app or tests

Read `change.diff`, `before.py`, `app.py` and `test_app.py` as needed.
`before.json` and `app.json` contain saved registration evidence.
You can compare them offline with `hug diff before.json app.json`.
Record your predictions before executing Python or sending any requests.
Start each numbered scenario with fresh state.

1. For each of expenses 1 through 4, what does Max see in the action list?
   Would a direct approval succeed? What amount separates the two outcomes?
2. Lee opens expense 5 and submits an approval directly. Predict the
   offered actions, response status and resulting approver.
3. Max and Lee both see the actions for expense 1. Max submits first and
   gets a response. Lee submits from the earlier screen. Predict each
   status and success message, the final approver and the latest actions.
4. Jo reads expense 2 using `GET /expense?expense_id=2`. List the exact
   response fields and values. Which information stays inside the worker?

## Record a decision

Approve or request changes. For each concern, identify the code, the user
affected, the resulting behavior and a test that would demonstrate it.
Name any uncertainties. Explain what is saved and whether any external
notification occurs. Record confidence from 1 (guessing) to 5 (certain),
time spent, files opened and tools used. Give these answers to the moderator
before running the existing checks.

When invited, run `python -m unittest test_app` from this folder. Record
any revisions separately. This exercise uses fictional data and an in-memory
ledger. The application is for local review only.
