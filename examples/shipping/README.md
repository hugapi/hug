# Shipping calculator

Weigh the packed parcel, including its box, in kilograms. With the native
extra installed, run `hug ui calculate_shipping` from this directory.
For the browser, run `hug web calculate_shipping`. Enter the weight.
A 10 kg parcel costs 12.5 for domestic delivery and 45 for international
delivery. These sample rates illustrate how to build a calculator.

Run `hug dev app.py` for the two-page site. For a walkthrough, open
`hug docs --manual` and search for “packing guide”.

## Check the quotes

```sh
hug test calculate_shipping --interfaces --plan
hug test calculate_shipping --interfaces
```

The first command reviews the fixture without importing the calculator.
The second runs trusted code. Domestic, International and Empty each
select Python, CLI, TUI, Flutter desktop, Flutter web, HTTP and MCP in
`file.calculate_shipping.hug.json`. The bad weight checks CLI and HTTP
rejection. With the documentation check, expect 24 passes.

Use Python with curses, `hug[app,mcp]` and permission to listen on
loopback. The three UI sessions run without rendering a screen. For a
smaller run, change each `adapters` list in a copy to
`["python", "cli", "http"]` and review the plan again.
