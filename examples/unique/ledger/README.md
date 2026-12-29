# Ledger

Build site and run app.py on loopback port 8731. Filter by Paper, clear
the filter, record 125 cents and try zero to see a rejected draft.
POST /api/record accepts a JSON object with string label and integer cents.
A successful response returns those fields with trimmed label. Invalid
amounts return HTTP 400. This endpoint only validates. The fictional journal
belongs to the browser profile. It never charges a card or posts a payment.
