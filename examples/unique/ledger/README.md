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
