# Ledger

Build site and run app.py on loopback port 8731. Filter by Paper, clear
the filter, enter 1.25 USD and try zero to see a rejected draft.
Try 1000000.01 to see the annotated limit checked on the client before
submission. Python checks the integer cents range at the API boundary.
The ordinary function also checks the limit for direct calls.
POST /api/record accepts a JSON object with string label and integer cents.
A successful response returns those fields with trimmed label. Invalid
amounts return HTTP 400. This endpoint only validates. The fictional journal
belongs to the browser profile or native installation. It never charges a card or posts a payment.

## Grow the same function

1. Copy the body and signature of record to a fresh app.py without the
   decorator. Keep the hug and Annotated imports. Run `hug web --html app.py:record`. Add the supplied
   app.hug.toml and inspect with `hug inspect app.py:record --json --presentation`.
2. Use the complete app.py to bind the same function to a POST endpoint.
   In design.py use the inferred form directly in hug.column, then compare
   with the journal component. Its header is a slot and register adds a
   local chart, history and filter to the input contract.
3. Run `hug design --web surface.json`. Review a row and a new gap, save,
   review undo and reopen. Under **Order · Root**, activate **Move estimate
   earlier** with Enter. Review the new order and save. The title stays
   first. Reopen in the other editor with `hug design surface.json`.
   Review undo and save to restore the journal above the planner. Review redo
   and save to bring the planner back to the top.
   In **Move between groups**, choose **record · Root**, **New column**
   and type `journal`. Choose **Review move**. Check that the register
   sits inside the journal, save, then regenerate with `python design.py`
   and rebuild. Keep every `surface.style*.json` file. The grouping is in
   `surface.style.3.json`. Older clients can read the fallback but saving
   from one can invalidate newer edits.
4. In a fresh copy, install the adjacent plugin with `pip install ../plugins`.
   Review its script before running `python plugin_build.py`. Start app.py.
   The journal stamp is a separately installed custom element.
5. Copy client.html and client.js into the built site. Open /client.html on the same
   loopback origin. This client has no Hug imports and shares only the API.

## Plan a print run

The planner starts at 40 copies, a price of $30 and a cost of $12 each.
Move Copies one step with the right arrow. Margin changes from $720 to
$738. Reset inputs restores the starting scenario. These numbers stay
separate from transactions and disappear on reload. The planner never
calls record or writes to the journal.

## Connect a native entry screen

From a fresh copy of Ledger with Hug installed, generate a separate entry
screen with the original record function. The authoring script only reads
source evidence. Run it before starting the trusted app.

```sh
python -I native.py
hug build entry --platform linux --output native-linux \
  --trusted-action http://127.0.0.1:8731/api/record
hug build . --platform web --output site
python -I app.py
```

Run the executable under the artifact directory in native-linux/build.json.
Submit Paper with 0 and correct the amount to 2.75. Expect the form to
retain the description and return 275 cents. This screen validates entries.
It does not write to the separate browser journal.

For an isolated x86-64 Android emulator, use a disposable home and
development key. Build with `--platform android --android-arch android-x64`
in a separate output directory. Install the APK on that emulator and use
`adb -s SERIAL reverse tcp:8731 tcp:8731` in its isolated ADB session.
Remove the mapping when finished. The test URL refers to the device's own
loopback. Use a reviewed HTTPS endpoint for a remote service.

## Install the journal

The original document also builds a native journal with transaction bars,
local search, a running total and the print planner. Use a fresh copy.
The same ASGI service validates a transaction once on submission.

```sh
hug build . --platform web --output site
hug build . --platform linux --output journal --build-number 1 \
  --trusted-action http://127.0.0.1:8731/api/record
python -I app.py
```

Use the installer named in journal/build.json. For an isolated
emulator substitute the Android flags above. Try a description of Glaze
and an amount of 0. The projected balance rolls back. Correct it to
1.25 and look for “Saved on this device”. Reopen and filter by Glaze.
The filtered total is $1.25. The chart rescales to matching entries.

A register reads only label and cents from the confirmed transaction.
The native response must contain exactly those fields with HTTP 200 or
201. A refused entry leaves the draft available. An ambiguous response
requires checking the outcome before another submission. Undo and Redo
change local rows only. They never invoke a server action. The saved list
survives restart, while the fifty-step history is session-local. Without
persist=True the list is session-local too. Keep fixture data fictional.
There is no encryption or synchronization between installations.

A successfully saved entry clears the native form. If the register has
changed on disk before submission, reopen it and check for duplicates.
If the server accepts an entry and the journal then fails to save, copy
the confirmed row before closing. Do not submit it again. For a transient
device error, Retry local save writes only the local snapshot. A conflict
with another writer disables retry to protect that writer's changes.
