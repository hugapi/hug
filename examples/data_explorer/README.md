# Ceramics market

Use a fresh copy of the fictional sales ledger. Run
`hug web --html explorer.py:report`, `hug ui explorer.py:report` or the
commands below. The default report shows types, whole-dollar price,
units and revenue per item. Sales total $599 across six rows.

```sh
hug run explorer.py:report --minimum 6 --columns Revenue
hug run explorer.py:report --studio Cedar --order item --columns Stock --export
hug test explorer.py:report --example Negative
```

The first report shows $388 in descending order. Review and run its Python
beside explorer.py to inspect each dictionary. The second writes only item
and units to selection.csv. Move that file before exporting again. An empty
selection suggests a lower minimum. Negative checks the lower bound.

Append `Cedar,Cup,10,7` on a new line of sales.csv. Rerun the first
command and expect four lines totaling $458. Use only trusted fictional
CSV data. The app expects the supplied column names and whole numbers.

Share with `hug build explorer.py:report --include sales.csv --capability
'Create selection.csv on request'`. For a [movable folder](../household_clock/README.md)
add the runtime and Hug wheel. The Python csv module needs no extra wheel.
