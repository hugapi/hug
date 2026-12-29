# Ledger

Build site and run app.py on loopback port 8731. Filter by Paper, clear
the filter, enter 1.25 USD and try zero to see a rejected draft.
POST /api/record accepts a JSON object with string label and integer cents.
A successful response returns those fields with trimmed label. Invalid
amounts return HTTP 400. This endpoint only validates. The fictional journal
belongs to the browser profile. It never charges a card or posts a payment.

## Grow the same function

1. Copy the body and signature of record to a fresh app.py without the
   decorator. Keep the hug import. Run `hug web --html app.py:record`. Add the supplied
   app.hug.toml and inspect with `hug inspect app.py:record --json --presentation`.
2. Use the complete app.py to bind the same function to a POST endpoint.
   In design.py use the inferred form directly in hug.column, then compare
   with the journal component. Its header is a slot and register adds a
   local chart, history and filter to the input contract.
3. Run `hug design --web surface.json`. Review a row and a new gap, save,
   review undo and reopen. Studio writes surface.style.json only. Regenerate
   the base with `python design.py` and rebuild to apply the overrides.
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
